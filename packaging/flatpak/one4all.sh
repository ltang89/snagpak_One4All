#!/bin/sh
# One4All Flatpak launcher
export PYTHONPATH="/app/lib/one4all${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m one4all "$@"
