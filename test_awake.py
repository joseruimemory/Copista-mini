"""Offline test of when Copista mini holds the session awake (awake.py), on a simulated clock: no scanner, no screen,
no GTK, no D-Bus. Then, read from the source, that the station wires it where it must: the shutter, the photograph,
Auto, the timer, the window closing, and that install.sh installs it.

The rule: held while Auto is on, and for AWAKE_MINUTES after the last photograph, shutter press or Auto
switched on; let go after that, at most CHECK_SECONDS late; held again on the next photograph, press or Auto on. The
hold and the release always come in turn.

Usage: python3 test_awake.py    Exit status 0 when every case comes out as expected.
"""
import ast
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from awake import AWAKE_MINUTES, CHECK_SECONDS, KeepAwake  # noqa: E402

results = []


def check(ok, text):
    results.append(bool(ok))
    print(("OK  " if ok else "BAD ") + text)


class Session:
    """The session as the inhibits leave it, and the station's clock and its CHECK_SECONDS timer, simulated."""

    def __init__(self):
        self.now = 1000.0
        self.calls = []  # ("hold" | "release", time)
        self.keep = KeepAwake(lambda: self.calls.append(("hold", self.now)),
                              lambda: self.calls.append(("release", self.now)), clock=lambda: self.now)

    def wait(self, seconds):
        """Time passes; the station's timer looks every CHECK_SECONDS, as GLib.timeout_add_seconds would."""
        end = self.now + seconds
        while self.now + CHECK_SECONDS <= end:
            self.now += CHECK_SECONDS
            self.keep.check()
        self.now = end

    @property
    def held(self):
        return self.keep.held

    def in_turn(self):
        kinds = [k for k, _ in self.calls]
        return all(a != b for a, b in zip(kinds, kinds[1:])) and (not kinds or kinds[0] == "hold")


SPAN = AWAKE_MINUTES * 60

print(f"the session held awake while scanning (AWAKE_MINUTES = {AWAKE_MINUTES}, checked every {CHECK_SECONDS} s)")
check(AWAKE_MINUTES == 10, f"AWAKE_MINUTES is 10 ({AWAKE_MINUTES})")

s = Session()
check(not s.held and not s.calls, "the station just opened, nothing done: the session is not held")
s.wait(3600)
check(not s.held and not s.calls, "an hour open without a photograph: still not held, nothing asked")

s = Session()
s.keep.activity()  # a photograph by hand
check(s.held and s.calls == [("hold", 1000.0)], "a photograph by hand holds it at once")
s.wait(SPAN - 60)
check(s.held, f"{AWAKE_MINUTES - 1} minutes later: still held")
s.wait(60 + CHECK_SECONDS)
release_at = [t for k, t in s.calls if k == "release"]
check(not s.held and release_at and SPAN <= release_at[0] - 1000.0 <= SPAN + CHECK_SECONDS,
      f"let go {release_at[0] - 1000.0 if release_at else None:.0f} s after the photograph "
      f"(between {SPAN} and {SPAN + CHECK_SECONDS} s)")
s.keep.activity()
check(s.held and [k for k, _ in s.calls] == ["hold", "release", "hold"], "the next photograph holds it again")

s = Session()
for _ in range(6):  # a photograph every 4 minutes, by hand
    s.keep.activity()
    s.wait(4 * 60)
check(s.held and [k for k, _ in s.calls] == ["hold"], "photographs every 4 minutes: held all along, one hold")
s.wait(SPAN)
check(not s.held and [k for k, _ in s.calls] == ["hold", "release"],
      f"then {AWAKE_MINUTES} minutes without one: let go once")

s = Session()
s.keep.set_auto(True)
check(s.held, "Auto switched on holds it at once")
s.wait(3 * 3600)
check(s.held and [k for k, _ in s.calls] == ["hold"], "Auto on for three hours, no photograph: held all along")
s.keep.set_auto(False)
check(not s.held and [k for k, _ in s.calls] == ["hold", "release"],
      "Auto switched off, the last photograph long ago: let go at once")

s = Session()
s.keep.set_auto(True)
s.wait(20 * 60)
s.keep.activity()  # Auto takes a photograph
s.wait(2 * 60)
s.keep.set_auto(False)
check(s.held, "Auto off two minutes after its last photograph: still held")
s.wait(SPAN - 2 * 60 + CHECK_SECONDS)
check(not s.held, f"and let go {AWAKE_MINUTES} minutes after that photograph")

s = Session()
s.keep.activity()  # a press of the shutter with no book named: counts the same
s.wait(SPAN + CHECK_SECONDS)
s.keep.set_auto(True)
s.wait(60)
s.keep.activity()
s.keep.activity()
check(s.in_turn() and [k for k, _ in s.calls] == ["hold", "release", "hold"],
      "holds and releases only in turn, never twice the same (a press, a release, Auto on, two photographs)")

s = Session()
s.keep.activity()
s.keep.close()
check(not s.held and [k for k, _ in s.calls] == ["hold", "release"], "the window closing lets it go")
s.keep.close()
check([k for k, _ in s.calls] == ["hold", "release"], "closing twice releases once")

s = Session()
check(s.keep.check() is True, "the check stays on its GLib timer (returns True)")

# The station: what it calls, read from the source (it needs GTK and a scanner to run).
print("the station wires it")
source = (HERE / "copista_mini.py").read_text()
tree = ast.parse(source)
methods = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}


def calls_in(function, attribute):
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == attribute
               for n in ast.walk(function))


check(calls_in(methods["take_picture"], "activity"), "the shutter (take_picture, also Space and SIGUSR1) is activity")
check(calls_in(methods["_taken"], "activity"), "every photograph saved (_taken, by hand and by Auto) is activity")
check(calls_in(methods["_auto_toggled"], "set_auto"), "the Auto key says when Auto goes on and off")
activate = methods["do_activate"]
check(calls_in(activate, "check") or "awake.check" in ast.get_source_segment(source, activate),
      "a timer asks every CHECK_SECONDS whether the time has run out")
check("awake.close()" in ast.get_source_segment(source, activate), "closing the window lets the session go")
hold = next((n for n in ast.walk(activate) if isinstance(n, ast.FunctionDef) and n.name == "hold"), None)
check(hold is not None and calls_in(hold, "inhibit")
      and any(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "screensaver_inhibit" for n in ast.walk(hold)),
      "holding takes both inhibits: GTK's (Wayland) and org.freedesktop.ScreenSaver")
inside = list(ast.walk(hold)) if hold is not None else []
outside = [n for n in ast.walk(activate) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "screensaver_inhibit"
           and not any(n is m for m in inside)]
check(not outside, "nothing takes the screensaver inhibit outside the hold (not at the window's opening)")
check("awake.py" in (HERE / "install.sh").read_text(), "install.sh installs awake.py")

print(f"{sum(results)} of {len(results)} as expected")
sys.exit(0 if all(results) else 1)
