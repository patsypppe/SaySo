# Keep listening while SaySo works

Date: 2026-12-04. Status: **proposed, not approved, nothing built.**
Drafted with an Opus planning agent that read the code.

## Problem

In tap mode the microphone closes while a command runs. Anything said then is lost.

## Choice

| | One at a time with a "Ready" cue | Plain queue | **Queue that stops on failure (chosen)** |
| --- | --- | --- | --- |
| Words lost | Anything said before the cue | None | None: each is run or named as "Not run" |
| After a failed command | Nothing waiting | Carries on blindly | Drops everything waiting and says so |
| Speed | Waits for you to see the cue | Fastest | Fastest |
| Work | Small | Medium | Medium |

A plain queue is risky: "send it" could run after "type ..." failed.

## Behaviour (tap mode only; hold mode is unchanged)

| When | SaySo does |
| --- | --- |
| Tap while off | Opens the microphone and keeps it open |
| 1.5 s pause after words | Puts those words in line; keeps listening |
| Nothing running | Runs the next one, reading the front app at that moment |
| A command succeeds | Shows the result, starts the next |
| A command fails | Drops everything waiting, names it, keeps listening |
| Words heard but transcript empty | "Didn't catch that"; drops what came after |
| Tap while only listening | Runs what was just said, then stops |
| Tap while working or with commands waiting | Stops everything, lists what was sent and what was not run |
| Sleep, screen lock, hotkey plus another key | Same as stopping everything |
| 30 s with nothing said, running or waiting | Turns off |
| A 4th command while 3 wait | Refused and named; the first 3 stay |
| A command waits more than 20 s | Dropped, with those behind it |
| Speech recognition or microphone fails | Stops everything, lists what was not run |

The overlay has two lines. Top: what is running, then its result. Bottom: your live words,
or `Next: "..." (+1)`, or "Listening…".

## Design

- **Two separate things** in the controller: the recording (always on in a session) and the
  running command. Today one request id covers both.
- **Queue:** a new pure module, `command_queue.py`. One command runs at a time, in the order
  spoken. A transcript that is still being finished holds back those behind it.
- **Hand-over at each pause:** start a new speech session, point the microphone at it, then
  finish the old one in the background. The microphone never stops.
- **Model limits:** one command at a time, so well inside 60 requests a minute and 4 at once.
- **Safety:** the section 7 rules do not change. Each command is routed and checked when it
  runs, not when it was said.

## Files

| File | Change |
| --- | --- |
| `command_queue.py` (new) | The line: add, resolve, next, clear; 3 waiting, 20 s |
| `controller.py` | Split recording from running; hand-over; queue rules |
| `ui_events.py` (new) | Types and notices moved out, to keep the controller small |
| `voice/stt_apple.py`, `stt_base.py`, `stt_fake.py` | Hold more than one session; `start` stops aborting one that is finishing |
| `ui/overlay.py`, `ui/menubar.py` | Two lines; "Listening, working" |
| `tests/fakes.py` | Fake speech with several sessions |
| Spec sections 3, 8, 9 and README | Record the new behaviour |

## Order (the app keeps working after each step)

0. **Check first:** can Apple run two on-device recognitions at once? Test with generated
   speech. If not, hold the new words in memory (at most 3 s) until the old one finishes.
1. Queue module and its tests.
2. Speech provider with several sessions.
3. Split the controller, same behaviour.
4. Keep the microphone open; at most one command waiting.
5. All the queue rules.
6. Two-line overlay and menu bar.
7. Spec, README, log events (`queued`, `dropped`, `handover`; no words), voice check.
8. Optional: a spoken "stop" that cancels everything and is never queued.

## Tests

- Microphone stays open while a command runs.
- "Open a new chat", "type ...", "send it" run in order, one model call at a time.
- A waiting command sees the front app the previous one left.
- A failure, empty transcript, overflow or old entry drops the right commands and says which.
- Tap, sleep and internal errors clear everything; late results start nothing.
- No audio is lost at hand-over; words from the old session do not reset the new pause.
- Hold mode and every section 7 test pass unchanged.

## Risks to check on the real Mac

| Risk | How to check |
| --- | --- |
| Two recognitions at once may not work | Step 0 |
| Apple may limit one recognition to about a minute (not verified) | A 90 s run of commands |
| Bluetooth headphones stay in call quality while the microphone is open | By ear |
| Sound from the Mac, such as a video, gets queued | Play a video, stay silent 10 s, look for queued junk |
| Three quick commands merge into one | Say the chat flow with short gaps |
