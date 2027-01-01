"""Prüft das Datum in der Liste und das Merken gehörter Folgen, beides ohne Fenster."""
import importlib.machinery
import importlib.util
from pathlib import Path

loader = importlib.machinery.SourceFileLoader("hoerstuebchen", str(Path(__file__).with_name("hoerstuebchen.pyw")))
app = importlib.util.module_from_spec(importlib.util.spec_from_loader("hoerstuebchen", loader))
loader.exec_module(app)


def test_german_date():
    assert app.as_date("2026-07-09") == "09.07.2026"
    assert app.as_date("") == ""           # manche Folgen haben keines


def test_heard_once_and_not_endlessly_many(monkeypatch):
    monkeypatch.setattr(app, "MOST_HEARD", 3)
    window = app.App.__new__(app.App)      # ohne Fenster
    window.settings = {"heard": []}
    for number in ("1", "2", "2", "3", "4"):
        window.remember_heard({"id": number})
    assert window.settings["heard"] == ["2", "3", "4"]
