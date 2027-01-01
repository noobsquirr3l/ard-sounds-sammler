"""Prüft, dass die App nur einmal startet und die Sperre mit ihr verschwindet, auch nach einem Absturz."""
import importlib.machinery
import importlib.util
import subprocess
import sys
from pathlib import Path

PROGRAM = str(Path(__file__).with_name("hoerstuebchen.pyw"))
loader = importlib.machinery.SourceFileLoader("hoerstuebchen", PROGRAM)
app = importlib.util.module_from_spec(importlib.util.spec_from_loader("hoerstuebchen", loader))
loader.exec_module(app)

OTHER = """
import importlib.machinery, importlib.util, pathlib, sys
loader = importlib.machinery.SourceFileLoader("hoerstuebchen", sys.argv[1])
app = importlib.util.module_from_spec(importlib.util.spec_from_loader("hoerstuebchen", loader))
loader.exec_module(app)
app.LOCK_FILE = pathlib.Path(sys.argv[2])
lock = app.lock_instance()
print("frei" if lock else "belegt", flush=True)
sys.stdin.read()
"""


def start_other(lock_file):
    process = subprocess.Popen([sys.executable, "-c", OTHER, PROGRAM, str(lock_file)], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, universal_newlines=True)
    return process, process.stdout.readline().strip()


def test_only_one_instance(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "LOCK_FILE", tmp_path / "lock")
    first, answer = start_other(app.LOCK_FILE)
    assert answer == "frei"
    assert app.lock_instance() is None
    first.kill()                           # Absturz
    first.wait()
    lock = app.lock_instance()
    assert lock
    second, answer = start_other(app.LOCK_FILE)
    second.kill()
    second.wait()
    assert answer == "belegt"
    lock.close()
    assert app.lock_instance()


def test_starts_anyway_when_lock_cannot_be_written(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "LOCK_FILE", tmp_path / "gibt es nicht" / "lock")
    assert app.lock_instance()


def test_second_start_is_silent(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(app, "LOCK_FILE", tmp_path / "lock")
    monkeypatch.setattr(app.sys, "argv", ["hoerstuebchen"])
    monkeypatch.setattr(app.tk, "Tk", lambda **options: 1 / 0)      # es darf kein Fenster entstehen
    lock = app.lock_instance()
    app.main()
    lock.close()
    assert capsys.readouterr() == ("", "")
