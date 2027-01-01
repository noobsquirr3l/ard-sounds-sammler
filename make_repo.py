"""Baut die signierte apt-Quelle für GitHub Pages. Wird von GitHub Actions aufgerufen.

    APT_SIGNING_KEY=<privater Schlüssel> python make_repo.py https://name.github.io/repo ausgabeordner
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from email.utils import formatdate
from pathlib import Path

from build_deb import NAME, VERSION, build

PAGE = """<!DOCTYPE html>
<html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Hörstübchen</title>
<style>body{{font:1.3em/1.5 sans-serif;max-width:34em;margin:2em auto;padding:0 1em}}
a.button{{display:inline-block;padding:.7em 1.2em;background:#1c4f8a;color:#fff;border-radius:.4em}}</style>
<h1>Hörstübchen</h1>
<p>Inoffizielle App für ARD Sounds. Für Linux Mint, Ubuntu, Debian und MX.
Kein Angebot der ARD und nicht mit ihr verbunden.</p>
<p><a class="button" href="{name}.deb">Version {version} herunterladen</a></p>
<ol><li>Herunterladen</li><li>Datei doppelklicken und „Installieren“ wählen</li>
<li>Im Startmenü „Hörstübchen“ öffnen</li></ol>
<p>Neue Versionen erscheinen danach in der normalen Aktualisierungsverwaltung.</p></html>
"""


def gpg(home, *arguments, **options):
    return subprocess.run(["gpg", "--homedir", home, "--batch", "--yes", "--quiet", *arguments],
                          check=True, stdout=subprocess.PIPE, **options).stdout


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    url, output = sys.argv[1].rstrip("/"), Path(sys.argv[2])
    if not re.fullmatch(r"https?://[A-Za-z0-9.:/_~-]+", url):
        sys.exit("Unerwartete Adresse: " + url)
    private_key = os.environ.get("APT_SIGNING_KEY", "").strip()
    if "PRIVATE KEY BLOCK" not in private_key:
        sys.exit("Das Secret APT_SIGNING_KEY fehlt oder enthält keinen privaten Schlüssel.")
    output.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as home:
        gpg(home, "--import", input=(private_key + "\n").encode())
        package = output / "{}_{}_all.deb".format(NAME, VERSION)
        build(package, VERSION, url, gpg(home, "--export"))
        shutil.copyfile(package, output / (NAME + ".deb"))    # gleichbleibende Adresse zum Herunterladen

        content = package.read_bytes()
        fields = subprocess.run(["dpkg-deb", "--field", str(package)], check=True, stdout=subprocess.PIPE).stdout
        index = fields.decode().rstrip("\n") + "\nFilename: ./{}\nSize: {}\nSHA256: {}\n\n".format(
            package.name, len(content), hashlib.sha256(content).hexdigest())
        (output / "Packages").write_text(index, encoding="utf-8")
        data = index.encode()
        (output / "Release").write_text(
            "Origin: {0}\nLabel: {0}\nSuite: stable\nCodename: stable\nArchitectures: all\nDate: {1}\n"
            "SHA256:\n {2} {3} Packages\n".format(
                NAME, formatdate(usegmt=True).replace("GMT", "UTC"), hashlib.sha256(data).hexdigest(), len(data)),
            encoding="utf-8")
        for mode, name in (("--clearsign", "InRelease"), ("--detach-sign", "Release.gpg")):
            gpg(home, "--digest-algo", "SHA512", "--armor", "--output", str(output / name), mode,
                str(output / "Release"))
    (output / "index.html").write_text(PAGE.format(name=NAME, version=VERSION), encoding="utf-8")
    print("Fertig:", ", ".join(sorted(path.name for path in output.iterdir())))


if __name__ == "__main__":
    main()
