"""Prüft das Spulen über die Verbindung zu mpv. Statt mpv antwortet hier ein kleines Python-Programm."""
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

FAKE = """
import json, socket, sys
address = next(a for a in sys.argv if a.startswith("--input-ipc-server=")).split("=", 1)[1]
server = socket.socket(socket.AF_UNIX); server.bind(address); server.listen(1)
connection, _ = server.accept()
command = json.loads(connection.makefile().readline())
print("POS", command["command"][1], "100", flush=True)
connection.sendall(b'{"event": "seek"}\\n')
connection.sendall(json.dumps({"request_id": command["request_id"], "error": sys.argv[1]}).encode() + b"\\n")
server.accept()
"""


@pytest.mark.skipif(sys.platform == "win32", reason="dort startet die App mpv zum Spulen neu")
@pytest.mark.parametrize("answer, done", [("success", True), ("error running command", False)])
def test_seek_waits_for_confirmation(answer, done, monkeypatch):
    monkeypatch.setattr(app, "PLAYER", [sys.executable, "-c", FAKE, answer])
    positions, ended = [], threading.Event()
    player = app.Player("folge.mp3", 0, lambda *position: positions.append(position), lambda *result: ended.set())
    deadline = time.time() + 10
    while not os.path.exists(player.address) and time.time() < deadline:
        time.sleep(0.02)
    time.sleep(0.1)
    assert player.seek(42.7) is done
    player.stop()
    assert ended.wait(3)
    assert positions == [(42, 100.0)]
    assert not os.path.exists(player.folder)


@pytest.mark.skipif(sys.platform == "win32", reason="dort startet die App mpv zum Spulen neu")
def test_seek_without_connection_fails_quietly(monkeypatch):
    monkeypatch.setattr(app, "PLAYER", ["sh", "-c", "exec sleep 30", "sh"])
    player = app.Player("folge.mp3", 0, lambda *position: None, lambda *result: None)
    assert player.seek(10) is False
    player.stop()
