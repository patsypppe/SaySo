# Milestone 2 checks (for the owner)

Milestone 2 is done when the four examples in step 2 work by voice. The rest finds problems
that the automated tests cannot: they use a pretend Mac.

SaySo now **acts on what it hears, without asking first**. Do these with nothing sensitive
open: an unsent message, an unsaved document you care about, a payment page.

## 1. Start the app

1. Quit SaySo if it is running (menu bar > Quit SaySo).
2. Build: `./packaging/build_dev_app.sh`
3. A rebuild can leave old permissions that look on but do not work. Reset SaySo's own
   entries, then allow them again:

   ```text
   tccutil reset ListenEvent local.sayso.app
   tccutil reset Accessibility local.sayso.app
   ```

4. `open dist/SaySo.app`. Allow Microphone, Speech Recognition, Input Monitoring and
   **Accessibility** (new). Quit and reopen SaySo after allowing them.
5. Menu bar > **Permissions**: all four show a tick.

### Optional: stop macOS forgetting permissions after each rebuild

1. Open **Keychain Access**. Menu: Keychain Access > Certificate Assistant > Create a
   Certificate. (If you cannot find Keychain Access, search for it with Spotlight.)
2. Name `SaySo Local`, Identity Type **Self Signed Root**, Certificate Type **Code Signing**.
3. Build with `SAYSO_SIGN_IDENTITY="SaySo Local" ./packaging/build_dev_app.sh`. macOS may ask
   to let `codesign` use the key: choose Always Allow.
4. Reset and allow the permissions once more. Later signed builds should keep them.

Delete the certificate in Keychain Access whenever you like.

## 2. Your four examples (required)

- [ ] "Open Claude" brings Claude forward.
- [ ] "Open a new tab in Chrome" opens a new tab.
- [ ] "Next tab" moves one tab to the right.
- [ ] "Switch to the third tab" shows the third tab.

## 3. Every other command

Try each in Chrome. Then try the tab commands again in Safari.

- [ ] "Previous tab", "tab 2", "go to tab five", "last tab"
- [ ] "Close tab", then "reopen tab"
- [ ] "New tab" while Chrome is closed (it only launches Chrome)
- [ ] Safari: "tab 2" works. If not, check Safari > Settings > Tabs > "Use ⌘-1 through
      ⌘-9 to switch tabs".
- [ ] "Open Notes", "switch to Chrome", "quit Notes"
- [ ] "Open YouTube", "open Gmail", "open GitHub"
- [ ] "Search Google for best pizza near me"
- [ ] "Scroll down" and "scroll up" with the pointer over a long page. **Check the direction.**
- [ ] "Type hello world" in each: a Chrome text box, Claude's message box (not tested yet),
      a new note in Notes. The text appears, and Return is never pressed.

## 4. Things that must not happen

- [ ] "Quit Finder" says SaySo does not quit it.
- [ ] "Type hello" with Terminal in front types nothing.
- [ ] "Type hello" with the cursor in a password box types nothing.
- [ ] "Type hello" with no text box selected types nothing.
- [ ] "Close window" and "make me a sandwich" say "Not supported yet" and do nothing.
- [ ] Open TextEdit, type something without saving, then say "quit TextEdit". TextEdit shows
      its own dialog and is not forced to close.
- [ ] While an app that is slow to start is still launching, tap right Option. SaySo says it
      stopped, and does nothing further.
- [ ] The overlay never takes the cursor away from the app you are in.

## 5. Without Accessibility

Turn Accessibility off for SaySo in System Settings.

- [ ] The menu says "Ready (Accessibility not allowed)".
- [ ] "Open Notes" still works.
- [ ] "Next tab" says to allow Accessibility.

Turn it back on.

## 6. Write down

- Commands SaySo heard wrong or did not match (what you said, and what it showed):
- Anything it did that you did not ask for:
- Did it feel fast? The log has the time from release to action
  (`action_start`, `duration_ms`) in `~/Library/Logs/SaySo/events.jsonl`:

  ```text
  grep action_start "$HOME/Library/Logs/SaySo/events.jsonl" | tail -20
  ```

  The goal is under 1000 for almost every command.

## Known limits

- Anything outside the fixed commands waits for Milestone 3 (the AI agent).
- Tabs 9 and higher are not supported yet.
- Shortcuts assume a US keyboard layout.
- SaySo reports "Sent" when it cannot check the result (tabs, scrolling, websites).
- Terminals are blocked, but a terminal inside another app (such as VS Code) is not.
