"""Baukasten für den Dateinamen: Bausteine wie Titel, Jahr oder Interpret mit der Maus anordnen."""
import re
import tkinter as tk
from tkinter import ttk

from .i18n import FIELD_LABELS, t

FIELD = re.compile(r"\{(\w+)\}")
DEFAULT_SEPARATOR = " - "
EXTRA_LABELS = {"zeitraum": "Zeitraum", "jahrzehnt": "Jahrzehnt", "buchstabe": "Anfangsbuchstabe"}
CHIP = "#dde7f5"
CHIP_ACTIVE = "#b9cff0"
PALETTE_CHIP = "#eeeeee"
MARKER = "#1a5fb4"
PALETTE_COLUMNS = 6


def field_label(field):
    label = FIELD_LABELS.get(field) or EXTRA_LABELS.get(field)
    return t(label) if label else f"{{{field}}}"


def split_pattern(pattern):
    """Zerlegt "{title} ({year})" in Felder und die Texte davor, dazwischen und dahinter.

    Ergebnis: (Felder, Texte) mit len(Texte) == len(Felder) + 1.
    """
    parts = FIELD.split(pattern)
    return parts[1::2], parts[0::2]


def join_pattern(fields, texts):
    out = texts[0]
    for field, text in zip(fields, texts[1:]):
        out += f"{{{field}}}{text}"
    return out


def insert_field(fields, texts, index, field):
    """Fügt ein Feld ein; zwischen Nachbarn kommt ein Trennzeichen, Anfang und Ende bleiben."""
    fields, texts = list(fields), list(texts)
    index = max(0, min(index, len(fields)))
    if fields:
        # Zwischen den Feldern liegen texts[1:-1]; das neue Trennzeichen trennt es vom Nachbarn
        texts.insert(1 + min(index, len(fields) - 1), DEFAULT_SEPARATOR)
    else:
        texts.insert(1, "")
    fields.insert(index, field)
    return fields, texts


def remove_field(fields, texts, index):
    fields, texts = list(fields), list(texts)
    fields.pop(index)
    if fields:
        texts.pop(1 + min(index, len(fields) - 1))
    else:
        texts[0:2] = [texts[0] + texts[1]]
    return fields, texts


def move_field(fields, texts, source, target):
    """Verschiebt ein Feld; die Trennzeichen bleiben an ihrer Stelle, so liest sich der Name weiter."""
    fields = list(fields)
    field = fields.pop(source)
    fields.insert(target if target <= source else target - 1, field)
    return fields, list(texts)


class NameBuilder(ttk.Frame):
    """Zeigt das Muster aus `variable` als Bausteine und schreibt Änderungen dorthin zurück.

    Bausteine aus der unteren Reihe zieht man nach oben in den Namen, im Namen lassen sie sich
    verschieben. Wer einen Baustein aus dem Namen herauszieht oder auf das × klickt, entfernt ihn.
    """

    def __init__(self, parent, variable, fields):
        super().__init__(parent)
        self.variable = variable
        self.fields_offered = fields
        self.chips = []
        self.drag = None
        self.writing = False
        self.row = tk.Frame(self, bg="white", highlightthickness=1, highlightbackground="#a0a0a0",
                            padx=4, pady=4, height=38)
        self.row.pack(fill="x")
        self.marker = tk.Frame(self.row, bg=MARKER, width=3)
        self.empty = ttk.Label(self.row, text=t("Bausteine hierher ziehen"), background="white",
                               foreground="#808080")
        palette = ttk.Frame(self)
        palette.pack(fill="x", pady=(6, 0))
        ttk.Label(palette, text=t("Bausteine:")).grid(row=0, column=0, sticky="nw", padx=(0, 6), pady=3)
        for number, field in enumerate(fields):
            chip = tk.Label(palette, text=field_label(field), bg=PALETTE_CHIP, relief="raised", bd=1,
                            padx=6, pady=2, cursor="hand2")
            chip.grid(row=number // PALETTE_COLUMNS, column=1 + number % PALETTE_COLUMNS, sticky="ew", padx=2, pady=2)
            self._bind_drag(chip, ("palette", field))
        variable.trace_add("write", self._on_variable)
        self._render()

    # Darstellung

    def _parts(self):
        return split_pattern(self.variable.get())

    def _render(self):
        for widget in self.row.winfo_children():
            if widget not in (self.marker, self.empty):
                widget.destroy()
        self.marker.place_forget()
        self.chips = []
        fields, texts = self._parts()
        self.texts = [tk.StringVar(value=text) for text in texts]
        for text in self.texts:
            text.trace_add("write", lambda *unused: self._write_texts())
        for number, text in enumerate(self.texts):
            # Text vor dem ersten und nach dem letzten Baustein nur zeigen, wenn es ihn gibt
            if fields and (0 < number < len(fields) or text.get()):
                self._separator(text).pack(side="left", padx=1)
            if number < len(fields):
                self.chips.append(self._chip(fields[number], number))
        if fields:
            self.empty.pack_forget()
        else:
            if self.texts[0].get():
                self._separator(self.texts[0]).pack(side="left", padx=1)
            self.empty.pack(side="left", padx=4)

    def _separator(self, variable):
        entry = ttk.Entry(self.row, textvariable=variable, width=max(2, len(variable.get()) + 1), justify="center")
        variable.trace_add("write", lambda *unused: entry.configure(width=max(2, len(variable.get()) + 1)))
        return entry

    def _chip(self, field, index):
        chip = tk.Frame(self.row, bg=CHIP, bd=1, relief="raised", cursor="fleur")
        chip.pack(side="left", padx=1)
        name = tk.Label(chip, text=field_label(field), bg=CHIP, padx=6, pady=2, cursor="fleur")
        name.pack(side="left")
        close = tk.Label(chip, text="×", bg=CHIP, padx=4, cursor="hand2")
        close.pack(side="left")
        close.bind("<Button-1>", lambda event: self._remove(index))
        for widget in (chip, name):
            self._bind_drag(widget, ("name", index))
        return chip

    # Muster ändern

    def _set(self, fields, texts, render=True):
        self.writing = True
        try:
            self.variable.set(join_pattern(fields, texts))
        finally:
            self.writing = False
        if render:
            self._render()

    def _write_texts(self):
        fields, _ = self._parts()
        texts = [variable.get().replace("/", "-").replace("{", "").replace("}", "") for variable in self.texts]
        if len(texts) == len(fields) + 1:
            self._set(fields, texts, render=False)

    def _on_variable(self, *unused):
        if not self.writing:
            self._render()

    def _remove(self, index):
        self._set(*remove_field(*self._parts(), index))

    def add(self, field, index=None):
        fields, texts = self._parts()
        self._set(*insert_field(fields, texts, len(fields) if index is None else index, field))

    def move(self, source, target):
        self._set(*move_field(*self._parts(), source, target))

    # Ziehen mit der Maus

    def _bind_drag(self, widget, source):
        widget.bind("<ButtonPress-1>", lambda event: self._press(event, source))
        widget.bind("<B1-Motion>", self._motion)
        widget.bind("<ButtonRelease-1>", self._release)

    def _press(self, event, source):
        self.drag = {"source": source, "x": event.x_root, "y": event.y_root, "ghost": None}

    def _motion(self, event):
        if not self.drag:
            return
        if not self.drag["ghost"]:
            if abs(event.x_root - self.drag["x"]) + abs(event.y_root - self.drag["y"]) < 6:
                return  # nur ein Klick, noch kein Ziehen
            kind, value = self.drag["source"]
            field = value if kind == "palette" else self._parts()[0][value]
            ghost = tk.Toplevel(self)
            ghost.overrideredirect(True)
            ghost.attributes("-topmost", True)
            tk.Label(ghost, text=field_label(field), bg=CHIP_ACTIVE, relief="solid", bd=1, padx=6, pady=2).pack()
            self.drag["ghost"] = ghost
            if kind == "name":
                self.chips[value].configure(relief="sunken")
        self.drag["ghost"].geometry(f"+{event.x_root + 12}+{event.y_root + 8}")
        target = self._target(event.x_root, event.y_root)
        if target is None:
            self.marker.place_forget()
        else:
            self._show_marker(target)

    def _target(self, x, y):
        """Die Einfügestelle unter der Maus oder None, wenn sie nicht über dem Namen steht."""
        row = self.row
        if not (row.winfo_rootx() <= x <= row.winfo_rootx() + row.winfo_width()
                and row.winfo_rooty() - 10 <= y <= row.winfo_rooty() + row.winfo_height() + 10):
            return None
        for number, chip in enumerate(self.chips):
            if x < chip.winfo_rootx() + chip.winfo_width() / 2:
                return number
        return len(self.chips)

    def _show_marker(self, target):
        self.row.update_idletasks()
        if not self.chips:
            x = 2
        elif target < len(self.chips):
            x = self.chips[target].winfo_x() - 3
        else:
            last = self.chips[-1]
            x = last.winfo_x() + last.winfo_width() + 1
        self.marker.place(x=max(0, x), y=2, relheight=1, height=-4)
        self.marker.lift()

    def _release(self, event):
        drag, self.drag = self.drag, None
        self.marker.place_forget()
        if not drag:
            return
        kind, value = drag["source"]
        if not drag["ghost"]:
            if kind == "palette":  # ein Klick hängt den Baustein hinten an
                self.add(value)
            return
        drag["ghost"].destroy()
        target = self._target(event.x_root, event.y_root)
        if kind == "palette":
            if target is not None:
                self.add(value, target)
        elif target is None:
            self._remove(value)  # aus dem Namen herausgezogen
        elif target in (value, value + 1):
            self._render()
        else:
            self.move(value, target)
