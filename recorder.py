#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-only
"""FM-1 Recorder. The first FFmpeg output is the master, the second feeds the meters."""
from array import array
from collections import deque
from configparser import ConfigParser, Error as ConfigError
from datetime import datetime
from math import log10
import os
from pathlib import Path
import re
import shutil
import signal
import sys

from PyQt6.QtCore import QProcess, QTimer, Qt, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter
from PyQt6.QtWidgets import (QApplication, QComboBox, QHBoxLayout, QLabel,
                             QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget, QHeaderView)

LIBRARY = Path.home() / "Music/fm1-recordings"
RATE = 48000
MINT, CORAL, DIM = "#94e6c6", "#ff735e", "#97a5b0"
ICON = Path(__file__).with_name("recorder.svg")


def drive_settings():
    config = ConfigParser(interpolation=None)
    home = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    try:
        config.read(home / "fm1-recorder/drive.ini", encoding="utf-8")
        remote = config.get("drive", "remote", fallback="")
        folder = config.get("drive", "folder_id", fallback="")
    except (ConfigError, UnicodeError):
        return None
    if re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_. -]*", remote) and re.fullmatch(r"[\w-]+", folder):
        return remote, folder
    return None


def clock(seconds):
    mins, secs = divmod(int(seconds), 60)
    return f"{mins // 60:02}:{mins % 60:02}:{secs:02}"


def length(path):
    # FLAC STREAMINFO contains the sample rate and a 36-bit total frame count.
    with path.open("rb") as f:
        head = f.read(26)
    if len(head) != 26 or head[:4] != b"fLaC" or head[4] & 127:
        return 0
    fields = int.from_bytes(head[18:], "big")
    return (fields & ((1 << 36) - 1)) / max(1, fields >> 44)


def device_name(source):
    match = re.search(r"fm[-_ ]?1(?:_([A-Za-z]+))?", source, re.I)
    if match:
        return "FM-1" + ("  /  " + match[1].upper() if match[1] else "")
    return source.removeprefix("alsa_input.usb-").replace("_", " ")


class Scope(QWidget):
    """Eight seconds of peaks at 25 Hz. Only the current partial block is retained."""
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(190)
        self.reset()

    def reset(self):
        self.frames = 0
        self.pending = bytearray()
        self.history = deque(maxlen=200)
        self.peaks = [-60, -60]
        self.active = False
        self.update()

    def feed(self, pcm):
        self.frames += len(pcm) / 4
        self.pending.extend(pcm)
        n = 4 * RATE // 25
        while len(self.pending) >= n:
            samples = array("h", self.pending[:n])
            del self.pending[:n]
            if sys.byteorder == "big":
                samples.byteswap()
            peak = 0
            for i in range(2):
                channel = samples[i::2]
                value = max(max(channel), -min(channel)) / 32768
                peak = max(peak, value)
                self.peaks[i] = max(-60, self.peaks[i] - 2, 20 * log10(max(value, 0.001)))
            self.history.append(peak)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor("#30363c"))
        p.setBrush(QColor("#101316"))
        p.drawRoundedRect(1, 1, w-2, h-2, 12, 12)

        def text(x, y, msg, color=DIM, size=11):
            font = QFont("JetBrains Mono")
            font.setPixelSize(size)
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(x, y, msg)

        text(20, 27, "RECORDING" if self.active else "LAST TAKE" if self.frames else "TIME",
             CORAL if self.active else DIM)
        text(17, 74, clock(self.frames / RATE), "#f2f6f7", 38)
        text(20, 101, "FLAC   /   48 kHz   /   STEREO", DIM, 11)
        x, span = 249, w-271
        mid, amp = 61, 40
        for i in range(9):
            p.fillRect(x+span*i//8, mid-amp, 1, 2*amp, QColor("#262d32"))
        p.fillRect(x, mid, span, 1, QColor("#354046"))
        for i, peak in enumerate(self.history, 200-len(self.history)):
            height = max(1, int(amp * peak**0.6))
            p.fillRect(x+span*i//200, mid-height, max(1, span//200-1), height*2,
                       QColor(CORAL if peak >= .999 else MINT))
        if not self.frames:
            text(x + span//2 - 88, mid-10, "Waveform while recording")
        span = w-113
        for i in range(2):
            y = h-70+i*21
            text(20, y+10, "LR"[i], "#e4ecef", 12)
            db = self.peaks[i]
            for j in range(60):
                c = MINT if j < 48 else "#ffc466" if j < 57 else CORAL
                p.fillRect(40+span*j//60, y, span//60-1, 10,
                           QColor(c if j < db+60 else "#283036"))
            text(w-62, y+10, f"{db:5.1f}" if db > -60 else "  -∞", CORAL if db > -1 else DIM)
        for db in (-60, -48, -36, -24, -12, -6, 0):
            text(34+span*(db+60)//60, h-15, str(db), DIM, 10)
        text(w-55, h-15, "dBFS", DIM, 10)


STYLE = """
QWidget { background:#1b1f23; color:#edf1f3; font: 14px 'Adwaita Sans'; }
QLabel#title { font-size:22px; font-weight:700; }
QLabel#section { font-weight:650; font-size:16px; }
QLabel#hint { color:#aab5bf; font-size:13px; }
QPushButton, QComboBox, QLineEdit { background:#282e34; border:1px solid #394149;
    border-radius:8px; padding:8px 14px; min-height:20px; }
QComboBox { color:#94e6c6; font-weight:600; }
QComboBox::drop-down { border:none; width:24px; }
QPushButton:hover, QComboBox:hover { background:#363e45; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus { border-color:#94e6c6; }
QPushButton:disabled, QComboBox:disabled { color:#87939d; background:#24292e; }
QPushButton#record { background:#ff735e; border:none; color:#201413;
    font-weight:750; font-size:16px; padding:12px 24px; }
QPushButton#record:hover { background:#ff927f; }
QPushButton#record:disabled { background:#493531; color:#c39b93; }
QTreeWidget { background:#161a1e; border:1px solid #32383e; border-radius:8px; outline:0; }
QTreeWidget::item { padding:8px 5px; border-bottom:1px solid #262c31; }
QTreeWidget::item:selected { background:#28423e; color:#bcf5dc; }
QHeaderView::section { background:#242a30; border:none; padding:7px; color:#abb7bf; font-size:12px; }
QToolTip { color:white; background:#363e45; border:1px solid #596069; }
"""


class Recorder(QWidget):
    def __init__(self, initial=""):
        super().__init__()
        self.setWindowTitle("FM-1 Recorder")
        self.setWindowIcon(QIcon(str(ICON)))
        self.resize(772, 672)
        self.setMinimumWidth(656)
        LIBRARY.mkdir(parents=True, exist_ok=True)
        self.capture = self.player = self.upload = None
        self.closing = self.stopping = False
        self.auto_start = bool(initial)
        self.disconnected = False
        self.target = None
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 18, 23, 18)
        layout.setSpacing(14)

        def row():
            r = QHBoxLayout()
            r.setSpacing(10)
            layout.addLayout(r)
            return r

        def button(r, title, action):
            b = QPushButton(title)
            b.clicked.connect(action)
            r.addWidget(b)
            return b

        top = row()
        mark = QLabel()
        mark.setPixmap(self.windowIcon().pixmap(39, 39))
        top.addWidget(mark)
        top.addWidget(QLabel("FM-1 Recorder", objectName="title"))
        top.addStretch()
        self.sources = QComboBox()
        self.sources.setFixedWidth(235)
        self.sources.currentIndexChanged.connect(self.source_changed)
        top.addWidget(self.sources)
        self.scope = Scope()
        layout.addWidget(self.scope)
        transport = row()
        self.name = QLineEdit(initial)
        self.name.setMaxLength(90)
        self.name.setPlaceholderText("Take name  ·  optional")
        self.name.setAccessibleName("Take name")
        self.name.setMinimumHeight(44)
        self.name.returnPressed.connect(self.toggle)
        transport.addWidget(self.name, 1)
        self.rec = button(transport, "●   Record", self.toggle)
        self.rec.setObjectName("record")
        self.rec.setFixedWidth(178)
        self.status = QLabel("Checking USB inputs…", objectName="hint")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        library = row()
        self.count = QLabel("Takes", objectName="section")
        library.addWidget(self.count)
        library.addStretch()
        button(library, "Open folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(LIBRARY))))
        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setColumnCount(4)
        self.list.setHeaderLabels(["Take", "Recorded", "Duration", "Size"])
        header = self.list.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i, width in enumerate((154, 97, 88), 1):
            header.resizeSection(i, width)
        self.list.setMinimumHeight(130)
        self.list.itemDoubleClicked.connect(self.play)
        self.list.itemSelectionChanged.connect(self.actions)
        layout.addWidget(self.list, 1)
        footer = row()
        self.listen = button(footer, "▶   Play", self.play)
        footer.addStretch()
        self.drive = drive_settings()
        if self.drive:
            button(footer, "Open Drive", lambda: QDesktopServices.openUrl(
                QUrl("https://drive.google.com/drive/folders/" + self.drive[1])))
        self.send = button(footer, "Upload to Drive", self.backup)
        self.send.setVisible(bool(self.drive))
        self.send.setToolTip("Copy the selected FLAC to Takes in your FM-1 Drive folder")
        self.scan = QProcess(self)
        self.scan.finished.connect(self.scanned)
        self.scan.errorOccurred.connect(lambda _: self.say("Cannot read USB inputs. Check pactl.", True))
        self.refresh = QTimer(self)
        self.refresh.timeout.connect(self.detect)
        self.refresh.start(3000)
        self.files()
        self.detect()
        self.actions()

    def say(self, text, error=False):
        self.status.setText(text)
        self.status.setStyleSheet("color:" + (CORAL if error else "#aab5bf"))

    def detect(self):
        if self.scan.state() == QProcess.ProcessState.NotRunning:
            self.scan.start("pactl", ["list", "short", "sources"])

    def scanned(self, code, _):
        lines = bytes(self.scan.readAllStandardOutput()).decode(errors="replace").splitlines()
        if self.capture:
            selected = self.sources.currentData()
            if not self.stopping and selected.startswith("alsa_input.usb-") and (
                    code or not any(s.split()[1:2] == [selected] for s in lines)):
                self.disconnected = True
                self.toggle()
            return
        if self.sources.view().isVisible():
            return
        inputs = [s.split()[1] for s in lines if len(s.split()) > 1 and
                  s.split()[1].startswith("alsa_input.usb-") and
                  not re.search("camera|headphone|headset|webcam|ugreen", s, re.I)]
        preferred = os.getenv("FM1_SRC")
        if preferred:
            inputs = [preferred] + [s for s in inputs if s != preferred]
        if self.sources.count() and [self.sources.itemData(i) for i in range(1, self.sources.count())] == inputs:
            return
        current = self.sources.currentData()
        self.sources.blockSignals(True)
        self.sources.clear()
        self.sources.addItem("Select USB audio" if inputs else "FM-1 disconnected", None)
        for s in inputs:
            self.sources.addItem(device_name(s), s)
        auto = preferred or next((s for s in inputs if device_name(s).startswith("FM-1")), None)
        selected = current if current in inputs else auto
        self.sources.setCurrentIndex(inputs.index(selected)+1 if selected else 0)
        self.sources.blockSignals(False)
        self.source_changed()
        if self.auto_start and selected:
            self.toggle()
        self.auto_start = False

    def source_changed(self):
        source = self.sources.currentData()
        self.sources.setToolTip(source or "Connect the FM-1 over USB")
        if self.disconnected and not source:
            self.actions()
            return
        self.say("Ready  ·  Saves lossless audio in ~/Music/fm1-recordings" if source else
                 "Choose a USB input above." if self.sources.count() > 1 else "Connect your FM-1 over USB to record.")
        self.actions()

    def selected(self):
        item = self.list.currentItem()
        return Path(item.data(0, Qt.ItemDataRole.UserRole)) if item else None

    def files(self):
        self.list.clear()
        for path in sorted(LIBRARY.glob("*.flac"), key=lambda f: f.stat().st_mtime, reverse=True):
            try:
                stamp = datetime.fromtimestamp(path.stat().st_mtime)
                title = path.stem
                match = re.fullmatch(r"(.+)-(\d{8}-\d{6})(?:-\d+)?", title)
                if match:
                    stamp = datetime.strptime(match[2], "%Y%m%d-%H%M%S")
                    title = match[1]
                seconds = length(path)
                item = QTreeWidgetItem([title, stamp.strftime("%d %b %Y  %H:%M"),
                                        clock(seconds) if seconds else "Unfinished",
                                        f"{path.stat().st_size/1048576:.1f} MB"])
                item.setData(0, Qt.ItemDataRole.UserRole, str(path))
                item.setToolTip(0, path.name)
                if not seconds:
                    item.setForeground(2, QColor(CORAL))
                self.list.addTopLevelItem(item)
            except (OSError, ValueError):
                continue
        n = self.list.topLevelItemCount()
        self.count.setText(f"Local takes   ·   {n}")
        if n:
            self.list.setCurrentItem(self.list.topLevelItem(0))

    def actions(self):
        self.rec.setEnabled(not self.stopping and bool(self.capture or self.sources.currentData()))
        self.rec.setText("Finalizing…" if self.stopping else "■   Stop && save" if self.capture else "●   Record")
        self.sources.setEnabled(not self.capture and self.sources.count() > 1)
        self.name.setEnabled(not self.capture)
        self.listen.setEnabled(not self.capture and bool(self.selected()))
        self.listen.setText("■   Stop playback" if self.player else "▶   Play")
        item = self.list.currentItem()
        self.send.setEnabled(bool(item and item.text(2) != "Unfinished") and not self.upload and not self.capture)
        self.send.setText("Uploading…" if self.upload else "Upload to Drive")

    def toggle(self):
        if self.stopping or not self.sources.currentData():
            return
        if self.capture:
            self.stopping = True
            self.actions()
            self.say("Finishing the FLAC file…")
            proc = self.capture
            proc.write(b"q\n")
            QTimer.singleShot(2500, lambda: proc.terminate() if self.capture is proc else None)
            QTimer.singleShot(6500, lambda: proc.kill() if self.capture is proc else None)
            return
        if self.player:
            self.player.terminate()
        self.disconnected = False
        name = re.sub(r"[^\w.-]+", "-", self.name.text().strip()).strip(".-") or "take"
        stem = name + datetime.now().strftime("-%Y%m%d-%H%M%S")
        self.target = LIBRARY / (stem + ".flac")
        i = 1
        while self.target.exists():
            self.target = LIBRARY / f"{stem}-{i}.flac"
            i += 1
        self.scope.reset()
        self.capture = proc = QProcess(self)
        self.errors = ""
        proc.readyReadStandardOutput.connect(self.samples)
        proc.readyReadStandardError.connect(self.diagnostic)
        proc.finished.connect(self.finished)
        proc.errorOccurred.connect(lambda e: self.finished(-1) if e == QProcess.ProcessError.FailedToStart else None)
        self.say("Starting  ·  " + self.target.name)
        self.actions()
        proc.start("ffmpeg", ["-hide_banner", "-loglevel", "warning", "-n", "-stdin",
                   "-f", "pulse", "-sample_rate", str(RATE), "-channels", "2",
                   "-i", self.sources.currentData(), "-map", "0:a", "-c:a", "flac", str(self.target),
                   "-map", "0:a", "-f", "s16le", "-flush_packets", "1", "pipe:1"])

    def samples(self):
        if not self.scope.active and not self.stopping:
            self.say("Recording  ·  " + self.target.name)
            self.scope.active = True
        self.scope.feed(bytes(self.capture.readAllStandardOutput()))

    def diagnostic(self):
        self.errors = (self.errors + bytes(self.capture.readAllStandardError()).decode(errors="replace"))[-1500:]

    def finished(self, code, *_):
        self.diagnostic()
        self.capture.deleteLater()
        self.capture = None
        self.scope.active = False
        self.scope.peaks = [-60, -60]
        self.scope.update()
        try:
            valid = length(self.target) > 0
        except OSError:
            valid = False
        if not valid:
            self.say("Recording incomplete. Check your USB input and free disk space.", True)
        elif self.disconnected or code or not self.stopping:
            self.say("Recording ended early. Check " + self.target.name, True)
        else:
            self.say("Saved  ·  " + self.target.name)
        self.status.setToolTip(self.errors)
        self.stopping = False
        self.files()
        self.actions()
        if self.closing:
            self.close()

    def play(self, *_):
        if self.player:
            self.player.terminate()
            return
        path = self.selected()
        if self.capture or not path:
            return
        self.player = proc = QProcess(self)
        def done(code, *_):
            self.player = None
            proc.deleteLater()
            if not self.capture:
                self.say("Playback unavailable." if code == -1 else "Playback stopped.", code == -1)
            self.actions()
        proc.finished.connect(done)
        proc.errorOccurred.connect(lambda e: done(-1) if e == QProcess.ProcessError.FailedToStart else None)
        proc.start("ffplay", ["-nodisp", "-autoexit", "-loglevel", "error", str(path)])
        self.say("Playing  ·  " + path.name)
        self.actions()

    def backup(self):
        path = self.selected()
        if not self.drive or not path or self.upload or self.capture:
            return
        if not shutil.which("rclone"):
            self.say("Install rclone to upload to Google Drive.", True)
            return
        remote, folder = self.drive
        self.upload = proc = QProcess(self)
        def done(code, *_):
            self.upload = None
            self.send.setToolTip(bytes(proc.readAllStandardError()).decode(errors="replace")[-600:] if code else
                                 "Copy the selected FLAC to your Drive folder")
            proc.deleteLater()
            self.say(("Upload failed. Local file kept  ·  " if code else "In Drive / Takes  ·  ") + path.name, bool(code))
            self.actions()
        proc.finished.connect(done)
        proc.errorOccurred.connect(lambda e: done(-1) if e == QProcess.ProcessError.FailedToStart else None)
        proc.start("rclone", ["copyto", str(path), remote + ":Takes/" + path.name,
                 "--drive-root-folder-id", folder, "--checksum", "--immutable", "--tpslimit", "2"])
        self.say("Uploading  ·  " + path.name)
        self.actions()

    def closeEvent(self, event):
        if self.capture:
            event.ignore()
            self.closing = True
            if not self.stopping:
                self.toggle()
        elif self.upload:
            event.ignore()
            self.closing = False
            self.say("An upload is in progress. Close the window once it finishes.")
        else:
            self.refresh.stop()
            for proc in (self.player, self.scan):
                if proc and proc.state() != QProcess.ProcessState.NotRunning:
                    proc.blockSignals(True)
                    proc.terminate()
                    proc.waitForFinished(1000)
            event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setDesktopFileName("fm1-rec-gui")
    app.setStyle("Fusion")
    window = Recorder(sys.argv[1] if len(sys.argv) > 1 else "")
    # Do not tear down QProcess from inside a pending I/O or timer callback.
    def request_close(*_):
        QTimer.singleShot(0, window.close)

    signal.signal(signal.SIGTERM, request_close)
    signal.signal(signal.SIGINT, request_close)
    heartbeat = QTimer()
    heartbeat.timeout.connect(lambda: None)  # let Python handle signals while Qt is idle
    heartbeat.start(250)
    window.show()
    sys.exit(app.exec())
