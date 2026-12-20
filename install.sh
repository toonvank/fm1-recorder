#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
set -eu
cd "$(dirname "$0")"
for cmd in python3 pactl ffmpeg ffplay; do
    command -v "$cmd" >/dev/null || { echo "Missing $cmd. See README.md for packages." >&2; exit 1; }
done
python3 -c 'from PyQt6 import QtWidgets' || { echo "Please install PyQt6." >&2; exit 1; }
data="${XDG_DATA_HOME:-$HOME/.local/share}"
app="$data/fm1-recorder"
bin="$HOME/.local/bin"
mkdir -p "$bin" "$app" "$data/applications"
install -m 644 recorder.py recorder.svg "$app/"
cat > "$bin/fm1-rec-gui" <<'SH'
#!/bin/sh
exec python3 "${XDG_DATA_HOME:-$HOME/.local/share}/fm1-recorder/recorder.py" "$@"
SH
chmod 755 "$bin/fm1-rec-gui"
cat > "$data/applications/fm1-rec-gui.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=FM-1 Recorder
Comment=Record stereo FLAC and play back your takes
Exec="$bin/fm1-rec-gui"
Icon=$app/recorder.svg
Terminal=false
Categories=AudioVideo;Audio;Recorder;
EOF
echo "Open FM-1 Recorder from the applications menu or run $bin/fm1-rec-gui"
