# Copista mini

Copista mini is a small scanning station for Linux: one window that shows the live picture from an overhead book
scanner and takes the photographs, by hand or by itself. It straightens covers and loose sheets along their outline,
as [Copista for Mac](https://github.com/joseruimemory/Copista) does, and keeps each book as Copista for Mac keeps it;
the rest of the processing (splitting the pages of an open book, flattening them, the light, exporting) is the Mac's
job. It lets an old laptop sit by the scanner and photograph covers and pages in bulk, without tying up a Mac. Copista
mini has a repository of its own, Copista-mini, apart from Copista for Mac's.

**Status: version 0.0.3, an early version.** New in 0.0.3: an open book held flat by glass weights on its page edges keeps its top and bottom (the book's own rows above or below the weights were taken for a ruler, and the page numbers and first lines were cut off), and the screen is kept awake only while scanning: with Auto on, or for 10 minutes after the last photograph or shutter press. Since 0.0.2 it outlines and straightens covers and loose sheets lying at an angle, also in the light of a desk lamp. It has been tested on one laptop (Omarchy, an Arch Linux with Hyprland)
with one book scanner. Auto has so far been proven only on simulated sequences (the tests below), not yet on a
run of real books; the outline and the straightened page, on photographs and on recorded frames of that scanner, not
yet live on it. Expect rough edges.

*Leia em português: [LEIA-ME.md](LEIA-ME.md).*

*Screenshot: to come.*

## What it does

- **Live view** of the scanner's glass, from the scanner's own full-resolution stream.
- **The shutter**, or the Space bar: the next frame is the photograph. A flash on the glass and a short «tock» say
  it was taken.
- **Auto**: after something has moved (a page turned, a cover laid down) and the scene has stayed still for a
  moment (0.8 s), one picture is taken. A hand passing over the same page does not take it again, a change of light
  alone is not movement, and with the book lifted away nothing is photographed until the next one is laid down; a
  plain cover filling most of the picture is a book, and is photographed. Switching Auto on with a book already in
  place photographs it once. Auto waits until the book has a name. The states, the logic and the thresholds are
  those of Copista for Mac's automatic capture, in its default mode, and so is the test for the empty mat: nothing on
  the mat stands out with a sharp, box-shaped outline (the lamp's light on the mat and round glass weights have none).
- **The outline** of the paper, drawn on the glass as it lies, tilted or straight, in the one orange line: what
  the page will be cut along. It is found again twice a second, and stays where it is while the new one is within
  0.8 % of it, as on the Mac, so that it moves when the paper moves and not with the noise of the camera.
- **The page**: each photograph of a cover or a loose sheet is straightened along that outline, found again on the
  photograph itself, and the slivers of mat left at its edges are taken off. Where no book is found in the picture,
  the page is the photograph whole, and the glass says so (the empty mat photographed by Auto gives no page), as on
  the Mac. An open book comes out as one page, both
  leaves on it: it is not split at the fold nor flattened, and the light of the page is not levelled; for those,
  Copista for Mac makes the pages again from the photograph («Make Again»).
- **Files**: one folder per book, as Copista for Mac keeps it: `~/Copista/<book>/originals/c0001.jpg`, `c0002.jpg`, …
  each the scanner's own JPEG at full resolution, written untouched (no decoding, no recompression);
  `pages/c0001.jpg`, … the straightened pages; and `book.json`, which says for each photograph where the paper was
  found. The folder is named after the book as Copista for Mac names it (lower case, no accents, hyphens between the
  words: «A Horta Familiar» is `a-horta-familiar`), a number is never used twice, and a file is never overwritten.
  The count of photographs in the book is shown beside the shutter. (Photographs taken with version 0.0.1, which
  kept them as `<book>/0001.jpg`, stay where they are, and are not counted.)
- **The screen stays awake while a book is being scanned**: with Auto on nobody touches the keyboard, and the
  session must not lock or blank in the middle of a book. It is held awake while Auto is on and for 10 minutes after
  the last photograph, shutter press or Auto switched on (`awake.py`); then the session's own screensaver and lock
  run as configured, and the next photograph, press or Auto holds it again.
- Light and dark, following the system. The design is Copista for Mac's.

The window is in English, or in European Portuguese when the system's language is Portuguese (`--lang` chooses),
with Copista for Mac's words where it has the same thing to say. On the plate: BOOK, PHOTOGRAPHS and AUTO; over
Auto, its state: TURN THE PAGE, MOVING…, HOLD STILL, WAITING FOR THE BOOK. On the glass: NO SCANNER, OPENING THE
SCANNER, NOT SAVED, GSTREAMER'S V4L2SRC IS MISSING (its Video4Linux plugin).

## Requirements

- Linux with GTK 4.16 or later, GStreamer 1.x with the Video4Linux plugin (`v4l2src`), Python 3 with PyGObject,
  NumPy and Pillow. PipeWire's `pw-play` plays the shutter sound; without it the app is silent.
- An overhead scanner or document camera that Linux sees as a standard UVC (USB Video Class) camera, sending MJPG.
  It was tested with one book scanner at 5104 × 3828 MJPG, 10 frames a second; for another scanner, set its full
  resolution in `WIDTH, HEIGHT, FPS` at the top of `copista_mini.py` (`v4l2-ctl --list-formats-ext -d /dev/videoN`
  lists what a camera offers).
- The live view decodes each frame at a quarter of its size: on a 2017 dual-core laptop (an i5-7360U) it takes
  about half a core. What lies on the mat is looked at twice a second, for the outline and for Auto, as Copista for
  Mac looks. Measured on that laptop with the first port: about 45 ms each look with a book on it, three times that on
  the empty mat, and 0.8 to 0.9 s to make a page, on a thread of its own, while the live view goes on. (The present
  port takes about half of that on a Mac, and is to be measured on the laptop again.)

The packages:

| | Arch Linux (as tested) | Debian 13 | Fedora |
|---|---|---|---|
| Python, PyGObject | `python`, `python-gobject` | `python3-gi` | `python3-gobject` |
| GTK 4 | `gtk4` | `gir1.2-gtk-4.0` | `gtk4` |
| GStreamer | `gstreamer`, `gst-plugins-base`, `gst-plugins-good` | `gir1.2-gstreamer-1.0`, `gstreamer1.0-plugins-base`, `gstreamer1.0-plugins-good` | `gstreamer1`, `gstreamer1-plugins-base`, `gstreamer1-plugins-good` |
| NumPy, Pillow | `python-numpy`, `python-pillow` | `python3-numpy`, `python3-pil` | `python3-numpy`, `python3-pillow` |
| `pw-play` (optional) | `pipewire` | `pipewire-bin` | `pipewire-utils` |

Only the Arch Linux column has been installed and run; the Debian and Fedora names were checked against those
distributions' package lists.

On Arch Linux:

```sh
sudo pacman -S --needed python python-gobject gtk4 gstreamer gst-plugins-base gst-plugins-good python-numpy python-pillow
```

## Install and run

To try it, from the folder of this repository (Copista-mini):

```sh
python3 copista_mini.py
```

To install it for your user, with an entry in the applications menu:

```sh
./install.sh
```

It copies the app to `~/.local/share/copista-mini` and writes `~/.local/share/applications/copista-mini.desktop`,
from the template `copista-mini.desktop` (under `$XDG_DATA_HOME` instead of `~/.local/share` if that is set).
Nothing is installed system-wide; run it again to update. To remove it, delete those two, and
`~/.config/copista-mini`, where the last book's name is kept.

Options:

```
--book NAME          the book's name (default: the last one used; also --livro)
--device /dev/videoN the scanner's video device
--lang pt|en         the window's language (default: the system's)
--version            the version
```

**Which camera is the scanner.** Unless `--device` names one, Copista mini takes the first USB camera. A built-in
camera that is not on USB (a MacBook's) is never chosen, and a USB camera on a port the system reports as fixed
(most often a laptop's built-in camera) only if there is no other. If the scanner is not found it says so on the
glass and keeps looking, every 2 seconds, so it can be plugged in after the app is open. It says the same when the
scanner is there but cannot be opened (the device is busy, or it does not offer `WIDTH × HEIGHT` in MJPG); the
reason is printed in the terminal.

**Using it.** Type the book's name (the shutter stays off until there is one), then press Enter, Esc or click the
glass, and Space is the shutter again. The book's name is remembered for the next time. Where the books go is set in
one place, `BASE` at the top of `copista_mini.py`. Only one window opens: launching the app again brings it to the
front, and the new options are ignored. On closing, the window waits for the pages still being made.

## The books and Copista for Mac

A book made here is a book of Copista for Mac: bring its folder into Copista for Mac's library (or point the
library at it) and it is there, with its photographs and its pages. In `book.json` each photograph is a single page,
with the corners it was straightened along; the word for what made the page, `"vision"`, is the one Copista for Mac
itself writes for a straightened single page, and reads back as «straightened». Copista for Mac can make any page
again from its untouched photograph, its own way, with the light corrected: «Make Again» in the app, or

```sh
copista-cli reprocess ~/Copista/my-book
```

The other way round works too: type the name of a book made on the Mac, and the photographs are added to it, with
everything the Mac wrote kept as it was. Every change to `book.json` is made on the file as it is at that moment,
under the same lock Copista for Mac takes on the book's folder, and written whole.

**How the outline is found, and how it differs from the Mac's.** The same way: the paper is what the dark mat
surrounds, its box with a ruler, the lamp's light and things beside it taken off, its tilt from its two sides
(`emptymat.py`, a port of Copista for Mac's `PageLayoutDetector`, line by line; `outline.py` follows its
`FrameHub` for the live outline and its `CapturePipeline` for the page, step by step). On the same pixels the answer
is the Mac's: the same corners, to a hundredth of a pixel, and the same page. The live frame is decoded at a quarter
of its size and sampled where the Mac samples the full one (blocks of 15 × 15 pixels), and the outline is held within
the Mac's 0.8 %. Three things in it came with Copista for Mac 0.2.4, written for it first and ported here as they
are: a cover turned far from straight
is measured along its own sides (no row of its upright box is covered to three quarters, and a cover lying at 20°
passed for the empty mat); a tilted cover with the lamp's light joined to it is the paper found above that light
(whole rows only take the light off a cover lying straight); and glass weights standing on the page edges no longer
make the book's own rows above or below them pass for a ruler (an open book lost its page numbers and first line).
One step cannot be ported: where the Mac finds no paper that
way and the mat is not empty (a cover too dark for it, a booklet under 3 % of the picture) it asks Apple's Vision for
the document's corners and moves its sides onto the paper's edge. Here Vision's place is taken by the smallest box around
the largest region above the level that best splits the picture's greys in two, or, for a dark cover in the lamp's
light, by the book the test for the empty mat found, within its sharp sides; the sides are then moved onto the edge
as the Mac moves Vision's (`QuadRefiner`, ported).

## For testing and scripting

- Once the window is open, `SIGUSR1` takes a picture and `SIGUSR2` switches Auto, as the shutter and the Auto key
  do: `pkill -USR1 -f 'python3? .*copista_mini\.py'`. (Before the window opens, either signal ends the app.)
- `COPISTA_MINI_SCHEME=light` or `dark` forces one of the two.
- `COPISTA_MINI_SNAPSHOT=file.png`, then `SIGHUP`, saves the window as GTK draws it, at twice its size.

Auto lives in `autocapture.py` and the search for the paper in `emptymat.py`, which need only NumPy. They have
their own test, with synthetic pages, hands, covers, changes of light and the empty mat, and Copista for Mac's own
pictures for its test of the empty mat; it needs NumPy and Pillow, and no scanner or screen:

```sh
python3 test_auto.py              # a synthetic open book on a dark mat
python3 test_auto.py FOLDER       # three consecutive real frames, 0001.jpg to 0003.jpg, with a book in place
```

It prints each case and ends with «24 of 24 as expected»; the exit status is 0 when all pass.

The outline, the straightened page and the book on disk have theirs, without scanner or screen too:

```sh
python3 test_outline.py           # ends with «171 of 171 as expected»
python3 test_outline.py FOLDER    # also what FOLDER holds: Copista for Mac's answers on the grey pictures it analysed
                                  # (mac-*.json and their .pgm), real photographs with their answers (answers.json)
```

It builds the test pictures of Copista for Mac's own tests, pixel for pixel, and compares the corners found here
with the corners Copista for Mac cuts each one along (`test_outline_mac.json`, written on a Mac by
`python3 test_outline.py --mac /path/to/copista-cli`), within one pixel of the picture the search runs on; then the
page's size against the Mac's page, a known perspective undone, the edges cleaned, the live outline held steady
over the noise, and the book's folder and `book.json`, with a book written by the Mac changed without losing
anything. The tolerances and their reasons are at the top of the file.

## Files

- `copista_mini.py`: the app.
- `autocapture.py`: Auto, when to take a picture.
- `emptymat.py`: the search for the paper on the mat, and whether the mat is empty, Copista for Mac's.
- `outline.py`: the outline of the paper, live and on the photograph, and the page straightened along it.
- `book.py`: a book on disk as Copista for Mac keeps it.
- `pages.py`: from a photograph to its page in the book, off the live view's thread.
- `awake.py`: when the session is held awake (no screensaver, no lock), and when it is let go.
- `test_auto.py`: the test of Auto and of the empty mat.
- `test_awake.py`: the test of when the session is held awake, on a simulated clock (`python3 test_awake.py`).
- `test_outline.py`, `test_outline_mac.json`: the test of the outline, the page and the book, and Copista for
  Mac's answers for it.
- `install.sh`, `copista-mini.desktop`, `copista-mini.svg`: the install for one user, the menu entry, the icon.
- `shutter.wav`: the shutter sound, the same as Copista for Mac's.

## Licence

MIT: see [LICENSE](LICENSE).
