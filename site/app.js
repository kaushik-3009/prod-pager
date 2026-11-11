(() => {
  const list = document.getElementById('case-list');
  const view = document.getElementById('case-view');
  const demo = document.getElementById('incident-demo');
  const count = document.getElementById('case-count');

  function node(tag, className, value) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (value !== undefined) el.textContent = value;
    return el;
  }

  function add(parent, tag, className, value) {
    const el = node(tag, className, value);
    parent.append(el);
    return el;
  }

  function renderList(cases) {
    list.replaceChildren();
    count.textContent = String(cases.length).padStart(2, '0');
    cases.forEach((item, index) => {
      const button = add(list, 'button', 'case-button');
      button.type = 'button';
      button.setAttribute('aria-pressed', index === 0 ? 'true' : 'false');
      button.dataset.caseId = item.id;
      add(button, 'strong', '', item.name);
      const meta = add(button, 'small');
      add(meta, 'i', `mini-dot ${item.tone}`);
      meta.lastChild.setAttribute('aria-hidden', 'true');
      meta.append(document.createTextNode(`${item.provider} · ${item.kind}`));
      button.addEventListener('click', () => {
        list.querySelectorAll('button').forEach((entry) => entry.setAttribute('aria-pressed', String(entry === button)));
        renderCase(item);
      });
    });
  }

  function metric(parent, label, value, detail) {
    const cell = add(parent, 'div', 'metric');
    add(cell, 'span', 'metric-label', label);
    add(cell, 'strong', '', value);
    if (detail) add(cell, 'small', '', detail);
  }

  function renderCase(item) {
    view.replaceChildren();
    const top = add(view, 'div', 'case-topline');
    add(top, 'span', 'case-kicker', `${item.provider.toUpperCase()} / ${item.fault.toUpperCase()}`);
    add(top, 'span', `status-chip ${item.tone}`, item.kind.toUpperCase());
    add(view, 'h3', '', item.name);
    add(view, 'p', 'case-subtitle', `${item.incidentStatus.toUpperCase()} · ${item.agentStatus} · recorded 2026-11-10`);

    const metrics = add(view, 'div', 'metrics-grid');
    metric(metrics, 'Page detected', item.detection, item.alert);
    metric(metrics, 'Agent status', item.agentStatus, item.investigation === 'No report' || item.investigation === 'Not started' ? item.investigation : `Investigation ${item.investigation}`);
    metric(metrics, 'Parsed response cost', item.cost, item.costNote);
    metric(metrics, 'Provider calls', item.calls, 'Recorded in the M3 audit');

    const finding = add(view, 'section', 'report-block');
    add(finding, 'div', 'report-label', item.agentStatus === 'crashed' || item.agentStatus === 'No agent run' ? 'RUN OUTCOME' : 'INVESTIGATION FINDING');
    add(finding, 'p', '', item.finding);

    const timeline = add(view, 'section', 'timeline');
    add(timeline, 'h4', 'timeline-title', 'EVIDENCE TIMELINE');
    item.evidence.forEach((entry) => {
      const row = add(timeline, 'div', 'timeline-row');
      const time = add(row, 'time', '', entry.time);
      if (/^\d{2}:\d{2}/.test(entry.time)) time.dateTime = `2026-11-10T${entry.time}`;
      add(row, 'span', '', entry.label);
    });

    if (item.citations.length) {
      const citeLabel = add(view, 'div', 'report-label', 'REPORT CITATIONS · TRANSCRIPT EVIDENCE IDS');
      citeLabel.style.marginTop = '0';
      const citations = add(view, 'div', 'citations');
      item.citations.forEach((citation) => add(citations, 'span', 'citation', citation));
    }

    const truth = add(view, 'details', 'truth-details');
    add(truth, 'summary', '', 'Post-run benchmark comparison');
    add(truth, 'p', '', item.truth);
    const limits = add(view, 'div', 'limit-note');
    add(limits, 'span', '', '↳');
    add(limits, 'span', '', item.limits);
    add(view, 'p', 'source-note', item.source);
  }

  fetch('./data/incidents.json')
    .then((response) => {
      if (!response.ok) throw new Error('Incident data could not be loaded.');
      return response.json();
    })
    .then((data) => {
      if (!Array.isArray(data.cases) || data.cases.length === 0) throw new Error('No recorded incidents are available.');
      renderList(data.cases);
      renderCase(data.cases[0]);
      demo.setAttribute('aria-busy', 'false');
    })
    .catch(() => {
      list.replaceChildren();
      view.replaceChildren();
      add(list, 'p', 'loading', 'Recorded cases could not be loaded. Use the evidence links below to inspect the source records.');
      add(view, 'p', 'loading', 'The interactive incident explorer requires the site to be served over HTTP(S), as it loads its local evidence JSON. No remote service is contacted.');
      demo.setAttribute('aria-busy', 'false');
    });
})();

(() => {
  const select = document.getElementById('evaluation-cohort');
  const results = document.getElementById('evaluation-results');
  if (!select || !results) return;

  function element(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (value !== undefined && value !== null) node.textContent = String(value);
    return node;
  }

  function append(parent, tag, className, value) {
    const node = element(tag, className, value);
    parent.append(node);
    return node;
  }

  function money(amount) {
    return amount === null || amount === undefined ? 'Unknown' : `$${Number(amount).toFixed(6)}`;
  }

  function metric(parent, label, value, detail) {
    const item = append(parent, 'div', 'evaluation-metric');
    append(item, 'span', '', label);
    append(item, 'strong', '', value);
    append(item, 'small', '', detail);
  }

  function outcomeClass(value) {
    if (value && typeof value === 'object') return 'outcome-aggregate';
    return value === null || value === undefined ? 'outcome-unknown' : value ? 'outcome-yes' : 'outcome-no';
  }

  function outcomeText(value, yes, no) {
    if (value && typeof value === 'object') return `${value.k}/${value.n}`;
    if (value === null || value === undefined) return 'Not scored';
    return value ? yes : no;
  }

  function statusSummary(counts) {
    if (!counts || typeof counts !== 'object') return null;
    return Object.entries(counts).map(([status, count]) => `${status.replaceAll('_', ' ')} × ${count}`).join(' · ');
  }

  function renderFormal(formal) {
    const panel = document.getElementById('formal-evaluation');
    if (!panel || !formal) return;
    if (formal.status === 'results_available') {
      const eyebrow = panel.querySelector('.eyebrow');
      const heading = panel.querySelector('h3');
      const detail = panel.querySelector('p:last-child');
      const count = panel.querySelector('.formal-count strong');
      const countLabel = panel.querySelector('.formal-count span');
      if (eyebrow) eyebrow.textContent = 'FORMAL COHORT · SCORED';
      if (heading) heading.textContent = `${formal.plannedPhysicalIncidents} planned physical attempts · results available`;
      if (detail) detail.textContent = `${formal.physicalIncidentsCompleted} injected physical incidents and ${formal.conditionRecordsCompleted} persisted condition records are in the selected campaign data. The six conditions are paired observations; they are not independent faults. Review per-condition outcomes above.`;
      if (count) count.textContent = String(formal.physicalIncidentsCompleted);
      if (countLabel) countLabel.textContent = 'injected cases scored';
    }
  }

  function render(cohort, provenance = {}) {
    results.replaceChildren();
    results.setAttribute('aria-busy', 'false');

    const summary = append(results, 'div', 'evaluation-summary');
    const recordedAttempts = cohort.completedPhysicalAttempts ?? cohort.physicalIncidents;
    metric(summary, 'Physical attempts recorded', cohort.plannedPhysicalIncidents ? `${recordedAttempts}/${cohort.plannedPhysicalIncidents}` : recordedAttempts, cohort.physicalLabel || 'one injected case in this cohort');
    metric(summary, 'Strict RCA', cohort.strictRca ? `${cohort.strictRca.k}/${cohort.strictRca.n}` : 'See conditions', cohort.strictRca ? 'correct service and fault mechanism' : 'no pooled score across conditions');
    metric(summary, 'Remediation', cohort.remediation ? `${cohort.remediation.k}/${cohort.remediation.n}` : 'See conditions', cohort.remediation ? 'correct prescribed action' : 'no pooled score across conditions');
    const reportDenominator = cohort.reportSummary.denominator || cohort.conditionRecords;
    const reportDetails = `${cohort.reportSummary.invalid} failed/invalid · ${cohort.reportSummary.deadlineExceeded} deadline${cohort.reportSummary.crashed ? ` · ${cohort.reportSummary.crashed} crashed` : ''}${cohort.reportSummary.budgetExhausted ? ` · ${cohort.reportSummary.budgetExhausted} budget exhausted` : ''}`;
    metric(summary, 'Valid cited reports', `${cohort.reportSummary.valid}/${reportDenominator}`, reportDetails);

    const meta = append(results, 'div', 'evaluation-meta');
    let detection;
    if (cohort.detectionSummary) {
      const stats = cohort.detectionSummary.latencySeconds;
      detection = `${cohort.detectionSummary.detectedPhysicalAttempts}/${cohort.detectionSummary.plannedPhysicalAttempts} planned attempts detected (${cohort.detectionSummary.actualInjectedPhysicalIncidents} injected)`;
      if (stats.n) detection += ` · detection latency median ${stats.median}s, p90 ${stats.p90}s (n=${stats.n})`;
    } else {
      detection = cohort.detection.status === 'detected'
        ? `Alert detected after ${cohort.detection.latencySeconds.toFixed(1)} s`
        : 'Alert not detected';
    }
    append(meta, 'span', '', `${cohort.fault} · ${detection}${cohort.status === 'aborted' ? ` · ABORTED${cohort.abortReason ? ` (${cohort.abortReason})` : ''}` : ''}`);
    append(meta, 'span', '', `Started ${new Date(cohort.startedAt).toISOString().replace('T', ' ').slice(0, 16)} UTC`);
    append(meta, 'span', 'source-sha', `Source ${cohort.source.gitSha.slice(0, 12)} · ${cohort.source.dirty ? 'working tree dirty' : 'clean'}`);
    if (cohort.physicalStatusCounts) append(meta, 'span', '', `Physical scorecard statuses: ${statusSummary(cohort.physicalStatusCounts)}`);
    if (cohort.physicalResultStatusCounts) append(meta, 'span', '', `Recorded physical results: ${statusSummary(cohort.physicalResultStatusCounts)}`);
    if (cohort.statusSummary) append(meta, 'span', '', `Condition statuses: ${statusSummary(cohort.statusSummary)}`);
    if (cohort.plannedConditionRecords) append(meta, 'span', '', `Scorecard rows ${cohort.conditionRecords}/${cohort.plannedConditionRecords} · observed invocations ${cohort.observedInvocations}`);
    const proposedArchiveHref = cohort.archiveUrl || (provenance.archive ? `./${provenance.archive}` : null);
    let archiveHref = null;
    if (proposedArchiveHref) {
      try {
        const parsedArchive = new URL(proposedArchiveHref, window.location.href);
        if (parsedArchive.protocol === 'https:' || parsedArchive.origin === window.location.origin) archiveHref = proposedArchiveHref;
      } catch {
        archiveHref = null;
      }
    }
    if (archiveHref) {
      const archiveLink = append(meta, 'a', 'evaluation-archive-link', 'Archived run evidence ↗');
      archiveLink.href = archiveHref;
    }

    const heading = append(results, 'div', 'evaluation-table-heading');
    append(heading, 'h3', '', cohort.conditionHeading || (cohort.status === 'aborted' ? 'First physical case · six observer outcomes' : 'Six paired condition records'));
    append(heading, 'p', '', cohort.conditionDescription || (cohort.status === 'aborted' ? 'One detected fault; next injection cancelled before starting. The remaining 98 physical cases and their observer rows are unrun.' : 'Outcomes shown per condition; denominators remain the six observations of this single physical case.'));

    const tableWrap = append(results, 'div', 'evaluation-table-wrap');
    const table = append(tableWrap, 'table', 'evaluation-table');
    const thead = append(table, 'thead');
    const header = append(thead, 'tr');
    ['Condition', 'Agent status', 'Report', 'Strict RCA', 'Remediation', 'Parsed response cost'].forEach((label) => append(header, 'th', '', label));
    const tbody = append(table, 'tbody');
    cohort.conditions.forEach((condition) => {
      const row = append(tbody, 'tr');
      append(row, 'th', 'condition-name', condition.label);
      append(row, 'td', `agent-status status-${condition.status}`, statusSummary(condition.statusCounts) || condition.status.replaceAll('_', ' '));
      append(row, 'td', outcomeClass(condition.reportValid), outcomeText(condition.reportValid, 'Valid cited report', 'No valid cited report'));
      append(row, 'td', outcomeClass(condition.strictRca), outcomeText(condition.strictRca, 'Correct', 'Incorrect'));
      append(row, 'td', outcomeClass(condition.remediationCorrect), outcomeText(condition.remediationCorrect, 'Correct', 'Incorrect'));
      const cost = append(row, 'td', 'cost-cell', money(condition.parsedCostUsd));
      if (condition.billingUncertain) {
        const note = append(cost, 'small', '', 'cost coverage uncertain');
        note.setAttribute('aria-label', 'Cost coverage uncertain');
      }
    });

    const ledger = append(results, 'div', 'request-ledger');
    append(ledger, 'h4', '', 'Request ledger coverage');
    const ledgerGrid = append(ledger, 'div', 'ledger-grid');
    if (cohort.requestLedger.measuredRequests === null) {
      metric(ledgerGrid, 'Parsed response cost coverage', 'Incomplete', 'condition level cost fields shown above');
      metric(ledgerGrid, 'Unknown costs', 'Not totaled', 'incomplete and unrun records are not a zero cost');
      metric(ledgerGrid, 'Provider responses', 'Partial', 'no complete request-ledger total available');
      append(ledger, 'p', 'ledger-caveat', 'The campaign ended early. Per-condition parsed costs are incomplete for some observers and do not establish billed totals.');
    } else {
      metric(ledgerGrid, 'Measured requests', cohort.requestLedger.measuredRequests, `${cohort.requestLedger.unknownRequests} unknown request${cohort.requestLedger.unknownRequests === 1 ? '' : 's'}`);
      metric(ledgerGrid, 'Parsed measured charges', money(cohort.requestLedger.parsedMeasuredUsd), 'provider-reported response usage');
      metric(ledgerGrid, 'Unknown request reservation', money(cohort.requestLedger.unknownReservationUsd), 'retained reservation, not confirmed spend');
      if (cohort.requestLedger.reservedRequests > 0) metric(ledgerGrid, 'Open reservations', `${cohort.requestLedger.reservedRequests} · ${money(cohort.requestLedger.reservedUsd)}`, 'not yet settled');
      if (cohort.requestLedger.boundExceededRequests > 0) {
        metric(ledgerGrid, 'Price-bound failures', `${cohort.requestLedger.boundExceededRequests} · ${money(cohort.requestLedger.boundExceededChargeUsd)}`, `actual known cost; aggregate request bounds were ${money(cohort.requestLedger.boundExceededBoundUsd)}`);
        const warning = append(ledger, 'p', 'run-abort-note', `The price-bound assumption failed for ${cohort.requestLedger.boundExceededRequests} request(s); the displayed charge is actual known usage, not the reservation.`);
        warning.setAttribute('role', 'note');
      }
      if (cohort.requestLedger.ledgerStates) {
        const states = Object.entries(cohort.requestLedger.ledgerStates)
          .map(([state, values]) => `${state}: ${values.requests} · ${money(values.chargeUsd)}`)
          .join(' | ');
        append(ledger, 'p', 'ledger-caveat', `Ledger states: ${states}`);
      }
      const unknownNote = cohort.requestLedger.unknownRequests === 0
        ? 'No unknown request outcomes were recorded.'
        : `${cohort.requestLedger.unknownRequests} request outcomes remain unknown.`;
      append(ledger, 'p', 'ledger-caveat', `Parsed response cost and ledger reservations do not establish a billed total. ${unknownNote} These figures are not an invoice.`);
    }
    if (cohort.abortReason) {
      append(results, 'p', 'run-abort-note', `Campaign ended with status: ${cohort.abortReason}. Planned but unrun physical attempts and condition records remain in the denominators above.`);
    }
    if (cohort.runSummary) {
      const runNote = append(results, 'p', 'run-abort-note', '');
      runNote.textContent = `Run stopped after the first injected case: ${cohort.runSummary.cancelledBeforeInjection} next injection cancelled before start, ${cohort.runSummary.unrunPhysicalIncidents} physical cases unrun, and ${cohort.runSummary.conditionRowsAborted} planned condition rows unrun. ${cohort.runSummary.providerDiagnostics}`;
    }
  }

  fetch('./data/evaluation.json')
    .then((response) => {
      if (!response.ok) throw new Error('Evaluation data is unavailable.');
      return response.json();
    })
    .then((data) => {
      if (!Array.isArray(data.cohorts) || !data.cohorts.length) throw new Error('No scored cohorts are available.');
      renderFormal(data.formalEvaluation);
      select.replaceChildren();
      data.cohorts.forEach((cohort) => {
        const option = element('option', '', cohort.label);
        option.value = cohort.id;
        select.append(option);
      });
      select.addEventListener('change', () => {
        const selected = data.cohorts.find((cohort) => cohort.id === select.value);
        if (selected) render(selected);
      });
      render(data.cohorts[0], data.provenance || {});
    })
    .catch(() => {
      results.replaceChildren(element('p', 'loading', 'Recorded pilot data could not be loaded. Use the evidence links below to inspect the source records.'));
      results.setAttribute('aria-busy', 'false');
    });
})();
