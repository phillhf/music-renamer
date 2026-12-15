"""Menüführung: Schritte, Seiten und gespeicherter Status. Braucht eine Anzeige, unter Linux xvfb."""
import os
import sys
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest
from argparse import Namespace
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from musicrenamer import cli, gui


def has_display():
    # Kein Probefenster: Tk 9 stürzt auf dem Mac ab, wenn im selben Prozess ein zweites Tk entsteht
    return bool(os.environ.get("DISPLAY")) or not sys.platform.startswith("linux")


@unittest.skipUnless(has_display(), "braucht eine Anzeige")
class Navigation(unittest.TestCase):
    """Alle Tests teilen ein Fenster, aus demselben Grund."""

    @classmethod
    def setUpClass(cls):
        cls.saved = {}
        cls.data = tempfile.TemporaryDirectory()
        cls.patchers = [mock.patch.object(cli, "APP_DIR", cls.data.name),
                        mock.patch.object(gui, "load_settings", return_value={"ordner": "C:/Musik"}),
                        mock.patch.object(gui, "save_settings", side_effect=cls.saved.update)]
        for patcher in cls.patchers:
            patcher.start()
        cls.app = gui.App(auto_update_check=False)

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()
        for patcher in cls.patchers:
            patcher.stop()
        cls.data.cleanup()

    def setUp(self):
        self.saved.clear()
        self.app.status.clear()
        self.app.folder.set("C:/Musik")
        self.app.target_folder.set("")
        self.set_levels()
        self.app.file_name.set(gui.NAME_PATTERNS[0])
        self.app._go("dubletten")
        self.app.update()

    def set_levels(self, *labels):
        for variable, label in zip(self.app.levels, [*labels, *[gui.NO_FOLDER] * gui.FOLDER_DEPTH]):
            variable.set(label)

    def wait(self, condition, seconds=5):
        end = time.time() + seconds
        while time.time() < end and not condition():
            self.app.update()
            time.sleep(0.02)

    def visible_page(self):
        return next(key for key, page in self.app.pages.items()
                    if page.winfo_ismapped() and self.app.content.winfo_children()[-1] is page)

    def test_log_stays_visible_on_every_page(self):
        # Auf dem Mac war das Protokoll auf null Höhe gedrückt; Meldungen wie „nichts gefunden“ blieben unsichtbar
        for key in (*gui.STEPS, gui.QUICK, gui.CONVERT):
            self.app._go(key)
            self.app.update()
            self.assertGreaterEqual(self.app.log.winfo_height(), gui.LOG_MIN_HEIGHT // 2, key)

    def test_starts_with_step_one(self):
        self.assertEqual(self.visible_page(), "dubletten")
        self.assertIn("Noch nicht ausgeführt", self.app.nav_texts["dubletten"].get())

    def test_next_button_leads_through_the_steps(self):
        for current, following in (("dubletten", "tags"), ("tags", "umbenennen")):
            self.app._go(current)
            button = next(w for w in self.all_widgets(self.app.pages[current])
                          if isinstance(w, ttk.Button) and str(w.cget("text")).startswith("Weiter zu Schritt"))
            button.invoke()
            self.app.update()
            self.assertEqual(self.visible_page(), following)

    def all_widgets(self, widget):
        yield widget
        for child in widget.winfo_children():
            yield from self.all_widgets(child)

    def test_finished_run_marks_the_step_for_this_collection(self):
        self.app._start("tags", lambda args: None, True)
        self.wait(lambda: "Ausgeführt am" in self.app.nav_texts["tags"].get())
        self.assertIn("Ausgeführt am", self.app.nav_texts["tags"].get())
        self.assertIn("tags", self.saved["status"][next(iter(self.saved["status"]))])
        self.app.folder.set("C:/Andere")
        self.assertIn("Noch nicht ausgeführt", self.app.nav_texts["tags"].get())

    def test_preview_and_cancelled_review_do_not_count(self):
        self.app._start("dubletten", lambda args: None, False)

        def cancelled_review(args):
            self.app.review_cancelled = True
        self.wait(lambda: str(self.app.cancel_button.cget("state")) == "disabled", 1)
        self.app._start("umbenennen", cancelled_review, True)
        self.wait(lambda: False, 1)
        self.assertIn("Noch nicht ausgeführt", self.app.nav_texts["dubletten"].get())
        self.assertIn("Noch nicht ausgeführt", self.app.nav_texts["umbenennen"].get())

    def test_example_follows_pattern_and_target(self):
        self.app.target_folder.set("D:/Sortiert")
        self.set_levels("Zeitraum", "Genre")
        self.app.period_years.set("5")
        self.assertIn(os.path.join("D:/Sortiert", "1985 - 1989", "Funk", "Prince - Kiss.mp3"), self.app.example.get())
        self.set_levels()
        self.assertIn(os.path.join("D:/Sortiert", "Prince - Kiss.mp3"), self.app.example.get())
        self.set_levels("Interpret", "Album")
        self.app.file_name.set("{track} - {title}")
        self.assertIn(os.path.join("Prince", "Parade", "04 - Kiss.mp3"), self.app.example.get())
        self.app.file_name.set("{kaputt}")
        self.assertIn("ungültig", self.app.example.get())

    def test_name_builder_follows_and_writes_the_file_name(self):
        builder = self.app.name_builder
        self.app.file_name.set("")
        self.app.update()
        self.assertEqual(builder.chips, [])
        # Songname, Jahr, Interpret wie gewünscht anklicken
        for field in ("title", "year", "artist"):
            builder.add(field)
        self.assertEqual(self.app.file_name.get(), "{title} - {year} - {artist}")
        self.assertEqual(len(builder.chips), 3)
        self.assertIn("Kiss - 1986 - Prince.mp3", self.app.example.get())
        builder.move(2, 0)
        self.assertEqual(self.app.file_name.get(), "{artist} - {title} - {year}")
        builder.texts[2].set(" (")
        builder.texts[3].set(")")
        self.assertEqual(self.app.file_name.get(), "{artist} - {title} ({year})")
        self.assertIn("Prince - Kiss (1986).mp3", self.app.example.get())
        builder._remove(0)
        self.assertEqual(self.app.file_name.get(), "{title} ({year})")
        # Ein Schrägstrich im Trennzeichen würde einen Ordner anlegen
        builder.texts[1].set(" / ")
        self.assertEqual(self.app.file_name.get(), "{title} - {year})")
        # Getippte oder gewählte Muster erscheinen als Bausteine
        self.app.file_name.set(gui.NAME_PATTERNS[2])
        self.app.update()
        self.assertEqual(len(builder.chips), 4)

    def test_name_builder_drag_and_drop(self):
        builder = self.app.name_builder
        self.app._go("umbenennen")
        self.app.file_name.set("{artist} - {title}")
        self.app.update()

        def drag(source, x, y):
            builder._press(SimpleNamespace(x_root=0, y_root=0), source)
            builder._motion(SimpleNamespace(x_root=x, y_root=y))
            builder._release(SimpleNamespace(x_root=x, y_root=y))
            self.app.update()

        left = builder.chips[0].winfo_rootx() + 2
        middle_y = builder.row.winfo_rooty() + builder.row.winfo_height() // 2
        drag(("palette", "year"), left, middle_y)
        self.assertEqual(self.app.file_name.get(), "{year} - {artist} - {title}")
        right = builder.chips[-1].winfo_rootx() + builder.chips[-1].winfo_width() + 5
        drag(("name", 0), right, middle_y)
        self.assertEqual(self.app.file_name.get(), "{artist} - {title} - {year}")
        drag(("name", 0), right, middle_y + 200)  # aus dem Namen herausgezogen
        self.assertEqual(self.app.file_name.get(), "{title} - {year}")
        # Ein Klick ohne Ziehen hängt den Baustein hinten an
        builder._press(SimpleNamespace(x_root=5, y_root=5), ("palette", "genre"))
        builder._release(SimpleNamespace(x_root=5, y_root=5))
        self.assertEqual(self.app.file_name.get(), "{title} - {year} - {genre}")

    def test_folders_are_optional_and_build_the_pattern(self):
        self.assertEqual(self.app._pattern(), "{artist} - {title}")
        self.set_levels("Zeitraum", "Genre")
        self.assertEqual(self.app._pattern(), "{zeitraum}/{genre}/{artist} - {title}")
        # Jede Reihenfolge, Lücken und eigene Namen
        self.set_levels("Genre", gui.NO_FOLDER, "{genre} ({jahrzehnt})", "album")
        self.assertEqual(self.app._pattern(), "{genre}/{genre} ({jahrzehnt})/{album}/{artist} - {title}")
        self.assertIn(os.path.join("Funk", "Funk (1980er)", "Parade", "Prince - Kiss.mp3"), self.app.example.get())
        self.app._save()
        self.assertEqual(self.saved["ordner_ebenen"], ["{genre}", "{genre} ({jahrzehnt})", "{album}"])

    def test_old_checkboxes_become_levels(self):
        old = {"ordner_zeitraum": True, "ordner_genre": False, "ordner_album": True, "muster": "x"}
        self.assertEqual(gui.saved_levels(old), ["{zeitraum}", "{albumartist}", "{album}", ""])
        self.assertEqual(gui.saved_levels({"muster": "{zeitraum}/{genre}/{title}"}), ["{zeitraum}", "{genre}", "", ""])
        self.assertEqual(gui.saved_levels({"ordner_ebenen": ["{label}"]}), ["{label}", "", "", ""])

    def test_warns_when_step_two_is_missing_and_offers_new_collection(self):
        started = []
        with mock.patch.object(self.app, "_start", side_effect=lambda *a, **k: started.append(k)), \
                mock.patch.object(gui.messagebox, "askyesno", return_value=False) as ask:
            self.app._rename(True)
        self.assertEqual((started, self.visible_page()), ([], "tags"))
        self.assertIn("Schritt 2", ask.call_args[0][1])
        self.app.status[self.app._status_key()] = {"tags": "06.11.2026"}
        self.app.target_folder.set("D:/Sortiert")
        self.set_levels("Zeitraum")
        with mock.patch.object(self.app, "_start", side_effect=lambda *a, **k: started.append(k)):
            self.app._rename(True)
        self.assertEqual(started[0]["muster"], "{zeitraum}/{artist} - {title}")
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            started[0]["then"]()
        self.assertEqual(self.app.folder.get(), "D:/Sortiert")

    def test_genre_window_merges_and_writes(self):
        from musicrenamer import genre_window, genres
        tracks = [SimpleNamespace(genre=g, path=f"{n}.mp3") for n, g in enumerate(("Dubstep", "House", "House", "Rock"))]
        written = []
        with mock.patch.object(genres, "load_rules", return_value={"rock": "Dubstep"}),                 mock.patch.object(genres, "save_rules") as save,                 mock.patch.object(genre_window.messagebox, "askyesno", return_value=True):
            window = genre_window.GenreWindow(self.app, tracks, written.extend)
            window.tree.selection_set(["Dubstep", "House"])
            window.target.set("Rock")
            window._merge()  # Rock zeigte auf Dubstep; das würde ein Kreis, also gilt Rock selbst
            self.assertEqual(window.tree.set("House", "target"), "Rock")
            self.assertEqual(window.tree.set("Rock", "target"), "")
            self.assertIn("3 Dateien bekommen ein neues Genre", window.summary.get())
            window.tree.selection_set(["Dubstep"])
            window._unmerge()
            window._write()
        self.assertEqual(save.call_args[0][1], {"house": "Rock"})
        self.assertEqual(sorted((t.path, g) for t, g in written), [("1.mp3", "Rock"), ("2.mp3", "Rock")])

    def test_end_of_run_says_it_is_over(self):
        def work(fail=None):
            if fail:
                raise fail
        for fail, expected in ((None, "Fertig, der Lauf ist abgeschlossen."), (gui.Cancelled(), "Abgebrochen."),
                               (ValueError("x"), "Mit Fehler beendet, siehe Protokoll.")):
            self.app._run_background(work, fail)
            self.wait(lambda: self.app.progress_text.get() == expected)
            self.assertEqual(self.app.progress_text.get(), expected)
            with open(self.app.live.path, encoding="utf-8") as f:
                self.assertTrue(f.read().rstrip().endswith(f"■ {expected}"))

    def test_bar_keeps_moving_between_stages_and_live_log_follows(self):
        self.app._show_progress(5, 10, "Metadaten suchen", 30)
        self.assertEqual((str(self.app.progress.cget("mode")), self.app.progress["value"]), ("determinate", 50))
        self.app._show_progress(10, 10, "Metadaten suchen", None)
        self.assertEqual(str(self.app.progress.cget("mode")), "indeterminate")
        # Kein Versprechen eines nächsten Abschnitts: Vielleicht war es der letzte
        self.assertEqual(self.app.progress_text.get(), "Metadaten suchen fertig, einen Moment …")
        self.app._show_progress(0, 0, "Alben zuordnen", None)
        self.assertEqual(self.app.progress_text.get(), "Alben zuordnen …")
        self.app._show_progress(1, 4, "Album-Angaben laden", None)
        self.assertEqual(str(self.app.progress.cget("mode")), "determinate")
        gui.job.detail("Gefunden: a.mp3")
        self.app._set_busy(False)
        self.assertEqual(str(self.app.progress.cget("mode")), "determinate")
        with open(self.app.live.path, encoding="utf-8") as f:
            text = f.read()
        for expected in ("Metadaten suchen: 5 von 10", "Alben zuordnen …", "Gefunden: a.mp3"):
            self.assertIn(expected, text)

    def test_live_window_command(self):
        command = gui.system.live_view_command(r"C:\Daten\O'Brien\live.txt", "Live")
        if gui.system.MACOS:
            self.assertEqual(command[0], "osascript")
        elif not gui.system.LINUX:
            self.assertIn("-Wait", command[-1])
            self.assertIn("O''Brien", command[-1])
        with mock.patch.object(gui.system, "open_live_view", return_value=False), \
                mock.patch.object(gui.messagebox, "showinfo") as info:
            self.app._open_live()
        self.assertIn("live-protokoll.txt", info.call_args[0][1])

    def test_advanced_options_open_and_close(self):
        toggle = next(w for w in self.all_widgets(self.app.pages["tags"])
                      if isinstance(w, ttk.Button) and "Erweitert" in str(w.cget("text")))
        self.app._go("tags")
        self.app.update()
        opened = self.app.level_box.winfo_ismapped()
        toggle.invoke()
        self.app.update()
        self.assertNotEqual(self.app.level_box.winfo_ismapped(), opened)
        toggle.invoke()
        self.app.update()
        self.assertEqual(self.app.level_box.winfo_ismapped(), opened)

    def test_start_over_clears_status_after_asking(self):
        self.app.status[self.app._status_key()] = {"tags": "06.11.2026"}
        self.app._refresh_nav()
        with mock.patch.object(gui.messagebox, "askyesno", return_value=False), \
                mock.patch.object(self.app, "_run_background") as run:
            self.app._forget()
        self.assertFalse(run.called)
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True), \
                mock.patch.object(self.app, "_run_background") as run:
            self.app._forget()
        self.assertIs(run.call_args[0][0], cli.cmd_forget)
        self.assertIn("Noch nicht ausgeführt", self.app.nav_texts["tags"].get())

    def test_convert_collection_into_target_with_one_button(self):
        self.app._go(gui.CONVERT)
        self.app.convert_target.set("D:/MP3")
        with mock.patch.object(self.app, "_run_background") as run:
            self.app._convert_collection()
        command, args = run.call_args[0]
        self.assertIs(command, cli.cmd_convert)
        # Die Sammlung oben, ohne Vorschau und ohne Prüfansicht, Originale bleiben
        self.assertEqual((args.dateien, args.ziel, args.apply, args.originale_behalten), (["C:/Musik"], "D:/MP3", True, True))
        self.assertIsNone(getattr(args, "review", None))
        self.assertEqual(self.saved["umwandeln_ziel"], "D:/MP3")
        self.app.folder.set("")
        with mock.patch.object(gui.messagebox, "showinfo") as info, mock.patch.object(self.app, "_run_background") as run:
            self.app._convert_collection()
        self.assertTrue(info.called)
        self.assertFalse(run.called)
        self.app.convert_target.set("")

    def test_convert_single_files_dropped_or_clicked(self):
        self.app._go(gui.CONVERT)
        self.app.convert_target.set("D:/MP3")
        with tempfile.TemporaryDirectory() as root:
            files = [os.path.join(root, "a.wav"), os.path.join(root, "b.mp4")]
            # Abgelegt auf der Umwandeln-Seite: wird gleich umgewandelt, nichts wird umbenannt
            event = SimpleNamespace(data=self.app.tk.call("list", *files), action="copy")
            with mock.patch.object(self.app, "_run_background") as run:
                self.app._drop(event)
            command, args = run.call_args[0]
            self.assertIs(command, cli.cmd_convert)
            self.assertEqual((args.dateien, args.ziel, args.apply), ([os.path.normpath(f) for f in files], "D:/MP3", True))
            # Das Ablagefeld lässt sich auch anklicken, falls Ziehen nicht geht
            self.assertIs(self.app.convert_drop.master, self.app.pages[gui.CONVERT])
            with mock.patch.object(gui.filedialog, "askopenfilenames", return_value=files[:1]), \
                    mock.patch.object(self.app, "_run_background") as run:
                self.app.convert_drop.event_generate("<Button-1>")
                self.app.update()
            self.assertEqual(run.call_args[0][1].dateien, [os.path.normpath(files[0])])
        self.app.convert_target.set("")

    def test_quick_rename_has_its_own_page(self):
        self.assertIs(self.app.drop_zone.master, self.app.pages[gui.QUICK])


if __name__ == "__main__":
    unittest.main()
