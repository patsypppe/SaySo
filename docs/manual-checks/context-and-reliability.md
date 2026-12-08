# Checks: dictation, current window, files, tokens

On your own Mac, after `./packaging/build_dev_app.sh`. Do not reset permissions. Fake-Mac tests
cannot answer these. Mark each item and note anything odd.

## Probes first (they decide what is built next)

- [ ] **P1** In VS Code with a file open, say "open the file I am in" or check
  `events.jsonl` after any command: does `front_read` show `kind` editor and a `count`? The
  open file's path (`AXDocument`) is not yet confirmed for VS Code; if it is missing,
  "save this project" stays dropped and SaySo relies on the window title.
- [ ] **P4** Does macOS speech output sound acceptable through the default voice? Decides
  whether spoken results are worth building.
- [ ] **P5** In VS Code, hover the sidebar and scroll: does it scroll the sidebar? Decides
  whether "scroll the sidebar" is worth building.

## Typing

- [ ] Click a field in Claude. Say "type give me the answer for leetcode 145". It types those
  words and does not send.
- [ ] Say "now type what is two plus two". Typed, not answered.
- [ ] Say "type hello and send it". Typed and sent.
- [ ] Say "compose a short reply saying I am late" in Mail. It writes text, does not send.
- [ ] Say "type" then pause to think, then the words. It waits for you.
- [ ] "type hello world" with one word said badly: it types, does not send, and says to check
  it. "send it" then sends.

## Current window and files (add a folder in Settings first)

- [ ] In VS Code say "open keys dot py". It opens in VS Code, not another app.
- [ ] With Chrome in front: "open router py in VS Code". VS Code comes forward with the file.
- [ ] Two matches: it asks, you say "two", the second opens. "The other one" opens the first.
- [ ] "open dot env" is refused. "open the passwd file" says to add a folder.
- [ ] Open a file, then say "undo that" / "send it" / "go back" in the right apps.
- [ ] "open VS code" opens it with no wait for the assistant.
- [ ] `events.jsonl` shows `front_read` with `kind` (editor/browser/...) and a `count`.

## Tokens

- [ ] The count sits beside the menu bar icon and stays there while idle, listening and busy.
- [ ] It goes up after every assistant answer, and the menu line "Tokens: ..." matches.
- [ ] Settings, Appearance: choose "menu bar and panel": a small panel appears bottom right,
  does not take focus, and stays over a full-screen app.

## Listening log

- [ ] The `final` event shows `lang` and `tuned` (no spoken words).

## Speaking results (off by default)

- [ ] Settings, Appearance: switch on "Say results aloud". Say "open VS Code": you hear
  "Opened Visual Studio Code." and listening starts after the voice ends.
- [ ] In tap mode, say a second command right after the voice. It is your words, not the
  voice, that get heard: check History for stray text. If it hears itself, tell me.
- [ ] Tap during the voice: it stops and listening starts at once.
- [ ] Press another key during the voice: it stops and the session ends.
- [ ] Assistant tasks only say "Done."; a refused or failed one says a fixed sentence.
- [ ] In a password field or secure input nothing is spoken.
- [ ] Switch it off again: no voice.

## Mail (Gmail in Chrome; send only to your own address)

- [ ] "email to <your address> subject is test body hello there": a Gmail draft opens with all
  three filled in, and nothing is sent.
- [ ] "send it": the mail is sent (Command+Return), not a new line in the body.
- [ ] Open a blank compose. Say "subject is test two", then "body hello". Each fills its own
  field in about a second, with no assistant tokens in History.
- [ ] Say "to <your address>": the address is typed and the recipient is confirmed.
- [ ] A long command that gets lost stops by itself ("I can't find that on the screen").



## Typing in Word

1. Open Word with a blank document and click on the page.
2. Say "type hello there". The words appear on the page. The result may say it could not confirm them.
3. Click a button in the ribbon (so it has focus) and say "type hello". Nothing is typed.
4. Settings → Apps → Word → "Types on the page" off, then repeat step 2. It is refused again.

## Scrolling and one-key commands

1. In a long web page say "scroll all the way down", then "scroll up a little", "page down", "keep scrolling". Each scrolls once; none ends in "model failed".
2. In Notes say "undo that three times", then "redo". Three undos, one redo.
3. In Chrome say "reload", "close window" (closes the tab's window), "go to youtube". In Notes say "reload": nothing happens.
4. Say "look up cheap flights": a search opens. Say "type hello and enter" in a chat box: it types and sends only because you said so.

## Things that must be refused or held

1. In a chat box say "in the chat type hello". It types and says "Typed, not sent". Say "send it": it sends.
2. In Terminal or Script Editor ask the assistant to click or choose a menu: refused.
3. Say "no type what is two plus two": the words are typed, not answered.
4. Hand-break one value in the config file (for example a negative scroll amount): the app starts, the other settings stay, and a warning names the bad one.
5. Switch the model off (wrong address) and say something the router does not know: it retries once, then says it could not reach the model.
