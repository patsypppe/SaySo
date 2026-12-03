# Checks: other wording through your model (for the owner)

## Set up

1. Put `API_KEY`, `API_BASE_URL` and `MODEL` in `.env`.
2. Build: `./packaging/build_dev_app.sh`
3. Save the settings with the app itself, so macOS lets SaySo read the key later:

   ```text
   dist/SaySo.app/Contents/MacOS/SaySo import-env .env
   ```

4. After a rebuild without the `SaySo Local` certificate, allow Input Monitoring and
   Accessibility again (see `milestone-2.md`). If macOS asks whether SaySo may use the
   Keychain item, choose **Always Allow**.

## Try it

- [ ] "Take me to my third tab"
- [ ] "Jump over to the tab on the right"
- [ ] "Get rid of this tab"
- [ ] "Bring Notes to the front"
- [ ] "Look up cheap flights to Boston on Google"
- [ ] "Next tab" still runs at once (no "Thinking…")

## Must do nothing

- [ ] "Send an email to my professor"
- [ ] "Write a message saying I'll be late" (SaySo never types words you did not say as
      a "type" command)
- [ ] "Open Chrome and then go to the second tab"
- [ ] Turn Wi-Fi off and say "take me to my third tab": it says it cannot reach the model.
      "Next tab" still works.
- [ ] Say "take me to my third tab" and tap right Option while it says "Thinking…": it
      stops and nothing happens.

## Write down

- What you said that it got wrong, and what it did:
- Did the delay feel acceptable?

## Privacy

Only wording that is not an exact command is sent, with your installed app names and saved
site names, to the address in `API_BASE_URL`. No screen content is sent. The log records
no words.
