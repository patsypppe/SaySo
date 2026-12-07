# Checks: smart pause and unclear sentences

On your own Mac, after `./packaging/build_dev_app.sh`. Do not reset permissions. Tests with
fakes cannot answer these.

## Starting

- [ ] Open SaySo. `~/Library/Logs/SaySo/events.jsonl` shows `turn_ready`.

## Opening what is already open

Ask for Notes by name each time. It should end up in front of you.

- [ ] Notes behind a large window.
- [ ] Notes minimised.
- [ ] Notes on another desktop.
- [ ] Another app full screen.
- [ ] Notes running with all its windows closed.

`events.jsonl` shows `dock_used` when the Dock icon was needed and `window_unseen` when no
window could be brought into view.

## Smart pause (tap mode)

- [ ] "new tab", then silence: it runs sooner than your pause setting.
- [ ] "type hello and", then silence: it waits about 2 s longer than usual.
- [ ] "ask Claude what the weather is like in", pause 2 s, "Paris": one command.
- [ ] "open the", pause 2 s, "Notes app": not cut off.
- [ ] "quit Notes": waits the whole pause.
- [ ] Smart pause off under Settings, Listening: every command waits the whole pause.
- [ ] Play a video with speech and say nothing: nothing runs that was not said.

## Unclear sentences

- [ ] "type hello", pause, "send it" in a harmless chat: it sends.
- [ ] "type can you send it" in one breath: typed as heard.
- [ ] A name said a little wrong ("open crome"): opens it and says what it heard.
- [ ] "quit crome": does not quit.
- [ ] Two similar apps and a vague name: numbered choices; say "two".
- [ ] "open cloud", then "no, I meant Claude": opens Claude and says it learned. It is listed
      under Settings, Websites & names, and Remove works.

## Privacy

- [ ] In a password field, ask the assistant something: Settings, History shows
      "(words not saved)".
- [ ] With Terminal in front, the assistant still works and is sent no window title.
- [ ] Settings, History: Clear history empties the list. Tokens stay.

## Tuned speech (experiment, English US)

- [ ] Read `evals/phrases.jsonl` aloud with the switch off, then on (give it a few seconds
      after switching on). `events.jsonl` shows `custom_lm_ready`.
- [ ] Compare the two with `uv run python -m sayso score evals/phrases.jsonl <transcripts>`.
      Keep it on only if the word error rate is lower.

## Measuring (about a week of normal use)

1. Switch on Settings, Privacy, "Save test transcripts" (it is off again after quitting).
2. `uv run python -m sayso cases
   ~/Library/"Application Support"/SaySo/test_transcripts.jsonl > evals/cases.jsonl`
3. In `evals/cases.jsonl`, correct what each line should have done and tag cut-off sentences.
   See `evals/cases.example.jsonl`. The file stays out of Git.
4. `uv run python -m sayso eval evals/cases.jsonl` (free), or add `--model` (uses your tokens).

These cases are what the pause thresholds will be tuned on.
