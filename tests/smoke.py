"""Use the real encoder with a synthetic stereo source. No USB input or cloud access."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

os.environ.update(QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import recorder as r
from PyQt6.QtTest import QTest


def wait_for(predicate):
    end = time.monotonic() + 8
    while not predicate():
        if time.monotonic() > end:
            raise AssertionError(window.status.text() + " " + getattr(window, "errors", ""))
        QTest.qWait(40)


def executable(name, code):
    script = root / name
    script.write_text("#!/usr/bin/env python3\n" + code)
    script.chmod(0o755)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    encoder = shutil.which("ffmpeg")
    os.environ.update(PATH=tmp + os.pathsep + os.environ["PATH"], XDG_CONFIG_HOME=tmp)
    os.environ.pop("FM1_SRC", None)
    r.LIBRARY = root / "takes"
    executable("pactl", 'print("1\\talsa_input.usb-FM-1_LATTICE-00.stereo\\tPipeWire")')
    executable("ffmpeg", f"""
import os, sys
args = sys.argv[1:]
start, end = args.index("-f"), args.index("-i") + 2
assert args[end-1] == "alsa_input.usb-FM-1_LATTICE-00.stereo"
os.execv({encoder!r}, ["ffmpeg", *args[:start], "-re", "-f", "lavfi", "-i",
    "aevalsrc=0.6*sin(2*PI*440*t)|0.22*sin(2*PI*880*t):s=48000", *args[end:]])
""")
    app = r.QApplication([])
    window = r.Recorder()
    window.show()
    wait_for(window.rec.isEnabled)
    assert not window.send.isVisible() and not window.capture
    window.name.setText("../First take")
    window.rec.click()
    wait_for(lambda: window.scope.frames > r.RATE)
    left, right = window.scope.peaks
    assert -5 < left < -3 and -14 < right < -12
    window.rec.click()
    wait_for(lambda: not window.capture)
    path = window.selected()
    assert path.parent == r.LIBRARY and path.name.startswith("First-take-")
    assert r.length(path) == window.scope.frames / r.RATE
    window.listen.click()
    wait_for(lambda: not window.player)
    assert window.status.text() == "Playback stopped."
    window.rec.click()
    wait_for(lambda: window.scope.frames > r.RATE // 2)
    window.close()
    wait_for(lambda: not window.isVisible())
    files = list(r.LIBRARY.glob("*.flac"))
    assert len(files) == 2
    for path in files:
        assert r.length(path) > 0
        subprocess.run([encoder, "-nostdin", "-xerror", "-v", "error", "-i", path,
                        "-f", "null", "-"], check=True)
    print("PASS: meters, record, playback, stop and close during capture")

    config = root / "fm1-recorder/drive.ini"
    config.parent.mkdir()
    config.write_text("[drive]\nremote = example\nfolder_id = example-folder\n")
    log = root / "command"
    executable("rclone", f"import sys, pathlib\npathlib.Path({str(log)!r}).write_text('\\n'.join(sys.argv[1:]))")
    window = r.Recorder()
    window.show()
    assert window.send.isVisible() and not log.exists()
    window.send.click()
    wait_for(lambda: not window.upload)
    args = log.read_text().splitlines()
    path = window.selected()
    assert args[:5] == ["copyto", str(path), "example:Takes/" + path.name,
                        "--drive-root-folder-id", "example-folder"]
    assert "--immutable" in args and "--checksum" in args
    window.close()
    print("PASS: private by default, explicit per-take upload")
