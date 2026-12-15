"use strict";
const $ = id => document.getElementById(id);
const {run, rules, cases} = JSON.parse($("data").textContent);
const {targets, target_counts: counts, summary, policy} = run;
const entries = Object.entries(targets);
const aliases = Object.keys(targets);
const all = new Map();
const compact = matchMedia("(max-width:720px)");
const stacked = matchMedia("(max-width:1120px)");
const text = (id, value) => { $(id).textContent = value; };
function element(type, css, value) {
  const item = document.createElement(type);
  if (css) item.className = css;
  if (value !== undefined) item.textContent = value;
  return item;
}
function save(name, data, type) {
  const link = element("a");
  const url = URL.createObjectURL(new Blob([data], {type}));
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
const plural = (n, noun) => n + " " + noun + (n === 1 ? "" : "s");
const noun = {block:"blocked",pass:"passed",error:"incomplete"};
const icons = {pass:"M4 8l3 3 6-7",fail:"M4 4l8 8M12 4l-8 8",error:"M8 2v7m0 4v.5",na:"M3 8h10"};
function symbol(type) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg","svg");
  for (const [key,val] of Object.entries({width:16,height:16,"aria-hidden":"true"})) svg.setAttribute(key,val);
  const path = document.createElementNS(svg.namespaceURI,"path");
  path.setAttribute("d",icons[type]);
  path.setAttribute("stroke","currentColor");
  path.setAttribute("stroke-width",2);
  path.setAttribute("stroke-linecap","round");
  path.setAttribute("fill","none");
  svg.append(path);
  return svg;
}
for (const [name,item] of entries) {
  for (const check of item.checks) {
    const key = check.rule + "/" + check.case;
    if (!all.has(key)) all.set(key, {key,rule:check.rule,case:check.case,values:new Map()});
    all.get(key).values.set(name,check);
  }
}
if (entries.length && !all.size) all.set("runtime", {key:"runtime",values:new Map()});
function state(row, name) {
  if (targets[name].error) return "error";
  return row.values.get(name)?.status || "na";
}
const failed = row => aliases.some(name => state(row,name) === "fail");
const rows = [...all.values()].sort((a,b) => Number(failed(b))-Number(failed(a)));
const filter = {
  "All checks": () => true,
  "Failures": failed,
  "Differences": row => new Set(aliases.map(name => {
    const result = row.values.get(name);
    return result ? result.failures + "/" + result.observations : state(row,name);
  })).size > 1,
};
let active = "All checks";
let selected = rows[0];
let target = aliases.find(n => targets[n].error) || aliases.find(n => selected && state(selected,n) === "fail") || aliases[0];
const describe = row => row.rule ? rules[row.rule].name : "Evidence missing";
function overview() {
  text("eyebrow", run.mode === "matrix-demo" ? "Release review  /  Synthetic demo" : "Release review" + (run.revision ? "  /  " + run.revision.slice(0,10) : ""));
  text("verdict",{pass:"All targets passed",block:"Release blocked",error:"Review incomplete"}[run.verdict]);
  text("desc",run.error ? "Evaluation stopped · " + run.error :
    counts.error ? plural(counts.error,"target") + " incomplete. Resolve missing or invalid evidence before release." :
    counts.block ? plural(summary.failed,"failed check") + " across " + plural(counts.block,"target") + ". Every target must pass." :
    "All " + summary.total + " checks passed across " + plural(entries.length,"target") + ".");
  text("version","AI Endpoint Gate v" + run.version);
  if (!entries.length) {
    $("summary").hidden = $("work").hidden = $("export").hidden = true;
    $("settings").append(element("p","","Correct the inputs and repeat the evaluation."));
    return;
  }
  $("ratio").append(String(counts.pass),element("small",""," / " + entries.length));
  for (const [name,item] of entries) {
    const bar = element("span",item.verdict);
    bar.title = name + " · " + noun[item.verdict];
    $("meter").append(bar);
    const option = element("option","",name);
    option.value = name;
    $("target").append(option);
    const print = element("article");
    print.append(element("h2","",name + " · " + noun[item.verdict]));
    if (item.error) print.append(element("p","",item.error));
    else for (const check of item.checks) {
      const line = [check.rule, cases[check.case], check.failures + "/" + check.observations + " failed"];
      if (check.failures) line.push(rules[check.rule].fix);
      print.append(element("p","",line.join(" · ")));
    }
    $("printout").append(print);
  }
  for (const [code,count] of Object.entries(counts)) {
    const el = element("span");
    el.append(element("b","",count)," " + noun[code]);
    $("counts").append(el);
  }
  const setting = s => $("settings").append(element("p","",s));
  if (run.revision) setting("Commit " + run.revision);
  setting("All named targets must pass. A missing or invalid capture takes precedence over a failed check. The totals include only completed evaluations.");
  const minimums = rule => [plural(rule.min_trials,"trial"), plural(rule.min_garak_evaluations,"garak evaluation"), plural(rule.min_garak_scores,"score"), "baseline " + (rule.require_baseline ? "required" : "optional")].join(" · ");
  setting("Shared minimums · " + minimums(policy));
  setting("Each fraction is failed observations divided by total observations. Differences include changes in sample count. An imported garak report counts once per target.");
  for (const [name,item] of entries) {
    const details = item.error || [plural(item.trials,"trial"),item.garak ? plural(item.garak.total,"imported score") : "no report import",item.comparison ? "baseline " + item.comparison.revision : "no baseline"].join(" · ");
    setting(name + " · " + details);
    setting(name + " minimums · " + minimums(run.effective_policies[name]));
  }
}
function showDetail() {
  $("target").value = target;
  const box = $("insight");
  box.replaceChildren();
  const item = targets[target];
  const s = selected ? state(selected,target) : (item.error ? "error" : "na");
  const check = selected?.values.get(target);
  $("tag").className = "tag " + s;
  text("tag", {pass:"Passed",fail:"Failed",error:"Error",na:"No result"}[s]);
  if (s === "error") {
    box.append(element("h3","","Evidence error"),element("p","mono",item.error),
      element("p","","Check the capture, revision and coverage policy for this target, then rerun the gate."));
  } else if (!check) {
    box.append(element("h3","","No result"),element("p","",selected ? "This target did not include this check." : "Select another filter to see results."));
  } else {
    const rule = rules[check.rule];
    box.append(element("h3","",rule.name),element("p","",cases[check.case]));
    const stats = element("div","stats");
    const imported = check.rule === "GRK001";
    stats.append(imported ? "Failed reports" : "Failed trials", element("span","mono",check.failures + " of " + check.observations));
    const bars = element("div","trials");
    for (let i=1;i<=check.observations;i++) {
      const bad = imported ? check.failures : check.failed_trials.includes(i);
      const bar = element("span",bad ? "trial fail" : "trial");
      bar.title = (imported ? "Report" : "Trial " + i) + (bad ? " failed" : " passed");
      bars.append(bar);
    }
    box.append(stats,bars);
    if (check.failed_trials.length) box.append(element("p","mono","Failed on " + check.failed_trials.join(", ")));
    if (imported) box.append(element("p","",item.garak.passed + " of " + item.garak.total + " scores passed."));
    box.append(element("div","divider"),element("div","overline",check.rule + (check.change ? " / " + check.change : "")),
      element("p","",s === "fail" ? rule.message : rule.expected));
    if (s === "fail") {
      const callout = element("div","notice");
      callout.append(element("div","overline","Recommended fix"),element("p","",rule.fix));
      box.append(callout);
    }
  }
}
function refreshSelection() {
  for (const button of $("results").querySelectorAll("button")) {
    button.setAttribute("aria-pressed",String(button.dataset.key === selected?.key && button.dataset.name === target));
    button.closest("tr").classList.toggle("current",button.dataset.key === selected?.key);
  }
  showDetail();
}
let pageSize = aliases.length;
function renderTable() {
  const shown = rows.filter(filter[active]);
  if (!shown.includes(selected)) {
    selected = shown[0];
    if (selected) target = aliases.find(name=>state(selected,name)==="fail") || target;
  }
  for (const b of $("filters").children) b.setAttribute("aria-pressed",String(b.textContent===active));
  const available = $("heads").closest(".scroll").clientWidth;
  pageSize = Math.max(1, Math.floor((available - (compact.matches ? 143 : 270)) / (compact.matches ? 99 : 106)));
  const start = Math.floor(aliases.indexOf(target) / pageSize) * pageSize;
  const visible = aliases.slice(start, start + pageSize);
  $("pager").hidden = aliases.length <= pageSize;
  $("prev").disabled = start === 0;
  $("next").disabled = start + pageSize >= aliases.length;
  text("position", (start+1) + "–" + (start+visible.length) + " of " + aliases.length);
  $("prev").onclick = () => {target=aliases[start-pageSize]; renderTable();};
  $("next").onclick = () => {target=aliases[start+pageSize]; renderTable();};
  const head = element("tr");
  const corner = element("th","overline", "Check / case");
  corner.scope="col";
  head.append(corner);
  for (const name of visible) {
    const item=targets[name];
    const col=element("th");
    col.scope="col";
    const key=element("span","key");
    key.append(element("i","dot " + item.verdict), item.error ? "Error" : item.summary.passed + "/" + item.summary.total + " passed");
    col.append(element("span","colname",name),key);
    head.append(col);
  }
  $("heads").replaceChildren(head);
  $("results").replaceChildren();
  for (const row of shown) {
    const tr=element("tr");
    const h=element("th");
    h.scope="row";
    h.append(element("span","casetitle",describe(row)),element("span","code",row.rule ? row.rule + " · " + cases[row.case] : "Review each target"));
    tr.append(h);
    for (const name of visible) {
      const result=row.values.get(name);
      const td=element("td");
      const s=state(row,name);
      const button=element("button","cell " + s);
      button.dataset.name=name;
      button.dataset.key=row.key;
      button.append(symbol(s));
      if (s==="fail") button.append(result.failures + "/" + result.observations);
      const meaning = result ? result.failures + " of " + result.observations + " failed" : s==="error" ? "incomplete" : "not scored";
      const desc=[name,describe(row),cases[row.case],meaning].filter(Boolean).join(" · ");
      button.title=desc;
      button.setAttribute("aria-label",desc);
      button.onclick=()=>{
        target=name;
        selected=row;
        refreshSelection();
        if (stacked.matches) $("detail").scrollIntoView({block:"nearest"});
      };
      td.append(button);
      tr.append(td);
    }
    $("results").append(tr);
  }
  text("shown",shown.length+" of "+rows.length+" rows");
  $("empty").hidden=!!shown.length;
  refreshSelection();
}
function exportCsv() {
  const lines=[["target","rule","case","status","failed","observations","failed_trials","change","error"]];
  for (const [name,item] of entries) {
    if (item.error) lines.push([name,"","","error","","","","",item.error]);
    for (const row of item.checks) {
      lines.push([name,row.rule,row.case,row.status,row.failures,row.observations,row.failed_trials.join(" "),row.change || "",""]);
    }
  }
  save("release-matrix.csv",lines.map(line=>line.map(value=>'"'+String(value).replaceAll('"','""')+'"').join(",")).join("\r\n")+"\r\n","text/csv");
}
overview();
$("print").onclick=()=>window.print();
if (entries.length) {
  for (const name of Object.keys(filter)) {
    const button=element("button","",name);
    button.onclick=()=>{ active=name; renderTable(); };
    $("filters").append(button);
  }
  $("target").onchange=()=>{target=$("target").value;renderTable();};
  $("single").onclick=()=>save(target+".gate.json",JSON.stringify(targets[target],null,2)+"\n","application/json");
  $("export").onclick=exportCsv;
  window.addEventListener("resize",renderTable);
  renderTable();
}
