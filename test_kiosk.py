import importlib.machinery
import importlib.util
from pathlib import Path

import pytest

loader = importlib.machinery.SourceFileLoader("hoerstuebchen", str(Path(__file__).with_name("hoerstuebchen.pyw")))
app = importlib.util.module_from_spec(importlib.util.spec_from_loader("hoerstuebchen", loader))
loader.exec_module(app)


@pytest.mark.parametrize("content, expected", [
    ("kiosk=1", True),
    ("# Netbook\n\n Kiosk = 1 \r\n", True),
    ("kiosk=0", False),
    ("#kiosk=1", False),
    ("kiosk", False),
    ("", False),
    (None, False),                         # keine Datei: normale App
])
def test_kiosk_only_when_switched_on(tmp_path, monkeypatch, content, expected):
    monkeypatch.setattr(app.sys, "platform", "linux")
    monkeypatch.setattr(app, "KIOSK_FILE", tmp_path / "kiosk.conf")
    if content is not None:
        app.KIOSK_FILE.write_bytes(content.encode())
    assert app.is_kiosk() is expected
