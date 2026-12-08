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
          "Experiment: teaches Apple’s recogniser your app and site names. English (US) only")),
    ];
  }

  function apps() {
    const list = el("div", { className: "group" });
    const draw = () => {
      const wanted = appFilter.trim().toLowerCase();
      const shown = state.apps.filter((app) => app.name.toLowerCase().includes(wanted));
      list.replaceChildren(...shown.map((app) => {
        const blockedByCode = app.script && state.settings.block_code_run;
        const detail = app.terminal ? "Terminal: SaySo never types or presses keys here"
          : blockedByCode ? "Off while running code is blocked" : null;
        const use = toggle(`app-${app.bundle_id}`, app.allowed && !app.terminal && !blockedByCode,
          `Let SaySo use ${app.name}`,
          (allowed) => send({ type: "app", bundle_id: app.bundle_id, allowed }),
          app.terminal || blockedByCode);
        const page = app.terminal ? null : button(
          app.page ? "Types on the page" : "Type on the page",
          () => send({ type: "typing_app", bundle_id: app.bundle_id, allowed: !app.page }),
          app.page ? "main" : "");
        return row(app.name, detail || (app.page ? "SaySo types on the page here, with no text field in view" : null),
          el("div", { style: "display:flex;gap:12px;align-items:center" }, page, use));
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
        button("Remove", () => send({ type: "remove_folder", name: folder.name }))));
    return [
      group(...(rows.length ? rows
        : [empty("No folders yet. Add one, then say “open” and its name.")])),
      el("div", { className: "adder" },
        button("Add folder…", () => send({ type: "add_folder" }), "main")),
      el("p", { className: "lead", style: "margin-top:14px", textContent:
        "Say “open projects folder” or “open projects in VS Code”. Say “open keys dot py in " +
        "VS Code” to open a file inside these folders. SaySo opens only these by name. To stop " +
        "it browsing elsewhere in Finder, switch Finder off under Apps." }),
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
        button("Remove", () => send({ type: "remove_site", id: site.id }))));
    const names = state.aliases.map((alias) =>
      row(`“${alias.spoken}”`, `opens ${alias.app}`,
        button("Remove", () => send({ type: "remove_alias", spoken: alias.spoken }))));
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
        button("Remove", () => send({ type: "remove_lesson", heard: lesson.heard }))));
    const keep = group(switchRow("learn_corrections", "Learn from “no, I meant …”",
      "Say it after SaySo mishears a name. Never used for quitting"));
    keep.style.marginBottom = "14px";
    const nothing = state.lessons_warning || "Nothing learned yet.";
    return [
      heading("Learned from your corrections"),
      keep,
      group(...(rows.length ? rows : [empty(nothing)])),
      el("div", { className: "adder" },
        button("Forget all", () => send({ type: "clear_lessons" }))),
    ];
  }

  function safety() {
    return [
      group(
        switchRow("block_permanent_delete", "Block permanent delete",
          "Empty Trash and delete-immediately keys, menus and buttons"),
        switchRow("block_code_run", "Block running code",
          "Run and Terminal commands in editors, Shortcuts and Automator"),
        switchRow("saved_sites_only", "Only open saved websites",
          "For links the assistant chooses. Google searches still work"),
        switchRow("screen_reading", "Let the assistant read the screen",
          "Window text, title and selected text go to your model. Off means more guessing")),
      el("p", { className: "lead", style: "margin-top:14px", textContent:
        "These blocks are not airtight: apps can have other ways to do the same thing. " +
        "Password fields, terminals and force quit are always blocked." }),
    ];
  }

  function assistant() {
    const model = state.model;
    return [
      group(
        switchRow("agent_enabled", "Use the AI assistant",
          "Off means only the built-in commands work, and nothing is sent anywhere"),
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
        choose("token_display", "Token count", "Today’s tokens stay visible and tick up as SaySo works",
          [["off", "Off"], ["menu_bar", "In the menu bar"],
           ["menu_bar_and_panel", "Menu bar and a corner panel"]])),
      group(
        switchRow("speak_results", "Say results aloud",
          "A short sentence such as “Opened keys.py in Visual Studio Code.” Never your words or " +
          "anything from the screen. Listening restarts when it finishes; tap to cut it short")),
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
      el("p", { className: "lead", style: "margin-top:14px", textContent:
        "Counted from what your model service reports. Built-in commands use none." }),
      heading("Recent commands"),
      keep,
      group(...(entries.length ? entries : [empty("No commands yet.")])),
      el("div", { className: "adder" },
        button("Clear history", () => send({ type: "clear_history" }))),
    ];
  }

  const PAGES = [
    ["listening", "Listening", "Timers and how you start talking.", listening],
    ["apps", "Apps", "SaySo only touches apps that are switched on.", apps],
    ["folders", "Folders", "Folders you can open by saying their name.", folders],
    ["words", "Websites & names", "Words SaySo should know.", words],
    ["safety", "Safety", "What SaySo must not do, whoever asks.", safety],
    ["assistant", "Assistant", "The AI that handles everything beyond built-in commands.",
      assistant],
    ["screen", "Appearance", "The floating panel.", screen],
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
      ...build());
    scroller.scrollTop = top;
    if (focused) document.getElementById(focused)?.focus();
  }

  window.sayso = {
    render(next) { state = next; draw(); },
    open(id) { current = id; draw(); },
  };
})();
