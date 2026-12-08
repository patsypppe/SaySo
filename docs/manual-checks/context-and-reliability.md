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

## Shortcuts, taking back typing, panes and reading (added 2026-12-07)

1. Open Chrome and Notes. Say "save this setup as test setup". Quit both. Say "test setup": both open. Settings → Shortcuts lists it; Remove it there.
2. In Settings → Shortcuts add "study" with "notes, github". Say "run study". Say "forget the study routine".
3. In Notes say "type hello there", then "delete what you typed". Only those words go. Type a word by hand after it and say it again: nothing is deleted and the cursor stays.
4. Say "type one", "type two", "undo everything": both lines go (if only one does, tell me which app).
5. In Mail or Notes (a window with a sidebar) say "scroll the sidebar down", then "scroll the main area up". The pointer should end where it started.
6. On a long web page say "summarise this page": a two-sentence summary appears. Open Terminal and ask the same: it is refused.
7. Say "get me ready for standup" (or any phrase the assistant handles) three times, then open Settings → Shortcuts: it appears under "Said often".

## Code Mode (changed 2026-12-08: the assistant does everything)

1. Open VS Code with a file from a project. Code Mode is off: "save the file" saves at once with no model call.
2. Say "code mode on". The overlay says everything goes to the assistant. "Save the file" now goes to the assistant, which presses Command-S.
3. Say "make a file called test dot py in src": the assistant makes it with make_item and it opens. Say "type snake case user name equals open paren close paren": `user_name = ()` is typed.
4. Say "go to line 20", "comment this line", "write a function that adds two numbers". Each is done by the assistant.
5. With "Block running code" on, say "start debugging": the assistant says it is blocked.
6. Say "code mode off": "save the file" is instant again. Quit and reopen SaySo: Code Mode stays off unless the Settings switch is on.
7. Settings → Safety → "Allow typing into terminals" is off. Open Terminal, say "type ls": refused. Switch it on, say "type ls": `ls` appears and nothing runs. Say "press enter": it runs. Say "type ls in the terminal and run it": nothing is typed and you are told to say "press enter".
8. With the switch on, ask the assistant something that would type in a terminal ("ask it to type pwd in Terminal"): refused. In a password prompt in Terminal "type hunter2" is refused.

## Windows, media, copies, reminders, rewriting and snippets (added 2026-12-08)

1. In Notes say "move this window to the left", "maximise", "center this window", "minimise". Each moves that window only. Say "full screen", then "exit full screen".
2. Say "next desktop" and "previous desktop" (needs two desktops in Mission Control).
3. Play something in Music or a browser. Say "pause the music", "play music", "next song", "volume up", "mute". Say just "next": nothing media-related happens.
4. Copy "one", then copy "two" by hand. In Notes say "paste what I copied before that": "one" is pasted. Say "what's on my clipboard": the overlay shows "two". Say "clear my clipboard history". Copy a password from Passwords: "what's on my clipboard" must not show it.
5. With Send timers to Clock off, say "set a timer for 1 minute": the overlay gives the time it will go off and points to Settings → Shortcuts; a minute later the panel shows "Timer done", a chime plays and a notification arrives. Make the "SaySo Timer" shortcut (README), switch Send timers to Clock on and say it again: Clock comes up with a 1-minute timer and the overlay says "Timer sent to Clock for 1 minute." Note whether Shortcuts flashes a window first. Switch Clock off under Apps: the timer stays in SaySo. Say "remind me in 2 minutes to stretch", then "what reminders do I have", then "cancel my reminders".
6. Say "open github in safari" (after saving github under Websites): Safari opens it even if Chrome is your default.
7. In Notes select one sentence and say "make this shorter". The overlay shows the new text and "Say “keep it”". Say "keep it": the sentence is replaced. Try again, click elsewhere, then say "keep it": nothing is replaced. "Drop it" discards it.
8. With a Gmail message open say "draft a reply": Reply opens with a draft typed. Nothing is sent.
9. Settings → Shortcuts → Snippets: add "address". In Notes say "type my address".
10. The overlay: a choice ("open cloud" with Claude and Clawed both installed) shows a numbered list with "Say a number, or “cancel”" under it. An assistant answer shows its token count in the top-right corner, not in the sentence.

## Files and folders by voice (added 2026-12-08)

Settings → Folders must list Desktop (or the folder you use below).

1. Say "make a new folder in personal projects called test folder". Finder shows the new folder selected; the panel says "Made the folder “test folder” in Personal Projects." and no tokens are used.
2. Say "undo that": the folder goes to the Trash. Say the first line again, then "rename test folder to demo", then "undo that": it is called "test folder" again.
3. Say "make a new file called notes dot md in test folder", then "what's in test folder": the panel lists notes.md.
4. Say "move it to the trash" (right after a file command), then "undo that": it comes back from the Trash to the same place.
5. Say "duplicate notes dot md": "notes copy.md" appears. Say "copy the path of notes dot md" and paste somewhere: the full path.
6. Say "move the desktop folder to the trash": refused (saved folders stay put). Say "delete that" after typing in Notes: nothing in Finder changes.
7. If two folders share a name ("sayso"), SaySo asks which, with where each one is; say the number.

## Calendar events, Reminders and Code Mode by hand (added 2026-12-08)

1. Say "make an event called dentist tomorrow at 3". The first time, macOS asks about Calendar access and the wording says SaySo never reads the calendar; allow it. Calendar opens and tomorrow has "Dentist" from 3 to 4 PM. The overlay says "Added “Dentist” to Calendar." Say "undo that": it is gone.
2. Say "add lunch with Sam to my calendar friday 1 to 2pm", then "schedule a meeting with the design team tomorrow at 10am for 2 hours", then "add gym to my calendar tomorrow" (all day). Check each name and time in Calendar, then delete them.
3. Say "make a new event": the overlay asks you to say when, and nothing is added.
4. Say "remind me to call mom tomorrow at 5". Allow Reminders access once. The Reminders app has "Call mom" due tomorrow at 5 PM with an alert. Say "remind me in 2 minutes to stretch": Reminders alerts you two minutes later. "Undo that" right after one removes it.
5. Switch off Add reminders to Reminders: "remind me in 2 minutes to stretch" is kept by SaySo (panel and chime); "remind me to buy milk" explains that SaySo needs a time.
6. Pick Code Mode in the menu bar (it gets a tick): requests go to the assistant. Pick it again: the tick goes and SaySo's own phrases are back.
7. Ask the assistant for something it has to make in an app (such as a new note with a title): it must not say done until the name is on screen.


## Typing when the cursor is not in the box (added 2026-12-08)

1. Open Claude, say "new chat" (the cursor stays on the "New" link), then "type give me the best recipe for pizza": the words appear in the message box and nothing is sent.
2. In an app window with two text boxes and the cursor on a button, say "type hello": nothing is typed, and the overlay says to click in the box first.

## Files and folders in a VS Code project

With a file from the project open in VS Code (the project must be inside a saved folder):

1. Say "make a folder called utils". It appears at the top of the project's file list, and VS Code stays in front. No name box is left open.
2. Say "make a file called helpers dot py inside it". `utils/helpers.py` is made and opens in VS Code.
3. Say "make a file called notes dot md in src". It is made in `src` (the project's own `src`, not one elsewhere).
4. Say "undo that". The empty file goes to the Trash.
5. With only the Welcome page open, "make a folder called utils" asks where it goes, and nothing is made.

## Typing when there are several boxes

1. In an app with a message box and a search box, click a button so no box has the cursor, then say "type hello there". The words go in the message box, not the search box.
2. Where two boxes look alike, SaySo asks the model once (the log shows `box_by_model`), or says "Click in the box first".

## Whisper for the final words (added 2026-12-08)

1. Settings → Listening: switch on "Whisper for the final words". Say "make a file called utils dot py
   on the desktop". Expected: the file is `utils.py`, not "utils dot py" or a misheard name.
2. Say "open notes" ten times. Expected: each runs about as fast as before (at most half a second slower).
3. Turn Wi-Fi off and say "open notes". Expected: it still works, with Apple's words, a few seconds slower.
4. Switch it off. Say a command. Expected: no `whisper` line in the event log for it.
5. Event log: lines read `whisper` with `used` or `failed` and a reason; never your words.

## Opening or clicking anything by name, on any page or app (added 2026-12-08)

The assistant searches the whole window for the words ("read_screen" with find), then clicks;
plain reading now lists only what is on screen, so a scroll shows the next part of a page.

1. Google "weather bloomington" in Chrome. Say "open the Yahoo search result link". Expected: the
   Yahoo page opens without scrolling.
2. On an Amazon product page say "go to the reviews". Expected: the reviews open.
3. In System Settings say "open privacy and security". Expected: that pane opens.
4. In VS Code with a project open say "click on router.py in the sidebar". Expected: the file opens.
5. On a long page say "open the third result". Expected: the third result on screen; if you scrolled
   first, the third of what is now on screen.
6. Say "click sign in" on a page with no Sign in button. Expected: it says it cannot find it; it does
   not click something else.
7. Say "scroll down". Expected: one scroll, then done.

## Several lines of code or text (added 2026-12-08)

Text with line breaks is pasted exactly, with its indentation, instead of typed: typing never
presses Return. Your clipboard is put back afterwards, and clipboard managers are told to skip it.
Terminals still get one line, typed.

1. Code Mode on, an empty `fenwick.py` open in VS Code. Say "implement a fenwick tree". Expected: a
   class over many lines, indented, in one go; nothing on one long line.
2. Copy a word first, then repeat check 1. Expected: Command+V afterwards still pastes your word.
3. In Notes, say "type a shopping list with milk, eggs and bread on separate lines" (or ask the
   assistant to). Expected: three lines.
4. With "Allow typing into terminals" on, ask for two lines in Terminal. Expected: one line, nothing
   run.

## Going to a line in VS Code (added 2026-12-08)

Works whenever a code editor is in front, with Code Mode on or off. SaySo presses the editor's Go
to Line key (ctrl+g; cmd+l in Xcode and JetBrains), waits until the cursor is in that box, then
types the number and Return, and puts the cursor at the end of the line. If the box does not
open, nothing is typed. The assistant is told what the line says, so a comment can be about it.

1. Code Mode off, a file of 50+ lines open, the cursor near the bottom. Say "scroll up to line
   43". Expected: line 43 in view (VS Code puts it in the middle when it was off screen), no box
   left open, nothing typed.
2. Say "write a comment on line 32 saying what this line does". Expected: a comment about line
   32's code at the end of line 32, after two spaces; the code is untouched.
3. Say "change line 12 to return 0;". Expected: line 12's code replaced, its indent kept, line 13
   still on its own line.
4. Open quick open (cmd+p) yourself, then say "go to line 5". Expected: either line 5, or a message
   that the Go to Line box did not open, with nothing typed in the file.
