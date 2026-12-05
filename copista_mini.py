#!/usr/bin/env python3
"""Copista mini: a scanning station for Linux, for an overhead book scanner that works as a standard USB camera (UVC).

One window: the live picture on the glass and, under it, on the plate, the book's name, the shutter, the count of
photographs and Auto. Each photograph is the scanner's own JPEG frame at full resolution (WIDTH x HEIGHT), written
untouched to BASE/<book>/0001.jpg, 0002.jpg...

Design: Copista for Mac's design system (Copista/DesignSystem), in GTK CSS, points mapped 1:1 to pixels.
Auto: see autocapture.py, and emptymat.py for the empty mat. The window speaks European Portuguese or English, as
the system does (TEXT, --lang).

Signals, for testing and scripting: SIGUSR1 takes a picture, SIGUSR2 switches Auto.
"""

import argparse
import io
import math
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gst", "1.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gst, Gtk  # noqa: E402

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from autocapture import AutoCapture, log, sample  # noqa: E402
from emptymat import shows_empty_mat  # noqa: E402

VERSION = "0.0.1"

# Where the books go: one folder per book. This is the only place that says where.
BASE = Path.home() / "Copista"

APP_ID = "pt.copista.mini"
SOUND = HERE / "shutter.wav"  # Copista for Mac's «tock» (Copista/Sounds/Shutter.wav)
STATE = Path(GLib.get_user_config_dir()) / "copista-mini" / "livro"  # the last book's name

# The scanner: full resolution, the only size at which a frame is the photograph itself. These are the sizes of the
# scanner this was tested with; another scanner needs its own (v4l2-ctl --list-formats-ext lists them).
WIDTH, HEIGHT, FPS = 5104, 3828, 10
# The glass shows each frame decoded at 1/4 by libjpeg's DCT scaling (1276 x 957): measured on a 2017 dual-core
# laptop i5, 40 ms a frame and 41 % of one core at 10 frames a second, against 68 ms and 69 % at 1/2.
VIEW_SCALE = 4


# MARK: - Language

# The window's words, in European Portuguese and in English, as Copista for Mac says them where it has the same thing
# to say (its Localizable.xcstrings): the shutter, Auto and its states. Printed labels are written upper case on
# screen, by printed().
TEXT = {
    "pt": {
        "book": "Livro",
        "book_name": "Nome do livro",
        "photographs": "Fotografias",
        "take_picture": "Fotografar",
        "take_picture_key": "Fotografar (Espaço)",
        "auto_help": "Fotografar sozinho quando a página está parada",
        "idle": "Vira a página",
        "moving": "A mexer…",
        "settling": "Não mexas",
        "waiting": "À espera do livro",
        "waiting_help": ("O Auto continua ligado: fotografa quando pousares um livro ou uma folha no tapete e "
                         "não mexeres"),
        "no_scanner": "Sem scanner: liga o scanner",
        "opening": "A abrir o scanner",
        "no_v4l2src": "Falta o v4l2src do GStreamer",
        "not_saved": "Não gravou: {reason}",
        "scanning": "A digitalizar",
        "app_scanning": "Copista mini a digitalizar",
    },
    "en": {
        "book": "Book",
        "book_name": "Name of the book",
        "photographs": "Photographs",
        "take_picture": "Take a picture",
        "take_picture_key": "Take a picture (Space)",
        "auto_help": "Take the picture by itself when the page is still",
        "idle": "Turn the page",
        "moving": "Moving…",
        "settling": "Hold still",
        "waiting": "Waiting for the book",
        "waiting_help": "Auto is on: it takes a picture when a book or a page lies still on the mat",
        "no_scanner": "No scanner: connect the scanner",
        "opening": "Opening the scanner",
        "no_v4l2src": "GStreamer's v4l2src is missing",
        "not_saved": "Not saved: {reason}",
        "scanning": "Scanning",
        "app_scanning": "Copista mini is scanning",
    },
}
language = "en"  # set by main(): --lang, else the system's


def system_language(env=os.environ):
    """European Portuguese when the system's language for messages is Portuguese (pt, pt_PT, pt_BR...), else English.
    As gettext reads it: LANGUAGE (its first entry) unless the locale is C or POSIX, then LC_ALL, LC_MESSAGES, LANG."""
    locale = next((env[k] for k in ("LC_ALL", "LC_MESSAGES", "LANG") if env.get(k)), "")
    first = env.get("LANGUAGE", "").split(":")[0]
    if first and locale.split(".")[0] not in ("C", "POSIX"):
        locale = first
    return "pt" if locale.lower().startswith("pt") else "en"


def tr(key, **values):
    return TEXT[language][key].format(**values)


# MARK: - Books


def folder_name(book):
    """The book's name as a folder name: slashes become dashes, no leading dot."""
    return re.sub(r"[/\x00]", "-", book.strip()).lstrip(".").strip()


def photo_numbers(folder):
    if not folder.is_dir():
        return []
    return [int(m.group(1)) for p in folder.iterdir() if (m := re.fullmatch(r"(\d{4,})\.jpg", p.name))]


def save_photo(data, book):
    """Writes the frame's JPEG bytes, untouched, as the next number in the book's folder. Never overwrites."""
    folder = BASE / folder_name(book)
    folder.mkdir(parents=True, exist_ok=True)
    n = max(photo_numbers(folder), default=0) + 1
    while True:
        path = folder / f"{n:04d}.jpg"
        try:
            f = open(path, "xb")  # "x" fails if the name is taken: nothing is overwritten (on any filesystem)
        except FileExistsError:
            n += 1
            continue
        try:
            with f:
                f.write(data)
        except OSError:
            path.unlink(missing_ok=True)  # a half-written photograph is not a photograph
            raise
        return path


# MARK: - The scanner


def find_scanner(device=None):
    """The scanner's video capture node: `device` if one was given (--device), else the first USB camera's.

    A camera that is not on USB (a MacBook's built-in camera is on PCI) is never chosen, and a USB camera on a port
    the system reports as fixed (most often a laptop's built-in camera) only if there is no other. UVC cameras number
    their capture node 0 and their metadata node 1.
    """
    if device:
        return device if Path(device).exists() else None

    def number(d):
        digits = d.name[len("video"):]
        return int(digits) if digits.isdigit() else 0

    found = []
    for d in sorted(Path("/sys/class/video4linux").glob("video*"), key=number):
        try:
            if (d / "index").read_text().strip() != "0":
                continue
            interface = (d / "device").resolve()
            if not any(part.startswith("usb") for part in interface.parts):  # .../usb1/1-2/1-2:1.0
                continue
            removable = interface.parent / "removable"
            fixed = removable.exists() and removable.read_text().strip() == "fixed"
            found.append((fixed, number(d), "/dev/" + d.name))
        except OSError:
            pass
    return min(found)[2] if found else None


class Scanner:
    """The scanner's MJPEG stream at full resolution, through GStreamer, not decoded by it: each frame arrives as
    its JPEG bytes (the photograph, if chosen), and is decoded here at 1/4 for the glass and for Auto."""

    def __init__(self, on_frame, on_status, device=None):
        self.device = device  # from --device; None: find_scanner() looks for it
        self.on_frame = on_frame  # (jpeg bytes, rgb array, time), on the streaming thread
        self.on_status = on_status  # (text or None), on the main thread
        self.pipeline = None
        self.retry = None

    def start(self):
        self.retry = None
        device = find_scanner(self.device)
        if device is None:
            self.on_status(tr("no_scanner"))
            self.retry = GLib.timeout_add_seconds(2, self.start)
            return False
        self.on_status(tr("opening"))
        try:
            self.pipeline = Gst.parse_launch(
                f"v4l2src device=\"{device}\" ! image/jpeg,width={WIDTH},height={HEIGHT},framerate={FPS}/1 ! "
                "appsink name=sink emit-signals=true max-buffers=1 drop=true sync=false")
        except GLib.Error as e:  # GStreamer's Video4Linux plugin is missing
            print(f"scanner: {e.message}", file=sys.stderr, flush=True)
            self.on_status(tr("no_v4l2src"))
            return False
        self.pipeline.get_by_name("sink").connect("new-sample", self._sample)
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", self._error)
        bus.connect("message::eos", self._error)
        self.pipeline.set_state(Gst.State.PLAYING)
        return False

    def stop(self):
        if self.retry:
            GLib.source_remove(self.retry)
            self.retry = None
        if self.pipeline:
            self.pipeline.get_bus().remove_signal_watch()
            self.pipeline.set_state(Gst.State.NULL)
            self.pipeline = None

    def _error(self, _bus, message):
        text = message.parse_error()[0].message if message.type == Gst.MessageType.ERROR else "end of stream"
        print(f"scanner: {text}", file=sys.stderr, flush=True)
        self.stop()
        self.on_status(tr("no_scanner"))
        self.retry = GLib.timeout_add_seconds(2, self.start)

    def _sample(self, sink):
        smp = sink.emit("pull-sample")
        buf = smp.get_buffer()
        data = buf.extract_dup(0, buf.get_size())
        t = time.monotonic()
        try:
            im = Image.open(io.BytesIO(data))
            im.draft("RGB", (WIDTH // VIEW_SCALE, HEIGHT // VIEW_SCALE))
            rgb = np.asarray(im.convert("RGB"))
        except Exception as e:  # a damaged frame from the USB: skip it
            print(f"frame skipped: {e}", file=sys.stderr, flush=True)
            return Gst.FlowReturn.OK
        self.on_frame(data, rgb, t)
        return Gst.FlowReturn.OK


# MARK: - The design system, in GTK CSS

# Copista/DesignSystem: Palette (light and dark), Tokens (spaces 4/8/12/20, corners 4/8, alphas, lines 0.5/1),
# Typography (body 13, printed labels 10 monospaced semibold upper case, letter-spacing 1.2), Controls (the light
# key), and the shutter (Copista/Views/CaptureView.swift). Points are pixels. The panel is laid out like a Braun
# instrument: labels printed on it, one orange light (#E37355) for what acts, keys that stay down when on.
CSS = """
window.copista {
  --panel: #F5F1ED; --plate: #E6E3DF; --face: #F5F1ED; --ring: #D5D3C9; --dim: #B7B5AB; --highlight: #FFFFFF;
  --ink: #2E2C24; --ink-secondary: #85837A; --ink-muted: #9E9C92; --light-text: #A8452F;
  background: var(--panel);
  color: var(--ink);
  font-family: "Adwaita Sans", sans-serif;
  font-size: 13px;
}
window.copista.dark {
  --panel: #262520; --plate: #2B2A25; --face: #2F2E29; --ring: #45433C; --dim: #5E5C55; --highlight: #3A3934;
  --ink: #ECE9DF; --ink-secondary: #A9A69B; --ink-muted: #8A877D; --light-text: #E37355;
}

/* The glass: the well the picture is shown in, and nothing else on it. */
.well { background: #0C0B0A; border-radius: 4px; }
.flash { background: alpha(#F2F0E8, 0.3); }

/* Printed labels: the function written on the panel, dim at rest, lit when it has a state. */
.printed {
  font-family: "Adwaita Mono", monospace;
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 1.2px;
  color: var(--ink-muted);
}
.printed.lit { color: var(--ink); }
.printed.glass { color: #B7B5AB; }

/* The plate of the instrument, a little darker than the panel, with its soft shadow. */
.plate {
  background: var(--plate);
  border-radius: 8px;
  box-shadow: 0 1px 4px alpha(black, 0.08);
  padding: 8px 20px;
}

/* A field: a face on the plate, edged with the ring. */
entry.field {
  min-height: 26px;
  padding: 0 8px;
  background: var(--face);
  color: var(--ink);
  border: 0.5px solid var(--ring);
  border-radius: 4px;
  box-shadow: none;
  outline: none;
  font-size: 13px;
  caret-color: var(--ink);
}
entry.field:focus-within { border-color: #E37355; box-shadow: 0 0 0 2px alpha(#E37355, 0.3); }
entry.field text placeholder { color: var(--ink-muted); }
entry.field text selection { background: alpha(#E37355, 0.3); color: var(--ink); }

/* The count: read at a glance, proportional figures. */
.count {
  font-size: 20px;
  font-weight: 500;
  font-feature-settings: "tnum" 0, "pnum" 1;
  color: var(--ink);
}

/* The shutter: a flat orange disc, one column wide, its rim faintly shaded. */
button.shutter {
  min-width: 60px; min-height: 60px; padding: 0;
  border-radius: 9999px; border: none;
  background: #E37355;
  box-shadow: inset 0 2px 3px alpha(black, 0.15), inset 0 -2px 3px alpha(white, 0.15), 0 1px 4px alpha(black, 0.08);
  transition: transform 70ms ease-out;
}
button.shutter:hover { background: #E37355; }
button.shutter:active { transform: scale(0.97); }
button.shutter:disabled { opacity: 0.45; }
.ready { min-width: 6px; min-height: 6px; border-radius: 9999px; background: #E37355; }
.ready.off { background: alpha(#9E9C92, 0.3); }

/* A key that stays down when on, like a radio's: the function printed on it and a small light that comes on with it. */
button.key {
  min-height: 26px; min-width: 60px; padding: 0;
  border-radius: 4px;
  border: 0.5px solid var(--ring);
  background-image: linear-gradient(to bottom, alpha(var(--highlight), 0.9), var(--face));
  box-shadow: 0 1.5px 3px alpha(black, 0.18);
  color: var(--ink-secondary);
}
button.key:checked {
  background-image: linear-gradient(to bottom, var(--face), alpha(var(--ring), 0.9));
  box-shadow: 0 0.5px 1px alpha(black, 0.1);
  color: var(--ink);
  transform: translateY(0.5px);
}
button.key label {
  font-family: "Adwaita Mono", monospace;
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.6px;
}
.keylight { min-width: 5px; min-height: 5px; border-radius: 9999px; background: alpha(var(--dim), 0.6); }
button.key:checked .keylight { background: #E37355; box-shadow: 0 0 2.5px alpha(#E37355, 0.6); }
"""

COLUMN, GUTTER, MARGIN = 60, 20, 20
PLATE_PADDING = 20  # .plate's horizontal padding, in the CSS


def span(n):
    """The width of n columns and the gutters between them: 60, 140, 220, 300."""
    return n * COLUMN + (n - 1) * GUTTER


def printed(text, lit=False, glass=False):
    label = Gtk.Label(label=text.upper(), xalign=0)
    label.add_css_class("printed")
    if lit:
        label.add_css_class("lit")
    if glass:
        label.add_css_class("glass")
    return label


# MARK: - The window


class Station(Gtk.ApplicationWindow):
    """Across the plate, nine columns centred on the shutter (C5): the book (C1-C4), the shutter (C5), the count
    (C6-C7) and Auto (C8, its state printed over C8-C9)."""

    def __init__(self, app, book, device=None):
        super().__init__(application=app, title="Copista mini")
        self.add_css_class("copista")
        self.set_default_size(1188, 840)  # an A4 sheet lying down (297 x 210 mm), at 4 points a millimetre
        self.set_size_request(span(9) + 2 * MARGIN + 2 * PLATE_PADDING, 480)  # the nine columns, the window's margins
        # and the plate's padding

        self.lock = threading.Lock()
        self.book = ""
        self.auto = AutoCapture()
        self.auto_on = False
        self.shot_wanted = False
        self.live = False
        self.view = None  # the newest frame for the glass, waiting for the main thread
        self.view_queued = False
        self.auto_state = "idle"
        # Whether the mat was empty when last measured, and when: as Copista for Mac's FrameHub, twice a second, but
        # only while Auto is on, the only thing here that uses it.
        self.empty_mat = False
        self.empty_mat_time = -math.inf

        # The glass.
        self.picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.FILL)
        self.flash = Gtk.Box(visible=False)
        self.flash.add_css_class("flash")
        sheet = Gtk.Overlay(child=self.picture)
        sheet.add_overlay(self.flash)
        frame = Gtk.AspectFrame(ratio=WIDTH / HEIGHT, obey_child=False, child=sheet, hexpand=True, vexpand=True)
        self.message = printed("", glass=True)
        self.message.set_halign(Gtk.Align.CENTER)
        self.message.set_valign(Gtk.Align.CENTER)
        well = Gtk.Overlay(child=frame, vexpand=True, hexpand=True, overflow=Gtk.Overflow.HIDDEN)
        well.add_css_class("well")
        well.add_overlay(self.message)
        click = Gtk.GestureClick()
        click.connect("pressed", lambda *a: self.leave_field())
        well.add_controller(click)

        # C1-C4: the book.
        self.entry = Gtk.Entry(placeholder_text=tr("book_name"), width_request=span(4))
        self.entry.add_css_class("field")
        self.entry.connect("changed", self._book_changed)
        self.entry.connect("activate", lambda *a: self.leave_field())
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._entry_key)
        self.entry.add_controller(keys)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda *a: self._remember())
        self.entry.add_controller(focus)
        book_column = self._column(printed(tr("book")), self.entry, span(4))

        # C5: the shutter (also the Space bar).
        self.shutter = Gtk.Button(focusable=False, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER,
                                  tooltip_text=tr("take_picture_key"))
        self.shutter.add_css_class("shutter")
        self.shutter.update_property([Gtk.AccessibleProperty.LABEL], [tr("take_picture")])
        self.shutter.set_size_request(COLUMN, COLUMN)
        self.shutter.connect("clicked", lambda *a: self.take_picture())

        # C6-C7: the count of photographs in the book's folder.
        self.count_label = printed(tr("photographs"))
        self.count = Gtk.Label(label="0", xalign=0, valign=Gtk.Align.CENTER, height_request=26)
        self.count.add_css_class("count")
        count_column = self._column(self.count_label, self.count, span(2))

        # C8: Auto, its state printed above it over C8-C9.
        light = Gtk.Box(valign=Gtk.Align.CENTER)
        light.add_css_class("keylight")
        key_face = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        key_face.append(light)
        key_face.append(Gtk.Label(label="AUTO"))
        self.auto_key = Gtk.ToggleButton(child=key_face, focusable=False, halign=Gtk.Align.START,
                                         tooltip_text=tr("auto_help"))
        self.auto_key.add_css_class("key")
        self.auto_key.set_size_request(COLUMN, 26)
        self.auto_key.connect("toggled", self._auto_toggled)
        self.auto_label = printed("")
        auto_column = self._column(self.auto_label, self.auto_key, span(2))

        bar = Gtk.Box(spacing=GUTTER, halign=Gtk.Align.CENTER)
        for widget in (book_column, self.shutter, count_column, auto_column):
            bar.append(widget)
        bar.set_size_request(-1, COLUMN)
        plate = Gtk.Box(margin_top=GUTTER - 8)
        plate.add_css_class("plate")
        bar.set_hexpand(True)
        plate.append(bar)
        # The ready light: above the shutter, sitting on the plate's edge.
        self.ready = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.START, margin_top=GUTTER - 8 - 6)
        self.ready.add_css_class("ready")
        self.ready.set_size_request(6, 6)
        bottom = Gtk.Overlay(child=plate)
        bottom.add_overlay(self.ready)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=MARGIN, margin_bottom=MARGIN,
                       margin_start=MARGIN, margin_end=MARGIN)
        root.append(well)
        root.append(bottom)
        self.set_child(root)

        window_keys = Gtk.EventControllerKey()
        window_keys.connect("key-pressed", self._window_key)
        self.add_controller(window_keys)

        self.scanner = Scanner(self._frame, self._status, device)
        self.connect("close-request", self._closing)

        self.entry.set_text(book)
        self._update_ready()

    @staticmethod
    def _column(label, control, width):
        """A printed label over its control: the label on the plate's top line, the control centred on the shutter."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.START, margin_top=1)
        label.set_size_request(width, 12)
        label.set_valign(Gtk.Align.END)
        box.append(label)
        box.append(control)
        box.set_size_request(width, -1)
        return box

    # MARK: Book

    def _book_changed(self, entry):
        with self.lock:
            self.book = folder_name(entry.get_text())
        self._update_count()
        self._update_ready()

    def leave_field(self):
        """Out of the book's field (Enter, Esc, a click on the glass): Space is the shutter again."""
        self.entry.select_region(0, 0)
        self.set_focus(None)
        self._remember()

    def _update_count(self):
        n = len(photo_numbers(BASE / self.book)) if self.book else 0
        self.count.set_label(str(n))

    def _remember(self):
        if self.book:
            try:
                STATE.parent.mkdir(parents=True, exist_ok=True)
                STATE.write_text(self.entry.get_text().strip())
            except OSError:
                pass

    def _entry_key(self, _controller, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self.leave_field()
            return True
        return False

    def _window_key(self, _controller, keyval, _code, _state):
        if keyval == Gdk.KEY_space and not self.entry.has_focus():
            self.take_picture()
            return True
        return False

    # MARK: Pictures

    def _update_ready(self):
        ready = bool(self.book) and self.live
        self.shutter.set_sensitive(ready)
        if ready:
            self.ready.remove_css_class("off")
        else:
            self.ready.add_css_class("off")

    def take_picture(self):
        if not self.book or not self.live:
            if not self.book:
                self.entry.grab_focus()
            return
        with self.lock:
            self.shot_wanted = True  # the next frame is the photograph

    def _auto_toggled(self, key):
        with self.lock:
            self.auto_on = key.get_active()
            if self.auto_on:
                self.auto.arm()
                self.empty_mat_time = -math.inf  # measured again on the next frame
        self._show_auto_state("idle" if self.auto_on else None)

    def _show_auto_state(self, state):
        self.auto_state = state
        self.auto_label.set_label(tr(state).upper() if state else "")
        self.auto_label.set_tooltip_text(tr("waiting_help") if state == "waiting" else None)
        if state in ("moving", "settling"):
            self.auto_label.add_css_class("lit")
        else:
            self.auto_label.remove_css_class("lit")

    def _frame(self, data, rgb, t):
        """On the streaming thread: Auto, the photograph, and the newest frame for the glass."""
        frame = sample(rgb, VIEW_SCALE)
        reason = None
        # The empty mat, twice a second, outside the lock (it takes some tens of milliseconds).
        fresh = None
        if self.auto_on and self.book and t - self.empty_mat_time >= 0.5:
            self.empty_mat_time = t
            fresh = shows_empty_mat(frame)
        with self.lock:
            book = self.book
            state = None
            if fresh is not None:
                self.empty_mat = fresh
            if self.auto_on and book:  # without a book's name nothing can be saved, so Auto waits for one
                # Just before a picture the mat is measured on that very frame (unless it just was): the last
                # measurement may be from before the book was laid down or lifted away.
                state, capture = self.auto.ingest(
                    frame, t, empty_mat=self.empty_mat,
                    empty_mat_now=lambda: fresh if fresh is not None else shows_empty_mat(frame))
                if capture:
                    reason = "auto"
            else:
                self.auto.observe(frame)
            if self.shot_wanted:
                self.shot_wanted = False
                reason = "manual"
            if reason and not book:
                reason = None
            if reason == "manual":
                self.auto.note_captured(t)
            self.view = rgb
            queue = not self.view_queued
            self.view_queued = True
        if reason:
            try:
                path = save_photo(data, book)
                log(f"photo: {path} ({reason})")
                GLib.idle_add(self._taken, path)
            except OSError as e:
                print(f"photo not saved: {e}", file=sys.stderr, flush=True)
                GLib.idle_add(self._status_once, tr("not_saved", reason=e.strerror))
        if state is not None:
            GLib.idle_add(self._auto_state_main, state)
        if queue:
            GLib.idle_add(self._show_view)

    def _auto_state_main(self, state):
        if self.auto_on and state != self.auto_state:
            log(f"auto: {state}")
            self._show_auto_state(state)
        return False

    def _show_view(self):
        with self.lock:
            rgb, self.view, self.view_queued = self.view, None, False
        if rgb is not None:
            h, w, _ = rgb.shape
            texture = Gdk.MemoryTexture.new(w, h, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(rgb.tobytes()), w * 3)
            self.picture.set_paintable(texture)
            if not self.live:
                self.live = True
                self.message.set_label("")
                self._update_ready()
        return False

    def _taken(self, path):
        """The glass flashes, the tock sounds, the count ticks and lights up for a moment."""
        self.flash.set_visible(True)
        GLib.timeout_add(180, lambda: self.flash.set_visible(False))
        if SOUND.exists():
            try:
                subprocess.Popen(["pw-play", str(SOUND)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
            except OSError:
                pass
        if path.parent.name == self.book:
            self._update_count()
        self.count_label.add_css_class("lit")
        GLib.timeout_add(600, lambda: self.count_label.remove_css_class("lit"))
        self._remember()
        return False

    def _status(self, text):
        if text:
            self.live = False
            self.picture.set_paintable(None)
            self.message.set_label(text.upper())
            self._update_ready()

    def _status_once(self, text):
        self.message.set_label(text.upper())
        GLib.timeout_add_seconds(4, lambda: self.message.set_label(""))
        return False

    def _closing(self, *_):
        self.scanner.stop()
        self._remember()
        return False


SAVER = ("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver")


def screensaver_inhibit():
    """Asks the session's screensaver (on Omarchy, its shell) not to start nor lock; returns the cookie, or None."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        reply = bus.call_sync(*SAVER, "Inhibit", GLib.Variant("(ss)", ("Copista mini", tr("scanning"))),
                              GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 2000, None)
        return reply.unpack()[0]
    except GLib.Error as e:
        log(f"screensaver inhibit refused: {e.message}")
        return None


def screensaver_uninhibit(cookie):
    if cookie is None:
        return
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(*SAVER, "UnInhibit", GLib.Variant("(u)", (cookie,)), None, Gio.DBusCallFlags.NONE, 2000, None)
    except GLib.Error:
        pass


def on_signal(sig, action, repeat=True):
    """Runs `action` on the main loop when the process gets `sig`."""
    try:
        gi.require_version("GLibUnix", "2.0")
        from gi.repository import GLibUnix
        add = GLibUnix.signal_add
    except (ImportError, ValueError):
        add = GLib.unix_signal_add
    add(GLib.PRIORITY_DEFAULT, sig, lambda: (action(), repeat)[1])


def snapshot(window, path):
    """For checking the design without the screen (COPISTA_MINI_SNAPSHOT=file.png, then SIGHUP): the window as GTK
    draws it, at twice its size, as on a HiDPI screen."""
    paintable = Gtk.WidgetPaintable(widget=window)
    w, h = window.get_width(), window.get_height()
    shot = Gtk.Snapshot()
    shot.scale(2, 2)
    paintable.snapshot(shot, w, h)
    node = shot.to_node()
    if node is None:
        return
    texture = window.get_native().get_renderer().render_texture(node, None)
    texture.save_to_png(path)
    print(f"snapshot: {path} {texture.get_width()}x{texture.get_height()}", flush=True)


class App(Gtk.Application):
    def __init__(self, book, device=None):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.book = book
        self.device = device
        self.window = None

    def do_activate(self):
        if self.window:
            self.window.present()
            return
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window = Station(self, self.book, self.device)
        self._follow_scheme()
        self.window.present()
        # While the station is open the screen must not go to the screensaver or lock: with Auto, nobody touches
        # the keyboard. Released when the window closes (and by the system if the app dies).
        # Two ways, because each covers what the other does not: GTK's (the Wayland protocol, honoured by Hyprland
        # only while the window is on screen) and org.freedesktop.ScreenSaver, which Omarchy's shell serves and
        # honours whatever is on screen (it drops the inhibit by itself if this process dies).
        cookie = self.inhibit(self.window, Gtk.ApplicationInhibitFlags.IDLE, tr("app_scanning"))
        saver = screensaver_inhibit()
        log(f"idle inhibit: gtk {'on' if cookie else 'refused'}, screensaver {'on' if saver else 'refused'}")

        def release(*_):
            if cookie:
                self.uninhibit(cookie)
            screensaver_uninhibit(saver)
            return False

        self.window.connect("close-request", release)
        if self.book:
            GLib.idle_add(lambda: self.window.leave_field())
        else:
            self.window.entry.grab_focus()
        GLib.idle_add(self.window.scanner.start)
        on_signal(signal.SIGUSR1, self.window.take_picture)
        on_signal(signal.SIGUSR2, lambda: self.window.auto_key.set_active(not self.window.auto_key.get_active()))
        if os.environ.get("COPISTA_MINI_SNAPSHOT"):
            on_signal(signal.SIGHUP, lambda: snapshot(self.window, os.environ["COPISTA_MINI_SNAPSHOT"]))
        for sig in (signal.SIGTERM, signal.SIGINT):
            on_signal(sig, self.window.close, repeat=False)

    def _follow_scheme(self):
        """Light or dark, as the system prefers (COPISTA_MINI_SCHEME=light|dark forces one, for checking)."""
        forced = os.environ.get("COPISTA_MINI_SCHEME")
        settings = Gtk.Settings.get_default()
        gnome = None
        try:
            source = Gio.SettingsSchemaSource.get_default()
            if source and source.lookup("org.gnome.desktop.interface", True):
                gnome = Gio.Settings.new("org.gnome.desktop.interface")
        except GLib.Error:
            gnome = None

        def apply(*_):
            if forced in ("light", "dark"):
                dark = forced == "dark"
            else:
                dark = False
                try:
                    dark = settings.props.gtk_interface_color_scheme == Gtk.InterfaceColorScheme.DARK
                except (AttributeError, TypeError):
                    pass
                if gnome is not None and "color-scheme" in gnome.props.settings_schema.list_keys():
                    dark = dark or gnome.get_string("color-scheme") == "prefer-dark"
            (self.window.add_css_class if dark else self.window.remove_css_class)("dark")

        apply()
        try:
            settings.connect("notify::gtk-interface-color-scheme", apply)
        except TypeError:
            pass
        if gnome is not None:
            gnome.connect("changed::color-scheme", apply)
            self._gnome = gnome  # keep it alive


def main():
    parser = argparse.ArgumentParser(prog="copista_mini.py", description="Copista mini: a book scanning station.")
    parser.add_argument("--book", "--livro", metavar="NAME", help="the book's name (default: the last one used)")
    parser.add_argument("--device", metavar="/dev/videoN",
                        help="the scanner's video device (default: the first USB camera)")
    parser.add_argument("--lang", choices=("pt", "en"),
                        help="the window's language: pt (European Portuguese) or en (default: the system's)")
    parser.add_argument("--version", action="version", version=f"Copista mini {VERSION}")
    args = parser.parse_args()
    global language
    language = args.lang or system_language()
    book = args.book
    if book is None:
        book = STATE.read_text().strip() if STATE.exists() else ""
    Gst.init(None)
    return App(book, args.device).run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())
