// Solve view: editor, autosave, countdown, Run/Submit with live status, and history.
// All text from the server (program output, verdicts) is inserted with textContent, never innerHTML.
(function () {
  "use strict";
  var cfg = window.SOLVE;
  var state = JSON.parse(document.getElementById("editor-state").textContent);
  var codes = {};
  Object.keys(state.starters).forEach(function (lang) {
    codes[lang] = Object.prototype.hasOwnProperty.call(state.drafts, lang) ? state.drafts[lang] : state.starters[lang];
  });
  var language = state.language;
  var select = document.getElementById("language");
  var saveStatus = document.getElementById("save-status");
  var resultBox = document.getElementById("result");
  var historyBox = document.getElementById("history");
  var buttons = [document.getElementById("run-btn"), document.getElementById("submit-btn")];
  select.value = language;

  var MODES = { python: "python", cpp: "text/x-c++src", javascript: "javascript" };
  var textarea = document.getElementById("code");
  textarea.value = codes[language] || "";
  var editor = null;
  if (window.CodeMirror) {
    editor = window.CodeMirror.fromTextArea(textarea, {
      lineNumbers: true, matchBrackets: true, indentUnit: 4, mode: MODES[language], readOnly: !cfg.active,
      extraKeys: { Tab: function (cm) { cm.replaceSelection("    "); } }
    });
  }
  function getCode() { return editor ? editor.getValue() : textarea.value; }
  function setCode(text) { if (editor) { editor.setValue(text); } else { textarea.value = text; } }

  function post(url, body) {
    return fetch(url, {
      method: "POST", credentials: "same-origin", keepalive: true,
      headers: { "Content-Type": "application/json", "X-CSRFToken": cfg.csrf },
      body: JSON.stringify(body)
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (data) {
        if (!response.ok) { throw new Error(data.error || ("Request failed (" + response.status + ")")); }
        return data;
      });
    });
  }
  function get(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (response) {
      if (!response.ok) { throw new Error("Request failed (" + response.status + ")"); }
      return response.json();
    });
  }
  function el(tag, text, cls) {
    var node = document.createElement(tag);
    if (text !== undefined && text !== null) { node.textContent = String(text); }
    if (cls) { node.className = cls; }
    return node;
  }
  function badge(text, kind) { return el("span", text, "badge " + (kind || "")); }
  function block(label, text) {
    var box = el("div");
    box.appendChild(el("p", label, "label"));
    box.appendChild(el("pre", text));
    return box;
  }
  function showError(box, message) {
    var alert = el("div", null, "alert danger");
    alert.setAttribute("role", "alert");
    alert.appendChild(el("p", message));
    box.replaceChildren(alert);
  }
  // A row of headings and one row per item, in the same table the rest of the site uses.
  function tableOf(headings, rows) {
    var wrap = el("div", null, "table-wrap"), table = el("table"), head = el("tr");
    headings.forEach(function (text) { head.appendChild(el("th", text)); });
    table.createTHead().appendChild(head);
    var body = table.createTBody();
    rows.forEach(function (cells) {
      var tr = el("tr");
      cells.forEach(function (cell) {
        var td = el("td");
        if (cell instanceof Node) { td.appendChild(cell); } else { td.textContent = String(cell); }
        tr.appendChild(td);
      });
      body.appendChild(tr);
    });
    wrap.appendChild(table);
    return wrap;
  }

  // ------------------------------------------------------------ activity log (for the judge)
  // Records pastes into the editor, leaving/returning to the page (tab switch), clicking into another
  // window while the page stays visible, and leaving fullscreen. Only counts and lengths are sent,
  // never the pasted text. Events are batched and flushed every 10 seconds.
  var pendingEvents = [];
  function logEvent(kind, detail) {
    if (!cfg.active || pendingEvents.length >= 50) { return; }
    var event = { kind: kind };
    if (detail) { Object.keys(detail).forEach(function (key) { event[key] = detail[key]; }); }
    pendingEvents.push(event);
  }
  function flushEvents() {
    if (!pendingEvents.length || !cfg.urls.events) { return; }
    var batch = pendingEvents;
    pendingEvents = [];
    post(cfg.urls.events, { events: batch }).catch(function () { /* best effort: never disturb the student */ });
  }
  function pastedLength(event) {
    var data = event && event.clipboardData;
    return data ? (data.getData("text") || "").length : 0;
  }
  if (editor) {
    editor.on("paste", function (cm, event) { logEvent("paste", { length: pastedLength(event) }); });
  } else {
    textarea.addEventListener("paste", function (event) { logEvent("paste", { length: pastedLength(event) }); });
  }
  setInterval(flushEvents, 10000);
  document.addEventListener("visibilitychange", function () {
    logEvent(document.hidden ? "blur" : "focus");
    if (document.hidden) { flushEvents(); }
  });
  window.addEventListener("pagehide", flushEvents);
  // A window blur while the page is still visible means another window took the focus. A tab switch
  // also blurs the window, but then the page is hidden and visibilitychange has recorded it.
  var leftWindow = false;
  window.addEventListener("blur", function () {
    setTimeout(function () {
      if (!document.hidden && !document.hasFocus()) { leftWindow = true; logEvent("window_blur"); }
    }, 150);
  });
  window.addEventListener("focus", function () {
    if (leftWindow) { leftWindow = false; logEvent("window_focus"); }
  });
  // Fullscreen is optional: the student can enter it, and leaving it is recorded.
  var fullscreenButton = document.getElementById("fullscreen");
  if (fullscreenButton && document.fullscreenEnabled && cfg.active) {
    fullscreenButton.hidden = false;
    fullscreenButton.addEventListener("click", function () {
      if (document.fullscreenElement) { document.exitFullscreen(); } else { document.documentElement.requestFullscreen(); }
    });
    var wasFullscreen = false;
    document.addEventListener("fullscreenchange", function () {
      var now = Boolean(document.fullscreenElement);
      if (wasFullscreen && !now) { logEvent("fullscreen_exit"); }
      wasFullscreen = now;
      fullscreenButton.textContent = now ? "Leave full screen" : "Full screen";
    });
  }

  // ------------------------------------------------------------ autosave
  var saveTimer = null;
  var lastSaved = codes[language];
  function showSave(text, state) { saveStatus.textContent = text; saveStatus.dataset.state = state; }
  function saveNow() {
    clearTimeout(saveTimer);
    if (!cfg.active) { return Promise.resolve(); }
    var code = getCode();
    codes[language] = code;
    if (code === lastSaved) { return Promise.resolve(); }
    showSave("Saving...", "saving");
    var lang = language;
    return post(cfg.urls.draft, { language: lang, code: code }).then(function () {
      if (lang === language) { lastSaved = code; }
      showSave("Saved " + new Date().toLocaleTimeString(), "saved");
    }).catch(function (error) { showSave("Not saved: " + error.message, "error"); });
  }
  function scheduleSave() {
    clearTimeout(saveTimer);
    showSave("Unsaved changes", "changed");
    saveTimer = setTimeout(saveNow, 1000);
  }
  if (editor) { editor.on("change", scheduleSave); } else { textarea.addEventListener("input", scheduleSave); }
  window.addEventListener("beforeunload", function () {
    if (cfg.active && getCode() !== lastSaved) {
      saveNow();  // keepalive lets this finish after the page closes; autosave is the main mechanism
    }
  });

  select.addEventListener("change", function () {
    saveNow();
    language = select.value;
    lastSaved = codes[language];
    setCode(codes[language] || "");
    if (editor) { editor.setOption("mode", MODES[language]); }
  });

  // ------------------------------------------------------------ results
  // A hidden case arrives as its number and verdict only, so that is all there is to show.
  function renderCase(row) {
    var hidden = row.visibility === "hidden";
    var box = el(hidden ? "div" : "details", null, "case");
    var head = el(hidden ? "div" : "summary", null, "case-head");
    head.appendChild(el("span", "Case " + row.index));
    head.appendChild(badge(row.verdict_label, row.verdict));
    head.appendChild(el("span", row.visibility, "muted"));
    head.appendChild(el("span", hidden ? "details are hidden"
      : (row.time_ms === undefined ? "-" : row.time_ms) + " ms, " + (row.memory_kb === undefined ? "-" : row.memory_kb) + " KB", "meta"));
    box.appendChild(head);
    if (hidden) { return box; }
    var side = el("div", null, "side");
    if (row.input !== undefined) { side.appendChild(block("Input", row.input)); }
    if (row.expected_output !== undefined) { side.appendChild(block("Expected output", row.expected_output)); }
    side.appendChild(block("Your output", row.stdout || "(no output)"));
    if (row.stderr) { side.appendChild(block("Error output", row.stderr)); }
    box.appendChild(side);
    return box;
  }
  function renderSubmission(data) {
    var state = data.status === "finished" ? data.verdict : data.status;
    var banner = el("div", null, "verdict-banner " + state);
    banner.appendChild(el("strong", (data.kind === "run" ? "Run" : "Submission") + " #" + data.id));
    banner.appendChild(badge(data.verdict_label, state));
    if (data.status === "finished" && data.total) { banner.appendChild(el("span", data.passed + "/" + data.total + " passed", "mono")); }
    resultBox.replaceChildren(banner);
    if (data.compile_output) { resultBox.appendChild(block("Compiler output", data.compile_output)); }
    var opened = false;
    (data.cases || []).forEach(function (row) {
      var box = renderCase(row);
      // Open what the student needs first: the first case that failed, or their own custom input.
      if (!opened && box.tagName === "DETAILS" && row.verdict !== "AC" && row.verdict_label !== "Not run") { box.open = opened = true; }
      resultBox.appendChild(box);
    });
  }

  function poll(id) {
    get(cfg.urls.submission.replace(/0\/$/, id + "/")).then(function (data) {
      renderSubmission(data);
      if (data.status !== "finished") { setTimeout(function () { poll(id); }, 1000); } else { setBusy(false); loadHistory(); }
    }).catch(function (error) { showError(resultBox, error.message); setBusy(false); });
  }
  function setBusy(busy) { buttons.forEach(function (b) { b.disabled = busy || !cfg.active; }); }

  function send(kind) {
    setBusy(true);
    var body = { language: language, code: getCode() };
    if (kind === "run") { body.custom_input = document.getElementById("custom-input").value; }
    lastSaved = body.code;
    post(kind === "run" ? cfg.urls.run : cfg.urls.submit, body).then(function (data) {
      renderSubmission(data);
      if (kind === "submit") {
        var remaining = document.getElementById("remaining");
        remaining.textContent = Math.max(0, Number(remaining.textContent) - 1);
      }
      poll(data.id);
    }).catch(function (error) { showError(resultBox, error.message); setBusy(false); });
  }
  buttons[0].addEventListener("click", function () { send("run"); });
  buttons[1].addEventListener("click", function () {
    if (confirm("Submit this code for judging against all tests?")) { send("submit"); }
  });

  // ------------------------------------------------------------ AI hints (only if the test allows them)
  var hintButton = document.getElementById("hint-btn");
  var hintBox = document.getElementById("hints");
  function showHints(data) {
    hintBox.replaceChildren();
    var waiting = false;
    data.hints.forEach(function (hint, index) {
      waiting = waiting || hint.status === "pending";
      var text = hint.status === "done" ? hint.text
        : hint.status === "pending" ? "Writing a hint..." : "No hint could be written. This one was not counted.";
      hintBox.appendChild(el("p", "Hint " + (index + 1) + ": " + text, "hint"));
    });
    document.getElementById("hints-left").textContent = data.left;
    hintButton.disabled = !cfg.active || waiting || data.left === 0;
    if (waiting) { setTimeout(loadHints, 1500); }
  }
  function hintError(error) { hintBox.appendChild(el("p", error.message, "hint")); hintButton.disabled = !cfg.active; }
  function loadHints() { get(cfg.urls.hints).then(showHints).catch(hintError); }
  if (hintButton) {
    hintButton.addEventListener("click", function () {
      hintButton.disabled = true;
      post(cfg.urls.hints, { language: language, code: getCode() }).then(showHints).catch(hintError);
    });
    loadHints();
  }

  // ------------------------------------------------------------ history
  function loadHistory() {
    get(cfg.urls.history).then(function (data) {
      historyBox.replaceChildren();
      if (!data.submissions.length) { historyBox.appendChild(el("p", "Nothing yet.", "muted")); return; }
      historyBox.appendChild(tableOf(["#", "Type", "Language", "Verdict", "Passed", "When", ""], data.submissions.map(function (item) {
        var show = el("a", item.id);
        show.href = "#result";
        show.addEventListener("click", function (event) { event.preventDefault(); poll(item.id); });
        var details = "";
        if (item.kind === "submit") { details = el("a", "Details"); details.href = cfg.urls.page.replace("/0/", "/" + item.id + "/"); }
        return [show, item.kind + (item.is_auto ? " (auto)" : ""), item.language,
          badge(item.verdict_label, item.status === "finished" ? item.verdict : item.status),
          item.total ? item.passed + "/" + item.total : "-", new Date(item.created_at).toLocaleString(), details];
      })));
    }).catch(function () { historyBox.textContent = "Could not load history."; });
  }
  loadHistory();

  // ------------------------------------------------------------ countdown
  var countdown = document.getElementById("countdown");
  if (countdown && cfg.active) {
    // Counts down from the server's remaining seconds, so a wrong client clock does not matter.
    var end = performance.now() + Number(countdown.dataset.seconds) * 1000;
    var tick = function () {
      var left = Math.max(0, Math.round((end - performance.now()) / 1000));
      var h = Math.floor(left / 3600), m = Math.floor((left % 3600) / 60), s = left % 60;
      countdown.textContent = (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s).padStart(2, "0");
      countdown.className = left <= 300 ? "low" : "";
      if (left > 0) { setTimeout(tick, 500); return; }
      setBusy(true);
      showSave("Time is up. Submitting your latest saved code...", "saving");
      // The server also finalizes on its own at the deadline; this just makes it immediate.
      saveNow().finally(function () {
        cfg.active = false;
        var form = document.createElement("form");
        form.method = "post"; form.action = cfg.urls.finish;
        var token = document.createElement("input");
        token.type = "hidden"; token.name = "csrfmiddlewaretoken"; token.value = cfg.csrf;
        form.appendChild(token);
        document.body.appendChild(form);
        form.submit();
      });
    };
    tick();
  }
})();
