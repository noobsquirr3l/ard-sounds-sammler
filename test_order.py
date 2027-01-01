"""Prüft die Reihenfolge an echten Titelmustern aus ARD Sounds."""
import importlib.machinery
import importlib.util
from pathlib import Path

loader = importlib.machinery.SourceFileLoader("hoerstuebchen", str(Path(__file__).with_name("hoerstuebchen.pyw")))
app = importlib.util.module_from_spec(importlib.util.spec_from_loader("hoerstuebchen", loader))
loader.exec_module(app)


def order(entries):
    episodes = [{"title": title, "published": published} for published, title in entries]
    return [episode["title"] for episode in app.in_listening_order(episodes)]


def test_series_published_backwards():
    entries = [("2022-03-04T08:16", "The Cruise (1/3): A"), ("2022-03-04T08:14", "The Cruise (2/3): B"),
               ("2022-03-04T08:12", "The Cruise (3/3): C")]
    expected = [title for _, title in entries]
    assert order(entries) == expected


def test_series_stays_together_between_single_episodes():
    entries = [("2026-01-01", "Davor"), ("2026-01-02", "Timm Thaler (1/2)"), ("2026-01-03", "Dazwischen"),
               ("2026-01-04", "Timm Thaler (2/2)"), ("2026-01-05", "Danach")]
    assert order(entries) == ["Danach", "Timm Thaler (1/2)", "Timm Thaler (2/2)", "Dazwischen", "Davor"]


def test_same_time_and_different_subtitles():
    entries = [("2026-10-21", "Der Kopflose Reiter – Der Fluch (3/3)"),
               ("2026-10-21", "Der Kopflose Reiter - Hans Jagenteufel (1/3)"),
               ("2026-10-21", "Der Kopflose Reiter – Die Moosleute (2/3)")]
    assert [title[-4] for title in order(entries)] == ["1", "2", "3"]


def test_every_part_with_its_own_title():
    entries = [("2026-05-20", "Der Gedanken-Knacker (7/9)"), ("2025-04-12", "Totale Krise (5/9)"),
               ("2025-04-12", "Der Meisterdieb (3/9)")]
    assert order(entries) == ["Der Meisterdieb (3/9)", "Totale Krise (5/9)", "Der Gedanken-Knacker (7/9)"]


def test_seasons_and_double_parts():
    entries = [("2023-07-07", "CLUB (S03E02): B"), ("2023-07-06", "CLUB (S03E01): A"),
               ("2024-07-17", "CLUB (S04E02): D"), ("2024-07-16", "CLUB (S04E01): C")]
    assert [title[-1] for title in order(entries)] == ["A", "B", "C", "D"]
    double = [("2026-07-19", "Schatzinsel (Teil 5+6)"), ("2026-07-12", "Schatzinsel (Teil 3+4)")]
    assert order(double) == ["Schatzinsel (Teil 3+4)", "Schatzinsel (Teil 5+6)"]


def test_repeated_series_and_numbers_that_are_no_parts():
    entries = [("2020-01-01", "Dracula (1/2)"), ("2020-01-02", "Dracula (2/2)"),
               ("2024-01-01", "Dracula (1/2)"), ("2024-01-02", "Dracula (2/2)")]
    assert order(entries) == ["Dracula (1/2)", "Dracula (2/2)"] * 2
    assert app.part_of("Der tragische Flug 93 (9/11 Deep Dive 3)") is None
    assert app.part_of("40 Jahre Tschernobyl") is None
