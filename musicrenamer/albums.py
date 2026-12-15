"""Betrachtet einen Ordner als Album, statt jeden Titel einzeln einzuordnen.

Einzeln passt ein Song oft besser zu einem Sampler. Stimmen aber mehrere Titel eines
Ordners in einem Album überein, bekommen sie dieses Album. Ein Ordner darf auch mehrere
Alben enthalten; sie werden nacheinander herausgelöst.
"""
import heapq
import os
from collections import Counter, defaultdict

from .i18n import t
from .job import job

MIN_TRACKS = 3
MIN_SHARE = 0.6
CLEAR_MAJORITY = 5  # so viele Titel eines Albums reichen auch in einem gemischten Ordner
VARIOUS = "Various Artists"


def _entry(found, group):
    """Der beste Eintrag dieses Albums; mehrere Auflagen zählen als ein Album."""
    entries = [r for r in found.get("releases", []) if r["group"] == group]
    return min(entries, key=lambda r: (r["rank"], r["date"] or "9999")) if entries else None


def _best_group(matches):
    votes = Counter()
    for found in matches:
        votes.update({r["group"] for r in found.get("releases", []) if r["group"]})
    if not votes:
        return None
    # Bei Gleichstand gewinnt das Studioalbum
    group = min(votes, key=lambda g: (-votes[g], min(
        (r["rank"] for f in matches for r in f.get("releases", []) if r["group"] == g))))
    enough = votes[group] >= MIN_TRACKS and (
        votes[group] >= MIN_SHARE * len(matches) or votes[group] >= CLEAR_MAJORITY)
    return group if enough else None


def _assign(members, group):
    years = [entry["date"][:4] for _, entry in members if entry["date"]]
    artists = {found.get("artist") for found, _ in members}
    for found, entry in members:
        found.update(album=entry["title"], group=group,
                     albumartist=next(iter(artists)) if len(artists) == 1 else VARIOUS)
        if entry["track"]:
            found["track"] = entry["track"]
        if entry.get("id"):
            found.update(release_id=entry["id"], disc=entry.get("disc", ""), tracks=entry.get("tracks", ""))
        if years:
            found["year"] = min(years)


def align_albums(matches):
    """Passt die Treffer aus (Track, Treffer)-Paaren an; gibt die Zahl angepasster Titel zurück."""
    folders = defaultdict(list)
    for track, found in matches:
        folders[os.path.dirname(track.path)].append(found)
    aligned = 0
    for number, (folder, remaining) in enumerate(folders.items(), 1):
        job.step(number - 1, len(folders), t("Alben zuordnen"))
        job.detail(t("Album-Ordner: {path} ({count} Titel)", path=folder, count=len(remaining)))
        aligned += _align_folder(remaining)
    job.step(len(folders), len(folders), t("Alben zuordnen"))
    return aligned


def _align_folder(founds):
    """Löst nacheinander die Alben eines Ordners heraus, wie _best_group es auf dem Rest täte.

    Stimmen werden mitgeführt statt jedes Mal neu gezählt: Ein Ordner mit 55 000 Titeln
    (eine flache Sammlung) brauchte sonst Stunden, jetzt Sekunden.
    """
    groups_of = [{r["group"] for r in found.get("releases", []) if r["group"]} for found in founds]
    members = defaultdict(list)
    for index, groups in enumerate(groups_of):
        for group in groups:
            members[group].append(index)
    votes = Counter({group: len(indexes) for group, indexes in members.items()})
    heap = [(-count, group) for group, count in votes.items()]
    heapq.heapify(heap)
    alive = [True] * len(founds)
    left, aligned = len(founds), 0

    keys = {}

    def tie_key(group):
        # Wie in _best_group: Studioalbum zuerst, sonst das zuerst gezählte Album.
        # Der Schlüssel ändert sich nur, wenn ein Titel des Albums wegfällt, und dann ändern sich auch die Stimmen.
        cached = keys.get(group)
        if cached and cached[0] == votes[group]:
            return cached[1]
        indexes = [i for i in members[group] if alive[i]]
        key = (min(r["rank"] for i in indexes for r in founds[i].get("releases", []) if r["group"] == group), indexes[0])
        keys[group] = (votes[group], key)
        return key

    while heap:
        top = -heap[0][0]
        if votes[heap[0][1]] != top:  # veralteter Eintrag: mit aktuellem Stand neu einsortieren
            _, group = heapq.heappop(heap)
            if votes[group]:
                heapq.heappush(heap, (-votes[group], group))
            continue
        tied, stale = [], []
        while heap and -heap[0][0] == top:
            _, group = heapq.heappop(heap)
            (tied if votes[group] == top else stale).append(group)
        for group in stale:
            if votes[group]:
                heapq.heappush(heap, (-votes[group], group))
        group = min(tied, key=tie_key)
        for other in tied:
            if other != group:
                heapq.heappush(heap, (-top, other))
        if not (top >= MIN_TRACKS and (top >= MIN_SHARE * left or top >= CLEAR_MAJORITY)):
            break
        chosen = [i for i in members[group] if alive[i]]
        _assign([(founds[i], _entry(founds[i], group)) for i in chosen], group)
        for i in chosen:
            alive[i] = False
            for other in groups_of[i]:
                votes[other] -= 1
        left -= len(chosen)
        aligned += len(chosen)
    return aligned
