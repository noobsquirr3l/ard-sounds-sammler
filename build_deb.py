"""Baut hoerstuebchen.deb: per Doppelklick installierbar, mit Eintrag im Startmenü.

Von Hand gebaut heißt die Version z. B. 1.5~lokal. Das gilt als älter als 1.5, deshalb
ersetzt die Fassung aus der apt-Quelle (siehe make_repo.py) sie beim nächsten Update.
"""
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = "hoerstuebchen"
VERSION = "1.25"    # für jede Veröffentlichung erhöhen, sonst bemerkt apt sie nicht
KEYRING = "usr/share/keyrings/" + NAME + ".gpg"

CONTROL = """Package: hoerstuebchen
Version: {version}
Section: sound
Priority: optional
Architecture: all
Depends: python3 (>= 3.7), python3-tk, mpv, python3-pil, python3-pil.imagetk, ca-certificates, xdg-utils, fonts-dejavu-core
Conflicts: ard-sounds-sammler
Replaces: ard-sounds-sammler
Maintainer: Hoerstuebchen <noreply@example.invalid>
Description: Inoffizielle App fuer ARD Sounds
 Podcasts suchen, hoeren und speichern, auch auf alten Netbooks.
 Kein Angebot der ARD und nicht mit ihr verbunden.
"""

DESKTOP = """[Desktop Entry]
Type=Application
Name=Hörstübchen
Comment=Inoffizielle App für ARD Sounds
Exec=/usr/bin/hoerstuebchen
Icon=audio-x-generic
Terminal=false
Categories=AudioVideo;Audio;
StartupWMClass=hoerstuebchen
"""


def write(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)


def build(output, version, source_url=None, public_key=None):
    """Mit source_url und public_key trägt das Paket seine eigene Update-Quelle ein."""
    with tempfile.TemporaryDirectory() as temporary:
        tree = Path(temporary) / "tree"
        write(tree / "DEBIAN/control", CONTROL.format(version=version))
        write(tree / "usr/share/applications" / (NAME + ".desktop"), DESKTOP)
        program = tree / "usr/bin" / NAME
        source, placeholder = (HERE / "hoerstuebchen.pyw").read_text(encoding="utf-8"), 'VERSION = "Entwicklung"'
        if source.count(placeholder) != 1:
            raise SystemExit("In hoerstuebchen.pyw fehlt die Zeile " + placeholder)
        write(program, source.replace(placeholder, 'VERSION = "{}"'.format(version)))    # steht unten links im Fenster
        program.chmod(0o755)
        write(tree / "usr/lib" / NAME / "system-update", (HERE / "system-update.sh").read_text(encoding="utf-8"), 0o755)
        if source_url:
            # Bewusst keine "conffile": So verschwindet die Quelle beim Deinstallieren mit.
            write(tree / "etc/apt/sources.list.d" / (NAME + ".list"),
                  "deb [signed-by=/{}] {}/ ./\n".format(KEYRING, source_url))
            write(tree / KEYRING, "")
            (tree / KEYRING).write_bytes(public_key)
        for folder in [tree, *(path for path in tree.rglob("*") if path.is_dir())]:
            folder.chmod(0o755)
        # xz statt zstd: ältere Paketverwaltungen kennen zstd nicht
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(tree), str(output)], check=True)


if __name__ == "__main__":
    build(HERE / (NAME + ".deb"), VERSION + "~lokal")
