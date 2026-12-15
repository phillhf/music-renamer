"""Tests für Formate, Klangvergleich, Alben, Cover, Songtexte und Muster."""
import contextlib
import http.client
import io
import os
import sqlite3
import ssl
import sys
import tempfile
import unittest
from types import SimpleNamespace
import urllib.error
import urllib.request
from argparse import Namespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_musicrenamer import Base, make_mp3

from musicrenamer import albums, cli, fingerprint, genres, journal, library, lookup, name_builder, tags
from musicrenamer.dupes import find_duplicates
from musicrenamer.job import Cancelled, job

JPEG = b"\xff\xd8\xff\xe0" + b"bild" * 50
PNG = b"\x89PNG\r\n\x1a\n" + b"bild" * 50


def make_flac(path, md5=1):
    """Kleinste gültige FLAC-Datei; mutagen braucht nur den STREAMINFO-Block."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fields = (44100 << 44) | (1 << 41) | (15 << 36) | 441000
    info = (4096).to_bytes(2, "big") * 2 + bytes(6) + fields.to_bytes(8, "big") + md5.to_bytes(16, "big")
    with open(path, "wb") as f:
        f.write(b"fLaC\x80\x00\x00\x22" + info + bytes(64))


class Formats(Base):
    def test_flac_roundtrip_with_cover_and_lyrics(self):
        path = self.path("a.flac")
        make_flac(path)
        tags.write_tags(path, {"artist": "Die Ärzte", "albumartist": "Band", "year": "1998", "track": "3",
                               "cover": PNG, "lyrics": "Text"})
        values = library.read_file(path)
        self.assertEqual((values["artist"], values["albumartist"], values["year"], values["track"]),
                         ("Die Ärzte", "Band", "1998", "3"))
        self.assertTrue(values["has_cover"] and values["has_lyrics"])
        tags.write_tags(path, {"cover": "", "lyrics": "", "artist": ""})
        values = library.read_file(path)
        self.assertFalse(values["has_cover"] or values["has_lyrics"] or values["artist"])

    def test_mp3_cover_and_lyrics(self):
        path = self.path("a.mp3")
        make_mp3(path, 1, tags={"artist": "A", "albumartist": "B", "cover": JPEG, "lyrics": "Text"})
        values = library.read_file(path)
        self.assertEqual(values["albumartist"], "B")
        self.assertTrue(values["has_cover"] and values["has_lyrics"])

    def test_scan_finds_all_extensions_but_ignores_others(self):
        make_mp3(self.path("a.mp3"), 1)
        make_flac(self.path("b.FLAC"))
        open(self.path("c.txt"), "w").close()
        names = sorted(os.path.basename(t.path) for t in self.tracks())
        self.assertEqual(names, ["a.mp3", "b.FLAC"])

    def test_broken_file_is_reported_not_fatal(self):
        os.makedirs(self.root)
        with open(self.path("kaputt.m4a"), "wb") as f:
            f.write(b"kein audio")
        errors = library.scan(self.root, self.db, progress=lambda m: None)
        self.assertEqual(len(errors), 1)

    def test_flac_with_same_audio_is_exact_duplicate(self):
        make_flac(self.path("a.flac"), md5=7)
        make_flac(self.path("b.flac"), md5=7)
        tags.write_tags(self.path("b.flac"), {"artist": "X"})
        groups = find_duplicates(self.tracks(), self.db, lambda m: None)
        self.assertEqual([g.kind for g in groups], ["exakt"])


class Database(unittest.TestCase):
    def test_old_database_is_rebuilt_but_keeps_lookups(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "alt.sqlite")
        old = sqlite3.connect(path)
        old.executescript("CREATE TABLE files (path TEXT PRIMARY KEY, size INTEGER);"
                          "CREATE TABLE lookups (key TEXT PRIMARY KEY, result TEXT);"
                          "INSERT INTO lookups VALUES ('k', '1');")
        old.close()
        db = library.connect(path)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT count(*) FROM lookups").fetchone()[0], 1)
        db.execute("SELECT has_cover FROM files")


class Sound(Base):
    SONG = [(i * 2654435761) & 0xFFFFFFFF for i in range(1, 300)]
    OTHER = [(i * 40503 * 65599 + 7) & 0xFFFFFFFF for i in range(1, 300)]

    def noisy(self, values, flips=1):
        return [v ^ ((1 << (i % 32)) if i % 3 == 0 else 0) for i, v in enumerate(values)]

    def test_similarity_separates_same_and_different(self):
        self.assertGreater(fingerprint.similarity(self.SONG, self.noisy(self.SONG)), 0.95)
        self.assertLess(fingerprint.similarity(self.SONG, self.OTHER), 0.7)

    def test_similarity_handles_offset(self):
        self.assertGreater(fingerprint.similarity(self.SONG, [0] * 16 + self.SONG), 0.95)

    def test_too_short_is_not_a_match(self):
        self.assertEqual(fingerprint.similarity(self.SONG[:5], self.SONG[:5]), 0)

    def fake_raw(self, path, fpcalc):
        return {"a.mp3": self.SONG, "b.mp3": self.noisy(self.SONG), "c.mp3": self.OTHER}[os.path.basename(path)]

    def test_groups_by_sound_and_keeps_best_file(self):
        make_mp3(self.path("a.mp3"), 1, bitrate=320)
        make_mp3(self.path("b.mp3"), 2)
        make_mp3(self.path("c.mp3"), 3)
        with mock.patch.object(fingerprint, "raw_fingerprint", self.fake_raw) as raw:
            groups = find_duplicates(self.tracks(), self.db, lambda m: None, fpcalc="fpcalc")
        self.assertEqual([g.kind for g in groups], ["klang"])
        self.assertTrue(groups[0].keep.path.endswith("a.mp3"))

    def test_fingerprints_are_cached(self):
        make_mp3(self.path("a.mp3"), 1)
        calls = []

        def counting(path, fpcalc):
            calls.append(path)
            return self.SONG
        with mock.patch.object(fingerprint, "raw_fingerprint", counting):
            find_duplicates(self.tracks(), self.db, lambda m: None, fpcalc="f")
            find_duplicates(self.tracks(), self.db, lambda m: None, fpcalc="f")
        self.assertEqual(len(calls), 1)

    def test_different_length_is_never_a_match(self):
        make_mp3(self.path("a.mp3"), 1)
        make_mp3(self.path("b.mp3"), 2, seconds=60)
        with mock.patch.object(fingerprint, "raw_fingerprint", lambda p, f: self.SONG):
            self.assertEqual(find_duplicates(self.tracks(), self.db, lambda m: None, fpcalc="f"), [])

    def test_sound_duplicates_are_moved_without_similar_option(self):
        make_mp3(self.path("a.mp3"), 1, bitrate=320)
        make_mp3(self.path("b.mp3"), 2)
        with mock.patch.object(fingerprint, "raw_fingerprint", lambda p, f: self.SONG), \
                mock.patch.object(cli, "find_fpcalc", return_value="f"):
            cli.cmd_dupes(Namespace(ordner=self.root, ziel=None, aehnlich=False, klang=True, apply=True))
        self.assertEqual(os.listdir(self.path("Dubletten")), ["b.mp3"])


def release(group, title, track, date="1990", rank=0):
    return {"group": group, "title": title, "date": date, "track": track, "rank": rank}


class Albums(unittest.TestCase):
    def match(self, folder, name, artist, *releases):
        track = Namespace(path=os.path.join(folder, name))
        return track, {"artist": artist, "album": releases[0]["title"], "year": "2000", "track": "",
                       "group": releases[0]["group"], "releases": list(releases)}

    def test_folder_agrees_on_one_album(self):
        matches = [
            self.match("x", "1.mp3", "A", release("hits", "Sampler", "9", rank=2), release("alb", "Album", "1")),
            self.match("x", "2.mp3", "A", release("alb", "Album", "2")),
            self.match("x", "3.mp3", "A", release("hits", "Sampler", "1", rank=2), release("alb", "Album", "3")),
        ]
        self.assertEqual(albums.align_albums(matches), 3)
        self.assertEqual([(f["album"], f["track"], f["albumartist"], f["year"]) for _, f in matches],
                         [("Album", str(i), "A", "1990") for i in (1, 2, 3)])
        self.assertEqual(matches[0][1]["group"], "alb")

    def test_few_tracks_stay_as_they_are(self):
        matches = [self.match("x", "1.mp3", "A", release("g", "Album", "1")),
                   self.match("x", "2.mp3", "A", release("g", "Album", "2"))]
        self.assertEqual(albums.align_albums(matches), 0)

    def test_mixed_folder_stays_as_it_is(self):
        matches = [self.match("x", f"{i}.mp3", "A", release(f"g{i}", f"Album {i}", "1")) for i in range(5)]
        self.assertEqual(albums.align_albums(matches), 0)
        self.assertEqual(matches[0][1]["album"], "Album 0")

    def test_several_artists_become_various_artists(self):
        matches = [self.match("x", f"{i}.mp3", f"A{i}", release("g", "Sampler", str(i))) for i in range(3)]
        albums.align_albums(matches)
        self.assertEqual(matches[0][1]["albumartist"], "Various Artists")

    @staticmethod
    def old_align(founds):
        """Die frühere, langsame Fassung als Maßstab: Ergebnis muss gleich bleiben."""
        remaining, aligned = list(founds), 0
        while group := albums._best_group(remaining):
            members = [(found, albums._entry(found, group)) for found in remaining if albums._entry(found, group)]
            albums._assign(members, group)
            aligned += len(members)
            done = {id(found) for found, _ in members}
            remaining = [found for found in remaining if id(found) not in done]
        return aligned

    def random_folder(self, rng, size, groups):
        # Jedes Album hat seinen eigenen Rang: Bei völligem Gleichstand hing die Wahl der alten Fassung
        # von der zufälligen Reihenfolge einer Menge ab, die neue entscheidet dann immer gleich
        founds = []
        for i in range(size):
            chosen = rng.sample(range(groups), rng.randint(0, min(4, groups)))
            releases = [release(f"g{g}", f"Album {g}", str(rng.randint(1, 12)), str(1960 + g % 50), rank=g)
                        for g in chosen]
            founds.append({"artist": f"A{rng.randint(0, 5)}", "album": "", "year": "", "track": "", "group": "",
                           "releases": releases})
        return founds

    def test_same_result_as_before(self):
        import copy
        import random
        rng = random.Random(7)
        for size, groups in ((10, 3), (40, 8), (200, 30), (300, 300), (500, 60)):
            founds = self.random_folder(rng, size, groups)
            old, new = copy.deepcopy(founds), copy.deepcopy(founds)
            self.assertEqual(albums._align_folder(new), self.old_align(old), (size, groups))
            self.assertEqual(new, old, (size, groups))

    def test_flat_collection_with_55000_tracks_takes_seconds(self):
        import random
        import time
        founds = self.random_folder(random.Random(1), 55000, 40000)
        matches = [(Namespace(path=os.path.join("flach", f"{i}.mp3")), found) for i, found in enumerate(founds)]
        start = time.monotonic()
        albums.align_albums(matches)
        self.assertLess(time.monotonic() - start, 20)

    def test_folders_are_separate(self):
        matches = [self.match("x", "1.mp3", "A", release("g", "Album", "1")),
                   self.match("x", "2.mp3", "A", release("g", "Album", "2")),
                   self.match("y", "3.mp3", "A", release("g", "Album", "3"))]
        self.assertEqual(albums.align_albums(matches), 0)


class Extras(Base):
    def arguments(self, **options):
        return Namespace(ordner=self.root, apply=True, ueberschreiben=False, limit=None,
                         genauigkeit="normal", **options)

    def fake_find(self, path, artist, title, duration):
        return {"artist": "Band", "title": "Song", "album": "Album", "year": "1999", "genre": "Rock",
                "track": "1", "source": "musicbrainz", "group": "g1", "releases": []}

    def test_cover_and_lyrics_are_embedded_and_undone(self):
        make_mp3(self.path("a.mp3"), 1, tags={"artist": "Band", "title": "Song"})
        with mock.patch.object(lookup.Lookup, "find", self.fake_find), \
                mock.patch.object(cli, "fetch_cover", return_value=JPEG) as cover, \
                mock.patch.object(cli, "fetch_lyrics", return_value="Text") as lyrics:
            cli.cmd_tag(self.arguments(cover=True, songtexte=True))
        values = library.read_file(self.path("a.mp3"))
        self.assertTrue(values["has_cover"] and values["has_lyrics"])
        self.assertEqual(values["album"], "Album")
        cli.cmd_undo(None)
        values = library.read_file(self.path("a.mp3"))
        self.assertFalse(values["has_cover"] or values["has_lyrics"] or values["album"])
        self.assertEqual(values["artist"], "Band")

    def test_one_cover_download_per_album(self):
        make_mp3(self.path("a.mp3"), 1)
        make_mp3(self.path("b.mp3"), 2)
        with mock.patch.object(lookup.Lookup, "find", self.fake_find), \
                mock.patch.object(cli, "fetch_cover", return_value=JPEG) as cover:
            cli.cmd_tag(self.arguments(cover=True))
        self.assertEqual(cover.call_count, 1)

    def test_existing_cover_is_kept(self):
        make_mp3(self.path("a.mp3"), 1, tags={"cover": PNG})
        with mock.patch.object(lookup.Lookup, "find", self.fake_find), \
                mock.patch.object(cli, "fetch_cover", return_value=JPEG) as cover:
            cli.cmd_tag(self.arguments(cover=True))
        self.assertEqual(cover.call_count, 0)

    def test_preview_downloads_nothing(self):
        make_mp3(self.path("a.mp3"), 1)
        args = self.arguments(cover=True, songtexte=True)
        args.apply = False
        with mock.patch.object(lookup.Lookup, "find", self.fake_find), \
                mock.patch.object(cli, "fetch_cover") as cover, mock.patch.object(cli, "fetch_lyrics") as lyrics:
            cli.cmd_tag(args)
        self.assertEqual((cover.call_count, lyrics.call_count), (0, 0))

    def test_complete_file_is_still_looked_up_for_missing_cover(self):
        make_mp3(self.path("a.mp3"), 1, tags={"artist": "A", "title": "T", "album": "B", "year": "1", "genre": "G"})
        with mock.patch.object(lookup.Lookup, "find", self.fake_find), \
                mock.patch.object(cli, "fetch_cover", return_value=JPEG) as cover:
            cli.cmd_tag(self.arguments(cover=True))
        self.assertEqual(cover.call_count, 1)

    def test_invalid_cover_is_ignored(self):
        with mock.patch.object(lookup, "_fetch", return_value=b"<html>"):
            self.assertIsNone(lookup.fetch_cover("g"))
        with mock.patch.object(lookup, "_fetch", return_value=JPEG):
            self.assertEqual(lookup.fetch_cover("g"), JPEG)

    def test_failed_downloads_do_not_stop_the_run(self):
        make_mp3(self.path("a.mp3"), 1)
        with mock.patch.object(lookup.Lookup, "find", self.fake_find), \
                mock.patch.object(cli, "fetch_cover", side_effect=ConnectionError("weg")), \
                mock.patch.object(cli, "fetch_lyrics", side_effect=ConnectionError("weg")):
            cli.cmd_tag(self.arguments(cover=True, songtexte=True))
        self.assertEqual(library.read_file(self.path("a.mp3"))["album"], "Album")

    def test_missing_lyrics_give_empty_text(self):
        with mock.patch.object(lookup, "_get", return_value=None):
            self.assertEqual(lookup.fetch_lyrics("A", "T", "B", 100), "")

    def test_known_gaps_are_not_asked_again_but_outages_are(self):
        make_mp3(self.path("a.mp3"), 1)
        for answer, calls in ((ConnectionError("weg"), 1), (None, 2), (None, 2)):
            with mock.patch.object(lookup.Lookup, "find", self.fake_find), \
                    mock.patch.object(cli, "fetch_cover", side_effect=[answer]) as cover:
                cli.cmd_tag(self.arguments(cover=True))
            self.counted = getattr(self, "counted", 0) + cover.call_count
            self.assertEqual(self.counted, calls)

    def test_rejected_file_does_not_end_the_search(self):
        make_mp3(self.path("a.mp3"), 1, tags={"artist": "A", "title": "1"})
        make_mp3(self.path("b.mp3"), 2, tags={"artist": "A", "title": "2"})
        rejected = urllib.error.HTTPError("u", 400, "Bad Request", None, None)
        with mock.patch.object(lookup.Lookup, "find", side_effect=[rejected, self.fake_find("", "", "", 0)]):
            cli.cmd_tag(self.arguments())
        self.assertEqual(library.read_file(self.path("b.mp3"))["album"], "Album")
        self.assertEqual(library.read_file(self.path("a.mp3"))["album"], "")

    def test_many_rejections_in_a_row_end_the_search(self):
        for number in range(cli.MAX_FAILURES):
            make_mp3(self.path(f"{number}.mp3"), number, tags={"artist": "A", "title": str(number)})
        rejected = urllib.error.HTTPError("u", 400, "Bad Request", None, None)
        with mock.patch.object(lookup.Lookup, "find", side_effect=rejected), self.assertRaises(SystemExit):
            cli.cmd_tag(self.arguments())


class Connection(unittest.TestCase):
    """Schlechtes Netz: der Lauf wartet und verliert nichts."""
    URL = "https://musicbrainz.org/ws/2/x"
    OPTIONAL = "https://lrclib.net/api/get"

    def setUp(self):
        lookup._last_call.clear()
        lookup._skip_until.clear()
        job.reset()
        patcher = mock.patch.object(job, "wait")
        self.wait = patcher.start()
        self.addCleanup(patcher.stop)

    def answers(self, *values):
        return mock.patch.object(urllib.request, "urlopen", side_effect=values)

    def test_waits_as_long_as_it_takes(self):
        lost = urllib.error.URLError("weg")
        with self.answers(*[lost] * 50, io.BytesIO(b"ok")), contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertEqual(lookup._fetch(self.URL, 0), b"ok")
        self.assertIn("Pausiert", log.getvalue())
        self.assertIn("wieder da", log.getvalue())
        self.assertIn(mock.call(lookup.PAUSE_STEP), self.wait.call_args_list)

    def test_broken_answers_count_as_outage(self):
        broken = (http.client.RemoteDisconnected("weg"), http.client.IncompleteRead(b""),
                  ConnectionResetError("weg"), TimeoutError("weg"))
        with self.answers(*broken, io.BytesIO(b"{}")), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(lookup._get(self.URL, 0), {})

    def busy(self, code=503, after="1"):
        return urllib.error.HTTPError(self.URL, code, "Service Unavailable", {"Retry-After": after},
                                      io.BytesIO(b'{"error": "The MusicBrainz web server is currently busy."}'))

    def test_busy_server_is_asked_again_after_its_own_wait(self):
        with self.answers(*[self.busy()] * 10, self.busy(429, "3"), io.BytesIO(b"ok")), \
                mock.patch.object(lookup.time, "sleep"), contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertEqual(lookup._fetch(self.URL, 1.1), b"ok")
        # Keine Pause und keine Warnung, nur kurz warten wie verlangt
        self.assertEqual(log.getvalue(), "")
        waits = [c.args[0] for c in self.wait.call_args_list]
        self.assertEqual(len(waits), 11)
        self.assertTrue(all(1.1 <= w <= 1.6 for w in waits[:10]), waits)
        self.assertTrue(3 <= waits[10] <= 3.5, waits)

    def test_endlessly_busy_server_counts_as_outage(self):
        with self.answers(*[self.busy()] * (lookup.BUSY_RETRIES + lookup.RETRIES), io.BytesIO(b"ok")), \
                contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertEqual(lookup._fetch(self.URL, 0), b"ok")
        self.assertIn("Pausiert", log.getvalue())

    def test_reason_is_shown_in_live_window(self):
        lines = []
        job.detail_listener = lines.append
        self.addCleanup(setattr, job, "detail_listener", None)
        with self.answers(TimeoutError("timed out"), urllib.error.URLError(ConnectionResetError("x")), io.BytesIO(b"ok")):
            lookup._fetch(self.URL, 0)
        text = "\n".join(lines)
        self.assertIn("Zeitüberschreitung", text)
        self.assertIn("Verbindung abgerissen", text)

    def test_wifi_login_page_is_no_answer(self):
        with self.answers(io.BytesIO(b"<html>Anmelden</html>"), io.BytesIO(b'{"a": 1}')):
            self.assertEqual(lookup._get(self.URL, 0), {"a": 1})

    def test_short_dropout_stays_silent(self):
        with self.answers(urllib.error.URLError("weg"), io.BytesIO(b"ok")), \
                contextlib.redirect_stdout(io.StringIO()) as log:
            lookup._fetch(self.URL, 0)
        self.assertEqual(log.getvalue(), "")

    def test_cancel_ends_the_pause(self):
        self.wait.side_effect = Cancelled()
        with self.answers(urllib.error.URLError("weg")), self.assertRaises(Cancelled):
            lookup._fetch(self.URL, 0)

    def test_cancel_interrupts_real_wait(self):
        mock.patch.stopall()
        job.cancel()
        self.addCleanup(job.reset)
        with self.assertRaises(Cancelled):
            job.wait(60)

    def test_lone_failing_extra_service_is_skipped_for_a_while(self):
        lost = urllib.error.URLError("weg")
        with self.answers(*[lost] * lookup.RETRIES) as fake, mock.patch.object(lookup, "_online", return_value=True), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(ConnectionError):
                lookup._fetch(self.OPTIONAL, 0, optional=True)
            with self.assertRaises(ConnectionError):
                lookup._fetch(self.OPTIONAL, 0, optional=True)
        self.assertEqual(fake.call_count, lookup.RETRIES)

    def test_extra_service_waits_when_whole_network_is_gone(self):
        lost = urllib.error.URLError("weg")
        with self.answers(*[lost] * 8, io.BytesIO(b"ok")), mock.patch.object(lookup, "_online", return_value=False), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(lookup._fetch(self.OPTIONAL, 0, optional=True), b"ok")

    def test_refused_extra_service_gives_connection_error(self):
        refused = urllib.error.HTTPError("u", 403, "Forbidden", None, None)
        with self.answers(refused), self.assertRaises(ConnectionError):
            lookup._fetch(self.OPTIONAL, 0, optional=True)

    def test_network_probe(self):
        with self.answers(io.BytesIO(b"{}")):
            self.assertTrue(lookup._online())
        with self.answers(urllib.error.URLError("weg")):
            self.assertFalse(lookup._online())
        with self.answers(io.BytesIO(b"<html>")):
            self.assertFalse(lookup._online())

    def test_outage_during_search_is_not_remembered_as_no_match(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE lookups (key TEXT PRIMARY KEY, result TEXT)")
        finder = lookup.Lookup(db)
        with mock.patch.object(lookup, "_search_mb", side_effect=urllib.error.HTTPError("u", 400, "x", None, None)), \
                self.assertRaises(urllib.error.HTTPError):
            finder._by_name("A", "T", 100)
        with mock.patch.object(lookup, "_search_mb", return_value=None):
            self.assertEqual(finder._by_name("A", "T", 100), {})
        self.assertEqual(finder.remembered, 0)
        finder._by_name("A", "T", 100)
        self.assertEqual(finder.remembered, 1)


class Patterns(Base):
    def rename(self, pattern):
        cli.cmd_rename(Namespace(ordner=self.root, muster=pattern, apply=True))

    def move_to(self, target, pattern="{artist}/{album}/{track} - {title}"):
        cli.cmd_rename(Namespace(ordner=self.root, muster=pattern, apply=True, zielordner=target))

    def test_period_boundaries(self):
        self.assertEqual([cli.period(y) for y in ("1980", "1984", "1985", "1984-05-01", "", "unbekannt")],
                         ["1980 - 1984", "1980 - 1984", "1985 - 1989", "1980 - 1984", cli.UNKNOWN_YEAR, cli.UNKNOWN_YEAR])
        self.assertEqual((cli.period("1987", 10), cli.period("1987", 1)), ("1980 - 1989", "1987"))

    def test_periods_with_genre_folders(self):
        songs = (("a.mp3", "1982", "Hip-Hop"), ("b.mp3", "1983", "Funk"), ("c.mp3", "1986", "Hip-Hop; Rap"),
                 ("d.mp3", "", "Rap"), ("e.mp3", "1981", ""))
        for number, (name, year, genre) in enumerate(songs):
            make_mp3(self.path(name), number, tags={"artist": "A", "title": name[0], "year": year, "genre": genre})
        target = os.path.join(self.tmp.name, "Sortiert")
        self.move_to(target, "{zeitraum}/{genre}/{artist} - {title}")
        found = sorted(os.path.relpath(os.path.join(d, n), target).replace(os.sep, "/")
                       for d, _, names in os.walk(target) for n in names)
        self.assertEqual(found, ["1980 - 1984/Funk/A - b.mp3", "1980 - 1984/Hip-Hop/A - a.mp3",
                                 f"1980 - 1984/{cli.UNKNOWN_GENRE}/A - e.mp3", "1985 - 1989/Hip-Hop/A - c.mp3",
                                 f"{cli.UNKNOWN_YEAR}/Rap/A - d.mp3"])

    def test_any_order_of_folders(self):
        track = SimpleNamespace(artist="The Who", title="My Generation", album="", albumartist="", year="1965-10-29",
                                genre="Rock", track="", disc="2/2", label="", path="x.flac")
        name = lambda pattern: cli.target_name(track, pattern).replace(os.sep, "/")
        self.assertEqual(name("{genre}/{buchstabe}/{albumartist}/{year} - {album}/{title}"),
                         f"Rock/W/The Who/1965 - {cli.UNKNOWN_ALBUM}/My Generation.flac")
        self.assertEqual(name("{jahrzehnt}/{genre} ({zeitraum})/{disc} - {title}"),
                         "1960er/Rock (1965 - 1969)/2 - My Generation.flac")
        self.assertEqual(name("{label}/{title}"), "Unbekanntes Label/My Generation.flac")
        track.year = ""
        self.assertEqual(name("{year}/{jahrzehnt}/{title}"), f"{cli.UNKNOWN_YEAR}/{cli.UNKNOWN_YEAR}/My Generation.flac")
        self.assertEqual(name("{title} {year}"), "My Generation.flac")
        self.assertEqual([cli.initial(n) for n in ("Die Ärzte", "2Pac", "abba", "")], ["Ä", "#", "A", "#"])

    def test_period_length_is_adjustable(self):
        make_mp3(self.path("a.mp3"), 1, tags={"artist": "A", "title": "T", "year": "1987", "genre": "Rock"})
        target = os.path.join(self.tmp.name, "Sortiert")
        cli.cmd_rename(Namespace(ordner=self.root, muster="{zeitraum}/{title}", apply=True, zielordner=target,
                                 zeitraum=10))
        self.assertTrue(os.path.exists(os.path.join(target, "1980 - 1989", "T.mp3")))

    def test_invalid_period_length_is_refused(self):
        make_mp3(self.path("a.mp3"), 1, tags={"artist": "A", "title": "T"})
        with self.assertRaises(SystemExit):
            cli.cmd_rename(Namespace(ordner=self.root, muster="{zeitraum}/{title}", apply=True, zeitraum=0))

    def test_target_folder_takes_named_files_and_leaves_the_rest(self):
        make_mp3(self.path("wirr", "x.mp3"), 1, tags={"artist": "Queen", "title": "Song", "album": "Opera", "track": "3"})
        make_mp3(self.path("wirr", "track01.mp3"), 2)
        target = os.path.join(self.tmp.name, "Sortiert")
        self.move_to(target)
        self.assertTrue(os.path.exists(os.path.join(target, "Queen", "Opera", "03 - Song.mp3")))
        self.assertTrue(os.path.exists(self.path("wirr", "track01.mp3")))
        self.assertFalse(os.path.exists(self.path("wirr", "x.mp3")))

    def test_flat_pattern_also_goes_to_target_folder(self):
        make_mp3(self.path("a", "x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        target = os.path.join(self.tmp.name, "Sortiert")
        self.move_to(target, "{artist} - {title}")
        self.assertEqual(os.listdir(target), ["Queen - Song.mp3"])
        self.assertFalse(os.path.exists(self.path("a")))

    def test_files_already_in_target_are_never_overwritten(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        target = os.path.join(self.tmp.name, "Sortiert")
        os.makedirs(target)
        with open(os.path.join(target, "Queen - Song.mp3"), "wb") as f:
            f.write(b"alt")
        self.move_to(target, "{artist} - {title}")
        self.assertEqual(sorted(os.listdir(target)), ["Queen - Song (2).mp3", "Queen - Song.mp3"])
        with open(os.path.join(target, "Queen - Song.mp3"), "rb") as f:
            self.assertEqual(f.read(), b"alt")

    def test_move_to_target_can_be_undone(self):
        make_mp3(self.path("wirr", "x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        target = os.path.join(self.tmp.name, "Sortiert")
        self.move_to(target)
        cli.cmd_undo(None)
        self.assertTrue(os.path.exists(self.path("wirr", "x.mp3")))
        self.assertFalse(os.path.exists(os.path.join(target, "Queen", cli.UNKNOWN_ALBUM, "Song.mp3")))

    def test_target_inside_duplicates_folder_is_refused(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        with self.assertRaises(SystemExit):
            self.move_to(self.path("Dubletten", "Sortiert"))
        self.assertTrue(os.path.exists(self.path("x.mp3")))

    def test_target_option_does_not_change_duplicates_folder(self):
        args = Namespace(ordner=self.root, zielordner=os.path.join(self.tmp.name, "Sortiert"))
        self.assertEqual(cli.dupes_dir(args), self.path("Dubletten"))

    def test_broken_copy_leaves_no_half_file_and_undo_skips_it(self):
        make_mp3(self.path("x.mp3"), 1)
        target = os.path.join(self.tmp.name, "anderes Laufwerk", "x.mp3")

        def half_copy(source, destination):
            with open(destination, "wb") as f:
                f.write(b"halb")
            raise OSError("Datenträger voll")
        log = journal.Journal(os.path.join(self.tmp.name, "data"), "umbenennen")
        with mock.patch.object(journal.shutil, "move", half_copy), self.assertRaises(OSError):
            journal.move_file(self.path("x.mp3"), target, log)
        log.close()
        self.assertFalse(os.path.exists(target))
        self.assertTrue(os.path.exists(self.path("x.mp3")))
        self.assertEqual(journal.undo_last(os.path.join(self.tmp.name, "data"))[2], [])

    def test_folder_pattern_sorts_collection_and_keeps_extension(self):
        make_mp3(self.path("wirr", "x.mp3"), 1, tags={"artist": "Queen", "title": "Song", "album": "Opera", "track": "3/12"})
        make_flac(self.path("y.flac"))
        tags.write_tags(self.path("y.flac"), {"artist": "Queen", "title": "Mehr", "album": "Opera", "track": "4"})
        self.rename("{artist}/{album}/{track} - {title}")
        self.assertEqual(sorted(os.listdir(self.path("Queen", "Opera"))), ["03 - Song.mp3", "04 - Mehr.flac"])
        self.assertFalse(os.path.exists(self.path("wirr")))
        cli.cmd_undo(None)
        self.assertTrue(os.path.exists(self.path("wirr", "x.mp3")))
        self.assertFalse(os.path.exists(self.path("Queen", "Opera", "03 - Song.mp3")))

    def test_missing_values_stay_readable(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        self.rename("{albumartist}/{album}/{track} - {title}")
        self.assertTrue(os.path.exists(self.path("Queen", "Unbekanntes Album", "Song.mp3")))

    def test_without_folders_file_stays_in_its_folder(self):
        make_mp3(self.path("Sub", "x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        self.rename("{artist} - {title}")
        self.assertTrue(os.path.exists(self.path("Sub", "Queen - Song.mp3")))

    def test_dubletten_folder_stays_out_of_sorting(self):
        make_mp3(self.path("Dubletten", "x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        self.rename("{artist}/{title}")
        self.assertTrue(os.path.exists(self.path("Dubletten", "x.mp3")))

    def test_unknown_placeholder_is_refused(self):
        make_mp3(self.path("x.mp3"), 1)
        with self.assertRaises(SystemExit):
            self.rename("{kuenstler} - {title}")


class MoreMetadata(Base):
    def test_disc_and_label_roundtrip(self):
        make_mp3(self.path("a.mp3"), 1)
        make_flac(self.path("b.flac"))
        for name in ("a.mp3", "b.flac"):
            tags.write_tags(self.path(name), {"track": "3/12", "disc": "1/2", "label": "Hot Action"})
            values = library.read_file(self.path(name))
            self.assertEqual((values["track"], values["disc"], values["label"]), ("3/12", "1/2", "Hot Action"))

    def test_artist_lists_become_readable(self):
        from musicrenamer import names
        self.assertEqual(names.display_artist("Dr. Dre/Nate Dogg/Snoop Dogg"), "Dr. Dre feat. Nate Dogg, Snoop Dogg")
        self.assertEqual(names.display_artist("AC/DC"), "AC/DC")
        self.assertEqual(names.main_artist("112/Diddy/Puff Daddy & the Family"), "112")
        self.assertEqual(names.artist_list("A\x00B"), ["A", "B"])

    def test_file_name_from_artist_list(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "Dr. Dre/Nate Dogg/Snoop Dogg", "title": "The Next Episode"})
        cli.cmd_rename(Namespace(ordner=self.root, muster="{artist} - {title}", apply=True))
        self.assertTrue(os.path.exists(self.path("Dr. Dre feat. Nate Dogg, Snoop Dogg - The Next Episode.mp3")))

    def test_search_uses_the_main_artist_and_replaces_lists(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "Dr. Dre/Nate Dogg", "title": "The Next Episode",
                                                 "genre": "Other"})
        asked = []

        def find(lookup_self, path, artist, title, duration):
            asked.append(artist)
            return {"artist": "Dr. Dre feat. Snoop Dogg", "title": "The Next Episode", "album": "2001",
                    "year": "1999", "genre": "Hip Hop", "track": "", "source": "musicbrainz", "group": "", "releases": []}
        with mock.patch.object(lookup.Lookup, "find", find):
            cli.cmd_tag(Namespace(ordner=self.root, apply=True, ueberschreiben=False, limit=None, genauigkeit="normal"))
        values = library.read_file(self.path("x.mp3"))
        self.assertEqual(asked, ["Dr. Dre"])
        self.assertEqual((values["artist"], values["genre"]), ("Dr. Dre feat. Snoop Dogg", "Hip Hop"))

    def test_release_details_complete_the_album(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "A", "title": "T"})
        found = {"artist": "A", "title": "T", "album": "Album", "year": "1990", "genre": "Rock", "track": "4",
                 "tracks": "12", "disc": "2", "release_id": "r1", "source": "musicbrainz", "group": "g", "releases": []}
        release = {"media": [{}, {}], "label-info": [{"label": {"name": "[no label]"}}, {"label": {"name": "Sony"}}],
                   "artist-credit": [{"name": "Various Artists"}]}
        with mock.patch.object(lookup.Lookup, "find", lambda *a: dict(found)), \
                mock.patch.object(lookup, "_get", return_value=release) as get:
            cli.cmd_tag(Namespace(ordner=self.root, apply=True, ueberschreiben=False, limit=None, genauigkeit="normal"))
            cli.cmd_tag(Namespace(ordner=self.root, apply=False, ueberschreiben=True, limit=None, genauigkeit="normal"))
        values = library.read_file(self.path("x.mp3"))
        self.assertEqual((values["track"], values["disc"], values["label"], values["albumartist"]),
                         ("4/12", "2/2", "Sony", "Various Artists"))
        self.assertEqual(get.call_count, 1)  # gespeichert, kein zweiter Abruf

    def test_year_from_old_id3v1_block(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "A", "title": "T"})
        block = b"TAG" + b"Titel".ljust(30, b"\0") + b"Band".ljust(30, b"\0") + b"Album".ljust(30, b"\0") \
            + b"2002" + bytes(30) + bytes([17])
        with open(self.path("x.mp3"), "ab") as f:
            f.write(block)
        values = library.read_file(self.path("x.mp3"))
        self.assertEqual((values["artist"], values["title"], values["year"], values["album"], values["genre"]),
                         ("A", "T", "2002", "Album", "Rock"))

    def test_built_in_key_needs_no_setup(self):
        db = sqlite3.connect(":memory:")
        with mock.patch.dict(os.environ, {"ACOUSTID_KEY": ""}), mock.patch.object(lookup, "find_fpcalc", return_value="fp"):
            finder = lookup.Lookup(db)
        self.assertEqual((finder.api_key, finder.fpcalc), (lookup.APP_KEY, "fp"))

    def test_rejected_own_key_falls_back_to_built_in(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE lookups (key TEXT PRIMARY KEY, result TEXT)")
        with mock.patch.dict(os.environ, {"ACOUSTID_KEY": "falsch"}), mock.patch.object(lookup, "find_fpcalc", return_value="fp"):
            finder = lookup.Lookup(db)
        keys = []

        def fake(path, key, fpcalc):
            keys.append(key)
            if key == "falsch":
                raise lookup.InvalidKey()
            return 0, None
        make_mp3(self.path("x.mp3"), 1)
        with mock.patch.object(lookup, "_acoustid", fake), contextlib.redirect_stdout(io.StringIO()) as log:
            finder._by_sound(self.path("x.mp3"))
        self.assertEqual(keys, ["falsch", lookup.APP_KEY])
        self.assertIn("eingebauten", log.getvalue())

    def test_rejected_acoustid_key_turns_sound_off_once(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE lookups (key TEXT PRIMARY KEY, result TEXT)")
        with mock.patch.dict(os.environ, {"ACOUSTID_KEY": ""}), \
                mock.patch.object(lookup, "find_fpcalc", return_value="fpcalc"):
            finder = lookup.Lookup(db)
        rejected = urllib.error.HTTPError("u", 400, "Bad Request", None,
                                          io.BytesIO(b'{"error": {"code": 4, "message": "invalid API key"}}'))
        make_mp3(self.path("x.mp3"), 1)
        with mock.patch.object(lookup, "_search_mb", return_value=None), \
                mock.patch.object(lookup.subprocess, "run",
                                  return_value=mock.Mock(returncode=0, stdout='{"duration": 20, "fingerprint": "AQ"}')), \
                mock.patch.object(urllib.request, "urlopen", side_effect=rejected), \
                contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertIsNone(finder.find(self.path("x.mp3"), "A", "T", 20))
            self.assertIsNone(finder.find(self.path("x.mp3"), "A", "T", 20))
        self.assertIsNone(finder.fpcalc)
        self.assertEqual(log.getvalue().count("lehnt den Key ab"), 1)

    def test_service_reason_is_shown(self):
        refused = urllib.error.HTTPError("u", 400, "Bad Request", None, io.BytesIO(b'{"error": {"message": "zu kurz"}}'))
        with mock.patch.object(urllib.request, "urlopen", side_effect=refused), \
                self.assertRaisesRegex(urllib.error.HTTPError, "zu kurz"):
            lookup._fetch("https://musicbrainz.org/ws/2/x", 0)

    def test_collection_folder_is_no_artist(self):
        from musicrenamer import names
        self.assertEqual(names.parse_filename(r"C:\Ipod Music\- 05-im_stau.mp3")[0], "")

    def test_forget_starts_over_but_keeps_history(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "A", "title": "T"})
        cli.cmd_rename(Namespace(ordner=self.root, muster="{title}", apply=True))
        lookup.Cache(self.db).set("song:a|t|2", {"title": "T"})
        with contextlib.redirect_stdout(io.StringIO()) as log:
            cli.cmd_forget(None)
        self.assertIn("gelöscht: 1", log.getvalue())
        self.assertEqual(self.db.execute("SELECT count(*) FROM lookups").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM files").fetchone()[0], 0)
        cli.cmd_undo(None)
        self.assertTrue(os.path.exists(self.path("x.mp3")))

    def test_placeholder_genre_counts_as_empty(self):
        from musicrenamer import names
        self.assertEqual(names.clean("Other"), "")


class ReleaseData(unittest.TestCase):
    def test_result_keeps_album_data(self):
        recording = {"title": "T", "first-release-date": "1980", "artist-credit": [{"name": "A", "artist": {"id": "x"}}],
                     "releases": [{"title": "Album", "status": "Official", "date": "1980",
                                   "release-group": {"id": "rg", "primary-type": "Album"},
                                   "media": [{"track": [{"number": "4"}]}]}]}
        result = lookup._result_from(recording, "musicbrainz")
        self.assertEqual((result["group"], result["track"]), ("rg", "4"))
        self.assertEqual(result["releases"][0], {"group": "rg", "title": "Album", "date": "1980", "track": "4", "rank": 0,
                                                 "id": "", "disc": "", "tracks": ""})

    def test_album_survives_many_samplers(self):
        sampler = {"title": "Sampler", "status": "Official", "date": "2000",
                   "release-group": {"id": "s", "primary-type": "Album", "secondary-types": ["Compilation"]}}
        album = {"title": "Album", "status": "Official", "date": "1990",
                 "release-group": {"id": "a", "primary-type": "Album"}}
        result = lookup._result_from({"title": "T", "releases": [sampler] * 100 + [album]}, "musicbrainz")
        self.assertEqual(len(result["releases"]), lookup.MAX_RELEASES)
        self.assertEqual(result["releases"][0]["group"], "a")

    def test_certificates_are_still_verified(self):
        self.assertEqual(lookup.SSL_CONTEXT.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(lookup.SSL_CONTEXT.check_hostname)


if __name__ == "__main__":
    unittest.main()


class Progress(Base):
    def test_every_stage_reports_and_files_show_up_in_detail(self):
        for number in range(3):
            make_mp3(self.path(f"{number}.mp3"), number, tags={"artist": "A", "title": str(number)})
        reports, details = [], []
        with mock.patch.object(job, "listener", lambda *values: reports.append(values)), \
                mock.patch.object(job, "detail_listener", details.append), \
                contextlib.redirect_stdout(io.StringIO()):
            cli.cmd_rename(Namespace(ordner=self.root, muster="{artist}/{title}", apply=True))
        stages = [text for done, total, text, left in reports]
        for stage in ("Ordner durchsuchen", "Sammlung lesen", "Sammlung laden", "Neue Namen planen", "Dateien umbenennen"):
            self.assertIn(stage, stages)
        self.assertTrue(any(line.startswith("[1/3] Lesen: ") for line in details))
        self.assertTrue(any(line.startswith("Ordner: ") for line in details))
        self.assertTrue(any("→" in line for line in details))

    def test_search_names_the_file_before_asking_and_every_request(self):
        make_mp3(self.path("Prince - Kiss.mp3"), 1)
        details = []
        with mock.patch.object(job, "detail_listener", details.append), \
                mock.patch.object(lookup, "find_fpcalc", return_value=None), \
                mock.patch.object(lookup.urllib.request, "urlopen", side_effect=lambda *a, **k: io.BytesIO(b'{"recordings": []}')), \
                mock.patch.object(lookup, "_last_call", {}), \
                contextlib.redirect_stdout(io.StringIO()):
            cli.cmd_tag(Namespace(ordner=self.root, apply=False, ueberschreiben=False, limit=None,
                                  genauigkeit="normal", cover=False, songtexte=False, genres=False))
        search = next(i for i, line in enumerate(details) if line.startswith("[1/1] Suche: "))
        following = details[search + 1:]
        self.assertTrue(following[0].strip().startswith("Suche nach Name: Prince - Kiss"))
        self.assertTrue(any("Anfrage an musicbrainz.org: /ws/2/recording" in line for line in following))
        self.assertTrue(any("vertauscht" in line for line in following))
        self.assertTrue(any(line.strip() == "kein sicherer Treffer" for line in following))
        self.assertTrue(all(line.startswith("      ") for line in following[:3]))


class GenreMerging(Base):
    def setUp(self):
        super().setUp()
        app_dir = mock.patch.object(cli, "APP_DIR", os.path.join(self.tmp.name, "app"))
        app_dir.start()
        self.addCleanup(app_dir.stop)

    def test_rules_follow_chains_and_parse(self):
        rules = genres.parse_merges(["Dubstep, House=Techno", "Techno=Electronic"])
        self.assertEqual(rules, {"dubstep": "Techno", "house": "Techno", "techno": "Electronic"})
        self.assertEqual(genres.resolve("DUBSTEP", rules), "Electronic")
        self.assertEqual(genres.resolve("Rock", rules), "Rock")
        self.assertEqual(genres.resolve("A", {"a": "B", "b": "A"}), "A")  # Kreis hängt nicht
        with self.assertRaises(ValueError):
            genres.parse_merges(["ohne Gleichheitszeichen"])

    def test_list_and_merge_genres_into_files(self):
        for number, genre in enumerate(("Dubstep", "House", "House", "Rock", "")):
            make_mp3(self.path(f"{number}.mp3"), number, tags={"artist": "A", "title": str(number), "genre": genre})
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.cmd_genres(Namespace(ordner=self.root, apply=False, zusammenfassen=["Dubstep, House=Techno"]))
        self.assertIn("3 Dateien bekommen ein neues Genre", output.getvalue())
        self.assertEqual(genres.load_rules(cli.APP_DIR), {})  # Vorschau speichert nichts
        self.assertEqual(cli.genre_counts(self.tracks()), {"Dubstep": 1, "House": 2, "Rock": 1, "": 1})
        with contextlib.redirect_stdout(io.StringIO()):
            cli.cmd_genres(Namespace(ordner=self.root, apply=True, zusammenfassen=["Dubstep, House=Techno"]))
        self.assertEqual(cli.genre_counts(self.tracks()), {"Techno": 3, "Rock": 1, "": 1})
        self.assertEqual(genres.load_rules(cli.APP_DIR), {"dubstep": "Techno", "house": "Techno"})
        journal.undo_last(cli.DATA_DIR)
        self.assertEqual(cli.genre_counts(self.tracks()), {"Dubstep": 1, "House": 2, "Rock": 1, "": 1})


class LiveLogSize(unittest.TestCase):
    def test_new_file_starts_during_a_run_and_one_old_one_stays(self):
        from musicrenamer import livelog
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(livelog, "MAX_BYTES", 1000):
            log = livelog.LiveLog(folder)
            for number in range(200):
                log.write(f"Zeile {number} " + "x" * 40)
            log.close()
            current, old = log.path, log.path + ".alt"
            # Nie mehr als Grenze plus eine Zeile, zusammen höchstens etwa das Doppelte
            self.assertLessEqual(os.path.getsize(current), 1100)
            self.assertLessEqual(os.path.getsize(old), 1100)
            with open(current, encoding="utf-8") as f:
                self.assertIn("Zeile 199", f.read())
            self.assertEqual(sorted(os.listdir(folder)), ["live-protokoll.txt", "live-protokoll.txt.alt"])

    def test_limit_is_15_mb(self):
        from musicrenamer import livelog
        self.assertEqual(livelog.MAX_BYTES, 15 * 1024 * 1024)


class NameBlocks(unittest.TestCase):
    """Bausteine für den Dateinamen: Zerlegen, Einfügen, Entfernen, Verschieben."""

    def test_split_and_join_keep_every_character(self):
        for pattern in ("{artist} - {title}", "{title} ({year})", "[{track}] {title}", "{title}", "", "fest"):
            self.assertEqual(name_builder.join_pattern(*name_builder.split_pattern(pattern)), pattern)
        self.assertEqual(name_builder.split_pattern("{title} ({year})"), (["title", "year"], ["", " (", ")"]))

    def test_insert_adds_a_separator_between_neighbours(self):
        parts = name_builder.split_pattern("")
        parts = name_builder.insert_field(*parts, 0, "title")
        self.assertEqual(name_builder.join_pattern(*parts), "{title}")
        parts = name_builder.insert_field(*parts, 1, "year")
        parts = name_builder.insert_field(*parts, 2, "artist")
        self.assertEqual(name_builder.join_pattern(*parts), "{title} - {year} - {artist}")
        parts = name_builder.insert_field(*name_builder.split_pattern("[{track}] {title}"), 0, "artist")
        self.assertEqual(name_builder.join_pattern(*parts), "[{artist} - {track}] {title}")

    def test_remove_takes_its_separator_along(self):
        parts = name_builder.split_pattern("{title} - {year} ({artist})")
        self.assertEqual(name_builder.join_pattern(*name_builder.remove_field(*parts, 0)), "{year} ({artist})")
        self.assertEqual(name_builder.join_pattern(*name_builder.remove_field(*parts, 2)), "{title} - {year})")
        self.assertEqual(name_builder.join_pattern(*name_builder.remove_field(["title"], ["(", ")"], 0)), "()")

    def test_move_keeps_separators_in_place(self):
        parts = name_builder.split_pattern("{artist} - {title} ({year})")
        self.assertEqual(name_builder.join_pattern(*name_builder.move_field(*parts, 2, 0)), "{year} - {artist} ({title})")
        self.assertEqual(name_builder.join_pattern(*name_builder.move_field(*parts, 0, 3)), "{title} - {year} ({artist})")
        self.assertEqual(name_builder.join_pattern(*name_builder.move_field(*parts, 1, 1)), "{artist} - {title} ({year})")

    def test_every_offered_block_has_a_label(self):
        from musicrenamer import gui
        self.assertEqual(set(gui.NAME_FIELDS), set(cli.PLACEHOLDERS))
        for field in gui.NAME_FIELDS:
            self.assertNotIn("{", name_builder.field_label(field))
