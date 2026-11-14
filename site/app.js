(() => {
  const list = document.getElementById('case-list');
  const view = document.getElementById('case-view');
  const demo = document.getElementById('incident-demo');
  const count = document.getElementById('case-count');
  if (!list || !view || !demo || !count) return;

  const make = (tag, className = '', text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const add = (parent, tag, className = '', text) => {
    const node = make(tag, className, text);
    parent.append(node);
    return node;
  };
  const safeTone = (tone) => ['mint', 'amber', 'red'].includes(tone) ? tone : 'amber';
  const displayedModel = (provider) => provider === 'Morph'
    ? 'GLM-5.3-flash · Morph'
    : provider === 'Darkbloom'
      ? 'GLM-5.3-flash · Darkbloom'
      : provider || 'Recorded provider';

  function renderCaseList(cases, selectedId) {
    list.replaceChildren();
    count.textContent = String(cases.length).padStart(2, '0');
    cases.forEach((item) => {
      const button = add(list, 'button', 'case-button');
      button.type = 'button';
      button.dataset.caseId = String(item.id);
      button.setAttribute('aria-pressed', String(item.id === selectedId));
      add(button, 'strong', '', item.name);
      const meta = add(button, 'small');
      add(meta, 'i', `mini-dot ${safeTone(item.tone)}`).setAttribute('aria-hidden', 'true');
      meta.append(document.createTextNode(`${displayedModel(item.provider)} · ${item.kind}`));
      button.addEventListener('click', () => selectCase(item, cases));
    });
  }

  function addMetric(parent, label, value, detail = '') {
    const cell = add(parent, 'div', 'metric');
    add(cell, 'span', 'metric-label', label);
    add(cell, 'strong', '', value);
    if (detail) add(cell, 'small', '', detail);
  }

  function renderCase(item, cases) {
    view.replaceChildren();
    const top = add(view, 'div', 'case-topline');
    add(top, 'span', 'case-kicker', `RECORDED M3 · ${String(item.fault || 'incident').replaceAll('-', ' ')}`);
    add(top, 'span', `status-chip ${safeTone(item.tone)}`, item.kind);
    add(view, 'h3', '', item.name);
    add(view, 'p', 'case-subtitle', `${displayedModel(item.provider)} · ${item.incidentStatus} · ${item.agentStatus} · recorded 2026-11-10`);

    const metrics = add(view, 'div', 'metrics-grid');
    addMetric(metrics, 'Page detection', item.detection, item.alert);
    addMetric(metrics, 'Investigation', item.agentStatus, item.investigation);
    addMetric(metrics, 'Model responses', item.calls, 'Recorded in M3 audit');
    addMetric(metrics, 'Parsed response usage', item.cost, 'Not a confirmed invoice');

    const report = add(view, 'section', 'report-block');
    add(report, 'div', 'report-label', item.agentStatus === 'crashed' || item.agentStatus === 'No agent run'
      ? 'RUN OUTCOME'
      : 'RECORDED INVESTIGATION FINDING');
    add(report, 'p', '', item.finding);

    if (Array.isArray(item.evidence) && item.evidence.length) {
      const timeline = add(view, 'section', 'timeline');
      add(timeline, 'h4', 'timeline-title', 'EVIDENCE TIMELINE');
      item.evidence.forEach((entry) => {
        const row = add(timeline, 'div', 'timeline-row');
        const time = add(row, 'time', '', entry.time);
        if (/^\d{2}:\d{2}/.test(entry.time || '')) time.dateTime = `2026-11-10T${entry.time}`;
        add(row, 'span', '', entry.label);
      });
    }

    if (Array.isArray(item.citations) && item.citations.length) {
      add(view, 'div', 'report-label', 'CITED TRANSCRIPT EVIDENCE');
      const citations = add(view, 'div', 'citations');
      item.citations.forEach((citation) => add(citations, 'span', 'citation', citation));
    }

    const interpretation = add(view, 'details', 'truth-details');
    add(interpretation, 'summary', '', 'Post-run comparison and limits');
    add(interpretation, 'p', '', item.truth);
    add(interpretation, 'p', '', item.limits);
    add(view, 'p', 'source-note', item.source);

    list.querySelectorAll('button').forEach((button) => {
      button.setAttribute('aria-pressed', String(button.dataset.caseId === String(item.id)));
    });
    view.setAttribute('aria-label', `${item.name}, recorded report`);
    demo.setAttribute('aria-busy', 'false');
  }

  function selectCase(item, cases) {
    renderCase(item, cases);
  }

  fetch('./data/incidents.json')
    .then((response) => {
      if (!response.ok) throw new Error('Incident records unavailable.');
      return response.json();
    })
    .then((data) => {
      if (!Array.isArray(data.cases) || data.cases.length === 0) throw new Error('No recorded cases.');
      const cases = data.cases;
      const initial = cases.find((item) => item.id === 'flag-morph') || cases[0];
      renderCaseList(cases, initial.id);
      renderCase(initial, cases);
      document.querySelectorAll('[data-open-case]').forEach((link) => {
        link.addEventListener('click', (event) => {
          const item = cases.find((entry) => entry.id === link.dataset.openCase);
          if (!item) return;
          event.preventDefault();
          selectCase(item, cases);
          history.replaceState(null, '', '#incidents');
          document.getElementById('incidents')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        });
      });
    })
    .catch(() => {
      list.replaceChildren(make('p', 'loading', 'Recorded cases could not be loaded. Open M3 report E11 from the source links below.'));
      view.replaceChildren(make('p', 'loading', 'The explorer reads only its bundled incident JSON. No live service or model is contacted.'));
      demo.setAttribute('aria-busy', 'false');
    });
})();

(() => {
  const root = document.getElementById('reference-results');
  if (!root) return;

  const make = (tag, className = '', text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const add = (parent, tag, className = '', text) => {
    const node = make(tag, className, text);
    parent.append(node);
    return node;
  };
  const statusLabel = (value) => String(value || 'in_progress').replaceAll('_', ' ');
  const formatMetric = (value) => {
    if (value === null || value === undefined) return '—';
    if (typeof value === 'object' && 'k' in value && 'n' in value) return `${value.k}/${value.n}`;
    return String(value);
  };
  const formatRatio = (value, denominator) => {
    if (value === null || value === undefined) return '—';
    if (typeof value === 'object' && 'k' in value && 'n' in value) return `${value.k}/${value.n}`;
    if (typeof value === 'number' && typeof denominator === 'number') return `${value}/${denominator}`;
    return String(value);
  };
  const formatCost = (value) => {
    if (value === null || value === undefined) return '—';
    const amount = typeof value === 'object' ? value.amount : value;
    if (amount === null || amount === undefined || !Number.isFinite(Number(amount))) return '—';
    return `US$${Number(amount).toFixed(8)}`;
  };

  function renderModels(container, models) {
    const populated = models.flatMap((model) => (model.strategies || []).map((strategy) => ({ model, strategy })));
    if (!populated.length) {
      const pending = add(container, 'div', 'reference-pending');
      add(pending, 'span', 'pending-mark', 'IN PROGRESS');
      add(pending, 'p', '', 'The campaign has no published model-result rows in this snapshot. Missing or unfinished outcomes are not zero scores.');
      return;
    }

    add(container, 'p', 'reference-table-note', 'Planned and observed coverage are separate. Valid-report, RCA and remediation rates use observed invocations when a count and denominator are supplied. Parsed usage is not a provider invoice.');
    const scroll = add(container, 'div', 'reference-table-scroll');
    const table = add(scroll, 'table', 'reference-table');
    add(table, 'caption', '', 'Reference comparison by model and strategy');
    const head = add(add(table, 'thead'), 'tr');
    ['Model / strategy', 'Observed / planned', 'Valid reports', 'Strict RCA', 'Field match', 'Remediation', 'Investigation outcomes', 'Parsed usage'].forEach((label) => add(head, 'th', '', label));
    const body = add(table, 'tbody');
    populated.forEach(({ model, strategy }) => {
      const row = add(body, 'tr');
      const label = add(row, 'th', 'reference-row-label');
      add(label, 'strong', '', model.label || model.id || 'Recorded model');
      add(label, 'small', '', `${strategy.label || strategy.id || 'Strategy'}${model.historical ? ' · historical' : ''}`);
      add(row, 'td', '', formatRatio(strategy.observed, strategy.planned));
      [strategy.validReports, strategy.strictRca, strategy.fieldRca, strategy.remediation].forEach((value) => {
        add(row, 'td', '', formatRatio(value, strategy.observed));
      });
      const outcomes = [
        [strategy.complete, 'complete'], [strategy.budgetExhausted, 'budget exhausted'],
        [strategy.deadlineExceeded, 'deadline'], [strategy.failed, 'failed'], [strategy.crashed, 'crashed'],
      ].filter(([count]) => Number(count) > 0).map(([count, name]) => `${count} ${name}`).join(' · ');
      add(row, 'td', 'reference-outcomes', outcomes || 'No terminal invocation recorded');
      const cost = add(row, 'td', 'reference-cost', formatCost(strategy.costMeasuredUsd));
      if (strategy.billingUncertain) add(cost, 'small', '', 'coverage uncertain');
    });
  }

  function renderDecision(container, review) {
    if (!review) return;
    const panel = add(container, 'section', 'reference-decision');
    add(panel, 'p', 'eyebrow', 'LIQUID SHADOW REVIEW · NOT A TRUTH SCORE');
    add(panel, 'h4', '', 'Report review coverage');
    const summary = add(panel, 'div', 'reference-decision-summary');
    const selected = formatMetric(review.selected);
    const reviewed = formatMetric(review.reviewed);
    add(summary, 'strong', '', `${reviewed} / ${selected}`);
    add(summary, 'span', '', 'reports reviewed');
    add(summary, 'span', 'reference-missing', `${formatMetric(review.missing)} missing`);
    add(panel, 'p', 'reference-decision-facts', `Supported: ${formatRatio(review.supported, review.reviewed)} · strict RCA: ${formatRatio(review.strictRca, review.reviewed)} · field RCA: ${formatRatio(review.fieldRca, review.reviewed)}`);
    if (review.note) add(panel, 'p', 'reference-decision-note', review.note);
    add(panel, 'p', 'reference-decision-limit', 'Decision support and diagnostic match are separate measures. The typed review does not replace offline ground-truth scoring or operator approval.');
  }

  function render(data) {
    root.replaceChildren();
    root.setAttribute('aria-busy', 'false');
    const status = add(root, 'div', `reference-state reference-state-${statusLabel(data.status).replaceAll(' ', '-')}`);
    add(status, 'span', 'reference-status-mark', statusLabel(data.status));
    const selection = data.selection || {};
    add(status, 'p', '', selection.newPhysicalCompleted !== undefined
      ? `${selection.newPhysicalCompleted}/${selection.newPhysicalPlanned} physical attempts recorded · ${selection.newDetected} detected · ${selection.strategies} MiMo strategies`
      : `${formatMetric(selection.newPhysicalPlanned ?? selection.faults)} physical attempts planned · ${formatMetric(selection.strategies)} MiMo strategies`);
    if (data.source?.gitSha) {
      const cleanText = data.source.clean === true ? 'clean' : data.source.clean === false ? 'dirty' : 'worktree state not recorded';
      add(status, 'p', 'reference-source', `Source ${String(data.source.gitSha).slice(0, 12)} · ${cleanText}`);
    }
    renderModels(root, Array.isArray(data.models) ? data.models : []);
    if (data.accounting) {
      const accounting = add(root, 'p', 'reference-table-note');
      const a = data.accounting;
      accounting.textContent = `New MiMo ledger: ${a.mimoMeasuredRequests} measured responses · ${formatCost(a.mimoMeasuredUsd)} reported usage. ${a.mimoUnknownRequests} unknown requests retain ${formatCost(a.mimoUnknownReservedUsd)} in reservations.`;
    }
    renderDecision(root, data.decision);
  }

  fetch('./data/reference.json')
    .then((response) => {
      if (!response.ok) throw new Error('Reference study data unavailable.');
      return response.json();
    })
    .then(render)
    .catch(() => {
      root.replaceChildren(make('p', 'reference-pending', 'The reference-study status file is unavailable. No result metrics are displayed; see the protocol and in-progress report.'));
      root.setAttribute('aria-busy', 'false');
    });
})();

(() => {
  const root = document.getElementById('decision-sample');
  if (!root) return;

  const make = (tag, className = '', text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const add = (parent, tag, className = '', text) => {
    const node = make(tag, className, text);
    parent.append(node);
    return node;
  };
  const percent = (value) => `${(Number(value) * 100).toFixed(1)}%`;
  const money = (value) => `US$${Number(value).toFixed(8)}`;

  function probability(parent, label, value, chosen) {
    const row = add(parent, 'div', `probability-row${chosen ? ' is-selected' : ''}`);
    const labels = add(row, 'div', 'probability-labels');
    add(labels, 'span', '', label);
    add(labels, 'strong', '', percent(value));
    const track = add(row, 'div', 'probability-track');
    track.setAttribute('role', 'img');
    track.setAttribute('aria-label', `${label}: ${percent(value)}`);
    const fill = add(track, 'span', 'probability-fill');
    fill.style.width = `${Math.max(0, Math.min(100, Number(value) * 100))}%`;
  }

  function render(data) {
    root.replaceChildren();
    root.setAttribute('aria-busy', 'false');
    const header = add(root, 'div', 'decision-record-heading');
    const title = add(header, 'div');
    add(title, 'p', 'eyebrow', `SAVED LIVE REVIEW · ${data.recordedAt}`);
    add(title, 'h3', '', data.label);
    add(header, 'span', 'record-badge', 'One recorded response');

    const columns = add(root, 'div', 'decision-record-grid');
    const report = add(columns, 'article', 'decision-report');
    add(report, 'p', 'report-label', 'INVESTIGATION REPORT');
    add(report, 'h4', '', `${data.report.rootCause.service} · ${data.report.rootCause.mechanism.replaceAll('_', ' ')}`);
    add(report, 'p', 'decision-report-summary', data.report.summary);
    const cause = add(report, 'div', 'cause-detail');
    add(cause, 'span', '', 'Reported explanation');
    add(cause, 'p', '', data.report.rootCause.explanation);

    const decision = add(columns, 'article', 'decision-result');
    add(decision, 'p', 'report-label', 'TYPED SECOND REVIEW');
    const result = add(decision, 'div', 'decision-verdict');
    add(result, 'span', 'verdict-mark', '✓');
    const verdictCopy = add(result, 'div');
    add(verdictCopy, 'h4', '', 'Supported');
    add(verdictCopy, 'p', '', `${data.decision.model} · ${data.decision.provider} · HTTP ${data.decision.httpStatus}`);
    const bars = add(decision, 'div', 'probability-list');
    probability(bars, 'Supported', data.decision.probabilities.supported, true);
    probability(bars, 'Needs more investigation', data.decision.probabilities.needs_more_investigation, false);
    const confidence = add(decision, 'div', 'confidence-line');
    add(confidence, 'span', '', 'Decision concentration');
    add(confidence, 'strong', '', percent(data.decision.confidence));
    add(decision, 'p', 'decision-limit', data.decision.confidenceNote);
    add(decision, 'p', 'decision-usage', `${data.decision.usage.input_tokens} input tokens · ${money(data.decision.usage.cost)} reported for this successful response.`);
    add(decision, 'p', 'decision-usage', 'Three compatibility calls retained US$0.00010968 combined usage; the first two adapter-validation responses failed.');

    const cautions = add(root, 'div', 'decision-caveats');
    add(cautions, 'strong', '', 'Review scope');
    add(cautions, 'p', '', 'Report and cited excerpts only: 6 of 6 cited IDs included; E5 was excerpted. The saved typed result returned “supported.”');
    add(cautions, 'p', '', 'Action approval remains in the separate operator workflow.');

    const lower = add(root, 'div', 'decision-detail-grid');
    const evidence = add(lower, 'section', 'decision-evidence');
    add(evidence, 'h4', '', `Evidence supplied · ${data.evidence.length} cited records`);
    data.evidence.forEach((item) => {
      const detail = add(evidence, 'details', 'decision-evidence-item');
      add(detail, 'summary', '', `${item.id} · ${item.tool}${item.excerpt ? ' · excerpted' : ''}`);
      const pre = add(detail, 'pre', '', item.text);
      pre.setAttribute('tabindex', '0');
    });
    const limits = add(lower, 'details', 'unknowns-disclosure');
    add(limits, 'summary', '', `Unresolved report questions · ${data.report.unknowns.length}`);
    const unknowns = add(limits, 'ul');
    data.report.unknowns.forEach((item) => add(unknowns, 'li', '', item));
    const provenance = add(lower, 'details', 'decision-provenance');
    add(provenance, 'summary', '', 'Source hashes and request scope');
    const facts = add(provenance, 'dl');
    [
      ['Saved source run', data.provenance.sourceRun],
      ['Report SHA-256', data.provenance.reportSha256],
      ['Transcript SHA-256', data.provenance.transcriptSha256],
      ['Request SHA-256', data.provenance.requestSha256],
      ['Provider order', data.provenance.providerOrder.join(', ')],
      ['Fallbacks', data.provenance.providerFallbacks ? 'Enabled' : 'Disabled'],
    ].forEach(([label, value]) => {
      add(facts, 'dt', '', label);
      add(facts, 'dd', '', value);
    });
  }

  fetch('./data/decision.json')
    .then((response) => {
      if (!response.ok) throw new Error('Saved review unavailable.');
      return response.json();
    })
    .then(render)
    .catch(() => {
      root.replaceChildren(make('p', 'loading', 'The saved decision record is unavailable. No model request was made. See Evidence E15 for its source record.'));
      root.setAttribute('aria-busy', 'false');
    });
})();

(() => {
  const select = document.getElementById('evaluation-cohort');
  const results = document.getElementById('evaluation-results');
  if (!select || !results) return;

  const make = (tag, className = '', text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const add = (parent, tag, className = '', text) => {
    const node = make(tag, className, text);
    parent.append(node);
    return node;
  };
  const money = (amount) => amount === null || amount === undefined ? 'Unknown' : `US$${Number(amount).toFixed(6)}`;
  const statusText = (value) => String(value).replaceAll('_', ' ');
  const statusSummary = (counts) => {
    if (!counts || typeof counts !== 'object') return '';
    return Object.entries(counts).map(([status, n]) => `${statusText(status)} · ${n}`).join(' / ');
  };
  const metric = (parent, label, value, detail) => {
    const cell = add(parent, 'div', 'evaluation-metric');
    add(cell, 'span', '', label);
    add(cell, 'strong', '', value);
    if (detail) add(cell, 'small', '', detail);
  };
  const scoreText = (value) => value && typeof value === 'object'
    ? `${value.k}/${value.n}`
    : value === null || value === undefined ? 'Not scored' : value ? 'Correct' : 'Incorrect';
  const scoreClass = (value) => value && typeof value === 'object'
    ? 'outcome-aggregate'
    : value === null || value === undefined ? 'outcome-unknown' : value ? 'outcome-yes' : 'outcome-no';

  function renderCohort(cohort) {
    results.replaceChildren();
    results.setAttribute('aria-busy', 'false');

    const summary = add(results, 'div', 'evaluation-summary');
    const recordedAttempts = cohort.completedPhysicalAttempts ?? cohort.physicalIncidents;
    metric(summary, 'Physical attempts recorded', cohort.plannedPhysicalIncidents
      ? `${recordedAttempts}/${cohort.plannedPhysicalIncidents}` : recordedAttempts,
    cohort.physicalLabel || 'one recorded physical incident');
    metric(summary, 'Strict RCA', cohort.strictRca ? `${cohort.strictRca.k}/${cohort.strictRca.n}` : 'See conditions', 'Completed, valid report; primary service and mechanism match');
    metric(summary, 'Remediation', cohort.remediation ? `${cohort.remediation.k}/${cohort.remediation.n}` : 'See conditions', 'Correct action on scored reports');
    const reportSummary = cohort.reportSummary || {};
    const reportN = reportSummary.denominator ?? cohort.conditionRecords ?? '—';
    const invalid = reportSummary.invalid ?? 0;
    const deadlines = reportSummary.deadlineExceeded ?? 0;
    const failures = [
      `${invalid} invalid/failed`,
      `${deadlines} deadlines`,
      reportSummary.crashed ? `${reportSummary.crashed} crashes` : '',
      reportSummary.budgetExhausted ? `${reportSummary.budgetExhausted} budget exhausted` : '',
    ].filter(Boolean).join(' · ');
    metric(summary, 'Valid reports / planned rows', `${reportSummary.valid ?? 0}/${reportN}`, failures);

    const meta = add(results, 'div', 'evaluation-meta');
    const detection = cohort.detectionSummary;
    const detectionText = detection
      ? `${detection.detectedPhysicalAttempts}/${detection.plannedPhysicalAttempts} planned attempts detected (${detection.actualInjectedPhysicalIncidents} injected)`
      : cohort.detection?.status === 'detected'
        ? `Alert detected after ${Number(cohort.detection.latencySeconds).toFixed(1)} s`
        : 'Alert not detected';
    add(meta, 'span', '', `${cohort.fault || 'Recorded cohort'} · ${detectionText}${cohort.status === 'aborted' ? ` · ABORTED (${cohort.abortReason || 'stopped'})` : ''}`);
    if (cohort.startedAt) add(meta, 'span', '', `Started ${new Date(cohort.startedAt).toISOString().replace('T', ' ').slice(0, 16)} UTC`);
    if (cohort.source?.gitSha) add(meta, 'span', 'source-sha', `Launch source ${cohort.source.gitSha.slice(0, 12)} · ${cohort.source.dirty ? 'dirty' : 'clean'}`);
    if (cohort.physicalStatusCounts) add(meta, 'span', '', `Physical statuses: ${statusSummary(cohort.physicalStatusCounts)}`);
    if (cohort.physicalResultStatusCounts) add(meta, 'span', '', `Result files: ${statusSummary(cohort.physicalResultStatusCounts)}`);
    if (cohort.statusSummary) add(meta, 'span', '', `Condition statuses: ${statusSummary(cohort.statusSummary)}`);
    if (cohort.plannedConditionRecords) add(meta, 'span', '', `${cohort.conditionRecords}/${cohort.plannedConditionRecords} scorecard rows · ${cohort.observedInvocations} observed invocations`);
    if (cohort.archiveUrl) {
      const archive = add(meta, 'a', 'evaluation-archive-link', 'Open archived evidence ↗');
      archive.href = cohort.archiveUrl;
    }

    const tableHeading = add(results, 'div', 'evaluation-table-heading');
    add(tableHeading, 'h3', '', cohort.conditionHeading || 'Paired condition records');
    add(tableHeading, 'p', '', cohort.conditionDescription || 'Conditions share physical incidents; do not count them as independent faults.');
    const wrap = add(results, 'div', 'evaluation-table-wrap');
    const table = add(wrap, 'table', 'evaluation-table');
    const thead = add(table, 'thead');
    const head = add(thead, 'tr');
    ['Condition', 'Agent status', 'Report coverage', 'Strict RCA', 'Remediation', 'Parsed response usage'].forEach((label) => add(head, 'th', '', label));
    const tbody = add(table, 'tbody');
    (cohort.conditions || []).forEach((condition) => {
      const row = add(tbody, 'tr');
      add(row, 'th', 'condition-name', condition.label || condition.id);
      add(row, 'td', 'agent-status', statusSummary(condition.statusCounts) || statusText(condition.status || 'unknown'));
      add(row, 'td', scoreClass(condition.reportValid), scoreText(condition.reportValid));
      add(row, 'td', scoreClass(condition.strictRca), scoreText(condition.strictRca));
      add(row, 'td', scoreClass(condition.remediationCorrect), scoreText(condition.remediationCorrect));
      const costCell = add(row, 'td', 'cost-cell', money(condition.parsedCostUsd));
      if (condition.billingUncertain) add(costCell, 'small', '', 'coverage uncertain');
    });

    const ledger = add(results, 'details', 'ledger-disclosure');
    add(ledger, 'summary', '', 'Request ledger and cost coverage');
    const request = cohort.requestLedger || {};
    if (request.measuredRequests === null || request.measuredRequests === undefined) {
      add(ledger, 'p', 'ledger-caveat', 'Request totals are incomplete. Per-condition parsed costs do not establish a billed total; absent and unrun records are not zero-cost observations.');
    } else {
      const ledgerGrid = add(ledger, 'div', 'ledger-grid');
      metric(ledgerGrid, 'Measured requests', request.measuredRequests, `${request.unknownRequests || 0} unknown outcomes`);
      metric(ledgerGrid, 'Parsed measured usage', money(request.parsedMeasuredUsd), 'Provider-reported parsed usage');
      metric(ledgerGrid, 'Unknown reservation', money(request.unknownReservationUsd), 'Retained reservation, not confirmed spend');
      if (request.reservedRequests > 0) metric(ledgerGrid, 'Open reservations', `${request.reservedRequests} · ${money(request.reservedUsd)}`, 'Not settled');
      if (request.boundExceededRequests > 0) metric(ledgerGrid, 'Price-bound cases', `${request.boundExceededRequests} · ${money(request.boundExceededChargeUsd)}`, `Known charge; local bound was ${money(request.boundExceededBoundUsd)}`);
      if (request.ledgerStates) add(ledger, 'p', 'ledger-caveat', `Ledger states: ${Object.entries(request.ledgerStates).map(([state, values]) => `${state} ${values.requests} · ${money(values.chargeUsd)}`).join(' / ')}`);
      add(ledger, 'p', 'ledger-caveat', 'Parsed response usage and reservations are not a provider invoice. Unknown request outcomes remain uncertain.');
    }
    if (request.priceBoundExceeded) add(ledger, 'p', 'run-abort-note', 'At least one request exceeded a local advertised-price assumption; shown usage is not the reservation.');
    if (cohort.abortReason) add(results, 'p', 'run-abort-note', `Campaign ended with status: ${cohort.abortReason}. Planned but unrun attempts and condition records remain in the denominators.`);
  }

  fetch('./data/evaluation.json')
    .then((response) => {
      if (!response.ok) throw new Error('Evaluation data unavailable.');
      return response.json();
    })
    .then((data) => {
      if (!Array.isArray(data.cohorts) || data.cohorts.length === 0) throw new Error('No recorded cohorts.');
      select.replaceChildren();
      data.cohorts.forEach((cohort) => {
        const option = make('option', '', cohort.label || cohort.id);
        option.value = cohort.id;
        select.append(option);
      });
      const initial = data.cohorts.find((cohort) => cohort.id === 'funding-stop-p2') || data.cohorts[0];
      select.value = initial.id;
      select.addEventListener('change', () => {
        const selected = data.cohorts.find((cohort) => cohort.id === select.value);
        if (selected) renderCohort(selected);
      });
      renderCohort(initial);
    })
    .catch(() => {
      results.replaceChildren(make('p', 'loading', 'Recorded evaluation data is unavailable. Open the linked report and evidence archive instead.'));
      results.setAttribute('aria-busy', 'false');
    });
})();
