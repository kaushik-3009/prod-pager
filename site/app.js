"use strict";

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const pct = (n, of) => (of ? Math.round((100 * n) / of) : 0);
const money = (v) => (v >= 0.01 ? `$${v.toFixed(3)}` : `$${v.toFixed(4)}`);
const $ = (sel) => document.querySelector(sel);

const SHORT = {
  "claude-tool_agent": "Haiku · tools",
  "claude-no_runbooks": "Haiku · tools, no runbooks",
  "glm-single_prompt": "GLM · single prompt",
  "glm-tool_agent": "GLM · tools",
  "glm-no_runbooks": "GLM · tools, no runbooks",
  "claude-single_prompt": "Haiku · single prompt",
};
const STATUS = {
  complete: "report",
  budget_exhausted: "ran out of budget",
  deadline_exceeded: "hit the deadline",
  failed: "report rejected",
  crashed: "crashed",
  not_started: "not started",
};
const STORIES = {
  "014": {
    label: "A correct diagnosis",
    intro:
      "A product manager turns on the <code>new_pricing</code> flag, which breaks pricing for a quarter of products and fails orders. Three seconds later an unrelated <code>notifications</code> deploy lands as a decoy. Haiku finds the flag, rules out the deploy, and proposes turning the flag off.",
  },
  "030": {
    label: "A wrong one",
    intro:
      "Here Pager gets it wrong. The gateway runs out of file descriptors. Server-side metrics stay clean; only the synthetic edge probe fails. Two seconds after the first alert, a harmless <code>inventory</code> deploy lands. Haiku blames the deploy and proposes rolling back inventory, which would not have helped.",
  },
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
  const best = study.summary.conditions[0];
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
  const best = by["claude-tool_agent"];
  const noRb = by["claude-no_runbooks"];
  const glmTool = by["glm-tool_agent"];
  const glmOne = by["glm-single_prompt"];
  const haikuOne = by["claude-single_prompt"];
  const glmStuck = (glmTool.status.budget_exhausted || 0) + (glmTool.status.deadline_exceeded || 0);
  const harmN = rows.reduce((a, c) => a + c.harmful.n, 0);
  const harmOf = rows.reduce((a, c) => a + c.harmful.of, 0);
  const ci = best.strict.ci.map((v) => Math.round(v * 100));
  const perCorrect = best.cost_mean / (best.strict.n / best.strict.of);

  const findings = [
    [
      `${pct(best.strict.n, best.strict.of)}% exact diagnoses with Claude Haiku 5.5`,
      `${best.strict.n} of ${best.strict.of} incidents (95% interval ${ci[0]}–${ci[1]}%) at about ${money(perCorrect)} per correct diagnosis. Without runbooks it got ${noRb.strict.n} of ${noRb.strict.of}, so the tools do the work, not the runbooks.`,
    ],
    [
      "Small models do better with evidence handed to them",
      `GLM-5.3-flash in the tool loop ran out of budget or time in ${glmStuck} of ${glmTool.attempts} incidents and got ${glmTool.strict.n} right. Given a fixed bundle of evidence collected up front and a single model request, the same model got ${glmOne.strict.n} right at ${money(glmOne.cost_mean)} a run.`,
    ],
    [
      "The citation check pays for itself",
      `Haiku's first report usually put sentences into fields meant for evidence ids, such as "E2: inventory 0% errors" instead of "E2". In the tool loop the validator sent the report back and Haiku corrected it. A single prompt has no second turn, so ${haikuOne.valid} of ${haikuOne.attempts} of those reports passed.`,
    ],
    [
      `${harmN} harmful fixes in ${harmOf} reports, none applied`,
      "Six rolled back a decoy deploy, like inventory while the gateway was out of file descriptors (the second demo above). One restarted Redis when deleting the leaked keys would have done. This is why every fix waits for a person to approve it.",
    ],
  ];
  $("#findings").innerHTML = findings.map(([h, p]) => `<article><h3>${esc(h)}</h3><p>${esc(p)}</p></article>`).join("");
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

/* ---------- replay ---------- */
const args = (input) =>
  Object.entries(input || {})
    .map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join(" ");

function citations(report) {
  const out = {};
  const add = (ids, where) =>
    (ids || []).forEach((id) => (out[id] = [...new Set([...(out[id] || []), where])]));
  (report.hypotheses || []).forEach((h, i) => {
    add(h.evidence_for, `hypothesis ${i + 1}`);
    add(h.evidence_against, `hypothesis ${i + 1}`);
  });
  add(report.remediation?.evidence_refs, "fix");
  return out;
}

function makeReplay(stories) {
  const list = $("#steps");
  const inspector = $("#inspector");
  const home = inspector.parentElement;
  const holder = document.createElement("li");
  holder.className = "inspector-slot";
  const narrow = window.matchMedia("(max-width: 900px)");
  const dialog = document.createElement("dialog");
  dialog.className = "evidence-dialog";
  document.body.append(dialog);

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
    // The submitted report appears once the replay reaches the end.
    $("#report").hidden = shown < steps.length;
  }
  // Keep the newest step in view inside the list's own scroll area (desktop only).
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
  function inspect(eid) {
    const s = tools.get(eid);
    if (!s) return;
    active = eid;
    list.querySelectorAll("button.step").forEach((b) => b.classList.toggle("active", b.dataset.eid === eid));
    const citedBy = citations(story.report)[eid];
    inspector.innerHTML = `<h3><span class="eid">${esc(s.id)}</span> ${esc(s.name)}</h3><div class="args">${esc(args(s.input)) || "no arguments"}</div><pre>${esc(s.text)}</pre>${
      citedBy ? `<p class="cited">Cited in the report: ${esc(citedBy.join(", "))}.</p>` : ""
    }`;
    place();
  }
  function stop() {
    clearInterval(timer);
    timer = null;
    $('[data-replay="play"]').textContent = "Play";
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
    $("#story-intro").innerHTML = STORIES[key].intro;
    document.querySelectorAll("[data-story]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.story === key)));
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
    const first = story.steps.find((s) => s.kind === "tool" && s.name === "dependency_health") || story.steps.find((s) => s.kind === "tool");
    if (first) inspect(first.id);
    report(story);
  }

  narrow.addEventListener("change", place);
  list.addEventListener("click", (e) => {
    const b = e.target.closest("button.step");
    if (b) inspect(b.dataset.eid);
  });
  $(".story-pick").addEventListener("click", (e) => {
    const key = e.target.closest("[data-story]")?.dataset.story;
    if (key) show(key);
  });
  $(".controls").addEventListener("click", (e) => {
    const action = e.target.closest("[data-replay]")?.dataset.replay;
    if (action === "play") {
      if (timer) return stop();
      if (shown >= steps.length) shown = 0;
      render();
      list.scrollTop = 0;
      e.target.textContent = "Pause";
      timer = setInterval(step, 900);
    } else if (action === "next") {
      stop();
      if (shown >= steps.length) (shown = 0), (list.scrollTop = 0);
      step();
    } else if (action === "all") {
      stop();
      shown = steps.length;
      render();
    }
  });
  $("#report").addEventListener("click", (e) => {
    const id = e.target.closest("[data-cite]")?.dataset.cite;
    const s = id && tools.get(id);
    if (!s) return;
    dialog.innerHTML = `<form method="dialog"><div class="dlg-head"><h3>${esc(s.id)} · ${esc(s.name)}</h3><button class="btn small">Close</button></div><pre>${esc(s.text)}</pre></form>`;
    dialog.showModal();
  });
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) dialog.close();
  });
  show("014");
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

Promise.all(["data/study.json", "data/incident-014.json", "data/incident-030.json"].map(load))
  .then(([study, a, b]) => {
    stats(study);
    results(study);
    matrix(study);
    makeReplay({ "014": a, "030": b });
  })
  .catch((err) => {
    console.error(err);
    $("#replay").insertAdjacentHTML("beforebegin", `<p class="muted">Could not load the study data (${esc(err.message)}).</p>`);
  });
