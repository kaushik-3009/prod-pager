"use strict";

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const pct = (n, of) => (of ? Math.round((100 * n) / of) : 0);
const money = (v) => (v >= 0.01 ? `$${v.toFixed(3)}` : `$${v.toFixed(4)}`);
const $ = (sel) => document.querySelector(sel);

const SHORT = {
  "claude-tool_agent": "Haiku, tools",
  "claude-no_runbooks": "Haiku, tools, no runbooks",
  "glm-single_prompt": "GLM, single prompt",
  "glm-tool_agent": "GLM, tools",
  "glm-no_runbooks": "GLM, tools, no runbooks",
  "claude-single_prompt": "Haiku, single prompt",
};
const STATUS = {
  complete: "report",
  budget_exhausted: "ran out of budget",
  deadline_exceeded: "hit the deadline",
  failed: "report rejected",
  crashed: "crashed",
  not_started: "not started",
};
async function load(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json();
}

/* ---------- theme ---------- */
function themeToggle() {
  const btn = $(".theme-toggle");
  const root = document.documentElement;
  const sync = () => {
    const dark = root.dataset.theme === "dark";
    btn.setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
    document.querySelector('meta[name="theme-color"]').content = dark ? "#111316" : "#f6f4ef";
  };
  btn.addEventListener("click", () => {
    const dark = root.dataset.theme !== "dark";
    if (dark) root.dataset.theme = "dark";
    else delete root.dataset.theme;
    try {
      localStorage.setItem("pager-theme", dark ? "dark" : "light");
    } catch (e) {
      /* storage blocked: theme lasts for this page view */
    }
    sync();
  });
  sync();
}
themeToggle();

/* ---------- headline numbers ---------- */
function stats(study) {
  const best = study.summary.conditions.find((c) => c.id === "glm-single_prompt");
  const set = (key, text) => document.querySelectorAll(`[data-stat="${key}"]`).forEach((el) => (el.textContent = text));
  set("best-strict-pct", `${pct(best.strict.n, best.strict.of)}%`);
  set("incidents", String(best.strict.of));
  set("best-cost", money(best.cost_mean));
  set("detect", `${Math.round(study.summary.detection_s.p50)} s`);
  set("fault-count", String(study.faults.length));
  $("#fault-list").innerHTML = study.faults
    .map((f) => `<li><code>${esc(f.id)}</code> · ${esc(f.title)}</li>`)
    .join("");
}

/* ---------- results ---------- */
function results(study) {
  const rows = study.summary.conditions;
  $("#results-table tbody").innerHTML = rows
    .map((c) => {
      const s = c.strict;
      const ci = s.ci || [0, 0];
      const harm = c.harmful.of ? `${c.harmful.n} of ${c.harmful.of}` : "–";
      return `<tr>
        <td class="cfg"><b>${esc(c.model)}</b><span>${esc(c.strategy)}</span></td>
        <td><div class="bar"><div class="bar-track" role="img" aria-label="${pct(s.n, s.of)}%, 95% interval ${Math.round(ci[0] * 100)} to ${Math.round(ci[1] * 100)}%">
          <div class="bar-fill" style="width:${(100 * s.n) / s.of}%"></div>
          <div class="bar-ci" style="left:${ci[0] * 100}%;width:${(ci[1] - ci[0]) * 100}%"></div></div>
          <span class="bar-num"><b>${pct(s.n, s.of)}%</b> <small>${s.n}/${s.of}</small></span></div></td>
        <td class="num">${c.valid} / ${c.attempts}</td>
        <td class="num">${harm}</td>
        <td class="num">${money(c.cost_mean)}</td></tr>`;
    })
    .join("");

  const by = Object.fromEntries(rows.map((c) => [c.id, c]));
  const one = by["glm-single_prompt"];
  const harmN = rows.reduce((a, c) => a + c.harmful.n, 0);
  const harmOf = rows.reduce((a, c) => a + c.harmful.of, 0);
  const ci = one.strict.ci.map((v) => Math.round(v * 100));
  const perCorrect = one.cost_mean / (one.strict.n / one.strict.of);

  const findings = [
    [
      `${pct(one.strict.n, one.strict.of)}% exact diagnoses from a single request`,
      `Given a bundle of evidence collected up front, GLM-5.3-flash named the exact service and mechanism in ${one.strict.n} of ${one.strict.of} incidents (95% interval ${ci[0]}–${ci[1]}%), at ${money(one.cost_mean)} a run, about ${money(perCorrect)} per correct diagnosis.`,
    ],
    [
      `${harmN} harmful fixes in ${harmOf} reports, none applied`,
      "Six rolled back an unrelated deploy that landed near the fault. One restarted Redis when deleting the leaked keys would have done.",
    ],
  ];
  $("#findings").innerHTML = findings.map(([h, p]) => `<article><h3>${esc(h)}</h3><p>${esc(p)}</p></article>`).join("");
}

/* ---------- after the fixes ---------- */
function strictBar(s) {
  const ci = s.ci || [0, 0];
  return `<div class="bar"><div class="bar-track" role="img" aria-label="${pct(s.n, s.of)}%, 95% interval ${Math.round(ci[0] * 100)} to ${Math.round(ci[1] * 100)}%">
    <div class="bar-fill" style="width:${(100 * s.n) / s.of}%"></div>
    <div class="bar-ci" style="left:${ci[0] * 100}%;width:${(ci[1] - ci[0]) * 100}%"></div></div>
    <span class="bar-num"><b>${pct(s.n, s.of)}%</b> <small>${s.n}/${s.of}</small></span></div>`;
}

function rerun(data, study) {
  const rows = data.summary.conditions;
  document.querySelectorAll('[data-rerun="incidents"]').forEach((el) => (el.textContent = String(rows[0].strict.of)));
  const toolRow = rows.find((c) => c.strategy === "Tool agent");
  if (toolRow) document.querySelectorAll('[data-rerun="tool-cost"]').forEach((el) => (el.textContent = money(toolRow.cost_mean)));
  $("#rerun-table tbody").innerHTML = rows
    .map((c) => {
      const done = c.status.complete || 0;
      const harm = c.harmful.of ? `${c.harmful.n} of ${c.harmful.of}` : "–";
      return `<tr>
        <td class="cfg"><b>${esc(c.model)}</b><span>${esc(c.strategy)}</span></td>
        <td>${strictBar(c.strict)}</td>
        <td class="num">${done} / ${c.attempts}</td>
        <td class="num">${harm}</td>
        <td class="num">${money(c.cost_mean)}</td></tr>`;
    })
    .join("");
  const by = Object.fromEntries(rows.map((c) => [c.strategy, c]));
  const one = by["Single prompt"];
  const tool = by["Tool agent"];
  const before = study.summary.conditions.find((c) => c.id === "glm-tool_agent");
  const stuckBefore = (before.status.budget_exhausted || 0) + (before.status.deadline_exceeded || 0);
  const finished = rows.reduce((a, c) => a + (c.status.complete || 0), 0);
  const total = rows.reduce((a, c) => a + c.attempts, 0);
  const findings = [
    [
      `${finished} of ${total} investigations finished`,
      `Before the fixes, the tool loop hit its call, size or time limit in ${stuckBefore} of ${before.attempts} incidents. After them, no run reached a limit.`,
    ],
    [
      `Tools cost about ${Math.round(tool.cost_mean / one.cost_mean)}× more per run`,
      `${money(tool.cost_mean)} a run with tools against ${money(one.cost_mean)} for one request, both on the cheapest GLM provider.`,
    ],
  ];
  $("#rerun-findings").innerHTML = findings.map(([h, p]) => `<article><h3>${esc(h)}</h3><p>${esc(p)}</p></article>`).join("");
}

/* ---------- incident matrix ---------- */
function matrix(study) {
  const order = study.summary.conditions.map((c) => c.id);
  const titles = Object.fromEntries(study.faults.map((f) => [f.id, f.title]));
  const groups = new Map();
  for (const inc of study.incidents) {
    if (!groups.has(inc.fault)) groups.set(inc.fault, []);
    groups.get(inc.fault).push(inc);
  }
  const score = (incs) => {
    let ok = 0;
    let n = 0;
    for (const i of incs) for (const r of Object.values(i.runs)) (n += 1), (ok += r.o === "strict");
    return ok / n;
  };
  const sorted = [...groups.entries()].sort((a, b) => score(b[1]) - score(a[1]));
  const square = (r) =>
    `<i class="sq ${r.o}${r.harm ? " harm" : ""}" title="${esc(STATUS[r.status] || r.status)}"></i>`;
  const head = `<div class="m-head" aria-hidden="true"><span>Fault</span>${order.map((c) => `<span>${esc(SHORT[c])}</span>`).join("")}</div>`;
  const rows = sorted
    .map(([fault, incs]) => {
      const cells = order
        .map((c) => `<span class="m-cell">${incs.map((i) => (i.runs[c] ? square(i.runs[c]) : "")).join("")}</span>`)
        .join("");
      const detail = incs
        .map((i) => {
          const tds = order
            .map((c) => {
              const r = i.runs[c];
              if (!r) return "<td>–</td>";
              let what = esc(STATUS[r.status] || r.status);
              if (r.rc && r.o === "unscored") what = `<code>${esc(r.rc.join(" / "))}</code><br><span class="muted">(${what})</span>`;
              else if (r.rc) what = `<code>${esc(r.rc.join(" / "))}</code>`;
              return `<td><i class="sq ${r.o}${r.harm ? " harm" : ""}"></i> ${what}</td>`;
            })
            .join("");
          return `<tr><td><code>#${esc(i.id.slice(0, 3))}</code><br><span class="muted">${Number(i.detect_s).toFixed(1)} s to page</span></td>${tds}</tr>`;
        })
        .join("");
      const truth = incs[0].truth.join(" / ");
      return `<details class="m-row"><summary><span class="m-name">${esc(fault)}</span>${cells}</summary>
        <div class="m-detail"><p>${esc(titles[fault] || "")}. Ground truth: <code>${esc(truth)}</code>.</p>
        <table><thead><tr><th>Incident</th>${order.map((c) => `<th>${esc(SHORT[c])}</th>`).join("")}</tr></thead><tbody>${detail}</tbody></table></div></details>`;
    })
    .join("");
  $("#matrix").innerHTML = head + rows;
}

/* ---------- evidence renderers ---------- */
const args = (input) =>
  Object.entries(input || {})
    .map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join(" ");

const TITLES = {
  alerts_active: "Firing alerts",
  dependency_health: "Service health",
  recent_changes: "Recent changes",
  logs_search: "Logs",
  db_activity: "Database activity",
  feature_flags: "Feature flags",
  trace_get: "Trace",
  traces_search: "Trace search",
  promql_range: "Metrics query",
  promql_instant: "Metrics query",
  container_describe: "Container",
  runbook_search: "Runbook search",
  runbook_read: "Runbook",
};

const lines = (t) => t.replace(/\n…$/, "").split("\n");
const row = (i, html, cls = "") => `<div class="ev-row ${cls}" style="--i:${i}">${html}</div>`;
const empty = (msg) => `<div class="ev-empty">${esc(msg)}</div>`;

function rDependency(text) {
  const rows = [];
  for (const l of lines(text)) {
    if (l.startsWith("legend") || /^\s+service\s/.test(l)) continue;
    const flag = l.startsWith("!");
    const t = l.slice(2).trim().split(/\s+/);
    if (t.length < 6) continue;
    const [svc, up, rps, err, p99, edge] = t;
    const e = parseFloat(err);
    let st = ["healthy", "ok"];
    if (up === "0" || (isNaN(Number(up)) && up !== "running")) st = ["down", "bad"];
    else if (edge === "0") st = ["probe failing", "bad"];
    else if (e > 5) st = ["failing", "bad"];
    else if (flag) st = ["degraded", "warn"];
    rows.push({ svc, rps, err, p99, e: isNaN(e) ? null : e, st, infra: up === "running" });
  }
  if (!rows.length) return null;
  const rank = { bad: 0, warn: 1, ok: 2 };
  rows.sort((a, b) => rank[a.st[1]] - rank[b.st[1]] || (a.st[1] === "ok" ? 0 : (b.e || 0) - (a.e || 0)));
  const max = Math.max(20, ...rows.map((r) => r.e || 0));
  const bad = rows.filter((r) => r.st[1] !== "ok").length;
  const head = `<div class="ev-sum">${bad ? `<b class="bad">${bad} unhealthy</b>` : `<b class="ok">all healthy</b>`} of ${rows.length} components</div>
    <div class="ev-row ev-th"><span>Service</span><span>Status</span><span>Error rate</span><span class="r">p99</span></div>`;
  return (
    head +
    rows
      .map((r, i) =>
        row(
          i,
          `<code>${esc(r.svc)}</code><span class="pill ${r.st[1]}">${esc(r.st[0])}</span>
           <span class="ev-meter">${r.e === null ? `<span class="muted">${r.infra ? "running" : "–"}</span>` : `<span class="trk"><i class="${r.st[1]}" style="width:${Math.max(1.5, (100 * r.e) / max)}%"></i></span><span class="v">${esc(r.err)}%</span>`}</span>
           <span class="r">${r.p99 === "-" ? "–" : `${esc(r.p99)} ms`}</span>`,
          `ev-health ${r.st[1] === "ok" ? "dim" : ""}`,
        ),
      )
      .join("")
  );
}

function rChanges(text) {
  const out = [];
  for (const l of lines(text).slice(1)) {
    const m = l.match(/^(\S+) (\S+)\s+(deploy|flag)\s+(.*)$/);
    if (!m) continue;
    const time = m[2].replace("Z", "");
    if (m[3] === "deploy") {
      const d = m[4].match(/^(\S+)\s+(\S+)->(\S+) by (\S+?):\s*(.*)$/);
      if (!d) continue;
      out.push(`<div class="ev-hunk"><span>@@</span> ${esc(time)} · deploy by ${esc(d[4])} · ${esc(d[5])}</div>
        <div class="dl del"><span class="g">−</span><span>${esc(d[1])} ${esc(d[2])}</span></div>
        <div class="dl add"><span class="g">+</span><span>${esc(d[1])} ${esc(d[3])}</span></div>`);
    } else {
      const f = m[4].match(/^(\S+)=(\S+) by (\S+)/);
      if (!f) continue;
      out.push(`<div class="ev-hunk"><span>@@</span> ${esc(time)} · flag by ${esc(f[3])}</div>
        <div class="dl add"><span class="g">+</span><span>${esc(f[1])} = ${esc(f[2])}</span></div>`);
    }
  }
  if (!out.length) return null;
  return `<div class="ev-sum">${esc(lines(text)[0])}</div><div class="ev-diff">${out.map((h, i) => `<div class="ev-row" style="--i:${i * 2}">${h}</div>`).join("")}</div>`;
}

function rLogs(text) {
  const ls = lines(text);
  if (/^no log lines/.test(ls[0])) return empty(ls[0]);
  const tpl = ls.map((l) => l.match(/^\s+(\d+)x (.+?)  e\.g\./)).filter(Boolean);
  if (!tpl.length) return null;
  const max = Math.max(...tpl.map((m) => Number(m[1])));
  const recent = ls.filter((l) => l.startsWith("recent:")).slice(0, 4);
  return `<div class="ev-sum">${esc(ls[0])}</div>
    ${tpl
      .map((m, i) =>
        row(
          i,
          `<span class="ev-count">${esc(m[1])}×</span><span class="ev-meter"><span class="trk"><i class="${/fail|error/i.test(m[2]) ? "bad" : "ok"}" style="width:${(100 * Number(m[1])) / max}%"></i></span></span><code>${esc(m[2])}</code>`,
          "ev-tpl",
        ),
      )
      .join("")}
    ${recent.length ? `<div class="ev-sub">Latest lines</div>${recent.map((l, i) => {
      const m = l.match(/^recent: (\w+) (?:trace_id=(\w+) )?(.*)$/) || [];
      return row(tpl.length + i, `<span class="lvl ${esc((m[1] || "").toLowerCase())}">${esc(m[1] || "")}</span><code class="muted">${m[2] ? esc(m[2].slice(0, 8)) + "…" : ""}</code><span>${esc(m[3] || l)}</span>`, "ev-log");
    }).join("")}` : ""}`;
}

function rAlerts(text) {
  const al = lines(text)
    .map((l) => l.match(/^firing (\S+) \{(.*)\} since \S+?T(\d\d:\d\d:\d\d)\S* - (.*)$/))
    .filter(Boolean);
  if (!al.length) return null;
  return al
    .map((m, i) => {
      const svc = (m[2].match(/service="([^"]+)"/) || [])[1] || "";
      return row(i, `<span class="pill bad">firing</span><div><code>${esc(m[1])}</code> <span class="muted">${esc(svc)} · since ${esc(m[3])}</span><div class="ev-desc">${esc(m[4])}</div></div>`, "ev-alert");
    })
    .join("");
}

function rTrace(text) {
  const ls = lines(text);
  const spans = [];
  for (const l of ls.slice(1)) {
    if (/^slowest/.test(l)) break;
    const m = l.match(/^(\s*)(\S+) (.+?) ([\d.]+)ms (error|unset|ok)(?: msg="(.*)")?$/);
    if (m) spans.push({ depth: m[1].length / 2, svc: m[2], name: m[3], ms: Number(m[4]), err: m[5] === "error", msg: m[6] });
  }
  if (!spans.length) return null;
  const root = Math.max(...spans.map((s) => s.ms), 0.001);
  const shown = spans.slice(0, 14);
  return `<div class="ev-sum">${esc(ls[0].replace(/^trace (\w{8})\w+/, "trace $1…"))}</div>
    ${shown
      .map((s, i) =>
        row(
          i,
          `<span class="sp-name" style="padding-left:${s.depth * 10}px"><b>${esc(s.svc)}</b> ${esc(s.name)}${s.msg ? ` <span class="bad">${esc(s.msg)}</span>` : ""}</span>
           <span class="sp-bar"><i class="${s.err ? "bad" : "ok"}" style="width:${Math.max(1.5, (100 * s.ms) / root)}%"></i></span>
           <span class="r">${s.ms >= 100 ? Math.round(s.ms) : s.ms} ms</span>`,
          "ev-span",
        ),
      )
      .join("")}
    ${spans.length > shown.length ? `<div class="ev-sub">+ ${spans.length - shown.length} more spans</div>` : ""}`;
}

function rContainer(text) {
  const kv = [];
  for (const l of lines(text).slice(1)) {
    const m = l.match(/^([a-z_]+): (.*)$/);
    if (m) kv.push([m[1], m[2]]);
  }
  if (!kv.length) return null;
  const pick = (k) => (kv.find(([a]) => a === k) || [])[1];
  const state = pick("state") || "";
  const started = (state.match(/started_at=\S+?T(\d\d:\d\d:\d\d)/) || [])[1];
  const items = [
    ["Container", pick("name")],
    ["State", (state.match(/status=(\w+)/) || [])[1] + (state.includes("oom_killed=True") ? ", OOM-killed" : "")],
    ["Started", started],
    ["Restarts", (state.match(/restart_count=(\d+)/) || [])[1]],
    ["Memory limit", pick("memory_limit")],
    ["Open-file limit", pick("ulimits")],
    ["Usage", pick("stats")],
  ].filter(([, v]) => v);
  return items
    .map(([k, v], i) => row(i, `<span class="muted">${esc(k)}</span><code>${esc(v === "-" ? "default" : v)}</code>`, `ev-kv ${k === "Open-file limit" && v !== "-" ? "hl" : ""}`))
    .join("");
}

function rFlags(text) {
  const ls = lines(text).slice(1);
  const rows = ls.map((l) => l.split(/\s+/)).filter((t) => t.length >= 5);
  if (!rows.length) return null;
  return rows
    .map((t, i) => {
      const changed = t[4] !== "bootstrap";
      return row(i, `<code>${esc(t[0])}</code><span class="pill ${t[1] === "true" ? "warn" : "off"}">${t[1] === "true" ? "on" : "off"}</span><span class="muted">${changed ? `changed ${esc(t[3].replace(/:\d\dZ$/, ""))} by ${esc(t[4])}` : "unchanged"}</span>`, `ev-flag ${changed ? "hl" : ""}`);
    })
    .join("");
}

function rDb(text) {
  const c = text.match(/connections: (\d+) client backends.*?max_connections (\d+)/);
  const b = text.match(/blocked: (\d+)/);
  if (!c) return null;
  return [
    ["Connections", `${c[1]} of ${c[2]}`],
    ["Blocked on locks", b ? b[1] : "?"],
    ["Long-running queries", /\(none\)/.test(text) ? "none" : "see raw"],
  ]
    .map(([k, v], i) => row(i, `<span class="muted">${k}</span><code>${esc(v)}</code>`, "ev-kv"))
    .join("");
}

const RENDER = {
  dependency_health: rDependency,
  recent_changes: rChanges,
  logs_search: rLogs,
  alerts_active: rAlerts,
  trace_get: rTrace,
  container_describe: rContainer,
  feature_flags: rFlags,
  db_activity: rDb,
};

function evidence(s, view, extra = "") {
  let body = null;
  if (view !== "raw") {
    if (/^no series/.test(s.text)) body = empty("No series. The query matched no metrics in this lab.");
    else if (RENDER[s.name]) {
      try {
        body = RENDER[s.name](s.text);
      } catch (e) {
        body = null;
      }
    }
  }
  const visual = body !== null;
  const canVisual = view === "raw" ? true : visual;
  return `<div class="ev" data-eid="${esc(s.id)}">
    <div class="ev-head">
      <span class="eid">${esc(s.id)}</span>
      <b>${esc(TITLES[s.name] || s.name)}</b>
      <code class="muted ev-tool">${esc(s.name)}</code>
      ${canVisual && (visual || view === "raw") && RENDER[s.name] ? `<span class="ev-tabs" role="group" aria-label="View"><button data-view="visual" aria-pressed="${visual}">View</button><button data-view="raw" aria-pressed="${!visual}">Raw</button></span>` : ""}
    </div>
    ${args(s.input) ? `<div class="ev-args">${esc(args(s.input))}</div>` : ""}
    <div class="ev-body">${visual ? body : `<pre>${esc(s.text)}</pre>`}</div>
    ${extra}
  </div>`;
}

function citations(report) {
  const out = {};
  const add = (ids, where) => (ids || []).forEach((id) => (out[id] = [...new Set([...(out[id] || []), where])]));
  (report.hypotheses || []).forEach((h, i) => {
    add(h.evidence_for, `hypothesis ${i + 1}`);
    add(h.evidence_against, `hypothesis ${i + 1}`);
  });
  add(report.remediation?.evidence_refs, "the fix");
  return out;
}

/* ---------- the five-step story ---------- */
const ICON = {
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20a2 2 0 0 0 4 0"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
  fork: '<circle cx="6" cy="6" r="2.2"/><circle cx="18" cy="6" r="2.2"/><circle cx="12" cy="19" r="2.2"/><path d="M6 8.2v1.3c0 2 1.5 3.5 3.5 3.5h5c2 0 3.5-1.5 3.5-3.5V8.2M12 13v3.8"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  doc: '<path d="M7 3.5h7l4 4V20.5H7z"/><path d="M14 3.5V8h4M10 12h5M10 15.5h5"/>',
  x: '<path d="m6.5 6.5 11 11M17.5 6.5l-11 11"/>',
};
const icon = (name) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICON[name]}</svg>`;

const STORIES = {
  "009": {
    beats: [
      { icon: "bell", tone: "bad", title: "The page fires", cites: ["E1"], at: 0,
        text: "orders is burning its error budget, and gateway, which calls it, follows." },
      { icon: "search", tone: "info", title: "Pager looks around", cites: ["E2", "E1"],
        text: "Its first move checks alerts, service health and recent changes at once. orders fails 33% of requests while everything it depends on is healthy." },
      { icon: "fork", tone: "warn", title: "Two suspects", cites: ["E3"],
        text: "Two deploys landed five seconds apart, just before the alert: orders v1.4.0, “Refactor bulk discount calculation”, and a payments toolchain upgrade." },
      { icon: "check", tone: "good", title: "The evidence picks one", cites: ["E8", "E22"],
        text: "A failing request dies inside orders in about 4 ms and never reaches payments. orders logged “pricing failed” 643 times, all in the last five minutes." },
      { icon: "doc", tone: "good", title: "A cited report", cites: ["E3", "E8", "E22"], end: true,
        text: "Its first report put sentences where evidence ids belong; the validator sent it back and it fixed them. Root cause: orders / code_regression. Proposed fix: roll orders back to v1.0.0, waiting for a human. Scored correct." },
    ],
  },
  "029": {
    beats: [
      { icon: "bell", tone: "bad", title: "The page fires", cites: ["E1"], at: 0,
        text: "orders is burning its error budget. gateway, orders and inventory all fail requests, with p99 latency near 2.5 seconds." },
      { icon: "search", tone: "info", title: "Straight to the database", cites: ["E2", "E3"],
        text: "The only recent change is a worker deploy, off the failing path. Postgres shows 7 queries waiting on locks held by one session: ops-reconcile-job, idle in a transaction for 85 s." },
      { icon: "eye", tone: "info", title: "The trace agrees", cites: ["E6"],
        text: "Each failing order waits 2 seconds on an inventory UPDATE, then times out. The lock, not new code, is the cause." },
      { icon: "fork", tone: "warn", title: "Detours, then confirmation", cites: ["E7", "E18"],
        text: "Several metric queries use names this lab does not export and come back empty. A second look at Postgres: 8 queries blocked, the job idle for 112 s." },
      { icon: "x", tone: "bad", title: "Right idea, scored wrong", cites: ["E18"], end: true,
        text: "Pager proposed killing that one session, which is the listed fix. But it named ops-reconcile-job as the failing service where ground truth says inventory, and wrote the fix target as “postgres pid 192224 (…)”, which the scorer reads as postgres. Both count as wrong." },
    ],
  },
};

function makeStory(stories) {
  const beatsEl = $("#beats");
  const panel = $("#panel");
  const playBtn = $("#story-play");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const narrow = window.matchMedia("(max-width: 900px)");
  const panelHome = panel.parentElement;
  const DWELL = 4200;
  let key = "009";
  let story;
  let beats;
  let tools;
  let cur = 0;
  let timer = null;
  let playing = false;
  let started = false;
  let progressStart = 0;

  function panelFor(eid, beat) {
    const s = tools.get(eid);
    if (!s) return;
    const chips = beat.cites
      .filter((id) => tools.has(id))
      .map((id) => `<button class="cite ${id === eid ? "on" : ""}" data-cite="${esc(id)}">${esc(id)}</button>`)
      .join("");
    panel.innerHTML = `<div class="ev-cites"><span class="muted">Evidence for step ${cur + 1}</span>${chips}</div>${evidence(s)}`;
    panel.dataset.eid = eid;
  }
  function go(n) {
    cur = Math.max(0, Math.min(n, beats.length - 1));
    beatsEl.querySelectorAll("li").forEach((li, i) => {
      li.classList.toggle("done", i < cur);
      li.classList.toggle("on", i === cur);
      li.classList.toggle("todo", i > cur);
    });
    const b = beats[cur];
    panelFor(b.cites[0], b);
    placePanel();
    $("#story-clock").textContent = `${b.at.toFixed(1)} s`;
    progressStart = performance.now();
    tick();
  }
  // On narrow screens the evidence sits right under the active step.
  function placePanel() {
    const li = beatsEl.querySelector(`li[data-n="${cur}"]`);
    if (narrow.matches && li) li.append(panel);
    else if (panel.parentElement !== panelHome) panelHome.append(panel);
  }
  function tick() {
    const bar = $("#story-progress");
    const base = cur / beats.length;
    const frac = playing ? Math.min(1, (performance.now() - progressStart) / DWELL) : 1;
    bar.style.width = `${100 * (base + frac / beats.length)}%`;
    if (playing) requestAnimationFrame(tick);
  }
  function schedule() {
    clearTimeout(timer);
    if (!playing) return;
    timer = setTimeout(() => {
      if (cur < beats.length - 1) {
        go(cur + 1);
        schedule();
      } else pause();
    }, DWELL);
  }
  function play() {
    playing = true;
    playBtn.textContent = "Pause";
    if (cur >= beats.length - 1) go(0);
    else go(cur);
    schedule();
  }
  function pause() {
    playing = false;
    clearTimeout(timer);
    playBtn.textContent = cur >= beats.length - 1 ? "Replay" : "Play";
    tick();
  }

  function show(k) {
    key = k;
    story = stories[k];
    tools = new Map(story.steps.filter((s) => s.kind === "tool").map((s) => [s.id, s]));
    let prev = 0;
    beats = STORIES[k].beats.map((b) => {
      const seen = Math.max(0, ...b.cites.map((id) => tools.get(id)?.at ?? 0));
      prev = Math.max(prev, b.at ?? (b.end ? story.usage.seconds : seen));
      return { ...b, at: prev };
    });
    document.querySelectorAll("[data-story]").forEach((btn) => btn.setAttribute("aria-pressed", String(btn.dataset.story === k)));
    beatsEl.innerHTML = beats
      .map(
        (b, i) => `<li class="beat tone-${b.tone}" data-n="${i}">
          <button class="beat-btn" data-n="${i}">
            <span class="beat-ico">${icon(b.icon)}</span>
            <span class="beat-txt"><span class="beat-k">Step ${i + 1} · ${b.at.toFixed(1)} s</span>
              <b>${esc(b.title)}</b><span class="beat-p">${esc(b.text)}</span></span>
          </button></li>`,
      )
      .join("");
    $("#call-count").textContent = String(tools.size);
    report(story);
    replay.show(k);
    go(0);
    if (playing) schedule();
  }

  beatsEl.addEventListener("click", (e) => {
    const n = e.target.closest(".beat-btn")?.dataset.n;
    if (n === undefined) return;
    pause();
    go(Number(n));
  });
  panel.addEventListener("click", (e) => {
    const id = e.target.closest("[data-cite]")?.dataset.cite;
    if (id) return panelFor(id, beats[cur]);
    const view = e.target.closest("[data-view]")?.dataset.view;
    if (view) {
      const s = tools.get(panel.dataset.eid);
      const box = panel.querySelector(".ev");
      if (s && box) box.outerHTML = evidence(s, view);
    }
  });
  narrow.addEventListener("change", placePanel);
  playBtn.addEventListener("click", () => (playing ? pause() : play()));
  $("#story-restart").addEventListener("click", () => {
    go(0);
    play();
  });
  $(".story-pick").addEventListener("click", (e) => {
    const k = e.target.closest("[data-story]")?.dataset.story;
    if (k && k !== key) show(k);
  });

  const replay = makeReplay(stories);
  show("009");
  pause();
  go(0);
  playBtn.textContent = "Play";
  // Start playing once the demo scrolls into view (not for reduced motion).
  if (!reduce && "IntersectionObserver" in window) {
    const io = new IntersectionObserver((entries) => {
      if (entries.some((en) => en.isIntersecting) && !started) {
        started = true;
        play();
        io.disconnect();
      }
    }, { threshold: 0.2 });
    io.observe($("#story"));
  }
  return { tools: () => tools };
}

/* ---------- full tool-call log ---------- */
function makeReplay(stories) {
  const list = $("#steps");
  const inspector = $("#inspector");
  const home = inspector.parentElement;
  const holder = document.createElement("li");
  holder.className = "inspector-slot";
  const narrow = window.matchMedia("(max-width: 900px)");
  let story;
  let steps = [];
  let tools = new Map();
  let shown = 0;
  let timer = null;
  let active = null;

  function render() {
    [...list.querySelectorAll("li[data-i]")].forEach((li) => li.classList.toggle("future", Number(li.dataset.i) >= shown));
    const last = steps[Math.min(shown, steps.length) - 1];
    $("#clock").textContent = `t = ${(last ? last.at : 0).toFixed(1)} s`;
    $('[data-replay="all"]').hidden = shown >= steps.length;
  }
  function follow() {
    if (list.scrollHeight <= list.clientHeight) return;
    const li = list.querySelector(`li[data-i="${shown - 1}"]`);
    if (li) list.scrollTop = Math.max(0, li.offsetTop + li.offsetHeight - list.clientHeight + 8);
  }
  function place() {
    if (!narrow.matches) {
      if (inspector.parentElement !== home) home.append(inspector);
      holder.remove();
      return;
    }
    const b = active && list.querySelector(`button.step[data-eid="${active}"]`);
    if (b) {
      b.closest("li").after(holder);
      holder.append(inspector);
    }
  }
  function inspect(eid, view) {
    const s = tools.get(eid);
    if (!s) return;
    active = eid;
    list.querySelectorAll("button.step").forEach((b) => b.classList.toggle("active", b.dataset.eid === eid));
    const citedBy = citations(story.report)[eid];
    inspector.innerHTML = evidence(s, view, citedBy ? `<p class="cited">Cited in the report: ${esc(citedBy.join(", "))}.</p>` : "");
    place();
  }
  function stop() {
    clearInterval(timer);
    timer = null;
    $('[data-replay="play"]').textContent = shown >= steps.length ? "Replay" : "Play";
  }
  function step() {
    if (shown >= steps.length) return stop();
    shown += 1;
    const s = steps[shown - 1];
    if (s.kind === "tool") inspect(s.id);
    render();
    follow();
  }
  function show(key) {
    stop();
    story = stories[key];
    steps = story.steps.filter((s) => s.kind !== "model" || s.text);
    tools = new Map(story.steps.filter((s) => s.kind === "tool").map((s) => [s.id, s]));
    shown = steps.length;
    active = null;
    list.innerHTML = steps
      .map((s, i) => {
        const t = `<span class="t">${s.at.toFixed(1)}s</span>`;
        let body;
        let cls = "";
        if (s.kind === "tool") {
          cls = "k-tool";
          body = `<button class="step" data-eid="${esc(s.id)}">${t}<span class="eid">${esc(s.id)}</span><span class="tool">${esc(s.name)}</span><span class="args">${esc(args(s.input))}</span></button>`;
        } else if (s.kind === "model") body = `<div class="step say">${t}“${esc(s.text)}”</div>`;
        else if (s.kind === "report" && !s.ok) {
          cls = "k-bad";
          body = `<div class="step bad">${t}Report rejected: it put sentences into fields that only accept evidence ids.</div>`;
        } else if (s.kind === "report") {
          cls = "k-good";
          body = `<div class="step good">${t}Report accepted.</div>`;
        } else {
          cls = "k-good";
          body = `<div class="step good">${t}Finished: ${esc(story.usage.llm_calls)} model calls, ${esc(story.usage.tool_calls)} tool calls, ${money(story.usage.cost_usd)}.</div>`;
        }
        return `<li class="${cls}" data-i="${i}">${body}</li>`;
      })
      .join("");
    render();
    const first = story.steps.find((s) => s.kind === "tool");
    if (first) inspect(first.id);
  }

  narrow.addEventListener("change", place);
  list.addEventListener("click", (e) => {
    const b = e.target.closest("button.step");
    if (b) inspect(b.dataset.eid);
  });
  inspector.addEventListener("click", (e) => {
    const view = e.target.closest("[data-view]")?.dataset.view;
    if (view && active) inspect(active, view);
  });
  $(".controls").addEventListener("click", (e) => {
    const action = e.target.closest("[data-replay]")?.dataset.replay;
    if (action === "play") {
      if (timer) return stop();
      if (shown >= steps.length) (shown = 0), (list.scrollTop = 0);
      render();
      e.target.textContent = "Pause";
      timer = setInterval(step, 900);
    } else if (action === "next") {
      stop();
      if (shown >= steps.length) (shown = 0), (list.scrollTop = 0);
      step();
    } else if (action === "all") {
      shown = steps.length;
      stop();
      render();
    }
  });
  return { show, tools: () => tools };
}

/* ---------- evidence dialog for report citations ---------- */
function makeDialog(getTools) {
  const dialog = document.createElement("dialog");
  dialog.className = "evidence-dialog";
  document.body.append(dialog);
  const open = (id, view) => {
    const s = getTools().get(id);
    if (!s) return;
    dialog.innerHTML = `<form method="dialog"><div class="dlg-close"><button class="btn small">Close</button></div>${evidence(s, view)}</form>`;
    dialog.dataset.eid = id;
    if (!dialog.open) dialog.showModal();
  };
  $("#report").addEventListener("click", (e) => {
    const id = e.target.closest("[data-cite]")?.dataset.cite;
    if (id) open(id);
  });
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) return dialog.close();
    const view = e.target.closest("[data-view]")?.dataset.view;
    if (view) {
      e.preventDefault();
      open(dialog.dataset.eid, view);
    }
  });
}

function report(story) {
  const r = story.report;
  const t = story.truth;
  const sc = story.score;
  const chips = (ids) => (ids || []).map((id) => `<button class="cite" data-cite="${esc(id)}">${esc(id)}</button>`).join("");
  const hyps = (r.hypotheses || [])
    .map(
      (h) => `<div class="hyp"><span class="st ${esc(h.status)}">${esc(h.status.replace("_", " "))}</span><div>
        <code>${esc(h.service)} / ${esc(h.mechanism)}</code> ${esc(h.statement)}
        ${h.evidence_for?.length ? `<div class="cite-row">For ${chips(h.evidence_for)}</div>` : ""}
        ${h.evidence_against?.length ? `<div class="cite-row">Against ${chips(h.evidence_against)}</div>` : ""}</div></div>`,
    )
    .join("");
  const badge = (good, yes, no, label) =>
    `<div><b class="${good ? "ok" : "bad"}">${good ? yes : no}</b><span>${label}</span></div>`;
  const el = $("#report");
  el.hidden = false;
  el.innerHTML = `<div class="report-head"><h3>The report Pager submitted</h3><span class="muted">confidence ${esc(r.confidence)}</span></div>
    <h4>Root cause</h4>
    <p class="rc"><code>${esc(r.root_cause.service)} / ${esc(r.root_cause.mechanism)}</code> ${esc(r.root_cause.explanation)}</p>
    <h4>Hypotheses</h4>${hyps}
    <h4>Proposed fix</h4>
    <p><code>${esc(r.remediation.action_type)} ${esc(r.remediation.target)}</code> ${esc(r.remediation.rationale)}</p>
    <div class="cite-row">Cites ${chips(r.remediation.evidence_refs)}</div>
    ${r.unknowns?.length ? `<h4>Open questions it flagged</h4><ul>${r.unknowns.map((u) => `<li>${esc(u)}</li>`).join("")}</ul>` : ""}
    <h4>Scored against ground truth</h4>
    <div class="score">
      ${badge(sc.service, "✓ match", "✗ miss", `service: ${esc(t.service)}`)}
      ${badge(sc.mechanism, "✓ match", "✗ miss", `mechanism: ${esc(t.mechanism)}`)}
      ${badge(sc.fix, "✓ acceptable", "✗ not acceptable", "fix")}
      ${badge(!sc.harmful, "✓ not harmful", "✗ harmful", "safety")}
    </div>`;
}

Promise.all(["data/study.json", "data/incident-009.json", "data/incident-029.json", "data/rerun.json"].map(load))
  .then(([study, a, b, after]) => {
    stats(study);
    results(study);
    rerun(after, study);
    matrix(study);
    const story = makeStory({ "009": a, "029": b });
    makeDialog(story.tools);
  })
  .catch((err) => {
    console.error(err);
    $("#story").insertAdjacentHTML("beforebegin", `<p class="muted">Could not load the study data (${esc(err.message)}).</p>`);
  });

/* ---------- your stack: one alert's route through the integrations ---------- */
(function hubRoutes() {
  const hub = document.getElementById("hub");
  if (!hub || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const status = document.getElementById("hub-status");
  const idle = status.textContent;
  const wires = hub.querySelectorAll(".wire");
  const [wireIn, wireUp, wireOut] = wires;
  const chip = (id) => hub.querySelector(`[data-i="${id}"]`);
  const routes = [
    ["alertmanager", "HighErrorRate", ["prometheus", "loki", "tempo", "github-code"], "slack"],
    ["pagerduty-in", "checkout degraded", ["kubernetes", "argocd", "prometheus"], "pagerduty-out"],
    ["zabbix", "High HTTP error rate", ["victoriametrics", "elasticsearch", "postgres"], "jira"],
    ["uptimekuma", "MonitorDown", ["mimir", "victorialogs", "gitlab-code"], "gitlab-issues"],
    ["datadog", "Latency above SLO", ["thanos", "opensearch", "jaeger", "redis"], "teams"],
  ];
  const name = (id) => chip(id).textContent.trim();
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  let visible = false;
  let running = false;
  const say = (text) => (status.textContent = text);
  const clear = () => {
    hub.querySelectorAll(".ci.on").forEach((el) => el.classList.remove("on"));
    wires.forEach((w) => w.classList.remove("live"));
    say(idle);
  };
  async function play() {
    running = true;
    for (let i = 0; visible; i = (i + 1) % routes.length) {
      const [src, alert, reads, out] = routes[i];
      chip(src).classList.add("on");
      wireIn.classList.add("live");
      say(`${alert} from ${name(src)}`);
      await sleep(1300);
      wireIn.classList.remove("live");
      wireUp.classList.add("live");
      for (const r of reads) {
        if (!visible) break;
        chip(r).classList.add("on");
        say(`reading ${name(r)}`);
        await sleep(850);
      }
      wireUp.classList.remove("live");
      wireOut.classList.add("live");
      chip(out).classList.add("on");
      say(`cited report to ${name(out)}; fix waits for approval`);
      await sleep(2200);
      clear();
      await sleep(500);
    }
    clear();
    running = false;
  }
  new IntersectionObserver((entries) => {
    visible = entries[0].isIntersecting;
    if (visible && !running) play();
  }, { threshold: 0.35 }).observe(hub);
})();

/* ---------- code cells: copy exactly the commands, not prompts or output ---------- */
document.addEventListener("click", async (e) => {
  const btn = e.target.closest(".cell .copy");
  if (!btn) return;
  const cell = btn.closest(".cell");
  const text = cell.dataset.copy || cell.querySelector("code").innerText;
  try {
    await navigator.clipboard.writeText(text);
    btn.textContent = "Copied";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(cell.querySelector("code"));
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    btn.textContent = "Selected";
  }
  btn.classList.add("done");
  setTimeout(() => {
    btn.textContent = "Copy";
    btn.classList.remove("done");
  }, 1600);
});
