#!/bin/bash
# freeMarkable launcher (Linux/macOS)
#
# Runs the app from a virtual environment in .venv next to this script, so it
# works on distributions that block system-wide pip installs (Arch, Debian 12+,
# Fedora...). Dependencies are reinstalled only when requirements.txt changes.
#
# Wayland: Tk runs through XWayland. If the UI is too small or too large, set
# the scale by hand, e.g.  FREEMARKABLE_SCALE=1.5 ./launch.sh
#
# Arguments are passed to the app, e.g.  ./launch.sh --cli --full-install

set -u

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" &> /dev/null && pwd)"
RESOURCES_DIR="$DIR/resources"
VENV_DIR="$DIR/.venv"
VENV_PY="$VENV_DIR/bin/python"
REQUIREMENTS="$RESOURCES_DIR/requirements.txt"
STAMP="$VENV_DIR/.requirements.sha256"

# Wait for Enter only when a person is at the terminal (not in scripts).
pause() {
    if [ -t 0 ]; then
        echo ""
        read -r -p "Press Enter to exit..." _
    fi
}

fail() {
    pause
    exit 1
}

echo "freeMarkable"
echo ""

if [ ! -f "$RESOURCES_DIR/main.py" ]; then
    echo "ERROR: $RESOURCES_DIR/main.py not found."
    echo "Keep the resources folder next to this launcher."
    fail
fi

if ! command -v python3 &> /dev/null; then
    echo "ERROR: Python 3 is not installed or not in PATH."
    if [ "$(uname -s)" = "Darwin" ]; then
        echo "  Install it from https://www.python.org/downloads/ or with: brew install python python-tk"
    fi
    fail
fi

if ! python3 -c "import sys; sys.exit(sys.version_info < (3, 8))"; then
    echo "ERROR: Python 3.8 or newer is required (found $(python3 --version 2>&1))."
    fail
fi

if ! python3 -c "import tkinter" &> /dev/null; then
    echo "ERROR: Python's Tk support (tkinter) is missing. Install it:"
    echo "  Arch:          sudo pacman -S tk"
    echo "  Debian/Ubuntu: sudo apt install python3-tk"
    echo "  Fedora:        sudo dnf install python3-tkinter"
    echo "  macOS:         brew install python-tk  (or use the python.org installer)"
    fail
fi

# A Python upgrade (common on rolling distributions) breaks an existing venv.
if [ -e "$VENV_DIR" ] && ! "$VENV_PY" -c "import tkinter" &> /dev/null; then
    echo "The virtual environment in $VENV_DIR no longer works; recreating it..."
    rm -rf "$VENV_DIR"
fi

if [ ! -x "$VENV_PY" ]; then
    echo "Creating virtual environment in $VENV_DIR..."
    if ! python3 -m venv "$VENV_DIR"; then
        echo "ERROR: could not create the virtual environment."
        echo "  Debian/Ubuntu: sudo apt install python3-venv"
        rm -rf "$VENV_DIR"
        fail
    fi
fi

if command -v sha256sum &> /dev/null; then
    CURRENT_HASH=$(sha256sum "$REQUIREMENTS" | cut -d' ' -f1)
else
    CURRENT_HASH=$(shasum -a 256 "$REQUIREMENTS" | cut -d' ' -f1)
fi

if [ "$(cat "$STAMP" 2> /dev/null)" != "$CURRENT_HASH" ]; then
    echo "Installing Python dependencies..."
    "$VENV_PY" -m pip install --upgrade pip > /dev/null
    if "$VENV_PY" -m pip install -r "$REQUIREMENTS"; then
        echo "$CURRENT_HASH" > "$STAMP"
    else
        echo "ERROR: could not install the dependencies."
        fail
    fi
    echo ""
fi

cd "$RESOURCES_DIR" || fail
# ${1+"$@"}: macOS's bash 3.2 treats an empty "$@" as unbound under set -u.
"$VENV_PY" main.py ${1+"$@"}
STATUS=$?

if [ $STATUS -ne 0 ]; then
    echo ""
    echo "freeMarkable exited with an error (code $STATUS)."
    pause
fi
exit $STATUS
