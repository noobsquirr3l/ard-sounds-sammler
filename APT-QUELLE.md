# apt-Quelle über GitHub Pages

Einmal eingerichtet, erscheinen neue Versionen auf den Geräten in der normalen Aktualisierungsverwaltung.
Das Paket trägt Quelle und Schlüssel bei der Installation selbst ein.

## Einmal einrichten

1. **Schlüssel erzeugen**, in der Container-Shell:

       cd /workspace/subrepos/hoerstuebchen-desktop && uv run --no-project --managed-python --python 3.12 --with pysequoia==0.1.37 python -W ignore create_key.py

   Er liegt danach in `/workspace/subrepos/ard-sounds-schluessel/PRIVAT-apt-schluessel.txt`. **Sofort auf einen
   USB-Stick sichern.** Geht er verloren, brauchen alle Geräte von Hand ein neues `.deb`. Wer ihn hat, kann den
   Geräten Software unterschieben: nie hochladen, nie verschicken.
2. **Neues öffentliches Repo** auf github.com anlegen, z. B. `hoerstuebchen-desktop`, mit Haken bei „Add a README file“.
   Der Zweig muss `main` heißen.
3. Im Repo **Settings → Pages → Source: „GitHub Actions“** wählen.
4. **Settings → Secrets and variables → Actions → New repository secret**: Name `APT_SIGNING_KEY`, als Wert den
   gesamten Inhalt der Schlüsseldatei einfügen, mit den Zeilen `BEGIN` und `END`.
5. **Add file → Upload files**: `hoerstuebchen.pyw`, `build_deb.py` und `make_repo.py` hochladen.
6. **Add file → Create new file**: als Namen `.github/workflows/apt-quelle.yml` eintippen und den Inhalt der
   gleichnamigen Datei aus diesem Ordner einfügen. Mit dem Speichern startet die erste Veröffentlichung.
7. Unter **Actions** warten, bis der Lauf grün ist. Die Download-Seite liegt dann unter
   `https://<konto>.github.io/<repo>/`.

Auf jedem Gerät einmal das `.deb` von dieser Seite installieren. Das `.deb` aus diesem Ordner („~lokal“) kennt die
Quelle nicht und bekommt keine Updates.

## Neue Version veröffentlichen

1. In `build_deb.py` `VERSION` erhöhen, z. B. auf 1.6.
2. Im öffentlichen Repo zuerst `hoerstuebchen.pyw` hochladen, falls geändert, zuletzt `build_deb.py`. Das startet die
   Veröffentlichung.

Ohne höhere `VERSION` bemerken die Geräte nichts.

## Grenzen

- Nur für Systeme mit `apt` (Mint, Ubuntu, Debian, MX).
- Die Updates werden angezeigt; ob sie ohne Klick installiert werden, hängt von den Einstellungen des Geräts ab.
- Der Umzug auf ein anderes Konto oder Repo ändert die Adresse. Dann ist wieder ein neues `.deb` nötig.
- Beim Deinstallieren verschwinden auch Quelle und Schlüssel.
