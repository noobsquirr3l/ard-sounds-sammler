"""Prüft, wie Empfehlungen aus der Startseite von ARD Sounds gelesen werden."""
import importlib.machinery
import importlib.util
import json
from pathlib import Path

loader = importlib.machinery.SourceFileLoader("hoerstuebchen", str(Path(__file__).with_name("hoerstuebchen.pyw")))
app = importlib.util.module_from_spec(importlib.util.spec_from_loader("hoerstuebchen", loader))
loader.exec_module(app)


def page(widgets):
    data = {"props": {"pageProps": {"initialData": {"widgets": widgets}}}}
    return '<html><script id="__NEXT_DATA__" type="application/json">' + json.dumps(data) + "</script></html>"


def widget(kind, *targets):
    return {"widgetType": kind, "teasers": [{"target": {"pageId": target}} for target in targets]}


def test_stage_first_then_shows_without_duplicates():
    widgets = [widget("swiperTeaserWidget", "urn:ard:show:c", "urn:ard:page:x", "urn:ard:episode:news"),
               widget("stageTeaserWidget", "urn:ard:episode:a", "urn:ard:show:b"),
               widget("swiperTeaserWidget", "urn:ard:show:b", "urn:ard:show:d"),
               {"widgetType": "recentSwiperClientWidget"}, {"widgetType": "x", "teasers": [{"target": None}]}]
    assert app.advertised_targets(page(widgets)) == [
        "urn:ard:episode:a", "urn:ard:show:b", "urn:ard:show:c", "urn:ard:show:d"]


def test_rebuilt_home_page_gives_empty_list(monkeypatch):
    class Response:
        def __init__(self, text): self.text = text
        def __enter__(self): return self
        def __exit__(self, *details): return False
        def read(self): return self.text.encode()
    broken = '<script id="__NEXT_DATA__">{}</script>'
    for text in ("<html>ganz neu</html>", broken, broken.format("kein json"), broken.format('{"props": {}}')):
        monkeypatch.setattr(app, "open_url", lambda url, text=text: Response(text))
        assert list(app.recommended_shows()) == []


def test_first_show_comes_before_the_others_are_asked_for(monkeypatch):
    class Response:
        def __enter__(self): return self
        def __exit__(self, *details): return False
        def read(self): return page([widget("stageTeaserWidget", *("urn:ard:show:" + name for name in "abcd"))]).encode()
    asked = []

    def find_shows(target):
        asked.append(target[-1])
        if target.endswith("a"):
            raise OSError("fehlt gerade")
        name = "b" if target.endswith("c") else target[-1]             # c führt zur selben Sendung wie b
        return [{"id": name, "count": 1}]
    monkeypatch.setattr(app, "open_url", lambda url: Response())
    monkeypatch.setattr(app, "find_shows", find_shows)
    asked_before_others = []
    shows = app.recommended_shows(lambda: asked_before_others.extend(asked))
    assert next(shows)["id"] == "b" and asked == ["a", "b"]
    assert [show["id"] for show in shows] == ["d"]
    assert asked_before_others == ["a", "b"]
