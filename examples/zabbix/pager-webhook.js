// Zabbix webhook media type for Pager: POSTs one JSON event to pager serve's /alerts/zabbix.
// Parameters (set in the media type): url, token, event_id, event_value, event_update,
// event_name, severity, host, tags, event_date, event_time, trigger_description, opdata.
var p = JSON.parse(value);

function resolved(v) {
    // Zabbix leaves a macro it cannot resolve as literal text, e.g. "{EVENT.TAGSJSON}"
    return typeof v === 'string' && v.indexOf('{') !== 0 ? v : '';
}

var tags = [];
try {
    tags = JSON.parse(p.tags);
} catch (e) {
    tags = [];
}

var body = {
    source: 'zabbix',
    event_id: resolved(p.event_id),
    event_value: resolved(p.event_value),
    event_update: resolved(p.event_update),
    name: resolved(p.event_name),
    severity: resolved(p.severity),
    host: resolved(p.host),
    tags: tags,
    started: (resolved(p.event_date) + ' ' + resolved(p.event_time)).trim(),
    description: resolved(p.trigger_description),
    opdata: resolved(p.opdata)
};

var req = new HttpRequest();
req.addHeader('Content-Type: application/json');
if (resolved(p.token)) {
    req.addHeader('X-Pager-Token: ' + p.token);
}
var resp = req.post(p.url, JSON.stringify(body));
var status = req.getStatus();
if (status < 200 || status >= 300) {
    throw 'Pager returned HTTP ' + status + ': ' + String(resp).substring(0, 200);
}
return 'OK';
