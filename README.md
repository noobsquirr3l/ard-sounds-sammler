# Hörstübchen Desktop

Inoffizielle App für ARD Sounds (früher ARD Audiothek): ein Fensterprogramm zum Suchen, Hören und Speichern von Podcasts.
Kein Angebot der ARD und nicht mit ihr verbunden. Fürs Handy gibt es
[Hörstübchen Android](https://github.com/noobsquirr3l/hoerstuebchen-android). Bedienbar ohne Terminal und gedacht für kleine, alte Rechner: Es läuft auf einem Samsung N220 (Atom, 2 GB RAM, 1024x600) mit antiX 26.

## Installieren

**Debian, antiX, MX, Mint, Ubuntu:** das `.deb` von https://noobsquirr3l.github.io/hoerstuebchen-desktop/ herunterladen
und per Doppelklick installieren, oder im Terminal im Download-Ordner:

    sudo apt install ./hoerstuebchen*.deb

Internet muss an sein, fehlende Teile (mpv, Tk, Pillow) kommen mit. Das Paket trägt seine Update-Quelle selbst ein;
neue Versionen kommen danach mit `sudo apt update` und `sudo apt upgrade`. Das `.deb` aus diesem Repo („~lokal“) kennt
die Quelle nicht und ist nur zum Ausprobieren.

**Windows:** Python ab 3.7 von python.org installieren, dann Doppelklick auf `hoerstuebchen.pyw`. Ohne Pillow fehlen die
Titelbilder, ohne mpv das automatische Weiterspielen. Den Kiosk-Modus gibt es nur unter Linux.

## Starten

Im Startmenü unter „Unterhaltungsmedien“ oder „Multimedia“, oder:

    hoerstuebchen
    hoerstuebchen --fullscreen

`--fullscreen` startet bildschirmfüllend ohne Fensterrahmen und mit einem Knopf „Beenden“.
`--dark` startet im dunklen Design. Beides lässt sich kombinieren:

    hoerstuebchen --fullscreen --dark

Dauerhaft dunkel: im Kiosk-Modus `--dark` in `~/.icewm/startup` anhängen. Fürs Startmenü eine eigene Kopie des Eintrags
anlegen, sie übersteht Updates; in antiX danach das Menü mit `desktop-menu --write-out` erneuern:

    mkdir -p ~/.local/share/applications
    sed 's/^Exec=.*/& --dark/' /usr/share/applications/hoerstuebchen.desktop > ~/.local/share/applications/hoerstuebchen.desktop

## Bedienung

- Beim Start stehen links die Empfehlungen von ardsounds.de, die erste ist schon geöffnet. Oben lässt sich nach einem
  Begriff suchen oder ein Link von ardsounds.de einfügen.
- Links eine Sendung anklicken, rechts eine Folge, dann „Abspielen“ (oder Doppelklick). Danach läuft automatisch die
  nächste Folge der Liste.
- Die laufende Folge ist farbig und trägt ein ▶, bis zum Ende gehörte tragen ein ✓. Lange Titel sind in
  der Liste abgeschnitten; den ganzen zeigt ein Klick auf die Folge, über der Beschreibung.
- „Stopp“ merkt sich je Sendung Folge und Stelle, auch über einen Neustart. „Abspielen“ macht dort weiter.
- **Spulen:** unten in die flache Leiste klicken oder den Schieber ziehen, vor und zurück. Das geht auch nach „Stopp“. Die
  Leiste endet zehn Sekunden vor Schluss, damit eine Folge nicht aus Versehen als gehört gilt. Unter Windows setzt der Ton
  beim Spulen kurz aus.
- Neuestes steht oben. Mehrteiler und Staffeln bleiben zusammen und laufen als Teil 1, 2, 3 …
- „Lesezeichen hinzufügen“ legt die Sendung links unten ab; ist sie schon dort, entfernt der Knopf sie wieder.
- Menü „Erweitert“, zum Hören nicht nötig: Folgen speichern, Ordner öffnen, Speicherort ändern. Gespeichert wird in
  `Podcasts/<Sendung>/` im persönlichen Ordner. **Zu Ende gehörte Dateien werden gelöscht**, um Platz zu sparen.
- **Playlists**, nur auf Wunsch: „Erweitert“ → „Playlists verwenden“ anhaken. Danach fügt ein Rechtsklick eine oder mehrere
  markierte Folgen einer Playlist hinzu. Playlists stehen links unten hinter den Lesezeichen und spielen in der eigenen
  Reihenfolge; ein Rechtsklick auf eine Folge darin verschiebt oder entfernt sie, einer auf die Playlist benennt sie um oder
  löscht sie. „Erweitert“ → „Alle laden“ speichert die ganze Playlist. Geladene Folgen aus Playlists bleiben nach dem Hören
  erhalten.
- Die App lässt sich nur einmal öffnen. Ein zweiter Start endet ohne Meldung.
- Unten links steht die Version. Unten rechts steht, ob ARD Sounds erreichbar ist: „Internet: verbunden“ oder „Internet: getrennt“.

## Kiosk-Modus in antiX

Das Netbook startet direkt in die App, lässt sich über sie ausschalten und hält sich selbst aktuell. Ohne die Datei aus
Schritt 1 ist es eine ganz normale App: kein Knopf „Ausschalten“, keine Systemupdates.

Alle Befehle einmal im Terminal ausführen, als der Benutzer, der die App benutzt (nicht als root, sonst steht der
falsche Name in den Regeln).

### 1. Kiosk-Modus einschalten

    echo "kiosk=1" > ~/.hoerstuebchen.conf

Die App liest die Datei beim Start. Damit gibt es:

- **Knopf „Ausschalten“** unten rechts, mit Rückfrage. Während eines Systemupdates wartet er auf dessen Ende.
- **Automatische Systemupdates:** Kurz nach dem Start aktualisiert die App im Hintergrund das ganze System
  (`apt-get update` und `upgrade`), auch den Kernel, und zeigt solange „Aktualisierung ...“. Wurde sie selbst erneuert,
  startet sie sich neu, sobald nichts läuft und eine Minute lang niemand etwas bedient hat.

Beides braucht die Regeln aus Schritt 2. Abschalten: `rm ~/.hoerstuebchen.conf`. Bildschirmfüllend startet die App
unabhängig davon mit `--fullscreen`.

### 2. sudo-Regeln

Knopf „Ausschalten“:

    echo "$USER ALL=(root) NOPASSWD: /usr/sbin/shutdown -h now" | sudo tee /etc/sudoers.d/hoerstuebchen-ausschalten
    sudo chmod 440 /etc/sudoers.d/hoerstuebchen-ausschalten

Automatische Systemupdates:

    echo "$USER ALL=(root) NOPASSWD: /usr/lib/hoerstuebchen/system-update \"\"" | sudo tee /etc/sudoers.d/hoerstuebchen-update
    sudo chmod 440 /etc/sudoers.d/hoerstuebchen-update

Prüfen, es darf kein Fehler kommen:

    sudo visudo -c

Für den Benutzer `oma` steht danach in den beiden Dateien:

    oma ALL=(root) NOPASSWD: /usr/sbin/shutdown -h now
    oma ALL=(root) NOPASSWD: /usr/lib/hoerstuebchen/system-update ""

Die Regeln gelten nur für genau diese Befehle; das `""` verbietet zusätzliche Argumente. `apt` selbst freizugeben käme
einem Root-Zugang ohne Passwort gleich. Das Paket richtet die Regeln absichtlich nicht selbst ein. Ohne die erste zeigt
„Ausschalten“ nur einen Hinweis an, ohne die zweite passiert beim Update nichts.

Protokoll der Updates: `/var/log/hoerstuebchen-update.log`, am Ende sollte `Ergebnis: 0` stehen.

### 3. Lautstärke dauerhaft machen

Einstellen und in einer eigenen Datei speichern. `0` ist die Nummer der Soundkarte, siehe `cat /proc/asound/cards`:

    alsamixer -c 0
    /usr/sbin/alsactl -f ~/.asound-netbook.state store 0

`M` schaltet in alsamixer stumm und wieder laut (`MM` = stumm), `Esc` beendet. Geladen wird die Datei im nächsten
Schritt. Für eine andere Lautstärke beide Befehle wiederholen.

### 4. Beim Anmelden starten

In `~/.icewm/startup` eintragen (neue Datei: erste Zeile `#!/bin/sh`):

    (for n in 1 2 3 4 5 6; do sleep 4; /usr/sbin/alsactl -f "$HOME/.asound-netbook.state" restore 0; done) >"$HOME/.asound-netbook.log" 2>&1 &
    hoerstuebchen --fullscreen &

Danach ausführbar machen:

    chmod +x ~/.icewm/startup

Die Lautstärke wird mehrmals gesetzt, weil die Soundkarte beim Anmelden manchmal noch nicht bereit ist. Wer sie in den
ersten 24 Sekunden ändert, dem wird sie zurückgestellt.

Damit niemand ein Passwort eintippen muss, zusätzlich die automatische Anmeldung für diesen Benutzer einschalten, in
den Einstellungen des Systems oder des Anmeldemanagers.

### In Debian

Es geht genauso, mit diesen Unterschieden:

| | antiX | Debian |
|---|---|---|
| sudo | eingerichtet | Fehlt es: als root `apt install sudo` und `/usr/sbin/adduser NAME sudo`, dann neu anmelden |
| sudo-Regeln | wie oben | gleich. Der Pfad muss `/usr/sbin/shutdown` heißen, denn diesen ruft die App auf |
| Autostart | `~/.icewm/startup` | GNOME, KDE, Xfce, LXQt …: `.desktop`-Datei in `~/.config/autostart/`, siehe unten |
| Lautstärke | Schritt 3 und 4 | merkt sich das System meist selbst; mit reinem ALSA reicht `sudo alsactl store` |

Autostart in Debian:

    mkdir -p ~/.config/autostart
    sed 's/^Exec=.*/& --fullscreen/' /usr/share/applications/hoerstuebchen.desktop > ~/.config/autostart/hoerstuebchen.desktop

### Wenn das Netbook beim Start hängen bleibt

Blieb das N220 manchmal gleich nach GRUB mit blinkendem Cursor stehen, half die Kernel-Option `nokaslr`:

    sudo cp /etc/default/grub /etc/default/grub.bak
    grep -q nokaslr /etc/default/grub || sudo sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT="/&nokaslr /' /etc/default/grub
    sudo update-grub

Nach dem Neustart muss `nokaslr` in `cat /proc/cmdline` stehen. Die Option schaltet eine Schutzfunktion des Kernels ab,
also nur bei diesem Problem verwenden.

## Umstieg vom ARD-Sounds-Sammler

So hieß die App bis Version 1.15. Das neue Paket ersetzt das alte und übernimmt Lesezeichen, Hörstellen und Speicherort.
Zuerst das neue `.deb` installieren wie oben. Nur im Kiosk-Modus danach noch:

    mv ~/.ard-sounds-sammler.conf ~/.hoerstuebchen.conf
    sed -i 's/ard-sounds-sammler/hoerstuebchen/g' ~/.icewm/startup
    sudo rm -f /etc/sudoers.d/ard-sounds-ausschalten /etc/sudoers.d/ard-sounds-update

und die sudo-Regeln aus Schritt 2 neu anlegen. In Debian statt der `startup`-Datei den Autostart neu anlegen und
`~/.config/autostart/ard-sounds-sammler.desktop` löschen.

## Entwickeln

Im Playground-Container, ohne Fenster nur mit `--help` oder den Tests prüfbar:

    cd /workspace/subrepos/hoerstuebchen-desktop && uv run --no-project --managed-python --python 3.12 --with pillow python hoerstuebchen.pyw --help
    cd /workspace/subrepos/hoerstuebchen-desktop && uv run --no-project --managed-python --python 3.12 --with pytest python -m pytest -q
    cd /workspace/subrepos/hoerstuebchen-desktop && python build_deb.py

Das Python von uv bringt Tk mit, das im Container sonst fehlt. Veröffentlichen über GitHub Pages:
[APT-QUELLE.md](APT-QUELLE.md).

## Bekannte Grenzen

- Ohne `mpv` öffnen sich nur gespeicherte Folgen, einzeln im normalen Audioprogramm.
- Mehrteiler werden am Titel erkannt: „(2/3)“, „Teil 2“, „(2)“, „S04E02“. Fehlt das, zählt das Datum.
- Folgen, für die die ARD keinen Download anbietet, stehen als „gesperrt“ in der Liste.
- Abgebrochene Downloads beginnen von vorn. Neue Folgen werden nicht automatisch geladen.
- Die Suche zeigt höchstens 50 Sendungen.
- Ist nur die ARD-Seite gestört, steht trotzdem „Internet: getrennt“ da.
- Wer während eines Systemupdates den Netzschalter drückt, bricht es ab; der nächste Lauf versucht, es zu reparieren.
- Die Schnittstelle der ARD ist nicht garantiert. Ändert sie sich, muss das Programm angepasst werden.
- Nur für den privaten Gebrauch.
