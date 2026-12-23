const iconPaths = {
  home: '<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
  atlas:
    '<circle cx="7" cy="6" r="3"/><circle cx="16.5" cy="7.5" r="4"/><circle cx="7.5" cy="16.5" r="4"/><circle cx="17" cy="17" r="2.5"/>',
  path: '<path d="M5 18V9a3 3 0 0 1 3-3h6m-9 10c7 0 5-6 11-6"/><circle cx="5" cy="19" r="2"/><circle cx="17" cy="5" r="2.5"/><circle cx="18" cy="10" r="2"/>',
  verify: '<path d="M4 20V5M4 20h16M9 16v-5m5 5V4m5 12V8"/><path d="m4 6 3 2 5-5"/>',
  research: '<path d="M7 3h8m-6 0v6L3 19a1.4 1.4 0 0 0 1.2 2h13.6a1.4 1.4 0 0 0 1.2-2L13 9V3M6 14h10M19 5v6m-3-3h6"/>',
  ask: '<path d="M14 4H7a4 4 0 0 0-4 4v6a4 4 0 0 0 4 4h1v3l5-3h3a4 4 0 0 0 4-4v-3M8 10h4m-4 4h7M18 2v6m-3-3h6"/>',
  folder: '<path d="M3 7V5a1 1 0 0 1 1-1h6l2 3h8a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 10h18"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>',
  plus: '<path d="M5 12h14M12 5v14"/>',
  minus: '<path d="M5 12h14"/>',
  reset: '<path d="M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5"/>',
  arrow: '<path d="M4 12h16m-6-6 6 6-6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.2"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
  genes: '<path d="M4 3c0 10 16 8 16 18M20 3C20 13 4 11 4 21M6 6h12M6 18h12M9 9h6M9 15h6"/>',
  target:
    '<circle cx="12" cy="12" r="7"/><path d="M12 2v5m0 10v5M2 12h5m10 0h5"/><circle cx="12" cy="12" r="1"/>',
  send: '<path d="M12 20V4m-7 7 7-7 7 7"/>',
  copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M4 15H3V4a1 1 0 0 1 1-1h11v1"/>',
  layers: '<path d="m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"/>',
  photo:
    '<path d="M8 5l1.5-2h5L16 5h4a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z"/><circle cx="12" cy="12.5" r="4"/>',
};
export const $ = (key) => document.getElementById(key);
export const icon = (name) =>
  `<svg class="glyph" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${iconPaths[name]}</svg>`;
export const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (x) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[x],
  );
export const fmt = (n) => (n == null ? "—" : n.toLocaleString("en-US"));
export const pct = (v) => (v == null ? "—" : (100 * v).toFixed(v && v < 0.001 ? 3 : 1) + "%");
export const options = (pairs, key) =>
  pairs
    .map(
      ([k, v]) =>
        `<option value="${esc(k)}"${String(k) === String(key) ? " selected" : ""}>${esc(v)}</option>`,
    )
    .join("");
export function save(data, name, type = "application/json") {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([data], { type }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}
export function downloadJSON(value, name) {
  save(JSON.stringify(value, null, 2), name + ".json");
}
export async function api(resource, params = {}, signal) {
  const response = await fetch(resource + "?" + new URLSearchParams(params), { signal });
  if (!response.headers.get("content-type")?.includes("json")) throw new Error("未能读取分析结果。");
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "本机分析暂不可用。");
  return data;
}
const paths = {
  db: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
  server:
    '<rect x="3" y="3" width="18" height="7" rx="1.5"/><rect x="3" y="14" width="18" height="7" rx="1.5"/><path d="M6.5 6.5h1m-1 11h1M12 6.5h5m-5 11h5"/>',
  upload: '<path d="M12 16V3m-5 5 5-5 5 5M3 15v5a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1v-5"/>',
  box: '<path d="m3 7 9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M8 4.3l9 5"/>',
  tools:
    '<path d="M3 7h4m4 0h10M3 17h10m4 0h4"/><circle cx="9" cy="7" r="2.5"/><circle cx="15" cy="17" r="2.5"/>',
  history: '<path d="M3 12a9 9 0 1 1 2.6 6.3M3 4v6h6M12 7v5l3 2"/>',
  book: '<path d="M3 19V5a2 2 0 0 1 2-2h14v18H5a2 2 0 1 1 0-4h14M8 7h7M8 11h4"/>',
  spark: '<path d="M10 4q0 9 8 9-8 0-8 9 0-9-8-9 8 0 8-9M19 2v6m-3-3h6"/>',
  play: '<circle cx="12" cy="12" r="9"/><path d="m10 8 6 4-6 4z"/>',
  enter: '<path d="M6 18 18 6M6 6h12v12"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  shield: '<path d="m12 2 8 3v6q0 7-8 11-8-4-8-11V5zM8 12l3 3 5-6"/>',
  file: '<path d="M4 4a2 2 0 0 1 2-2h8l6 6v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zM14 2v6h6M8 12h8m-8 4h6"/>',
  key: '<circle cx="16" cy="8" r="6"/><path d="m12 12-9 9m2-2 2 2m1-5 2 2m8-12v.1"/>',
  menu: '<path d="M3 6h18M3 12h18M3 18h18"/>',
  chevron: '<path d="m9 6 6 6-6 6"/>',
  settings:
    '<path d="M10 2h4l.6 2.5 2 .9 2.3-1.2 2.4 3.6-1.9 1.9v4.6l1.9 1.9-2.4 3.6-2.3-1.2-2 .9L14 22h-4l-.6-2.5-2-.9-2.3 1.2-2.4-3.6 1.9-1.9V9.7L2.7 7.8l2.4-3.6 2.3 1.2 2-.9z"/><circle cx="12" cy="12" r="3.2"/>',
};
export const i = (k) =>
  paths[k]
    ? `<svg width="19" height="19" class="glyph" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[k]}</svg>`
    : icon(k);
export const origin = { synthetic: "模拟数据", local: "本机文件", example: "公开样本" };
export const groupNames = {
  all: "全部",
  annotation: "细胞类型",
  cluster: "原始簇",
  stage: "发育时期",
  region: "取材部位",
  sample: "样本",
  donor: "供体",
  recluster: "重新聚类",
};
export const sources = { public: "公共图谱", rag: "文献卡" };
export const status = { complete: "已完成", running: "进行中", failed: "未完成", cancelled: "已停止" };
export const stamp = (v) =>
  new Date(v).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
export const page = (desk, values = {}) => "/bench?" + new URLSearchParams({ desk, ...values });
export const runLink = (id) => page("result", { run: id });
export const safe = (t, length = 90) => esc(String(t).length > length ? String(t).slice(0, length) + "…" : t);
export const named = {
  experiment_overview: "清点细胞与分组",
  experiment_expression: "比较基因表达",
  experiment_cluster: "重新聚类",
  experiment_contrast: "寻找组间差异",
  experiment_identity: "筛查感觉神经元",
  marker_screen: "检验标记的识别效果",
  cohort_counts: "清点头部队列",
  drg_group: "复核背根神经节分群",
  drg_overview: "查看背根神经节概况",
  gene_detection: "核对基因检出",
  trajectory: "核对轨迹假设",
  literature_search: "查阅文献证据卡",
};
const glossary = {
  "sensory neuron progenitor": "感觉神经元前体",
  sensory_neuron: "感觉神经元",
  "sensory neuron": "感觉神经元",
  "neural crest cell": "神经嵴细胞",
  neural_crest: "神经嵴",
  neuroblast: "成神经细胞",
  epithelium: "上皮",
  neuroepithelium: "神经上皮",
  nociceptor: "伤害感受",
  mechanoreceptor: "机械感觉",
  proprioceptor: "本体感觉",
  "glia cell progenitor": "胶质细胞前体",
  "satellite glia cell": "卫星胶质细胞",
  "endoneurial fibroblast": "神经内膜成纤维细胞",
  DRG: "背根神经节",
  precursor1: "前体 1",
  precursor2: "前体 2",
};
export const label = (name) =>
  typeof name === "string" && Object.hasOwn(glossary, name) ? glossary[name] + " · " + name : name;
export const opts = (dict, key) => options(Object.entries(dict), key);
export async function post(path, data, signal, headers = {}) {
  const file = data instanceof Blob;
  const r = await fetch("/api/" + path, {
    method: "POST",
    signal,
    headers: { "Content-Type": file ? "application/octet-stream" : "application/json", ...headers },
    body: file ? data : JSON.stringify(data),
  });
  if (!r.headers.get("content-type")?.includes("json")) throw Error("研究服务暂未响应，请检查本机服务。");
  const v = await r.json();
  if (!r.ok) throw Error(v.error || "操作未完成，请重试。");
  return v;
}
export function dialog(title, html, wide = false) {
  const d = $("b-modal");
  if (d.open) d.close();
  d.className = wide ? "b-wide" : "";
  d.innerHTML = `<div class="b-modal-head"><h2 id="b-dialog-title">${esc(title)}</h2><button type="button" class="icon" id="b-close" aria-label="关闭">${i("close")}</button></div><div class="b-modal-body">${html}</div>`;
  $("b-close").onclick = () => d.close();
  d.onclose = () => {
    if (!d.open) d.replaceChildren();
  };
  d.oncancel = null;
  d.showModal();
  d.scrollTop = 0;
  return d;
}
export function toast(msg) {
  const e = $("b-toast");
  if (!e) return;
  e.textContent = msg;
  e.hidden = false;
  clearTimeout(e.timeout);
  e.timeout = setTimeout(() => {
    e.hidden = true;
  }, 3900);
}
export const activeBadge = (cfg) =>
  `<span class="b-led ${cfg.available ? "is-ok" : ""}"></span>${cfg.available ? "已启用" : cfg.pending ? "待验证" : "未配置"}`;
export function settings(ctx) {
  const c = ctx.cfg;
  const base = (c.url || "").replace(/\/(?:chat\/completions|responses)$/, "");
  const modal = dialog(
    "模型 API",
    `<form id="b-config" autocomplete="off" class="b-stack">
    <div class="b-config-state">${activeBadge(c)} <strong>${esc(c.model)}</strong></div>
    <p>${c.pending ? "已暂存配置。保持地址、模型和协议不变，直接点击「测试并启用」即可重试，无需重填密钥。" : "可接入支持工具调用的服务。兼容接口按服务商提供的地址和模型名填写。"}</p>
    <label>接口协议<select id="b-protocol">${opts({ chat: "OpenAI 兼容 · Chat Completions", responses: "OpenAI 兼容 · Responses" }, c.protocol)}</select></label>
    <label>API 地址<input type="url" id="b-url" required spellcheck="false" maxlength="512" placeholder="https://api.example.com/v1" value="${esc(base)}"></label>
    <label>模型 ID<input id="b-model" required maxlength="160" placeholder="服务商提供的模型名" value="${esc(c.model || "")}" spellcheck="false"></label>
    <label>API Key<input id="b-key" type="password" autocomplete="new-password" maxlength="4096" placeholder="${c.pending ? "已暂存，留空可重试" : c.available ? "如需更换，请重新填写密钥" : "使用本机接口可留空"}"></label>
    <div class="b-tint"><div class="b-line">${i("shield")}<b>密钥仅保留在服务内存，重启后清除</b></div>
    <p id="b-host"></p>测试只验证工具调用，不发送实验数据，可能计费。</div>
    <p id="b-config-error" role="alert" class="b-error"></p>
    <div class="b-between"><button class="b-link" type="button" id="b-clear" ${c.available || c.pending ? "" : "hidden"}>清除配置</button>
    <button class="primary" id="b-test" type="submit">测试并启用 ${i("arrow")}</button></div></form>`,
  );
  const labelHost = () => {
    let dest = "";
    try {
      dest = new URL($("b-url").value).host;
    } catch {}
    $("b-host").textContent = dest ? "请求将发送至 " + dest + "。" : "";
  };
  labelHost();
  $("b-url").oninput = labelHost;
  async function save(clear) {
    const form = $("b-config"),
      problem = $("b-config-error"),
      btn = $("b-test");
    let value = clear
      ? { clear: true }
      : Object.fromEntries(["protocol", "url", "model", "key"].map((k) => [k, $("b-" + k).value.trim()]));
    if (c.pending && !clear && !value.key) {
      if (value.url !== base || value.model !== c.model || value.protocol !== c.protocol) {
        problem.textContent = "配置已修改。请重新输入新接口的密钥，暂存密钥只可用于原配置。";
        return;
      }
      value = { retry: c.revision };
    }
    form.inert = true;
    btn.textContent = clear ? "正在清除…" : "正在验证工具调用…";
    problem.textContent = "";
    modal.oncancel = (e) => e.preventDefault();
    $("b-close").disabled = true;
    try {
      const cfg = await post("research/settings", value, ctx.signal);
      if (ctx.signal.aborted) return;
      Object.assign(c, cfg);
      $("b-key").value = "";
      modal.close();
      ctx.modelChanged();
      toast(clear ? "模型已断开，内存中的密钥已清除。" : "工具调用测试通过，已启用指定模型。");
    } catch (e) {
      if (!ctx.signal.aborted) problem.textContent = e.message;
    } finally {
      form.inert = false;
      btn.textContent = "测试并启用";
      modal.oncancel = null;
      if ($("b-close")) $("b-close").disabled = false;
    }
  }
  $("b-config").onsubmit = (e) => {
    e.preventDefault();
    save(false);
  };
  $("b-clear").onclick = (e) => {
    if (e.target.dataset.sure) save(true);
    else {
      e.target.textContent = "确认清除当前 API";
      e.target.dataset.sure = 1;
    }
  };
}
