"""Roads -- a tiny terminal interactive-fiction engine.

Story files are plain text, one directive per line:

  #i ...                   indented narration (lines starting with '-'
                           after #i are dialogue, shown in green)
  @chc <label> [seconds]   start a choice; the lines that follow are
                           the options (shown in red, e.g. "1 ..." / "2 ...")
  @slct[seconds]           resolve the choice: timed, press an option
                           number, default 1 on timeout (@endchoice works too)
  @when <label>=<value>    render the block only if that decision == value
  @endwhen
  @label <name> / @goto <name>
  ## ...                   comment

After every decision, choices are saved next to the story file as
roads_save.json (see Improviser). Set ROADS_DELAY=0 to disable the
typewriter effect.

Input is read with the standard library only (raw single keypress on a
terminal, line/pipe friendly otherwise) -- no root, no extra packages.
"""
import math
import os
import re
import select
import sys
import textwrap
import time
from pathlib import Path

try:
    import termios
    import tty
except ImportError:  # Windows
    termios = tty = None

if os.name == "nt":
    try:
        import msvcrt
    except ImportError:
        msvcrt = None
else:
    msvcrt = None

from termcolor import colored

from Improviser import Decision, Improviser

KEY_INDENT = '#i'
CURSOR_X_MAX = 70
CURSOR_TAB_COUNTS = 8
KEY_DECISION_NAME = 'chc'
KEY_DECISION_SELECT = 'slct'
DEFAULT_TIMEOUT = 5

DIALOGUE_TEXT, DECISION_TEXT, NORMAL_TEXT = 0, 1, 2
DIALOGE_TEXT = DIALOGUE_TEXT  # original (mis)spelling, kept for compatibility
colors = {NORMAL_TEXT: 'white', DECISION_TEXT: 'red', DIALOGUE_TEXT: 'green'}

_EOF = object()


def _typewriter_delay():
    try:
        return max(0.0, float(os.environ.get('ROADS_DELAY', '0.01')))
    except ValueError:
        return 0.01


def Write(word, text_type):
    """Print one word in colour with the typewriter effect."""
    delay = _typewriter_delay()
    if delay:
        time.sleep(delay * len(word))
    sys.stdout.write(colored(word, colors[text_type]) + ' ')
    sys.stdout.flush()


class _RawMode:
    """Single-keypress mode on a POSIX terminal; a no-op elsewhere."""

    def __init__(self, stream):
        self.stream = stream
        self.fd = None
        self.old_settings = None

    def __enter__(self):
        if termios is not None and self.stream.isatty():
            self.fd = self.stream.fileno()
            self.old_settings = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
        return self

    def __exit__(self, *exc):
        if self.old_settings is not None:
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old_settings)
        return False


def _poll_key(stream, wait=0.05):
    """Return one key character, None if no key is ready, or _EOF."""
    if msvcrt is not None and stream is sys.stdin:
        if not msvcrt.kbhit():
            return None
        return msvcrt.getch().decode(errors='ignore') or _EOF
    try:
        fd = stream.fileno()
    except (AttributeError, OSError, ValueError):
        fd = None
    if fd is None:  # e.g. an in-memory stream: a blocking read is all we can do
        return stream.read(1) or _EOF
    readable, _, _ = select.select([fd], [], [], wait)
    if not readable:
        return None
    data = os.read(fd, 1)  # one byte at a time: never swallow the next answer
    return data.decode(errors='ignore') if data else _EOF


def AwaitUserDecision(timeout=DEFAULT_TIMEOUT, options=(1, 2), default=1):
    """Wait up to `timeout` seconds for an option key; return the choice.

    Single-threaded polling loop (no races, no busy-wait). Returns
    `default` on timeout or when input closes.
    """
    options = tuple(int(o) for o in options) or (1,)
    if default not in options:
        default = options[0]
    try:
        timeout = float(timeout)
    except (TypeError, ValueError):
        timeout = float(DEFAULT_TIMEOUT)
    if timeout <= 0:
        return default

    prompt = ' or '.join(str(o) for o in options)
    deadline = time.monotonic() + timeout
    last_shown = None
    chosen = None

    with _RawMode(sys.stdin):
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            shown = math.ceil(remaining)
            if shown != last_shown:
                sys.stdout.write('\rRemaining: %2d  press %s   ' % (shown, prompt))
                sys.stdout.flush()
                last_shown = shown
            key = _poll_key(sys.stdin)
            if key is _EOF:
                break
            if key and key.isdigit() and int(key) in options:
                chosen = int(key)
                break

    if chosen is None:
        chosen = default
        sys.stdout.write('\rRemaining:  0  -> chose %d (default)   \n' % chosen)
    else:
        sys.stdout.write('\rRemaining:  0  -> chose %d           \n' % chosen)
    sys.stdout.flush()
    return chosen


def _render_line(text, text_type, indented):
    indent = ' ' * CURSOR_TAB_COUNTS if indented else ''
    wrapped = textwrap.wrap(
        text, width=CURSOR_X_MAX, initial_indent=indent,
        subsequent_indent=indent, break_long_words=False,
        break_on_hyphens=False)
    for line in wrapped:
        words = line.split()
        if indent and words:
            sys.stdout.write(indent)
        for word in words:
            Write(word, text_type)
        print()


def _skip_when_block(lines, start, when_lineno):
    """Return the index just past the matching @endwhen (nesting-aware)."""
    depth = 1
    for idx in range(start, len(lines)):
        stripped = lines[idx].strip()
        if stripped.startswith('@when'):
            depth += 1
        elif stripped.startswith('@endwhen'):
            depth -= 1
            if depth == 0:
                return idx + 1
    raise ValueError('unterminated @when block starting at line %d' % when_lineno)


def play(story_path, improviser=None):
    """Play a story file; return the Improviser holding every decision."""
    path = Path(story_path)
    lines = path.read_text(encoding='utf-8').splitlines()

    labels = {}
    for idx, raw in enumerate(lines):
        stripped = raw.strip()
        if stripped.startswith('@label '):
            name = stripped.split(None, 1)[1].strip()
            if name in labels:
                raise ValueError('%s:%d: duplicate @label %r' % (path, idx + 1, name))
            labels[name] = idx

    if improviser is None:
        improviser = Improviser(path.parent / 'roads_save.json')

    pending = None  # {'label', 'timeout', 'options', 'lineno'} while in a choice

    def resolve_pending(timeout=None):
        nonlocal pending
        if pending is None:
            pending = {'label': 'choice', 'timeout': DEFAULT_TIMEOUT,
                       'options': [], 'lineno': 0}
        value = AwaitUserDecision(
            pending['timeout'] if timeout is None else timeout,
            options=pending['options'] or (1, 2))
        improviser.CollectDecision(Decision(pending['label'], value))
        improviser.SaveGame()
        pending = None
        return value

    idx = 0
    while 0 <= idx < len(lines):
        raw = lines[idx]
        lineno = idx + 1
        idx += 1
        stripped = raw.strip()

        if not stripped:
            print()
            continue
        if stripped.startswith('##'):
            continue

        if stripped.startswith('@'):
            parts = stripped[1:].split()
            cmd = parts[0] if parts else ''
            slct = re.fullmatch(r'%s(\d*)' % KEY_DECISION_SELECT, cmd)
            if slct:
                timeout = None
                if slct.group(1):
                    timeout = int(slct.group(1))
                elif len(parts) > 1 and parts[1].isdigit():
                    timeout = int(parts[1])
                resolve_pending(timeout)
            elif cmd == KEY_DECISION_NAME:
                if pending is not None:
                    raise ValueError(
                        '%s:%d: @chc before the choice from line %d was '
                        'resolved with @slct' % (path, lineno, pending['lineno']))
                label = parts[1] if len(parts) > 1 else 'choice_%d' % lineno
                timeout = DEFAULT_TIMEOUT
                if len(parts) > 2 and parts[2].isdigit():
                    timeout = int(parts[2])
                pending = {'label': label, 'timeout': timeout,
                           'options': [], 'lineno': lineno}
            elif cmd == 'endchoice':
                resolve_pending(None)
            elif cmd == 'label':
                pass  # already indexed above; execution falls through
            elif cmd == 'goto':
                target = parts[1] if len(parts) > 1 else ''
                if target not in labels:
                    raise ValueError('%s:%d: @goto to unknown @label %r'
                                     % (path, lineno, target))
                idx = labels[target]
            elif cmd == 'when':
                spec = parts[1] if len(parts) > 1 else ''
                label, sep, expected = spec.partition('=')
                actual = improviser.GetDecision(label.strip())
                if not sep or actual is None or str(actual) != expected.strip():
                    idx = _skip_when_block(lines, idx, lineno)
            elif cmd == 'endwhen':
                pass
            else:
                raise ValueError('%s:%d: unknown directive @%s'
                                 % (path, lineno, cmd))
            continue

        indented = stripped.startswith(KEY_INDENT)
        text = stripped[len(KEY_INDENT):].lstrip() if indented else stripped

        if pending is not None:
            text_type = DECISION_TEXT
            match = re.match(r'(\d+)\b', text)
            if match and int(match.group(1)) not in pending['options']:
                pending['options'].append(int(match.group(1)))
        elif text.startswith('-'):
            text_type = DIALOGUE_TEXT
        else:
            text_type = NORMAL_TEXT

        _render_line(text, text_type, indented)
        print()  # manuscript spacing between source lines

    if pending is not None:
        resolve_pending(None)
    return improviser


if __name__ == '__main__':
    if os.name == 'nt':
        os.system('')  # enable ANSI colours on modern Windows terminals
    episode, chapter = 1, 1
    story = (Path(__file__).resolve().parent
             / ('ep%dch%d.txt' % (episode, chapter)))
    play(story)
