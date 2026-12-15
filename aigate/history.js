"use strict";
const $ = id => document.getElementById(id);
const {run, rules, cases, csv} = JSON.parse($("data").textContent);
const {releases, checks} = run;
const last = releases.length - 1;
const words = {pass:"Passed", block:"Blocked", error:"Incomplete"};
const aliases = [...new Set(checks.map(c => c.target))].sort();
let index = last, selected = null, start = 0, width;
const node = (tag, cls, value) => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (value !== undefined) el.textContent = value;
  return el;
};
const short = sha => sha.slice(0,8);
const number = i => String(i+1).padStart(2,"0");
const label = c => c.target+" · "+rules[c.rule].name;
const failed = p => p && p.failures > 0;
const total = i => checks.filter(c=>failed(c.points[i])).length;
const pointName = p => p ? (p.failures ? "Failed" : "Passed") : "No evidence";
const fact = (name,value) => {
  const el = node("div","facts");
  el.append(node("span","",name),node("b","",value));
  return el;
};
function csvDownload() {
  const url = URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"}));
  const link = node("a");
  link.href=url;
  link.download="checks.csv";
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),2000);
}
function pageWidth() {
  return Math.min(releases.length,innerWidth<=640?6:innerWidth<=1180?8:12);
}
function visible() {
  const query = $("filter").value;
  const target = $("target").value;
  return checks.filter(c=>(!target || c.target===target) &&
    (query==="all" || (query==="issues" && c.failed_releases>0)
      || (query==="latest" && failed(c.points[last]))
      || (query==="gaps" && c.points.includes(null)) || query===c.state));
}
function selectRelease(i,check,focus) {
  index = i;
  selected = check;
  if (index<start || index>=start+width) start=Math.max(0,Math.min(last+1-width,index));
  draw();
  if (focus) document.querySelector(focus)?.focus({preventScroll:true});
}
function ribbon(indices) {
  const bar = $("releases");
  bar.replaceChildren();
  for (const i of indices) {
    const r = releases[i];
    const item = node("button","commit "+r.verdict);
    item.setAttribute("aria-pressed",i===index);
    const failures = total(i);
    item.title = "Release "+number(i)+" · "+r.revision+" · "+words[r.verdict]+" · "+failures+" failed";
    item.setAttribute("aria-label",item.title);
    item.append(node("span","num",i===last?"Latest":"R"+number(i)),node("strong","",failures),
                node("span","slug",r.revision.slice(0,6)),node("i","bar"));
    item.onclick=()=>selectRelease(i,selected,".commit[aria-pressed=true]");
    bar.append(item);
  }
  const release = releases[index];
  $("verdict").className="pill "+release.verdict;
  $("verdict").textContent=words[release.verdict];
  $("sha").textContent="R"+number(index)+" / "+short(release.revision);
  $("sha").title=release.revision;
  const observed = checks.filter(c=>c.points[index]).length;
  $("counts").textContent=observed+" checked · "+(checks.length-observed)+" gaps";
  $("pager").hidden=width===releases.length;
  $("prev").disabled=start===0;
  $("next").disabled=start+width>last;
}
function details() {
  const box=$("panel"), c=selected;
  box.replaceChildren();
  if (!c) {
    box.append(node("h3","","No selection"),node("p","","Change filters to inspect a check."));
    return;
  }
  const point=c.points[index];
  const top=node("div","between");
  top.append(node("span","kicker",c.rule+" / "+c.target),node("span","pill "+c.state,c.state));
  box.append(top,node("h3","",rules[c.rule].name),node("p","",cases[c.case]));
  const focus=node("div","focus");
  focus.append(node("code","","R"+number(index)+" · "+short(releases[index].revision)));
  const units=c.rule==="GRK001"?"reports":"trials";
  focus.append(node("b",point?(failed(point)?"block":"pass"):"",point?
    point.failures+" of "+point.observations+" "+units+" failed":"No evidence for this check"));
  box.append(focus);
  if (c.first_failed) {
    const first=releases.findIndex(r=>r.revision===c.first_failed);
    const row=node("div","facts");
    const jump=node("button","","R"+number(first)+" · "+short(c.first_failed));
    jump.id="jump";
    jump.title="Jump to R"+number(first)+" · "+c.first_failed;
    jump.onclick=()=>selectRelease(first,c,"#jump");
    row.append("First failure",jump);
    box.append(row);
  }
  box.append(fact("Failed releases",c.failed_releases+" of "+c.observed_releases),
    fact("Current failure streak",c.streak),
    fact("Coverage gaps",releases.length-c.observed_releases));
  const fix=node("div");
  fix.id="fix";
  fix.append(node("div","kicker",!point?"Missing coverage":"Review guidance"),
    node("p","",!point?"Check the target list and capture results for this release. A gap cannot confirm a fix.":rules[c.rule].fix));
  box.append(fix);
}
function draw() {
  const indices=Array.from({length:width},(_,j)=>j+start);
  document.documentElement.style.setProperty("--cols",width);
  const rows=visible();
  if (!rows.includes(selected)) selected=rows[0];
  ribbon(indices);
  const grid=$("trend"), head=node("div","head"), nums=node("div","tape");
  indices.forEach(i=>nums.append(node("b",i===index?"current":"","R"+number(i))));
  head.append(node("span","","Target / Check"),node("span","","Latest"),nums);
  grid.replaceChildren(head);
  for (const c of rows) {
    const line=node("div","line"+(c===selected?" active":""));
    const title=node("div","label",label(c));
    title.append(node("small","",cases[c.case]));
    const state=node("div");
    state.append(node("span","pill "+c.state,c.state));
    const tape=node("div","tape");
    for (const i of indices) {
      const p=c.points[i];
      const btn=node("button","cell "+(!p?"gap":failed(p)?"bad":"good"),!p?"–":failed(p)?"×":"✓");
      btn.title="R"+number(i)+" · "+label(c)+" · "+cases[c.case]+" · "+pointName(p)+(p?" · "+p.failures+"/"+p.observations+" failed":"");
      btn.setAttribute("aria-label",btn.title);
      btn.setAttribute("aria-pressed",c===selected && i===index);
      btn.onclick=()=>{
        selectRelease(i,c,".cell[aria-pressed=true]");
        if (innerWidth<=940) $("panel").scrollIntoView({block:"nearest"});
      };
      tape.append(btn);
    }
    line.append(title,state,tape);
    grid.append(line);
  }
  $("empty").hidden=rows.length!==0;
  $("shown").textContent=rows.length+" of "+checks.length+" checks";
  details();
}
function init() {
  $("print").onclick=()=>window.print();
  $("export").onclick=csvDownload;
  if (run.error) {
    $("problem").hidden=false;
    $("problem").textContent="History unavailable · "+run.error;
    $("export").disabled=true;
    return;
  }
  $("app").hidden=false;
  $("mode").textContent=run.mode==="history-demo"?"Synthetic example":"Offline report";
  $("context").textContent=releases.length+" releases · "+aliases.length+" "+(aliases.length===1?"target":"targets")+" · Latest "+short(run.revision)+" · "+words[run.verdict];
  $("version").textContent="AI Endpoint Gate v"+run.version+" · Offline report";
  for (const [name,n] of [["Failed now",total(last)],["Returned",run.summary.returned],["Fixed",run.summary.fixed],["Gaps now",run.summary.unknown]]) {
    const item=node("div","metric");
    item.append(node("b","",n),node("span","",name));
    $("metrics").append(item);
  }
  aliases.forEach(name=>$("target").append(new Option(name,name)));
  selected=checks.find(c=>c.state==="returned" && c.rule==="LLM002") || checks.find(c=>failed(c.points[last])) || checks[0];
  if (!checks.some(c=>c.failed_releases)) $("filter").value="all";
  $("filter").onchange=$("target").onchange=draw;
  $("reset").onclick=()=>{$("target").value="";$("filter").value="all";draw();};
  $("prev").onclick=()=>{start=Math.max(0,start-width); selectRelease(start+width-1,selected);};
  $("next").onclick=()=>{const i=start+width;start=Math.min(i,last+1-width);selectRelease(i,selected);};
  for (const [i,r] of releases.entries()) $("paper").append(node("p","tiny","R"+number(i)+" · "+r.revision+" · "+words[r.verdict]));
  for (const c of checks) {
    const article=node("article");
    article.append(node("b","",label(c)+" · "+cases[c.case]+" · "+c.state),
      node("p","tiny",c.points.map((p,i)=>"R"+number(i)+" "+(p?p.failures+"/"+p.observations:"gap")).join("  ")));
    $("paper").append(article);
  }
  $("paper").prepend(node("h2","","Failed observations / total observations"));
  width=pageWidth();
  start=last+1-width;
  draw();
  addEventListener("resize",()=>{
    if (width!==pageWidth()) {
      width=pageWidth();
      start=Math.max(0,Math.min(index,last+1-width));
      draw();
    }
  });
}
init();
