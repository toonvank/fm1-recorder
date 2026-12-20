# FM-1 Recorder

**A small Linux recorder for the M-VAVE FM-1.** Plug in the synth, press
**Record** and play. Every take gets its own timestamped stereo FLAC. You
can listen back immediately, even after unplugging the keyboard.

![FM-1 Recorder on Linux showing a rolling waveform, left and right peak meters and three example takes](recorder.png)

The window shows eight seconds of audio, stereo peaks in dBFS and elapsed
time. Recording works offline. Google Drive backup is optional and only runs
when you select a take and click **Upload to Drive**.

## Install

Use a Linux desktop with PulseAudio or PipeWire's PulseAudio compatibility
service. The FM-1 must be running firmware that sends audio over USB.
The recorder doesn't install firmware or require a particular synth engine.

Install the packages for your distribution:

```sh
# Ubuntu 24.04 / Debian
sudo apt install git python3-pyqt6 libqt6svg6 ffmpeg pulseaudio-utils

# Arch / CachyOS
sudo pacman -S git python-pyqt6 qt6-svg ffmpeg libpulse
```

```sh
git clone https://github.com/toonvank/fm1-recorder.git
cd fm1-recorder
./install.sh
```

Open **FM-1 Recorder** from the applications menu. The installer uses your
home directory. To try it without installing, run `python3 recorder.py`.

## Your first take

1. Connect the FM-1 with a USB data cable. Check the input at the top right.
   If the firmware uses a generic USB name, pick the input from the list.
2. Optionally type a name. Click **Record**. The meters and waveform start
   moving when audio comes in. Red peaks mean the signal is near full scale.
3. Click **Stop & save**. Select the take and press **Play**, or use
   **Open folder** to bring it into your editor.

Files live in `~/Music/fm1-recordings/`. FFmpeg requests two channels at
48 kHz; the audio server may resample the device. This records the stereo
mix, not MIDI or individual synth tracks. Closing the window during a take
asks FFmpeg to finish the file. An **Unfinished** label means the FLAC
header lacks a usable sample count.

**No signal?** Check `pactl list short sources`. You can override detection
with `FM1_SRC='exact-source-name' ~/.local/bin/fm1-rec-gui`. To start
recording immediately on launch, pass a take name:
`~/.local/bin/fm1-rec-gui "Night bus"`.

## Optional Google Drive backup

Install [rclone](https://rclone.org/drive/) and use `rclone config` to set up
a writable Google Drive remote. Create a folder in Drive and copy the ID
after `/folders/` in its URL, excluding any `?` and everything after it.
Create `~/.config/fm1-recorder/drive.ini` (or use `$XDG_CONFIG_HOME`):

```ini
[drive]
remote = my-drive
folder_id = replace-with-your-folder-id
```

Use the remote name without its trailing colon. Credentials stay in rclone.
Restart the recorder to see **Open Drive** and **Upload to Drive**. Uploads
go to `Takes/` inside that folder. Existing files with different content
are protected by `--immutable`. Local files stay on disk.

## Development

`python3 tests/smoke.py` runs the UI offscreen, records a synthetic stereo
signal with FFmpeg, checks playback and finalization, and checks the upload
command with a stand-in for rclone. No device or Drive account is needed.
The screenshot uses example data.

Licensed under [GPL-3.0-only](LICENSE).
