# Copista mini

Copista mini is a small scanning station for Linux: one window that shows the live picture from an overhead book
scanner and takes the photographs, by hand or by itself. It only photographs; the processing (splitting the pages,
flattening them, exporting) is the job of [Copista for Mac](https://github.com/joseruimemory/Copista). It lets an old
laptop sit by the scanner and photograph covers and pages in bulk, without tying up a Mac. Copista mini has a
repository of its own, Copista-mini, apart from Copista for Mac's.

**Status: version 0.0.1, a first version.** It has been tested on one laptop (Omarchy, an Arch Linux with Hyprland)
with one book scanner. Auto has been proven on simulated sequences (the tests below) and tried on the scanner with
one book and with the empty mat, not yet on a run of real books. Expect rough edges.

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
- **Files**: one folder per book, `~/Copista/<book>/0001.jpg`, `0002.jpg`, … (in the folder's name, slashes become
  dashes and leading dots are dropped), each the scanner's own JPEG at full
  resolution, written untouched (no decoding, no recompression). Numbering continues after the highest number in
  the folder, and a file is never overwritten. The count of photographs in the book's folder is shown beside the
  shutter.
- **The screen stays awake** while the window is open: with Auto on nobody touches the keyboard, and the session
  must not lock or blank in the middle of a book.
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
- The live view decodes each frame at a quarter of its size: on a 2017 dual-core laptop it takes about half a core.
  With Auto on, the test for the empty mat runs twice a second, about 20 to 30 ms each time on that laptop.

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
glass, and Space is the shutter again. The book's name is remembered for the next time. Where the photographs go
is set in one place, `BASE` at the top of `copista_mini.py`. Only one window opens: launching the app again brings
it to the front, and the new options are ignored.

## The photographs and Copista for Mac

Copista mini makes the same untouched photographs that Copista for Mac keeps in a book's `originals` folder. To
process them, bring the book's folder to the Mac and give the photographs to Copista for Mac, for example with its
command-line tool:

```sh
copista-cli process ~/Copista/my-book/*.jpg --book ~/Pictures/Copista/my-book
```

## For testing and scripting

- Once the window is open, `SIGUSR1` takes a picture and `SIGUSR2` switches Auto, as the shutter and the Auto key
  do: `pkill -USR1 -f 'python3? .*copista_mini\.py'`. (Before the window opens, either signal ends the app.)
- `COPISTA_MINI_SCHEME=light` or `dark` forces one of the two.
- `COPISTA_MINI_SNAPSHOT=file.png`, then `SIGHUP`, saves the window as GTK draws it, at twice its size.

Auto lives in `autocapture.py` and the test for the empty mat in `emptymat.py`, which need only NumPy. They have
their own test, with synthetic pages, hands, covers, changes of light and the empty mat, and Copista for Mac's own
pictures for its test of the empty mat; it needs NumPy and Pillow, and no scanner or screen:

```sh
python3 test_auto.py              # a synthetic open book on a dark mat
python3 test_auto.py FOLDER       # three consecutive real frames, 0001.jpg to 0003.jpg, with a book in place
```

It prints each case and ends with «24 of 24 as expected»; the exit status is 0 when all pass.

## Files

- `copista_mini.py`: the app.
- `autocapture.py`: Auto, when to take a picture.
- `emptymat.py`: whether the mat is empty, Copista for Mac's test.
- `test_auto.py`: the test of Auto and of the empty mat.
- `install.sh`, `copista-mini.desktop`, `copista-mini.svg`: the install for one user, the menu entry, the icon.
- `shutter.wav`: the shutter sound, the same as Copista for Mac's.

## Licence

MIT: see [LICENSE](LICENSE).
