# SaySo agent: plan fast, look when needed

Date: 2026-12-02. Status: approved and built on 2026-12-02.

## Why

The owner wants SaySo to do whatever they say, as quickly as possible. The fixed list, even
with the model translating wording into it, is too small ("open a new folder in VS Code").

## Goals and non-goals

- Goals: attempt any request the owner might do by hand; answer fast; use every key; check
  what happened and carry on or say it failed.
- Non-goals: shell, terminal or script execution; screenshots; spoken replies.
- Not promised: that every request works. Password boxes, some dialogs and apps that expose
  little to Accessibility will not.

## Approaches considered

| Approach | Speed | Reach | Risk | Result |
| --- | --- | --- | --- | --- |
| One-shot plan, no feedback | 1-3 s measured | Shortcuts and typing | Confidently wrong, unnoticed | Rejected alone |
| Agent that reads the screen every step | Slowest | Most | Sends the screen every time | Rejected alone |
| **Plan fast, look when needed** | Fast for simple requests | Same as the full agent | Between the two | **Chosen (builder's call; owner asked for quickest that does the most)** |

## Behavior

1. Exact commands run locally and instantly, as now.
2. Otherwise the model gets the request, the front app and installed app names, and may call
   tools. Several simple steps may come back in one reply and run in order.
3. It calls `list_menu` or `read_screen` when it needs to know what is there. It must choose
   menu items from the real list, never from memory.
4. After its steps it looks again when the result matters, and says what happened.

Tools, limits and prompt rules: spec section 6, over OpenAI-compatible tool calling with the
owner's provider (`glm-5.3-flash`) in place of the `anthropic` SDK. `press_keys` takes any
key and modifier, including Return and Delete.

## Rules that stay (spec section 7)

Enforced in code, each with a test: no shell or script tool; no typing or key presses into
terminals or Script Editor; never touch password or secure fields; no forced quit; never quit
Finder, SaySo or system processes; tool names and arguments are untrusted; cancel is checked
before every action; the front app is rechecked before keys, clicks and typing. A new press
stops it.

## Accepted risk and privacy

No confirmation step: a misheard command or wrong step can send, delete or buy something.
Menu names and screen content that the model asks for go to the address in `API_BASE_URL`
(an Indiana University service). Secure fields are never read. Logs hold no content.

## Measure

Release-to-first-action and total time per command, and success on a list of the owner's real
requests, starting with "open a new folder in VS Code".

## Existing facts

- `glm-5.3-flash` and `qwen3.8-27b` both support tool calling on this provider.
- Claude's text box needs a window search (`actions/ax_search.py`).
- Build on `ModelClient`, `Executor`, `CancelToken`, `safety.py`.

## Speed (2026-12-02)

SaySo now sends `agent_effort` ("low") as `reasoning_effort` and keeps the connection to the
model open between rounds. Eight made-up requests, real model, pretend Mac: median 3.8 s
before and 1.7 s after, total 28.9 s and 18.8 s, one run each. The model sometimes takes more
rounds at low effort (saving an untitled file took 9). The service allows 60 requests per
window (apparently a minute) and 4 at once; one command used about 5 requests.

## Short memory (2026-12-02)

So that "send it" has an "it", the last 5 commands from the past 2 minutes go to the model
with the next request: the words said, the front app, the steps and whether they worked. Held
in memory only. Fixed commands run on this Mac are included only when they worked, so words
refused at a password box are never sent. This does mean typed words reach the model provider.
