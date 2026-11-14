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
    add(decision, 'p', 'decision-usage', 'Three compatibility calls retained US$0.00010968 combined reported usage; two earlier adapter-validation responses failed. This is not a benchmark or invoice total.');

    const cautions = add(root, 'div', 'decision-caveats');
    add(cautions, 'strong', '', 'What this record establishes');
    add(cautions, 'p', '', 'The saved typed response returned “supported” for this submitted report. That choice does not establish correctness, probability calibration or safe remediation. The reviewer marked the selected evidence partial; all 6 cited IDs were included, none were omitted, and evidence E5 was excerpted.');
    add(cautions, 'p', '', 'This output is advisory. It does not alter the investigation report, authorize the proposed rollback or cross the separate operator approval boundary.');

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

  function renderFormal(formal) {
    const panel = document.getElementById('formal-evaluation');
    if (!panel || !formal || formal.status !== 'results_available') return;
    const eyebrow = panel.querySelector('.eyebrow');
    const heading = panel.querySelector('h3');
    const detail = panel.querySelector('p:last-child');
    const count = panel.querySelector('.formal-count strong');
    const countLabel = panel.querySelector('.formal-count span');
    if (eyebrow) eyebrow.textContent = 'FORMAL COHORT · SCORED';
    if (heading) heading.textContent = `${formal.plannedPhysicalIncidents} physical attempts planned · results available`;
    if (detail) detail.textContent = `${formal.physicalIncidentsCompleted} injected physical incidents and ${formal.conditionRecordsCompleted} condition records appear in the completed campaign. Six conditions are paired observations, not independent faults.`;
    if (count) count.textContent = String(formal.physicalIncidentsCompleted);
    if (countLabel) countLabel.textContent = 'injected cases scored';
  }

  function renderCohort(cohort) {
    results.replaceChildren();
    results.setAttribute('aria-busy', 'false');

    const summary = add(results, 'div', 'evaluation-summary');
    const recordedAttempts = cohort.completedPhysicalAttempts ?? cohort.physicalIncidents;
    metric(summary, 'Physical attempts recorded', cohort.plannedPhysicalIncidents
      ? `${recordedAttempts}/${cohort.plannedPhysicalIncidents}` : recordedAttempts,
    cohort.physicalLabel || 'one recorded physical incident');
    metric(summary, 'Strict RCA', cohort.strictRca ? `${cohort.strictRca.k}/${cohort.strictRca.n}` : 'See conditions', 'Primary service and mechanism match');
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
    metric(summary, 'Valid cited reports', `${reportSummary.valid ?? 0}/${reportN}`, failures);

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
    ['Condition', 'Agent status', 'Valid report', 'Strict RCA', 'Remediation', 'Parsed response usage'].forEach((label) => add(head, 'th', '', label));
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
      renderFormal(data.formalEvaluation);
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
