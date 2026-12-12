"use strict";
// All text from the report is inserted with textContent; email HTML (escaped by the server)
// only goes into a sandboxed iframe and the clipboard.

const MAX_BYTES = 25 * 1024 * 1024;
const $ = (id) => document.getElementById(id);
const state = { bytes: null, name: "", report: null };

function localToday() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function prettyDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function setStatus(text) { $("status").textContent = text; }

function showError(message) {
  $("error").textContent = message;
  $("error").hidden = !message;
}

async function loadFile(file) {
  showError("");
  if (!file) return;
  if (file.size > MAX_BYTES) {
    showError(`"${file.name}" is ${(file.size / 1048576).toFixed(1)} MB; the limit is 25 MB. ` +
              "A weekly export is normally well under 5 MB, so check that this is the right file.");
    return;
  }
  state.bytes = await file.arrayBuffer();
  state.name = file.name;
  await run();
}

async function run() {
  if (!state.bytes) return;
  const asOf = $("asof").value || localToday();
  setStatus(`Reading ${state.name}...`);
  showError("");
  try {
    const params = new URLSearchParams({ as_of: asOf, name: state.name });
    const res = await fetch(`/api/report?${params}`, {
      method: "POST", body: state.bytes, headers: { "Content-Type": "text/csv" },
    });
    const payload = await res.json().catch(() => ({ error: `The tool replied with an error (${res.status}).` }));
    if (!res.ok) {
      $("results").hidden = true;
      setStatus("");
      showError(payload.error || "Something went wrong.");
      return;
    }
    state.report = payload;
    render(payload);
    setStatus(`${state.name}: ${payload.total_rows.toLocaleString()} rows, as of ${prettyDate(payload.as_of)}.`);
  } catch (err) {
    setStatus("");
    showError("Couldn't reach the tool. Is the window running it still open? (" + err.message + ")");
  }
}

function render(r) {
  $("results").hidden = false;

  // As-of banner: always show the latest date in the file, with a one-click fix for old exports.
  const banner = $("asof-banner");
  if (r.latest_status_date) {
    const differs = r.suggested_as_of !== r.as_of;
    banner.hidden = false;
    $("asof-text").textContent = `Latest Status Date in this file: ${prettyDate(r.latest_status_date)}. ` +
      (r.stale_hint ? "This export looks older than the as-of date, so day counts may be too high." :
       differs ? "" : "Days are counted up to the day after it.");
    const btn = $("asof-use");
    btn.hidden = !differs;
    btn.textContent = `Set as-of to ${prettyDate(r.suggested_as_of)}`;
    btn.onclick = () => { $("asof").value = r.suggested_as_of; run(); };
  } else {
    banner.hidden = true;
  }

  $("headline").textContent = r.headline;
  $("recon").textContent = `Every row accounted for: ${r.total_rows.toLocaleString()} read = ` +
    r.reconciliation.filter((b) => b.count).map((b) => `${b.count.toLocaleString()} ${b.label.replace(/ \(listed in emails\)/, "").toLowerCase()}`).join(" + ");

  // Data quality banner.
  const warnings = r.issues.filter((i) => i.severity !== "info");
  const dq = $("dq");
  dq.className = "banner " + (warnings.length ? "warn" : "ok");
  dq.open = false;
  $("dq-title").textContent = warnings.length
    ? `Data quality: ${warnings.length} kind${warnings.length === 1 ? "" : "s"} of problem found. Click to see rows.`
    : "Data quality: no problems found." + (r.issues.length ? " Click for notes." : "");
  const list = $("dq-list");
  list.replaceChildren();
  for (const i of r.issues) {
    const li = document.createElement("li");
    const sev = document.createElement("span");
    sev.className = `sev ${i.severity}`;
    sev.textContent = i.severity.toUpperCase();
    li.append(sev, i.title);
    const sub = document.createElement("ul");
    const lines = [...(i.rows ? [i.rows] : []), ...i.details, ...(i.more_details ? [`...and ${i.more_details} more`] : [])];
    for (const text of lines) {
      const s = document.createElement("li");
      s.textContent = text;
      sub.append(s);
    }
    if (lines.length) li.append(sub);
    list.append(li);
  }

  // One card per hiring manager.
  const box = $("managers");
  box.replaceChildren();
  if (!r.managers.length) {
    const p = document.createElement("div");
    p.className = "card";
    p.textContent = "No candidates in this file, so there are no emails to send.";
    box.append(p);
  }
  for (const m of r.managers) box.append(managerCard(m, r.as_of));
  $("summary-download").onclick = () => download(r.summary.html, `office-manager-summary-${r.as_of}.html`);
}

function managerCard(m, asOf) {
  const node = $("manager-tpl").content.firstElementChild.cloneNode(true);
  node.querySelector(".name").textContent = m.manager;
  const chips = node.querySelector(".chips");
  const chip = (text, cls) => { const c = document.createElement("span"); c.className = `chip ${cls}`; c.textContent = text; chips.append(c); };
  chip(`${m.stuck} stuck`, m.stuck ? "stuck" : "");
  if (m.date_check) chip(`${m.date_check} need date check`, "check");
  if (m.verify) chip(`${m.verify} need verification`, "check");
  chip(`${m.not_yet} not stuck yet`, "");
  chip(`${m.closed} closed`, "");
  node.querySelector(".subject-text").textContent = m.subject;
  node.querySelector("iframe").srcdoc = m.html;

  const copyBtn = node.querySelector(".copy");
  copyBtn.onclick = () => copyEmail(m, copyBtn);
  node.querySelector(".copy-subject").onclick = (ev) => copyText(m.subject, ev.target, "copied");
  node.querySelector(".download").onclick = () => download(m.html, `stuck-candidates-${m.slug}-${asOf}.html`);
  node.querySelector(".print").onclick = () => printEmail(m.html);
  return node;
}

async function copyEmail(m, btn) {
  try {
    if (window.ClipboardItem && navigator.clipboard?.write) {
      await navigator.clipboard.write([new ClipboardItem({
        "text/html": new Blob([m.html_body], { type: "text/html" }),
        "text/plain": new Blob([m.text], { type: "text/plain" }),
      })]);
    } else {
      await navigator.clipboard.writeText(m.text);
    }
    flash(btn, "Copied! Paste into your email");
  } catch {
    copyText(m.text, btn, "Copied as plain text");
  }
}

async function copyText(text, btn, label) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.append(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
  }
  flash(btn, label);
}

function flash(btn, label) {
  const original = btn.dataset.label || btn.textContent;
  btn.dataset.label = original;
  btn.textContent = label;
  btn.classList.add("done");
  setTimeout(() => { btn.textContent = original; btn.classList.remove("done"); }, 1800);
}

// Downloads go through the local server, which sends Content-Disposition with the file name.
// (A blob: link let Chrome save a nameless UUID file when the blob URL was revoked while its
// "Ask where to save" dialog was still open.) The hidden iframe keeps this page in place.
function download(html, filename) {
  const form = document.createElement("form");
  form.method = "POST";
  form.action = "/api/download";
  form.target = "download-frame";
  form.hidden = true;
  for (const [name, value] of Object.entries({ filename, html })) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = name;
    input.value = value;
    form.append(input);
  }
  document.body.append(form);
  form.submit();
  form.remove();
}

// Print / Save PDF: open the email on its own in a new window and print it (Chrome and Edge
// offer "Save as PDF" as a printer). The window title becomes the suggested PDF name.
function printEmail(html) {
  const win = window.open("", "_blank");
  if (!win) {
    showError("The print window was blocked. Allow pop-ups for this page, or use Download HTML and print that.");
    return;
  }
  const printCss = "<style>@page{margin:14mm} @media print{body{padding:0!important} tr{break-inside:avoid}}</style>";
  win.document.open();
  win.document.write(html.replace("</head>", printCss + "</head>"));
  win.document.close();
  win.focus();
  setTimeout(() => win.print(), 250);
}

// ---- wiring -------------------------------------------------------------------------------
$("asof").value = localToday();
$("asof").addEventListener("change", run);

const drop = $("drop");
drop.addEventListener("click", () => $("file").click());
drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("file").click(); } });
$("file").addEventListener("change", (e) => { loadFile(e.target.files[0]); e.target.value = ""; });
["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => loadFile(e.dataTransfer.files[0]));
// A file dropped anywhere else on the page shouldn't navigate away from it.
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => e.preventDefault());

$("sample").addEventListener("click", async () => {
  showError("");
  const res = await fetch("/api/sample");
  if (!res.ok) { showError((await res.json()).error); return; }
  state.bytes = await res.arrayBuffer();
  state.name = "sample.csv";
  await run();
});
