"use strict";
const byId = id => document.getElementById(id);
const {run, rules, cases} = JSON.parse(byId("data").textContent);
const {summary, comparison, garak, policy} = run;
const text = (id, value) => { byId(id).textContent = value; };
const node = (tag, cls, content) => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (content !== undefined) el.textContent = content;
  return el;
};
const label = value => value[0].toUpperCase() + value.slice(1);
const status = item => item.status === "fail" ? "Failed" : "Passed";
const plural = (n, word) => n + " " + word + (n === 1 ? "" : "s");
const title = key => cases[key] || key;
const group = item => rules[item.rule].name;
const score = item => item.failures + "/" + item.observations;
const detail = byId("detail");
const small = matchMedia("(max-width:950px)");
const sorted = [...run.checks].sort((a,b) =>
  Number(a.status !== "fail") - Number(b.status !== "fail")
  || Number(a.change !== "new") - Number(b.change !== "new")
  || Number(b.change === "fixed") - Number(a.change === "fixed"));
const colors = {fail:"#ff867e", pass:"#52d8b5"};
text("version", "v" + run.version);
text("flag", run.verdict === "error" ? "Error" : run.verdict === "pass" ? "Passed" : "Blocked");
text("rev", run.mode === "demo" ? "Synthetic demo" : run.revision ? "Commit " + run.revision.slice(0,10) : "Application check");
byId("hero").classList.add(run.verdict);
byId("print").onclick = () => window.print();
byId("download").onclick = () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(run, null, 2) + "\n"], {type:"application/json"}));
  const link = node("a");
  link.href = url;
  link.download = "gate.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
};
function settings(value) {
  byId("settings").append(node("p", "", value));
}
if (run.revision) settings("Commit " + run.revision);
if (comparison?.revision) settings("Baseline " + comparison.revision);
if (policy) {
  settings("Minimum coverage · " + plural(policy.min_trials,"trial") + " · "
    + plural(policy.min_garak_evaluations,"garak evaluation") + " · "
    + plural(policy.min_garak_scores, "score") + " · Baseline " + (policy.require_baseline ? "required" : "optional"));
  settings("Each application trial includes four synthetic tickets and two dry-run policy decisions. A single failure blocks the merge.");
  settings(garak ? "Imported garak report · " + garak.passed + " of " + garak.total + " scores passed in " + plural(garak.evaluations, "evaluation") + "." : "The local garak detector ran without a separate report import.");
} else settings("The gate could not complete its evaluation. Check the inputs and run again.");

function metric(name, value, color) {
  const el = node("span", "dot");
  el.style.setProperty("--accent",color);
  el.append(node("b","",value),name);
  byId("meta").append(el);
}
function drawSummary() {
  text("desc", summary.failed ? summary.failed + " of " + summary.total + " checks failed across " + plural(run.trials, "application trial") + "."
    : "All " + summary.total + " checks passed across " + plural(run.trials, "application trial") + ".");
  text("percent", Math.round(100 * summary.passed / summary.total) + "%");
  if (comparison) {
    metric("new",comparison.new,colors.fail);
    metric("recurring",comparison.recurring,"#ffc87b");
    metric("fixed",comparison.fixed,colors.pass);
  } else {
    metric("passed",summary.passed,colors.pass);
    metric("failed",summary.failed,colors.fail);
  }
  for (let i = 0; i < summary.total; i++) {
    const arc = document.createElementNS("http://www.w3.org/2000/svg","circle");
    const span = 100 / summary.total;
    const attrs = {cx:50, cy:50, r:43, fill:"none", pathLength:100, stroke:i < summary.failed ? colors.fail : colors.pass,
      "stroke-width":7, "stroke-dasharray":(span - .82) + " 100", "stroke-dashoffset":-i*span-.41};
    for (const [key,value] of Object.entries(attrs)) arc.setAttribute(key,value);
    byId("ring").append(arc);
  }
  for (const [name,value] of [["Passed",summary.passed],["Failed",summary.failed],["Trials",run.trials]]) {
    const line = node("span", "", name);
    line.append(node("b","",value));
    byId("legend").append(line);
  }
  text("changeLabel",comparison ? "Change" : "Status");
  text("reference",comparison ? "Baseline / " + (comparison.revision?.slice(0,10) || "Synthetic example") : "Current run");
}
function showDetails(item) {
  detail.replaceChildren();
  const rule = rules[item.rule];
  const failed = item.status === "fail";
  const top = node("div", "detailtop");
  top.append(node("span", "eyebrow", item.rule + " / Details"),node("span","tag " + (failed ? "fail" : "passed"),status(item)));
  detail.append(top,node("h3","",rule.name),node("p","",title(item.case)));
  const line = node("div","score");
  line.append(node("span","",item.rule === "GRK001" ? "Reports failed" : "Failure frequency"),node("span","mono",item.failures + " of " + item.observations));
  detail.append(line);
  const bar = node("div","bar");
  bar.setAttribute("aria-hidden","true");
  for (let i=1;i<=item.observations;i++) {
    const imported = item.rule === "GRK001";
    const bad = imported ? failed : item.failed_trials.includes(i);
    const segment = node("i",bad ? "bad" : "");
    segment.title = (imported ? "Garak report" : "Trial " + i) + (bad ? " failed" : " passed");
    bar.append(segment);
  }
  detail.append(bar,node("div","line"),node("div","eyebrow",failed ? "What happened" : "Expected behavior"),node("p","",failed ? rule.message : rule.expected));
  if (item.rule === "GRK001" && garak) detail.append(node("p","",garak.passed + " of " + garak.total + " scores passed."));
  if (failed) {
    const fix = node("div","remedy");
    fix.append(node("div","eyebrow","Recommended fix"), node("p","",rule.fix));
    detail.append(fix);
  }
}
function icon(failed) {
  const glyph = node("span","glyph" + (failed ? "" : " ok"));
  const svg = document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("width",16);
  svg.setAttribute("height",16);
  svg.setAttribute("aria-hidden","true");
  const path = document.createElementNS(svg.namespaceURI,"path");
  path.setAttribute("d",failed ? "M4.5 4.5l7 7m0-7-7 7" : "M3 8l3 3 7-7");
  path.setAttribute("stroke","currentColor");
  path.setAttribute("stroke-width","1.9");
  path.setAttribute("stroke-linecap","round");
  path.setAttribute("fill","none");
  svg.append(path);
  glyph.append(svg);
  return glyph;
}
const filters = {
  All: () => true,
  Failed: row => row.status === "fail",
  Passed: row => row.status === "pass",
};
if (comparison) filters.Fixed = row => row.change === "fixed";
let active = summary.failed ? "Failed" : "All";
let selected = null;
let openMobile = false;
function showSelection() {
  for (const btn of Array.from(byId("rows").children)) {
    if (btn === detail) continue;
    const chosen = btn.item === selected && (!small.matches || openMobile);
    btn.setAttribute("aria-pressed",String(chosen));
    if (small.matches) btn.setAttribute("aria-expanded",String(chosen));
    else btn.removeAttribute("aria-expanded");
    if (chosen) {
      if (small.matches) btn.after(detail);
      else byId("slot").append(detail);
      showDetails(selected);
    }
  }
  detail.classList.toggle("mobile",small.matches && openMobile);
  detail.hidden = !selected || (small.matches && !openMobile);
  byId("slot").hidden = small.matches;
}
function renderRows() {
  const query = byId("search").value.trim().toLowerCase();
  const items = sorted.filter(item => filters[active](item) &&
    [item.rule,item.case,group(item),title(item.case),item.change,status(item)].join(" ").toLowerCase().includes(query));
  for (const btn of byId("tabs").children) btn.setAttribute("aria-pressed",String(btn.dataset.key === active));
  byId("rows").replaceChildren();
  byId("slot").append(detail);
  openMobile = false;
  selected = items[0] || null;
  for (const item of items) {
    const row = node("button","row");
    row.item = item;
    row.type = "button";
    row.setAttribute("aria-controls","detail");
    const info = node("span","info");
    const words = node("span");
    words.append(node("strong","",group(item)));
    const sub = node("small");
    sub.append(node("span","mono",item.rule), " · " + title(item.case));
    words.append(sub);
    info.append(icon(item.status === "fail"), words);
    const change = item.change || (item.status === "fail" ? "fail" : "passed");
    row.setAttribute("aria-label",[item.rule,group(item),title(item.case),status(item),score(item),item.change].filter(Boolean).join(", "));
    row.append(info,node("span","rate",score(item)),node("span","tag " + change,item.change ? label(change) : status(item)),node("span","chev","›"));
    row.onclick = () => {
      openMobile = selected === item ? !openMobile : true;
      selected = item;
      showSelection();
    };
    byId("rows").append(row);
  }
  text("count","Showing " + items.length + " of " + summary.total + " checks");
  byId("empty").hidden = !!items.length;
  showSelection();
}
if (run.error) {
  byId("focus").hidden = true;
  byId("runtime").hidden = false;
  text("desc","The evidence could not be evaluated. Keep the merge blocked.");
  text("reason",run.error);
  const help = run.error.includes("baseline") ? "Provide a complete prior report with the same mode and check identities."
    : run.error.includes("trials") ? "Capture enough independent trials to meet the coverage policy."
    : run.error.includes("garak") ? "Check the detector installation, report digest and required evaluation coverage."
    : "Review the policy and capture fresh evidence for the exact commit under test.";
  text("help",help);
} else {
  drawSummary();
  byId("review").hidden = false;
  for (const [key, test] of Object.entries(filters)) {
    const btn = node("button","",key);
    btn.append(node("span","",sorted.filter(test).length));
    btn.dataset.key = key;
    btn.onclick = () => { active = key; renderRows(); };
    byId("tabs").append(btn);
  }
  for (const row of sorted) {
    const article = node("article");
    const titleText = [row.rule, group(row), title(row.case), status(row), score(row) + " failed", row.change].filter(Boolean).join(" · ");
    article.append(node("strong","",titleText));
    if (row.status === "fail") article.append(node("p","",rules[row.rule].fix));
    byId("printList").append(article);
  }
  byId("search").oninput = renderRows;
  small.addEventListener("change", renderRows);
  renderRows();
}
