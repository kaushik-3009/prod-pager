"""Self-contained local operator review page served by pagerops.web."""
# ruff: noqa: E501

HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<title>Pager · Local operator review</title>
<style>:root{color-scheme:dark;--bg:#0b1114;--panel:#111a1d;--panel2:#15211f;--ink:#edf4f0;--muted:#9aada5;--faint:#70837b;--line:#293b35;--mint:#a8f2d2;--amber:#f2c77c;--red:#ff9c8c;--blue:#9ac8e8;--mono:ui-monospace,SFMono-Regular,Menlo,monospace;--sans:system-ui,-apple-system,"Segoe UI",sans-serif}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(ellipse at 80% 0,#183126 0,transparent 32%),var(--bg);color:var(--ink);font:15px/1.55 var(--sans);-webkit-font-smoothing:antialiased}
button,input{font:inherit}
button{cursor:pointer}
.top{border-bottom:1px solid var(--line);background:#0b1114ed}
.top-inner{max-width:1120px;margin:auto;padding:16px 24px;display:flex;align-items:center;justify-content:space-between;gap:16px}
.brand{display:flex;align-items:center;gap:10px;color:var(--ink);font-weight:750;letter-spacing:-.04em}
.mark{display:grid;place-items:center;width:29px;height:29px;border-radius:8px;background:var(--mint);color:#10251d;font-size:16px}
.local-tag{font:9px var(--mono);letter-spacing:.12em;text-transform:uppercase;color:var(--amber);border:1px solid #685637;border-radius:4px;padding:6px 8px}
main{max-width:1120px;margin:0 auto;padding:52px 24px 80px}
.eyebrow{font:9px var(--mono);letter-spacing:.15em;text-transform:uppercase;color:#a3c5b6;margin:0 0 12px}
h1{font-size:clamp(34px,5vw,52px);line-height:1.03;letter-spacing:-.06em;font-weight:570;margin:0 0 15px}
.intro{max-width:690px;color:#aebdb7;font-size:14px;line-height:1.75;margin:0}
.boundary{display:flex;gap:12px;align-items:flex-start;margin:25px 0 28px;padding:14px 16px;border:1px solid #54472f;border-radius:6px;background:#201d16;color:#c8b997;font-size:11px;line-height:1.65}
.boundary strong{color:#f0d8a7}
.boundary-icon{font-size:18px;color:var(--amber);line-height:1}
.access{display:grid;grid-template-columns:minmax(180px,1fr) minmax(180px,1fr) auto;align-items:end;gap:14px;padding:18px;border:1px solid var(--line);border-radius:8px;background:#10191a}
.field{display:grid;gap:6px}
.field label{font:9px var(--mono);letter-spacing:.08em;text-transform:uppercase;color:#a0b2aa}
.field input{min-width:0;height:42px;padding:0 12px;border:1px solid #364940;border-radius:5px;background:#0c1415;color:var(--ink)}
.field input:focus-visible,button:focus-visible,summary:focus-visible{outline:2px solid var(--mint);outline-offset:3px}
.primary{height:42px;border:0;border-radius:5px;padding:0 16px;background:var(--mint);color:#11251e;font-size:11px;font-weight:720}
.primary:hover{background:#c4f5dd}
.statusline{min-height:24px;margin:12px 2px 28px;color:#9aada5;font-size:11px}
.statusline[data-kind=error]{color:var(--red)}
.statusline[data-kind=success]{color:var(--mint)}
.list{display:grid;gap:20px}
.empty{padding:30px;border:1px dashed #34473e;border-radius:7px;color:#92a59c;text-align:center;font-size:12px}
.action{border:1px solid #2d4038;border-radius:9px;background:linear-gradient(150deg,#121c1b,#101719);overflow:hidden}
.action-head{padding:21px 23px 17px;border-bottom:1px solid #273832;display:flex;justify-content:space-between;align-items:flex-start;gap:20px}
.action-title{min-width:0}
.action-title h2{margin:0;font-size:18px;line-height:1.25;letter-spacing:-.025em;font-weight:620;overflow-wrap:anywhere}
.action-title p{margin:7px 0 0;color:#81948c;font:9px var(--mono);overflow-wrap:anywhere}
.badge{flex:none;font:8px var(--mono);letter-spacing:.08em;text-transform:uppercase;padding:6px 8px;border:1px solid #47604f;border-radius:4px;color:var(--mint);background:#14251d}
.badge.proposed,.badge.approved{color:var(--amber);border-color:#665537;background:#241f15}
.badge.rejected,.badge.uncertain,.badge.executing{color:var(--red);border-color:#70483e;background:#251917}
.badge.executed{color:var(--mint);border-color:#47604f}
.action-body{padding:22px 23px}
.facts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:20px}
.fact{padding:11px 12px;border:1px solid #293b35;border-radius:5px;background:#0e1616;min-width:0}
.fact span{display:block;color:#81938c;font:8px var(--mono);letter-spacing:.08em;text-transform:uppercase;margin-bottom:6px}
.fact strong{display:block;font-size:11px;font-weight:620;overflow-wrap:anywhere}
.rollback{display:grid;grid-template-columns:1fr 42px 1fr;gap:12px;align-items:stretch;margin:18px 0 20px}
.version{padding:15px;border-radius:6px;border:1px solid #35483f;background:#0f1817;min-width:0}
.version.current{border-color:#614f32;background:#1c1913}
.version.previous{border-color:#3d6652;background:#122019}
.version-label{font:8px var(--mono);text-transform:uppercase;letter-spacing:.11em;color:#95a79e}
.current .version-label{color:var(--amber)}
.previous .version-label{color:var(--mint)}
.version-name{font-size:15px;font-weight:650;letter-spacing:-.02em;margin:5px 0 11px;overflow-wrap:anywhere}
.version-arrow{display:grid;place-items:center;color:#82978c;font-size:20px}
.config{margin-top:11px;border-top:1px solid #293a34;padding-top:9px}
.config h4{margin:0 0 6px;color:#8ea198;font:8px var(--mono);letter-spacing:.08em;text-transform:uppercase}
.config pre,.audit pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;color:#aebdb5;font:9px/1.55 var(--mono);max-height:240px;overflow:auto}
.review{display:grid;gap:13px;margin-top:23px}
.review-block{padding:16px 17px;border:1px solid #293b35;border-radius:6px;background:#0e1616}
.review-block h3{margin:0 0 9px;color:#a8c4b5;font:9px var(--mono);letter-spacing:.1em;text-transform:uppercase}
.review-block p{margin:0;color:#c3d0ca;font-size:12px;line-height:1.7;overflow-wrap:anywhere}
.rootline{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:9px}
.rootline strong{color:#f1f5f2;font-size:12px}
.rootline span{font:8px var(--mono);color:#9fb0a7;padding:4px 6px;border:1px solid #34463e;border-radius:3px}
.unknowns{margin:0;padding-left:19px;color:#c6b58e;font-size:11px}
.unknowns li+li{margin-top:6px}
.evidence-list{display:grid;gap:9px}
.evidence-item{padding:12px;border:1px solid #293b35;border-radius:5px;background:#0b1313}
.evidence-meta{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:7px}
.evidence-id{font:9px var(--mono);color:var(--mint)}
.evidence-tool{font:8px var(--mono);color:#879a90}
.evidence-valid{font:8px var(--mono);color:var(--mint)}
.evidence-invalid{font:8px var(--mono);color:var(--amber)}
.flag{font:8px var(--mono);color:var(--amber);border:1px solid #665537;border-radius:3px;padding:2px 5px}
.evidence-item p{margin:0;color:#acbcb4;font-size:10px;line-height:1.65;overflow-wrap:anywhere}
.fallback{padding:13px 14px;border-left:2px solid var(--amber);background:#201d16;color:#c8b997;font-size:10px;line-height:1.65}
.actions-row{display:flex;align-items:center;gap:9px;flex-wrap:wrap;padding-top:18px;margin-top:20px;border-top:1px solid #273832}
.decision{padding:10px 13px;border:1px solid #45574d;border-radius:5px;background:#18221e;color:#e9f1ec;font-size:10px;font-weight:650}
.decision:hover{border-color:#8ac8a7;background:#1e3027}
.decision.approve{border-color:#517c62;background:#173022;color:#baf0cd}
.decision.reject{border-color:#735246;color:#ffc0ad;background:#281a17}
.decision.execute{background:var(--mint);color:#10251d;border-color:var(--mint)}
.decision.execute:hover{background:#c4f5dd}
.decision:disabled,.primary:disabled{opacity:.5;cursor:wait}
.muted{color:#83968d;font-size:9px;line-height:1.5}
.audit{margin-top:15px;border-top:1px solid #273832;padding-top:12px}
.audit summary{cursor:pointer;color:#8fa49a;font:8px var(--mono);letter-spacing:.09em;text-transform:uppercase}
.audit pre{margin-top:11px;padding:12px;border:1px solid #293b35;border-radius:5px;background:#0b1212}
.footer{margin-top:34px;color:#6f8179;font-size:9px;line-height:1.6;text-align:center}
.skip{position:absolute;left:12px;top:-60px;padding:10px;background:var(--mint);color:#10251d;z-index:5}
.skip:focus{top:12px}
@media(max-width:760px){main{padding:37px 18px 60px}
.access{grid-template-columns:1fr 1fr}
.access .primary{grid-column:1/-1}
.facts{grid-template-columns:repeat(2,minmax(0,1fr))}
.action-head,.action-body{padding-left:17px;padding-right:17px}
}
@media(max-width:500px){.top-inner{padding:13px 17px}
.local-tag{font-size:7px}
main{padding:29px 14px 45px}
.intro{font-size:12px}
.access{grid-template-columns:1fr}
.access .primary{grid-column:1}
.action-head{flex-direction:column;gap:12px}
.rollback{grid-template-columns:1fr}
.version-arrow{height:18px;transform:rotate(90deg)}
.facts{gap:7px}
.fact{padding:9px}
.action-body{padding:17px 13px}
.boundary{font-size:10px}
.actions-row{align-items:stretch}
.actions-row .decision{flex:1 1 140px}
}
</style>
</head>
<body>
<a class="skip" href="#actions">Skip to proposals</a>
<header class="top"><div class="top-inner"><div class="brand"><span class="mark" aria-hidden="true">P</span> pager<span aria-hidden="true" style="color:var(--mint)">.</span></div><span class="local-tag">Loopback lab · operator review</span></div></header>
<main>
  <p class="eyebrow">LOCAL OPERATIONS · REVIEW BEFORE ACTION</p>
  <h1>Rollback proposals<br>stay in human hands.</h1>
  <p class="intro">Inspect the report evidence and the exact deployment snapshot before deciding. Pager is read-only; this page records your approval decision. Any rollback remains a separate local lab action.</p>
  <div class="boundary" role="note"><span class="boundary-icon" aria-hidden="true">◇</span><span><strong>Local lab boundary.</strong> This operator page is intended for the local lab and one OS user. Its approval token is not production authentication. Review the target, evidence and signed proposal snapshot before approving; the server rechecks deployment state before a write.</span></div>
  <section class="access" aria-label="Operator access">
    <div class="field"><label for="token">Local operator token</label><input id="token" type="password" autocomplete="off" spellcheck="false" aria-describedby="token-help"><span class="muted" id="token-help">Used only in local API authorization headers; not saved or placed in the URL.</span></div>
    <div class="field"><label for="principal">Operator label</label><input id="principal" value="local operator" autocomplete="off" maxlength="200"></div>
    <button id="load" class="primary" type="button">Load proposals</button>
  </section>
  <div id="status" class="statusline" role="status" aria-live="polite">Enter the local token, then load proposals.</div>
  <section id="actions" class="list" aria-label="Rollback proposals" aria-live="polite"></section>
  <p class="footer">Proposal and approval records remain in the local journal. No model call is made by this page.</p>
</main>
<script>
(() => {
  const token = document.querySelector('#token');
  const status = document.querySelector('#status');
  const actionsRoot = document.querySelector('#actions');
  const loadButton = document.querySelector('#load');

  function node(tag, className, value) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (value !== undefined && value !== null) item.textContent = String(value);
    return item;
  }

  function add(parent, tag, className, value) {
    const item = node(tag, className, value);
    parent.append(item);
    return item;
  }

  function redactText(value) {
    return String(value)
      .replace(/(password|passwd|secret|token|api[_-]?key|credential)(["']?\s*[=:]\s*["']?)([^\s,;"']+)/gi, '$1$2[REDACTED]')
      .replace(/(https?:\/\/)[^/@\s]+:[^/@\s]+@/gi, '$1[REDACTED]@');
  }

  function redact(value) {
    if (typeof value === 'string') return redactText(value);
    if (Array.isArray(value)) return value.map(redact);
    if (value && typeof value === 'object') {
      const clean = {};
      Object.entries(value).forEach(([key, item]) => {
        if (/password|passwd|secret|token|signature|hmac|credential|api[_-]?key|private[_-]?key/i.test(key)) clean[key] = '[withheld]';
        else if (/review_json/i.test(key) && typeof item === 'string') {
          try { clean[key] = redact(JSON.parse(item)); }
          catch { clean[key] = '[review payload unavailable]'; }
        } else clean[key] = redact(item);
      });
      return clean;
    }
    return value;
  }

  function safeJson(value, fallback = 'Not included') {
    if (value === undefined || value === null || value === '') return fallback;
    try { return JSON.stringify(redact(value), null, 2); }
    catch { return fallback; }
  }

  function parseObject(value) {
    if (value && typeof value === 'object' && !Array.isArray(value)) return value;
    if (typeof value !== 'string') return null;
    try {
      const parsed = JSON.parse(value);
      return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : null;
    } catch { return null; }
  }

  function displayValue(value, fallback = 'Not included') {
    if (value === undefined || value === null || value === '') return fallback;
    return typeof value === 'string' ? redactText(value) : safeJson(value, fallback);
  }

  function setStatus(message, kind = '') {
    status.textContent = redactText(message);
    status.dataset.kind = kind;
  }

  async function request(path, method = 'GET', body) {
    if (!token.value) throw new Error('Enter the local operator token.');
    const options = {
      method,
      cache: 'no-store',
      credentials: 'omit',
      headers: { Authorization: 'Bearer ' + token.value }
    };
    if (body !== undefined) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(body);
    }
    const response = await fetch(path, options);
    let data;
    try { data = await response.json(); }
    catch { throw new Error('The local API returned an unreadable response.'); }
    if (!response.ok) throw new Error(data.error || 'Local API request failed.');
    return data;
  }

  function configPanel(parent, title, config) {
    const box = add(parent, 'div', 'config');
    add(box, 'h4', '', title);
    add(box, 'pre', '', safeJson(config));
  }

  function renderRootCause(parent, rootCause) {
    const block = add(parent, 'section', 'review-block');
    add(block, 'h3', '', 'Root-cause assessment');
    if (!rootCause || typeof rootCause !== 'object') {
      add(block, 'p', 'fallback', 'Root-cause details are not included in this proposal. Inspect the referenced report and transcript in the local source files.');
      return;
    }
    const line = add(block, 'div', 'rootline');
    add(line, 'strong', '', displayValue(rootCause.service, 'Service not specified'));
    add(line, 'span', '', displayValue(rootCause.mechanism, 'Mechanism not specified'));
    add(block, 'p', '', displayValue(rootCause.explanation, 'Explanation not included'));
  }

  function renderConfidence(parent, confidence, record) {
    if (typeof confidence !== 'number') return;
    const block = add(parent, 'section', 'review-block');
    add(block, 'h3', '', 'Confidence');
    add(block, 'p', '', `The model reports ${confidence.toFixed(2)}.`);
    if (record && record.of > 0) {
      const hi = record.hi >= 1 ? '1.0' : record.hi.toFixed(1);
      add(block, 'p', '', `In the benchmark (${record.source}), reports at ${record.lo.toFixed(1)} to ${hi} named the right service and mechanism ${record.right} of ${record.of} times.`);
    } else {
      add(block, 'p', 'fallback', "No benchmark record for this confidence; it is the model's claim alone.");
    }
  }

  function renderUnknowns(parent, unknowns) {
    const block = add(parent, 'section', 'review-block');
    add(block, 'h3', '', 'Unresolved questions and uncertainty');
    if (!Array.isArray(unknowns)) {
      add(block, 'p', 'fallback', 'The review payload does not include an uncertainty list.');
      return;
    }
    if (!unknowns.length) {
      add(block, 'p', '', 'No unresolved items are recorded in this review.');
      return;
    }
    const list = add(block, 'ul', 'unknowns');
    unknowns.forEach((item) => add(list, 'li', '', displayValue(item)));
  }

  function renderEvidence(parent, evidence, refs) {
    const block = add(parent, 'section', 'review-block');
    add(block, 'h3', '', 'Evidence cited in the review');
    const items = Array.isArray(evidence) ? evidence : [];
    if (!items.length && Array.isArray(refs) && refs.length) {
      add(block, 'p', 'fallback', 'This legacy proposal records evidence references without review excerpts. Open the corresponding local report and transcript files before deciding.');
      const list = add(block, 'ul', 'unknowns');
      refs.forEach((ref) => add(list, 'li', '', displayValue(ref)));
      return;
    }
    if (!items.length) {
      add(block, 'p', 'fallback', 'No evidence excerpts are attached. Inspect the local source report and transcript before deciding.');
      return;
    }
    const list = add(block, 'div', 'evidence-list');
    items.forEach((entry) => {
      const card = add(list, 'article', 'evidence-item');
      const meta = add(card, 'div', 'evidence-meta');
      add(meta, 'span', 'evidence-id', displayValue(entry.id, 'Evidence reference'));
      if (entry.tool) add(meta, 'span', 'evidence-tool', displayValue(entry.tool));
      if (typeof entry.ok === 'boolean') add(meta, 'span', entry.ok ? 'evidence-valid' : 'evidence-invalid', entry.ok ? 'SOURCE FOUND' : 'SOURCE NOT VERIFIED');
      if (entry.flagged || entry.excerpt_flagged) add(meta, 'span', 'flag', 'REVIEW FLAG');
      add(card, 'p', '', displayValue(entry.text ?? entry.excerpt, 'No excerpt included; inspect the local transcript.'));
    });
  }

  function addButton(parent, action, endpoint, label, kind) {
    const button = add(parent, 'button', 'decision ' + kind, label);
    button.type = 'button';
    button.addEventListener('click', async () => {
      button.disabled = true;
      setStatus(label + '…');
      try {
        const response = await request('/api/actions/' + encodeURIComponent(action.id) + '/' + endpoint, 'POST', {
          principal: document.querySelector('#principal').value
        });
        const refreshed = await load(false);
        if (refreshed) setStatus(response.result || ((endpoint === 'approve' || endpoint === 'reject') ? 'decision recorded' : label), 'success');
      } catch (error) {
        setStatus(error.message || 'Local action failed.', 'error');
        button.disabled = false;
      }
    });
  }

  function renderProposal(parent, action, executionEnabled) {
    const payload = parseObject(action.payload) || {};
    const provenance = payload.provenance && typeof payload.provenance === 'object' ? payload.provenance : {};
    const review = parseObject(provenance.review_json) || (provenance.review_json && typeof provenance.review_json === 'object' ? provenance.review_json : null);
    const currentVersion = review?.current_version ?? payload.current_version ?? 'Current version not included';
    const previousVersion = review?.previous_version ?? payload.previous_version ?? 'Previous version not included';
    const currentConfig = review?.current_config ?? payload.current_config;
    const previousConfig = review?.previous_config ?? payload.previous_config;
    const target = payload.target ?? review?.target ?? 'Target not specified';
    const section = add(parent, 'article', 'action');
    const head = add(section, 'div', 'action-head');
    const title = add(head, 'div', 'action-title');
    add(title, 'h2', '', target + ' rollback proposal');
    add(title, 'p', '', 'Action ' + (action.id || 'unknown') + ' · deploy ' + displayValue(payload.deploy_id, 'unknown') + ' → prior ' + displayValue(payload.previous_id, 'unknown'));
    const state = String(action.status || 'unknown').toLowerCase();
    add(head, 'span', 'badge ' + state, action.status || 'unknown');

    const body = add(section, 'div', 'action-body');
    const facts = add(body, 'div', 'facts');
    const runStatus = review?.model_run_status ?? review?.agent_status ?? provenance.model_run_status ?? provenance.run_status ?? 'Not included in proposal';
    const factData = [
      ['Target service', target],
      ['Model run status', runStatus],
      ['Operator label', action.principal || 'Not decided'],
      ['Recorded OS user', action.os_user || 'Not recorded']
    ];
    factData.forEach(([label, value]) => {
      const box = add(facts, 'div', 'fact');
      add(box, 'span', '', label);
      add(box, 'strong', '', displayValue(value));
    });

    const versions = add(body, 'div', 'rollback');
    const current = add(versions, 'section', 'version current');
    add(current, 'div', 'version-label', 'At proposal · signed snapshot');
    add(current, 'div', 'version-name', displayValue(currentVersion));
    if (payload.deploy_id !== undefined) add(current, 'div', 'muted', 'Deployment ID ' + displayValue(payload.deploy_id));
    if (currentConfig !== undefined) configPanel(current, 'Current config · redacted', currentConfig);
    const arrow = add(versions, 'div', 'version-arrow', '→');
    arrow.setAttribute('aria-label', 'rollback to');
    const previous = add(versions, 'section', 'version previous');
    add(previous, 'div', 'version-label', 'Rollback target · signed snapshot');
    add(previous, 'div', 'version-name', displayValue(previousVersion));
    if (payload.previous_id !== undefined) add(previous, 'div', 'muted', 'Previous deployment ID ' + displayValue(payload.previous_id));
    if (previousConfig !== undefined) configPanel(previous, 'Previous config · redacted', previousConfig);

    const reviewBody = add(body, 'div', 'review');
    if (review) {
      const summary = add(reviewBody, 'section', 'review-block');
      add(summary, 'h3', '', 'Proposal summary');
      add(summary, 'p', '', displayValue(review.summary, 'Summary not included'));
      renderRootCause(reviewBody, review.root_cause);
      renderConfidence(reviewBody, review.confidence, review.track_record);
      const rationale = add(reviewBody, 'section', 'review-block');
      add(rationale, 'h3', '', 'Remediation rationale');
      add(rationale, 'p', '', displayValue(review.remediation_rationale, 'Rationale not included'));
      renderUnknowns(reviewBody, review.unknowns);
      renderEvidence(reviewBody, review.evidence, payload.evidence_refs);
    } else {
      add(reviewBody, 'p', 'fallback', 'This proposal predates the human-readable review bundle. No report summary or evidence excerpts are attached here. Inspect the referenced report and transcript in the local source files before deciding.');
      if (Array.isArray(payload.evidence_refs) && payload.evidence_refs.length) renderEvidence(reviewBody, [], payload.evidence_refs);
    }

    const expiry = Number(action.expires);
    const expiryText = Number.isFinite(expiry) && expiry > 0 ? new Date(expiry * 1000).toLocaleString() : 'Not approved or no expiry recorded';
    const decisionFact = add(body, 'section', 'review-block');
    add(decisionFact, 'h3', '', 'Decision record');
    add(decisionFact, 'p', '', 'Status: ' + (action.status || 'unknown') + ' · Principal: ' + (action.principal || 'not recorded') + ' · OS identity: ' + (action.os_user || 'not recorded') + ' (uid ' + displayValue(action.uid, 'not recorded') + ') · Approval expires: ' + expiryText + (action.result ? ' · Result: ' + redactText(action.result) : ''));

    const row = add(body, 'div', 'actions-row');
    if (state === 'proposed') {
      addButton(row, action, 'approve', 'Approve rollback', 'approve');
      addButton(row, action, 'reject', 'Reject proposal', 'reject');
    } else if (state === 'approved') {
      const executable = executionEnabled === true || action.execution_enabled === true;
      addButton(row, action, 'execute', executable ? 'Run approved rollback' : 'Validate dry-run', 'execute');
      add(row, 'span', 'muted', executable ? 'Execution is enabled by the local server configuration.' : 'This server is in dry-run mode; no deployment change will be made.');
    } else {
      add(row, 'span', 'muted', 'This proposal is not awaiting a decision. Available actions are determined by its current journal status.');
    }

    const audit = add(body, 'details', 'audit');
    add(audit, 'summary', '', 'Raw audit record · sensitive fields withheld');
    add(audit, 'pre', '', safeJson({
      id: action.id,
      status: action.status,
      payload,
      principal: action.principal,
      uid: action.uid,
      os_user: action.os_user,
      expires: action.expires,
      result: action.result
    }));
  }

  function renderActions(data) {
    actionsRoot.replaceChildren();
    if (!Array.isArray(data.actions) || !data.actions.length) {
      add(actionsRoot, 'p', 'empty', 'No rollback proposals are recorded in the local journal.');
      return;
    }
    data.actions.forEach((action) => renderProposal(actionsRoot, action, data.execution_enabled));
  }

  async function load(announce = true) {
    loadButton.disabled = true;
    if (announce) setStatus('Loading local proposals…');
    try {
      const data = await request('/api/actions');
      renderActions(data);
      if (announce) setStatus('Actions loaded', 'success');
      return true;
    } catch (error) {
      if (announce) actionsRoot.replaceChildren();
      setStatus(error.message || 'Could not load local proposals.', 'error');
      return false;
    } finally {
      loadButton.disabled = false;
    }
  }

  loadButton.addEventListener('click', () => load());
})();
</script>
</body>
</html>"""
