import {
  $,
  api,
  esc,
  fmt,
  groupNames,
  i,
  label,
  named,
  opts,
  page,
  post,
  runLink,
  settings,
  sources,
  stamp,
  status,
  toast,
} from "./bench-ui.js";
import { chosen, connectData, dataHome, groups, sourceCards } from "./bench-data.js";
import { report } from "./bench-result.js";

const titles = {
  home: "新研究",
  data: "实验数据",
  history: "研究记录",
  cases: "公开图谱",
  tools: "分析工具",
  result: "研究详情",
};
const noDataExamples = [
  ["查联合标记", "在公共图谱中，POU4F1 和 ISL1 同时检出时，有多少细胞标为感觉神经元？也请查漏掉了多少。"],
  ["核对文献", "公开文献对 MEGF11 与感觉神经元分化的关系有哪些依据和争议？请区分物种和组织。"],
  ["比较时期", "在公共头部及上躯干图谱中，分时期比较 POU4F1 与 ISL1 的同检情况，哪一期样本最少？"],
];
const methods = [
  "experiment_overview",
  "experiment_expression",
  "experiment_contrast",
  "experiment_cluster",
  "experiment_identity",
];
const taskText = {
  experiment_overview: "查看各组细胞数、计数中位数和原始标签分布。",
  experiment_expression: "统计每个基因的检出率和表达量。选多个基因时，另算同一细胞同时检出的比例。",
  experiment_contrast: "比较两组的检出率和平均表达，按差异大小筛选候选基因。样本不足时仅做描述。",
  experiment_cluster: "用表达相似性重新分组，查看原标注落到了哪些新簇。最多 3 万个细胞。",
  experiment_identity: "核对神经元和外周感觉标记的组合。仅作初筛，不能断定细胞身份或发育方向。",
};
function suggestions(d) {
  if (!d) return noDataExamples;
  const g = d.profile.groups,
    chosen = Object.keys([g.annotation, g.cluster].find((x) => x && Object.keys(x).length > 1) || {})[0];
  const candidate = d.hint_gene;
  const staged = g.stage && Object.keys(g.stage).filter((x) => x !== "未提供").length > 1;
  const subtype = g.annotation?.["sensory neuron progenitor"]
    ? "感觉神经元前体（sensory neuron progenitor）"
    : "同一类细胞";
  const compare = [
    "找差异基因",
    chosen
      ? `将「${chosen}」与其他细胞对照，哪些基因更常检出？请说明数据能支持到哪一步。`
      : "根据表达重新聚类，比较最大的两群，哪些基因能帮助区分它们？",
  ];
  return [
    ["核对分组", "这份数据能按哪些条件分组？比较各组的细胞数、分布和质量，指出需要优先复核的地方。"],
    ...(d.can_screen
      ? [["筛查感觉细胞", "用这份数据的感觉和神经元标记组合筛查候选细胞，列出各组命中数、分母和可能的误判。"]]
      : []),
    ...(staged
      ? [
          [
            "比较发育时期",
            candidate
              ? candidate + " 在" + subtype + "中各时期的检出率如何？请核对样本数，说明能否支持短暂升高。"
              : "按发育时期比较细胞数和组成。哪些组可以对照，哪些组还缺少样本？",
          ],
        ]
      : []),
    ...(chosen || (d.profile.cells >= 4 && d.profile.cells <= 30000 && d.profile.genes >= 3)
      ? [compare]
      : []),
  ].slice(0, 3);
}
function menu(cfg, view) {
  const nav = (k, ic) =>
    `<a class="b-navlink" data-view="${k}" href="${page(k)}" ${view === k ? 'aria-current="page"' : ""}>${i(ic)} ${titles[k]}</a>`;
  return `<div class="b-side" id="b-side"><a class="b-brand" href="/bench"><img src="/icon.svg" alt="" width="32" height="32">NeuroAtlas</a>
    <a class="b-new" href="${page("home")}">${i("plus")}新研究</a>
    <div class="b-links">${nav("data", "db")}${nav("history", "history")}
    ${nav("tools", "tools")}${nav("cases", "play")}</div>
    <div class="b-side-history"><div class="b-between"><b>最近研究</b><a href="${page("history")}">全部</a></div>
    ${
      cfg.runs
        .slice(0, 5)
        .map(
          (r) =>
            `<a href="${runLink(r.id)}" title="${esc(r.question)}"><span class="b-led ${esc(r.status)}"></span><span>${esc(r.question)}</span></a>`,
        )
        .join("") || "<small>研究后会显示在这里</small>"
    }</div>
    <div class="b-side-tail"><small>${i("shield")} 研究记录保存在本机</small></div></div>`;
}
function history(ctx) {
  $("b-content").innerHTML =
    `<h1>研究记录</h1><p class="b-sub">查看保存的结果、使用的数据和工具调用。打开记录不会重新计算或请求模型。</p>
    <div class="b-line b-find"><input type="search" id="b-search" placeholder="按问题、基因、数据或模型查找" aria-label="查找研究"><select id="b-status" aria-label="筛选状态">${opts({ "": "全部状态", ...status }, "")}</select></div>
    <div id="b-history"></div>`;
  const refresh = () => {
    const filter = $("b-status").value,
      term = $("b-search").value.trim().toLowerCase();
    const rows = ctx.cfg.runs.filter(
      (x) =>
        (!filter || x.status === filter) &&
        [x.dataset, x.question, x.model].some((s) => s?.toLowerCase().includes(term)),
    );
    $("b-history").innerHTML =
      `<small>最近 ${ctx.cfg.runs.length} 项中有 ${rows.length} 项匹配</small><div class="b-list">${
        rows
          .map(
            (r) => `<a class="b-item" href="${runLink(r.id)}">
      <div class="b-grow"><b>${esc(r.question)}</b><small>${esc(r.dataset || (r.bench ? "参考资料" : "已有研究"))}　·　${esc(r.model)}　·　${stamp(r.created)}</small></div>
      <span class="b-status ${esc(r.status)}">${esc(status[r.status])}</span>${i("chevron")}</a>`,
          )
          .join("") || '<p class="b-empty">没有匹配的记录</p>'
      }</div>`;
  };
  $("b-search").oninput = $("b-status").onchange = refresh;
  refresh();
}

function resources(ctx) {
  const cases = ctx.view === "cases";
  const targets = [
    ["背根神经节图谱", "查看 Lu 公开数据抽样集的分群、标记与轨迹假设。", "/", "layers"],
    ["联合标记筛选", "比较五基因面板的命中、漏检与其他标注。", "/#screen", "verify"],
    ["头部队列", "核对 Xu 头部注释中的样本、胚胎和分期。", "/#cohort", "db"],
  ];
  const benchTools = methods
    .map(
      (
        k,
      ) => `<a href="${page("home", { mode: "local", method: k, ...(ctx.selected ? { data: ctx.selected } : {}) })}" class="b-item">
    <div class="b-grow"><b>${named[k]}</b><small>${taskText[k]}</small></div>${i("chevron")}</a>`,
    )
    .join("");
  $("b-content").innerHTML =
    `<h1>${titles[ctx.view]}</h1><p class="b-sub">${cases ? "查看已收录的公开数据汇总，无需配置模型。" : "选择方法后，使用本机文件或模拟数据试算。"}</p>
    ${cases ? "" : `<div class="b-list">${benchTools}</div><h2 class="b-section">公开图谱</h2><p class="b-sub">以下工具使用随附的公开数据汇总。</p>`}
    <div class="b-links-grid">${targets
      .map(([title, detail, url, ic]) => {
        return `<a class="b-card" href="${url}"><div class="b-between"><div class="b-kind">${i(ic)}</div>${i("enter")}</div><h2>${title}</h2><p>${detail}</p></a>`;
      })
      .join("")}</div>`;
}

function localSetup(ctx, d, old) {
  const available = Object.keys(d.profile.groups);
  const fields = Object.fromEntries(available.map((k) => [k, groupNames[k]]));
  const comparisons = available.filter((k) => Object.keys(d.profile.groups[k]).length >= 2);
  const t = $("b-method");
  let task = t.value;
  const prior = old?.tool === task ? old.arguments : {};
  const compare = task === "experiment_contrast",
    cluster = task === "experiment_cluster",
    expression = task === "experiment_expression";
  const clusterable = d.profile.cells >= 4 && d.profile.cells <= 30000 && d.profile.genes >= 3;
  const list = compare
    ? Object.fromEntries(comparisons.map((k) => [k, fields[k]]))
    : { ...fields, all: "全部细胞", ...(clusterable ? { recluster: "重新聚类后分组" } : {}) };
  $("b-controls").innerHTML = `<p>${taskText[task]}</p>
    <div class="b-cols">
    ${
      cluster
        ? `<label>聚类分辨率<select id="b-resolution">${opts({ 0.5: "0.5 · 较粗", 1: "1 · 默认", 1.5: "1.5 · 较细" }, prior.resolution || 1)}</select></label>`
        : `<label>按什么分组<select id="b-groups">${opts(list, prior.group_by || Object.keys(list)[0])}</select></label>`
    }
    ${expression ? `<label>每个基因的检出门槛<select id="b-threshold">${opts({ 1: "至少 1 个计数", 2: "至少 2 个计数" }, prior.threshold || 1)}</select></label>` : ""}
    ${compare ? '<label>目标组<select id="b-target"></select></label><label>对照组<select id="b-control"></select></label>' : ""}
    </div>
    ${expression || compare ? `<label>基因名 ${compare ? "· 可选，留空自动寻找" : ""}<input id="b-genes" list="b-gene-list" spellcheck="false" autocomplete="off" maxlength="320" placeholder="例如 MEGF11，多个用逗号分隔，最多 5 个" value="${esc(prior.genes?.join(", ") || "")}" ${expression ? "required" : ""}></label><datalist id="b-gene-list"></datalist>` : ""}
    ${
      !cluster && available.length
        ? `<details id="b-restrict" ${prior.subset ? "open" : ""}><summary>只看一部分细胞 · 可选</summary><div class="b-cols b-help"><label>限定范围<select id="b-filter-by">${opts({ "": "不限定", ...fields }, prior.subset_by || "")}</select></label>
    <label>组名<select id="b-filter-group"></select></label></div></details>`
        : ""
    }`;
  const rowOptions = (k) =>
    Object.fromEntries(Object.keys(d.profile.groups[k] || {}).map((v) => [v, label(v)]));
  if (compare) {
    const fill = (initial = false) => {
      const g = rowOptions($("b-groups").value);
      $("b-target").innerHTML = opts(g, initial && prior.target);
      $("b-control").innerHTML = opts({ "*": "其余全部", ...g }, (initial && prior.control) || "*");
    };
    $("b-groups").onchange = () => fill();
    fill(true);
  }
  if ($("b-genes")) {
    const genes = $("b-genes"),
      datalist = $("b-gene-list");
    let timer = 0;
    genes.oninput = () => {
      clearTimeout(timer);
      const value = genes.value;
      const q = value.split(/[,，、\s]+/).pop();
      datalist.replaceChildren();
      if (q)
        timer = setTimeout(async () => {
          try {
            const values = await api("/api/experiments", { id: d.id, genes: q }, ctx.signal);
            if (genes.value === value)
              datalist.innerHTML = values
                .map((v) => `<option value="${esc(value.slice(0, -q.length) + v)}"></option>`)
                .join("");
          } catch {}
        }, 160);
    };
  }
  if ($("b-filter-by")) {
    const fill = () => {
      const by = $("b-filter-by").value;
      $("b-filter-group").disabled = !by;
      $("b-filter-group").innerHTML = opts(by ? rowOptions(by) : { "": "全部" }, prior.subset);
    };
    $("b-filter-by").onchange = fill;
    fill();
  }
}
function localRequest() {
  const tool = $("b-method").value;
  const args = {};
  if ($("b-groups")) args.group_by = $("b-groups").value;
  if ($("b-genes"))
    args.genes = $("b-genes")
      .value.trim()
      .toUpperCase()
      .split(/[,，、\s]+/)
      .filter(Boolean);
  if ($("b-threshold")) args.threshold = Number($("b-threshold").value);
  if ($("b-resolution")) args.resolution = Number($("b-resolution").value);
  if ($("b-target")) {
    args.target = $("b-target").value;
    args.control = $("b-control").value;
  }
  if ($("b-filter-by")?.value) {
    args.subset_by = $("b-filter-by").value;
    args.subset = $("b-filter-group").value;
  }
  let q = named[tool];
  if (args.genes?.length) q += " · " + args.genes.join(" + ");
  if (args.subset) q += " · 限 " + args.subset;
  if (args.group_by) q += " · " + groupNames[args.group_by];
  if (args.target) q += ` · ${args.target} 与 ${args.control === "*" ? "其他组" : args.control}`;
  if (args.threshold) q += " · 计数 ≥ " + args.threshold;
  return { question: q, analysis: { tool, arguments: args } };
}

async function compose(ctx, params) {
  const follow = params.get("follow"),
    rerun = params.get("retry");
  let previous = follow || rerun ? await api("/api/research", { id: follow || rerun }, ctx.signal) : null;
  if (ctx.signal.aborted) return;
  const old = previous?.plan?.dataset;
  const byVersion = () => ctx.data.datasets.find((x) => x.fingerprint === old?.fingerprint);
  let d = old ? byVersion() : ctx.data.datasets.find((x) => x.id === params.get("data"));
  let engine = params.get("mode") === "local" ||
    (rerun ? previous.plan?.engine === "local" : !follow && !ctx.cfg.available) ? "local" : "model";
  const editor = {
    text: rerun ? previous.question : (params.get("draft") || "").slice(0, 600),
    selected: previous?.plan?.bench ? previous.plan.sources.slice() : ["rag", "public"],
  };
  const orig = rerun && previous.plan?.engine === "local" ? previous.plan?.actions.at(-1) : null;
  const wanted = methods.includes(params.get("method")) ? params.get("method") : null;
  const localInputs = new Map();
  let busy = false;
  function paint() {
    document.querySelector('.b-navlink[data-view="tools"]').href = page("tools", d ? { data: d.id } : {});
    const local = engine === "local";
    const missing = old && !d && previous;
    const released = !old && params.has("data") && !d;
    const same = previous?.plan?.bench && previous?.result && old?.fingerprint === d?.fingerprint;
    const ok = ctx.cfg.available;
    const possible = !!d && Object.values(d.profile.groups).some((x) => Object.keys(x).length > 1);
    const choices = methods.filter(
      (k) =>
        (k !== "experiment_contrast" || possible) &&
        (k !== "experiment_identity" || d?.can_screen) &&
        (k !== "experiment_cluster" ||
          (d?.profile.cells >= 4 && d?.profile.cells <= 30000 && d?.profile.genes >= 3)),
    );
    const trial = d?.source === "synthetic"
      ? { tool: "experiment_expression", arguments: { genes: ["POU4F1", "ISL1"], group_by: "stage", threshold: 1 } }
      : d?.source === "example" &&
      d.hint_gene === "MEGF11" &&
      d.profile.groups.annotation?.["sensory neuron progenitor"] &&
      d.profile.groups.stage
        ? {
            tool: "experiment_expression",
            arguments: {
              genes: ["MEGF11"],
              group_by: "stage",
              subset_by: "annotation",
              subset: "sensory neuron progenitor",
              threshold: 1,
            },
          }
        : null;
    const seed =
      localInputs.get(d?.id) ||
      (previous && orig) ||
      (wanted && choices.includes(wanted) && { tool: wanted, arguments: {} }) ||
      (!wanted && trial);
    const unavailable = d && wanted && !choices.includes(wanted);
    const limitations = {
      experiment_cluster: "需要 4 至 30,000 个细胞和至少 3 个可变基因。",
      experiment_identity: "需要神经元和外周感觉标记各至少 2 个。",
      experiment_contrast: "需要同一字段下至少两组细胞。",
    };
    const submit = local ? "本机计算" : ok ? "开始研究" : ctx.cfg.pending ? "验证模型 API" : "配置模型 API";
    const quote = same && follow;
    $("b-content").innerHTML =
      `<div class="b-intro"><div><h1>${previous ? (follow ? "继续追问" : "调整后再研究") : "你想研究什么？"}</h1>
      <p>${previous ? `<a href="${runLink(previous.id)}">← ${esc(previous.question)}</a>` : "选择实验数据，提出问题，逐条核对研究依据。"}</p></div>
      <div class="b-intro-art" aria-hidden="true">${motif()}</div></div>
      ${ctx.cfg.active ? `<p class="b-note">已有任务正在运行。<a href="${runLink(ctx.cfg.active)}">查看实时进度 →</a></p>` : ""}
      ${ctx.data.importing ? '<p class="b-note">有数据正在读取。<button class="b-link" id="b-resume-import">查看导入进度 →</button></p>' : ""}
      ${missing ? `<p class="b-note">请重新读取原数据「${esc(old.name)}」和相同的注释。核对版本后可继续。<a href="${page("home")}">另开新研究</a></p>` : ""}
      ${released ? '<p class="b-note">之前选择的矩阵已不在内存中，请重新选择数据，或<button class="b-link" id="b-only-public">改为只查资料</button>。</p>' : ""}
      <div class="b-between b-data-head"><h2>实验数据</h2>
        ${d || ctx.data.datasets.length ? `<button id="b-reselect" class="b-link">${d ? "更换数据" : "选择已打开的数据 · " + ctx.data.datasets.length} ${i("down")}</button>` : "<small>仅查参考资料时可跳过</small>"}
      </div>
      ${d ? chosen(d) : sourceCards(ctx)}
      ${local && unavailable ? `<div class="b-note">本次数据无法使用「${named[wanted]}」。${limitations[wanted]}请更换数据或选择其他分析。</div>` : ""}
      <form id="b-compose" class="b-compose">
        <div class="b-between b-mode"><div class="b-switch" role="group" aria-label="运行方式">
          <button type="button" data-mode="model" aria-pressed="${!local}">${i("spark")}模型研究</button>
          <button type="button" data-mode="local" aria-pressed="${local}">${i("tools")}本机试算</button></div>
          ${local ? "<small>手选工具，不调用 API</small>" : ok ? `<button type="button" class="b-model-btn" id="b-choose-model">${esc(ctx.cfg.model)} ${i("settings")}</button>` : ""}
        </div>
        ${
          local
            ? d
              ? `<div class="b-stack b-calc"><label>分析方法<select id="b-method">${opts(Object.fromEntries(choices.map((x) => [x, named[x]])), seed?.tool || choices[0])}</select></label><div class="b-stack" id="b-controls"></div></div>`
              : `<p class="b-empty">${wanted ? "已选择「" + named[wanted] + "」。" : ""}先在上方选择实验矩阵，或试用模拟数据。</p>`
            : `<textarea id="b-question" aria-label="研究问题" rows="4" maxlength="600" placeholder="${d ? (d.hint_gene ? `例如，这份数据里，哪些细胞更常表达 ${esc(d.hint_gene)}？请按组比较，并核对样本量。` : "例如，这份数据能分出哪些细胞群？有哪些基因能区分它们？") : "例如，POU4F1 和 ISL1 一起出现，能帮助识别感觉神经元吗？"}">${esc(editor.text)}</textarea>
        <div class="b-suggest">${suggestions(d)
          .map(([key], j) => `<button type="button" data-example="${j}">${esc(key)} ${i("enter")}</button>`)
          .join("")}</div>
        <div class="b-range"><div class="b-checks"><span>${d ? "补充证据" : "参考资料"}</span>${Object.entries(
          sources,
        )
          .map(
            ([k, name]) =>
              `<label><input type="checkbox" name="source" value="${k}" ${editor.selected.includes(k) ? "checked" : ""}>${name}</label>`,
          )
          .join("")}</div>
        <details><summary>来源范围</summary><p>公共图谱用于比较已收录的人胚标记基因。联合标记筛选使用五基因面板。文献仅检索随附的公开证据卡。${!d ? " 未选矩阵时只研究参考资料。" : ""}</p></details></div>
        ${quote ? '<p class="b-note">将附上次问题和结论供模型理解追问。本次证据需重新取得。</p>' : ""}
        ${d && ok && d.source !== "example" ? `<label class="b-share"><input id="b-share" type="checkbox">允许本次向 ${esc(new URL(ctx.cfg.url).host)} 发送问题、追问背景、分组名、汇总统计和所选参考证据。原始矩阵、文件名和条码留在本机。</label>` : ""}`
        }
        <div class="b-compose-end b-between">
          <small id="b-privacy">${local ? "计算只在本机运行，结果自动保存。" : ok ? (d && d.source !== "example" ? "模型将先列计划，再调用工具。可能产生 API 费用。" : "问题、汇总和公开证据将发送给指定 API。可能计费。") : "模型会先列出计划，再按结果选择工具。也可以切换到本机试算。"}</small>
          <button class="primary" id="b-submit" type="submit">${submit} ${i("arrow")}</button>
        </div><p role="alert" class="b-error" id="b-start-error"></p>
      </form>
      <div class="b-under"><span>${d ? esc(groups(d)) : "已保存的研究无需连接模型即可查看。"}</span><a href="${page("cases")}">查看公开图谱 ${i("arrow")}</a></div>`;

    const form = $("b-compose"),
      go = $("b-submit"),
      problem = $("b-start-error");
    const ask = $("b-question");
    const update = () => {
      if (!local) {
        editor.text = ask.value;
        editor.selected = new FormData(form).getAll("source");
      } else if (d && $("b-method")) localInputs.set(d.id, localRequest().analysis);
      go.disabled =
        busy || ((local || ok) && Boolean(ctx.cfg.active || missing || released || (local && !d)));
    };
    form.oninput = () => {
      update();
      problem.textContent = "";
    };
    form.querySelectorAll("[data-mode]").forEach(
      (b) =>
        (b.onclick = () => {
          if (engine !== b.dataset.mode) {
            update();
            engine = b.dataset.mode;
            paint();
          }
        }),
    );
    if (!local) {
      if ($("b-choose-model")) $("b-choose-model").onclick = () => settings(ctx);
      form.querySelectorAll("[data-example]").forEach(
        (b) =>
          (b.onclick = () => {
            ask.value = suggestions(d)[b.dataset.example][1];
            update();
            ask.focus();
          }),
      );
      ask.onkeydown = (e) => {
        if (!e.isComposing && e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
          e.preventDefault();
          form.requestSubmit();
        }
      };
    } else if (d) {
      localSetup(ctx, d, seed);
      $("b-method").onchange = () => {
        localSetup(ctx, d, null);
        update();
      };
    }
    if ($("b-detach"))
      $("b-detach").onclick = () => {
        d = null;
        params.delete("data");
        paint();
      };
    if ($("b-only-public"))
      $("b-only-public").onclick = () => {
        params.delete("data");
        engine = "model";
        paint();
      };
    update();
    form.onsubmit = async (e) => {
      e.preventDefault();
      update();
      if (go.disabled) return;
      if (!local && !ok) {
        settings(ctx);
        return;
      }
      if (!local && !editor.text.trim()) {
        problem.textContent = "请写下研究问题，或点上方的示例。";
        ask.focus();
        return;
      }
      if (!local && !d && !editor.selected.length) {
        problem.textContent = "请选择一份实验数据或一种参考资料。";
        return;
      }
      if ($("b-share") && !$("b-share").checked) {
        problem.textContent = "请核对发送范围后勾选授权。也可改用本机试算。";
        $("b-share").focus();
        return;
      }
      const payload = {
        dataset: d?.id || null,
        engine,
        ...(local
          ? localRequest()
          : {
              question: editor.text.trim(),
              revision: ctx.cfg.revision,
              sources: editor.selected,
              share: !!$("b-share")?.checked,
            }),
        parent: quote && !local ? previous.id : null,
      };
      form.inert = true;
      busy = true;
      go.textContent = "正在提交…";
      try {
        const r = await post("experiments/start", payload, ctx.signal);
        if (!ctx.signal.aborted) location.assign(runLink(r.id));
      } catch (err) {
        if (!ctx.signal.aborted) {
          form.inert = false;
          busy = false;
          go.textContent = submit;
          problem.textContent = err.message;
        }
      }
    };
  }
  ctx.select = (x) => {
    d = x;
    if (previous && d.fingerprint !== old?.fingerprint) {
      previous = null;
      editor.text = "";
      window.history.replaceState(null, "", page("home"));
      toast("数据已更换，本次从新问题开始。");
    }
    paint();
  };
  ctx.refresh = paint;
  paint();
}

// An abstract expression scatter, separate from calculated figures and inaccessible as data.
function motif() {
  const points = [];
  let seed = 404;
  const noise = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (const [cx, cy, sx, sy, rot, n, fill] of [
    [70, 53, 58, 14, -20, 90, "#66b0a2"],
    [137, 35, 38, 19, 36, 100, "#227e72"],
    [194, 59, 43, 13, -33, 74, "#79b7b2"],
    [213, 20, 23, 8, -12, 30, "#d89c5c"],
  ]) {
    points.push(`<g transform="translate(${cx} ${cy}) rotate(${rot})" fill="${fill}">`);
    for (let j = 0; j < n; j++) {
      const a = noise() * 2 * Math.PI,
        r = Math.sqrt(noise());
      points.push(
        `<circle cx="${(sx * r * Math.cos(a)).toFixed(1)}" cy="${(sy * r * Math.sin(a)).toFixed(1)}" r="${(0.7 + noise() * 1.5).toFixed(1)}" opacity="${(0.3 + noise() * 0.6).toFixed(1)}"/>`,
      );
    }
    points.push("</g>");
  }
  return `<svg viewBox="0 0 250 100" fill="none">${points.join("")}</svg>`;
}

export async function renderBench(signal, params, cfg) {
  const view = params.has("run")
    ? "result"
    : Object.hasOwn(titles, params.get("desk"))
      ? params.get("desk")
      : "home";
  document.title = titles[view] + " · NeuroAtlas";
  $("body").removeAttribute("aria-live");
  $("body").innerHTML = `<div id="b-shell" class="b">
    ${menu(cfg, view)}
    <button id="b-veil" aria-label="收起菜单" tabindex="-1"></button>
    <div class="b-work"><div class="b-top">
      <button class="icon" id="b-menu" aria-expanded="false" aria-controls="b-side" aria-label="导航菜单">${i("menu")}</button>
      <div class="b-line"><a class="b-crumb" href="/">感觉神经元研究台</a> ${i("chevron")}<b>${titles[view]}</b></div>
      <button id="b-api"></button>
    </div><div id="b-content" class="b-content b-${view}"><p class="loading">正在读取本机记录…</p></div></div>
    <dialog id="b-modal" aria-labelledby="b-dialog-title"></dialog>
    <div id="b-toast" role="status" hidden></div></div>`;
  const ctx = {
    view,
    cfg,
    signal,
    selected: params.get("data"),
    select: (d) => location.assign(page("home", { data: d.id })),
    async reloadData() {
      this.data = await api("/api/experiments", {}, signal);
    },
    modelChanged() {
      $("b-api").innerHTML =
        `<span class="b-led ${cfg.available ? "is-ok" : ""}"></span>${cfg.available ? "模型 API 已启用" : cfg.pending ? "模型 API 待验证" : "配置模型 API"} ${i("settings")}`;
      this.refresh?.();
    },
  };
  ctx.modelChanged();
  $("b-api").onclick = () => {
    toggle(false);
    settings(ctx);
  };
  function toggle(open) {
    document.body.classList.toggle("b-menu-open", open);
    $("b-menu").setAttribute("aria-expanded", String(open));
  }
  $("b-menu").onclick = () => toggle(true);
  $("b-veil").onclick = () => toggle(false);
  document.addEventListener(
    "keydown",
    (e) => {
      if (e.key === "Escape") toggle(false);
    },
    { signal },
  );
  try {
    if (view === "history") return history(ctx);
    if (view === "tools" || view === "cases") return resources(ctx);
    if (view === "result") return await report(ctx, params.get("run"));
    await ctx.reloadData();
    if (signal.aborted) return;
    connectData(ctx);
    if (view === "data") return dataHome(ctx);
    return await compose(ctx, params);
  } catch (e) {
    if (!signal.aborted)
      $("b-content").innerHTML =
        `<section class="b-card"><h2>此页面暂时无法打开</h2><p class="b-error">${esc(e.message)}</p><a href="/bench">回工作台</a> · <a href="/">公开图谱</a></section>`;
  }
}

const signal = new AbortController().signal;
api("/api/research", {}, signal)
  .then((cfg) => renderBench(signal, new URLSearchParams(location.search), cfg))
  .catch((err) => {
    $("body").textContent = "无法读取本机研究记录。" + err.message;
  });
