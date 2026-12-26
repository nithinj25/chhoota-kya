"use strict";

const MAX_SECONDS = 28;
const COLOUR_WORDS = { none: "Not started", red: "Gap found", grey: "Not checked", blue: "Please confirm", yellow: "Minor gap", green: "All covered" };
const RESULT = {
  SAID: ["✓", "Said"],
  MISSED: ["!", "Not mentioned"],
  WRONG: ["≠", "Does not match what you said"],
  UNSURE: ["?", ""],
  NOT_CHECKED: ["–", "Could not be checked"],
};
const SHORTEST_CLIP = 700; // ms; a double tap on the big button must not end the recording
const EXAMPLES = {
  1: "Lakshmi, knee surgery aagide, fall risk ide",
  2: "Imran, appendix pain, IV fluids nadeetide",
  3: "Mary, pneumonia patient, oxygen nadeetide",
  4: "Ramesh, sugar patient, drip nadeetide",
};

let beds = [], left = 0, currentId = null, busy = "";
let recorder = null, tick = null, recordingSince = 0;
let focusId = "", resetArmed = false;
const extra = {};        // per bed: { reminder, audio, seconds, suggestions, showRecord, draft, edit, failed, version }
const voice = new Audio();

const $ = (id) => document.getElementById(id);
const current = () => beds.find((b) => b.id === currentId);
const ex = (id = currentId) => (extra[id] ??= {});

/** Build an element. Text always goes in as text, never as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

async function api(path, options = {}) {
  let response;
  try {
    response = await fetch("/api/" + path, options);
  } catch {
    throw new Error("No connection to the server. Check your internet and try again.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : "Something went wrong. Please try again.");
    error.status = response.status;
    throw error;
  }
  return data;
}
const post = (path, body) => api(path, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}),
});

function notify(message) {
  $("notice").textContent = message || "";
  $("notice").hidden = !message;
  if (message) show($("notice"));
}

/** On a phone the news is often above the screen, so bring it into view. */
function show(node) {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  requestAnimationFrame(() => node.scrollIntoView({ block: "start", behavior: calm ? "auto" : "smooth" }));
}

function keep(bed) {
  ex(bed.id).version = (ex(bed.id).version || 0) + 1; // makes any reminder still on its way out of date
  beds = beds.map((b) => (b.id === bed.id ? bed : b));
}

/** Run one action at a time, showing `label` while it works. */
async function run(label, action) {
  if (busy) return;
  busy = label;
  notify("");
  render();
  try {
    await action();
  } catch (error) {
    if (error.status === 401) await startAgain();
    else notify(error.message);
  } finally {
    busy = "";
    render();
  }
}

/* Checking */

function unlockVoice() {
  // Phones only allow sound that starts from a tap, so play a moment of silence now.
  voice.src = silence;
  voice.play().catch(() => {});
}

const silence = URL.createObjectURL((() => {
  const samples = 800, bytes = new Uint8Array(44 + samples).fill(128), view = new DataView(bytes.buffer);
  const word = (at, text) => [...text].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  word(0, "RIFF"); view.setUint32(4, 36 + samples, true); word(8, "WAVEfmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, 8000, true); view.setUint32(28, 8000, true); view.setUint16(32, 1, true);
  view.setUint16(34, 8, true); word(36, "data"); view.setUint32(40, samples, true);
  return new Blob([bytes], { type: "audio/wav" });
})());

async function checkClip(form) {
  const id = currentId, started = performance.now(), spoken = form.has("audio");
  let data;
  try {
    data = await api(`beds/${id}/clip`, { method: "POST", body: form });
  } catch (error) {
    // Keep the recording when sending it again could work.
    ex(id).failed = spoken && (!error.status || error.status === 409 || error.status >= 500) ? form : null;
    throw error;
  }
  Object.assign(ex(id), { seconds: (performance.now() - started) / 1000, suggestions: null, failed: null });
  if (!spoken) ex(id).draft = "";
  left -= 1;
  keep(data.bed);
  announce(data.bed);
  remind(id);
}

function announce(bed) {
  $("status").textContent = `Bed ${bed.bed}, ${bed.name}: ${COLOUR_WORDS[bed.colour]}.`;
  if (bed.id === currentId) show($("ward"));
}

/** Runs on its own, so the card never waits for the voice. */
async function remind(id) {
  Object.assign(ex(id), { reminder: null, audio: null });
  if (beds.find((b) => b.id === id)?.colour !== "red") return;
  const { version } = ex(id);
  try {
    const { text, audio } = await api(`beds/${id}/speech`);
    if (ex(id).version !== version) return; // the card has changed since
    Object.assign(ex(id), { reminder: text, audio });
    if (id === currentId) {
      render();
      playReminder();
    }
  } catch { /* the gaps are already on screen */ }
}

function playReminder() {
  if (!ex().audio || recorder || busy) return;
  voice.src = "data:audio/mpeg;base64," + ex().audio;
  voice.play().catch(() => {});
}

function sendTyped() {
  const text = (ex().draft || "").trim();
  if (!text) return notify("Type the handover first.");
  unlockVoice();
  const form = new FormData();
  form.append("text", text);
  run("Checking what was said", () => checkClip(form));
}

const recheck = (clip, text) => run("Checking again", async () => {
  const id = currentId;
  const data = await post(`beds/${id}/clips/${clip.id}/recheck`, { text });
  left -= 1;
  Object.assign(ex(id), { suggestions: null, edit: null });
  keep(data.bed);
  announce(data.bed);
  remind(id);
});

const confirmFact = (fact) => run("Saving", async () => {
  const id = currentId;
  keep((await post(`beds/${id}/confirm`, { fact_id: fact.id })).bed);
  Object.assign(ex(id), { reminder: null, audio: null });
  voice.pause();
});

/* Recording */

async function startRecording() {
  if (busy || recorder) return;
  notify("");
  unlockVoice(); // here too, because a recording that stops by itself has no second tap
  const typeInstead = "Type the handover in the box instead.";
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    return notify("This browser cannot record here. " + typeInstead);
  }
  busy = "Waiting for the microphone";
  render();
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch {
    busy = "";
    render();
    return notify("The microphone is blocked or missing. " + typeInstead);
  }
  busy = "";
  const mimeType = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].find((t) => MediaRecorder.isTypeSupported(t));
  const chunks = [];
  recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
  recorder.ondataavailable = (event) => event.data.size && chunks.push(event.data);
  recorder.onstop = () => {
    const type = recorder.mimeType || mimeType || "audio/webm";
    clearInterval(tick);
    stream.getTracks().forEach((track) => track.stop());
    recorder = null;
    const form = new FormData();
    form.append("audio", new Blob(chunks, { type }), "clip");
    run("Listening back and checking", () => checkClip(form));
  };
  voice.pause();
  recorder.start();
  const began = recordingSince = performance.now();
  render();
  tick = setInterval(() => {
    const seconds = (performance.now() - began) / 1000;
    const bar = document.querySelector(".bar i");
    if (bar) bar.style.width = Math.min(100, (seconds / MAX_SECONDS) * 100) + "%";
    if (seconds >= MAX_SECONDS && recorder?.state === "recording") recorder.stop();
  }, 200);
}

function stopRecording() {
  if (recorder?.state !== "recording" || performance.now() - recordingSince < SHORTEST_CLIP) return;
  unlockVoice();
  recorder.stop();
}

/* Learning new facts */

const findNew = () => run("Looking for anything new", async () => {
  const id = currentId;
  const { suggestions } = await post(`beds/${id}/suggest`);
  left -= 1;
  ex(id).suggestions = suggestions.map((s) => ({ ...s, chosen: false, critical: s.was_critical }));
});

const saveNew = () => run("Saving", async () => {
  const id = currentId;
  const items = ex(id).suggestions.filter((s) => s.chosen).map((s) => ({
    action: s.action, fact_id: s.fact_id, text: s.text, quote: s.quote,
    importance: s.critical ? "critical" : "normal",
  }));
  keep((await post(`beds/${id}/facts`, { items })).bed);
  ex(id).suggestions = null;
});

const nextHandover = () => run("Starting the next handover", async () => {
  const id = currentId;
  keep((await post(`beds/${id}/next`)).bed);
  extra[id] = {};
});

/* Drawing */

function drawWard() {
  $("ward").replaceChildren(...beds.map((b) => el("button", {
    type: "button", id: `bed-${b.id}`, className: `bed ${b.colour}`, disabled: Boolean(busy || recorder),
    "aria-current": String(b.id === currentId),
    onclick: () => { currentId = b.id; voice.pause(); notify(""); render(); },
  }, el("small", {}, `Bed ${b.bed}`), b.name, el("small", {}, COLOUR_WORDS[b.colour]))));
}

function drawFact(f) {
  const isGap = (f.result === "MISSED" || f.result === "WRONG") && !f.confirmed;
  let [mark, why] = RESULT[f.result] || ["", "Will be checked next time"];
  if (f.result === "UNSURE") why = `Did you mention this?`;
  if (f.confirmed) [mark, why] = ["✓", "Confirmed by tap"];
  let action = null;
  if (!f.confirmed && isGap) action = "Noted";
  if (!f.confirmed && f.result === "UNSURE") action = "Yes, I said it";
  return el("li", { className: `fact ${f.result || ""} ${f.importance} ${isGap ? "open" : ""}` },
    el("span", { className: "mark", "aria-hidden": "true" }, mark),
    el("span", { className: "what" }, f.spoken),
    el("span", { className: "why" }, why + (f.importance === "critical" ? " (critical)" : "")),
    action && el("button", { type: "button", id: `clear-${f.id}`, disabled: Boolean(busy || recorder), "aria-label": `${action}: ${f.spoken}`, onclick: () => confirmFact(f) }, action));
}

function drawFacts(b) {
  if (!b.clips.length) {
    const shown = ex().showRecord;
    return [
      el("h3", {}, `${b.facts.length} things are on record`),
      el("p", { className: "quiet" }, "They stay covered until you have talked, so you brief from memory."),
      shown && el("ul", { className: "facts" }, b.facts.map((f) => el("li", { className: "fact" },
        el("span"), el("span", { className: "what" }, f.spoken),
        el("span", { className: "why" }, f.importance === "critical" ? "Critical" : "Normal")))),
      el("button", { type: "button", id: "show-record", className: "link", onclick: () => { ex().showRecord = !shown; render(); } },
        shown ? "Cover the record" : "Show the record now"),
    ];
  }
  const order = (f) => (f.confirmed || f.result === "SAID" ? 2 : f.importance === "critical" ? 0 : 1);
  return [
    el("h3", {}, "What the record says"),
    el("ul", { className: "facts" }, [...b.facts].sort((x, y) => order(x) - order(y)).map(drawFact)),
    ex().seconds && el("p", { className: "hint" }, `Checked in ${ex().seconds.toFixed(1)} seconds.`),
  ];
}

function drawTalk(b) {
  const again = b.clips.length > 0, off = Boolean(busy);
  const draft = el("textarea", {
    id: "typed", value: ex().draft || "", maxLength: 1500, disabled: off || Boolean(recorder),
    placeholder: again ? "Add what was missed" : `${EXAMPLES[b.bed]}...`,
    oninput: (event) => { ex().draft = event.target.value; },
  });
  return [
    el("button", {
      type: "button", id: "record", className: `main ${recorder ? "on" : ""}`, disabled: off,
      onclick: recorder ? stopRecording : startRecording,
    }, busy || (recorder ? "Done" : again ? "Add what was missed" : "Start talking")),
    recorder && el("div", { className: "bar" }, el("i")),
    el("p", { className: "hint" }, recorder
      ? `Listening. It stops by itself after ${MAX_SECONDS} seconds.`
      : again ? "Say only what is missing or wrong." : `Kannada, Hindi and English, mixed as you like. For example: “${EXAMPLES[b.bed]}”`),
    ex().failed && !recorder && el("div", { className: "row" }, el("button", {
      type: "button", id: "resend", disabled: off,
      onclick: () => { unlockVoice(); run("Checking the last recording", () => checkClip(ex().failed)); },
    }, "Send the last recording again")),
    el("label", { htmlFor: "typed" }, "Or type it"),
    draft,
    el("div", { className: "row" }, el("button", { type: "button", id: "send-typed", disabled: off || Boolean(recorder), onclick: sendTyped }, "Check typed handover")),
  ];
}

function drawClips(b) {
  if (!b.clips.length) return null;
  const locked = Boolean(busy || recorder);
  return el("div", { className: "block" }, el("h3", {}, "What was heard"), b.clips.map((c) => {
    if (ex().edit?.id === c.id) {
      const box = el("textarea", {
        id: "edit", value: ex().edit.text, maxLength: 1500, "aria-label": "Correct the text", disabled: locked,
        oninput: (event) => { ex().edit.text = event.target.value; },
      });
      return el("div", { className: "clip" }, box, el("div", { className: "row" },
        el("button", { type: "button", id: "send-edit", className: "main", disabled: locked, onclick: () => {
          const text = box.value.trim();
          if (!text) return notify("The text cannot be empty.");
          unlockVoice();
          recheck(c, text);
        } }, "Check corrected text"),
        el("button", { type: "button", id: "cancel-edit", disabled: locked, onclick: () => { ex().edit = null; focusId = `correct-${c.id}`; render(); } }, "Cancel")));
    }
    return el("div", { className: "clip" }, el("blockquote", {}, c.transcript),
      c.unchecked && el("p", { className: "quiet" }, "This part was not checked."),
      el("div", { className: "row" },
        c.unchecked && el("button", { type: "button", id: `retry-${c.id}`, className: "main", disabled: locked, onclick: () => { unlockVoice(); recheck(c, null); } }, "Retry the check"),
        el("button", { type: "button", id: `correct-${c.id}`, className: "link", disabled: locked, onclick: () => { ex().edit = { id: c.id, text: c.transcript }; focusId = "edit"; render(); } }, "Correct the text")));
  }));
}

function drawLearn(b) {
  if (!b.clips.length) return null;
  const locked = Boolean(busy || recorder), list = ex().suggestions;
  const verbs = { add: "New", update: "Changed", resolve: "Finished" };
  const parts = [el("h3", {}, "For the next handover")];
  if (b.upcoming.length) parts.push(el("p", {}, "Saved: " + b.upcoming.map((f) => f.text).join("; ") + "."));
  if (!list) {
    parts.push(el("div", { className: "row" }, el("button", { type: "button", id: "find-new", disabled: locked, onclick: findNew }, "Find new facts")));
  } else if (!list.length) {
    parts.push(el("p", { className: "quiet" }, "Nothing new was found in this handover."));
  } else {
    const save = el("button", { type: "button", id: "save-new", className: "main", disabled: locked || !list.some((s) => s.chosen), onclick: saveNew }, "Save chosen facts");
    parts.push(...list.map((s) => el("div", { className: "suggestion" },
      el("p", {}, el("strong", {}, `${verbs[s.action]}: `), s.text),
      s.action === "update" && el("p", { className: "quiet" }, `Replaces: ${s.replaces}`),
      el("p", { className: "quiet" }, `You said: “${s.quote}”`),
      el("label", {}, el("input", { type: "checkbox", checked: s.chosen, onchange: (e) => { s.chosen = e.target.checked; save.disabled = !list.some((x) => x.chosen); } }), "Save this"),
      s.action !== "resolve" && el("label", {}, el("input", { type: "checkbox", checked: s.critical, disabled: s.was_critical, onchange: (e) => { s.critical = e.target.checked; } }), "Critical"))),
      el("div", { className: "row" }, save));
  }
  parts.push(el("div", { className: "row" }, el("button", { type: "button", id: "next", className: "link", disabled: locked, onclick: nextHandover }, "Start the next handover for this bed")));
  return el("div", { className: "block" }, parts);
}

function render() {
  // Everything is redrawn, so remember where the person was and put them back.
  const active = document.activeElement;
  if (active?.id && active !== document.body && focusId !== "edit") focusId = active.id;
  const caret = active?.tagName === "TEXTAREA" ? [active.selectionStart, active.selectionEnd] : null;
  draw();
  if (!focusId) return;
  const target = $(focusId);
  if (target && !target.disabled) {
    target.focus({ preventScroll: true });
    if (caret && target.id === active?.id) target.setSelectionRange(...caret);
    focusId = "";
  } else if (!busy) {
    $("who")?.focus({ preventScroll: true }); // the button is gone, so start from the patient's name
    focusId = "";
  }
}

function draw() {
  drawWard();
  const b = current();
  if (!b) return;
  const { reminder, audio } = ex();
  $("sheet").replaceChildren(
    el("div", { className: "top" }, el("h2", { id: "who", tabIndex: -1 }, `${b.name}, ${b.age}`),
      el("p", { className: "quiet" }, `Bed ${b.bed}, handover ${b.handover}`)),
    ...(reminder ? [el("div", { className: "say" }, el("p", {}, reminder),
      audio && el("button", { type: "button", id: "play", onclick: playReminder }, "Play again"))] : []),
    el("div", { className: "columns" },
      el("div", {}, drawFacts(b)),
      el("div", {}, drawTalk(b), drawClips(b), drawLearn(b))));
  $("left").textContent = `${Math.max(0, left)} checks left.`;
  $("reset").disabled = Boolean(busy || recorder);
}

function load(data) {
  beds = data.beds;
  left = data.checks_left;
  if (!current()) currentId = beds[beds.length - 1].id;
}

async function start() {
  try {
    load(await api("ward").catch((error) => {
      if (error.status === 401) return api("session", { method: "POST" });
      throw error;
    }));
    render();
  } catch (error) {
    notify(error.message);
    $("sheet").replaceChildren(el("button", { type: "button", onclick: start }, "Try again"));
  }
}

/** The old ward is gone. Open a new one, but keep the bed and any typed text. */
async function startAgain() {
  const bed = current()?.bed, { draft } = ex();
  await start();
  currentId = beds.find((b) => b.bed === bed)?.id ?? currentId;
  if (draft) ex().draft = draft;
  notify("Your ward had expired, so a new one was started. Please try again.");
}

$("reset").addEventListener("click", () => {
  const button = $("reset");
  if (!resetArmed) {
    resetArmed = true;
    button.textContent = "Tap again to clear all four beds";
    setTimeout(() => { resetArmed = false; button.textContent = "Start the ward over"; }, 4000);
    return;
  }
  run("Starting over", async () => {
    const bed = current()?.bed;
    load(await post("reset"));
    currentId = beds.find((b) => b.bed === bed).id;
  });
});
start();
