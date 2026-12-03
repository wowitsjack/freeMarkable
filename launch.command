#!/bin/bash
# freeMarkable launcher for macOS: double-click this file in Finder.
#
# It runs launch.sh, which sets up a virtual environment in .venv and starts
# the app, so macOS and Linux share one launcher.

cd "$(dirname "$0")" || exit 1

if [ ! -f launch.sh ]; then
    echo "Error: launch.sh not found. Keep this file in the freeMarkable folder."
    read -r -p "Press Enter to exit..." _
    exit 1
fi

exec /bin/bash ./launch.sh ${1+"$@"}
