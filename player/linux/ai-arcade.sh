#!/bin/sh
# Starts AI Arcade. Keep this terminal open while you play; closing it stops the games.
here="$(cd "$(dirname "$0")" && pwd)"
exec "$here/python/bin/python3" "$here/launcher.py" "$@"
