let state = { accounts: [], jobs: [], config: null, filter: 'all' };

const PAGE_TITLES = {
  dashboard: 'Dashboard',
  servers: 'Servers',
  accounts: 'Accounts',
  run: 'Start migration',
  logs: 'Logs',
  report: 'Report',
  settings: 'Settings',
};

function $(id) { return document.getElementById(id); }
function setHTML(el, html) {
  el.replaceChildren();
  el.insertAdjacentHTML('afterbegin', html);
}

function goToPage(page) {
  document.querySelectorAll('.nav-item').forEach(x => x.classList.toggle('active', x.dataset.page === page));
  document.querySelectorAll('.page').forEach(x => x.classList.toggle('active', x.id === 'page-' + page));
  $('page-title').textContent = PAGE_TITLES[page] || page;
  if (page === 'report') loadReport();
  if (page === 'logs') refreshLogUserList();
  if (page === 'settings') updateSettings();
}

async function api(path, opts={}) {
  const r = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...opts });
  if (!r.ok) {
    const t = await r.text();
    throw new Error(t || r.statusText);
  }
  return r.json();
}

async function loadConfig() {
  state.config = await api('/api/config');
  const c = state.config;
  $('src-host').value = c.source.host || '';
  $('src-port').value = c.source.port || 993;
  $('src-ssl').checked = !!c.source.ssl;
  $('src-auth').value = c.source.authmech || 'AUTO';
  $('dst-host').value = c.destination.host || '';
  $('dst-port').value = c.destination.port || 993;
  $('dst-ssl').checked = !!c.destination.ssl;
  $('dst-auth').value = c.destination.authmech || 'AUTO';
  $('opt-parallel').value = c.max_parallel || 3;
  renderDashboardServers();
}

function renderDashboardServers() {
  const c = state.config;
  if (!c) return;
  const portFmt = (p, ssl) => `${p || '—'} — ${ssl ? 'SSL' : 'Plain'}`;
  $('dash-src-host').textContent = c.source.host || '—';
  $('dash-src-port').textContent = portFmt(c.source.port, c.source.ssl);
  $('dash-src-auth').textContent = c.source.authmech || 'AUTO';
  $('dash-dst-host').textContent = c.destination.host || '—';
  $('dash-dst-port').textContent = portFmt(c.destination.port, c.destination.ssl);
  $('dash-dst-auth').textContent = c.destination.authmech || 'AUTO';
}

function readConfigForm() {
  return {
    source: {
      host: $('src-host').value.trim(),
      port: parseInt($('src-port').value || '993', 10),
      ssl: $('src-ssl').checked,
      authmech: $('src-auth').value,
    },
    destination: {
      host: $('dst-host').value.trim(),
      port: parseInt($('dst-port').value || '993', 10),
      ssl: $('dst-ssl').checked,
      authmech: $('dst-auth').value,
    },
    max_parallel: parseInt($('opt-parallel').value || '3', 10),
  };
}

async function saveConfig() {
  const cfg = readConfigForm();
  state.config = await api('/api/config', { method: 'POST', body: JSON.stringify(cfg) });
  renderDashboardServers();
  flash('Configuration saved');
}

async function testConnection(targetElId) {
  const cfg = state.config ? readConfigForm() : readConfigForm();
  const creds = {
    user1: ($('test-user1').value || '').trim(),
    pwd1: $('test-pwd1').value || '',
    user2: ($('test-user2').value || '').trim(),
    pwd2: $('test-pwd2').value || '',
  };
  const el = $(targetElId || 'test-result');
  el.classList.remove('hidden', 'ok', 'bad');
  el.classList.add('test-result');
  el.textContent = 'Test in progress...';
  try {
    const res = await api('/api/config/test', {
      method: 'POST',
      body: JSON.stringify({ source: cfg.source, destination: cfg.destination, credentials: creds }),
    });
    const fmt = (label, r) => {
      if (r.ok && r.auth_ok === true) return `${label}: connection + auth OK`;
      if (r.ok && r.auth_ok === false) return `${label}: connection OK but ${r.error || 'auth failed'}`;
      if (r.ok) return `${label}: connection OK (auth not tested)`;
      return `${label}: FAILED — ${r.error || 'unknown error'}`;
    };
    const lines = [fmt('Source', res.source), fmt('Destination', res.destination)];
    const allOk = res.source.ok && res.destination.ok;
    el.classList.add(allOk ? 'ok' : 'bad');
    setHTML(el, lines.join('<br>'));
  } catch (e) {
    el.classList.add('bad');
    el.textContent = 'Error: ' + e.message;
  }
}

async function loadAccounts() {
  state.accounts = await api('/api/accounts');
  renderAccounts();
  refreshLogUserList();
}

function renderAccounts() {
  const q = ($('acc-search').value || '').toLowerCase();
  const rows = state.accounts.filter(a =>
    !q || a.user1.toLowerCase().includes(q) || a.user2.toLowerCase().includes(q)
  );
  const tbody = $('accounts-rows');
  const html = rows.map(a => `
    <tr>
      <td class="truncate">${escapeHtml(a.user1)}</td>
      <td class="truncate">${escapeHtml(a.user2)}</td>
      <td>${a.pwd1 ? '••••••' : '<span class="muted">empty</span>'}</td>
      <td>${a.pwd2 ? '••••••' : '<span class="muted">same as source</span>'}</td>
      <td><button class="btn small danger" data-act="del" data-user="${escapeHtml(a.user1)}">Delete</button></td>
    </tr>
  `).join('') || `<tr><td colspan="5" class="muted" style="text-align:center; padding:32px">No accounts. Add one or import a CSV.</td></tr>`;
  setHTML(tbody, html);
  $('acc-count').textContent = state.accounts.length + ' account(s)';
}

async function addAccount() {
  const u1 = $('new-user1').value.trim();
  const u2 = $('new-user2').value.trim();
  const p1 = $('new-pwd1').value;
  const p2 = $('new-pwd2').value;
  if (!u1 || !u2) { flash('Source and destination required', true); return; }
  await api('/api/accounts', { method: 'POST', body: JSON.stringify({ user1: u1, user2: u2, pwd1: p1, pwd2: p2 }) });
  ['new-user1', 'new-user2', 'new-pwd1', 'new-pwd2'].forEach(id => { $(id).value = ''; });
  $('add-acc').classList.add('hidden');
  await loadAccounts();
}

async function deleteAccount(user1) {
  if (!confirm('Delete account ' + user1 + '?')) return;
  await api('/api/accounts?user1=' + encodeURIComponent(user1), { method: 'DELETE' });
  await loadAccounts();
}

async function clearAccounts() {
  if (!confirm('Clear the entire account list?')) return;
  await api('/api/accounts', { method: 'POST', body: JSON.stringify({ accounts: [] }) });
  await loadAccounts();
}

async function importCsv() {
  const fileInput = $('csv-file');
  const replace = $('csv-replace').checked;
  if (fileInput.files.length) {
    const fd = new FormData();
    fd.append('file', fileInput.files[0]);
    const r = await fetch('/api/accounts/import?replace=' + (replace ? '1' : '0'), { method: 'POST', body: fd });
    if (!r.ok) { flash('Import error: ' + await r.text(), true); return; }
    const res = await r.json();
    flash(`Imported: ${res.imported} account(s)`);
  } else {
    const txt = $('csv-text').value;
    if (!txt.trim()) { flash('Empty content', true); return; }
    const res = await api('/api/accounts/import', { method: 'POST', body: JSON.stringify({ csv: txt, replace }) });
    flash(`Imported: ${res.imported} account(s)`);
  }
  $('csv-text').value = '';
  $('csv-file').value = '';
  $('import-block').classList.add('hidden');
  await loadAccounts();
}

async function startMigration(forceDry, usersOnly) {
  if (document.getElementById('src-host').value) await saveConfig();
  const payload = {
    dry: forceDry || $('opt-dry').checked,
    automap: $('opt-automap').checked,
    skipcrossduplicates: $('opt-skipdup').checked,
    delete2: $('opt-delete2').checked,
    exclude: $('opt-exclude').value.trim(),
    bwlimit: parseInt($('opt-bwlimit').value || '0', 10),
    max_parallel: parseInt($('opt-parallel').value || '3', 10),
  };
  if (Array.isArray(usersOnly) && usersOnly.length) payload.users = usersOnly;
  if (payload.delete2 && !confirm('--delete2 will DELETE on destination what doesn\'t exist on source. Confirm?')) return;
  try {
    const res = await api('/api/migration/start', { method: 'POST', body: JSON.stringify(payload) });
    $('run-feedback').textContent = `Started: ${res.started.length} account(s) — mode ${payload.dry ? 'simulation' : 'real'}`;
    goToPage('dashboard');
  } catch (e) {
    $('run-feedback').textContent = 'Error: ' + e.message;
    flash('Error: ' + e.message, true);
  }
}

async function stopAll() {
  if (!confirm('Stop all ongoing migrations?')) return;
  await api('/api/migration/stop', { method: 'POST', body: JSON.stringify({}) });
}

async function stopOne(user) {
  if (!confirm('Stop ' + user + '?')) return;
  await api('/api/migration/stop', { method: 'POST', body: JSON.stringify({ user1: user }) });
}

async function relaunchOne(user) {
  await startMigration(false, [user]);
}

async function relaunchErrors() {
  const errs = state.jobs.filter(j => j.status === 'error').map(j => j.user1);
  if (!errs.length) { flash('No failed accounts'); return; }
  if (!confirm(`Retry ${errs.length} failed account(s)?`)) return;
  await startMigration(false, errs);
}

async function pollStatus() {
  try {
    const res = await api('/api/status');
    state.jobs = res.jobs;
    $('m-total').textContent = res.summary.total;
    $('m-done').textContent = res.summary.done;
    $('m-running').textContent = res.summary.running;
    $('m-error').textContent = res.summary.error;
    $('sub-count-all').textContent = `(${res.summary.total})`;
    $('sub-count-running').textContent = `(${res.summary.running})`;
    $('sub-count-error').textContent = `(${res.summary.error})`;
    $('sub-count-done').textContent = `(${res.summary.done})`;
    $('last-refresh').textContent = 'Updated ' + new Date().toLocaleTimeString();
    renderDashboard();
    setImapsyncPill(res.imapsync_available);
  } catch (e) {
    $('last-refresh').textContent = 'Polling error';
  }
}

function setImapsyncPill(ok) {
  const el = $('imapsync-status');
  el.querySelector('.txt').textContent = 'imapsync: ' + (ok ? 'available' : 'NOT FOUND');
  el.classList.toggle('ok', ok);
  el.classList.toggle('bad', !ok);
  const set = $('setting-imapsync-status');
  if (set) set.textContent = ok ? 'Available' : 'Not found';
}

function renderDashboard() {
  const tbody = $('dashboard-rows');
  let jobs = state.jobs;
  if (state.filter !== 'all') jobs = jobs.filter(j => j.status === state.filter);
  if (!jobs.length) {
    const msg = state.filter === 'all'
      ? 'No accounts. Add accounts then start a migration.'
      : 'No accounts in this state.';
    setHTML(tbody, `<tr><td colspan="5" class="muted" style="text-align:center; padding:32px">${msg}</td></tr>`);
    return;
  }
  const html = jobs.map(j => {
    const pct = j.msgs_total > 0 ? Math.min(100, Math.round(j.msgs_done * 100 / j.msgs_total)) : (j.status === 'done' ? 100 : 0);
    const cls = j.status === 'done' ? 'done' : (j.status === 'error' ? 'error' : '');
    const actions = j.status === 'running'
      ? `<button class="btn small danger" data-act="stop" data-user="${escapeHtml(j.user1)}">Stop</button>`
      : `<button class="btn small secondary" data-act="relaunch" data-user="${escapeHtml(j.user1)}">Restart</button>`;
    const errLine = j.error_msg ? `<div class="muted" style="font-size:11px; color:var(--red); margin-top:4px">${escapeHtml(j.error_msg)}</div>` : '';
    return `
    <tr>
      <td class="truncate">${escapeHtml(j.user1)}${errLine}</td>
      <td class="truncate">${escapeHtml(j.user2 || '')}</td>
      <td>
        <div class="progress-wrap">
          <div class="progress ${cls}"><div style="width:${pct}%"></div></div>
          <span class="progress-text">${j.msgs_done} / ${j.msgs_total || '?'} msgs</span>
        </div>
      </td>
      <td><span class="badge ${j.status}"><span class="dot"></span>${j.status}${j.dry_run ? ' (dry)' : ''}</span></td>
      <td>
        <button class="btn small secondary" data-act="viewlog" data-user="${escapeHtml(j.user1)}">Log</button>
        ${actions}
      </td>
    </tr>`;
  }).join('');
  setHTML(tbody, html);
}

function refreshLogUserList() {
  const sel = $('log-user');
  const current = sel.value;
  const html = '<option value="">— Choose an account —</option>' +
    state.accounts.map(a => `<option value="${escapeHtml(a.user1)}">${escapeHtml(a.user1)}</option>`).join('');
  setHTML(sel, html);
  if (current) sel.value = current;
}

let currentLogText = '';
async function loadLog() {
  const user = $('log-user').value;
  if (!user) { $('log-content').textContent = 'Select an account.'; return; }
  const r = await api('/api/logs/' + encodeURIComponent(user));
  currentLogText = r.log || '(empty log)';
  renderLog();
}

function renderLog() {
  const onlyErr = $('log-only-err').checked;
  const lines = currentLogText.split('\n');
  const filtered = onlyErr ? lines.filter(l => /error|fail|abort|warn|exit|denied/i.test(l)) : lines;
  setHTML($('log-content'), filtered.map(colorLine).join('\n'));
}

function colorLine(line) {
  const esc = escapeHtml(line);
  if (/error|fail|abort|denied|AUTHENTICATIONFAILED|return value [1-9]/i.test(line)) {
    return `<span class="err">${esc}</span>`;
  }
  if (/return value 0|success|Done|OK\b|^\+/.test(line)) {
    return `<span class="ok">${esc}</span>`;
  }
  if (/^Host|^==|^\+\+/.test(line)) {
    return `<span class="info">${esc}</span>`;
  }
  return esc;
}

function viewLog(user) {
  goToPage('logs');
  $('log-user').value = user;
  loadLog();
}

async function loadReport() {
  const res = await api('/api/report');
  $('r-total').textContent = res.summary.total;
  $('r-done').textContent = res.summary.done;
  $('r-error').textContent = res.summary.error;
  $('r-wait').textContent = res.summary.waiting + res.summary.running;
  const errors = res.jobs.filter(j => j.status === 'error');
  setHTML($('report-errors'),
    errors.length
      ? errors.map(j => `<tr><td>${escapeHtml(j.user1)}</td><td>${escapeHtml(j.user2 || '')}</td><td>${escapeHtml(j.error_msg || '')}</td><td>${j.exit_code ?? ''}</td></tr>`).join('')
      : `<tr><td colspan="4" class="muted" style="text-align:center; padding:24px">No errors</td></tr>`
  );
  setHTML($('report-all'),
    res.jobs.length
      ? res.jobs.map(j => `<tr>
          <td>${escapeHtml(j.user1)}</td>
          <td>${escapeHtml(j.user2 || '')}</td>
          <td><span class="badge ${j.status}"><span class="dot"></span>${j.status}</span></td>
          <td>${j.msgs_done}/${j.msgs_total || '?'}</td>
          <td>${j.started_at ? new Date(j.started_at + 'Z').toLocaleString() : ''}</td>
          <td>${j.ended_at ? new Date(j.ended_at + 'Z').toLocaleString() : ''}</td>
        </tr>`).join('')
      : `<tr><td colspan="6" class="muted" style="text-align:center; padding:24px">No jobs</td></tr>`
  );
}

function updateSettings() {
  // setting-imapsync-status is updated by polling already
}

function escapeHtml(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function flash(msg, bad) {
  const el = $('run-feedback');
  if (el) {
    el.textContent = msg;
    el.style.color = bad ? 'var(--red)' : 'var(--green)';
    setTimeout(() => { el.textContent = ''; }, 4000);
  }
  console.log(msg);
}

document.addEventListener('click', (e) => {
  const act = e.target.closest('[data-act]');
  if (act) {
    const user = act.dataset.user;
    const a = act.dataset.act;
    if (a === 'del') deleteAccount(user);
    else if (a === 'stop') stopOne(user);
    else if (a === 'relaunch') relaunchOne(user);
    else if (a === 'viewlog') viewLog(user);
    return;
  }
  const nav = e.target.closest('.nav-item[data-page]');
  if (nav) { goToPage(nav.dataset.page); return; }
  const goto = e.target.closest('[data-goto]');
  if (goto) { goToPage(goto.dataset.goto); return; }
  const sub = e.target.closest('.subtab[data-filter]');
  if (sub) {
    document.querySelectorAll('#dash-subtabs .subtab').forEach(x => x.classList.remove('active'));
    sub.classList.add('active');
    state.filter = sub.dataset.filter;
    renderDashboard();
    return;
  }
});

document.addEventListener('DOMContentLoaded', () => {
  $('btn-stop-all').onclick = stopAll;
  $('btn-stop-all-2').onclick = stopAll;
  $('btn-save-config').onclick = saveConfig;
  $('btn-test-config').onclick = () => testConnection('test-result');
  $('btn-dash-test').onclick = () => testConnection('dash-test-result');
  $('btn-toggle-add').onclick = () => $('add-acc').classList.toggle('hidden');
  $('btn-toggle-import').onclick = () => $('import-block').classList.toggle('hidden');
  $('btn-clear-accounts').onclick = clearAccounts;
  $('btn-add-account').onclick = addAccount;
  $('btn-import-csv').onclick = importCsv;
  $('btn-start-real').onclick = () => startMigration(false);
  $('btn-start-dry').onclick = () => startMigration(true);
  $('btn-log-refresh').onclick = loadLog;
  $('btn-report-refresh').onclick = loadReport;
  $('btn-relaunch-errors').onclick = relaunchErrors;
  $('btn-go-run').onclick = () => goToPage('run');
  $('btn-help').onclick = () => $('help-modal').classList.remove('hidden');
  $('btn-help-close').onclick = () => $('help-modal').classList.add('hidden');
  $('help-modal').addEventListener('click', (e) => {
    if (e.target === $('help-modal')) $('help-modal').classList.add('hidden');
  });
  $('acc-search').addEventListener('input', renderAccounts);
  $('log-user').addEventListener('change', loadLog);
  $('log-only-err').addEventListener('change', renderLog);

  (async () => {
    await loadConfig();
    await loadAccounts();
    await pollStatus();
    setInterval(pollStatus, 2000);
  })();
});
