import contextlib
import io
import os
import random
import sys
import tempfile
import unittest
import urllib.request
from argparse import Namespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mutagen.id3 import ID3

from musicrenamer import cli, journal, library, lookup, updater
from musicrenamer.dupes import find_duplicates
from musicrenamer.names import parse_filename
from musicrenamer.tags import write_tags

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEADERS = {128: b"\xff\xfb\x90\x64", 320: b"\xff\xfb\xe0\x64"}
FRAME_SIZES = {128: 417, 320: 1044}


def make_mp3(path, seed, seconds=20, bitrate=128, tags=None):
    """Erzeugt gültige MPEG-Frames; gleicher Seed heißt gleiche Audiodaten."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rng = random.Random(seed)
    frames = int(seconds * 44100 / 1152)
    size = FRAME_SIZES[bitrate]
    with open(path, "wb") as f:
        for _ in range(frames):
            f.write(HEADERS[bitrate] + rng.randbytes(size - 4))
    if tags:
        write_tags(path, tags)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Musik")
        self.db = library.connect(os.path.join(self.tmp.name, "data", "t.sqlite"))
        self.addCleanup(self.db.close)
        connect = mock.patch.object(library, "connect", lambda path: self.db)
        connect.start()
        self.addCleanup(connect.stop)
        for name, value in (("DB_PATH", os.path.join(self.tmp.name, "data", "t.sqlite")),
                            ("DATA_DIR", os.path.join(self.tmp.name, "data")),
                            ("REPORT_DIR", os.path.join(self.tmp.name, "berichte"))):
            original = getattr(cli, name)
            setattr(cli, name, value)
            self.addCleanup(setattr, cli, name, original)

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def tracks(self):
        library.scan(self.root, self.db, progress=lambda m: None)
        return library.load_tracks(self.root, self.db)


class Filenames(unittest.TestCase):
    def test_patterns(self):
        cases = {
            "01 - Queen - Bohemian Rhapsody.mp3": ("Queen", "Bohemian Rhapsody"),
            "Queen_-_Bohemian_Rhapsody.mp3": ("Queen", "Bohemian Rhapsody"),
            "Queen - Bohemian Rhapsody (Official Video).mp3": ("Queen", "Bohemian Rhapsody"),
            "Queen - Bohemian Rhapsody [www.mp3site.com].mp3": ("Queen", "Bohemian Rhapsody"),
            "Queen - Bohemian Rhapsody - Kopie.mp3": ("Queen", "Bohemian Rhapsody"),
            "Queen - Bohemian Rhapsody (1).mp3": ("Queen", "Bohemian Rhapsody"),
            "- 01 Scooter - Scooter - Excess All Areas.mp3": ("Scooter", "Excess All Areas"),
            "01-limp_bizkit-take_a_look_around-apc.mp3": ("Limp Bizkit", "Take a look around"),
            "- 01-limp_bizkit-take_a_look_around_(theme)-apc.mp3": ("Limp Bizkit", "Take a look around (theme)"),
            "Jay-Z - 99 Problems.mp3": ("Jay-Z", "99 Problems"),
        }
        for name, expected in cases.items():
            self.assertEqual(parse_filename(os.path.join("X", "Musik", name)), expected, name)

    def test_folder_as_artist(self):
        path = os.path.join("D:", os.sep, "Musik", "Queen", "03 Bohemian Rhapsody.mp3")
        self.assertEqual(parse_filename(path), ("Queen", "Bohemian Rhapsody"))


class Duplicates(Base):
    def test_exact_ignores_tags_and_name(self):
        make_mp3(self.path("a.mp3"), 1, tags={"artist": "A", "title": "T", "album": "X"})
        make_mp3(self.path("sub", "b - Kopie.mp3"), 1)
        make_mp3(self.path("c.mp3"), 2)
        groups = find_duplicates(self.tracks(), self.db, lambda m: None)
        self.assertEqual([g.kind for g in groups], ["exakt"])
        self.assertTrue(groups[0].keep.path.endswith("a.mp3"))
        self.assertTrue(groups[0].duplicates[0].path.endswith("b - Kopie.mp3"))

    def test_similar_prefers_higher_bitrate(self):
        make_mp3(self.path("low.mp3"), 1, tags={"artist": "A", "title": "Song"})
        make_mp3(self.path("high.mp3"), 2, bitrate=320, tags={"artist": "a", "title": "SONG"})
        group = find_duplicates(self.tracks(), self.db, lambda m: None)[0]
        self.assertEqual(group.kind, "aehnlich")
        self.assertTrue(group.keep.path.endswith("high.mp3"))

    def test_live_version_and_other_length_are_kept_apart(self):
        make_mp3(self.path("a.mp3"), 1, tags={"artist": "A", "title": "Song"})
        make_mp3(self.path("b.mp3"), 2, tags={"artist": "A", "title": "Song (Live)"})
        make_mp3(self.path("c.mp3"), 3, seconds=40, tags={"artist": "A", "title": "Song"})
        self.assertEqual(find_duplicates(self.tracks(), self.db, lambda m: None), [])

    def test_move_and_undo(self):
        make_mp3(self.path("Unter", "a.mp3"), 1)
        make_mp3(self.path("Unter", "a (1).mp3"), 1)
        args = Namespace(ordner=self.root, ziel=None, aehnlich=False, apply=False)
        cli.cmd_dupes(args)
        self.assertTrue(os.path.exists(self.path("Unter", "a (1).mp3")))
        args.apply = True
        cli.cmd_dupes(args)
        self.assertFalse(os.path.exists(self.path("Unter", "a (1).mp3")))
        moved = self.path("Dubletten", "Unter", "a (1).mp3")
        self.assertTrue(os.path.exists(moved))
        cli.cmd_undo(None)
        self.assertTrue(os.path.exists(self.path("Unter", "a (1).mp3")))
        self.assertFalse(os.path.exists(moved))

    def test_moved_files_are_left_alone_by_later_steps(self):
        tags = {"artist": "A", "title": "T"}
        make_mp3(self.path("a.mp3"), 1, tags=tags)
        make_mp3(self.path("b.mp3"), 1, tags=tags)
        arguments = dict(ordner=self.root, apply=True)
        cli.cmd_dupes(Namespace(ziel=None, aehnlich=False, **arguments))
        self.assertEqual(len(os.listdir(self.path("Dubletten"))), 1)

        cli.cmd_rename(Namespace(muster="{artist} - {title}", **arguments))
        self.assertEqual(os.listdir(self.path("Dubletten")), ["b.mp3"])
        self.assertTrue(os.path.exists(self.path("A - T.mp3")))
        self.assertEqual(len(self.tracks_without_dupes()), 1)

        cli.cmd_dupes(Namespace(ziel=None, aehnlich=True, **arguments))
        self.assertEqual(os.listdir(self.path("Dubletten")), ["b.mp3"])

    @unittest.skipUnless(os.name == "nt", "Laufwerke gibt es nur unter Windows")
    def test_collection_at_drive_root_gets_valid_folder(self):
        self.assertEqual(cli.dupes_dir(Namespace(ordner="C:\\", ziel=None)), "C:\\Dubletten")

    def tracks_without_dupes(self):
        library.scan(self.root, self.db, self.path("Dubletten"), progress=lambda m: None)
        return library.load_tracks(self.root, self.db)


class Tagging(Base):
    def test_only_empty_fields_are_filled(self):
        make_mp3(self.path("a.mp3"), 1, tags={"artist": "Echt", "genre": "Track 1"})
        track = self.tracks()[0]
        found = {"artist": "Anders", "title": "T", "year": "1999", "genre": "Rock"}
        self.assertEqual(cli.planned_changes(track, found, False),
                         {"title": "T", "year": "1999", "genre": "Rock"})

    def test_tag_undo_restores_old_values_and_audio(self):
        make_mp3(self.path("a.mp3"), 1, tags={"artist": "Alt"})
        before = library.hash_audio(self.path("a.mp3"), *library.audio_range(self.path("a.mp3")))
        log = journal.Journal(cli.DATA_DIR, "tags")
        log.record(action="tag", path=self.path("a.mp3"), old={"artist": "Alt", "year": ""},
                   new={"artist": "Neu", "year": "1999"})
        log.close()
        write_tags(self.path("a.mp3"), {"artist": "Neu", "year": "1999"})
        self.assertEqual(library.read_file(self.path("a.mp3"))["year"], "1999")
        after = library.hash_audio(self.path("a.mp3"), *library.audio_range(self.path("a.mp3")))
        self.assertEqual(before, after)
        cli.cmd_undo(None)
        values = library.read_file(self.path("a.mp3"))
        self.assertEqual((values["artist"], values["year"]), ("Alt", ""))

    def test_umlauts_survive(self):
        make_mp3(self.path("a.mp3"), 1, tags={"artist": "Die Ärzte", "title": "Männer"})
        self.assertEqual(ID3(self.path("a.mp3"))["TPE1"].text[0], "Die Ärzte")
        self.assertEqual(ID3(self.path("a.mp3")).version[:2], (2, 3))


class Renaming(Base):
    def test_rename_collision_and_undo(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "AC/DC", "title": "T.N.T?"})
        make_mp3(self.path("y.mp3"), 2, tags={"artist": "AC/DC", "title": "T.N.T?"})
        make_mp3(self.path("kein tag.mp3"), 3)
        args = Namespace(ordner=self.root, muster="{artist} - {title}", apply=True)
        cli.cmd_rename(args)
        names = sorted(os.listdir(self.root))
        self.assertEqual(names, ["ACDC - T.N.T (2).mp3", "ACDC - T.N.T.mp3", "kein tag.mp3"])
        cli.cmd_undo(None)
        self.assertEqual(sorted(os.listdir(self.root)), ["kein tag.mp3", "x.mp3", "y.mp3"])

    def rename_files(self, *paths, muster="{artist} - {title}"):
        cli.cmd_rename_files(Namespace(dateien=[self.path(p) for p in paths], muster=muster, apply=True))

    def test_dropped_file_is_renamed_in_its_folder(self):
        make_mp3(self.path("Sub", "x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        make_mp3(self.path("Sub", "bleibt.mp3"), 2, tags={"artist": "A", "title": "B"})
        self.rename_files("Sub/x.mp3")
        self.assertEqual(sorted(os.listdir(self.path("Sub"))), ["Queen - Song.mp3", "bleibt.mp3"])

    def test_dropped_file_without_tags_uses_its_name(self):
        make_mp3(self.path("01 Queen - Song.mp3"), 1)
        self.rename_files("01 Queen - Song.mp3")
        self.assertEqual(os.listdir(self.root), ["Queen - Song.mp3"])

    def test_dropped_folder_counts_its_files_and_skips_other_files(self):
        make_mp3(self.path("Sub", "x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        make_mp3(self.path("Sub", "Dubletten", "y.mp3"), 2, tags={"artist": "A", "title": "B"})
        with open(self.path("text.txt"), "w") as f:
            f.write("x")
        self.rename_files("Sub", "text.txt", "Sub/x.mp3")
        self.assertEqual(sorted(os.listdir(self.path("Sub"))), ["Dubletten", "Queen - Song.mp3"])
        self.assertEqual(os.listdir(self.path("Sub", "Dubletten")), ["y.mp3"])

    def test_dropped_file_does_not_overwrite_a_neighbour(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        with open(self.path("Queen - Song.mp3"), "w") as f:
            f.write("fremd")
        self.rename_files("x.mp3")
        self.assertEqual(sorted(os.listdir(self.root)), ["Queen - Song (2).mp3", "Queen - Song.mp3"])

    def test_dropped_file_ignores_folders_in_the_pattern(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        self.rename_files("x.mp3", muster="{artist}/{title}")
        self.assertEqual(os.listdir(self.root), ["Song.mp3"])

    def test_dropped_rename_can_be_undone(self):
        make_mp3(self.path("x.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        self.rename_files("x.mp3")
        cli.cmd_undo(None)
        self.assertEqual(os.listdir(self.root), ["x.mp3"])

    def test_mac_treats_spellings_of_a_name_as_the_same_path(self):
        with mock.patch.object(cli.system, "MACOS", True):
            self.assertEqual(cli.system.fold("Müller.MP3"), cli.system.fold("müller.mp3"))

    def test_case_only_rename(self):
        make_mp3(self.path("queen - song.mp3"), 1, tags={"artist": "Queen", "title": "Song"})
        cli.cmd_rename(Namespace(ordner=self.root, muster="{artist} - {title}", apply=True))
        self.assertEqual(os.listdir(self.root), ["Queen - Song.mp3"])


class AcoustidRetry(Base):
    RECORDING = {"title": "Song", "first-release-date": "1999",
                 "artist-credit": [{"name": "Band", "artist": {"id": ""}}]}

    def find(self, key="", level="normal", fpcalc="fpcalc.exe"):
        with mock.patch.dict(os.environ, {"ACOUSTID_KEY": key}), \
                mock.patch.object(lookup, "find_fpcalc", return_value=fpcalc), \
                mock.patch.object(lookup, "audio_key", return_value="a"), \
                mock.patch.object(lookup, "_itunes", return_value=None):
            return lookup.Lookup(self.db, level).find("a.mp3", "Band", "Song", 100)

    def test_level_can_change_without_new_analysis(self):
        with mock.patch.object(lookup, "_search_mb", return_value=None), \
                mock.patch.object(lookup, "_acoustid", return_value=(0.9, self.RECORDING)) as acoustid:
            self.assertEqual(self.find("key", "streng"), {"score": 90, "rejected": True})
            self.assertEqual(self.find("key", "normal")["score"], 90)
            self.assertEqual(acoustid.call_count, 1)

    def test_low_score_is_rejected_on_normal_but_accepted_on_loose(self):
        with mock.patch.object(lookup, "_search_mb", return_value=None), \
                mock.patch.object(lookup, "_acoustid", return_value=(0.75, self.RECORDING)):
            self.assertTrue(self.find("key")["rejected"])
            self.assertEqual(self.find("key", "locker")["year"], "1999")

    def test_custom_percentage_overrides_levels(self):
        with mock.patch.object(lookup, "_search_mb", return_value=None), \
                mock.patch.object(lookup, "_acoustid", return_value=(0.9, self.RECORDING)):
            self.assertTrue(self.find("key", "92")["rejected"])
            self.assertEqual(self.find("key", "88,5")["score"], 90)

    def test_accuracy_values(self):
        self.assertEqual(lookup.parse_accuracy("normal"), 0.85)
        self.assertEqual(lookup.parse_accuracy("92"), 0.92)
        self.assertEqual(lookup.parse_accuracy("92,5 %"), 0.925)
        for wrong in ("0", "0,5", "101", "-5", "abc", "", "nan"):
            with self.assertRaises(ValueError, msg=wrong):
                lookup.parse_accuracy(wrong)

    def test_invalid_accuracy_stops_the_run(self):
        make_mp3(self.path("a.mp3"), 1)
        args = Namespace(ordner=self.root, apply=False, ueberschreiben=False, limit=None, genauigkeit="abc")
        with self.assertRaises(SystemExit):
            cli.cmd_tag(args)

    def test_acoustid_prefers_studio_album_over_first_recording(self):
        def recording(date, title, *secondary):
            group = {"primary-type": "Album", "secondary-types": list(secondary)}
            return {"title": "Song", "first-release-date": date, "releases": [
                {"status": "Official", "date": date, "title": title, "release-group": group}]}
        answers = [{"results": [{"score": 0.5, "recordings": [{"id": "x"}]},
                                {"score": 0.97, "recordings": [{"id": "a"}, {"id": "b"}]}]},
                   recording("2010", "Sampler", "Compilation"), recording("1984", "Studio")]
        fpcalc = mock.Mock(returncode=0, stdout='{"duration": 100, "fingerprint": "f"}')
        with mock.patch.object(lookup.subprocess, "run", return_value=fpcalc), \
                mock.patch.object(lookup, "_get", side_effect=answers):
            score, best = lookup._acoustid("a.mp3", "key", "fpcalc.exe")
        self.assertEqual(score, 0.97)
        self.assertEqual(best["releases"][0]["title"], "Studio")

    def test_report_shows_score_and_rejected_files(self):
        make_mp3(self.path("gut.mp3"), 1)
        make_mp3(self.path("unsicher.mp3"), 2)

        def find(fake, path, artist, title, duration):
            if path.endswith("gut.mp3"):
                return {"title": "T", "source": "acoustid", "score": 93}
            return {"score": 72, "rejected": True}
        args = Namespace(ordner=self.root, apply=False, ueberschreiben=False, limit=None, genauigkeit="normal")
        with mock.patch.object(lookup.Lookup, "find", find):
            cli.cmd_tag(args)
        with open(os.path.join(cli.REPORT_DIR, "tags-vorschau.csv"), encoding="utf-8-sig") as f:
            self.assertIn(";93;", f.read())
        with open(os.path.join(cli.REPORT_DIR, "nicht-gefunden.csv"), encoding="utf-8-sig") as f:
            self.assertIn(";72", f.read())

    def test_sound_added_later_retries_only_sound_recognition(self):
        with mock.patch.object(lookup, "_search_mb", return_value=None) as search, \
                mock.patch.object(lookup, "_acoustid", return_value=(0.9, self.RECORDING)) as acoustid:
            self.assertIsNone(self.find(fpcalc=None))
            searches = search.call_count
            self.assertEqual(acoustid.call_count, 0)

            result = self.find("key")
            self.assertEqual((result["year"], result["source"]), ("1999", "acoustid"))
            self.assertEqual((search.call_count, acoustid.call_count), (searches, 1))

            self.assertEqual(self.find("key")["year"], "1999")
            self.assertEqual((search.call_count, acoustid.call_count), (searches, 1))

    def test_miss_without_sound_is_not_searched_twice(self):
        with mock.patch.object(lookup, "_search_mb", return_value=None) as search:
            self.find(fpcalc=None)
            searches = search.call_count
            self.assertIsNone(self.find(fpcalc=None))
            self.assertEqual(search.call_count, searches)


class Lookup(unittest.TestCase):
    def test_prefers_studio_album_over_compilation(self):
        def recording(date, title, *secondary):
            group = {"primary-type": "Album", "secondary-types": list(secondary)}
            return {"first-release-date": date,
                    "releases": [{"status": "Official", "date": date, "title": title, "release-group": group}]}
        best = min([(1.0, recording("2023", "Hits", "Compilation")), (1.0, recording("1975", "Opera")),
                    (1.0, recording("1992", "Studio"))], key=lambda c: lookup._preference(*c))
        self.assertEqual(best[1]["releases"][0]["title"], "Opera")


class DataFolder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        self.old = os.path.join(self.base, "MP3 Organizer")
        self.new = os.path.join(self.base, "Music Renamer")

    def test_moves_old_folder(self):
        os.makedirs(os.path.join(self.old, "data"))
        self.assertEqual(cli.app_dir(self.base), self.new)
        self.assertTrue(os.path.isdir(os.path.join(self.new, "data")))
        self.assertFalse(os.path.exists(self.old))

    def test_existing_new_folder_wins(self):
        os.makedirs(self.old)
        os.makedirs(self.new)
        self.assertEqual(cli.app_dir(self.base), self.new)
        self.assertTrue(os.path.exists(self.old))

    def test_stays_in_old_folder_when_locked(self):
        os.makedirs(self.old)
        with mock.patch("os.rename", side_effect=PermissionError):
            self.assertEqual(cli.app_dir(self.base), self.old)


class Help(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(cli.job, "listener")
        patcher.start()
        self.addCleanup(patcher.stop)

    def help_text(self, *command):
        with mock.patch.object(sys, "argv", ["music-renamer-cli", *command, "--help"]), \
                contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO(), encoding="utf-8")) as output, \
                self.assertRaises(SystemExit):
            cli.main()
        output.seek(0)
        return output.read()

    def test_overview_shows_examples_and_the_guide(self):
        text = self.help_text()
        self.assertIn("music-renamer-cli tags ~/Musik --cover --songtexte --apply", text)
        self.assertIn('--muster "{artist}/{album}/{track} - {title}"', text)
        self.assertIn(cli.DOCS_URL + "Befehlszeile.md", text)

    def test_every_command_links_to_its_section(self):
        guide = open(os.path.join(ROOT, "docs", "Befehlszeile.md"), encoding="utf-8").read()
        for command in ("dubletten", "tags", "umbenennen", "undo", "update"):
            self.assertIn(f"{cli.DOCS_URL}Befehlszeile.md#{command}", self.help_text(command))
            self.assertIn(f"\n## {command}\n", guide)

    def test_linked_guides_exist(self):
        for name in ("Bedienung.md", "Befehlszeile.md"):
            self.assertTrue(os.path.exists(os.path.join(ROOT, "docs", name)))


class Updates(unittest.TestCase):
    def setUp(self):
        for patcher in (mock.patch.object(updater, "ASSET_PATTERN", updater.asset_pattern(False, "AMD64", False)),
                        mock.patch.object(updater.system, "MACOS", False),
                        mock.patch.object(updater.system, "LINUX", False)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def release(self, tag, name="Music-Renamer-Setup-1.2.0.exe"):
        return {"tag_name": tag, "html_url": "u", "assets": [
            {"name": "quelle.zip", "browser_download_url": "z"},
            {"name": name, "browser_download_url": "x", "digest": "sha256:ab"}]}

    def test_mac_gets_the_build_for_its_processor(self):
        names = ["Music-Renamer-Setup-1.2.0.exe", "Music-Renamer-1.2.0-macOS-arm64.dmg",
                 "Music-Renamer-1.2.0-macOS-intel.dmg"]
        chosen = {machine: [n for n in names if updater.asset_pattern(True, machine, False).match(n)]
                  for machine in ("arm64", "x86_64")}
        self.assertEqual(chosen, {"arm64": names[1:2], "x86_64": names[2:]})

    def test_linux_gets_the_window_package_for_its_processor(self):
        names = ["Music-Renamer-Setup-1.2.0.exe", "music-renamer_1.2.0_amd64.deb", "music-renamer_1.2.0_arm64.deb",
                 "music-renamer-cli_1.2.0_amd64.deb", "music-renamer-cli_1.2.0_arm64.deb"]
        chosen = {machine: [n for n in names if updater.asset_pattern(False, machine, True).match(n)]
                  for machine in ("x86_64", "aarch64")}
        self.assertEqual(chosen, {"x86_64": names[1:2], "aarch64": names[2:3]})

    def test_linux_installs_through_apt_and_restarts(self):
        with mock.patch.object(updater.system, "LINUX", True), mock.patch.object(updater.subprocess, "run") as run, \
                mock.patch.object(updater.subprocess, "Popen") as popen:
            updater.start_installer("/tmp/x.deb")
        self.assertEqual(run.call_args[0][0], ["pkexec", "apt-get", "install", "-y", "/tmp/x.deb"])
        self.assertEqual(popen.call_args[0][0], ["music-renamer"])

    def test_refused_linux_install_names_the_manual_way(self):
        with mock.patch.object(updater.system, "LINUX", True), \
                mock.patch.object(updater.subprocess, "run", side_effect=FileNotFoundError("pkexec")), \
                mock.patch.object(updater.subprocess, "Popen") as popen, \
                self.assertRaisesRegex(RuntimeError, "sudo apt install /tmp/x.deb"):
            updater.start_installer("/tmp/x.deb")
        popen.assert_not_called()

    def test_mac_opens_the_disk_image_when_it_cannot_replace_itself(self):
        with mock.patch.object(updater.system, "MACOS", True), mock.patch.object(updater, "mac_app_bundle", return_value=None), \
                mock.patch.object(updater.subprocess, "Popen") as popen:
            updater.start_installer("x.dmg")
        popen.assert_called_once_with(["open", "x.dmg"])

    def test_mac_replaces_itself_after_quitting(self):
        with tempfile.TemporaryDirectory() as folder:
            image = os.path.join(folder, "Music-Renamer-1.2.0-macOS-arm64.dmg")
            app = "/Applications/Music Renamer.app"
            with mock.patch.object(updater.system, "MACOS", True), \
                    mock.patch.object(updater, "mac_app_bundle", return_value=app), \
                    mock.patch.object(updater.subprocess, "Popen") as popen:
                updater.start_installer(image, "/daten/update-protokoll.txt")
            script = os.path.join(folder, "update.sh")
            self.assertEqual(popen.call_args[0][0], ["/bin/bash", script])
            self.assertTrue(popen.call_args[1]["start_new_session"])
            with open(script, encoding="utf-8") as f:
                text = f.read()
        self.assertIn(f"kill -0 {os.getpid()}", text)
        self.assertIn("app='/Applications/Music Renamer.app'", text)
        self.assertIn("/daten/update-protokoll.txt", text)
        # Die alte App verschwindet erst, wenn die neue vollständig kopiert ist
        self.assertLess(text.index('ditto "$mount/Music Renamer.app"'), text.index('mv "$app" "$app.alt"'))
        self.assertLess(text.index('mv "$app.neu" "$app"'), text.index('rm -rf "$app.alt"\nhdiutil'))
        self.assertTrue(text.rstrip().endswith('open "$app"'))
        self.assertNotIn('open "$app"', updater.mac_update_script(image, app, 1, "log", restart=False))

    def test_mac_bundle_only_where_it_can_be_replaced(self):
        with tempfile.TemporaryDirectory() as folder:
            executable = os.path.join(folder, "Music Renamer.app", "Contents", "MacOS", "Music Renamer")
            self.assertEqual(updater.mac_app_bundle(executable), os.path.join(folder, "Music Renamer.app"))
            with mock.patch.object(updater.os, "access", return_value=False):
                self.assertIsNone(updater.mac_app_bundle(executable))
        for executable in ("/Volumes/Music Renamer/Music Renamer.app/Contents/MacOS/Music Renamer",
                           "/private/var/folders/x/AppTranslocation/1/d/Music Renamer.app/Contents/MacOS/Music Renamer",
                           "/usr/bin/python3"):
            self.assertIsNone(updater.mac_app_bundle(executable))

    def test_newer_version_is_offered(self):
        release = updater.parse_release(self.release("v1.2.0"), "1.1.9")
        self.assertEqual((release.version, release.asset_url), ("1.2.0", "x"))

    def test_numeric_compare(self):
        self.assertIsNotNone(updater.parse_release(self.release("v0.10.0"), "0.9.0"))

    def test_same_or_older_is_ignored(self):
        self.assertIsNone(updater.parse_release(self.release("v1.2.0"), "1.2.0"))
        self.assertIsNone(updater.parse_release(self.release("v1.0.0"), "1.2.0"))

    def test_release_without_installer_is_ignored(self):
        self.assertIsNone(updater.parse_release(self.release("v2.0.0", "notizen.txt"), "1.0.0"))

    def test_installer_restarts_the_app(self):
        with mock.patch.object(updater.subprocess, "Popen") as popen:
            updater.start_installer("setup.exe")
        arguments = popen.call_args.args[0]
        self.assertIn("/VERYSILENT", arguments)
        self.assertIn("/RESTARTAPP=1", arguments)

    def test_wrong_checksum_is_rejected(self):
        release = updater.Release("1.2.0", "u", "x", "Music-Renamer-Setup-1.2.0.exe", "sha256:falsch")
        with mock.patch.object(urllib.request, "urlopen", return_value=io.BytesIO(b"daten")) as fake:
            fake.return_value.headers = {}
            with self.assertRaises(ValueError):
                updater.download(release)


if __name__ == "__main__":
    unittest.main()
