"use strict";

const app = document.querySelector("#app");
const list = document.querySelector("#incident-list");
const detail = document.querySelector("#detail");
const search = document.querySelector("#search");
let cases = [];
let decision;
let selected = "notifications-review";
let filter = "all";
let tab = "investigation";
let citation = null;
let replayStep = 0;
let timer = null;

const escapeHTML = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (char) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        char
      ],
  );
const hasReport = (item) =>
  item.id === "notifications-review" ||
  !["No agent run", "crashed"].includes(item.agentStatus);
const current = () => cases.find((item) => item.id === selected);
const stopReplay = () => {
  if (timer) clearInterval(timer);
  timer = null;
};

function renderList() {
  const query = search.value.trim().toLowerCase();
  const shown = cases.filter(
    (item) =>
      (filter === "all" || (filter === "report") === hasReport(item)) &&
      `${item.name} ${item.alert} ${item.provider}`
        .toLowerCase()
        .includes(query),
  );
  document.querySelector("#incident-count").textContent = cases.length;
  list.innerHTML = shown.length
    ? shown
        .map(
          (item) =>
            `<button class="incident-item ${item.id === selected ? "selected" : ""}" data-incident="${escapeHTML(item.id)}" aria-pressed="${item.id === selected}"><span class="item-top"><span>${escapeHTML((item.alert.includes("/") ? item.alert.split("/").pop().trim() : "INCIDENT").toUpperCase())}</span><span>${item.id === "notifications-review" ? "NOV 14" : "NOV 10"}</span></span><span class="item-title">${escapeHTML(item.name)}</span><span class="item-bottom"><span>${escapeHTML(item.alert)}</span><span class="item-status ${hasReport(item) ? "" : "missing"}">${hasReport(item) ? "Report" : "No report"}</span></span></button>`,
        )
        .join("")
    : '<div class="empty">No incidents match your search or filter.</div>';
}

function evidenceInspector(item) {
  if (!citation)
    return '<div class="inspector">Select a citation to inspect its source.</div>';
  if (item.id !== "notifications-review")
    return `<div class="inspector"><strong>${escapeHTML(citation)} · transcript citation</strong><p>Original tool output is unavailable for this citation.</p></div>`;
  const entry = decision.evidence.find((e) => e.id === citation);
  return entry
    ? `<div class="inspector"><strong>${escapeHTML(entry.id)} · ${escapeHTML(entry.tool)}</strong>${entry.excerpt ? "<p>Excerpt from recorded output</p>" : ""}<pre>${escapeHTML(entry.text)}</pre></div>`
    : "";
}
function evidenceCard(item) {
  return `<div class="side-card"><h3>Evidence citations <span class="card-arrow"></span></h3>${item.citations.length ? `<div class="citation-list">${item.citations.map((id) => `<button class="citation ${citation === id ? "active" : ""}" data-citation="${escapeHTML(id)}" aria-pressed="${citation === id}">${escapeHTML(id)}</button>`).join("")}</div>${evidenceInspector(item)}` : '<p class="body-copy">No report citations were recorded for this incident.</p>'}</div>`;
}
function facts(item) {
  return `<div class="side-card"><h3>Incident details</h3><div class="fact"><span>Alert</span><strong>${escapeHTML(item.alert)}</strong></div><div class="fact"><span>Detection</span><strong>${escapeHTML(item.detection)}</strong></div><div class="fact"><span>Investigation</span><strong>${escapeHTML(item.investigation)}</strong></div><div class="fact"><span>Agent status</span><strong>${escapeHTML(item.agentStatus.replaceAll("_", " "))}</strong></div></div>`;
}
function investigation(item) {
  const steps = item.evidence;
  return `<div class="content-grid"><div><div class="summary-box"><div class="summary-tag">PAGER &nbsp; / &nbsp; INVESTIGATION</div><h3>${hasReport(item) ? "Investigation summary" : "No report available"}</h3><p>${escapeHTML(item.finding)}</p></div><div class="timeline-heading"><div class="panel-label">${item.id === "notifications-review" ? "EVIDENCE SEQUENCE" : "EVIDENCE TIMELINE"}</div><div class="replay-controls"><button class="small-button" data-action="reset" aria-label="Reset replay">Reset</button><button class="small-button" data-action="play">${timer ? "Pause" : "Play replay"}</button><button class="small-button" data-action="next" ${replayStep >= steps.length ? "disabled" : ""}>Next</button></div></div><div class="timeline">${steps.map((step, index) => `<div class="timeline-item ${index >= replayStep ? "muted" : ""}"><time>${escapeHTML(step.time)}</time>${escapeHTML(step.label)}</div>`).join("")}</div><p class="body-copy">${replayStep} of ${steps.length} events shown.</p></div><div class="side-column">${facts(item)}${evidenceCard(item)}</div></div>`;
}
function report(item) {
  if (!hasReport(item))
    return `<div class="notice"><strong>No investigation report was produced.</strong><br>${escapeHTML(item.finding)}</div><div class="export-row"><button class="small-button" data-export="json">Export record as JSON</button><button class="small-button" data-export="md">Export record as Markdown</button></div>`;
  const extra =
    item.id === "notifications-review"
      ? `<div class="report-block"><div class="panel-label">UNRESOLVED QUESTIONS</div><ul>${decision.report.unknowns.map((s) => `<li>${escapeHTML(s)}</li>`).join("")}</ul></div>`
      : item.id === "flag-morph"
        ? `<div class="report-block"><div class="panel-label">UNRESOLVED QUESTION</div><p>Metric time-series step-change was unavailable, so flag causality remained a hypothesis.</p></div>`
        : item.id === "cert-morph"
          ? `<div class="report-block"><div class="panel-label">UNRESOLVED QUESTIONS</div><p>The certificate owner and exact expiry time were not visible.</p></div>`
          : "";
  return `<div class="content-grid"><div><div class="report-block"><div class="panel-label">INVESTIGATION REPORT</div><h3 class="content-title">Finding</h3><p>${escapeHTML(item.finding)}</p></div>${extra}<div class="export-row"><button class="small-button" data-export="md">Export Markdown</button><button class="small-button" data-export="json">Export JSON</button></div></div><div class="side-column">${facts(item)}${evidenceCard(item)}</div></div>`;
}
function decisionTab(item) {
  if (item.id !== "notifications-review")
    return `<div class="notice"><strong>No decision review for this incident.</strong><br>Explore the saved advisory review for the notifications investigation.</div><div class="export-row"><button class="small-button" data-incident="notifications-review">Open notifications review</button></div>`;
  return `<div class="content-grid"><div><div class="summary-box"><div class="summary-tag">ADVISORY REVIEW</div><h3>Supported</h3><p>Liquid D1 assessed the supplied investigation and its evidence as supported.</p></div><details class="decision-details"><summary>View model output</summary><p>Model: ${escapeHTML(decision.decision.model)}<br>Supported: ${escapeHTML(decision.decision.probabilities.supported)}<br>Needs more investigation: ${escapeHTML(decision.decision.probabilities.needs_more_investigation)}<br>Decision concentration: ${escapeHTML(decision.decision.confidence)}</p></details></div><div class="side-column">${evidenceCard(item)}</div></div>`;
}
function renderDetail() {
  const active = detail.contains(document.activeElement)
    ? document.activeElement
    : null;
  const focusKey =
    active && ["tab", "citation", "action"].find((key) => active.dataset[key]);
  const focusValue = focusKey && active.dataset[focusKey];
  const item = current();
  if (!item) return;
  detail.innerHTML = `<div class="detail-head"><div class="breadcrumb">Incidents <span>/</span> Investigation</div><div class="detail-title-row"><div><h2>${escapeHTML(item.name)}</h2><p class="detail-subtitle">${escapeHTML(item.alert)} &nbsp;·&nbsp; ${escapeHTML(item.started)}</p></div>${item.incidentStatus === "Recorded" ? "" : `<span class="badge">${escapeHTML(item.incidentStatus.toUpperCase())}</span>`}</div><div class="tabs" role="tablist" aria-label="Incident views"><button class="tab ${tab === "investigation" ? "active" : ""}" role="tab" aria-selected="${tab === "investigation"}" data-tab="investigation">Investigation</button><button class="tab ${tab === "report" ? "active" : ""}" role="tab" aria-selected="${tab === "report"}" data-tab="report">Report</button><button class="tab ${tab === "decision" ? "active" : ""}" role="tab" aria-selected="${tab === "decision"}" data-tab="decision">Decision check</button></div></div><div class="detail-content">${tab === "investigation" ? investigation(item) : tab === "report" ? report(item) : decisionTab(item)}</div>`;
  if (focusKey)
    [...detail.querySelectorAll("button")]
      .find(
        (button) => button.dataset[focusKey] === focusValue && !button.disabled,
      )
      ?.focus();
}
function selectIncident(id) {
  stopReplay();
  selected = id;
  tab = "investigation";
  citation = null;
  replayStep = 0;
  renderList();
  renderDetail();
}
function download(format) {
  const item = current();
  const reviewed = item.id === "notifications-review";
  const questions = reviewed ? decision.report.unknowns : [];
  const record = {
    schemaVersion: "0.2.0",
    id: reviewed ? decision.id : item.id,
    title: item.name,
    status: item.agentStatus,
    summary: item.finding,
    report: reviewed
      ? {
          ...decision.report,
          status: item.agentStatus,
          evidenceRefs: item.citations,
        }
      : hasReport(item)
        ? {
            summary: item.finding,
            status: item.agentStatus,
            evidenceRefs: item.citations,
          }
        : null,
    timeline: item.evidence,
    evidence: reviewed ? decision.evidence : [],
    ...(reviewed ? { decision: decision.decision } : {}),
  };
  const markdown =
    [
      `# ${item.name}`,
      "## Finding",
      item.finding,
      "## Evidence",
      item.evidence
        .map((event) => `- ${event.time}: ${event.label}`)
        .join("\n"),
      ...(questions.length
        ? [
            "## Open questions",
            questions.map((question) => `- ${question}`).join("\n"),
          ]
        : []),
    ].join("\n\n") + "\n";
  const content =
    format === "json" ? JSON.stringify(record, null, 2) : markdown;
  const url = URL.createObjectURL(
    new Blob([content], {
      type: format === "json" ? "application/json" : "text/markdown",
    }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = `pager-${item.id}.${format}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
app.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.filter) {
    filter = button.dataset.filter;
    document.querySelectorAll(".filter").forEach((b) => {
      b.classList.toggle("active", b === button);
      b.setAttribute("aria-pressed", String(b === button));
    });
    renderList();
  }
  if (button.dataset.incident) selectIncident(button.dataset.incident);
  if (button.dataset.tab) {
    stopReplay();
    tab = button.dataset.tab;
    citation = null;
    renderDetail();
  }
  if (button.dataset.citation) {
    citation = button.dataset.citation;
    renderDetail();
  }
  if (button.dataset.export) download(button.dataset.export);
  if (button.dataset.action === "reset") {
    stopReplay();
    replayStep = 0;
    renderDetail();
  }
  if (button.dataset.action === "next") {
    stopReplay();
    replayStep = Math.min(replayStep + 1, current().evidence.length);
    renderDetail();
  }
  if (button.dataset.action === "play") {
    if (timer) {
      stopReplay();
      renderDetail();
    } else {
      if (replayStep >= current().evidence.length) replayStep = 0;
      replayStep++;
      timer = setInterval(() => {
        if (replayStep >= current().evidence.length) stopReplay();
        else replayStep++;
        renderDetail();
      }, 1200);
      renderDetail();
    }
  }
});
search.addEventListener("input", renderList);
document.addEventListener("keydown", (event) => {
  if (
    event.key === "/" &&
    !/INPUT|TEXTAREA/.test(document.activeElement.tagName)
  ) {
    event.preventDefault();
    search.focus();
  }
  if (
    event.target.matches("[role=tab]") &&
    ["ArrowLeft", "ArrowRight"].includes(event.key)
  ) {
    event.preventDefault();
    const tabs = [...document.querySelectorAll("[role=tab]")];
    const next =
      (tabs.indexOf(event.target) +
        (event.key === "ArrowRight" ? 1 : -1) +
        tabs.length) %
      tabs.length;
    tabs[next].click();
    document.querySelectorAll("[role=tab]")[next].focus();
  }
});
Promise.all([
  window.PAGER_BUNDLE?.incidents
    ? Promise.resolve(window.PAGER_BUNDLE.incidents)
    : fetch("data/incidents.json").then((r) => {
        if (!r.ok) throw Error("incidents");
        return r.json();
      }),
  window.PAGER_BUNDLE?.decision
    ? Promise.resolve(window.PAGER_BUNDLE.decision)
    : fetch("data/decision.json").then((r) => {
        if (!r.ok) throw Error("decision");
        return r.json();
      }),
])
  .then(([data, saved]) => {
    decision = saved;
    const review = {
      id: "notifications-review",
      name: "Notifications timeout regression",
      provider: "Saved review",
      alert: "Notifications / 502 errors",
      incidentStatus: "Recorded",
      agentStatus: "report recorded",
      started: "2026-11-11",
      detection: "Not provided",
      investigation: "Recorded report",
      finding: saved.report.summary,
      limits: saved.limitations.join(" "),
      calls: "Saved decision review",
      cost: `$${saved.decision.usage.cost} recorded decision cost`,
      costNote: "Decision review cost.",
      source: `${saved.provenance.sourceRun}; evidence excerpts from the saved decision record.`,
      citations: saved.provenance.includedCitedIds,
      evidence: saved.evidence.map((e) => ({
        time: e.id,
        label: `${e.tool} · ${e.excerpt ? "recorded excerpt" : "recorded output"}`,
      })),
    };
    cases = [review, ...data.cases];
    renderList();
    renderDetail();
  })
  .catch(() => {
    detail.innerHTML =
      '<div class="empty">Could not load incident data. Reload the workspace to try again.</div>';
  });
