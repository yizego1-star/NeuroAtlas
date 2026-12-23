import {
  $,
  api,
  dialog,
  downloadJSON,
  esc,
  fmt,
  groupNames,
  i,
  label,
  named,
  origin,
  page,
  post,
  runLink,
  sources,
  stamp,
  status,
  toast,
} from "./bench-ui.js";
import { dataDetails } from "./bench-data.js";

function kind(s, data) {
  if (s.tool.startsWith("experiment_")) {
    if (data.source === "synthetic") return ["模拟数据", "仅演示软件功能，不代表实际测量。", "lab"];
    return [origin[data.source], "来自本轮选择的矩阵，按可分析的细胞或核计数。", "lab"];
  }
  if (s.tool === "literature_search") return ["文献卡", "核对原文、适用范围与限制。", "paper"];
  return ["公共图谱", "来自公开队列，分母与所选实验分开计算。", "reference"];
}

function source(link) {
  return link.url?.startsWith("https://")
    ? `<a href="${esc(link.url)}" rel="noreferrer" target="_blank">${esc(link.label)} ↗</a>` : "";
}

function reportHTML(r) {
  const result = r.result;
  const ref = (id) => `<button class="b-ref" data-ref="${esc(id)}">${esc(id)}</button>`;
  const items = (list) => list.map((v) => `<li>${esc(v).replace(/\[(E\d+)\]/g, (_, id) => ref(id))}</li>`).join("");
  const findings = result.findings.map((f) =>
    `<li>${esc(f.text)} ${f.evidence.map(ref).join(" ")}</li>`).join("");
  return `${r.plan.dataset?.source === "synthetic" ? '<small>模拟数据仅演示软件功能，不代表生物学测量。</small>' : ""}
    <h2>结论</h2><p class="rs-conclusion">${esc(result.conclusion)}</p>
    <h3>主要发现</h3><ul>${findings}</ul>
    <h3>解读限制</h3><ul>${items(result.limitations)}</ul>
    <h3>下一步</h3><ul>${items(result.next_steps)}</ul>`;
}

function table(headers, rows, caption, rateColumn = -1) {
  if (!rows?.length) return "";
  const row = (values) =>
    values
      .map((value, j) => {
        const text = esc(typeof value === "number" ? fmt(value) : (value ?? "—"));
        if (!j) return `<th scope="row">${esc(label(value))}</th>`;
        if (j === rateColumn && Number.isFinite(value) && value >= 0 && value <= 100)
          return `<td><span class="b-bar"><progress aria-hidden="true" max="100" value="${value}"></progress>${text}%</span></td>`;
        return `<td>${text}</td>`;
      })
      .join("");
  return `<div class="b-table" tabindex="0" role="region" aria-label="${esc(caption)}"><table>
    <caption>${esc(caption)}</caption><thead><tr>${headers.map((v) => `<th scope="col">${esc(v)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map((v) => `<tr>${row(v)}</tr>`).join("")}</tbody></table></div>`;
}

const interpret = {
  experiment_expression:
    "检出率回答有多少细胞出现该信号。每万计数反映整组相对表达量。多个基因同检要求它们出现在同一个细胞。",
  experiment_contrast:
    "两组检出率的差距说明哪些基因更常出现。log₂ 倍数大于 0 表示目标组平均表达较高，q 为空表示未得到校正后的显著性结果。",
  experiment_overview:
    "先看每组有多少细胞，再看测到的计数和基因数。样本很少或测序较浅时，组间差异可能来自抽样。",
  experiment_cluster:
    "新簇是表达相似的一群细胞。对照原始标签，查看同一新簇里是否混合了多种细胞或来自同一样本。",
  experiment_identity:
    "候选比例表示有多少细胞符合这套标记规则。实际身份还要结合位置、发育时期和其他标记判断。",
  marker_screen: "找回率表示原标注的目标有多少被找到。命中准确率表示筛出的细胞中有多少符合目标标注。",
};
const field = {
  group: "分群",
  group_by: "分组",
  subset_by: "限定范围",
  subset: "只看",
  threshold: "计数门槛",
  resolution: "聚类分辨率",
  genes: "基因",
  target: "目标组",
  control: "对照组",
  scope: "范围",
  query: "检索词",
  sort: "排序",
  context: "背景",
  mode: "模式",
  depth: "抽样深度",
  map: "图谱",
  stage: "时期",
  cohort: "群体",
  branch: "分支",
};
function parameters(args) {
  return Object.entries(args || {})
    .filter(([k, v]) => field[k] && v !== "" && v != null && String(v))
    .map(([k, v]) => {
      const val = ["group_by", "subset_by"].includes(k)
        ? groupNames[v]
        : k === "control" && v === "*"
          ? "其余细胞"
          : Array.isArray(v)
            ? v.join(" + ")
            : label(v);
      return `<span>${field[k]} <b>${esc(val ?? v)}</b></span>`;
    })
    .join("");
}
function experimentTable(s, n) {
  const d = s.details;
  const group = groupNames[s.arguments?.group_by];
  const cap = group ? "按" + group + "统计" : s.title;
  return table(
    d.columns,
    n ? d.rows.slice(0, n) : d.rows,
    cap,
    ["experiment_expression", "experiment_identity"].includes(s.tool) ? 3 : -1,
  );
}
function readable(s) {
  const d = s.details;
  if (s.tool.startsWith("experiment_")) return experimentTable(s);
  if (s.tool === "marker_screen") {
    return d.screens.map((screen) => table(
      ["标记", "目标命中", "目标总数", "其他命中", "其他总数"],
      Object.entries(screen.rules).map(([key, counts]) => [key, ...counts]),
      "每个基因计数 ≥ " + screen.threshold,
    )).join("");
  }
  if (s.tool === "gene_detection") return table(
    ["群", "检出数", "总数"], d.counts.map((v) => [v.group, v.detected, v.total]), d.genes.join(" + "));
  return "";
}

function openEvidence(r, s) {
  const [from, detail, tone] = kind(s, r.plan?.dataset),
    d = s.details || {};
  const print = (value) => esc(JSON.stringify(value, null, 2));
  const links = (s.links || []).map(source).filter(Boolean);
  const limit = d.limit || d.局限;
  dialog(
    s.id + " · " + s.title,
    `<div class="b-stack b-evidence">
    <div class="b-line b-meta"><span class="b-tag ${tone}">${from}</span>${esc(detail || "")}${d.input ? " · " + esc(d.input) : ""}</div>
    ${s.purpose ? `<div><h3>为什么查</h3><p>${esc(s.purpose)}</p></div>` : ""}
    <div class="b-args">${parameters(s.arguments)}</div>
    <div class="b-tint"><b>${esc(s.summary)}</b>${interpret[s.tool] ? `<p>${interpret[s.tool]}</p>` : ""}</div>
    ${readable(s)}
    ${d.method ? `<div><h3>计算方法</h3><p>${esc(d.method)}</p></div>` : ""}
    ${typeof limit === "string" ? `<div class="b-note"><b>解读限制</b>　${esc(limit)}</div>` : ""}
    ${links.length ? `<div class="b-citations"><h3>查看来源</h3>${links.join("")}</div>` : ""}
    <details class="b-raw"><summary>工具参数、原始返回与校验值</summary>
      <pre tabindex="0">${print({ tool: s.tool, arguments: s.arguments, time: s.time, seconds: s.seconds, sha256: s.sha256, details: d })}</pre>
    </details><div class="b-between"><small>${esc(s.tool)}${s.seconds != null ? " · " + fmt(s.seconds) + " 秒" : ""}</small>
    <button class="outline" id="b-json">保存这条证据 ↓</button></div>
    </div>`,
    true,
  );
  $("b-json").onclick = () => downloadJSON(s, r.id + "-" + s.id);
}

function steps(r) {
  const used = new Set(r.result?.findings.flatMap((f) => f.evidence) || []);
  const citedOutside = new Set(
    [r.result?.conclusion, ...(r.result?.next_steps || []), ...(r.result?.limitations || [])]
      .join("\n")
      .match(/(?<=\[)E\d+(?=\])/g) || [],
  );
  const rows = r.steps
    .map((s) => {
      const [from, , tone] = kind(s, r.plan?.dataset);
      const cited = used.has(s.id) ? "主要发现引用" : citedOutside.has(s.id) ? "正文引用" : "仅供核对";
      const text = String(s.summary || "");
      const brief = text.length > 150 ? text.slice(0, 150) + "…" : text;
      return `<button class="b-step" data-ref="${esc(s.id)}"><span class="b-eid">${esc(s.id)}</span><span class="b-grow">
      <span class="b-line"><b>${esc(s.title)}</b><span class="b-tag ${tone}">${from}</span>${r.result ? `<small>${cited}</small>` : ""}</span>
      ${s.purpose && r.plan?.engine !== "local" ? `<small>${esc(s.purpose)}</small>` : ""}
      <span class="b-summary">${esc(brief)}</span></span>${i("chevron")}</button>`;
    })
    .join("");
  const problems = (r.failures || [])
    .map(
      (f) => `<div class="b-note"><b>${esc(named[f.tool] || f.tool)} · 未取得结果</b>
    <p>${esc(f.error)}</p>${f.arguments ? `<div class="b-args">${parameters(f.arguments)}</div>` : ""}</div>`,
    )
    .join("");
  if (!rows && !problems) return "";
  return `<section class="b-section" id="b-trace">
    <h2>工具与证据 · ${r.steps.length}</h2><p class="b-sub">按实际执行顺序排列。点开查看输入、计算方法、原表或文献出处。</p>
    ${rows ? `<div class="b-list">${rows}</div>` : ""}${problems}
    ${r.reused?.length ? `<p class="b-sub">${r.reused.length} 次相同查询复用了已有结果　${r.reused.map((a) => esc(a.id)).join("、")}。</p>` : ""}</section>`;
}

function planned(r) {
  const plan = r.plan || {},
    local = plan.engine === "local";
  const outline = r.outline || [];
  const tokens = {
    input_tokens: "输入",
    prompt_tokens: "输入",
    output_tokens: "输出",
    completion_tokens: "输出",
    total_tokens: "合计",
  };
  const meta = `<div class="b-args"><span>执行方式 <b>${local ? "本机工具" : esc(r.model)}</b></span>${r.protocol && !local ? `<span>接口 <b>${esc(r.protocol)}</b></span>` : ""}
    ${r.tool_requests != null ? `<span>工具请求 <b>${fmt(r.tool_requests)} 次</b></span>` : ""}${Object.entries(
      r.usage || {},
    )
      .filter(([k, v]) => Number.isFinite(v) && tokens[k])
      .map(([k, v]) => `<span>${tokens[k]} <b>${fmt(v)} token</b></span>`)
      .join("")}</div>`;
  return `<details class="b-card b-plan" ${r.status === "running" ? "open" : ""}>
    <summary>${outline.length ? (local ? "计算步骤" : "模型初始计划") + " · " + outline.length + " 步" : "运行信息"}</summary>
    ${outline.length ? `<ol>${outline.map((step) => `<li><b>${esc(named[step.tool] || step.tool)}</b>　${esc(step.purpose)}</li>`).join("")}</ol>` : ""}
    ${outline.length && !local ? "<small>模型可根据中途结果调整计划。实际调用以工具与证据为准。</small>" : ""}
    ${meta}</details>`;
}

function preview(r) {
  const represented = r.steps.filter((s) => s.tool.startsWith("experiment_") && s.details?.rows?.length);
  const cited = new Set(r.result.findings.flatMap((f) => f.evidence));
  const last = represented.filter((s) => cited.has(s.id)).at(-1) || represented.at(-1);
  if (!last) return "";
  const n = last.details.rows.length;
  return `<section class="b-preview"><div class="b-between"><h3>${esc(last.title)}</h3>
    <button class="b-link" data-ref="${esc(last.id)}">${esc(last.id)} · ${n > 6 ? "查看全部 " + n + " 行" : "查看计算方法"} ${i("enter")}</button></div>
    ${experimentTable(last, 6)}
    <small>${n > 6 ? "展示原表前 6 行，共 " + n + " 行。" : ""}${interpret[last.tool] || ""}</small></section>`;
}

function layout(r) {
  const data = r.plan?.dataset,
    plan = r.plan || {};
  const running = r.status === "running",
    complete = r.status === "complete" && r.result;
  const local = plan.engine === "local";
  return `<div class="b-between b-report-head"><span class="b-line"><span class="b-status ${esc(r.status)}">${esc(status[r.status])}</span>
    <small>${stamp(r.created)}　·　${local ? "本机试算" : esc(r.model)}</small></span>
    ${running ? '<button class="outline" id="b-stop">停止研究</button>' : complete ? `<a class="outline" id="b-save" href="/api/research/report?id=${encodeURIComponent(r.id)}">保存报告 ↓</a>` : ""}</div>
    <h1 class="b-question-title">${esc(r.question)}</h1>
    <div class="b-line b-context">
      ${data ? `<button id="b-report-data" class="b-link">${i("db")} ${origin[data.source]} · ${esc(data.name)} · ${fmt(data.profile.cells)} 个细胞或核 ${i("enter")}</button>` : ""}
      ${(plan.sources || []).length ? `<small>允许查阅　${plan.sources.map((k) => sources[k]).join(" · ")}</small>` : ""}
      ${plan.parent ? `<a href="${runLink(plan.parent)}">查看上次研究</a>` : ""}</div>
    ${running ? `<div class="b-card b-live" role="status"><span class="b-spin"></span><div><b>${esc(r.phase)}</b><p>已取得 ${r.steps.length} 条证据。离开后仍可在研究记录中查看进度。</p></div></div>` : ""}
    ${complete ? `<article class="b-card b-verdict" id="rs-report">${reportHTML(r)}${preview(r)}</article>` : ""}
    ${!running && !complete ? `<p class="b-note">${esc(r.error || "研究已停止，已取得的证据保留在下方。")}</p>` : ""}
    ${
      !running
        ? `<div class="b-line b-actions">
      ${complete && plan.bench ? `<a class="primary" href="${page("home", { follow: r.id })}">${i("spark")}继续追问</a>` : ""}
      <a class="outline" href="${page("home", { retry: r.id })}">调整后重跑</a>
      ${complete && data ? '<button id="b-recheck" class="b-link" title="只在本机重算实验工具。不调用模型。">本机复算核对</button>' : ""}
      </div><div id="b-checked" role="status"></div>`
        : ""
    }
    ${planned(r)}
    ${steps(r)}
    <div class="b-under"><a href="${page("history")}">← 研究记录</a><a href="${page("home")}">新研究 →</a></div>`;
}

async function replay(ctx, r) {
  const button = $("b-recheck"),
    dest = $("b-checked");
  button.disabled = true;
  dest.textContent = "正在查找同一版本的实验矩阵…";
  try {
    await ctx.reloadData();
    const active = ctx.data.datasets.find((x) => x.fingerprint === r.plan.dataset.fingerprint);
    if (!active) {
      dest.innerHTML = `<div class="b-note">本机暂未打开这份矩阵。请在<a href="${page("data")}" target="_blank" rel="noopener">实验数据 ↗</a>中重新读取同一文件和注释，再回来复算。</div>`;
      return;
    }
    dest.textContent = "正在本机重新计算实验步骤…";
    const result = await post("experiments/recheck", { id: r.id, dataset: active.id }, ctx.signal);
    dest.innerHTML = `<div class="${result.all_results_match ? "b-tint" : "b-note"}"><b>${result.results.map((x) => esc(x.id) + (x.match ? " 一致" : " 有变化")).join("　")}</b>
      <p>使用相同矩阵，核对了实验工具返回值。未请求模型或外部数据，未核实结论本身。</p></div>`;
  } catch (e) {
    if (!ctx.signal.aborted) dest.textContent = e.message;
  } finally {
    button.disabled = false;
  }
}

export async function report(ctx, id) {
  let timer, prior;
  const content = $("b-content");
  const refresh = async () => {
    const r = await api("/api/research", { id }, ctx.signal);
    if (ctx.signal.aborted) return;
    const version = JSON.stringify([
      r.updated,
      r.status,
      r.phase,
      r.steps.length,
      r.failures.length,
      r.outline?.length,
    ]);
    if (version !== prior) {
      prior = version;
      const closed = content.querySelector(".b-plan:not([open])");
      content.innerHTML = layout(r);
      if (closed && r.status === "running") content.querySelector(".b-plan").open = false;
      if ($("b-report-data")) $("b-report-data").onclick = () => dataDetails(r.plan.dataset, ctx);
      if ($("b-recheck")) $("b-recheck").onclick = () => replay(ctx, r);
      content.querySelectorAll("[data-ref]").forEach(
        (b) =>
          (b.onclick = () => {
            const s = r.steps.find((x) => x.id === b.dataset.ref);
            if (s) openEvidence(r, s);
          }),
      );
      if ($("b-stop"))
        $("b-stop").onclick = async (e) => {
          e.currentTarget.disabled = true;
          try {
            await post("research/cancel", { id }, ctx.signal);
            toast("已请求停止，等待当前工具返回。");
          } catch (err) {
            if (!ctx.signal.aborted) {
              toast(err.message);
              if ($("b-stop")) $("b-stop").disabled = false;
            }
          }
        };
      document.querySelectorAll(".b-side-history a").forEach((a) => {
        if (a.getAttribute("href") === runLink(id)) a.querySelector(".b-led").className = "b-led " + r.status;
      });
    }
    if (r.status === "running")
      timer = setTimeout(
        () =>
          refresh().catch((e) => {
            if (ctx.signal.aborted) return;
            const msg = document.createElement("p");
            msg.className = "b-note";
            msg.textContent = e.message + " 请刷新页面查看最新状态。";
            content.prepend(msg);
          }),
        1000,
      );
  };
  ctx.signal.addEventListener("abort", () => clearTimeout(timer), { once: true });
  await refresh();
}
