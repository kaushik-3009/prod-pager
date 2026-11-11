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
