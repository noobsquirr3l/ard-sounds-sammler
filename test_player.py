"""Prüft, dass Stopp den Spieler wirklich beendet. Statt mpv läuft ein kleines Shell-Skript."""
import importlib.machinery
import importlib.util
import os
import sys
import threading
import time
from pathlib import Path

import pytest

loader = importlib.machinery.SourceFileLoader("hoerstuebchen", str(Path(__file__).with_name("hoerstuebchen.pyw")))
app = importlib.util.module_from_spec(importlib.util.spec_from_loader("hoerstuebchen", loader))
loader.exec_module(app)


def is_running(pid):
    try:
        return Path("/proc/{}/stat".format(pid)).read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="nutzt /proc")
@pytest.mark.parametrize("script", [
    "echo $$ > {pid}; exec sleep 30",                        # normal
    "trap '' TERM; echo $$ > {pid}; exec sleep 30",          # SIGTERM wird ignoriert
    "sleep 30 & echo $! > {pid}; wait",                      # Startskript mit Kindprozess
    "trap '' TERM; sleep 30 & echo $! > {pid}; wait; wait",  # beides
])
def test_stop_ends_player(script, tmp_path, monkeypatch):
    pid_file = tmp_path / "pid"
    monkeypatch.setattr(app, "PLAYER", ["sh", "-c", script.format(pid=pid_file), "sh"])
    ended = threading.Event()
    player = app.Player("folge.mp3", 0, lambda *position: None, lambda *result: ended.set())
    deadline = time.time() + 5
    while not (pid_file.exists() and pid_file.read_text().strip()) and time.time() < deadline:
        time.sleep(0.02)
    pid = int(pid_file.read_text())
    assert is_running(pid) and os.getpgid(pid) != os.getpgid(0)
    player.stop()
    assert ended.wait(3)
    time.sleep(0.6)
    assert not is_running(pid)
