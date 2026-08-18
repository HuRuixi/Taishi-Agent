const state = {
  worlds: [],
  current: null,
  world: null,
  tab: "derive",
  jobId: null,
  pollTimer: null,
  currentBook: null,
  providers: {},
  taskLabels: {},
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

async function api(path, opts = {}) {
  const init = { headers: { "Content-Type": "application/json" } };
  if (opts.method) init.method = opts.method;
  if (opts.body !== undefined) init.body = JSON.stringify(opts.body);
  const resp = await fetch(path, init);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
  return data;
}

function toastJob(title) {
  $("#jobPanel").classList.remove("hidden");
  $("#jobTitle").textContent = title;
  $("#jobLog").innerHTML = "";
}

function jobLog(lines) {
  const box = $("#jobLog");
  box.innerHTML = lines
    .map((l) => `<div class="jline"><span class="jt">${esc(l.t)}</span>${esc(l.msg)}</div>`)
    .join("");
  box.scrollTop = box.scrollHeight;
}

async function pollJob(jobId, onDone) {
  clearInterval(state.pollTimer);
  state.pollTimer = setInterval(async () => {
    let data;
    try {
      data = await api(`/api/jobs/${jobId}`);
    } catch {
      return;
    }
    const job = data.job;
    jobLog(job.log);
    if (job.status === "done") {
      clearInterval(state.pollTimer);
      $("#jobTitle").textContent = `${job.title} · 完成`;
      $("#jobLog").insertAdjacentHTML("beforeend", `<div class="jline jok">✓ 完成</div>`);
      onDone && onDone(null, job.result);
      refreshWorld();
    } else if (job.status === "error") {
      clearInterval(state.pollTimer);
      $("#jobTitle").textContent = `${job.title} · 失败`;
      $("#jobLog").insertAdjacentHTML("beforeend", `<div class="jline jerr">✗ ${esc(job.error)}</div>`);
      onDone && onDone(job.error);
    }
  }, 1500);
}

async function refreshWorlds(keepCurrent = true) {
  const data = await api("/api/worlds");
  state.worlds = data.worlds;
  const ul = $("#worldList");
  ul.innerHTML = "";
  for (const w of state.worlds) {
    const li = document.createElement("li");
    if (keepCurrent && w.name === state.current) li.classList.add("active");
    li.innerHTML = `<div class="wname">${esc(w.name)}</div>
      <div class="wmeta">${w.counts.events}事 · ${w.counts.nations}国 · ${w.counts.persons}人</div>
      <div class="wops">
        <button class="btn small" data-act="edit">编辑</button>
        <button class="btn small danger" data-act="del">删除</button>
      </div>`;
    li.onclick = () => selectWorld(w.name);
    li.querySelector('[data-act="edit"]').onclick = (e) => {
      e.stopPropagation();
      openWorldModal(w.name);
    };
    li.querySelector('[data-act="del"]').onclick = async (e) => {
      e.stopPropagation();
      if (!confirm(`确定删除世界观「${w.name}」？其全部史书与数据将一并删除，不可恢复。`)) return;
      try {
        await api(`/api/world/${encodeURIComponent(w.name)}`, { method: "DELETE" });
        if (state.current === w.name) {
          state.current = null;
          state.world = null;
          $("#worldView").classList.add("hidden");
          $("#emptyState").classList.remove("hidden");
        }
        await refreshWorlds(false);
      } catch (err) {
        alert(err.message);
      }
    };
    ul.appendChild(li);
  }
}

async function selectWorld(name) {
  state.current = name;
  state.currentBook = null;
  $("#emptyState").classList.add("hidden");
  $("#worldView").classList.remove("hidden");
  await refreshWorld();
  await refreshWorlds();
}

async function refreshWorld() {
  if (!state.current) return;
  const data = await api(`/api/world/${encodeURIComponent(state.current)}`);
  state.world = data.world;
  renderDerive();
  renderTimeline();
  renderPersons();
  renderBooks();
}

function renderDerive() {
  const w = state.world;
  $("#premiseText").textContent = w.premise || "";
  $("#statsLine").innerHTML = [
    `<span>纪元 <b>${(w.calendar.eras || []).length}</b></span>`,
    `<span>大事 <b>${w.events.length}</b></span>`,
    `<span>国家 <b>${w.nations.length}</b></span>`,
    `<span>人物 <b>${w.persons.length}</b></span>`,
    `<span>家族 <b>${w.families.length}</b></span>`,
    `<span>设定 <b>${w.settings.length}</b></span>`,
  ].join("");
  const u = w.usage || {};
  $("#usageBadge").textContent = u.calls
    ? `本世界 token：${(u.input_tokens + u.output_tokens).toLocaleString()}（${u.calls}次调用）`
    : "";
  const sl = $("#settingsList");
  sl.innerHTML = w.settings.length
    ? ""
    : `<li><span class="dim">尚无设定。推演一次，或在上方添加设定。</span></li>`;
  [...w.settings].reverse().forEach((s) => {
    const li = document.createElement("li");
    const del = s.deleted || {};
    const delLine =
      (del.events && del.events.length) || (del.entities && del.entities.length)
        ? `<div class="sretcon">吃书：删事件 ${esc((del.events || []).join("、") || "无")}；除名 ${esc((del.entities || []).join("、") || "无")}</div>`
        : "";
    li.innerHTML = `<div>${esc(s.content)}</div>
      <div class="smeta">${esc(s.added_at)} · ${s.direction === "backward" ? "倒推" : "正推"}${s.retcon ? ' · <span class="retcon-badge">吃书</span>' : ""}${s.prototype ? ` · 原型：${esc(s.prototype)}` : ""}</div>
      ${s.interpretation ? `<div class="sinterp">整合：${esc(s.interpretation)}</div>` : ""}
      ${(s.retcon_notes || []).map((r) => `<div class="sretcon">修订：${esc(r)}</div>`).join("")}
      ${delLine}`;
    sl.appendChild(li);
  });
  const notes = w.prototype_notes || [];
  $("#prototypeNotes").innerHTML = notes
    .map(
      (n) => `<div class="note-item"><b>${esc(n.prototype || n.query)}</b>
      <div>${esc(n.essence || "")}</div>
      <div class="dim">${(n.borrowing || []).map((b) => `· ${esc(b)}`).join("<br>")}</div></div>`
    )
    .join("");
}

function renderTimeline() {
  const w = state.world;
  const fNation = $("#filterNation").value;
  const fPerson = $("#filterPerson").value;
  const fCert = $("#filterCertainty").value;
  const selN = $("#filterNation");
  const selP = $("#filterPerson");
  const sig = w.nations.map((n) => n.id).join() + "|" + w.persons.map((p) => p.id).join();
  if (selN.dataset.sig !== sig) {
    selN.dataset.sig = sig;
    const vN = fNation, vP = fPerson;
    selN.innerHTML = `<option value="">全部国家</option>`;
    selP.innerHTML = `<option value="">全部人物</option>`;
    w.nations.forEach((n) => selN.insertAdjacentHTML("beforeend", `<option>${esc(n.name)}</option>`));
    w.persons.forEach((p) => selP.insertAdjacentHTML("beforeend", `<option>${esc(p.name)}</option>`));
    selN.value = vN; selP.value = vP;
  }
  const norm = (s) => String(s || "").replace(/\s+/g, "").toLowerCase();
  const matchName = (list, target, kind) => {
    if (!target) return true;
    const reg = kind === "n" ? w.nations : w.persons;
    const ent = reg.find((x) => x.name === target);
    const names = new Set([norm(target)]);
    if (ent) (ent.aliases || []).forEach((a) => names.add(norm(a)));
    return (list || []).some((x) => names.has(norm(x)));
  };
  const events = w.events.filter(
    (ev) =>
      matchName(ev.nations, fNation, "n") &&
      matchName(ev.persons, fPerson, "p") &&
      (!fCert || ev.certainty === fCert)
  );
  const eras = w.calendar.eras || [];
  const box = $("#timeline");
  box.innerHTML = "";
  const covered = new Set();
  for (const era of eras) {
    const evs = events.filter(
      (ev) => ev.year >= era.start_year && ev.year <= era.end_year
    );
    if (!evs.length) continue;
    evs.forEach((ev) => covered.add(ev.id));
    const div = document.createElement("div");
    div.className = "era-block";
    div.innerHTML = `<h3 class="era-head">${esc(era.name)}<span class="era-range">${era.start_year} ~ ${era.end_year} 年 · ${esc(era.theme || "")}</span></h3>`;
    evs.forEach((ev) => div.appendChild(eventCard(ev)));
    box.appendChild(div);
  }
  const rest = events.filter((ev) => !covered.has(ev.id));
  if (rest.length) {
    const div = document.createElement("div");
    div.className = "era-block";
    div.innerHTML = `<h3 class="era-head">编外纪事</h3>`;
    rest.forEach((ev) => div.appendChild(eventCard(ev)));
    box.appendChild(div);
  }
  if (!box.children.length) {
    box.innerHTML = `<p class="dim">尚无大事。请到「推演」页开始推演。</p>`;
  }
}

function eventCard(ev) {
  const div = document.createElement("div");
  div.className = "event";
  div.innerHTML = `<span class="eyear">${esc(ev.year_text || ev.year)}</span>
    <span class="etitle">${esc(ev.title)}</span>
    <span class="correct-hint">点击勘误</span>
    <div class="esummary">${esc(ev.summary || "")}</div>
    <div class="etags">
      <span class="chip cert-${esc(ev.certainty || "史实")}">${esc(ev.certainty || "史实")}</span>
      ${(ev.tags || []).map((t) => `<span class="chip">${esc(t)}</span>`).join("")}
      ${(ev.nations || []).map((t) => `<span class="chip">⛳ ${esc(t)}</span>`).join("")}
      ${(ev.persons || []).map((t) => `<span class="chip">👤 ${esc(t)}</span>`).join("")}
    </div>`;
  div.onclick = () => openEventCorrect(ev);
  return div;
}

function renderPersons() {
  const w = state.world;
  drawGraph(w);
  const counts = {};
  w.events.forEach((ev) => (ev.persons || []).forEach((p) => (counts[p] = (counts[p] || 0) + 1)));
  const sorted = [...w.persons].sort((a, b) => (counts[b.name] || 0) - (counts[a.name] || 0));

  const nl = $("#nationList");
  nl.innerHTML = w.nations.length
    ? ""
    : `<div class="dim" style="padding:4px 10px">（无）</div>`;
  for (const n of w.nations) {
    const div = document.createElement("div");
    div.className = "entity-item";
    div.innerHTML = `<span class="ename">${esc(n.name)}</span>
      <span class="emeta"> ${n.founded ?? "?"}~${n.dissolved ?? "今"} · ${esc(n.capital || "都城不详")}${n.status === "fallen" ? " · 已亡" : ""}</span>
      <div class="emeta">${esc(n.summary || "")}</div>`;
    div.onclick = () => openEntityCorrect("nations", n);
    nl.appendChild(div);
  }

  const box = $("#personList");
  box.innerHTML = sorted.length
    ? ""
    : `<div class="dim" style="padding:4px 10px">（无）</div>`;
  for (const p of sorted) {
    const div = document.createElement("div");
    div.className = "person-item";
    const hasBook = (w.book_index.zhuan || {})[p.id];
    div.innerHTML = `<div class="pname">${esc(p.name)}</div>
      <div class="pmeta">${esc(p.nation || "无属")} · ${(p.roles || []).map(esc).join("/") || "身份不详"} · ${p.birth ?? "?"}~${p.death ?? "今"} · ${counts[p.name] || 0}事</div>
      <div class="pmeta">${esc(p.summary || "")}</div>
      <button class="btn small" data-correct>勘误</button>
      ${hasBook ? "" : `<button class="btn small" data-zhuan="${esc(p.name)}">立传</button>`}`;
    div.querySelector("[data-correct]").onclick = (e) => {
      e.stopPropagation();
      openEntityCorrect("persons", p);
    };
    box.appendChild(div);
  }
  box.querySelectorAll("[data-zhuan]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      startRender(`zhuan:${btn.dataset.zhuan}`);
    };
  });

  const fl = $("#familyList");
  fl.innerHTML = w.families.length
    ? ""
    : `<div class="dim" style="padding:4px 10px">（无）</div>`;
  for (const f of w.families) {
    const div = document.createElement("div");
    div.className = "entity-item";
    div.innerHTML = `<span class="ename">${esc(f.name)}</span>
      <span class="emeta"> ${esc(f.origin || "")} · 成员：${(f.members || []).map(esc).join("、") || "不详"}</span>
      <div class="emeta">${esc(f.summary || "")}</div>`;
    div.onclick = () => openEntityCorrect("families", f);
    fl.appendChild(div);
  }
}

function drawGraph(w) {
  const svg = $("#graphSvg");
  svg.innerHTML = "";
  const W = 800, H = 560;
  const persons = w.persons.slice(0, 60);
  if (!persons.length) {
    svg.innerHTML = `<text x="400" y="280" text-anchor="middle" fill="#9a917e">尚无人物</text>`;
    return;
  }
  const idx = {};
  persons.forEach((p, i) => (idx[p.name] = i));
  const norm = (s) => String(s || "").replace(/\s+/g, "").toLowerCase();
  const findIdx = (name) => {
    const t = norm(name);
    for (const p of persons) {
      if (norm(p.name) === t || (p.aliases || []).some((a) => norm(a) === t)) return idx[p.name];
    }
    return -1;
  };
  const edges = w.relations
    .map((r) => ({ a: findIdx(r.from), b: findIdx(r.to), type: r.type }))
    .filter((e) => e.a >= 0 && e.b >= 0 && e.a !== e.b);
  const seedRand = (seed) => () => {
    seed = (seed * 9301 + 49297) % 233280;
    return seed / 233280;
  };
  const rand = seedRand(20260731);
  const nodes = persons.map((p) => ({
    x: W / 2 + (rand() - 0.5) * W * 0.7,
    y: H / 2 + (rand() - 0.5) * H * 0.7,
    p,
  }));
  const nationColor = {};
  const palette = ["#c9a05a", "#5a7fa8", "#6a9a6a", "#b0524a", "#8a6ab0", "#4a9a9a", "#b08a4a"];
  let ci = 0;
  persons.forEach((p) => {
    const n = p.nation || "无属";
    if (!(n in nationColor)) nationColor[n] = palette[ci++ % palette.length];
  });
  for (let it = 0; it < 160; it++) {
    for (let i = 0; i < nodes.length; i++) {
      let fx = 0, fy = 0;
      for (let j = 0; j < nodes.length; j++) {
        if (i === j) continue;
        const dx = nodes[i].x - nodes[j].x, dy = nodes[i].y - nodes[j].y;
        const d2 = Math.max(dx * dx + dy * dy, 100);
        const f = 40000 / d2;
        fx += (dx / Math.sqrt(d2)) * f;
        fy += (dy / Math.sqrt(d2)) * f;
      }
      for (const e of edges) {
        if (e.a !== i && e.b !== i) continue;
        const other = nodes[e.a === i ? e.b : e.a];
        const dx = other.x - nodes[i].x, dy = other.y - nodes[i].y;
        const d = Math.max(Math.hypot(dx, dy), 1);
        const f = (d - 130) * 0.02;
        fx += (dx / d) * f * 30;
        fy += (dy / d) * f * 30;
      }
      nodes[i].x = Math.min(W - 60, Math.max(60, nodes[i].x + fx * 0.02));
      nodes[i].y = Math.min(H - 40, Math.max(40, nodes[i].y + fy * 0.02));
    }
  }
  const ns = "http://www.w3.org/2000/svg";
  for (const e of edges) {
    const a = nodes[e.a], b = nodes[e.b];
    const line = document.createElementNS(ns, "line");
    line.setAttribute("x1", a.x); line.setAttribute("y1", a.y);
    line.setAttribute("x2", b.x); line.setAttribute("y2", b.y);
    line.setAttribute("stroke", "#3a3444");
    line.setAttribute("stroke-width", "1.2");
    svg.appendChild(line);
    const label = document.createElementNS(ns, "text");
    label.setAttribute("x", (a.x + b.x) / 2);
    label.setAttribute("y", (a.y + b.y) / 2 - 3);
    label.setAttribute("fill", "#9a917e");
    label.setAttribute("font-size", "10");
    label.setAttribute("text-anchor", "middle");
    label.textContent = e.type;
    svg.appendChild(label);
  }
  for (const n of nodes) {
    const color = nationColor[n.p.nation || "无属"];
    const c = document.createElementNS(ns, "circle");
    c.setAttribute("cx", n.x); c.setAttribute("cy", n.y);
    c.setAttribute("r", "9");
    c.setAttribute("fill", color);
    c.setAttribute("stroke", "#14131a");
    c.setAttribute("stroke-width", "2");
    const title = document.createElementNS(ns, "title");
    title.textContent = `${n.p.name}（${n.p.nation || "无属"}）`;
    c.appendChild(title);
    svg.appendChild(c);
    const t = document.createElementNS(ns, "text");
    t.setAttribute("x", n.x);
    t.setAttribute("y", n.y - 14);
    t.setAttribute("fill", "#e8e0d0");
    t.setAttribute("font-size", "12");
    t.setAttribute("text-anchor", "middle");
    t.textContent = n.p.name;
    svg.appendChild(t);
  }
  const legend = Object.entries(nationColor);
  legend.forEach(([name, color], i) => {
    const g = document.createElementNS(ns, "g");
    const c = document.createElementNS(ns, "circle");
    c.setAttribute("cx", 20); c.setAttribute("cy", 20 + i * 20);
    c.setAttribute("r", "6"); c.setAttribute("fill", color);
    const t = document.createElementNS(ns, "text");
    t.setAttribute("x", 32); t.setAttribute("y", 24 + i * 20);
    t.setAttribute("fill", "#9a917e"); t.setAttribute("font-size", "12");
    t.textContent = name;
    svg.appendChild(c); svg.appendChild(t);
  });
}

function renderBooks() {
  const w = state.world;
  const books = w.books || { tongjian: null, ce: [], zhuan: [] };
  const box = $("#bookList");
  box.innerHTML = "";
  const groups = [
    ["幻梦通鉴（编年）", books.tongjian ? [books.tongjian] : []],
    ["蜃楼策（国别）", books.ce],
    ["黄粱传（纪传）", books.zhuan],
  ];
  for (const [label, items] of groups) {
    const g = document.createElement("div");
    g.className = "book-group";
    g.innerHTML = `<h4>${label}</h4>`;
    if (!items.length) g.insertAdjacentHTML("beforeend", `<div class="dim">（未修）</div>`);
    for (const b of items) {
      const div = document.createElement("div");
      div.className = "book-item" + (state.currentBook === b.path ? " active" : "");
      div.innerHTML = `<span>${esc(b.title)}</span>
        <span><span class="bsize">${(b.size / 1024).toFixed(1)}k</span>
        <button class="btn small danger bdel" title="删除此卷">✕</button></span>`;
      div.onclick = () => openBook(b.path, b.title);
      div.querySelector(".bdel").onclick = async (e) => {
        e.stopPropagation();
        if (!confirm(`确定删除「${b.title}」？此操作不可恢复。`)) return;
        try {
          await api(
            `/api/world/${encodeURIComponent(state.current)}/book?path=${encodeURIComponent(b.path)}`,
            { method: "DELETE" }
          );
          if (state.currentBook === b.path) {
            state.currentBook = null;
            $("#reader").innerHTML = "";
            $("#readerTitle").textContent = "选择左侧史书阅读";
            $("#readerOps").classList.add("hidden");
          }
          refreshWorld();
        } catch (err) {
          alert(err.message);
        }
      };
      g.appendChild(div);
    }
    box.appendChild(g);
  }
  const cand = $("#bookCandidates");
  cand.innerHTML = "";
  w.nations.forEach((n) => {
    if (!(w.book_index.ce || {})[n.id]) {
      cand.insertAdjacentHTML("beforeend",
        `<div class="cand-item"><span>⛳ ${esc(n.name)}</span><button class="btn small" data-ce="${esc(n.name)}">修策</button></div>`);
    }
  });
  w.persons.forEach((p) => {
    if (!(w.book_index.zhuan || {})[p.id]) {
      cand.insertAdjacentHTML("beforeend",
        `<div class="cand-item"><span>👤 ${esc(p.name)}</span><button class="btn small" data-zhuan="${esc(p.name)}">立传</button></div>`);
    }
  });
  w.families.forEach((f) => {
    if (!(w.book_index.zhuan || {})[f.id]) {
      cand.insertAdjacentHTML("beforeend",
        `<div class="cand-item"><span>🏠 ${esc(f.name)}</span><button class="btn small" data-jiazhuan="${esc(f.name)}">修家传</button></div>`);
    }
  });
  cand.querySelectorAll("[data-ce]").forEach((b) => (b.onclick = () => startRender(`ce:${b.dataset.ce}`)));
  cand.querySelectorAll("[data-zhuan]").forEach((b) => (b.onclick = () => startRender(`zhuan:${b.dataset.zhuan}`)));
  cand.querySelectorAll("[data-jiazhuan]").forEach((b) => (b.onclick = () => startRender(`jiazhuan:${b.dataset.jiazhuan}`)));
}

let formModalCtx = null;

function openFormModal({ title, fields, values, dangerLabel, onSave, onDanger }) {
  formModalCtx = { fields, onSave, onDanger };
  $("#formModalTitle").textContent = title;
  const body = $("#formModalBody");
  body.innerHTML = "";
  for (const f of fields) {
    const val = values[f.key];
    let input;
    if (f.type === "textarea") {
      input = `<textarea data-fkey="${f.key}" rows="4">${esc(val ?? "")}</textarea>`;
    } else if (f.type === "select") {
      input = `<select data-fkey="${f.key}">${f.options
        .map((o) => `<option ${o === val ? "selected" : ""}>${esc(o)}</option>`)
        .join("")}</select>`;
    } else {
      const shown = f.type === "csv" ? (val || []).join("，") : val ?? "";
      input = `<input data-fkey="${f.key}" type="${f.type === "number" ? "number" : "text"}" value="${esc(shown)}">`;
    }
    body.insertAdjacentHTML("beforeend", `<label>${esc(f.label)}${input}</label>`);
  }
  const danger = $("#formModalDanger");
  if (dangerLabel) {
    danger.textContent = dangerLabel;
    danger.classList.remove("hidden");
  } else {
    danger.classList.add("hidden");
  }
  $("#formModal").classList.remove("hidden");
}

function collectFormModal(fields) {
  const out = {};
  for (const f of fields) {
    const el = document.querySelector(`[data-fkey="${f.key}"]`);
    if (!el) continue;
    if (f.type === "csv") {
      out[f.key] = el.value.split(/[,，、]/).map((s) => s.trim()).filter(Boolean);
    } else if (f.type === "number") {
      out[f.key] = el.value === "" ? null : parseInt(el.value, 10);
    } else {
      out[f.key] = el.value;
    }
  }
  return out;
}

$("#formModalClose").onclick = () => $("#formModal").classList.add("hidden");
$("#formModalSave").onclick = async () => {
  if (!formModalCtx) return;
  const changes = collectFormModal(formModalCtx.fields);
  $("#formModal").classList.add("hidden");
  await formModalCtx.onSave(changes);
  formModalCtx = null;
};
$("#formModalDanger").onclick = async () => {
  if (!formModalCtx || !formModalCtx.onDanger) return;
  const ctx = formModalCtx;
  formModalCtx = null;
  $("#formModal").classList.add("hidden");
  await ctx.onDanger();
};

async function postCorrect(suffix, body) {
  toastJob("勘误");
  try {
    const d = await api(`/api/world/${encodeURIComponent(state.current)}/${suffix}`, {
      method: "POST",
      body,
    });
    pollJob(d.job_id);
  } catch (e) {
    $("#jobLog").innerHTML = `<div class="jline jerr">✗ ${esc(e.message)}</div>`;
  }
}

const EVENT_FIELDS = [
  { key: "year", label: "年份", type: "number" },
  { key: "title", label: "标题" },
  { key: "location", label: "地点" },
  { key: "certainty", label: "存疑级别", type: "select", options: ["史实", "推测", "传说"] },
  { key: "summary", label: "始末", type: "textarea" },
  { key: "nations", label: "涉及国家（逗号分隔）", type: "csv" },
  { key: "persons", label: "涉及人物（逗号分隔）", type: "csv" },
  { key: "families", label: "涉及家族（逗号分隔）", type: "csv" },
  { key: "tags", label: "标签（逗号分隔）", type: "csv" },
];

const ENTITY_FIELDS = {
  nations: [
    { key: "name", label: "国名" },
    { key: "aliases", label: "别称（逗号分隔）", type: "csv" },
    { key: "founded", label: "始建年份", type: "number" },
    { key: "dissolved", label: "亡于年份（留空为存续）", type: "number" },
    { key: "capital", label: "都城" },
    { key: "summary", label: "国情", type: "textarea" },
    { key: "status", label: "现状", type: "select", options: ["active", "fallen"] },
  ],
  persons: [
    { key: "name", label: "人名" },
    { key: "aliases", label: "别称（逗号分隔）", type: "csv" },
    { key: "birth", label: "生年", type: "number" },
    { key: "death", label: "卒年（留空为在世）", type: "number" },
    { key: "nation", label: "属国" },
    { key: "family", label: "家族" },
    { key: "roles", label: "身份（逗号分隔）", type: "csv" },
    { key: "summary", label: "生平概况", type: "textarea" },
    { key: "status", label: "存殁", type: "select", options: ["alive", "dead", "legendary"] },
  ],
  families: [
    { key: "name", label: "家族名" },
    { key: "aliases", label: "别称（逗号分隔）", type: "csv" },
    { key: "origin", label: "源起" },
    { key: "summary", label: "概况", type: "textarea" },
    { key: "members", label: "成员（逗号分隔）", type: "csv" },
  ],
};

function openEventCorrect(ev) {
  openFormModal({
    title: `勘误 · ${ev.title}`,
    fields: EVENT_FIELDS,
    values: ev,
    dangerLabel: "删去此事",
    onSave: (changes) => postCorrect("correct/event", { id: ev.id, changes }),
    onDanger: () => {
      if (!confirm(`确定删去事件「${ev.title}」？相关史书将联动重修。`)) return;
      return postCorrect("correct/event", { id: ev.id, delete: true });
    },
  });
}

function openEntityCorrect(kind, ent) {
  const label = { nations: "国家", persons: "人物", families: "家族" }[kind];
  openFormModal({
    title: `勘误 · ${label} · ${ent.name}`,
    fields: ENTITY_FIELDS[kind],
    values: ent,
    dangerLabel: "除名（焚其卷）",
    onSave: (changes) => postCorrect("correct/entity", { kind, id: ent.id, changes }),
    onDanger: () => {
      if (!confirm(`确定将「${ent.name}」除名？其史书将被焚毁，其名将从所有事件与关系中抹去。`))
        return;
      return postCorrect("correct/entity", { kind, id: ent.id, delete: true });
    },
  });
}

let worldModalTarget = null;

async function openWorldModal(name) {
  try {
    const data = await api(`/api/world/${encodeURIComponent(name)}`);
    worldModalTarget = name;
    $("#weditName").value = data.world.name;
    $("#weditPremise").value = data.world.premise || "";
    $("#weditDirection").value = data.world.direction_default || "forward";
    $("#worldModal").classList.remove("hidden");
  } catch (e) {
    alert(e.message);
  }
}

$("#worldModalClose").onclick = () => $("#worldModal").classList.add("hidden");

$("#btnSaveWorld").onclick = async () => {
  if (!worldModalTarget) return;
  const body = {
    new_name: $("#weditName").value.trim(),
    premise: $("#weditPremise").value,
    direction_default: $("#weditDirection").value,
  };
  try {
    const d = await api(`/api/world/${encodeURIComponent(worldModalTarget)}`, {
      method: "PATCH",
      body,
    });
    $("#worldModal").classList.add("hidden");
    const renamed = d.world.name;
    if (state.current === worldModalTarget) {
      state.current = renamed;
      await refreshWorld();
    }
    worldModalTarget = null;
    await refreshWorlds();
  } catch (e) {
    alert(e.message);
  }
};

async function openBook(path, title) {
  state.currentBook = path;
  state.currentBookTitle = title;
  $("#readerTitle").textContent = title;
  $("#readerOps").classList.remove("hidden");
  exitBookEdit();
  $("#reader").innerHTML = `<p class="dim">载入中…</p>`;
  renderBooks();
  try {
    const data = await api(
      `/api/world/${encodeURIComponent(state.current)}/book?path=${encodeURIComponent(path)}`
    );
    state.currentBookContent = data.content;
    $("#reader").innerHTML = mdToHtml(data.content);
  } catch (e) {
    $("#reader").innerHTML = `<p class="dim">读取失败：${esc(e.message)}</p>`;
  }
}

function exitBookEdit() {
  $("#bookEditArea").classList.add("hidden");
  $("#reader").classList.remove("hidden");
}

$("#btnEditBook").onclick = () => {
  if (!state.currentBook) return;
  $("#bookEditor").value = state.currentBookContent || "";
  $("#reader").classList.add("hidden");
  $("#bookEditArea").classList.remove("hidden");
};

$("#btnCancelEdit").onclick = exitBookEdit;

$("#btnSaveBook").onclick = async () => {
  if (!state.currentBook) return;
  const content = $("#bookEditor").value;
  try {
    await api(`/api/world/${encodeURIComponent(state.current)}/book`, {
      method: "PUT",
      body: { path: state.currentBook, content },
    });
    state.currentBookContent = content;
    $("#reader").innerHTML = mdToHtml(content);
    exitBookEdit();
    refreshWorld();
  } catch (e) {
    alert(e.message);
  }
};

$("#btnDeleteBook").onclick = async () => {
  if (!state.currentBook) return;
  if (!confirm(`确定删除「${state.currentBookTitle || state.currentBook}」？此操作不可恢复。`)) return;
  try {
    await api(
      `/api/world/${encodeURIComponent(state.current)}/book?path=${encodeURIComponent(state.currentBook)}`,
      { method: "DELETE" }
    );
    state.currentBook = null;
    $("#reader").innerHTML = "";
    $("#readerTitle").textContent = "选择左侧史书阅读";
    $("#readerOps").classList.add("hidden");
    refreshWorld();
  } catch (e) {
    alert(e.message);
  }
};

function mdToHtml(md) {
  const lines = String(md || "").split(/\r?\n/);
  let html = "", inList = false, para = [];
  const flushPara = () => {
    if (para.length) {
      html += `<p>${inline(para.join(" "))}</p>`;
      para = [];
    }
  };
  const flushList = () => {
    if (inList) { html += "</ul>"; inList = false; }
  };
  const inline = (s) =>
    esc(s)
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/\*([^*]+)\*/g, "<em>$1</em>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  for (const line of lines) {
    const t = line.trim();
    if (!t) { flushPara(); flushList(); continue; }
    let m;
    if ((m = t.match(/^(#{1,4})\s+(.*)$/))) {
      flushPara(); flushList();
      const lvl = m[1].length;
      html += `<h${lvl}>${inline(m[2])}</h${lvl}>`;
    } else if (/^---+$/.test(t)) {
      flushPara(); flushList();
      html += "<hr>";
    } else if (t.startsWith(">")) {
      flushPara(); flushList();
      html += `<blockquote>${inline(t.replace(/^>\s*/, ""))}</blockquote>`;
    } else if ((m = t.match(/^[-*]\s+(.*)$/))) {
      flushPara();
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${inline(m[1])}</li>`;
    } else {
      para.push(t);
    }
  }
  flushPara(); flushList();
  return html;
}

function startRender(bookKey) {
  toastJob(`修史：${bookKey}`);
  api(`/api/world/${encodeURIComponent(state.current)}/render`, {
    method: "POST",
    body: { book: bookKey },
  }).then((d) => pollJob(d.job_id, () => {
    if (state.tab === "books") refreshWorld();
  })).catch((e) => {
    $("#jobLog").innerHTML = `<div class="jline jerr">✗ ${esc(e.message)}</div>`;
  });
}

async function loadConfigUI() {
  const [cfg, prov] = await Promise.all([api("/api/config"), api("/api/providers")]);
  state.providers = prov.providers;
  state.taskLabels = prov.task_labels;
  const sel = $("#cfgProvider");
  sel.innerHTML = Object.entries(prov.providers)
    .map(([k, v]) => `<option value="${k}">${esc(v.label)}</option>`)
    .join("");
  sel.value = cfg.provider;
  $("#cfgBase").value = cfg.base_url || "";
  $("#cfgKey").value = "";
  $("#cfgKey").placeholder = cfg.api_key_masked
    ? `已保存（${cfg.api_key_masked}），留空保持不变`
    : "填写 API Key";
  $("#cfgTemp").value = cfg.temperature;
  $("#cfgMaxTokens").value = cfg.max_tokens;
  $("#cfgWebEnabled").checked = cfg.web_search?.enabled !== false;
  const box = $("#cfgModels");
  box.innerHTML = "";
  for (const [task, label] of Object.entries(prov.task_labels)) {
    box.insertAdjacentHTML(
      "beforeend",
      `<label>${esc(label)}<input data-model-task="${task}" value="${esc(cfg.models?.[task] || "")}"
        placeholder="${task === "default" ? "必填" : "留空则用默认模型"}"></label>`
    );
  }
}

$("#cfgProvider").addEventListener("change", () => {
  const p = state.providers[$("#cfgProvider").value];
  if (p) {
    $("#cfgBase").value = p.base_url;
    const def = document.querySelector('[data-model-task="default"]');
    if (def && !def.value) def.value = p.default_model;
  }
});

$("#btnConfig").onclick = async () => {
  await loadConfigUI();
  $("#configModal").classList.remove("hidden");
};
$("#configClose").onclick = () => $("#configModal").classList.add("hidden");

$("#btnSaveConfig").onclick = async () => {
  const models = {};
  document.querySelectorAll("[data-model-task]").forEach((el) => (models[el.dataset.modelTask] = el.value.trim()));
  const body = {
    provider: $("#cfgProvider").value,
    base_url: $("#cfgBase").value.trim(),
    api_key: $("#cfgKey").value.trim(),
    models,
    temperature: parseFloat($("#cfgTemp").value) || 1.0,
    max_tokens: parseInt($("#cfgMaxTokens").value) || 8000,
    web_search: { enabled: $("#cfgWebEnabled").checked, max_results: 5, fetch_pages: 3 },
  };
  try {
    await api("/api/config", { method: "POST", body });
    $("#configModal").classList.add("hidden");
  } catch (e) {
    $("#testResult").textContent = `保存失败：${e.message}`;
  }
};

$("#btnTest").onclick = async () => {
  $("#testResult").textContent = "测试中…";
  try {
    const model = document.querySelector('[data-model-task="default"]').value.trim();
    const d = await api("/api/config/test", {
      method: "POST",
      body: {
        base_url: $("#cfgBase").value.trim(),
        api_key: $("#cfgKey").value.trim(),
        model,
      },
    });
    $("#testResult").textContent = `✓ ${d.model} · ${d.latency}s · 回复：${d.reply}`;
  } catch (e) {
    $("#testResult").textContent = `✗ ${e.message}`;
  }
};

$("#createForm").onsubmit = async (e) => {
  e.preventDefault();
  const body = {
    name: $("#createName").value.trim(),
    premise: $("#createPremise").value.trim(),
    direction: $("#createDirection").value,
  };
  try {
    await api("/api/worlds", { method: "POST", body });
    $("#createName").value = "";
    $("#createPremise").value = "";
    await refreshWorlds(false);
    selectWorld(body.name);
  } catch (err) {
    alert(err.message);
  }
};

$("#btnDerive").onclick = async () => {
  if (!state.current) return;
  toastJob(`推演·${state.current}`);
  try {
    const d = await api(`/api/world/${encodeURIComponent(state.current)}/derive`, {
      method: "POST",
      body: { direction: $("#deriveDirection").value, focus: $("#deriveFocus").value.trim() },
    });
    pollJob(d.job_id);
  } catch (e) {
    $("#jobLog").innerHTML = `<div class="jline jerr">✗ ${esc(e.message)}</div>`;
  }
};

$("#btnIntegrate").onclick = async () => {
  if (!state.current) return;
  const content = $("#settingContent").value.trim();
  if (!content) return alert("请填写设定内容");
  toastJob(`整合设定·${state.current}`);
  try {
    const d = await api(`/api/world/${encodeURIComponent(state.current)}/settings`, {
      method: "POST",
      body: {
        content,
        direction: $("#settingDirection").value,
        prototype: $("#settingPrototype").value.trim(),
        use_web: $("#settingUseWeb").checked,
        retcon: $("#settingRetcon").checked,
      },
    });
    $("#settingContent").value = "";
    pollJob(d.job_id);
  } catch (e) {
    $("#jobLog").innerHTML = `<div class="jline jerr">✗ ${esc(e.message)}</div>`;
  }
};

$("#btnResearch").onclick = async () => {
  if (!state.current) return;
  const query = $("#prototypeQuery").value.trim();
  if (!query) return alert("请填写检索主题");
  toastJob(`考据·${query}`);
  try {
    const d = await api(`/api/world/${encodeURIComponent(state.current)}/prototype`, {
      method: "POST",
      body: { query },
    });
    pollJob(d.job_id);
  } catch (e) {
    $("#jobLog").innerHTML = `<div class="jline jerr">✗ ${esc(e.message)}</div>`;
  }
};

$("#btnRerender").onclick = () => {
  if (!state.currentBook) return;
  const path = state.currentBook;
  const stem = (path.split("/")[1] || "").replace(/\.md$/, "");
  let key = "tongjian";
  if (path.startsWith("蜃楼策/")) key = `ce:${stem.replace(/策$/, "")}`;
  else if (path.startsWith("黄粱传/")) {
    key = stem.endsWith("家传") ? `jiazhuan:${stem.slice(0, -2)}` : `zhuan:${stem.replace(/传$/, "")}`;
  }
  startRender(key);
};

$$(".tab").forEach((tab) => {
  tab.onclick = () => {
    $$(".tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    state.tab = tab.dataset.tab;
    $$(".tabpane").forEach((p) => p.classList.add("hidden"));
    $(`#tab-${state.tab}`).classList.remove("hidden");
    if (state.world) {
      if (state.tab === "timeline") renderTimeline();
      if (state.tab === "persons") renderPersons();
      if (state.tab === "books") renderBooks();
    }
  };
});

["filterNation", "filterPerson", "filterCertainty"].forEach((id) => {
  $(`#${id}`).addEventListener("change", renderTimeline);
});

$("#jobClose").onclick = () => $("#jobPanel").classList.add("hidden");

refreshWorlds(false);
