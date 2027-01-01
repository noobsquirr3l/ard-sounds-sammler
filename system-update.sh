#!/bin/sh
# Aktualisiert das ganze System ohne Rückfragen. Wird von der App per sudo gestartet
# und nimmt absichtlich keine Argumente an, damit die sudo-Regel nichts weiter erlaubt.
[ $# -eq 0 ] || exit 2
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH DEBIAN_FRONTEND=noninteractive APT_LISTCHANGES_FRONTEND=none
exec </dev/null >/var/log/hoerstuebchen-update.log 2>&1
date

# Hinter der Wiedergabe zurückstehen
renice -n 19 -p $$ >/dev/null
ionice -c 3 -p $$

# Repariert ein früher abgebrochenes Update. Geänderte Einstellungsdateien bleiben, wie sie sind.
dpkg --force-confdef --force-confold --configure -a
apt-get update
apt-get -y --with-new-pkgs -o DPkg::Lock::Timeout=600 \
    -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold upgrade
result=$?
apt-get clean    # der Platz auf dem Netbook ist knapp
echo "Ergebnis: $result"
date
exit $result
