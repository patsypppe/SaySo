# Milestone 1 checks (for the owner)

Milestone 1 is done only when you finish this list and accept how well SaySo hears you.
Use a Mac account without private data if you can. SaySo only shows what it heard in this
milestone. It does not act on anything yet.

## Start the app

1. Build it (about a minute): `./packaging/build_dev_app.sh`
2. Open `dist/SaySo.app` (double-click it, or `open dist/SaySo.app`).
3. A **SaySo** item appears in the menu bar. There is no Dock icon.
4. After about a second macOS asks for **Microphone**, **Speech Recognition** and
   **Input Monitoring**. Click Allow each time. Input Monitoring may need you to quit SaySo
   (menu bar > Quit SaySo) and open it again.
5. Open the menu bar item > **Permissions**. All three should show a tick.

If macOS asks again after you rebuild the app, that is expected: each rebuild is a new
signature. Tell me if it keeps asking after you click Allow.

## Checks

Tick each one. Write what happened when it does not work.

- [ ] **Basic use.** Hold right Option, say "open a new tab in Chrome", let go. The overlay
      (a dark box near the bottom of the screen) shows "Listening...", then your words,
      then "Heard: ...".
- [ ] **First word.** Say a short command right after pressing. The first word is not
      missing. Try "next tab" 10 times.
- [ ] **50 presses.** Press and speak 50 times in a row, any commands. Count how many work.
      Write the number here: ____ of 50. A press "works" when the overlay shows what you said.
- [ ] **Focus.** Start typing in another app, then hold the hotkey. The text cursor stays
      where it was and the other app stays in front. Nothing you type is lost.
- [ ] **Other key cancels.** Hold right Option, press the letter A, let go. Nothing is
      shown as heard.
- [ ] **Quick tap.** Tap right Option quickly. Nothing is shown as heard and the menu bar
      goes back to "Ready".
- [ ] **Quiet and loud.** Say "open claude" quietly, normally, and loudly, three times each.
      Note which ones are missed.
- [ ] **Bluetooth headset.** If you use AirPods or another headset as the microphone, select
      it in System Settings > Sound > Input and do 10 presses. Each one should show your words,
      not "The microphone stopped".
- [ ] **Unplugged microphone.** If you have a USB or wired microphone, unplug it while holding
      the hotkey. SaySo goes back to Ready, or carries on with the Mac's own microphone. It
      must not stay stuck on Listening.
- [ ] **Left plus right Option.** Hold left Option, then press right Option. Nothing starts.
- [ ] **No network.** Turn Wi-Fi off. Hold, speak, release. It still works (speech is on
      your Mac).
- [ ] **Sleep.** Hold the hotkey, close the lid (or use Apple menu > Sleep), wake the Mac.
      The menu bar says Ready and the microphone indicator is off.
- [ ] **Permission removed.** In System Settings > Privacy & Security, turn Microphone off
      for SaySo. Press the hotkey. You see a clear message and the app does not crash. Turn
      it back on.
- [ ] **Claude Desktop conflict.** If Claude Desktop is installed, check that its quick-entry
      shortcut (double-tap Option by default) does not also fire when you hold right Option.
- [ ] **Microphone light.** The orange microphone dot in the menu bar shows only while you
      hold the hotkey, never while SaySo is idle.

## Accuracy test

1. Menu bar > Settings > **What does this save?** and read it. Then switch on
   **Save test transcripts** (it turns itself off whenever SaySo quits).
2. Say each phrase in `evals/phrases.jsonl` once, in order, holding the hotkey for each.
   If you slip or cancel one, delete the saved file (Settings > Delete saved test
   transcripts) and start over from the first phrase.
3. Run the scoring (replace the path with your Mac's folder; the saved file is shown in
   "What does this save?"):

   ```text
   uv run python -m sayso score evals/phrases.jsonl "$HOME/Library/Application Support/SaySo/test_transcripts.jsonl"
   ```

4. Send me the result. Then delete the saved transcripts (Settings > Delete saved test
   transcripts).

## Decide

- [ ] **I accept this accuracy for my commands.** Milestone 1 is done.
- [ ] **I do not.** We try another speech provider (local Whisper or Deepgram) behind the
      same interface. If quiet speech was the problem, we try a simple volume boost first;
      the log records how loud each press was (`peak_level` in `events.jsonl`), which tells
      us.

## Where things are

- Event log (timings and statuses only, never what you said):
  `~/Library/Logs/SaySo/events.jsonl` (menu bar > Open logs)
- Settings file: `~/Library/Application Support/SaySo/config.json`
- Saved test transcripts (only if you switched them on):
  `~/Library/Application Support/SaySo/test_transcripts.jsonl`
