"use strict";
// Draws the settings sent by SaySo and sends changes back. All names and paths are
// set with textContent, never as markup.
(() => {
  let state = null;
  let current = "listening";
  let appFilter = "";
  const page = document.getElementById("page");
  const banner = document.getElementById("banner");
  const tabs = document.getElementById("tabs");

  const send = (message) =>
    window.webkit.messageHandlers.sayso.postMessage(JSON.stringify(message));
  const set = (key, value) => send({ type: "set", key, value });

  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) {
      if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
      else if (name in node) node[name] = value;
      else node.setAttribute(name, value);
    }
    node.append(...children.filter((child) => child !== null && child !== undefined));
    return node;
  }

  const row = (title, detail, control) =>
    el("div", { className: "row" },
      el("div", { className: "what" }, title,
        detail ? el("small", { textContent: detail, title: detail }) : null),
      control);
  const group = (...rows) => el("div", { className: "group" }, ...rows);
  const empty = (text) => el("div", { className: "empty", textContent: text });
  const heading = (text) => el("h2", { textContent: text });
  const button = (label, onclick, extra = "") =>
    el("button", { type: "button", className: `act ${extra}`, textContent: label, onclick });
  const hint = (text) => el("p", { className: "hint", textContent: text });
  const says = (...phrases) => el("p", { className: "says" },
    ...phrases.map((phrase) => el("span", { className: "phrase", textContent: `“${phrase}”` })));
  const remove = (label, onclick) =>
    el("button", { type: "button", className: "quiet", textContent: "Remove",
      "aria-label": `Remove ${label}`, onclick });

  function toggle(id, checked, label, onchange, disabled = false) {
    return el("input", {
      type: "checkbox", role: "switch", id, checked, disabled, "aria-label": label,
      onchange: (event) => onchange(event.target.checked),
    });
  }
  const switchRow = (key, title, detail) =>
    row(title, detail, toggle(key, state.settings[key], title, (on) => set(key, on)));

  function slider(key, title, detail, step, format, preview) {
    const [min, max] = state.ranges[key];
    const value = el("span", { className: "value", textContent: format(state.settings[key]) });
    const input = el("input", {
      type: "range", id: key, min, max, step, value: state.settings[key], "aria-label": title,
      oninput: (event) => {
        const number = Number(event.target.value);
        value.textContent = format(number);
        if (preview) preview(number);
      },
      onchange: (event) => set(key, Number(event.target.value)),
    });
    return row(title, detail, el("div", { className: "slide" }, input, value));
  }

  function choose(key, title, detail, options) {
    const select = el("select", {
      id: key, "aria-label": title, onchange: (event) => set(key, event.target.value),
    }, ...options.map(([value, label]) => el("option", { value, textContent: label })));
    select.value = state.settings[key];
    return row(title, detail, select);
  }

  const seconds = (n) => `${Number(n.toFixed(2))} s`;

  function timeline() {
    const hold = state.settings.listen_mode === "hold";
    const bars = [30, 55, 90, 60, 100, 45, 75, 35, 85, 50, 65, 28];
    const speech = el("div", { className: "speech", "aria-hidden": "true" },
      ...bars.map((height) => el("i", { style: `height:${height}%` })));
    const gap = el("div", { className: "gap" });
    const quiet = el("div", { className: "quiet" });
    const note = el("p");
    const draw = (pause, limit) => {
      gap.style.flex = `0 0 ${8 + pause * 5}%`;
      gap.textContent = hold ? "let go" : `${seconds(pause)} pause`;
      quiet.textContent = hold ? `${seconds(limit)} at most` : `off after ${seconds(limit)}`;
      note.textContent = hold
        ? "Hold right Option, speak, then let go. SaySo runs what you said."
        : "Tap right Option and speak. Each pause runs what you said, then SaySo keeps " +
          "listening until you tap again or stay quiet.";
    };
    const box = el("div", { className: "timeline" },
      el("div", { className: "track" }, speech, gap,
        el("div", { className: "runs", textContent: "runs" }), quiet),
      note);
    draw(state.settings.pause_s, state.settings.max_recording_s);
    return { box, draw };
  }

  function listening() {
    const line = timeline();
    const s = state.settings;
    let pause = s.pause_s;
    let limit = s.max_recording_s;
    return [
      line.box,
      heading("Timers"),
      group(
        slider("pause_s", "Pause before running", "Longer if SaySo cuts you off", 0.25, seconds,
          (n) => { pause = n; line.draw(pause, limit); }),
        slider("max_recording_s", "Stop listening after", "Silence, or one long recording", 5,
          seconds, (n) => { limit = n; line.draw(pause, limit); }),
        switchRow("smart_pause", "Smart pause",
          "Runs short commands sooner and waits longer when a sentence sounds unfinished. Off: always waits the pause above")),
      heading("How you talk to it"),
      group(
        choose("listen_mode", "Right Option key", null,
          [["toggle", "Tap to start and stop"], ["hold", "Hold while speaking"]]),
        choose("language", "Language you speak", "Needs the matching dictation language",
          [["en-US", "English (US)"], ["en-GB", "English (UK)"], ["en-IN", "English (India)"],
            ["en-AU", "English (Australia)"]]),
        switchRow("custom_speech_model", "Tuned speech for your apps",
          "Experiment: teaches Apple’s recogniser your app and site names. English (US) only"),
        switchRow("whisper_speech", "Whisper for the final words",
          "Sends each finished command’s audio to your assistant service’s whisper. Better with file names; adds about half a second. Audio leaves this Mac")),
    ];
  }

  function apps() {
    const list = el("div", { className: "group" });
    const draw = () => {
      const wanted = appFilter.trim().toLowerCase();
      const shown = state.apps.filter((app) => app.name.toLowerCase().includes(wanted));
      list.replaceChildren(...shown.map((app) => {
        const blockedByCode = app.script && state.settings.block_code_run;
        const on = app.allowed && !app.terminal && !blockedByCode;
        const detail = app.terminal
          ? (state.settings.allow_terminal_typing ? "Only words you say, set under Safety" : "Never typed into")
          : blockedByCode ? "Off while running code is blocked" : null;
        const use = toggle(`app-${app.bundle_id}`, on, `Let SaySo use ${app.name}`,
          (allowed) => send({ type: "app", bundle_id: app.bundle_id, allowed }),
          app.terminal || blockedByCode);
        // A quiet text option, only for apps in use: typing with no text field in view.
        const page = on ? el("button", {
          type: "button", className: `option${app.page ? " on" : ""}`,
          textContent: app.page ? "Types on the page" : "Type on the page",
          "aria-pressed": String(Boolean(app.page)),
          title: "For pages with no text field in view, such as some web editors",
          onclick: () => send({ type: "typing_app", bundle_id: app.bundle_id, allowed: !app.page }),
        }) : null;
        return row(app.name, detail, el("div", { className: "controls" }, page, use));
      }));
      if (!shown.length) list.append(empty("No app has that name."));
    };
    const search = el("input", {
      type: "search", id: "app-search", className: "finder", placeholder: "Find an app",
      value: appFilter, "aria-label": "Find an app",
      oninput: (event) => { appFilter = event.target.value; draw(); },
    });
    draw();
    return [search, list];
  }

  function folders() {
    const rows = state.folders.map((folder) =>
      row(`“${folder.name}”`, folder.path,
        remove(folder.name, () => send({ type: "remove_folder", name: folder.name }))));
    return [
      group(...(rows.length ? rows
        : [empty("No folders yet. Add one, then say “open” and its name.")])),
      el("div", { className: "adder" },
        button("Add folder…", () => send({ type: "add_folder" }), "main")),
      says("open projects folder", "open keys dot py in VS Code", "make a new folder called test in projects",
        "rename test to demo", "move it to the trash", "undo that", "what's in projects"),
      hint("SaySo opens and changes files only inside these folders. It never deletes for good: " +
        "“trash” uses the Trash, and “undo that” puts things back."),
    ];
  }

  function adder(fields, label, build) {
    const inputs = fields.map(([id, placeholder]) =>
      el("input", { type: "text", id, placeholder, "aria-label": placeholder }));
    return el("form", {
      className: "adder",
      onsubmit: (event) => { event.preventDefault(); send(build(inputs.map((i) => i.value))); },
    }, ...inputs, el("button", { type: "submit", className: "act main", textContent: label }));
  }

  function words() {
    const sites = state.sites.map((site) =>
      row(`“${site.name}”`, site.url,
        remove(site.name, () => send({ type: "remove_site", id: site.id }))));
    const names = state.aliases.map((alias) =>
      row(`“${alias.spoken}”`, `opens ${alias.app}`,
        remove(alias.spoken, () => send({ type: "remove_alias", spoken: alias.spoken }))));
    return [
      heading("Websites"),
      group(...(sites.length ? sites : [empty("No websites saved yet.")])),
      adder([["site-name", "Name you will say"], ["site-url", "Address, such as example.com"]],
        "Add website", ([name, url]) => ({ type: "add_site", name, url })),
      heading("Nicknames for apps"),
      group(...(names.length ? names : [empty("No nicknames yet.")])),
      adder([["alias-spoken", "What you say"], ["alias-app", "The app’s real name"]],
        "Add nickname", ([spoken, app]) => ({ type: "add_alias", spoken, app })),
      ...learned(),
    ];
  }

  function learned() {
    const rows = state.lessons.map((lesson) =>
      row(`“${lesson.heard}” → ${lesson.meant}`, null,
        remove(lesson.heard, () => send({ type: "remove_lesson", heard: lesson.heard }))));
    const keep = group(switchRow("learn_corrections", "Learn from “no, I meant …”",
      "After SaySo mishears a name. Never used for quitting"));
    keep.style.marginBottom = "14px";
    const nothing = state.lessons_warning || "Nothing learned yet.";
    return [
      heading("Learned from your corrections"),
      keep,
      group(...(rows.length ? rows : [empty(nothing)])),
      rows.length ? el("div", { className: "adder" },
        button("Forget all", () => send({ type: "clear_lessons" }))) : null,
    ];
  }

  let routineName = "";

  function shortcuts() {
    const routines = state.routines.map((item) =>
      row(`“${item.name}”`, item.steps.join(", "),
        remove(item.name, () => send({ type: "remove_routine", name: item.name }))));
    const name = el("input", {
      type: "text", id: "routine-name", placeholder: "Name you will say", value: routineName,
      "aria-label": "Name you will say", oninput: (event) => { routineName = event.target.value; },
    });
    const steps = el("input", {
      type: "text", id: "routine-steps", "aria-label": "What it opens",
      placeholder: "Opens, such as slack, notes, projects folder",
    });
    const form = el("form", {
      className: "adder",
      onsubmit: (event) => {
        event.preventDefault();
        send({ type: "add_routine", name: name.value, steps: steps.value });
        routineName = "";
      },
    }, name, steps, el("button", { type: "submit", className: "act main", textContent: "Add" }));
    const ideas = state.suggestions.map((idea) =>
      row(`“${idea.phrase}”`, `${idea.times} times, ${idea.tokens.toLocaleString()} tokens`,
        button("Make a shortcut", () => { routineName = idea.phrase.split(" ").slice(0, 4).join(" "); draw();
          document.getElementById("routine-steps")?.focus(); })));
    return [
      group(...(routines.length ? routines
        : [empty(state.routines_warning || "No shortcuts yet. One name can open apps, websites and folders together.")])),
      form,
      says("work setup", "save this setup as work setup", "forget the work setup routine"),
      routines.length ? el("div", { className: "adder" },
        button("Forget all", () => send({ type: "clear_routines" }))) : null,
      ...snippets(),
      ...clockTimers(),
      ...(ideas.length ? [
        heading("Said often"),
        hint("Each of these costs a model call. Make one a shortcut if it only opens things."),
        group(...ideas),
      ] : []),
    ];
  }

  function clockTimers() {
    return [
      heading("Timers, reminders and events"),
      group(
        switchRow("reminders_app", "Add reminders to Reminders",
          "“remind me to call mom tomorrow at 5” goes to the Reminders app"),
        switchRow("clock_timers", "Send timers to Clock",
          "“set a timer for 20 minutes” runs your SaySo Timer shortcut")),
      says("make an event called dentist tomorrow at 3", "add lunch with Sam to my calendar friday 1 to 2pm",
        "undo that"),
      hint("Events go straight into Calendar; SaySo may add events but never reads your calendar. " +
        "For Clock, make the shortcut once in the Shortcuts app: click +, name it SaySo Timer, add " +
        "Start Timer, set its length to Shortcut Input in seconds, then add Open App with Clock."),
    ];
  }

  function snippets() {
    const rows = state.snippets.map((item) =>
      row(`“${item.name}”`, item.text,
        remove(item.name, () => send({ type: "remove_snippet", name: item.name }))));
    return [
      heading("Snippets"),
      group(...(rows.length ? rows
        : [empty(state.snippets_warning || "No snippets yet. Save text you type often.")])),
      adder([["snippet-name", "Name, such as address"], ["snippet-text", "The text it types"]],
        "Add", ([name, text]) => ({ type: "add_snippet", name, text })),
      says("type my address", "paste the signature snippet"),
    ];
  }

  function safety() {
    return [
      group(
        switchRow("block_permanent_delete", "Block permanent delete",
          "Empty Trash and delete-immediately"),
        switchRow("block_code_run", "Block running code",
          "Run commands in editors, Shortcuts and Automator"),
        switchRow("saved_sites_only", "Only open saved websites",
          "For links the assistant picks. Searches still work"),
        switchRow("screen_reading", "Let the assistant read the screen",
          "Window text and the selection go to your model")),
      heading("Code and terminals"),
      group(
        switchRow("code_mode", "Code Mode",
          "Everything you say goes to the assistant, briefed for coding. Or say “code mode on”"),
        switchRow("allow_terminal_typing", "Type into terminals",
          "Only words you say. Return only on “press enter”")),
      heading("Copying"),
      group(
        switchRow("clipboard_history", "Remember recent copies",
          "Last 10 copies, on this Mac only. Applies after reopening SaySo")),
      hint("Password fields and force quit are always blocked. Apps can have other ways to do " +
        "the same thing, so these are guards, not guarantees."),
    ];
  }

  function assistant() {
    const model = state.model;
    return [
      group(
        switchRow("agent_enabled", "Use the AI assistant",
          "Off: only built-in commands, nothing sent anywhere"),
        row("Model", model.ready ? model.name : "Not set up",
          el("span", { className: model.ready ? "" : "tag",
            textContent: model.ready ? "Key in Keychain" : "No key" }))),
      heading("Limits for one command"),
      group(
        slider("agent_max_tool_calls", "Steps it may take", null, 1, String),
        slider("agent_command_timeout_s", "Give up after", null, 5, seconds),
        slider("scroll_pixels", "Scroll distance", "For “scroll up” and “scroll down”", 100,
          (n) => `${n} px`)),
    ];
  }

  function screen() {
    return [
      group(
        choose("overlay_position", "Listening panel", "Where the floating panel appears",
          [["bottom", "Bottom of the screen"], ["top", "Top of the screen"]]),
        slider("result_linger_s", "Keep results on screen", null, 1, seconds)),
      group(
        choose("token_display", "Token count", "Today’s total, updated as SaySo works",
          [["off", "Off"], ["menu_bar", "In the menu bar"],
           ["menu_bar_and_panel", "Menu bar and a corner panel"]])),
      group(
        switchRow("speak_results", "Say results aloud",
          "A short line like “Opened Notes.” Never your words or the screen")),
    ];
  }

  function privacy() {
    return [
      heading("Permissions"),
      group(...state.permissions.map((p) =>
        row(p.title, p.why, p.granted
          ? el("span", { textContent: "Allowed" })
          : button(p.action, () => send({ type: "permission", name: p.name }), "main")))),
      heading("What is kept"),
      group(
        row("Save test transcripts", "What SaySo heard, on this Mac. Off again after quitting",
          toggle("transcripts", state.transcripts, "Save test transcripts",
            (on) => send({ type: "transcripts", on }))),
        row("Saved transcripts", null,
          button("Delete", () => send({ type: "delete_transcripts" }))),
        row("Event log", "Timings and action names, never your words",
          button("Open folder", () => send({ type: "open_logs" })))),
    ];
  }

  const count = (n) => n.toLocaleString();
  const RESULTS = {
    ok: "Done", failed: "Failed", asked: "Asked you", refused: "Not done", stopped: "Stopped",
  };

  function spent(title, used) {
    return row(title,
      `${count(used.input)} sent, ${count(used.output)} received, ` +
        `${count(used.requests)} model requests`,
      el("span", { className: "value", textContent: `${count(used.total)} tokens` }));
  }

  function history() {
    const entries = state.history.map((entry) => {
      const detail = [
        new Date(entry.at).toLocaleString(),
        RESULTS[entry.result] || entry.result,
        entry.steps.join(", ").replaceAll("_", " "),
      ].filter(Boolean).join(" · ");
      return row(entry.heard, detail,
        el("span", { className: "value",
          textContent: entry.tokens ? `${count(entry.tokens)} tokens` : "no tokens" }));
    });
    const keep = group(switchRow("keep_history", "Keep command history",
      "What you said and how it went, on this Mac only"));
    keep.style.marginBottom = "14px";
    return [
      heading("Tokens used by the assistant"),
      group(spent("Today", state.usage.today), spent("Last 7 days", state.usage.week),
        spent("Since counting began", state.usage.all)),
      hint("As reported by your model service. Built-in commands use none."),
      heading("Recent commands"),
      keep,
      group(...(entries.length ? entries : [empty("No commands yet.")])),
      entries.length ? el("div", { className: "adder" },
        button("Clear history", () => send({ type: "clear_history" }))) : null,
    ];
  }

  const PAGES = [
    ["listening", "Listening", "Timers and how you start talking.", listening],
    ["apps", "Apps", "SaySo only touches apps that are switched on.", apps],
    ["folders", "Folders", "Folders you can open and organise by voice.", folders],
    ["words", "Websites & names", "Words SaySo should know.", words],
    ["shortcuts", "Shortcuts", "One name for several things, and text you type often.", shortcuts],
    ["safety", "Safety", "What SaySo will not do, whoever asks.", safety],
    ["assistant", "Assistant", "The AI for anything beyond built-in commands.", assistant],
    ["screen", "Appearance", "The floating panel and spoken results.", screen],
    ["history", "History", "What you asked for, and what it cost.", history],
    ["privacy", "Privacy", "Permissions and what stays on your Mac.", privacy],
  ];

  function draw() {
    if (!state) return;
    const focused = document.activeElement && document.activeElement.id;
    const scroller = page.parentElement;
    const top = scroller.scrollTop;
    const [, title, lead, build] = PAGES.find(([id]) => id === current);
    tabs.replaceChildren(...PAGES.map(([id, label]) => el("button", {
      type: "button", role: "tab", id: `tab-${id}`, textContent: label,
      "aria-selected": String(id === current),
      onclick: () => {
        current = id;
        draw();
        scroller.scrollTop = 0;
        send({ type: "ready" }); // fetch what has happened since the page was drawn
      },
    })));
    const message = state.locked || state.error;
    banner.hidden = !message;
    banner.textContent = message;
    page.setAttribute("aria-labelledby", `tab-${current}`);
    page.replaceChildren(
      el("h1", { textContent: title }), el("p", { className: "lead", textContent: lead }),
      ...build().filter(Boolean));
    scroller.scrollTop = top;
    if (focused) document.getElementById(focused)?.focus();
  }

  window.sayso = {
    render(next) { state = next; draw(); },
    open(id) { current = id; draw(); },
  };
})();
