import {
  $,
  api,
  dialog,
  esc,
  fmt,
  groupNames,
  i,
  label,
  opts,
  origin,
  page,
  post,
  toast,
} from "./bench-ui.js";

const sizes = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.ceil(n / 1024) + " KB");
const short = (d) =>
  `${fmt(d.profile.cells)} ${d.source === "example" ? "个细胞核" : "个细胞或核"} · ${fmt(d.profile.genes)} 个基因`;
export const groups = (d) =>
  Object.keys(d.profile.groups)
    .map((k) => `${groupNames[k]} ${Object.keys(d.profile.groups[k]).length}`)
    .join("　") || "暂未分组，可按表达重新聚类";

export function sourceCards(ctx) {
  const { example } = ctx.data;
  const choices = [
    ["local", "folder", "从本机选择", "H5AD、10x、CSV、TSV"],
    ["synthetic", "box", "试用模拟数据", "36 个细胞 · 3 个时期"],
  ];
  if (example) choices.push(["example", "layers", "试用公开样本", "背根神经节 · GSE245310"]);
  return `<div class="b-sources">${choices.map(([key, icon, title, sub]) => `<button type="button" data-import="${key}"><span class="b-kind">${i(icon)}</span><span><b>${title}</b><small>${sub}</small></span>${i("chevron")}</button>`).join("")}</div>`;
}

export function chosen(d) {
  return `<div class="b-picked"><div class="b-kind">${i("db")}</div><div class="b-grow">
    <b>${esc(d.name)}</b><small>${origin[d.source]}　·　${short(d)}　·　${esc(d.profile.layer)}</small>
    </div><button type="button" data-info="${d.id}" class="b-link">查看分组与质控</button>
    <button id="b-detach" type="button" class="icon" aria-label="取消选择这份数据" title="取消选择，保留本机数据">${i("close")}</button></div>`;
}

function dropdowns(p) {
  const missing = p.barcodes - p.matched;
  return `<div class="b-facts">${[
    [p.barcodes, "原矩阵行数"],
    [p.matched, "注释匹配范围"],
    [p.excluded, "排除"],
    [p.cells, "可分析"],
  ]
    .map(([v, t]) => `<div><small>${t}</small><b>${fmt(v)}</b></div>`)
    .join("")}</div>
    <p>${missing ? `有 ${fmt(missing)} 行未匹配到附加注释，只分析匹配部分。` : ""}原始计数全零 ${fmt(p.zero)} 个，标为双细胞 ${fmt(p.doublets)} 个，重复命中只排除一次。${p.doublet_unknown ? `另有 ${fmt(p.doublet_unknown)} 个未提供双细胞预测。` : ""}</p>
    <p>每个细胞或核的总计数中位数为 ${fmt(p.median_umi)}，检出基因中位数为 ${fmt(p.median_genes)}。${p.merged ? `合并了 ${fmt(p.merged)} 列同名基因。` : ""}</p>
    <div>${
      Object.entries(p.groups)
        .map(
          ([key, count], idx) =>
            `<details class="b-rows" ${!idx ? "open" : ""}><summary>${groupNames[key]} · ${Object.keys(count).length} 组</summary>${Object.entries(
              count,
            )
              .map(([k, n]) => `<div class="b-between"><span>${esc(label(k))}</span><b>${fmt(n)}</b></div>`)
              .join("")}</details>`,
        )
        .join("") || "未找到可用分组。可以按全部细胞统计或重新聚类。"
    }</div>`;
}

export function dataDetails(d, ctx, use = false) {
  const modal = dialog(
    "分组与质控",
    `<div class="b-stack"><h3>${esc(d.name)}</h3><p>${origin[d.source]} · ${short(d)}　原始计数层 ${esc(d.profile.layer)}</p>
    ${d.source === "example" ? '<p>公开参考数据 <a target="_blank" rel="noreferrer" href="https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE245310">GSE245310 ↗</a>，抽取 6 份人胚背根神经节单核样本。保留原作者注释，不代表其他组织。</p>' : ""}
    ${dropdowns(d.profile)}
    <small>样本和供体使用本次数据内的代号。未提供或类别超过 200 个的字段不列作分组。细胞数不代表独立实验次数。</small>
    ${d.profile.groups.sample || d.profile.groups.donor ? '<details id="b-alias"><summary>核对样本和供体代号 · 仅本机</summary><div id="b-aliases"></div></details>' : ""}
    <details><summary>核对文件版本</summary><p>数据指纹 ${esc(d.fingerprint)}</p>${Object.entries(d.hashes)
      .map(([n, hash]) => `<p>${esc(n)} · SHA-256<br>${esc(hash)}</p>`)
      .join("")}</details>
    ${use ? '<button class="primary" id="b-use">用这份数据研究</button>' : ""}</div>`,
  );
  if (use)
    $("b-use").onclick = () => {
      modal.close();
      ctx.select(d);
    };
  const alias = $("b-alias");
  if (alias)
    alias.ontoggle = async () => {
      const el = $("b-aliases");
      if (!alias.open || !el || el.childNodes.length) return;
      el.textContent = "正在读取本机代号…";
      try {
        await ctx.reloadData();
        const active = ctx.data.datasets.find((x) => x.fingerprint === d.fingerprint);
        if (!active) {
          el.textContent = "矩阵已释放。重新读取同一文件后可以核对代号。";
          return;
        }
        const labels = await api("/api/experiments", { id: active.id, labels: 1 }, ctx.signal);
        el.innerHTML = `<small>以下原始名称不发送给模型，也不写入报告。提问时请使用代号。</small>${Object.entries(
          labels,
        )
          .map(
            ([field, values]) =>
              `<div class="b-rows"><h3>${groupNames[field]}</h3>${Object.entries(values)
                .map(
                  ([code, value]) =>
                    `<div class="b-between"><b>${esc(code)}</b><span>${esc(value)}</span></div>`,
                )
                .join("")}</div>`,
          )
          .join("")}`;
      } catch (err) {
        if (!ctx.signal.aborted) el.textContent = err.message;
      }
    };
}

function list(data, removable) {
  return `<div class="b-list">${data
    .map(
      (d) => `<div class="b-item">
    <div class="b-kind">${i("db")}</div>
    <div class="b-grow"><b>${esc(d.name)}</b><small>${origin[d.source]} · ${short(d)}</small></div>
    <div class="b-line"><button class="b-link" data-info="${d.id}" type="button">详情</button>
    ${removable ? `<button class="b-link" data-forget="${d.id}" type="button">移除</button>` : ""}
    <button type="button" class="outline" data-pick="${d.id}">使用</button></div>
  </div>`,
    )
    .join("")}</div>`;
}

export function dataHome(ctx) {
  const data = ctx.data.datasets;
  $("b-content").innerHTML =
    `<h1>实验数据</h1><p class="b-sub">从本机读取原始 RNA 计数。选择文件不会请求模型。</p>
    ${sourceCards(ctx)}
    <section class="b-section"><h2>已打开的矩阵 · ${data.length}</h2>
    <p class="b-sub">矩阵只在本机服务运行期间可用。移除或重启后，已生成的研究记录仍可查阅。</p>
    ${data.length ? list(data, true) : '<p class="b-empty">还没有打开的数据。可以先试用模拟数据。</p>'}</section>
    <details class="b-section b-card"><summary>文件格式和字段要求</summary>${formats()}</details>`;
}
function formats() {
  return `<div class="b-stack b-help"><p><b>H5AD</b>　默认使用 layers/counts，缺少时读 X。可以手选 raw/X。需要非负整数计数，已取对数的数据不能直接使用。</p>
    <p><b>10x</b>　选择过滤后的 H5，或同时选择 matrix.mtx、features.tsv 和 barcodes.tsv，可带 .gz。只读取 RNA。</p>
    <p><b>CSV / TSV</b>　UTF-8 编码，第一列用 cell_id，每行一个细胞。其他列填写基因原始计数。每行一个基因时，首列用 gene，其他列是细胞编号。</p>
    <pre>cell_id,annotation,stage,POU4F1,ISL1
cell01,neuron,CS12,3,2
cell02,epithelium,CS12,0,1</pre>
    <p><b>可选分组</b>　annotation 或 cell_type_RNA（细胞类型）、cluster 或 leiden（簇）、stage（时期）、region（部位）、sample（样本）、donor（供体）。额外文字列请单独放在注释 CSV。</p>
    <p><b>附加注释</b>　必须有唯一的 cell_id，只分析注释与矩阵匹配的行。请勿在分组名中填写个人信息。</p>
    <p>单次最多 1 GiB，文本矩阵最多 128 MB。分析上限为 25 万个细胞、10 万列特征、9000 万个存储值。重聚类上限为 3 万个细胞。</p></div>`;
}

export function connectData(ctx) {
  const el = $("b-shell");
  el.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b || b.disabled) return;
    const { info, pick, forget } = b.dataset;
    const d = ctx.data.datasets.find((x) => x.id === (info || pick || forget));
    if (b.dataset.import) importData(ctx, b.dataset.import);
    else if (info && d) dataDetails(d, ctx, ctx.view === "data");
    else if (pick && d) {
      $("b-modal").close();
      ctx.select(d);
    } else if (forget && d) {
      const modal = dialog(
        "从内存移除矩阵",
        `<div class="b-stack"><p>移除「${esc(d.name)}」后，本次服务将不再保留这份矩阵。源文件和历史报告不变，再次分析需要重新读取。</p><p role="alert" class="b-error" id="b-forget-error"></p><button class="primary" id="b-confirm">确认移除</button></div>`,
      );
      $("b-confirm").onclick = async () => {
        try {
          await post("experiments/remove", { id: d.id }, ctx.signal);
          modal.close();
          await ctx.reloadData();
          dataHome(ctx);
          toast("已移除，原始文件保留。");
        } catch (err) {
          if ($("b-forget-error")) $("b-forget-error").textContent = err.message;
        }
      };
    } else if (b.id === "b-reselect") {
      dialog(
        "选择实验数据",
        `<div class="b-stack">${list(ctx.data.datasets, false)}${sourceCards(ctx)}<a href="${page("data")}">管理实验数据 →</a></div>`,
        true,
      );
    } else if (b.id === "b-resume-import") importData(ctx, "resume");
  });
}

const optionsHtml = `<details id="b-extra"><summary>补充样本信息或更换计数层</summary>
    <div class="b-cols b-help">
      <label>样本名<input maxlength="80" id="b-opt-sample" placeholder="优先读取文件"></label>
      <label>发育时期<input maxlength="80" id="b-opt-stage" placeholder="例如 CS12"></label>
      <label>取材部位<input maxlength="80" id="b-opt-region" placeholder="例如 头部"></label>
      <label>H5AD 计数层<select id="b-opt-layer">${opts({ "": "自动选择", counts: "layers/counts", X: "X", raw: "raw/X" }, "")}</select></label>
    </div><small>单一样本缺少信息时可在此补充。多样本请使用注释列。</small></details>`;

function importData(ctx, kind) {
  const local = kind === "local";
  const modal = dialog(
    { local: "从本机选择数据", synthetic: "试用模拟数据", example: "试用公开样本", resume: "继续读取" }[kind],
    `<form class="b-stack" id="b-import">
    <div class="b-stack" id="b-file-panel" ${local ? "" : "hidden"}>
      ${
        local
          ? `<label class="b-drop" id="b-drop">${i("upload")}<b>选择计数矩阵或拖放到这里</b>
        <span>H5AD、10x H5、10x 三件套、CSV 或 TSV</span>
        <input type="file" id="b-matrix" multiple accept=".h5ad,.h5,.csv,.tsv,.gz,.mtx" aria-label="选择计数矩阵"></label>
        <label>附加细胞注释 · 可选<input type="file" id="b-meta" accept=".csv"></label>`
          : ""
      }
      <div id="b-files"></div>
      ${optionsHtml}
      <details><summary>查看支持的文件与示例</summary>${formats()}</details>
      <small>原始文件只在本机临时读取，校验后删除临时副本。分析矩阵保留在本机内存。</small>
    </div>
    <div class="b-stack" id="b-progress" hidden><b></b><progress max="100" aria-label="读取进度"></progress>
      <small>完成后请检查基因数、分组和样本范围。此步骤不调用模型。</small></div>
    <p role="alert" id="b-load-error" class="b-error"></p>
    <div class="b-between"><button type="button" class="b-link" id="b-abort">取消</button><button class="primary" id="b-read" disabled>读取并检查 ${i("arrow")}</button></div>
    </form>`,
  );
  const form = $("b-import"),
    panel = $("b-file-panel"),
    prog = $("b-progress"),
    msg = $("b-load-error"),
    go = $("b-read"),
    back = $("b-abort");
  let matrix = [],
    meta = null,
    busy = false,
    job = null,
    ended = false;
  const current = () => !ctx.signal.aborted && form.isConnected && modal.open && !ended;
  let uploadCtrl;
  function fileList() {
    $("b-files").innerHTML = [...matrix, ...(meta ? [meta] : [])]
      .map(
        (f, j) =>
          `<div class="b-between b-tag-file"><span>${f === meta ? "注释" : "矩阵"}　${esc(f.name)} <small>${sizes(f.size)}</small></span><button class="icon" type="button" data-drop="${j}" aria-label="去掉 ${esc(f.name)}">${i("close")}</button></div>`,
      )
      .join("");
    $("b-files")
      .querySelectorAll("[data-drop]")
      .forEach(
        (b) =>
          (b.onclick = () => {
            if (+b.dataset.drop === matrix.length) {
              meta = null;
              if (local) $("b-meta").value = "";
            } else {
              matrix.splice(+b.dataset.drop, 1);
              if (local) $("b-matrix").value = "";
            }
            fileList();
          }),
      );
    go.disabled = busy || !matrix.length;
  }
  if (local) {
    $("b-matrix").onchange = (e) => {
      matrix = Array.from(e.target.files);
      fileList();
    };
    $("b-meta").onchange = (e) => {
      meta = e.target.files[0] || null;
      fileList();
    };
    const drop = $("b-drop");
    drop.ondragover = (e) => {
      e.preventDefault();
      drop.classList.add("is-over");
    };
    drop.ondragleave = () => drop.classList.remove("is-over");
    drop.ondrop = (e) => {
      e.preventDefault();
      drop.classList.remove("is-over");
      matrix = Array.from(e.dataTransfer.files);
      fileList();
    };
  }
  const stop = async () => {
    if (job && busy) {
      back.disabled = true;
      try {
        await post("experiments/cancel", { id: job }, ctx.signal);
      } catch (e) {
        msg.textContent = e.message;
      } finally {
        back.disabled = false;
      }
    }
    if (uploadCtrl) uploadCtrl.abort();
    ended = true;
    modal.close();
    if (busy && !ctx.signal.aborted) ctx.reloadData().catch(() => {});
  };
  modal.oncancel = (e) => {
    e.preventDefault();
    stop();
  };
  $("b-close").onclick = back.onclick = stop;
  function progress(phase, percent) {
    prog.querySelector("b").textContent = phase;
    const bar = prog.querySelector("progress");
    if (percent > 0) bar.value = percent;
    else bar.removeAttribute("value");
  }
  async function read() {
    if (busy) return;
    const inputs = matrix.concat(meta ? [meta] : []);
    const spec = {
      annotation: meta?.name || "",
      options: {},
      files: inputs.map((f) => ({ name: f.name, size: f.size })),
    };
    for (const k of ["layer", "stage", "region", "sample"]) {
      const v = $("b-opt-" + k).value.trim();
      if (v) spec.options[k] = v;
    }
    busy = true;
    go.hidden = panel.hidden = true;
    prog.hidden = false;
    msg.textContent = "";
    progress(local ? "正在读取并核对计数…" : "正在准备数据…");
    try {
      let row;
      if (local) {
        if (inputs.reduce((sum, f) => sum + f.size, 0) > 1024 ** 3)
          throw Error("本机一次最多读取 1 GiB，请按样本拆分。");
        uploadCtrl = new AbortController();
        job = crypto.randomUUID().replaceAll("-", "").slice(0, 16);
        const headers = { "X-Experiment": encodeURIComponent(JSON.stringify(spec)), "X-Import-Id": job };
        const observe = setInterval(async () => {
          if (!current()) return;
          try {
            const state = await api("/api/experiments", { job }, ctx.signal);
            if (current() && state.state === "reading") progress(state.phase, state.percent);
          } catch {
            /* Request may still be in transit. */
          }
        }, 850);
        try {
          row = await post(
            "experiments/upload",
            new Blob(inputs),
            AbortSignal.any([ctx.signal, uploadCtrl.signal]),
            headers,
          );
        } finally {
          clearInterval(observe);
        }
      } else if (kind === "resume") {
        row = await api("/api/experiments", { job: ctx.data.importing }, ctx.signal);
      } else row = await post("experiments/" + kind, {}, ctx.signal);
      while (row.state === "reading") {
        job = row.id;
        if (!current()) {
          await post("experiments/cancel", { id: job }, ctx.signal);
          return;
        }
        progress(row.phase, row.percent);
        await new Promise((resolve) => setTimeout(resolve, 650));
        if (!current()) return;
        row = await api("/api/experiments", { job }, ctx.signal);
      }
      if (!current()) return;
      if (row.state !== "ready") throw Error(row.phase);
      await ctx.reloadData();
      if (!current()) return;
      const d = ctx.data.datasets.find((x) => x.id === row.dataset);
      if (!d) throw Error("矩阵已释放，请重新选择。");
      busy = false;
      modal.close();
      ctx.select(d);
      toast("已核对计数和细胞编号。");
    } catch (e) {
      if (!current()) return;
      busy = false;
      job = null;
      prog.hidden = true;
      go.hidden = panel.hidden = !local;
      msg.textContent = e.message;
    }
  }
  form.onsubmit = (e) => {
    e.preventDefault();
    if (!go.disabled) read();
  };
  if (!local) read();
}
