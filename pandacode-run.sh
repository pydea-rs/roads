#!/bin/sh
# Runs the Roads interactive-fiction engine in the terminal.
# Press 1 or 2 when a choice appears; after 5 seconds choice 1 is taken.
cd "$(dirname "$0")" || exit 1
if [ -x env/bin/python ]; then
    exec env/bin/python Roads.py
else
    exec python3 Roads.py
fi
