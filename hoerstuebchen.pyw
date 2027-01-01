#!/usr/bin/env python3
"""Hörstübchen: Podcasts aus ARD Sounds suchen, hören und speichern. Kein Angebot der ARD.

Ab Python 3.7, für kleine Rechner (1024x600). Braucht nur die Standardbibliothek;
mit Pillow werden zusätzlich Titelbilder angezeigt, mit mpv spielt es Folgen
nacheinander ab.
"""
import argparse
import io
import json
import os
import queue
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from tkinter import filedialog, font, messagebox, simpledialog, ttk

try:
    from PIL import Image, ImageTk
except ImportError:  # dann eben ohne Titelbilder
    Image = ImageTk = None

VERSION = "Entwicklung"    # die echte Nummer trägt build_deb.py beim Bauen des Pakets ein
API = "https://api.ardaudiothek.de/"
HOME_PAGE = "https://www.ardsounds.de/"
RECOMMENDED_COUNT = 20
CHECK_HOST = "www.ardsounds.de"    # Ziel der Internet-Anzeige
CHECK_INTERVAL = 10                # Sekunden; nach einem Fehlschlag wird schneller nachgefragt
SETTINGS_FILE = Path.home() / ".hoerstuebchen.json"
OLD_SETTINGS_FILE = Path.home() / ".ard-sounds-sammler.json"    # so hieß die App bis Version 1.15
LOCK_FILE = Path.home() / ".hoerstuebchen.lock"    # gesperrt, solange die App offen ist
PAGE_SIZE = 100
TIMEOUT = 30
BLOCK_SIZE = 64 * 1024
ICON_SIZE = 36         # Titelbild in der Sendungsliste
PRELOADED_COVERS = 15
SEEK_KNOB = 26         # Breite des Schiebers in der Spulleiste
COVER_SIZE = 80        # Titelbild neben der Beschreibung
START_LIMIT = 10       # Sekunden, die weniger Wichtiges beim Start höchstens auf Wichtigeres wartet
SAVE_INTERVAL = 30     # Sekunden zwischen zwei Sicherungen der Hörposition
MOST_HEARD = 3000      # so viele gehörte Folgen merkt sich die App
SEEK_MARGIN = 10       # so weit vor dem Ende hört die Spulleiste auf, sonst gälte die Folge sofort als gehört
PLAYER = ["mpv", "--no-video", "--no-ytdl", "--no-resume-playback", "--input-terminal=no",
          "--msg-level=all=error,statusline=status", "--term-status-msg=POS ${=time-pos} ${=duration}"]
# "now" statt "0": Das shutdown von runit (Standard bei antiX) kennt keine andere Zeitangabe.
# Braucht eine sudo-Regel für genau diesen Befehl, siehe README.
POWER_OFF = ["sudo", "-n", "/usr/sbin/shutdown", "-h", "now"]
# Mit der Zeile kiosk=1 darin gibt es zusätzlich "Ausschalten" und automatische Systemupdates, siehe README.
KIOSK_FILE = Path.home() / ".hoerstuebchen.conf"
SYSTEM_UPDATE = ["sudo", "-n", "/usr/lib/hoerstuebchen/system-update"]
UPDATE_DELAY = 20      # Sekunden nach dem Start, damit die App zuerst fertig lädt
RESTART_AFTER = 60     # Sekunden ohne Eingabe, bevor sich die App nach einem Update neu startet
PROGRAM = Path(__file__).resolve()
RESTARTED = "HOERSTUEBCHEN_RESTARTED"
# Farben, die nicht aus dem Thema des Fensters kommen
LIGHT = {"online": "#1b6e1b", "offline": "#b00000", "empty_cover": "#c8c4bc", "playing": "#cfe0f7"}
DARK = {"online": "#7ed67e", "offline": "#ff8a80", "empty_cover": "#45484e", "playing": "#24405f",
        "page": "#24262a", "field": "#1a1b1e", "ink": "#e8e8e8", "faint": "#8a8d93", "button": "#3a3d43",
        "hover": "#4a4e56", "border": "#55585f", "chosen": "#2f5d9e"}
KNOWN_SUFFIXES = {".mp3", ".m4a", ".mp4", ".aac", ".ogg", ".opus", ".wav"}


# ---------------------------------------------------------------- ARD und Dateien

class Cancelled(Exception):
    """Die Nutzerin hat Stopp gedrückt."""


def open_url(url):
    if not url.startswith(("https://", "http://")):
        raise ValueError("Unerwartete Adresse: " + url)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (podcast client)"})
    return urllib.request.urlopen(request, timeout=TIMEOUT)


def ask_api(path, **parameters):
    with open_url(API + path + "?" + urllib.parse.urlencode(parameters)) as response:
        return json.load(response).get("data") or {}


def image_of(node):
    image = node.get("image") or {}
    return image.get("url1X1") or image.get("url")


loaded_covers = {}         # (Adresse, Größe) -> Bild, wenige MB


def load_cover(image_url, size):
    """Holt ein Titelbild in kleiner Auflösung und bringt es auf size x size Punkte."""
    known = loaded_covers.get((image_url, size))
    if known:
        return known
    # ARD liefert feste Stufen; 48 und 96 sind die kleinsten, die reichen.
    with open_url(image_url.replace("{width}", "48" if size <= 48 else "96")) as response:
        picture = Image.open(io.BytesIO(response.read()))
    picture = picture.convert("RGB")
    picture.thumbnail((size, size))
    if len(loaded_covers) >= 300:
        loaded_covers.clear()
    loaded_covers[image_url, size] = picture
    return picture


def cover_at_once(image_url, show_url):
    """Bestes Bild, das schon da ist: das gesuchte, sonst das der Sendung, notfalls deren kleines vergrößert."""
    ready = loaded_covers.get((image_url, COVER_SIZE)) or loaded_covers.get((show_url, COVER_SIZE))
    small = loaded_covers.get((show_url, ICON_SIZE))
    return ready or (small and small.resize((COVER_SIZE, COVER_SIZE)))


def cover_url_of_show(show):
    """Früher gemerkte Sendungen kennen Bild und Beschreibung noch nicht; dann einmal nachfragen."""
    if "image" not in show or "synopsis" not in show:
        answer = ask_api("programsets/" + show["id"], order="desc", offset=0, limit=1)
        show["image"] = image_of(answer.get("programSet") or {})
        show["synopsis"] = (answer.get("programSet") or {}).get("synopsis") or ""
    return show["image"]


def as_show(node):
    return {"id": str(node["id"]), "title": node.get("title") or "Ohne Titel",
            "count": node.get("numberOfElements") or 0, "image": image_of(node),
            "synopsis": node.get("synopsis") or ""}


def find_shows(text):
    """Sucht Sendungen; versteht auch eingefügte Links von ardsounds.de."""
    link = re.search(r"urn:ard:(show|episode):[0-9a-f]+", urllib.parse.unquote(text))
    if link and link.group(1) == "show":
        show = ask_api("programsets/" + link.group(0), order="desc", offset=0, limit=1).get("programSet")
        return [as_show(show)] if show else []
    if link:
        item = ask_api("items/" + link.group(0)).get("item") or {}
        return [as_show(item["programSet"])] if item.get("programSet") else []
    search = ask_api("search/programsets", query=text, offset=0, limit=50).get("search") or {}
    return [as_show(node) for node in (search.get("programSets") or {}).get("nodes") or []]


def is_online():
    """Lässt sich eine Verbindung zu ARD Sounds aufbauen? Es werden keine Daten übertragen."""
    try:
        socket.create_connection((CHECK_HOST, 443), timeout=5).close()
        return True
    except OSError:
        return False


def is_kiosk():
    """Steht kiosk=1 in der Kiosk-Datei? Sonst ist dies eine ganz normale App."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        lines = KIOSK_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    settings = dict(line.replace(" ", "").lower().split("=", 1) for line in lines if "=" in line)
    return settings.get("kiosk") == "1"


def package_manager_running():
    """Läuft gerade apt oder dpkg, egal von wem gestartet?"""
    for folder in os.listdir("/proc"):
        if folder.isdigit():
            try:
                with open("/proc/{}/comm".format(folder)) as name:
                    if name.read().strip() in ("apt", "apt-get", "dpkg"):
                        return True
            except OSError:  # inzwischen beendet
                continue
    return False


def advertised_targets(page):
    """Liest aus der Startseite von ARD Sounds, was dort beworben wird: große Bühne zuerst, dann Sendungen."""
    data = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.DOTALL)
    if not data:
        return []
    widgets = json.loads(data.group(1))["props"]["pageProps"]["initialData"].get("widgets") or []
    targets = []
    for on_stage in (True, False):
        for widget in widgets:
            if (widget.get("widgetType") == "stageTeaserWidget") != on_stage:
                continue
            for teaser in widget.get("teasers") or []:
                target = (teaser.get("target") or {}).get("pageId") or ""
                if re.match(r"urn:ard:show:" if not on_stage else r"urn:ard:(show|episode):", target):
                    targets.append(target)
    return list(dict.fromkeys(targets))


def recommended_shows(after_first=lambda: None):
    """Liefert die beworbenen Sendungen, sobald sie da sind. Baut die ARD ihre Seite um, kommt einfach nichts.

    Die erste wird allein geholt, damit sie so früh wie möglich kommt. Vor den übrigen läuft after_first().
    """
    with open_url(HOME_PAGE) as response:
        page = response.read().decode("utf-8", "replace")
    try:
        targets = advertised_targets(page)[:RECOMMENDED_COUNT + 5]   # Vorrat, denn Folgen können dieselbe Sendung meinen
    except (ValueError, KeyError, TypeError, AttributeError):
        return
    known = set()

    def look_up(target):
        try:
            return find_shows(target)
        except Exception:  # eine fehlende Empfehlung ist keine Meldung wert
            return []

    def new_ones(shows):
        for show in shows:
            if show["count"] and show["id"] not in known and len(known) < RECOMMENDED_COUNT:
                known.add(show["id"])
                yield show
    while targets and not known:
        yield from new_ones(look_up(targets.pop(0)))
    after_first()
    with ThreadPoolExecutor(4) as pool:
        for shows in pool.map(look_up, targets):
            yield from new_ones(shows)


def as_episode(node, show_title):
    audios = node.get("audios") or []
    links = [audio["downloadUrl"] for audio in audios if audio.get("downloadUrl")]
    streams = [audio["url"] for audio in audios if audio.get("url")]
    return {"id": str(node["id"]), "title": node.get("title") or "Ohne Titel",
            "published": node.get("publicationStartDateAndTime") or "",
            "date": (node.get("publicationStartDateAndTime") or "")[:10],
            "minutes": round((node.get("duration") or 0) / 60),
            "synopsis": node.get("synopsis") or "", "image": image_of(node),
            "url": links[0] if links else None,
            "stream": (streams or links or [None])[0], "show": show_title}


def episode_pages(show):
    """Liefert die Folgen seitenweise, neueste zuerst."""
    offset = 0
    while True:
        answer = ask_api("programsets/" + show["id"], order="desc", offset=offset, limit=PAGE_SIZE)
        nodes = ((answer.get("programSet") or {}).get("items") or {}).get("nodes") or []
        yield [as_episode(node, show["title"]) for node in nodes]
        if len(nodes) < PAGE_SIZE:
            return
        offset += PAGE_SIZE


def part_of(title):
    """Liest Teilangaben aus dem Titel: (Reihe, Gesamtzahl, Teil) oder None.

    Bei Staffeln steht statt der Gesamtzahl "Staffeln" und als Teil (Staffel, Folge).
    """
    season = re.search(r"\bS(\d+)\s*E(\d+)\b", title, re.IGNORECASE)
    if season:
        return title[:season.start()], "Staffeln", (int(season.group(1)), int(season.group(2)))
    of_total = re.search(r"\((?:Teil|Folge)?\s*(\d+)\s*(?:/|von)\s*(\d+)\)", title, re.IGNORECASE)
    if of_total and 1 <= int(of_total.group(1)) <= int(of_total.group(2)):
        return title[:of_total.start()], int(of_total.group(2)), int(of_total.group(1))
    single = re.search(r"\((?:Teil\s*)?(\d{1,2})(?:\s*\+\s*\d+)?\)|\bTeil\s+(\d+)", title, re.IGNORECASE)
    if single and title[:single.start()].strip():
        return title[:single.start()], None, int(single.group(1) or single.group(2))
    return None


def collect_series(entries, key_of):
    """Fasst Teile mit gleichem Schlüssel zusammen; ein doppelter Teil beginnt eine neue Reihe."""
    series, open_series = [], {}
    for entry in entries:
        key = key_of(entry)
        current = open_series.get(key)
        if current is None or any(known["part"] == entry["part"] for known in current):
            current = open_series[key] = []
            series.append(current)
        current.append(entry)
    return series


def in_listening_order(episodes):
    """Neuestes zuerst, aber Mehrteiler und Staffeln bleiben zusammen und laufen 1, 2, 3 …

    Das Datum allein genügt nicht: Die ARD stellt manche Reihen rückwärts oder zeitgleich ein.
    """
    blocks, parts = [], []
    for episode in sorted(episodes, key=lambda episode: episode["published"]):
        found = part_of(episode["title"])
        if found:
            name = re.sub(r"\W+", " ", found[0]).strip().lower()
            parts.append({"name": name, "total": found[1], "part": found[2], "episode": episode})
        else:
            blocks.append([episode])

    # Erst gleicher Name, dann ähnlicher Anfang, zuletzt nur gleiche Gesamtzahl
    # (manche Reihen geben jedem Teil einen eigenen Titel).
    for key_of, smallest in ((lambda entry: (entry["name"], entry["total"]), 2),
                             (lambda entry: (entry["name"][:10], entry["total"]), 2),
                             (lambda entry: entry["total"] or entry["name"], 3)):
        leftover = []
        for series in collect_series(parts, key_of):
            if len(series) >= smallest:
                series.sort(key=lambda entry: entry["part"])
                blocks.append([entry["episode"] for entry in series])
            else:
                leftover.extend(series)
        parts = sorted(leftover, key=lambda entry: entry["episode"]["published"])
    blocks.extend([entry["episode"]] for entry in parts)

    blocks.sort(key=lambda block: max(episode["published"] for episode in block), reverse=True)
    return [episode for block in blocks for episode in block]


def safe_name(text, max_bytes=150):
    """Name, der auch auf USB-Sticks (FAT) und unter Windows gültig ist."""
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    text = text.encode("utf-8")[:max_bytes].decode("utf-8", "ignore").strip(" .")
    return text or "Ohne Titel"


def episode_path(folder, episode):
    suffix = os.path.splitext(urllib.parse.urlsplit(episode["url"] or "").path)[1].lower()
    if suffix not in KNOWN_SUFFIXES:
        suffix = ".mp3"
    name = "{} {} [{}]{}".format(episode["date"], safe_name(episode["title"]), episode["id"], suffix)
    return Path(folder) / safe_name(episode["show"], 100) / name.strip()


def download(url, target, on_progress, cancelled):
    """Lädt in eine .part-Datei; erst die vollständige Datei bekommt den richtigen Namen."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    try:
        with open_url(url) as response, open(partial, "wb") as output:
            total = int(response.headers.get("Content-Length") or 0)
            received = 0
            while True:
                if cancelled():
                    raise Cancelled()
                block = response.read(BLOCK_SIZE)
                if not block:
                    break
                output.write(block)
                received += len(block)
                on_progress(received, total)
        if not received or (total and received != total):
            raise OSError("Die Übertragung ist abgebrochen.")
        os.replace(partial, target)
    finally:
        if partial.exists():
            partial.unlink()


def explain(error):
    if isinstance(error, urllib.error.HTTPError):
        return "ARD Sounds antwortet mit Fehler {}.".format(error.code)
    if isinstance(error, urllib.error.URLError):
        return "Keine Verbindung zu ARD Sounds. Ist das Internet an? ({})".format(error.reason)
    return str(error) or type(error).__name__


def open_with_desktop(path):
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def as_date(iso_date):
    """2026-07-09 -> 09.07.2026"""
    return ".".join(reversed(iso_date.split("-")))


def as_clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return "{}:{:02}:{:02}".format(hours, minutes, seconds) if hours else "{}:{:02}".format(minutes, seconds)


class Player:
    """Spielt eine Folge mit mpv und meldet Position und Ende."""

    def __init__(self, source, start, on_position, on_end):
        # Windows: kein Konsolenfenster. Sonst: eigene Prozessgruppe, damit stop() alles erwischt.
        options = {"creationflags": 0x08000000} if sys.platform == "win32" else {"start_new_session": True}
        # Über diese Verbindung wird gespult. Unter Windows gibt es sie so nicht, dann startet die App mpv neu.
        self.folder = tempfile.mkdtemp(prefix="hoerstuebchen-") if hasattr(socket, "AF_UNIX") else None
        self.address = os.path.join(self.folder, "mpv") if self.folder else None
        control = ["--input-ipc-server=" + self.address] if self.address else []
        self.process = subprocess.Popen(
            PLAYER + control + ["--start={}".format(int(start)), "--", str(source)], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
            encoding="utf-8", errors="replace", **options)
        threading.Thread(target=self.watch, args=(on_position, on_end), daemon=True).start()

    def watch(self, on_position, on_end):
        last_second, last_error = -1, ""
        for line in self.process.stdout:
            position = re.match(r"POS ([\d.]+) ([\d.]+)?", line)
            if position:
                if int(float(position.group(1))) != last_second:
                    last_second = int(float(position.group(1)))
                    on_position(last_second, float(position.group(2) or 0))
            elif line.strip() and not line.startswith("POS"):
                last_error = line.strip()
        exit_code = self.process.wait()
        self.clean_up()
        on_end(exit_code, last_error)

    def seek(self, seconds):
        """Springt an eine Stelle. False, wenn mpv das nicht bestätigt; nicht im Fenster-Thread aufrufen."""
        if not self.address:
            return False
        try:
            with socket.socket(socket.AF_UNIX) as connection:
                connection.settimeout(3)
                connection.connect(self.address)
                connection.sendall(json.dumps(
                    {"command": ["seek", int(seconds), "absolute"], "request_id": 1}).encode() + b"\n")
                for line in connection.makefile(encoding="utf-8"):      # dazwischen kommen auch andere Meldungen
                    answer = json.loads(line)
                    if answer.get("request_id") == 1:
                        return answer.get("error") == "success"
        except (OSError, ValueError):
            pass
        return False

    def clean_up(self):
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)

    def stop(self):
        """Beendet mpv sicher, auch wenn es SIGTERM ignoriert oder hinter einem Startskript steckt."""
        if self.process.poll() is not None:
            return
        if sys.platform == "win32":
            self.process.terminate()
            return
        self.signal_group(signal.SIGTERM)
        # Kein Daemon: Beim Schließen der App soll das Nachfassen noch stattfinden.
        threading.Thread(target=self.make_sure).start()

    def make_sure(self):
        time.sleep(0.5)
        self.signal_group(signal.SIGKILL)
        self.clean_up()

    def signal_group(self, number):
        try:
            os.killpg(self.process.pid, number)
        except (ProcessLookupError, PermissionError):  # schon beendet
            pass


def load_settings():
    settings = {"folder": str(Path.home() / "Podcasts"), "favourites": [], "positions": {},
                "use_playlists": False, "playlists": [], "heard": []}
    source = SETTINGS_FILE if SETTINGS_FILE.exists() else OLD_SETTINGS_FILE
    try:
        settings.update(json.loads(source.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return settings


# ---------------------------------------------------------------- Playlists

# Eine Playlist sieht aus wie eine Sendung, bringt ihre Folgen aber selbst mit. So gelten
# Abspielen, Weiterhören und Laden für beide.

def new_playlist(title):
    return {"id": "playlist:" + uuid.uuid4().hex, "title": title, "count": 0, "image": None,
            "synopsis": "", "episodes": []}


def is_playlist(show):
    return show is not None and show["id"].startswith("playlist:")


def set_playlist_episodes(playlist, episodes):
    playlist["episodes"] = list(episodes)
    playlist["count"] = len(playlist["episodes"])
    playlist["image"] = next((episode["image"] for episode in playlist["episodes"] if episode.get("image")), None)


def add_to_playlist(playlist, episodes):
    """Hängt die Folgen hinten an und liefert, wie viele wirklich neu waren."""
    known = {episode["id"] for episode in playlist["episodes"]}
    fresh = [episode for episode in episodes if episode["id"] not in known]
    set_playlist_episodes(playlist, playlist["episodes"] + fresh)
    return len(fresh)


def moved(episodes, chosen_ids, step):
    """Schiebt die gewählten Folgen um einen Platz nach oben (step -1) oder unten (step 1)."""
    ordered = list(episodes) if step < 0 else list(reversed(episodes))
    for index in range(1, len(ordered)):
        if ordered[index]["id"] in chosen_ids and ordered[index - 1]["id"] not in chosen_ids:
            ordered[index - 1], ordered[index] = ordered[index], ordered[index - 1]
    return ordered if step < 0 else list(reversed(ordered))


# ---------------------------------------------------------------- Fenster

def use_dark_theme(root, style):
    """Färbt alles dunkel. Nur "clam" lässt sich ganz umfärben, deshalb gilt es dann auch unter Windows und macOS."""
    style.theme_use("clam")
    page, field, ink, button = DARK["page"], DARK["field"], DARK["ink"], DARK["button"]
    hover, border, faint, chosen = DARK["hover"], DARK["border"], DARK["faint"], DARK["chosen"]
    style.configure(".", background=page, foreground=ink, fieldbackground=field, troughcolor=field, bordercolor=border,
                    lightcolor=button, darkcolor=button, selectbackground=chosen, selectforeground=ink,
                    insertcolor=ink, arrowcolor=ink)
    style.map(".", foreground=[("disabled", faint)], background=[("disabled", page)])
    for name in ("TButton", "TMenubutton", "Treeview.Heading", "TScrollbar", "TScale", "TProgressbar"):
        style.configure(name, background=button)
        style.map(name, background=[("disabled", page), ("pressed", hover), ("active", hover)],
                  arrowcolor=[("disabled", faint)], foreground=[("disabled", faint)])
    style.configure("TProgressbar", background=chosen)
    style.configure("TScale", background=faint, lightcolor=faint, darkcolor=faint)
    style.configure("Treeview", background=field, foreground=ink)
    style.map("Treeview", background=[("selected", chosen)], foreground=[("selected", "#ffffff")])
    style.map("TEntry", bordercolor=[("focus", chosen)], lightcolor=[("focus", chosen)])
    # Menüs, Beschreibung und Dialoge gehören nicht zu ttk
    root.configure(background=page)
    for option, color in (("background", page), ("foreground", ink), ("activeBackground", chosen),
                          ("activeForeground", ink), ("selectColor", ink), ("highlightBackground", page),
                          ("selectBackground", chosen), ("selectForeground", ink), ("insertBackground", ink),
                          ("disabledForeground", faint)):
        root.option_add("*" + option, color)
    for kind in ("Entry", "Text", "Listbox"):
        root.option_add("*{}.background".format(kind), field)


class ShowList:
    """Liste von Sendungen mit kleinen Titelbildern."""

    def __init__(self, app, parent, on_select, patient=False):
        self.app = app
        self.patient = patient             # Bilder erst holen, wenn die Empfehlungen da sind
        self.shows = []
        self.icons = {}                    # Tk braucht eine Referenz, sonst verschwinden die Bilder
        self.tree = ttk.Treeview(parent, show="tree", selectmode="browse", style="Shows.Treeview", height=3)
        self.tree.column("#0", width=290, minwidth=150)
        app.add_scrollbar(parent, self.tree)
        self.tree.bind("<<TreeviewSelect>>", lambda event: on_select(self))
        if Image:
            self.empty_icon = ImageTk.PhotoImage(Image.new("RGB", (ICON_SIZE, ICON_SIZE), app.colors["empty_cover"]))

    def fill(self, shows):
        self.shows = []
        self.tree.delete(*self.tree.get_children())
        self.icons = {}
        for show in shows:
            self.add(show)
        self.fetch_icons()

    def add(self, show):
        self.tree.insert("", "end", iid=str(len(self.shows)), text=self.label_of(show),
                         image=self.empty_icon if Image else "")
        self.shows.append(show)

    def fetch_icons(self):
        if Image:
            threading.Thread(target=self.load_icons, args=(self.shows,), daemon=True).start()

    @staticmethod
    def label_of(show):
        return " {}{} ({})".format("Playlist: " if is_playlist(show) else "", show["title"], show["count"])

    def refresh_label(self, show):
        for index, known in enumerate(self.shows):
            if known is show:
                self.tree.item(str(index), text=self.label_of(show))

    def load_icons(self, shows):
        """Füllt die Bilder nacheinander nach, damit Liste und Leitung nicht warten müssen."""
        if self.patient:
            self.app.list_complete.wait(START_LIMIT)
        for index, show in enumerate(shows):
            if shows is not self.shows:
                return
            if index in self.icons:
                continue
            try:
                image_url = cover_url_of_show(show)
                if image_url:
                    self.app.messages.put((self.set_icon, (shows, index, load_cover(image_url, ICON_SIZE))))
            except Exception:  # ein fehlendes Bild ist keine Meldung wert
                continue

    def set_icon(self, shows, index, picture):
        if shows is self.shows:
            icon = ImageTk.PhotoImage(picture)
            self.icons[index] = icon
            self.tree.item(str(index), image=icon)

    def selected(self):
        selection = self.tree.selection()
        return self.shows[int(selection[0])] if selection else None


class SeekBar(ttk.Scale):
    """Flache Leiste, in Sekunden. Ein Klick springt dorthin, anders als bei ttk üblich."""

    def __init__(self, parent, on_drag, on_release):
        ttk.Scale.__init__(self, parent, from_=0, to=1, style="Seek.Horizontal.TScale", takefocus=False)
        self.on_drag, self.on_release = on_drag, on_release
        self.length = 0                    # 0: Es gibt nichts zu spulen
        self.dragging = False
        self.state(["disabled"])
        self.bind("<Button-1>", self.drag)
        self.bind("<B1-Motion>", self.drag)
        self.bind("<ButtonRelease-1>", self.release)

    def show(self, seconds, length):
        """Zeigt die Stelle an, aber nicht, während jemand den Knopf festhält."""
        if self.dragging and length:
            return
        self.dragging = False
        if length != self.length:
            self.length = length
            self.configure(to=max(length, 1))
            self.state(["!disabled" if length else "disabled"])
        self.set(min(seconds, length))

    def drag(self, event):
        if self.length and (self.dragging or event.type == tk.EventType.ButtonPress):
            self.dragging = True
            half = SEEK_KNOB / 2
            share = (event.x - half) / max(self.winfo_width() - 2 * half, 1)
            self.set(max(0, min(share * self.length, self.length - SEEK_MARGIN)))
            self.on_drag(self.get())
        return "break"

    def release(self, event):
        if self.dragging:
            self.dragging = False
            self.on_release(self.get())
        return "break"


class App:
    def __init__(self, root, fullscreen=False, dark=False):
        self.root = root
        self.colors = DARK if dark else LIGHT
        self.fullscreen = fullscreen
        self.kiosk = is_kiosk()
        self.settings = load_settings()
        self.messages = queue.Queue()      # Arbeits-Threads -> Fenster
        self.first_shown = threading.Event()    # rechts stehen Folgen, das Fenster sieht fertig aus
        self.list_complete = threading.Event()  # alle Empfehlungen sind da
        self.waiting = queue.Queue()       # Folgen, die noch geladen werden
        self.queued_ids = set()
        self.stop_requested = threading.Event()
        self.show = None
        self.episodes = {}
        self.search_number = 0             # verwirft Antworten auf überholte Anfragen
        self.list_number = 0
        self.failures = []
        self.finished_count = 0
        self.cover_picture = None
        self.cover_number = 0
        self.player = None
        self.playing = None                # die laufende Folge
        self.playing_show_id = None
        self.playing_list = []             # Reihenfolge für „automatisch weiter“
        self.play_number = 0
        self.position = self.duration = 0
        self.saved_at = 0
        self.build_window()
        self.fill_bookmarks()
        self.recommended = []
        self.search_active = False
        self.say(self.start_hint())
        self.load_recommendations()
        threading.Thread(target=self.watch_connection, daemon=True).start()
        self.updating = False
        self.updater = None
        self.update_planned = self.kiosk and RESTARTED not in os.environ
        self.power_off_after_update = False
        self.program_at_start = PROGRAM.read_bytes()
        self.last_input = time.monotonic()
        for event in ("<KeyPress>", "<ButtonPress>", "<MouseWheel>"):
            root.bind_all(event, self.note_input, add=True)
        if self.kiosk:
            threading.Thread(target=self.watch_updates, daemon=True).start()
        threading.Thread(target=self.download_worker, daemon=True).start()
        self.root.after(100, self.handle_messages)

    def build_window(self):
        root = self.root
        root.title("Hörstübchen")
        root.geometry("{}x{}".format(min(1000, root.winfo_screenwidth()),
                                     min(530, root.winfo_screenheight() - 60)))
        root.minsize(700, 400)
        if self.fullscreen:
            root.attributes("-fullscreen", True)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style()
        if self.colors is DARK:
            use_dark_theme(root, style)
        elif sys.platform.startswith("linux"):
            style.theme_use("clam")

        top = ttk.Frame(root, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="Suche oder Link:").pack(side="left")
        self.search_text = ttk.Entry(top)
        self.search_text.pack(side="left", fill="x", expand=True, padx=6)
        self.search_text.bind("<Return>", lambda event: self.search())
        self.search_text.focus()
        ttk.Button(top, text="Suchen", command=self.search).pack(side="left")
        # Alles, was man zum Hören nicht braucht
        advanced = ttk.Menubutton(top, text="Erweitert")
        advanced.pack(side="left", padx=(6, 0))
        self.advanced_menu = tk.Menu(advanced, tearoff=False)
        for text, command in (("Markierte laden", self.download_selected), ("Alle laden", self.download_all),
                              ("Laden anhalten", self.stop), (None, None),
                              ("Ordner öffnen", self.open_folder), ("Speicherort ...", self.choose_folder)):
            if text:
                self.advanced_menu.add_command(label=text, command=command)
            else:
                self.advanced_menu.add_separator()
        self.use_playlists = tk.BooleanVar(value=bool(self.settings["use_playlists"]))
        self.advanced_menu.add_separator()
        self.advanced_menu.add_checkbutton(label="Playlists verwenden", variable=self.use_playlists,
                                           command=self.switch_playlists)
        advanced.configure(menu=self.advanced_menu)
        if self.fullscreen:                # ohne Rahmen gibt es kein X zum Schließen
            ttk.Button(top, text="Beenden", command=self.close).pack(side="left", padx=(6, 0))

        # Untere Leisten zuerst packen, damit sie auf kleinen Bildschirmen nie verschwinden.
        style.configure("Big.TButton", font=("TkDefaultFont", 15, "bold"), padding=(14, 8))
        bottom = ttk.Frame(root)
        bottom.pack(side="bottom", fill="x")
        self.status_row = ttk.Frame(bottom)
        self.status_row.pack(side="bottom", fill="x")
        ttk.Label(self.status_row, padding=(6, 2), text="Version " + VERSION).pack(side="left", padx=(0, 10))
        self.connection = ttk.Label(self.status_row, padding=(6, 2), text="Internet: wird geprüft")
        self.connection.pack(side="right")
        self.update_label = ttk.Label(self.status_row, padding=(6, 2), width=17, anchor="w")
        self.status = ttk.Label(self.status_row, padding=(6, 2), anchor="w", width=10)
        self.status.pack(side="left", fill="x", expand=True)
        self.progress = ttk.Progressbar(bottom, maximum=100)
        listening = ttk.Frame(bottom, padding=6)
        listening.pack(side="bottom", fill="x")
        for text, command in (("Abspielen", self.play), ("Stopp", self.stop_playing)):
            ttk.Button(listening, text=text, command=command, style="Big.TButton").pack(side="left", padx=(0, 6))
        if self.kiosk:
            ttk.Button(listening, text="Ausschalten", command=self.power_off, style="Big.TButton").pack(side="right")
        # Titel und Spulleiste teilen sich die Höhe der Knöpfe, so kosten sie keinen Platz.
        beside = ttk.Frame(listening)
        beside.pack(side="left", fill="both", expand=True, padx=(4, 14 if self.kiosk else 0))
        title_row = ttk.Frame(beside)
        title_row.pack(side="top", fill="x")
        ttk.Label(title_row, text="Position", font=("TkDefaultFont", 11, "bold")).pack(side="left", padx=(0, 10))
        self.now_playing = ttk.Label(title_row, anchor="w", width=10)
        self.now_playing.pack(side="left", fill="x", expand=True)
        style.configure("Seek.Horizontal.TScale", sliderlength=SEEK_KNOB, arrowsize=16, gripcount=0)
        self.seek_bar = SeekBar(beside, self.show_seek_goal, self.seek)
        self.seek_bar.pack(side="bottom", fill="x")
        self.refresh_seek_bar()
        # Links Podcasts, rechts Folgen, immer genau halbe-halbe
        middle = ttk.Frame(root)
        middle.pack(fill="both", expand=True, padx=6)
        middle.columnconfigure((0, 1), weight=1, uniform="halves")
        middle.rowconfigure(0, weight=1)
        left = ttk.Frame(middle)
        left.grid(row=0, column=0, sticky="nswe", padx=(0, 3))
        if Image:
            style.configure("Shows.Treeview", rowheight=ICON_SIZE + 4)
        # Eigenes Layout ohne den Platz für Aufklapp-Pfeile
        style.layout("Shows.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
            ("Treeitem.image", {"side": "left", "sticky": ""}),
            ("Treeitem.text", {"side": "left", "sticky": ""})]})])
        # Oben Suchergebnisse, unten Lesezeichen, beide gleich hoch
        left.columnconfigure(0, weight=1)
        left.rowconfigure((1, 3), weight=1, uniform="lists")
        found_frame, bookmark_frame = ttk.Frame(left), ttk.Frame(left)
        self.found_title = ttk.Label(left, text="Empfehlungen", font=("TkDefaultFont", 11, "bold"))
        self.found_title.grid(row=0, column=0, sticky="w")
        found_frame.grid(row=1, column=0, sticky="nswe")
        # Überschrift und Knopf in einer Zeile, das spart Höhe
        between = ttk.Frame(left)
        between.grid(row=2, column=0, sticky="we", pady=4)
        self.bookmark_button = ttk.Button(between, command=self.toggle_bookmark)
        self.bookmark_button.pack(side="right")
        self.bookmarks_title = ttk.Label(between, font=("TkDefaultFont", 11, "bold"))
        self.bookmarks_title.pack(side="left")
        bookmark_frame.grid(row=3, column=0, sticky="nswe")
        self.found = ShowList(self, found_frame, self.select_show)
        self.bookmarks = ShowList(self, bookmark_frame, self.select_show, patient=True)
        self.update_bookmark_button()

        right = ttk.Frame(middle)
        right.grid(row=0, column=1, sticky="nswe", padx=(3, 0))
        details = ttk.Frame(right, padding=(0, 6, 0, 0))
        details.pack(side="bottom", fill="x")
        if Image:
            cover_frame = ttk.Frame(details, width=COVER_SIZE, height=COVER_SIZE)
            cover_frame.pack_propagate(False)
            cover_frame.pack(side="left", padx=(0, 6))
            self.cover = ttk.Label(cover_frame, anchor="center")
            self.cover.pack(fill="both", expand=True)
        self.synopsis = tk.Text(details, height=3, wrap="word", state="disabled", relief="flat",
                                font="TkDefaultFont", padx=6, pady=2)
        self.synopsis.tag_configure("title", font=("TkDefaultFont", 10, "bold"))
        self.synopsis.pack(side="left", fill="both", expand=True)
        self.episode_list = ttk.Treeview(right, columns=("state", "date", "minutes", "title"),
                                         show="headings", selectmode="extended")
        for column, text, width in (("state", "Status", 80), ("date", "Datum", 90),
                                    ("minutes", "Min.", 45), ("title", "Folge", 200)):
            self.episode_list.heading(column, text=text, anchor="w")
            self.episode_list.column(column, width=width, minwidth=min(width, 100), stretch=False)
        self.episode_list.tag_configure("playing", background=self.colors["playing"])
        self.title_font = font.nametofont("TkDefaultFont")
        self.title_width = 0               # Breite des längsten Titels
        self.sideways = ttk.Scrollbar(right, orient="horizontal", command=self.episode_list.xview)
        self.episode_list.configure(xscrollcommand=self.sideways.set)
        self.show_download_state()
        self.episode_list.bind("<Configure>", lambda event: self.fit_title_column())
        self.add_scrollbar(right, self.episode_list)
        self.episode_list.bind("<<TreeviewSelect>>", lambda event: self.show_synopsis())
        self.episode_list.bind("<Double-1>", self.double_click)
        self.episode_list.bind("<Control-a>", self.select_all)
        self.context_menu = tk.Menu(root, tearoff=False)
        right_button = "<Button-2>" if sys.platform == "darwin" else "<Button-3>"
        self.episode_list.bind(right_button, self.episode_menu)
        self.bookmarks.tree.bind(right_button, self.playlist_menu)

    @staticmethod
    def add_scrollbar(parent, widget):
        scrollbar = ttk.Scrollbar(parent, command=widget.yview)
        widget.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        widget.pack(side="left", fill="both", expand=True)

    # ---- Threads

    def in_background(self, work, on_result):
        """Ruft work() im Hintergrund auf und on_result(ergebnis, fehler) im Fenster-Thread."""
        def run():
            try:
                result, error = work(), None
            except Exception as problem:  # jede Störung soll im Fenster sichtbar werden
                result, error = None, problem
            self.messages.put((on_result, (result, error)))
        threading.Thread(target=run, daemon=True).start()

    def watch_connection(self):
        """Läuft im Hintergrund, solange die App offen ist."""
        failures, known = 0, None
        while True:
            online = is_online()
            failures = 0 if online else failures + 1
            # Ein einzelner Aussetzer im WLAN soll die Anzeige nicht flackern lassen.
            if online != known and (online or known is None or failures >= 2):
                known = online
                self.messages.put((self.show_connection, (online,)))
            time.sleep(CHECK_INTERVAL if online else 3)

    def show_connection(self, online):
        self.connection.configure(text="Internet: verbunden" if online else "Internet: getrennt",
                                  foreground=self.colors["online" if online else "offline"])
        if online and self.update_planned:
            self.update_planned = False
            self.root.after(UPDATE_DELAY * 1000, self.start_update)
        # Beim Autostart ist das WLAN oft noch nicht da; dann jetzt nachholen.
        if online and not self.recommended and not self.recommendations_loading:
            if not self.search_active and not self.show:
                self.say(self.start_hint())
            self.load_recommendations()

    # ---- Systemupdates

    def note_input(self, event):
        self.last_input = time.monotonic()

    def start_update(self):
        def run():
            try:                           # eigene Sitzung: läuft weiter, auch wenn die App geschlossen wird
                self.updater = subprocess.Popen(SYSTEM_UPDATE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError:                # kein sudo vorhanden
                pass
        threading.Thread(target=run, daemon=True).start()

    def watch_updates(self):
        """Meldet Beginn und Ende von Updates; kurze Pausen zwischen zwei apt-Aufrufen zählen nicht als Ende."""
        busy, quiet_checks = False, 0
        while True:
            running = package_manager_running() or bool(self.updater and self.updater.poll() is None)
            quiet_checks = 0 if running else quiet_checks + 1
            if running and not busy:
                busy = True
                self.messages.put((self.update_started, ()))
            elif busy and quiet_checks >= 2:
                busy = False
                self.messages.put((self.update_finished, ()))
            time.sleep(3)

    def update_started(self):
        self.updating = True
        self.update_label.pack(side="right")
        self.animate_update(0)

    def animate_update(self, step):
        if self.updating:
            self.update_label.configure(text="Aktualisierung " + "." * (step % 4))
            self.root.after(500, self.animate_update, step + 1)

    def update_finished(self):
        self.updating = False
        self.update_label.pack_forget()
        if self.power_off_after_update:
            self.power_off_after_update = False
            self.power_off_now()
        else:
            self.restart_if_new()

    def restart_if_new(self):
        """Startet eine neu installierte Fassung, aber nie mitten beim Hören, Laden oder Bedienen."""
        try:
            if PROGRAM.read_bytes() == self.program_at_start:
                return
        except OSError:                    # deinstalliert
            return
        resting = time.monotonic() - self.last_input > RESTART_AFTER
        if self.updating:
            return                         # update_finished kommt noch einmal
        if self.playing or self.queued_ids or not resting:
            self.root.after(5000, self.restart_if_new)
            return
        command = [sys.executable, str(PROGRAM)]

        def on_result(result, error):
            if error or result.returncode:
                return                     # die neue Fassung läuft nicht; lieber bei der alten bleiben
            if self.playing or self.queued_ids or self.updating:
                self.restart_if_new()
                return
            os.environ[RESTARTED] = "1"
            self.root.destroy()
            os.execv(sys.executable, command + sys.argv[1:])
        self.in_background(lambda: subprocess.run(
            command + ["--help"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=60), on_result)

    def handle_messages(self):
        try:
            for _ in range(100):
                function, arguments = self.messages.get_nowait()
                function(*arguments)
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self.handle_messages)

    def say(self, text):
        self.status.configure(text=text)

    # ---- Sendungen

    def search(self):
        text = self.search_text.get().strip()
        if not text:                       # leere Suche führt zurück zu den Empfehlungen
            self.search_number += 1
            self.search_active = False
            self.show_recommended()
            self.say(self.start_hint())
            return
        self.search_number += 1
        number = self.search_number
        self.search_active = True
        self.say("Suche läuft …")

        def on_result(shows, error):
            if number != self.search_number:
                return
            if error:
                self.say(explain(error))
                return
            self.show_found(shows)
            self.say("{} Sendungen gefunden.".format(len(shows)) if shows else "Nichts gefunden.")
        self.in_background(lambda: find_shows(text), on_result)

    def start_hint(self):
        return "Links einen Podcast anklicken oder oben etwas suchen, z. B. Krimi."

    def load_recommendations(self):
        self.recommendations_loading = True

        def run():
            error = None
            try:
                for show in recommended_shows(lambda: self.first_shown.wait(START_LIMIT)):
                    self.messages.put((self.recommendation_arrived, (show,)))
            except Exception as problem:
                error = problem
            self.messages.put((self.recommendations_finished, (error,)))
        threading.Thread(target=run, daemon=True).start()

    def recommendation_arrived(self, show):
        self.recommended.append(show)
        if self.search_active:             # die Liste zeigt gerade etwas anderes
            return
        if len(self.recommended) == 1:
            self.show_recommended()
        else:
            self.found.add(show)

    def recommendations_finished(self, error):
        self.recommendations_loading = False
        self.list_complete.set()
        if self.search_active:
            return
        self.found.fetch_icons()
        if error and not self.show:
            self.say(explain(error))

    def show_recommended(self):
        """Füllt die obere Liste. Eine schon geöffnete Sendung bleibt offen, sonst öffnet sich die erste."""
        self.found_title.configure(text="Empfehlungen")
        self.found.fill(self.recommended)
        if self.recommended and not self.show:
            self.found.tree.selection_set("0")   # löst select_show aus

    def show_found(self, shows):
        self.found_title.configure(text="Suchergebnisse")
        self.found.fill(shows)
        self.bookmarks.tree.selection_set(())
        self.list_number += 1
        self.show = None
        self.clear_episodes()
        self.update_bookmark_button()
        if len(shows) == 1:
            self.found.tree.selection_set("0")   # löst select_show aus

    def show_cover(self, image_url, show_url):
        """Zeigt sofort das beste vorhandene Titelbild und tauscht es, sobald das richtige geladen ist."""
        if not Image:
            return
        self.cover_number += 1
        number = self.cover_number
        self.put_cover(cover_at_once(image_url, show_url))
        if not image_url or (image_url, COVER_SIZE) in loaded_covers:
            return

        def on_result(picture, error):
            if number == self.cover_number and not error:
                self.put_cover(picture)
        self.in_background(lambda: load_cover(image_url, COVER_SIZE), on_result)

    def put_cover(self, picture):
        self.cover_picture = ImageTk.PhotoImage(picture) if picture else None
        self.cover.configure(image=self.cover_picture or "")

    def preload_covers(self, number):
        """Holt die Bilder der obersten Folgen auf Vorrat, damit sie beim Anklicken gleich da sind."""
        image_urls = list(dict.fromkeys(episode["image"] for episode in self.episodes.values()))[:PRELOADED_COVERS]

        def run():
            self.list_complete.wait(START_LIMIT)
            for image_url in image_urls:
                if number != self.list_number:
                    return
                try:
                    if image_url:
                        load_cover(image_url, COVER_SIZE)
                except Exception:  # dann eben erst beim Anklicken
                    continue
        if Image:
            threading.Thread(target=run, daemon=True).start()

    def clear_episodes(self):
        self.episodes = {}
        self.episode_list.delete(*self.episode_list.get_children())
        self.title_width = 0
        self.episode_list.xview_moveto(0)
        self.show_synopsis()
        self.refresh_seek_bar()

    def select_show(self, source):
        show = source.selected()
        if not show:
            return
        if source is self.bookmarks:
            self.search_number += 1        # eine noch laufende Suche soll nicht dazwischenfunken
        other = self.bookmarks if source is self.found else self.found
        other.tree.selection_set(())
        self.show = show
        self.list_number += 1
        number = self.list_number
        self.clear_episodes()
        self.update_bookmark_button()
        if is_playlist(show):
            self.show_playlist(show)
            return
        self.say("Folgen werden geholt …")

        def run():
            try:
                for page in episode_pages(show):
                    if number != self.list_number:
                        return
                    self.messages.put((self.add_episodes, (number, page)))
                self.messages.put((self.list_finished, (number, None)))
            except Exception as problem:
                self.messages.put((self.list_finished, (number, problem)))
        threading.Thread(target=run, daemon=True).start()

    def add_episodes(self, number, page):
        if number != self.list_number:
            return
        first_page = not self.episodes
        for episode in page:
            if episode["id"] in self.episodes:
                continue
            self.insert_episode(episode)
        self.show_download_state()
        self.first_shown.set()
        if first_page:
            self.sort_episodes()
        self.say("{} Folgen …".format(len(self.episodes)))

    def fit_title_column(self):
        """Macht die Titelspalte so breit wie den längsten Titel, mindestens aber bis zum Rand der Liste."""
        shown = self.episode_list["displaycolumns"]
        others = sum(self.episode_list.column(column, "width") for column in shown if column != "title")
        free = max(self.episode_list.winfo_width() - others - 4, 100)
        self.episode_list.column("title", width=max(free, self.title_width))
        # Die Leiste kostet eine Zeile, deshalb erscheint sie nur, wenn etwas übersteht.
        if self.title_width > free and not self.sideways.winfo_manager():
            self.sideways.pack(side="bottom", fill="x", after=self.synopsis.master)
        elif self.title_width <= free and self.sideways.winfo_manager():
            self.sideways.pack_forget()

    def insert_episode(self, episode):
        self.episodes[episode["id"]] = episode
        # Platz für die Zeichen ▶ und ✓ gleich mitrechnen, dann springt die Breite später nicht
        self.title_width = max(self.title_width, self.title_font.measure("▶ ✓ " + self.title_in_list(episode)) + 12)
        self.episode_list.insert("", "end", iid=episode["id"], values=(
            self.state_of(episode), as_date(episode["date"]), episode["minutes"], ""))
        self.refresh_title(episode)

    def list_finished(self, number, error):
        self.first_shown.set()
        if number == self.list_number:
            self.sort_episodes()
            self.select_remembered()
            self.preload_covers(number)
            self.say("Liste unvollständig: " + explain(error) if error else
                     "{} Folgen. Eine Folge anklicken und „Abspielen“ drücken.".format(len(self.episodes)))

    def sort_episodes(self):
        ordered = in_listening_order(self.episodes.values())
        self.episodes = {episode["id"]: episode for episode in ordered}
        self.episode_list.set_children("", *self.episodes)
        if self.playing and self.show and self.show["id"] == self.playing_show_id:
            self.playing_list = ordered

    def select_remembered(self):
        """Markiert die Folge, bei der zuletzt gestoppt wurde."""
        remembered = self.settings["positions"].get(self.show["id"])
        self.refresh_seek_bar()
        if remembered and remembered["episode"] in self.episodes and not self.episode_list.selection():
            self.episode_list.selection_set(remembered["episode"])
            self.episode_list.see(remembered["episode"])
            if not self.playing:
                self.now_playing.configure(text="Weiter bei {}: {}".format(
                    as_clock(remembered["seconds"]), self.episodes[remembered["episode"]]["title"]))

    def is_bookmarked(self):
        return self.show is not None and any(known["id"] == self.show["id"] for known in self.settings["favourites"])

    def update_bookmark_button(self):
        self.bookmark_button.configure(
            text="Lesezeichen entfernen" if self.is_bookmarked() else "Lesezeichen hinzufügen",
            state="normal" if self.show and not is_playlist(self.show) else "disabled")

    def fill_bookmarks(self):
        """Füllt die untere Liste; Playlists stehen hinter den Lesezeichen, aber nur, wenn sie eingeschaltet sind."""
        self.bookmarks_title.configure(
            text="Lesezeichen und Playlists" if self.use_playlists.get() else "Meine Lesezeichen")
        self.bookmarks.fill(self.settings["favourites"]
                            + (self.settings["playlists"] if self.use_playlists.get() else []))

    def toggle_bookmark(self):
        bookmarks = self.settings["favourites"]
        if self.is_bookmarked():
            bookmarks[:] = [known for known in bookmarks if known["id"] != self.show["id"]]
            self.say("Lesezeichen entfernt: " + self.show["title"])
        else:
            bookmarks.append(self.show)
            self.say("Lesezeichen hinzugefügt: " + self.show["title"])
        added = self.is_bookmarked()
        self.save_settings()
        self.fill_bookmarks()
        if added:
            self.bookmarks.tree.see(str(len(bookmarks) - 1))
        self.update_bookmark_button()

    def save_settings(self):
        try:
            SETTINGS_FILE.write_text(json.dumps(self.settings, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as error:
            self.say("Einstellungen nicht gespeichert: " + explain(error))

    # ---- Playlists

    def switch_playlists(self):
        self.settings["use_playlists"] = self.use_playlists.get()
        self.save_settings()
        if is_playlist(self.show):
            self.close_playlist()
        self.fill_bookmarks()
        self.say("Playlists sind an. Rechtsklick auf eine Folge fügt sie einer Playlist hinzu."
                 if self.use_playlists.get() else "Playlists sind aus. Vorhandene bleiben gespeichert.")

    def close_playlist(self):
        self.list_number += 1
        self.show = None
        self.clear_episodes()
        self.update_bookmark_button()

    def show_playlist(self, playlist):
        """Zeigt die Folgen in der selbst gewählten Reihenfolge."""
        for episode in playlist["episodes"]:
            self.insert_episode(episode)
        self.show_download_state()
        self.select_remembered()
        self.preload_covers(self.list_number)
        self.say("{} Folgen in der Playlist.".format(len(self.episodes)) if self.episodes else
                 "Diese Playlist ist leer. Rechtsklick auf eine Folge fügt sie hinzu.")

    def popup(self, event):
        try:
            self.context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.context_menu.grab_release()

    def episode_menu(self, event):
        row = self.episode_list.identify_row(event.y)
        if not row or not self.use_playlists.get():
            return
        if row not in self.episode_list.selection():
            self.episode_list.selection_set(row)
        menu = self.context_menu
        menu.delete(0, "end")
        others = [playlist for playlist in self.settings["playlists"] if playlist is not self.show]
        for playlist in others:
            menu.add_command(label="Zu „{}“ hinzufügen".format(playlist["title"]),
                             command=lambda chosen=playlist: self.add_selected_to(chosen))
        menu.add_command(label="Zu neuer Playlist hinzufügen ...", command=self.add_selected_to_new)
        if is_playlist(self.show):
            menu.add_separator()
            menu.add_command(label="Nach oben", command=lambda: self.move_selected(-1))
            menu.add_command(label="Nach unten", command=lambda: self.move_selected(1))
            menu.add_command(label="Aus der Playlist entfernen", command=self.remove_selected)
        self.popup(event)

    def playlist_menu(self, event):
        row = self.bookmarks.tree.identify_row(event.y)
        playlist = self.bookmarks.shows[int(row)] if row else None
        if not is_playlist(playlist):
            return
        self.context_menu.delete(0, "end")
        self.context_menu.add_command(label="Umbenennen ...", command=lambda: self.rename_playlist(playlist))
        self.context_menu.add_command(label="Playlist löschen ...", command=lambda: self.delete_playlist(playlist))
        self.popup(event)

    def selected_episodes(self):
        chosen = set(self.episode_list.selection())
        return [episode for episode in self.episodes.values() if episode["id"] in chosen]

    def add_selected_to(self, playlist):
        added = add_to_playlist(playlist, self.selected_episodes())
        self.save_settings()
        self.bookmarks.refresh_label(playlist)
        self.follow_playlist(playlist)
        self.say("{} Folgen zu „{}“ hinzugefügt.".format(added, playlist["title"]) if added != 1 else
                 "Zu „{}“ hinzugefügt.".format(playlist["title"]))
        if not added:
            self.say("Schon in „{}“.".format(playlist["title"]))

    def add_selected_to_new(self):
        title = self.ask_playlist_title("Neue Playlist", "")
        if not title:
            return
        playlist = next((known for known in self.settings["playlists"] if known["title"] == title), None)
        if playlist is None:
            playlist = new_playlist(title)
            add_to_playlist(playlist, self.selected_episodes())
            self.settings["playlists"].append(playlist)
            self.fill_bookmarks()
            self.bookmarks.tree.see(str(len(self.bookmarks.shows) - 1))
            self.save_settings()
            self.say("Neue Playlist: " + title)
        elif playlist is not self.show:
            self.add_selected_to(playlist)

    def ask_playlist_title(self, heading, title):
        answer = simpledialog.askstring(heading, "Name der Playlist:", initialvalue=title, parent=self.root)
        return (answer or "").strip()

    def rename_playlist(self, playlist):
        title = self.ask_playlist_title("Playlist umbenennen", playlist["title"])
        if title:
            playlist["title"] = title
            self.save_settings()
            self.bookmarks.refresh_label(playlist)

    def delete_playlist(self, playlist):
        if not messagebox.askyesno("Playlist löschen", "Die Playlist „{}“ löschen?\n\nGeladene Folgen bleiben "
                                                       "gespeichert.".format(playlist["title"])):
            return
        if self.playing_show_id == playlist["id"]:
            self.stop_playing()
        if self.show is playlist:
            self.close_playlist()
        self.settings["playlists"].remove(playlist)
        self.settings["positions"].pop(playlist["id"], None)
        self.save_settings()
        self.fill_bookmarks()
        self.say("Playlist gelöscht: " + playlist["title"])

    def move_selected(self, step):
        self.change_open_playlist(moved(self.show["episodes"], self.episode_list.selection(), step))

    def remove_selected(self):
        chosen = self.episode_list.selection()
        self.episode_list.delete(*chosen)
        self.change_open_playlist([episode for episode in self.show["episodes"] if episode["id"] not in chosen])
        self.show_synopsis()

    def change_open_playlist(self, episodes):
        set_playlist_episodes(self.show, episodes)
        self.episodes = {episode["id"]: episode for episode in episodes}
        self.episode_list.set_children("", *self.episodes)
        self.save_settings()
        self.bookmarks.refresh_label(self.show)
        self.follow_playlist(self.show)

    def follow_playlist(self, playlist):
        """Läuft die geänderte Playlist gerade, gilt die neue Reihenfolge schon für die nächste Folge."""
        if self.playing and self.playing_show_id == playlist["id"]:
            ids = {episode["id"] for episode in playlist["episodes"]}
            if self.playing["id"] in ids:
                self.playing_list = list(playlist["episodes"])
            else:                          # die laufende wurde entfernt; danach geht es trotzdem weiter
                self.playing_list = [episode for episode in self.playing_list
                                     if episode["id"] in ids or episode is self.playing]

    def in_a_playlist(self, episode):
        return self.use_playlists.get() and any(
            known["id"] == episode["id"] for playlist in self.settings["playlists"] for known in playlist["episodes"])

    # ---- Folgen

    def path_of(self, episode):
        return episode_path(self.settings["folder"], episode)

    def state_of(self, episode):
        if episode["id"] in self.queued_ids:
            return "wartet"
        if not episode["url"]:
            return "gesperrt"
        return "geladen" if self.path_of(episode).exists() else ""

    def set_state(self, episode_id, text):
        if self.episode_list.exists(episode_id):
            self.episode_list.set(episode_id, "state", text)
            self.show_download_state()

    def show_download_state(self):
        """Statusspalte und Fortschritt erscheinen nur, wenn es Downloads gibt."""
        rows = self.episode_list.get_children()
        used = any(self.episode_list.set(row, "state") not in ("", "gesperrt") for row in rows)
        columns = ("state",) * used + ("title", "minutes", "date")
        if tuple(self.episode_list["displaycolumns"]) != columns:
            self.episode_list["displaycolumns"] = columns
        self.fit_title_column()
        if self.queued_ids and not self.progress.winfo_manager():
            self.progress.pack(side="bottom", fill="x", padx=6, after=self.status_row)
        elif not self.queued_ids and self.progress.winfo_manager():
            self.progress.pack_forget()

    def show_synopsis(self):
        selection = self.episode_list.selection()
        show = self.show or {}
        chosen = self.episodes[selection[0]] if selection else show    # ohne Folge: die Sendung selbst
        text = chosen.get("synopsis", "")
        self.show_cover(chosen.get("image") or show.get("image"), show.get("image"))
        self.synopsis.configure(state="normal")
        self.synopsis.delete("1.0", "end")
        self.synopsis.insert("1.0", text)
        if selection:                      # in der Liste ragen lange Titel über den Rand
            self.synopsis.insert("1.0", chosen["title"] + "\n", "title")
        self.synopsis.configure(state="disabled")

    def select_all(self, event):
        self.episode_list.selection_set(self.episode_list.get_children())
        return "break"

    def double_click(self, event):
        if self.episode_list.identify_row(event.y):
            self.play()

    # ---- Hören

    def title_in_list(self, episode):
        title = "{} ({})".format(episode["title"], episode["show"]) if is_playlist(self.show) else episode["title"]
        if self.is_playing(episode):
            return "▶ " + title
        return ("✓ " if episode["id"] in self.settings["heard"] else "") + title

    def is_playing(self, episode):
        return bool(self.playing) and episode["id"] == self.playing["id"]

    def refresh_title(self, episode):
        """Die laufende Folge ist farbig und trägt ein ▶, gehörte tragen ein ✓."""
        if self.episode_list.exists(episode["id"]):
            self.episode_list.set(episode["id"], "title", self.title_in_list(episode))
            self.episode_list.item(episode["id"], tags=("playing",) if self.is_playing(episode) else ())

    def remember_heard(self, episode):
        heard = self.settings["heard"]
        if episode["id"] not in heard:
            heard.append(episode["id"])
            del heard[:-MOST_HEARD]

    def play(self):
        """Spielt ab der markierten Folge; die zuletzt gestoppte läuft an ihrer Stelle weiter."""
        if not self.episodes:
            self.say("Bitte erst links eine Sendung anklicken.")
            return
        selection = self.episode_list.selection()
        episode = self.episodes[selection[0] if selection else next(iter(self.episodes))]
        if self.playing and self.playing["id"] == episode["id"]:
            return
        if not shutil.which(PLAYER[0]):
            self.play_elsewhere(episode)
            return
        self.stop_playing()
        remembered = self.settings["positions"].get(self.show["id"]) or {}
        self.playing_show_id = self.show["id"]
        self.playing_list = list(self.episodes.values())
        self.start_episode(episode, remembered["seconds"] if remembered.get("episode") == episode["id"] else 0)

    # ---- Spulen

    def seekable(self):
        """(Folge, Sekunde, Länge) für die Spulleiste: die laufende Folge, sonst die zuletzt gestoppte."""
        if self.playing:
            return self.playing, self.position, self.duration
        remembered = self.settings["positions"].get(self.show["id"]) if self.show else None
        episode = self.episodes.get(remembered["episode"]) if remembered else None
        if not episode:
            return None, 0, 0
        return episode, remembered["seconds"], remembered.get("duration") or episode["minutes"] * 60

    def refresh_seek_bar(self):
        episode, seconds, length = self.seekable()
        self.seek_bar.show(seconds, length if length > SEEK_MARGIN else 0)

    def show_seek_goal(self, seconds):
        episode, _, length = self.seekable()
        if episode:
            self.now_playing.configure(text="Springt zu {} / {}  {}".format(
                as_clock(seconds), as_clock(length), episode["title"]))

    def seek(self, seconds):
        episode, _, length = self.seekable()
        if not episode:
            return
        self.position = seconds
        if not self.playing:               # gestoppt: „Abspielen“ macht dann ab hier weiter
            self.settings["positions"][self.show["id"]] = {
                "episode": episode["id"], "seconds": int(seconds), "duration": int(length)}
            self.save_settings()
            self.episode_list.selection_set(episode["id"])
            self.now_playing.configure(text="Weiter bei {}: {}".format(as_clock(seconds), episode["title"]))
            return
        self.remember_position()
        number, player = self.play_number, self.player

        def on_result(done, error):
            if not done and number == self.play_number:     # dann eben mpv an der neuen Stelle neu starten
                self.play_number += 1
                player.stop()
                self.start_episode(episode, seconds)
        self.in_background(lambda: player.seek(seconds), on_result)

    def play_elsewhere(self, episode):
        if self.path_of(episode).exists():
            self.open_path(self.path_of(episode))
            self.say("Ohne das Programm mpv geht es nach der Folge nicht automatisch weiter.")
        else:
            self.say("Zum Abspielen fehlt das Programm mpv. Geladene Folgen gehen auch ohne.")

    def start_episode(self, episode, seconds):
        self.play_number += 1
        number = self.play_number
        path = self.path_of(episode)
        source = path if path.exists() else episode["stream"]
        previous, self.playing = self.playing, episode
        self.position, self.duration = seconds, 0
        self.refresh_seek_bar()
        self.mark_playing(previous, episode)
        self.remember_position()
        self.now_playing.configure(text="Startet: " + episode["title"])

        def on_position(position, duration):
            self.messages.put((self.playing_position, (number, position, duration)))

        def on_end(exit_code, problem):
            self.messages.put((self.playing_ended, (number, exit_code, problem)))
        if not source:
            on_end(2, "Die ARD bietet diese Folge nicht an.")
            return
        try:
            self.player = Player(source, seconds, on_position, on_end)
        except OSError as error:
            on_end(2, explain(error))

    def mark_playing(self, previous, current):
        """Hebt die laufende Folge hervor; die Markierung wandert mit, wenn sie auf der alten stand."""
        for episode in (previous, current):
            if episode:
                self.refresh_title(episode)
        if previous and current and self.episode_list.exists(current["id"]) \
                and self.episode_list.selection() == (previous["id"],):
            self.episode_list.selection_set(current["id"])
            self.episode_list.see(current["id"])

    def playing_position(self, number, position, duration):
        if number != self.play_number:
            return
        self.position, self.duration = position, duration
        self.refresh_seek_bar()
        if not self.seek_bar.dragging:
            self.now_playing.configure(text="{} / {}  {}".format(
                as_clock(position), as_clock(duration), self.playing["title"]))
        if time.monotonic() - self.saved_at > SAVE_INTERVAL:
            self.remember_position()

    def playing_ended(self, number, exit_code, problem):
        if number != self.play_number:
            return
        cut_off = self.duration and self.duration - self.position > SAVE_INTERVAL
        if exit_code or cut_off:           # nicht weiterspringen, sonst rast die Liste ohne Internet durch
            self.stop_playing()
            self.say("Wiedergabe abgebrochen. " + (problem or "Ist das Internet an?"))
            return
        self.remember_heard(self.playing)
        self.delete_heard(self.playing)
        ids = [episode["id"] for episode in self.playing_list]
        following = ids.index(self.playing["id"]) + 1 if self.playing["id"] in ids else len(ids)
        if following < len(ids):
            self.start_episode(self.playing_list[following], 0)
            return
        self.settings["positions"].pop(self.playing_show_id, None)
        self.end_playing()
        self.save_settings()
        self.now_playing.configure(text="Ende der Liste erreicht.")

    def delete_heard(self, episode):
        """Löscht die Datei einer zu Ende gehörten Folge, denn der Platz auf dem Netbook ist knapp.

        Was in einer Playlist steht, bleibt: Das will man vermutlich noch einmal hören.
        """
        if self.in_a_playlist(episode):
            return
        path = self.path_of(episode)
        # Ohne bekannte Länge ist nicht sicher, dass wirklich alles zu hören war.
        if self.duration and path.exists():
            try:
                path.unlink()
                self.say("Gehört und gelöscht: " + episode["title"])
            except OSError as error:
                self.say("Lässt sich nicht löschen: " + explain(error))
            self.set_state(episode["id"], self.state_of(episode))

    def stop_playing(self):
        if not self.playing:
            return
        self.remember_position()
        self.now_playing.configure(text="Gestoppt bei {}: {}".format(as_clock(self.position), self.playing["title"]))
        self.end_playing()

    def end_playing(self):
        self.play_number += 1              # spätere Meldungen des alten Spielers verwerfen
        if self.player:
            self.player.stop()
        previous, self.player, self.playing = self.playing, None, None
        self.mark_playing(previous, None)
        self.refresh_seek_bar()

    def remember_position(self):
        self.settings["positions"][self.playing_show_id] = {
            "episode": self.playing["id"], "seconds": int(self.position), "duration": int(self.duration)}
        self.saved_at = time.monotonic()
        self.save_settings()

    def open_path(self, path):
        try:
            open_with_desktop(path)
        except OSError as error:
            self.say("Lässt sich nicht öffnen: " + explain(error))

    def open_folder(self):
        folder = Path(self.settings["folder"])
        if self.show and (folder / safe_name(self.show["title"], 100)).exists():
            folder = folder / safe_name(self.show["title"], 100)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self.say(explain(error))
            return
        self.open_path(folder)

    def choose_folder(self):
        folder = filedialog.askdirectory(initialdir=self.settings["folder"], title="Wohin speichern?")
        if folder:
            self.settings["folder"] = folder
            self.save_settings()
            for episode in self.episodes.values():
                self.set_state(episode["id"], self.state_of(episode))
            self.say("Neue Downloads landen in " + folder)

    # ---- Laden

    def download_selected(self):
        if not self.episode_list.selection():
            self.say("Bitte erst eine oder mehrere Folgen markieren.")
            return
        self.enqueue([self.episodes[episode_id] for episode_id in self.episode_list.selection()])

    def download_all(self):
        missing = [episode for episode in self.episodes.values() if self.state_of(episode) == ""]
        if not missing:
            self.say("Nichts zu tun: Es fehlt keine ladbare Folge.")
            return
        hours = sum(episode["minutes"] for episode in missing) / 60
        # rund 1 MB je Minute (128 kbit/s)
        if messagebox.askyesno("Alle laden", "{} Folgen laden ({:.0f} Stunden, grob {:.1f} GB)?".format(
                len(missing), hours, hours * 60 / 1000)):
            self.enqueue(missing)

    def enqueue(self, episodes):
        fresh = [episode for episode in episodes if self.state_of(episode) == ""]
        if not fresh:
            self.say("Schon geladen, schon in der Warteschlange oder von der ARD gesperrt.")
            return
        if not self.queued_ids:
            self.stop_requested.clear()
            self.failures = []
            self.finished_count = 0
        for episode in fresh:
            self.queued_ids.add(episode["id"])
            self.set_state(episode["id"], "wartet")
            self.waiting.put((episode, self.path_of(episode)))
        self.say("{} Folgen in der Warteschlange.".format(len(self.queued_ids)))

    def stop(self):
        if self.queued_ids:
            self.stop_requested.set()
            self.say("Wird angehalten …")

    def download_worker(self):
        while True:
            episode, target = self.waiting.get()
            last_percent = [-1]

            def on_progress(received, total):
                percent = received * 100 // total if total else 0
                if percent != last_percent[0]:
                    last_percent[0] = percent
                    self.messages.put((self.show_progress, (episode, percent)))
            error = None
            try:
                if self.stop_requested.is_set():
                    raise Cancelled()
                download(episode["url"], target, on_progress, self.stop_requested.is_set)
            except Exception as problem:
                error = problem
            self.messages.put((self.download_finished, (episode, error)))

    def show_progress(self, episode, percent):
        self.progress["value"] = percent
        self.set_state(episode["id"], "{} %".format(percent))
        if not self.stop_requested.is_set():
            self.say("Lädt (noch {}): {}".format(len(self.queued_ids), episode["title"]))

    def download_finished(self, episode, error):
        self.queued_ids.discard(episode["id"])
        self.progress["value"] = 0
        if error is None:
            self.finished_count += 1
        elif not isinstance(error, Cancelled):
            self.failures.append(explain(error))
        failed = error is not None and not isinstance(error, Cancelled)
        self.set_state(episode["id"], "Fehler" if failed else self.state_of(episode))
        self.show_download_state()
        if self.queued_ids:
            return
        text = "Angehalten. " if self.stop_requested.is_set() else "Fertig. "
        text += "{} geladen.".format(self.finished_count)
        if self.failures:
            text += " {} fehlgeschlagen: {}".format(len(self.failures), self.failures[-1])
        self.stop_requested.clear()
        self.say(text)

    def power_off(self):
        if self.updating:
            if messagebox.askyesno("Ausschalten", "Der Computer wird gerade aktualisiert.\n\n"
                                                  "Danach von selbst ausschalten?"):
                self.stop_playing()
                self.power_off_after_update = True
                self.say("Der Computer schaltet sich nach der Aktualisierung von selbst aus.")
            return
        if not messagebox.askyesno("Ausschalten", "Den Computer jetzt ausschalten?"):
            return
        self.power_off_now()

    def power_off_now(self):
        self.stop_playing()                # sichert die Hörposition
        self.stop_requested.set()
        self.say("Der Computer wird ausgeschaltet …")

        def on_result(result, error):
            if error or result.returncode:
                self.stop_requested.clear()
                self.say("Ausschalten ist auf diesem Computer nicht freigegeben. Bitte über das Startmenü ausschalten.")
        self.in_background(lambda: subprocess.run(
            POWER_OFF, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL), on_result)

    def close(self):
        if self.queued_ids:
            if not messagebox.askyesno("Beenden", "Es wird noch geladen. Trotzdem beenden?"):
                return
            self.stop_playing()
            self.stop_requested.set()
            self.root.after(300, self.root.destroy)
        else:
            self.stop_playing()
            self.root.destroy()


def lock_instance():
    """Offene Sperrdatei, oder None, wenn die App schon läuft.

    Das System hebt die Sperre beim Beenden selbst auf, auch nach einem Absturz oder Stromausfall.
    """
    try:
        lock = open(str(LOCK_FILE), "a")
    except OSError:                        # nicht beschreibbar: lieber ohne Sperre als gar nicht starten
        return io.StringIO()
    try:
        if sys.platform == "win32":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    return lock


def main():
    parser = argparse.ArgumentParser(description="Hörstübchen: inoffizielle App für ARD Sounds")
    parser.add_argument("--fullscreen", action="store_true", help="bildschirmfüllend und ohne Fensterrahmen starten")
    parser.add_argument("--dark", action="store_true", help="dunkles Design")
    options = parser.parse_args()
    lock = lock_instance()
    if not lock:                           # schon offen: ohne Meldung wieder gehen
        return
    root = tk.Tk(className="hoerstuebchen")
    App(root, options.fullscreen, options.dark)
    root.mainloop()
    lock.close()                           # sofort, denn mpv wird noch kurz im Hintergrund beendet


if __name__ == "__main__":
    main()
