"""Sucht auf GitHub nach einer neuen Version und startet deren Installer."""
import hashlib
import json
import os
import platform
import re
import shlex
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass

from . import __version__, system
from .i18n import t

REPO = "phillhf/music-renamer"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
MAC_APP = "Music Renamer.app"  # so heißt die App im Disk-Image, auch wenn die installierte umbenannt wurde


def asset_pattern(macos=system.MACOS, machine=platform.machine(), linux=system.LINUX):
    if linux:
        return re.compile(rf"^music-renamer_[\d.]+_{'arm64' if machine == 'aarch64' else 'amd64'}\.deb$")
    if macos:
        return re.compile(rf"^Music-Renamer-[\d.]+-macOS-{'arm64' if machine == 'arm64' else 'intel'}\.dmg$")
    return re.compile(r"^Music-Renamer-Setup-[\d.]+\.exe$")


ASSET_PATTERN = asset_pattern()


@dataclass
class Release:
    version: str
    page: str
    asset_url: str
    asset_name: str
    digest: str


def parse_version(text):
    numbers = re.findall(r"\d+", text)
    return tuple(int(n) for n in numbers[:3]) + (0,) * (3 - len(numbers[:3]))


def _request(url):
    return urllib.request.Request(url, headers={
        "User-Agent": f"MusicRenamer/{__version__}", "Accept": "application/vnd.github+json"})


def parse_release(data, current=__version__):
    """Liefert das Release, falls es neuer ist als current und einen Installer hat."""
    tag = data.get("tag_name", "")
    if parse_version(tag) <= parse_version(current):
        return None
    for asset in data.get("assets", []):
        if ASSET_PATTERN.match(asset.get("name", "")):
            return Release(tag.lstrip("v"), data.get("html_url", ""),
                           asset["browser_download_url"], asset["name"], asset.get("digest") or "")
    return None


def check_latest(current=__version__):
    with urllib.request.urlopen(_request(API_URL), timeout=15, context=system.SSL_CONTEXT) as response:
        return parse_release(json.load(response), current)


def download(release, progress=lambda percent: None):
    target = os.path.join(tempfile.mkdtemp(prefix="musicrenamer-update-"), release.asset_name)
    digest = hashlib.sha256()
    with urllib.request.urlopen(_request(release.asset_url), timeout=60, context=system.SSL_CONTEXT) as response, \
            open(target, "wb") as f:
        total = int(response.headers.get("Content-Length") or 0)
        loaded = 0
        while chunk := response.read(256 * 1024):
            f.write(chunk)
            digest.update(chunk)
            loaded += len(chunk)
            if total:
                progress(loaded * 100 // total)
    if release.digest and release.digest != f"sha256:{digest.hexdigest()}":
        os.remove(target)
        raise ValueError("Prüfsumme des Downloads stimmt nicht")
    return target


def can_self_update():
    return bool(getattr(sys, "frozen", False))


def mac_app_bundle(executable=None):
    """Die laufende .app, wenn sie sich selbst ersetzen kann, sonst None.

    Nicht ersetzbar ist eine App, die direkt aus dem Disk-Image läuft, eine, die macOS aus Sicherheitsgründen
    an einen Zufallsort verschoben hat (App Translocation), und eine in einem Ordner ohne Schreibrecht.
    """
    executable = executable or sys.executable
    app = os.path.dirname(os.path.dirname(os.path.dirname(executable)))
    if not app.endswith(".app") or app.startswith("/Volumes/") or "/AppTranslocation/" in app:
        return None
    return app if os.access(os.path.dirname(app), os.W_OK) else None


def mac_update_script(image, app, pid, log, restart=True):
    """Shell-Skript, das nach dem Ende der App die neue Version aus dem Disk-Image an ihren Platz legt.

    Die alte App wird erst entfernt, wenn die neue vollständig kopiert ist; scheitert etwas, kommt die
    alte zurück und das Disk-Image öffnet sich zum Ersetzen von Hand.
    """
    q = shlex.quote
    reopen_image = 'open "$image"' if restart else "true"
    reopen_app = 'open "$app"' if restart else "true"
    return f"""#!/bin/bash
exec >> {q(log)} 2>&1
echo "$(date): Update von {q(app)} aus {q(image)}"
app={q(app)}
image={q(image)}
for i in $(seq 1 120); do kill -0 {int(pid)} 2>/dev/null || break; sleep 0.5; done
mount=$(mktemp -d /tmp/musicrenamer-image.XXXXXX)
fail() {{
    echo "Fehler: $1"
    if [ -d "$app.alt" ] && [ ! -d "$app" ]; then mv "$app.alt" "$app"; fi
    rm -rf "$app.neu"
    hdiutil detach "$mount" -quiet 2>/dev/null
    {reopen_image}
    exit 1
}}
hdiutil attach "$image" -nobrowse -readonly -mountpoint "$mount" -quiet || fail "Disk-Image laesst sich nicht oeffnen"
[ -d "$mount/{MAC_APP}" ] || fail "keine App im Disk-Image"
rm -rf "$app.neu" "$app.alt"
ditto "$mount/{MAC_APP}" "$app.neu" || fail "Kopieren fehlgeschlagen"
[ -x "$app.neu/Contents/MacOS/{MAC_APP[:-4]}" ] || fail "neue App unvollstaendig"
mv "$app" "$app.alt" || fail "alte App laesst sich nicht verschieben"
mv "$app.neu" "$app" || fail "neue App laesst sich nicht an ihren Platz legen"
rm -rf "$app.alt"
hdiutil detach "$mount" -quiet
rmdir "$mount" 2>/dev/null
rm -f "$image"
echo "$(date): fertig"
{reopen_app}
"""


def start_mac_update(image, app, log):
    script = os.path.join(os.path.dirname(image), "update.sh")
    with open(script, "w", encoding="utf-8") as f:
        f.write(mac_update_script(image, app, os.getpid(), log))
    subprocess.Popen(["/bin/bash", script], start_new_session=True, close_fds=True)


def start_installer(path, log=None):
    """Startet das Setup still; es beendet die App und startet sie danach neu.

    Auf dem Mac tauscht ein Hilfsskript die App nach dem Beenden aus; wo das nicht geht, öffnet sich
    das Disk-Image zum Ersetzen von Hand. Unter Linux fragt das System nach dem Passwort, das Paket läuft dann über apt.
    """
    if system.LINUX:
        try:
            subprocess.run(["pkexec", "apt-get", "install", "-y", path], check=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise RuntimeError(t("Installation fehlgeschlagen ({reason}). Von Hand: sudo apt install {path}", reason=exc, path=path)) from exc
        subprocess.Popen(["music-renamer"], start_new_session=True)
        return
    if system.MACOS:
        app = mac_app_bundle()
        if app:
            start_mac_update(path, app, log or os.path.join(os.path.dirname(path), "update-protokoll.txt"))
        else:
            subprocess.Popen(["open", path])
        return
    subprocess.Popen([path, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RESTARTAPP=1"],
                     close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
