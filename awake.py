"""Keeping the session awake while a book is being scanned, and only then. No GTK, no D-Bus: the station gives it the
two things to do (hold, release) and tells it what happens; the test gives it a clock of its own.

With Auto on nobody touches the keyboard, and the session must not start the screensaver nor lock in the middle of a
book. But the station stays open between books, and up to version 0.0.2 it held the session awake for as long as it
was open: fifty minutes after the last photograph the laptop was still awake, its screensaver and lock held off by
the station. Now the session is held awake while Auto is on, and for AWAKE_MINUTES after the last photograph, shutter
press or Auto switched on; then it is let go, and the session's own idle chain runs as configured (on Omarchy: the
screensaver after 150 s without input, the lock at 300 s). The next photograph, shutter press or Auto switched on
holds it again.
"""

import time

AWAKE_MINUTES = 10  # how long the session is held awake after the last photograph, shutter press or Auto switched on
CHECK_SECONDS = 30  # how often the station asks whether that time has run out (the release comes at most this late)


class KeepAwake:
    """Whether the session is held awake, from what the station does. `hold()` and `release()` take and drop the
    inhibits (they are only ever called in turn: hold, release, hold...); `clock()` gives seconds, monotonic. Every
    method is called on the station's main thread."""

    def __init__(self, hold, release, minutes=AWAKE_MINUTES, clock=time.monotonic):
        self._hold, self._release, self._clock = hold, release, clock
        self.span = minutes * 60.0
        self.auto = False
        self.last = None  # the clock at the last photograph, shutter press or Auto switched on
        self.held = False

    def activity(self):
        """A photograph was taken (by hand or by Auto) or the shutter was pressed."""
        self.last = self._clock()
        self._settle()

    def set_auto(self, on):
        """Auto switched on or off. Switching it on counts as activity; switching it off lets the time since the last
        photograph decide."""
        self.auto = bool(on)
        if self.auto:
            self.last = self._clock()
        self._settle()

    def check(self):
        """Called every CHECK_SECONDS: lets the session go once the time has run out. Returns True, to stay on a
        GLib timer."""
        self._settle()
        return True

    def close(self):
        """The station is closing: whatever is held is let go."""
        self.auto = False
        self.last = None
        self._settle()

    def wanted(self):
        """Whether the session should be held awake now."""
        return self.auto or (self.last is not None and self._clock() - self.last < self.span)

    def _settle(self):
        want = self.wanted()
        if want and not self.held:
            self.held = True
            self._hold()
        elif not want and self.held:
            self.held = False
            self._release()
