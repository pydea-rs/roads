"""Record player choices and save/load them as JSON.

This is what lets earlier decisions shape later text: the engine asks
``GetDecision(label)`` when it reaches a ``@when label=value`` block,
and every choice is persisted with ``SaveGame()`` as it happens.
"""
import json
from pathlib import Path


class Decision:
    """A single player decision: the choice label and the value picked."""

    def __init__(self, label, value):
        self.Label = label
        self.Value = value

    @property
    def label(self):
        return self.Label

    @property
    def value(self):
        return self.Value

    def to_dict(self):
        return {'label': self.Label, 'value': self.Value}

    @classmethod
    def from_dict(cls, data):
        return cls(data['label'], data['value'])

    def __eq__(self, other):
        return (isinstance(other, Decision)
                and (self.Label, self.Value) == (other.Label, other.Value))

    def __repr__(self):
        return 'Decision(%r, %r)' % (self.Label, self.Value)


class Improviser(object):
    """Collects decisions and persists them next to the story."""

    def __init__(self, save_path=None):
        self.decisions = []
        self.save_path = Path(save_path) if save_path else None

    def CollectDecision(self, decision):
        """Collect a decision (a Decision, a dict, or a (label, value) pair)."""
        if not isinstance(decision, Decision):
            if isinstance(decision, dict):
                decision = Decision.from_dict(decision)
            else:
                label, value = decision
                decision = Decision(label, value)
        self.decisions.append(decision)
        return decision

    def GetDecision(self, label, default=None):
        """Return the most recent value chosen for `label`, or `default`."""
        for decision in reversed(self.decisions):
            if decision.Label == label:
                return decision.Value
        return default

    def HasDecision(self, label):
        return any(d.Label == label for d in self.decisions)

    def SaveGame(self, path=None):
        """Write all collected decisions as JSON; returns the path used."""
        target = Path(path) if path else self.save_path
        if target is None:
            return None
        target.parent.mkdir(parents=True, exist_ok=True)
        data = {'decisions': [d.to_dict() for d in self.decisions]}
        target.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
        return target

    def LoadGame(self, path=None):
        """Load decisions previously written by SaveGame (missing file = none)."""
        target = Path(path) if path else self.save_path
        if target is None or not target.exists():
            self.decisions = []
            return self.decisions
        data = json.loads(target.read_text(encoding='utf-8'))
        entries = data.get('decisions', data) if isinstance(data, dict) else data
        self.decisions = [Decision.from_dict(d) for d in entries]
        return self.decisions

    # snake_case aliases
    collect_decision = CollectDecision
    get_decision = GetDecision
    has_decision = HasDecision
    save_game = SaveGame
    load_game = LoadGame
