"""Starting a timer in the Clock app (pure: builds a link, opens nothing itself).

Clock's "Start Timer" can be reached from other apps only through Shortcuts. SaySo never runs
programs, so it opens the shortcuts:// link for a shortcut called "SaySo Timer" that the owner
makes once and switches on in Settings. The shortcut is given the length in seconds and nothing
else; it starts the timer and brings Clock to the front.
"""

from urllib.parse import quote

SHORTCUT = "SaySo Timer"
CLOCK_ID = "com.apple.clock"


def clock_timer_url(seconds: int) -> str:
    return f"shortcuts://run-shortcut?name={quote(SHORTCUT)}&input=text&text={int(seconds)}"
