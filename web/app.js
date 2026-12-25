"use strict";

// Chromosome lengths in bases, used only to draw each chromosome and place its marker to scale.
const NAMES = [..."123456789", "10", "11", "12", "13", "14", "15", "16", "17", "18", "19", "20", "21", "22", "X", "Y"];
const lengths = (list) => Object.fromEntries(NAMES.map((name, i) => [name, list[i]]));
const LENGTHS = {
  hg19: lengths([249250621, 243199373, 198022430, 191154276, 180915260, 171115067, 159138663, 146364022, 141213431,
    135534747, 135006516, 133851895, 115169878, 107349540, 102531392, 90354753, 81195210, 78077248, 59128983,
    63025520, 48129895, 51304566, 155270560, 59373566]),
  hg38: lengths([248956422, 242193529, 198295559, 190214555, 181538259, 170805979, 159345973, 145138636, 138394717,
    133797422, 135086622, 133275309, 114364328, 107043718, 101991189, 90338345, 83257441, 80373285, 58617616,
    64444167, 46709983, 50818468, 156040895, 57227415]),
};
// dbNSFP prediction letters. The letter stays; the words go beside it.
const CODES = {
  SIFT: { D: "deleterious", T: "tolerated" },
  "PolyPhen-2": { D: "probably damaging", P: "possibly damaging", B: "benign" },
};
// Already in the panel heading, so not repeated in the fact grid.
const SHOWN_ABOVE = ["Variant", "Classification", "Review status"];
const NO_ANSWER = "Lookup failed: no answer from the server. This says nothing about the variant.";

const $ = (selector) => document.querySelector(selector);
const phone = window.matchMedia("(max-width: 50rem)");
const still = window.matchMedia("(prefers-reduced-motion: reduce)");

/** Builds an element. Children are added as text or nodes, never as HTML. */
function el(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

const state = { content: null, isSample: false, parsed: null, sample: null, build: null, items: [], selected: null, run: 0, abort: null };
const config = { server_key: false };
let userKey = ""; // kept in this tab's memory only

fetch("/config").then((r) => r.json()).then((c) => Object.assign(config, c)).then(() => {
  if (state.items.length) renderPanel();
}).catch(() => {});

function message(text, kind = "", ...extra) {
  $("#messages").append(el("p", { className: `message ${kind}` }, text, ...extra));
}

function clearResults() {
  state.run += 1; // answers still on their way belong to the old run and are ignored
  state.abort?.abort();
  Object.assign(state, { parsed: null, items: [], selected: null });
  $("#messages").replaceChildren();
  $("#work").hidden = true;
  hideTip();
}

/** Home and results are two entries in the browser's history, so its Back button works. */
function show(view) {
  $("#home").hidden = view !== "home";
  $("#results").hidden = view !== "results";
}

let homeScroll = 0;
function openResults() {
  if (history.state?.view === "results") return;
  homeScroll = window.scrollY;
  history.pushState({ view: "results" }, "");
  show("results");
  window.scrollTo(0, 0);
}

/** Forgets the current file and shows the results screen, ready for a new one. */
function newFile(content, isSample = false) {
  clearResults();
  Object.assign(state, { content, isSample, sample: null, build: null });
  $("#assembly").value = "";
  openResults();
}

/** Reads the current file, then looks every variant up once the genome build is known. */
async function load() {
  clearResults();
  const run = state.run;
  const query = state.sample ? `?sample=${encodeURIComponent(state.sample)}` : "";
  let response, answer;
  try {
    response = await fetch(`/parse${query}`, { method: "POST", body: state.content });
    answer = await response.json();
  } catch {
    if (run === state.run) message("The server did not answer, so the file could not be read.", "error");
    return;
  }
  if (run !== state.run) return;
  if (!response.ok) return message(answer.detail || "The file could not be read.", "error");
  if (answer.needs_sample) return askSample(answer.samples);

  state.parsed = answer;
  const assembly = state.build || answer.build;
  $("#assembly").value = assembly || "";
  if (!assembly && answer.variants.length) return askBuild();
  if (state.isSample) message("Sample data: public ClinVar variants with made-up genotypes.", "info");
  if (answer.build && answer.build !== assembly) message(`This VCF header says ${answer.build}, but ${assembly} is selected. Results may be wrong.`);
  if (answer.skipped) message(`Skipped ${answer.skipped} variant(s) that sample ${answer.sample} does not carry.`, "info");
  if (answer.unreadable) message(`${answer.unreadable} line(s) could not be read and are not in the list.`);
  if (!answer.variants.length) return message("There are no variants to look up in this file for the chosen sample.");

  state.items = answer.variants.map((variant) => ({ variant, answer: null, status: "waiting" }));
  $("#work").hidden = false;
  renderList();
  renderStage();
  select(0);
  checkAll();
}

function chooseBuild(build) {
  state.build = build;
  load();
}

/** A wrong build gives wrong answers, so nothing is looked up until it is known. */
function askBuild() {
  const buttons = ["hg19", "hg38"].map((build) => {
    const button = el("button", { type: "button" }, `${build} (${build === "hg19" ? "GRCh37" : "GRCh38"})`);
    button.addEventListener("click", () => chooseBuild(build));
    return button;
  });
  message("This file does not name a genome build. Which one was it aligned to? Nothing is looked up until you choose.", "ask", el("span", {}, buttons));
}

function askSample(samples) {
  const select = el("select", { id: "sample-pick" }, el("option", { value: "" }, "Choose a sample"),
    samples.map((name) => el("option", { value: name }, name)));
  select.addEventListener("change", () => { state.sample = select.value || null; if (state.sample) load(); });
  message("This file has several samples. Which one should be used? ", "info", select);
}

async function interpret(item, summary, signal) {
  const { CHROM, POS, REF, ALT, LABEL } = item.variant;
  const headers = { "Content-Type": "application/json" };
  if (userKey) headers["X-Groq-Api-Key"] = userKey;
  const failed = (status, text) => ({ evidence: { status, message: text, submissions: [] } });
  try {
    const response = await fetch("/interpret", {
      method: "POST", headers, signal,
      body: JSON.stringify({ chrom: CHROM, pos: POS, ref: REF, alt: ALT, assembly: $("#assembly").value, variant_id: LABEL, summary }),
    });
    if (response.status === 422) return failed("unsupported", "The server rejected this row. Check its CHROM and POS.");
    if (!response.ok) return failed("lookup_failed", NO_ANSWER);
    return await response.json();
  } catch (error) {
    if (error.name === "AbortError") throw error;
    return failed("lookup_failed", NO_ANSWER);
  }
}

/** One variant at a time, because NCBI limits how fast the server may ask. */
async function checkAll() {
  const run = state.run;
  state.abort = new AbortController();
  $("#cancel").hidden = false;
  $("#csv").hidden = true;
  for (const item of state.items.filter((i) => !i.answer)) {
    update(item, "checking");
    try {
      const answer = await interpret(item, false, state.abort.signal);
      if (run !== state.run) return;
      item.answer = answer;
      update(item, "done");
    } catch {
      if (run !== state.run) return;
      break; // cancelled
    }
  }
  state.items.filter((i) => !i.answer).forEach((i) => update(i, "cancelled"));
  $("#cancel").hidden = true;
  $("#csv").hidden = !state.items.some((i) => i.answer);
  progress();
  suggestOtherBuild();
}

function suggestOtherBuild() {
  const allMissing = state.items.every((i) => i.answer?.evidence.status === "not_found");
  if (!allMissing || state.parsed.build) return;
  const other = $("#assembly").value === "hg19" ? "hg38" : "hg19";
  const button = el("button", { type: "button" }, `Try ${other}`);
  button.addEventListener("click", () => chooseBuild(other));
  message("Nothing was found on this build, and the file does not name one.", "", button);
}

function rowText(item) {
  if (item.status === "waiting") return "Waiting";
  if (item.status === "checking") return "Checking…";
  if (item.status === "cancelled") return "Not checked (cancelled)";
  const data = item.answer.evidence;
  if (data.status === "found") {
    const call = data.classification || (data.accession ? "No germline classification" : "No ClinVar record");
    return [data.gene, call].filter(Boolean).join(" · ");
  }
  return { not_found: "Not found", lookup_failed: "Lookup failed", unsupported: "Not supported" }[data.status] || data.status;
}

function renderList() {
  $("#list").replaceChildren(...state.items.map((item, i) => {
    const note = item.variant.GENOTYPE === "genotype unknown" ? " · genotype unknown" : "";
    item.text = el("small");
    item.button = el("button", { type: "button", style: `animation-delay:${i * 40}ms` }, item.variant.LABEL + note, item.text);
    item.button.addEventListener("click", () => select(i, true));
    item.text.textContent = rowText(item);
    return el("li", {}, item.button);
  }));
  progress();
}

function progress() {
  const done = state.items.filter((i) => i.answer).length;
  $("#progress").textContent = `${done} of ${state.items.length} checked`;
}

function update(item, status) {
  item.status = status;
  item.text.textContent = rowText(item);
  item.button.classList.toggle("busy", status === "checking");
  progress();
  if (state.items[state.selected] === item) renderPanel(true);
  if (tipFor !== null) showTip(tipFor);
}

function select(index, open = false) {
  state.selected = index;
  state.items.forEach((item, i) => item.button.setAttribute("aria-current", i === index));
  highlight();
  renderPanel(true);
  if (open && phone.matches) $("#panel").scrollIntoView({ behavior: still.matches ? "auto" : "smooth" });
}

const chromosomeOf = (variant) => {
  const name = variant.CHROM.replace(/^chr/i, "").toUpperCase();
  return NAMES.includes(name) ? name : null;
};
const positionOf = (variant) => `${variant.CHROM.replace(/^(?!chr)/i, "chr")}:${Number(variant.POS).toLocaleString("en-US")}`;

/** One drawing per chromosome in the file, with a marker for each of its variants. */
function renderStage() {
  const byName = new Map();
  state.items.forEach((item, i) => {
    const name = chromosomeOf(item.variant);
    item.marker = null;
    if (name) byName.set(name, [...(byName.get(name) || []), i]);
  });
  const sizes = LENGTHS[$("#assembly").value];
  $("#stage").replaceChildren(...NAMES.filter((name) => byName.has(name)).map((name) => {
    const markers = byName.get(name).map((i) => {
      const { variant } = state.items[i];
      const at = Math.min(100, (Number(variant.POS) / sizes[name]) * 100);
      const marker = el("button", { type: "button", className: "marker", style: `top:${at}%`, ariaLabel: `${variant.LABEL}, ${positionOf(variant)}` });
      marker.setAttribute("aria-describedby", "tip");
      wireMarker(marker, i);
      state.items[i].marker = marker;
      return marker;
    });
    return el("figure", {},
      el("div", { className: "chromosome", style: `height:calc(var(--chr1) * ${sizes[name] / sizes["1"]})` }, markers),
      el("figcaption", {}, el("strong", {}, `chr${name}`), el("div", {})));
  }));
}

/** Marks the selected variant without rebuilding the drawing, so keyboard focus stays put. */
function highlight() {
  const chosen = state.items[state.selected];
  state.items.forEach((item) => item.marker?.classList.toggle("selected", item === chosen));
  const stage = $("#stage");
  stage.querySelectorAll("figure").forEach((figure) => {
    const here = chosen?.marker && figure.contains(chosen.marker);
    figure.classList.toggle("selected", !!here);
    figure.querySelector("figcaption div").textContent = here ? Number(chosen.variant.POS).toLocaleString("en-US") : "";
    // Keep the chosen chromosome in view when the file uses many of them.
    if (here) stage.scrollLeft = figure.offsetLeft - stage.offsetLeft - stage.clientWidth / 2;
  });
}

// The card that names a marker. One at a time.
let tipFor = null, tipTimer = 0;

function classificationOf(item) {
  if (!item.answer) return item.status === "cancelled" ? "not checked" : "not checked yet";
  return item.answer.evidence.classification || "not available";
}

function showTip(index) {
  clearTimeout(tipTimer);
  const tip = $("#tip"), anchor = state.items[index]?.marker;
  if (!anchor) return hideTip();
  tipFor = index;
  const at = anchor.getBoundingClientRect();
  // Markers that sit on top of each other are all named, so each can still be opened.
  const near = state.items.map((item, i) => [item, i]).filter(([item]) => {
    const other = item.marker?.getBoundingClientRect();
    return other && Math.abs(other.x - at.x) < 2 && Math.abs(other.y - at.y) < 12;
  });
  tip.replaceChildren(...near.map(([item, i]) => {
    const button = el("button", { type: "button" }, el("strong", {}, item.variant.LABEL),
      el("span", {}, positionOf(item.variant)), el("span", {}, `ClinVar: ${classificationOf(item)}`), el("em", {}, "Open report"));
    button.addEventListener("click", () => openFromMap(i));
    return button;
  }));
  tip.hidden = false;
  const map = $("#map").getBoundingClientRect();
  const right = at.right - map.left + 4;
  const flip = right + tip.offsetWidth > map.width;
  tip.style.left = `${Math.max(8, flip ? at.left - map.left - tip.offsetWidth - 4 : right)}px`;
  tip.style.top = `${Math.max(0, at.top - map.top + at.height / 2 - tip.offsetHeight / 2)}px`;
  tip.style.transformOrigin = flip ? "right center" : "left center";
}

function hideTip() {
  clearTimeout(tipTimer);
  tipFor = null;
  $("#tip").hidden = true;
}

// A short wait, so the pointer can travel from the marker onto the card.
const hideTipSoon = () => { clearTimeout(tipTimer); tipTimer = setTimeout(hideTip, 200); };

function openFromMap(index) {
  hideTip();
  select(index);
  $("#panel").scrollIntoView({ behavior: still.matches ? "auto" : "smooth", block: "nearest" });
}

function wireMarker(marker, index) {
  let touch = false;
  marker.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") showTip(index); });
  marker.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") hideTipSoon(); });
  marker.addEventListener("pointerdown", (e) => { touch = e.pointerType !== "mouse"; });
  marker.addEventListener("focus", () => { if (!touch) showTip(index); });
  marker.addEventListener("blur", (e) => { touch = false; if (!$("#tip").contains(e.relatedTarget)) hideTipSoon(); });
  marker.addEventListener("click", () => {
    // A finger cannot hover: the first tap names the marker, the second opens it.
    if (touch && tipFor !== index) return showTip(index);
    openFromMap(index);
  });
}

/** The API writes the facts as "## Title" followed by "- Label: value" lines. */
function sections(facts) {
  return facts.split("\n\n").map((block) => {
    const [title, ...lines] = block.split("\n");
    return { title: title.replace(/^## /, ""), lines: lines.map((line) => {
      const [, label, value] = line.match(/^- (.*?): (.*)$/) || [null, "", line];
      return [label, value];
    }) };
  });
}

function explain(label, value) {
  const words = CODES[label];
  return words && !value.startsWith("not available")
    ? value.replace(/\b[DTPB]\b/g, (code) => (words[code] ? `${code} (${words[code]})` : code))
    : value;
}

function renderPanel(rise) {
  const panel = $("#panel");
  const item = state.items[state.selected];
  if (!item) return panel.replaceChildren(el("p", {}, "Choose a variant to read its evidence."));
  panel.classList.remove("rise");
  if (rise) { void panel.offsetWidth; panel.classList.add("rise"); }
  const title = el("h2", {}, item.variant.LABEL);
  const chromosome = chromosomeOf(item.variant) ? null : el("p", {}, `No chromosome drawing for ${item.variant.CHROM}.`);

  if (!item.answer) {
    if (item.status !== "cancelled") {
      return panel.replaceChildren(title, el("p", {}, "Looking this variant up. It usually takes a few seconds."));
    }
    const resume = el("button", { type: "button", className: "primary" }, "Check the remaining variants");
    resume.addEventListener("click", () => {
      state.items.filter((i) => !i.answer).forEach((i) => update(i, "waiting"));
      checkAll();
    });
    return panel.replaceChildren(title, el("p", {}, "Cancelled before this variant was checked."), el("p", {}, resume));
  }

  const { evidence: data, facts } = item.answer;
  if (data.status !== "found") {
    const retry = data.status === "lookup_failed" && el("button", { type: "button" }, "Try again");
    if (retry) retry.addEventListener("click", async () => {
      retry.disabled = true;
      const run = state.run;
      const answer = await interpret(item, false);
      if (run !== state.run) return;
      item.answer = answer;
      update(item, "done");
    });
    return panel.replaceChildren(title, chromosome || "",
      el("p", { className: `message ${data.status === "lookup_failed" ? "error" : ""}` }, data.message), retry || "");
  }

  panel.replaceChildren(
    title, chromosome || "",
    el("p", { className: "classification" }, `ClinVar germline: ${data.classification || "not available"}`),
    el("p", {}, `Review status: ${data.review_status || "not available"}`),
    data.message ? el("p", { className: "message" }, data.message) : "",
    data.conflict ? el("p", { className: "message" }, "ClinVar submissions disagree. Read each one below.") : "",
    ...sections(facts).flatMap((s) => [
      el("h3", {}, s.title),
      el("dl", {}, s.lines.filter(([label]) => !SHOWN_ABOVE.includes(label)).map(([label, value]) => el("div", { className: value.length > 60 ? "long" : "" }, el("dt", {}, label), el("dd", {}, explain(label, value))))),
    ]),
    submissions(data.submissions),
    summaryBox(item),
    exportsFor(item),
  );
}

function submissions(list) {
  if (!list?.length) return "";
  const columns = [["submitter", "Submitter"], ["classification", "Classification"], ["review_status", "Review status"], ["accession", "Accession"]];
  return el("details", {},
    el("summary", {}, `Each submission (${list.length})`),
    el("div", { className: "scroll" }, el("table", {},
      el("thead", {}, el("tr", {}, columns.map(([, name]) => el("th", { scope: "col" }, name)))),
      el("tbody", {}, list.map((s) => el("tr", {}, columns.map(([key]) => el("td", {}, s[key] || "not available"))))))));
}

const summaryOf = (report) => report.split("## Summary (AI-generated)\n").pop();

function summaryBox(item) {
  const box = el("section", { className: "ai" }, el("p", {}, "AI-written summary of the fields above. It is not a source."));
  const { report, error, hint, notice, reports_left: left } = item.summary || {};
  if (report) {
    for (const part of summaryOf(report).split("\n")) {
      box.append(part.startsWith("### ") ? el("h4", {}, part.slice(4)) : el("p", {}, part));
    }
  } else {
    if (notice) box.append(el("p", { className: "message" }, notice));
    if (error) box.append(el("p", { className: "message error" }, error));
    if (hint) box.append(el("p", { className: "message" }, hint));
    let input = null;
    if (!config.server_key) {
      input = el("input", { type: "password", value: userKey, autocomplete: "off" });
      box.append(el("label", {}, "Groq key", input));
    }
    const button = el("button", { type: "button", disabled: item.asking }, item.asking ? "Writing…" : "Show AI summary");
    button.addEventListener("click", async () => {
      if (input) userKey = input.value.trim();
      if (!userKey && !config.server_key) {
        item.summary = { hint: "Enter a Groq key to get a summary. The facts above do not need one." };
        return renderPanel();
      }
      const run = state.run;
      item.asking = true;
      renderPanel();
      const answer = await interpret(item, true);
      item.asking = false;
      if (run !== state.run) return;
      item.summary = answer.evidence.status === "found" ? answer : { error: answer.evidence.message };
      if (state.items[state.selected] === item) renderPanel();
    });
    box.append(button);
  }
  if (left !== null && left !== undefined && left <= 5) box.append(el("p", {}, `${left} AI summaries left this hour.`));
  return box;
}

async function download(url, body, name) {
  try {
    const response = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!response.ok) throw new Error();
    const link = el("a", { href: URL.createObjectURL(await response.blob()), download: name });
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  } catch {
    message("The export failed. Try again.", "error");
  }
}

function exportsFor(item) {
  if (item.summary?.error) return el("p", { className: "exports" }, "PDF export is off after a failed summary.");
  const data = item.answer.evidence;
  const button = el("button", { type: "button" }, "Export report (PDF)");
  button.addEventListener("click", () => download("/export/pdf", {
    variant_id: item.variant.LABEL.slice(0, 200),
    gene: data.gene || "not available",
    classification: data.classification || "not available",
    text: item.summary?.report || item.answer.facts,
  }, `CoreVariant_${item.variant.LABEL}`.replace(/[^A-Za-z0-9._-]+/g, "_").slice(0, 100) + ".pdf"));
  return el("p", { className: "exports" }, button);
}

function exportCsv() {
  const rows = state.items.filter((i) => i.answer).map((item) => {
    const data = item.answer.evidence;
    const value = (key) => String(data[key] || "not available");
    return {
      Variant: item.variant.LABEL, Genotype: item.variant.GENOTYPE, Status: data.status.replace("_", " "),
      Gene: value("gene"), "Germline classification": value("classification"), "Review status": value("review_status"),
      "Somatic clinical impact": value("somatic_impact"), Oncogenicity: value("oncogenicity"),
      Summary: (item.summary?.report && summaryOf(item.summary.report)) || data.message || "not requested",
    };
  });
  download("/export/csv", { rows }, "CoreVariant_Batch_Summary.csv");
}

$("#sample").addEventListener("click", async () => {
  let content;
  try {
    content = await (await fetch("/sample")).text();
  } catch {
    newFile(null);
    return message("The server did not answer, so the sample could not be loaded.", "error");
  }
  newFile(content, true);
  load();
});

document.querySelectorAll('[data-action="upload"]').forEach((button) => button.addEventListener("click", () => {
  $("#consent").checked = false;
  $("#file").value = "";
  $("#file").disabled = true;
  $("#upload-dialog").showModal();
}));
$("#consent").addEventListener("change", (event) => { $("#file").disabled = !event.target.checked; });
$("#file").addEventListener("change", (event) => {
  const file = event.target.files[0];
  if (!file) return;
  $("#upload-dialog").close();
  const compressed = /\.(gz|bgz|zip)$/i.test(file.name);
  newFile(compressed ? null : file);
  if (compressed) return message("This file is compressed. Unzip it first, then upload the .vcf.", "error");
  load();
});

$("#assembly").addEventListener("change", (event) => { state.build = event.target.value; if (state.content) load(); });
$("#cancel").addEventListener("click", () => state.abort?.abort());
$("#csv").addEventListener("click", exportCsv);

$("#back").addEventListener("click", () => history.back());
$("#logo").addEventListener("click", (event) => {
  event.preventDefault();
  homeScroll = 0; // the logo goes to the top of the first screen
  history.back();
});
history.scrollRestoration = "manual";
if (history.state) history.replaceState(null, ""); // a reload has no file any more
window.addEventListener("popstate", () => {
  const view = history.state?.view === "results" ? "results" : "home";
  hideTip();
  show(view);
  window.scrollTo(0, view === "home" ? homeScroll : 0);
});

$("#tip").addEventListener("pointerenter", () => clearTimeout(tipTimer));
$("#tip").addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") hideTipSoon(); });
document.addEventListener("keydown", (event) => { if (event.key === "Escape") hideTip(); });
document.addEventListener("pointerdown", (event) => { if (!event.target.closest("#tip, .marker")) hideTip(); });
$("#stage").addEventListener("scroll", () => { if (!$("#tip").hidden) showTip(tipFor); }, { passive: true });
