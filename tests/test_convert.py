"""Umwandeln nach MP3: Erkennung von Videos, Umwandlung, Verlauf."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from musicrenamer import cli, convert, journal, library, tags

FFMPEG, FFPROBE = convert.find_tool("ffmpeg"), convert.find_tool("ffprobe")
COVER = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                      "1f15c4890000000d49444154789c6360000002000154a24f650000000049454e44ae426082")


def probe_answer(*streams, duration="200.0"):
    return subprocess.CompletedProcess([], 0, json.dumps({"streams": list(streams),
                                                         "format": {"duration": duration}}).encode(), b"")


AUDIO = {"codec_type": "audio", "codec_name": "flac"}
COVER_STREAM = {"codec_type": "video", "codec_name": "mjpeg", "disposition": {"attached_pic": 1}}
FILM = {"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080, "nb_frames": "4800",
        "disposition": {"attached_pic": 0}}


class Detection(unittest.TestCase):
    def kind(self, *streams):
        with mock.patch.object(convert.subprocess, "run", return_value=probe_answer(*streams)):
            return convert.probe("x", "ffprobe")

    def test_cover_is_no_video_but_a_film_is(self):
        self.assertEqual(self.kind(AUDIO)["kind"], "audio")
        self.assertEqual(self.kind(AUDIO, COVER_STREAM)["kind"], "audio")
        self.assertTrue(self.kind(AUDIO, COVER_STREAM)["cover"])
        film = self.kind(AUDIO, FILM)
        self.assertEqual((film["kind"], film["reason"]), ("video", "h264 1920x1080"))
        # Ein Musikvideo mit Cover bleibt trotzdem ein Video
        self.assertEqual(self.kind(AUDIO, COVER_STREAM, FILM)["kind"], "video")

    def test_without_sound_or_broken(self):
        self.assertEqual(self.kind(FILM)["kind"], "video")
        self.assertEqual(self.kind(COVER_STREAM)["kind"], "stumm")
        broken = subprocess.CompletedProcess([], 1, b"", b"Invalid data found")
        with mock.patch.object(convert.subprocess, "run", return_value=broken):
            self.assertEqual(convert.probe("x", "ffprobe")["kind"], "defekt")

    def test_candidates_skip_mp3_and_originals(self):
        with tempfile.TemporaryDirectory() as root:
            for name in ("a.flac", "b.mp3", "c.mp4", "d.txt", "f.xyz", "g.JPG", "H.MP3", ".versteckt",
                         os.path.join(convert.ORIGINALS, "e.flac")):
                os.makedirs(os.path.dirname(os.path.join(root, name)), exist_ok=True)
                open(os.path.join(root, name), "wb").close()
            found = [os.path.basename(p) for p in convert.find_candidates([root])]
            # Unbekannte Endungen werden auch geprüft, ob Ton drin ist
            self.assertEqual(found, ["a.flac", "c.mp4", "f.xyz"])
            # Die Sammlung liest den Ordner der Originale auch nicht mehr
            self.assertEqual(sorted(os.path.basename(p) for p in library.find_audio(root)),
                             ["H.MP3", "a.flac", "b.mp3", "c.mp4"])

    def test_protocol_says_why_files_are_left_alone(self):
        with tempfile.TemporaryDirectory() as root:
            row = lambda name, why="": {"Datei": os.path.join(root, name), "Grund": why}
            rows = [row("a.flac"), row(os.path.join("Live", "b.mp4"), "das ist ein Video, Videos wandle ich nicht um."),
                    row("c.wav", "die Datei lässt sich nicht lesen.")]
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.show_left_alone(rows, {os.path.join(root, "a.flac")}, root, "b.csv"), 2)
            self.assertEqual(out.getvalue().splitlines(), [
                f"✘ Nicht umgewandelt: {os.path.join('Live', 'b.mp4')} – das ist ein Video, Videos wandle ich nicht um.",
                "✘ Nicht umgewandelt: c.wav – die Datei lässt sich nicht lesen."])
            with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(cli, "LEFT_ALONE_SHOWN", 1):
                cli.show_left_alone(rows, set(), root, "b.csv")
            self.assertIn("und 2 weitere, alle stehen im Bericht b.csv", out.getvalue())

    def test_summary_says_what_came_out_and_where(self):
        def summary(*values):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                cli.convert_summary(*values)
            return out.getvalue().strip()
        self.assertEqual(summary(1, 2, 1, "D:\\MP3"), "Fertig: 1 Datei umgewandelt, sie liegt in D:\\MP3. "
                                                       "2 nicht umgewandelt, 1 fehlgeschlagen, die Gründe stehen oben.")
        self.assertEqual(summary(3, 0, 0, None), "Fertig: 3 Dateien umgewandelt, sie liegen neben ihren Originalen.")
        self.assertEqual(summary(0, 1, 0, None), "Fertig: keine Datei umgewandelt. 1 nicht umgewandelt, die Gründe stehen oben.")
        self.assertEqual(summary(2, 0, 0, None, True), "Abgebrochen: 2 Dateien umgewandelt, sie liegen neben ihren Originalen.")

    def test_target_folder_keeps_subfolders(self):
        root, dest = os.path.join("x", "Musik"), os.path.join("y", "MP3")
        self.assertEqual(convert.target_for(os.path.join(root, "A", "b.flac")), os.path.join(root, "A", "b.mp3"))
        self.assertEqual(convert.target_for(os.path.join(root, "A", "b.flac"), dest, root), os.path.join(dest, "A", "b.mp3"))
        # Einzelne Dateien von irgendwo landen direkt im Zielordner
        self.assertEqual(convert.target_for(os.path.join("z", "c.wav"), dest, root), os.path.join(dest, "c.mp3"))
        self.assertEqual(convert.target_for(os.path.join("z", "c.wav"), dest), os.path.join(dest, "c.mp3"))

    def test_undo_brings_original_back_and_removes_mp3(self):
        with tempfile.TemporaryDirectory() as root:
            source = os.path.join(root, "a.flac")
            backup = os.path.join(root, convert.ORIGINALS, "a.flac")
            created = os.path.join(root, "a.mp3")
            os.makedirs(os.path.dirname(backup))
            open(backup, "wb").close()
            open(created, "wb").close()
            log = journal.Journal(os.path.join(root, "data"), "umwandeln")
            log.record(action="convert", source=source, created=created, backup=backup)
            log.close()
            journal.undo_last(os.path.join(root, "data"))
            self.assertTrue(os.path.exists(source))
            self.assertFalse(os.path.exists(created) or os.path.exists(backup))


@unittest.skipUnless(FFMPEG and FFPROBE, "braucht ffmpeg und ffprobe")
class RealConversion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Musik")
        os.makedirs(os.path.join(self.root, "Album"))
        for name, value in (("DATA_DIR", os.path.join(self.tmp.name, "data")),
                            ("REPORT_DIR", os.path.join(self.tmp.name, "berichte"))):
            patcher = mock.patch.object(cli, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def make(self, name, *options, video=False):
        path = os.path.join(self.root, name)
        inputs = ["-f", "lavfi", "-i", "sine=frequency=440:duration=6"]
        if video:
            inputs += ["-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=6"]
        subprocess.run([FFMPEG, "-v", "error", "-y", *inputs, *options, path], check=True)
        return path

    def run_convert(self, apply, **options):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            cli.cmd_convert(Namespace(dateien=[self.root], apply=apply, qualitaet=options.get("qualitaet", "v0"),
                                      originale_behalten=options.get("keep", False)))
        return output.getvalue()

    def test_audio_is_converted_with_tags_and_cover_videos_stay(self):
        flac = self.make(os.path.join("Album", "song.flac"))
        tags.write_tags(flac, {"artist": "Queen", "title": "Kiss", "album": "Parade", "track": "4", "cover": COVER})
        m4a = self.make("talk.m4a", "-c:a", "aac", "-b:a", "128k")
        film = self.make("film.mp4", "-c:v", "libx264", "-c:a", "aac", "-shortest", video=True)
        wav = self.make("raw.wav")
        # Jede Audiodatei, egal welche Endung; eine unbekannte Datei ohne Ton taucht nicht auf
        rare = self.make("seltsam.dat", "-f", "wav")
        with open(os.path.join(self.root, "notizen.abc"), "w") as other:
            other.write("kein Ton")
        preview = self.run_convert(False)
        # Im Protokoll steht jede Datei: was passieren würde oder warum nicht
        self.assertIn("✘ Nicht umgewandelt: film.mp4 – das ist ein Video, Videos wandle ich nicht um.", preview)
        self.assertEqual(preview.count("Würde umgewandelt: "), 4)
        self.assertIn(f"Würde umgewandelt: raw.wav → {convert.target_for(wav)}", preview)
        self.assertNotIn("notizen.abc", preview)
        self.assertFalse(os.path.exists(convert.target_for(flac)))

        output = self.run_convert(True)
        self.assertIn(f"✔ Umgewandelt: raw.wav → {convert.target_for(wav)} (das Original liegt jetzt in "
                      f"{convert.originals_folder(wav, self.root)})", output)
        self.assertIn(f"✔ Umgewandelt: {os.path.join('Album', 'song.flac')} → {convert.target_for(flac)}", output)
        self.assertTrue(output.rstrip().endswith("Fertig: 4 Dateien umgewandelt, sie liegen neben ihren Originalen. "
                                                 "1 nicht umgewandelt, die Gründe stehen oben."), output)
        for source in (flac, m4a, wav, rare):
            mp3 = convert.target_for(source)
            self.assertTrue(os.path.exists(mp3), mp3)
            self.assertFalse(os.path.exists(source))
            self.assertTrue(os.path.exists(convert.originals_folder(source, self.root)))
            self.assertEqual(convert.probe(mp3, FFPROBE)["kind"], "audio")
        self.assertTrue(os.path.exists(film))
        self.assertFalse(os.path.exists(convert.target_for(film)))
        audio = tags.open_audio(convert.target_for(flac))
        values = tags.read_tags(audio)
        self.assertEqual((values["artist"], values["title"], values["album"], values["track"]),
                         ("Queen", "Kiss", "Parade", "4"))
        self.assertEqual(tags.read_cover(audio), COVER)

        journal.undo_last(cli.DATA_DIR)
        for source in (flac, m4a, wav, rare):
            self.assertTrue(os.path.exists(source))
            self.assertFalse(os.path.exists(convert.target_for(source)))

    def many_kinds(self):
        cover = os.path.join(self.tmp.name, "cover.png")
        subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:size=300x300", "-frames:v", "1",
                        cover], check=True)
        with_cover = ["-i", cover, "-map", "0:a", "-map", "1:v", "-disposition:v", "attached_pic"]
        variants = {
            "24bit 96kHz.wav": ["-ar", "96000", "-c:a", "pcm_s24le"],
            "float.wav": ["-c:a", "pcm_f32le"],
            "fuenf eins.wav": ["-af", "pan=5.1|c0=c0|c1=c0|c2=c0|c3=c0|c4=c0|c5=c0", "-c:a", "pcm_s16le"],
            "mulaw mono.wav": ["-ar", "8000", "-ac", "1", "-c:a", "pcm_mulaw"],
            "adpcm.wav": ["-c:a", "adpcm_ms"],
            "rf64.wav": ["-rf64", "always"],
            "mit tags.wav": ["-metadata", "artist=Queen", "-metadata", "title=Kiss"],
            "GROSS.WAV": [],
            "Ä ö ü – ’ & #.wav": [],
            "nur ton.mp4": ["-c:a", "aac"],
            "mit cover.mp4": [*with_cover, "-c:a", "aac", "-c:v", "mjpeg"],
            "alac.mp4": ["-c:a", "alac"],
            "mp3 drin.mp4": ["-c:a", "libmp3lame"],
            "itunes.m4a": [*with_cover, "-c:a", "aac", "-c:v", "png"],
        }
        sources = [self.make(name, *options) for name, options in variants.items()]
        # WAV aus einem Datenstrom: Längenangaben im Kopf fehlen, wie bei manchen Rekordern
        streamed = os.path.join(self.root, "gestreamt.wav")
        with open(streamed, "wb") as out:
            subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine=duration=6", "-f", "wav", "pipe:1"],
                           stdout=out, check=True)
        return [*sources, streamed]

    def convert_many_kinds(self, ffmpeg, ffprobe):
        sources = self.many_kinds()
        with mock.patch.object(convert, "tools", return_value=(ffmpeg, ffprobe)):
            output = self.run_convert(True)
        missing = [os.path.basename(p) for p in sources if not os.path.exists(convert.target_for(p))]
        self.assertEqual(missing, [], output)

    def test_many_kinds_of_wav_and_mp4_are_converted(self):
        self.convert_many_kinds(FFMPEG, FFPROBE)

    @unittest.skipUnless(os.environ.get("SHIPPED_FFMPEG"), "braucht das mitgelieferte ffmpeg")
    def test_many_kinds_with_the_shipped_ffmpeg(self):
        folder = os.environ["SHIPPED_FFMPEG"]
        suffix = ".exe" if os.name == "nt" else ""
        self.convert_many_kinds(os.path.join(folder, "ffmpeg" + suffix), os.path.join(folder, "ffprobe" + suffix))

    def serato_wav(self, seconds=6):
        """WAV wie aus Serato: fmt, Cue-Punkte, Ton, ID3-Abschnitt mit GEOB-Frames; Abschnitte aus einer echten Datei."""
        pcm = subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", f"sine=duration={seconds}", "-ac", "2",
                              "-ar", "44100", "-f", "s16le", "pipe:1"], capture_output=True, check=True).stdout
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "daten")
        with open(os.path.join(folder, "serato-cue.bin"), "rb") as f:
            cue = f.read()
        with open(os.path.join(folder, "serato-id3.bin"), "rb") as f:
            id3 = f.read()
        import struct
        fmt = b"fmt " + struct.pack("<IHHIIHH", 16, 1, 2, 44100, 176400, 4, 16)
        body = b"WAVE" + fmt + cue + b"data" + struct.pack("<I", len(pcm)) + pcm + id3
        path = os.path.join(self.root, "2002 02 Künstler - Titel, Titel [00m06s].wav")
        with open(path, "wb") as out:
            out.write(b"RIFF" + struct.pack("<I", len(body)) + body)
        return path

    def convert_serato(self, ffmpeg, ffprobe):
        path = self.serato_wav()
        print(convert.probe(path, ffprobe))
        with mock.patch.object(convert, "tools", return_value=(ffmpeg, ffprobe)):
            output = self.run_convert(True)
        self.assertTrue(os.path.exists(convert.target_for(path)), output)

    def test_wav_from_serato(self):
        self.convert_serato(FFMPEG, FFPROBE)

    @unittest.skipUnless(os.environ.get("SHIPPED_FFMPEG"), "braucht das mitgelieferte ffmpeg")
    def test_wav_from_serato_with_the_shipped_ffmpeg(self):
        folder = os.environ["SHIPPED_FFMPEG"]
        suffix = ".exe" if os.name == "nt" else ""
        self.convert_serato(os.path.join(folder, "ffmpeg" + suffix), os.path.join(folder, "ffprobe" + suffix))

    def test_into_target_folder_originals_stay(self):
        flac = self.make(os.path.join("Album", "song.flac"))
        wav = self.make("raw.wav")
        dest = os.path.join(self.tmp.name, "MP3")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            cli.cmd_convert(Namespace(dateien=[self.root], apply=True, ziel=dest, qualitaet="v0", originale_behalten=False))
        for source, mp3 in ((flac, os.path.join(dest, "Album", "song.mp3")), (wav, os.path.join(dest, "raw.mp3"))):
            self.assertTrue(os.path.exists(source), out.getvalue())
            self.assertEqual(convert.probe(mp3, FFPROBE)["kind"], "audio")
        self.assertFalse(os.path.exists(os.path.join(self.root, convert.ORIGINALS)))
        # Zweiter Lauf: schon vorhandene MP3s bleiben, nichts wird doppelt umgewandelt
        with contextlib.redirect_stdout(io.StringIO()) as out:
            cli.cmd_convert(Namespace(dateien=[self.root], apply=True, ziel=dest))
        self.assertIn(f"✘ Nicht umgewandelt: raw.wav – im Zielordner liegt schon {os.path.join(dest, 'raw.mp3')}, "
                      "ich überschreibe nichts.", out.getvalue())
        self.assertIn("Fertig: keine Datei umgewandelt. 2 nicht umgewandelt, die Gründe stehen oben.", out.getvalue())
        # Eine einzelne Datei von außerhalb landet direkt im Zielordner
        single = self.make(os.path.join("..", "einzeln.wav"))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            cli.cmd_convert(Namespace(dateien=[single], apply=True, ziel=dest))
        self.assertIn(f"✔ Umgewandelt: einzeln.wav → {os.path.join(dest, 'einzeln.mp3')}\n"
                      f"Fertig: 1 Datei umgewandelt, sie liegt in {dest}.", out.getvalue())
        self.assertTrue(os.path.exists(os.path.join(dest, "einzeln.mp3")))
        self.assertTrue(os.path.exists(single))
        journal.undo_last(cli.DATA_DIR)
        self.assertFalse(os.path.exists(os.path.join(dest, "einzeln.mp3")))
        self.assertTrue(os.path.exists(single))

    def test_two_files_for_the_same_mp3_convert_only_one(self):
        first, second = self.make("Lied.flac"), self.make("Lied.m4a", "-c:a", "aac")
        output = self.run_convert(True)
        self.assertIn("Lied.mp3 entsteht schon aus Lied.flac", open(os.path.join(cli.REPORT_DIR, "umwandeln.csv"),
                                                                    encoding="utf-8-sig").read())
        self.assertIn("✘ Nicht umgewandelt: Lied.m4a – Lied.flac wird schon zu Lied.mp3, "
                      "zwei Dateien können nicht dieselbe MP3 werden.", output)
        self.assertNotIn("Fehlgeschlagen", output)
        self.assertEqual(convert.probe(convert.target_for(first), FFPROBE)["kind"], "audio")
        self.assertTrue(os.path.exists(second))

    def test_keep_originals_and_existing_mp3_is_left_alone(self):
        flac = self.make("a.flac")
        other = self.make("b.flac")
        open(convert.target_for(other), "wb").close()
        self.run_convert(True, keep=True, qualitaet="192")
        self.assertTrue(os.path.exists(flac) and os.path.exists(convert.target_for(flac)))
        self.assertEqual(os.path.getsize(convert.target_for(other)), 0)


if __name__ == "__main__":
    unittest.main()
