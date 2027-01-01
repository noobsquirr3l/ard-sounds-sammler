import importlib.machinery
import importlib.util
from pathlib import Path

loader = importlib.machinery.SourceFileLoader("hoerstuebchen", str(Path(__file__).with_name("hoerstuebchen.pyw")))
app = importlib.util.module_from_spec(importlib.util.spec_from_loader("hoerstuebchen", loader))
loader.exec_module(app)


def episodes(letters):
    return [{"id": letter, "title": letter, "image": None if letter == "a" else "bild-" + letter} for letter in letters]


def ids(found):
    return "".join(episode["id"] for episode in found)


def test_adding_keeps_order_and_skips_known():
    playlist = app.new_playlist("Abends")
    assert app.is_playlist(playlist) and not app.is_playlist(None) and not app.is_playlist({"id": "urn:ard:show:1"})
    assert app.add_to_playlist(playlist, episodes("ab")) == 2
    assert app.add_to_playlist(playlist, episodes("bc")) == 1
    assert ids(playlist["episodes"]) == "abc"
    assert (playlist["count"], playlist["image"]) == (3, "bild-b")


def test_moving():
    assert ids(app.moved(episodes("abcd"), {"c"}, -1)) == "acbd"
    assert ids(app.moved(episodes("abcd"), {"b", "c"}, 1)) == "adbc"
    assert ids(app.moved(episodes("abcd"), {"b", "c"}, -1)) == "bcad"
    assert ids(app.moved(episodes("abcd"), {"a", "b"}, -1)) == "abcd"    # schon oben
    assert ids(app.moved(episodes("abcd"), {"d"}, 1)) == "abcd"          # schon unten


def test_off_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "SETTINGS_FILE", tmp_path / "fehlt.json")
    monkeypatch.setattr(app, "OLD_SETTINGS_FILE", tmp_path / "fehlt-auch.json")
    settings = app.load_settings()
    assert settings["use_playlists"] is False and settings["playlists"] == []


def test_settings_of_old_name_are_taken_over(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "SETTINGS_FILE", tmp_path / "neu.json")
    monkeypatch.setattr(app, "OLD_SETTINGS_FILE", tmp_path / "alt.json")
    app.OLD_SETTINGS_FILE.write_text('{"folder": "/alt"}')
    assert app.load_settings()["folder"] == "/alt"
    app.SETTINGS_FILE.write_text('{"folder": "/neu"}')
    assert app.load_settings()["folder"] == "/neu"
