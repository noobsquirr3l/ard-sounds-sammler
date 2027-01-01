"""Erzeugt einmalig den Signaturschlüssel der apt-Quelle.

Er liegt absichtlich neben dem Projektordner, damit er nicht versehentlich mit hochgeladen wird.
"""
import os
import sys
from pathlib import Path

from pysequoia import Cert

FOLDER = Path(__file__).resolve().parent.parent / "ard-sounds-schluessel"
KEY_FILE = FOLDER / "PRIVAT-apt-schluessel.txt"


def main():
    if KEY_FILE.exists():
        sys.exit("Es gibt schon einen Schlüssel, er bleibt unverändert: {}".format(KEY_FILE))
    FOLDER.mkdir(mode=0o700, exist_ok=True)
    (FOLDER / ".gitignore").write_text("*\n")    # git übersieht den ganzen Ordner
    # Ohne Ablaufdatum: Sonst kämen irgendwann auf allen Geräten keine Updates mehr an.
    key = Cert.generate("ARD-Sounds-Sammler apt-Quelle", validity_seconds=None)
    with os.fdopen(os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as output:
        output.write(str(key.secrets))
    print("Privater Schlüssel: {}\nJetzt sichern, z. B. auf einem USB-Stick, und niemandem geben.".format(KEY_FILE))


if __name__ == "__main__":
    main()
