"use strict";
const $ = id => document.getElementById(id);
const count = n => n.toLocaleString("en-US");
const percent = (n, total) => (100 * n / total).toFixed(1) + "%";
const canvas = $("plot"), ctx = canvas.getContext("2d");
const colors = ["#008b7c", "#365ea5", "#e48140", "#9c64b9", "#469eb5", "#b7a047",
  "#647bb1", "#c85c79", "#6d9b49", "#806bd4", "#b87650", "#bc62aa", "#42a181"];
let data, groups, current, points = [], generation = 0;
function make(tag, content, parent) {
  const child = document.createElement(tag);
  child.textContent = content;
  parent.append(child);
  return child;
}
function rate(group, gene) {
  const n = group.markers.find(m => m.gene === gene)?.n;
  return n == null ? null : n / group.n;
}
function palette(id, gene) {
  if (!gene) return colors[Number(id) % colors.length];
  const r = rate(groups.get(id), gene);
  if (r == null) return "#aaa";
  return "rgb(" + [220 - 220 * r, 235 - 136 * r, 239 - 151 * r].join(",") + ")";
}
function draw() {
  if (!current) return;
  const width = canvas.clientWidth, height = canvas.clientHeight, ratio = window.devicePixelRatio || 1;
  canvas.width = width * ratio;
  canvas.height = height * ratio;
  ctx.scale(ratio, ratio);
  const map = data.map, gene = $("color").value, margin = width < 430 ? 21 : 29;
  const scale = Math.min((width - margin * 2) / map.width, (height - margin * 2) / map.height);
  const size = Math.min(1.1, width / 490);
  const centers = new Map(), fills = new Map();
  for (const id of groups.keys()) {
    centers.set(id, {x: 0, y: 0, n: 0});
    fills.set(id, palette(id, gene));
  }
  points = map.points.map(([x, y, id, n]) => {
    const px = width / 2 + (x - map.width / 2) * scale;
    const py = height / 2 - (y - map.height / 2) * scale;
    const center = centers.get(id);
    center.x += px * n; center.y += py * n; center.n += n;
    return {x: px, y: py, id, n};
  });
  const order = [...points].sort((a,b) => Number(a.id === current.id) - Number(b.id === current.id));
  for (const p of order) {
    const active = current.id === p.id;
    ctx.globalAlpha = active ? 0.98 : gene ? 0.83 : 0.69;
    ctx.fillStyle = fills.get(p.id);
    const radius = map.binned ? 1 + Math.sqrt(p.n) * 0.87 : 1.45;
    ctx.beginPath();
    ctx.arc(p.x, p.y, size * radius * (active ? 1.14 : 1), 0, 2 * Math.PI);
    ctx.fill();
  }
  ctx.globalAlpha = 1;
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  const placed = [];
  const priority = [current.id, ...[...groups.keys()].filter(k => k !== current.id)];
  for (const id of priority) {
    const c = centers.get(id), active = id === current.id;
    const x = c.x / c.n, cy = c.y / c.n;
    const y = active ? cy + (cy > height / 2 ? -28 : 28) : cy;
    if (!active && placed.some(p => Math.abs(p.x - x) < 35 && Math.abs(p.y - y) < 21)) continue;
    placed.push({x, y});
    ctx.font = active ? "bold 13px system-ui" : "600 11px system-ui";
    if (active) {
      ctx.strokeStyle = "#113f45"; ctx.lineWidth = 1.4;
      ctx.beginPath(); ctx.arc(x, cy, 12, 0, 2 * Math.PI); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(x, cy + Math.sign(y - cy) * 12); ctx.lineTo(x, y); ctx.stroke();
      ctx.fillStyle = "#113f45"; ctx.beginPath();
      ctx.roundRect(x - 18, y - 11, 36, 22, 7); ctx.fill();
    } else {
      ctx.lineJoin = "round"; ctx.lineWidth = 4; ctx.strokeStyle = "rgba(255,255,255,.91)";
      ctx.strokeText("L" + id, x, y);
    }
    ctx.fillStyle = active ? "white" : "#30434d";
    ctx.fillText("L" + id, x, y);
  }
  $("legend").hidden = !gene;
}
function near(event) {
  let hit = null, best = 13 * 13;
  for (const point of points) {
    const dist = (point.x - event.offsetX) ** 2 + (point.y - event.offsetY) ** 2;
    if (dist < best) { best = dist; hit = point; }
  }
  return hit ? groups.get(hit.id) : null;
}
canvas.onpointermove = event => {
  const g = near(event), tip = $("tip");
  tip.hidden = !g;
  if (!g) return;
  const gene = $("color").value, r = rate(g, gene);
  tip.textContent = "L" + g.id + " · " + count(g.n) + " 个核 · " +
    (gene && r != null ? gene + " " + percent(r, 1) : g.title);
  tip.style.left = Math.max(4, Math.min(event.offsetX + 10, canvas.clientWidth - tip.offsetWidth - 3)) + "px";
  tip.style.top = Math.max(4, event.offsetY - 42) + "px";
};
canvas.onpointerleave = () => { $("tip").hidden = true; };
canvas.onclick = e => { const g = near(e); if (g) choose(g.id); };
async function ask(question, scroll = false) {
  const ticket = ++generation;
  $("answerTitle").textContent = "正在核对…";
  $("summary").replaceChildren(); $("sources").replaceChildren();
  if (scroll) $("answer").scrollIntoView({block:"nearest", behavior:"smooth"});
  try {
    const response = await fetch("/api/ask", {method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({question, group:current.id})});
    const answer = await response.json();
    if (ticket !== generation) return;
    if (!response.ok) throw new Error(answer.error || "请核对输入内容");
    $("answerTitle").textContent = answer.title;
    for (const line of answer.summary.split("\n").filter(Boolean)) make("p", line, $("summary"));
    for (const item of answer.links) {
      const link = make("a", item.label + " ↗", $("sources"));
      link.href = item.url; link.rel = "noreferrer"; link.target = "_blank";
    }
  } catch (error) {
    if (ticket !== generation) return;
    $("answerTitle").textContent = "未取得可核对的答案";
    $("summary").textContent = error.message;
  }
}
function choose(id) {
  current = groups.get(id);
  $("prompt").value = "";
  $("group").value = id;
  $("title").textContent = "L" + id + " · " + current.title;
  $("support").textContent = current.support + "  ·  " + current.n + " 个核中，" + current.core + " 个满足感觉神经元标记组合";
  $("download").href = "/report/L" + id + ".md";
  $("scope").textContent = "当前选择 · L" + id;
  $("markers").replaceChildren();
  for (const gene of ["POU4F1", "ISL1", "NTRK3"]) {
    const r = rate(current, gene);
    const column = make("div", "", $("markers"));
    const name = make("div", gene, column);
    name.className = "marker between";
    make("span", r == null ? "未测量" : percent(r,1), name);
    if (r != null) make("progress", "", column).value = r;
  }
  draw();
  ask("这个群的身份证据与争议");
}
function fillTable() {
  const totals = {cells:0, TG:0, DRG:0};
  const counts = (row, entry) => {
    for (const n of [entry.cells, entry.TG, entry.DRG, entry.TG + entry.DRG]) make("td", count(n), row);
  };
  for (const sample of [...data.samples].sort((a,b) => a.embryo.localeCompare(b.embryo))) {
    const row = make("tr", "", $("samples"));
    make("td", sample.embryo, row); make("td", sample.stage, row);
    const button = make("button", sample.sample, make("td", "", row));
    button.onclick = () => { $("prompt").value = sample.sample + " 有多少感觉类细胞？"; ask($("prompt").value, true); };
    make("td", sample.region, row); counts(row, sample);
    for (const k in totals) totals[k] += sample[k];
  }
  const row = make("tr", "", $("totals"));
  make("td", "合计", row).colSpan = 4; counts(row, totals);
}
// The annotation screen covers the full public cohorts, independently of the selected map cluster.
function renderScreen(report) {
  const host = $("screen-output"), details = report.details;
  const joint = details.genes.join(" + "), first = details.screens[0];
  const [a,n,b] = first.rules[joint];
  const ratio = (x,y) => y ? percent(x,y) : "—";
  const lines = report.summary.split("\n");
  make("h3", joint + " · 每个基因至少 1 个计数", host);
  const stats = make("dl", "", host);
  stats.className = "screen-stats";
  for (const [label,total] of [["筛出后符合目标标注的比例",a+b],["找回的目标占全部目标的比例",n]]) {
    const box = make("div", "", stats);
    make("dt", label, box);
    const value = make("dd", ratio(a,total), box);
    make("span", count(a) + " / " + count(total), value);
    const meter = make("progress", "", box);
    meter.max = total || 1;
    meter.value = a;
    meter.setAttribute("aria-label", label);
  }
  function table(parent, byUnit) {
    const area = make("div", "", parent);
    area.className = "table-wrap";
    const tab = make("table", "", area);
    const head = tab.createTHead().insertRow();
    for (const col of [byUnit ? "阶段 / " + details.unit : "筛选条件","每基因计数","找回目标","漏掉目标","其他标注中命中","筛出后符合标注"]) {
      make("th", col, head).scope = "col";
    }
    const body = tab.createTBody();
    for (const screen of details.screens) {
      for (const [name,[x,total,y,other]] of Object.entries(byUnit ? screen.units : screen.rules)) {
        const row = body.insertRow();
        if (name === joint) row.className = "joint";
        for (const v of [name,"≥ " + screen.threshold,count(x) + " / " + count(total),count(total-x),
          count(y) + " / " + count(other),ratio(x,x+y)]) make("td", v, row);
      }
    }
  }
  table(host, false);
  const more = make("details", "", host);
  make("summary", "按" + details.unit + "查看 · " + Object.keys(first.units).length + " 组", more);
  table(more, true);
  const rest = Object.entries(first.other_labels).map(([label,m]) => label + " × " + count(m));
  if (rest.length) make("p", "门槛为 1 时同时命中的其他标注（最多五类）　" + rest.join("　"), host);
  for (const line of lines.slice(-2)) make("p", line, host);
  const links = make("div", "", host);
  links.className = "screen-links";
  for (const item of report.links) {
    const link = make("a", item.label + " ↗", links);
    link.href = item.url; link.rel = "noreferrer"; link.target = "_blank";
  }
}
function setupScreen({cohorts,genes}) {
  const target = $("screen-cohort"), period = $("screen-stage"), choices = $("screen-genes");
  const output = $("screen-output"), save = $("save-screen");
  let revision = 0;
  for (const [value,entry] of Object.entries(cohorts)) target.add(new Option(entry.label, value));
  for (const gene of genes) {
    const label = make("label", "", choices);
    const input = make("input", "", label);
    input.type = "checkbox"; input.value = gene;
    input.checked = ["POU4F1","ISL1"].includes(gene);
    label.append(gene);
  }
  async function update() {
    const ticket = ++revision;
    const selected = [...choices.querySelectorAll(":checked")].map(input => input.value);
    if (save.hasAttribute("href")) {
      URL.revokeObjectURL(save.href);
      save.removeAttribute("href");
    }
    save.hidden = true;
    output.textContent = selected.length ? "正在核对…" : "请至少选择一个基因。";
    if (!selected.length) return;
    try {
      const response = await fetch("/api/screen", {method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({cohort:target.value, stage:period.value, genes:selected.join(" ")})});
      const report = await response.json();
      if (ticket !== revision) return;
      if (!response.ok) throw new Error(report.error || "筛选失败，请检查输入。");
      output.replaceChildren();
      renderScreen(report);
      save.download = ["NeuroAtlas",target.value,period.value,...selected].join("-") + ".json";
      save.href = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)], {type:"application/json"}));
      save.hidden = false;
    } catch (error) {
      if (ticket === revision) output.textContent = error.message;
    }
  }
  target.onchange = () => {
    period.replaceChildren(new Option("全部阶段","all"));
    for (const age of cohorts[target.value].stages) period.add(new Option(age,age));
    update();
  };
  choices.onchange = period.onchange = update;
  target.onchange();
}
async function start() {
  const response = await fetch("/api/view");
  if (!response.ok) throw new Error("请通过终端显示的本机地址访问研究台");
  data = await response.json();
  groups = new Map(data.groups.map(g => [g.id, g]));
  $("query").textContent = count(data.query); $("reference").textContent = count(data.reference);
  $("total").textContent = groups.size;
  $("mode").textContent = data.map.binned ? "公开汇总 · 点大小表示网格内核数" : "本次分析 · 逐核投影";
  $("hint").textContent = "查询样本、标记检出率和 " + data.papers + " 张文献卡。回答由本地数据生成。";
  for (const group of groups.values()) $("group").add(new Option("L" + group.id + " · " + group.n + " 核", group.id));
  for (const m of data.groups[0].markers) {
    if (m.n != null) $("color").add(new Option(m.gene + " 检出率", m.gene));
  }
  $("group").onchange = () => choose($("group").value);
  $("color").onchange = draw;
  for (const [label, q] of [["共检出", "NTRK3 和 RUNX3 共检出多少？"], ["身份依据", "这个群有哪些反例和支持证据？"],
    ["参考映射", "参考映射通过了多少？"], ["拟时序", "哪些拟时序路径有支持？"],
    ["头部样本", "h9a 和 h9b 是同一个胚胎吗？"], ["查文献", "文献如何解释双细胞？"]]) {
    const button = make("button", label, $("suggestions"));
    button.onclick = () => { $("prompt").value = q; ask(q); };
  }
  $("form").onsubmit = e => { e.preventDefault(); ask($("prompt").value); };
  $("prompt").onkeydown = e => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("form").requestSubmit(); }
  };
  fillTable();
  $("open-bench").hidden = !data.experiments;
  setupScreen(data.screen);
  choose((data.groups.find(g => g.support.startsWith("组合与参考一致")) || data.groups[0]).id);
  new ResizeObserver(draw).observe(canvas);
}
start().catch(error => {
  $("error").textContent = error.message;
  $("error").hidden = false;
});
