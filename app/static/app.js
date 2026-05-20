/* ── State ───────────────────────────────────────────────────────────────────── */
let allMacs = [];
let allSsids = [];          // [{name, description}]
let editMac = null;
let pendingDeleteMac = null;
let activeSsidFilter = null;
let selectedMacs = new Set();
let sortCol = 'added_at';
let sortDir = 'desc';

/* ── Helpers ─────────────────────────────────────────────────────────────────── */
function formatMac(raw) {
  // aabbccddeeff → AA:BB:CC:DD:EE:FF
  const m = raw.replace(/[:\-]/g, '').toUpperCase();
  return m.match(/.{2}/g)?.join(':') ?? raw;
}

function formatDate(iso) {
  if (!iso) return '–';
  const d = new Date(iso.replace(' ', 'T') + 'Z');
  return d.toLocaleDateString('en-US', { day: '2-digit', month: '2-digit', year: 'numeric' })
    + ' ' + d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' });
}

function escHtml(str) {
  if (!str) return '';
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

async function api(method, path, body) {
  const opts = {
    method,
    headers: { 'Content-Type': 'application/json' },
  };
  if (body !== undefined) opts.body = JSON.stringify(body);
  const res = await fetch(path, opts);
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
  return data;
}

/* ── Load & Render ───────────────────────────────────────────────────────────── */
async function loadSsids() {
  try {
    allSsids = await api('GET', '/api/ssids');
  } catch (_) { allSsids = []; }
  renderFilterBar();
}

async function loadMacs() {
  try {
    allMacs = await api('GET', '/api/macs');
    renderFilterBar();
    applyFilter();
    document.getElementById('stat-total').textContent = allMacs.length;
  } catch (err) {
    document.getElementById('table-body').innerHTML =
      `<tr class="empty-row"><td colspan="8">Error loading: ${escHtml(err.message)}</td></tr>`;
  }
}

function renderSsidChips(ssids) {
  if (!ssids?.length) return '<span style="color:var(--gray-400)">–</span>';
  return ssids.map(s => `<span class="ssid-chip">${escHtml(s)}</span>`).join('');
}

function renderTable(rows) {
  const body = document.getElementById('table-body');
  if (!rows.length) {
    body.innerHTML = '<tr class="empty-row"><td colspan="9">No MAC addresses found.</td></tr>';
    return;
  }
  body.innerHTML = rows.map(r => `
    <tr class="${selectedMacs.has(r.mac) ? 'selected' : ''}">
      <td class="col-check">
        <input type="checkbox" ${selectedMacs.has(r.mac) ? 'checked' : ''}
               onchange="toggleRow('${escHtml(r.mac)}', this.checked)">
      </td>
      <td>
        <span class="mac-mono">${escHtml(formatMac(r.mac))}</span>
        ${r.vendor ? `<div class="mac-vendor">${escHtml(r.vendor)}</div>` : ''}
      </td>
      <td>${escHtml(r.label ?? '–')}</td>
      <td>${r.device_type ? `<span class="device-badge">${escHtml(r.device_type)}</span>` : '–'}</td>
      <td>${renderSsidChips(r.ssids)}</td>
      <td>${escHtml(r.added_by ?? '–')}</td>
      <td>${formatDate(r.added_at)}</td>
      <td>${r.last_seen ? formatDate(r.last_seen) : '<span style="color:var(--gray-400)">–</span>'}</td>
      <td>
        <div class="row-actions">
          <button class="btn-icon" title="Edit" onclick="openEditModal('${escHtml(r.mac)}')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>
              <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>
            </svg>
          </button>
          <button class="btn-icon delete" title="Remove" onclick="openDeleteModal('${escHtml(r.mac)}', '${escHtml(r.label ?? r.mac)}')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14H6L5 6"/>
              <path d="M10 11v6"/><path d="M14 11v6"/>
              <path d="M9 6V4h6v2"/>
            </svg>
          </button>
        </div>
      </td>
    </tr>
  `).join('');
  updateSelectAllCheckbox();
}

/* ── SSID filter ─────────────────────────────────────────────────────────────── */
function renderFilterBar() {
  const bar = document.getElementById('ssid-filter-bar');
  if (!allSsids.length) { bar.style.display = 'none'; return; }
  bar.style.display = 'flex';
  bar.innerHTML = [
    `<button class="ssid-filter-btn ${activeSsidFilter === null ? 'active' : ''}" onclick="setSsidFilter(null)">All</button>`,
    ...allSsids.map(s =>
      `<button class="ssid-filter-btn ${activeSsidFilter === s.name ? 'active' : ''}" onclick="setSsidFilter('${escHtml(s.name)}')">${escHtml(s.name)}</button>`
    )
  ].join('');
}

function setSsidFilter(name) {
  activeSsidFilter = name;
  renderFilterBar();
  applyFilter();
}

function applyFilter() {
  const q = document.getElementById('search').value.toLowerCase().replace(/[:\-\s]/g, '');
  const filtered = allMacs.filter(r => {
    if (activeSsidFilter && !(r.ssids ?? []).includes(activeSsidFilter)) return false;
    if (!q) return true;
    return r.mac.includes(q) ||
      (r.label ?? '').toLowerCase().includes(q) ||
      (r.device_type ?? '').toLowerCase().includes(q) ||
      (r.ssids ?? []).some(s => s.toLowerCase().includes(q));
  });
  renderTable(sortRows(filtered));
  renderSortIndicators();
}

function filterTable() { applyFilter(); }

/* ── Sorting ─────────────────────────────────────────────────────────────────── */
function setSort(col) {
  if (sortCol === col) {
    sortDir = sortDir === 'asc' ? 'desc' : 'asc';
  } else {
    sortCol = col;
    sortDir = (col === 'last_seen' || col === 'added_at') ? 'desc' : 'asc';
  }
  applyFilter();
}

function sortRows(rows) {
  return [...rows].sort((a, b) => {
    let va = a[sortCol];
    let vb = b[sortCol];
    if (va == null && vb == null) return 0;
    if (va == null) return 1;
    if (vb == null) return -1;
    if (sortCol === 'added_at' || sortCol === 'last_seen') {
      va = new Date(va).getTime();
      vb = new Date(vb).getTime();
    } else {
      va = String(va).toLowerCase();
      vb = String(vb).toLowerCase();
    }
    if (va < vb) return sortDir === 'asc' ? -1 : 1;
    if (va > vb) return sortDir === 'asc' ? 1 : -1;
    return 0;
  });
}

function renderSortIndicators() {
  document.querySelectorAll('th[data-col]').forEach(th => {
    const col = th.dataset.col;
    const label = th.dataset.label;
    th.innerHTML = col === sortCol
      ? `${label}<span class="sort-arrow">${sortDir === 'asc' ? '↑' : '↓'}</span>`
      : label;
  });
}

/* ── Row selection ───────────────────────────────────────────────────────────── */
function toggleRow(mac, checked) {
  checked ? selectedMacs.add(mac) : selectedMacs.delete(mac);
  updateBulkBar();
  updateSelectAllCheckbox();
  document.querySelector(`tr input[onchange*="${mac}"]`)?.closest('tr')
    ?.classList.toggle('selected', checked);
}

function toggleSelectAll(checked) {
  const visibleMacs = [...document.querySelectorAll('#table-body input[type="checkbox"]')]
    .map(el => el.closest('tr').querySelector('input').getAttribute('onchange').match(/'([^']+)'/)?.[1])
    .filter(Boolean);
  visibleMacs.forEach(mac => checked ? selectedMacs.add(mac) : selectedMacs.delete(mac));
  applyFilter();
  updateBulkBar();
}

function clearSelection() {
  selectedMacs.clear();
  applyFilter();
  updateBulkBar();
}

function updateSelectAllCheckbox() {
  const boxes = [...document.querySelectorAll('#table-body input[type="checkbox"]')];
  const selectAll = document.getElementById('select-all');
  if (!selectAll || !boxes.length) return;
  const checkedCount = boxes.filter(b => b.checked).length;
  selectAll.checked = checkedCount === boxes.length;
  selectAll.indeterminate = checkedCount > 0 && checkedCount < boxes.length;
}

function updateBulkBar() {
  const bar = document.getElementById('bulk-bar');
  const count = selectedMacs.size;
  bar.style.display = count > 0 ? 'flex' : 'none';
  document.getElementById('bulk-bar-count').textContent =
    `${count} MAC${count !== 1 ? 's' : ''} selected`;
}

/* ── Bulk Delete ─────────────────────────────────────────────────────────────── */
function openBulkDeleteModal() {
  if (!selectedMacs.size) return;
  const n = selectedMacs.size;
  document.getElementById('bulk-delete-count').textContent =
    `${n} device${n !== 1 ? 's' : ''}`;
  openModal('bulk-delete-modal');
}

async function confirmBulkDelete() {
  try {
    const data = await api('POST', '/api/macs/bulk-delete', { macs: [...selectedMacs] });
    closeModal('bulk-delete-modal');
    clearSelection();
    await loadMacs();
  } catch (err) {
    alert('Error: ' + err.message);
  }
}

/* ── Bulk SSID update ────────────────────────────────────────────────────────── */
function openBulkSsidModal() {
  if (!selectedMacs.size) return;
  document.getElementById('bulk-ssid-count').textContent =
    `${selectedMacs.size} device${selectedMacs.size !== 1 ? 's' : ''}`;
  const container = document.getElementById('bulk-ssid-checks');
  container.innerHTML = allSsids.map(s => `
    <label>
      <input type="checkbox" name="bulk-ssid-check" value="${escHtml(s.name)}" checked>
      ${escHtml(s.name)}
    </label>
  `).join('');
  openModal('bulk-ssid-modal');
}

async function submitBulkSsids() {
  const ssids = [...document.querySelectorAll('#bulk-ssid-checks input:checked')].map(el => el.value);
  if (!ssids.length) { alert('At least one SSID must be selected.'); return; }
  try {
    const data = await api('POST', '/api/macs/bulk-ssids', { macs: [...selectedMacs], ssids });
    closeModal('bulk-ssid-modal');
    clearSelection();
    await loadMacs();
  } catch (err) {
    alert('Error: ' + err.message);
  }
}

/* ── Modal helpers ───────────────────────────────────────────────────────────── */
function openModal(id) {
  document.getElementById(id).classList.add('active');
}
function closeModal(id) {
  document.getElementById(id).classList.remove('active');
}

/* ── OUI Lookup ──────────────────────────────────────────────────────────────── */
let _ouiTimer = null;

async function lookupOui(value) {
  const hint = document.getElementById('oui-hint');
  const clean = value.replace(/[:\-.\s]/g, '');
  if (clean.length < 6) { hint.style.display = 'none'; return; }

  clearTimeout(_ouiTimer);
  _ouiTimer = setTimeout(async () => {
    try {
      const data = await api('GET', `/api/oui/${encodeURIComponent(clean)}`);
      if (data.vendor) {
        hint.textContent = '🏭 ' + data.vendor;
        hint.className = 'oui-hint';
      } else {
        hint.textContent = 'Unknown vendor';
        hint.className = 'oui-hint unknown';
      }
      hint.style.display = 'block';
    } catch (_) { hint.style.display = 'none'; }
  }, 300);
}

/* ── SSID checkbox helpers ────────────────────────────────────────────────────── */
function renderSsidCheckboxes(selected = []) {
  const container = document.getElementById('f-ssids');
  container.innerHTML = allSsids.map(s => `
    <label>
      <input type="checkbox" name="ssid" value="${escHtml(s.name)}"
        ${selected.includes(s.name) ? 'checked' : ''}>
      ${escHtml(s.name)}
    </label>
  `).join('');
}

function getSelectedSsids() {
  return [...document.querySelectorAll('#f-ssids input[type="checkbox"]:checked')]
    .map(el => el.value);
}

/* ── Add / Edit MAC ──────────────────────────────────────────────────────────── */
function openAddModal() {
  editMac = null;
  document.getElementById('modal-title').textContent = 'Add MAC Address';
  document.getElementById('mac-form').reset();
  document.getElementById('f-mac').disabled = false;
  document.getElementById('oui-hint').style.display = 'none';
  document.getElementById('form-error').style.display = 'none';
  document.getElementById('form-submit-btn').textContent = 'Add';
  renderSsidCheckboxes(allSsids.map(s => s.name));  // all checked by default
  openModal('mac-modal');
  document.getElementById('f-mac').focus();
}

async function openEditModal(mac) {
  try {
    const data = await api('GET', `/api/macs/${mac}`);
    editMac = mac;
    document.getElementById('modal-title').textContent = 'Edit MAC Address';
    document.getElementById('f-mac').value = formatMac(data.mac);
    document.getElementById('f-mac').disabled = true;
    document.getElementById('f-label').value = data.label ?? '';
    document.getElementById('f-type').value = data.device_type ?? '';
    document.getElementById('f-comment').value = data.comment ?? '';
    document.getElementById('form-error').style.display = 'none';
    renderSsidCheckboxes(data.ssids ?? []);
    lookupOui(data.mac);
    document.getElementById('form-submit-btn').textContent = 'Save';
    openModal('mac-modal');
    document.getElementById('f-label').focus();
  } catch (err) {
    alert('Error: ' + err.message);
  }
}

async function submitMacForm(event) {
  event.preventDefault();
  const errBox = document.getElementById('form-error');
  errBox.style.display = 'none';

  const ssids = getSelectedSsids();
  if (!ssids.length) {
    errBox.textContent = 'At least one SSID must be selected.';
    errBox.style.display = 'block';
    return;
  }

  const payload = {
    mac:         document.getElementById('f-mac').value.trim(),
    label:       document.getElementById('f-label').value.trim(),
    device_type: document.getElementById('f-type').value || null,
    comment:     document.getElementById('f-comment').value.trim() || null,
    ssids,
  };

  try {
    if (editMac) {
      await api('PUT', `/api/macs/${editMac}`, payload);
    } else {
      await api('POST', '/api/macs', payload);
    }
    closeModal('mac-modal');
    await loadMacs();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.style.display = 'block';
  }
}

/* ── Delete ──────────────────────────────────────────────────────────────────── */
function openDeleteModal(mac, label) {
  pendingDeleteMac = mac;
  document.getElementById('delete-mac-display').textContent = `${formatMac(mac)} (${label})`;
  openModal('delete-modal');
}

async function confirmDelete() {
  if (!pendingDeleteMac) return;
  try {
    await api('DELETE', `/api/macs/${pendingDeleteMac}`);
    closeModal('delete-modal');
    pendingDeleteMac = null;
    await loadMacs();
  } catch (err) {
    alert('Error deleting: ' + err.message);
  }
}

/* ── Audit Log ───────────────────────────────────────────────────────────────── */
async function showAuditLog() {
  openModal('audit-modal');
  const body = document.getElementById('audit-body');
  body.innerHTML = '<tr class="empty-row"><td colspan="5">Loading…</td></tr>';
  try {
    const rows = await api('GET', '/api/audit');
    if (!rows.length) {
      body.innerHTML = '<tr class="empty-row"><td colspan="5">No entries found.</td></tr>';
      return;
    }
    const actionClass = a => ({ ADD: 'action-add', DELETE: 'action-delete', UPDATE: 'action-update', IMPORT: 'action-import' }[a] ?? '');
    const actionLabel = a => ({ ADD: 'Added', DELETE: 'Deleted', UPDATE: 'Updated', IMPORT: 'Import' }[a] ?? a);
    body.innerHTML = rows.map(r => `
      <tr>
        <td>${formatDate(r.timestamp)}</td>
        <td><span class="${actionClass(r.action)}">${actionLabel(r.action)}</span></td>
        <td><span class="mac-mono">${escHtml(formatMac(r.mac))}</span></td>
        <td>${escHtml(r.performed_by ?? '–')}</td>
        <td>${escHtml(r.details ?? '–')}</td>
      </tr>
    `).join('');
  } catch (err) {
    body.innerHTML = `<tr class="empty-row"><td colspan="5">Error: ${escHtml(err.message)}</td></tr>`;
  }
}

/* ── Export CSV ──────────────────────────────────────────────────────────────── */
function exportCSV() {
  window.location.href = '/api/export/csv';
}

/* ── SSID Manager ────────────────────────────────────────────────────────────── */
let renamingSsid = null;

function renderSsidManagerList() {
  const container = document.getElementById('ssid-manager-list');
  if (!allSsids.length) {
    container.innerHTML = '<p style="padding:12px 20px;color:var(--gray-500);font-size:13px;">No SSIDs configured.</p>';
    return;
  }
  container.innerHTML = allSsids.map(s => `
    <div class="ssid-manager-row">
      <span class="ssid-manager-name">${escHtml(s.name)}</span>
      <div class="row-actions">
        <button class="btn-icon" title="Rename" onclick="openRenameSsid('${escHtml(s.name)}')">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>
            <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>
          </svg>
        </button>
        <button class="btn-icon delete" title="Delete" onclick="deleteSsid('${escHtml(s.name)}')">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14H6L5 6"/>
            <path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4h6v2"/>
          </svg>
        </button>
      </div>
    </div>
  `).join('');
}

async function showSsidManager() {
  await loadSsids();
  renderSsidManagerList();
  document.getElementById('new-ssid-input').value = '';
  openModal('ssid-modal');
  document.getElementById('new-ssid-input').focus();
}

async function addSsid() {
  const input = document.getElementById('new-ssid-input');
  const name = input.value.trim();
  if (!name) return;
  try {
    await api('POST', '/api/ssids', { name });
    input.value = '';
    await loadSsids();
    renderSsidManagerList();
    renderSsidCheckboxes(getSelectedSsids());
    renderBulkSsidCheckboxes(getBulkSelectedSsids());
  } catch (err) {
    alert('Error: ' + err.message);
  }
}

function openRenameSsid(name) {
  renamingSsid = name;
  const input = document.getElementById('rename-ssid-input');
  input.value = name;
  openModal('ssid-rename-modal');
  input.select();
}

async function confirmRenameSsid() {
  const newName = document.getElementById('rename-ssid-input').value.trim();
  if (!newName || !renamingSsid) return;
  try {
    await api('PATCH', `/api/ssids/${encodeURIComponent(renamingSsid)}`, { name: newName });
    closeModal('ssid-rename-modal');
    renamingSsid = null;
    await loadSsids();
    renderSsidManagerList();
    await loadMacs();
  } catch (err) {
    alert('Error: ' + err.message);
  }
}

async function deleteSsid(name) {
  if (!confirm(`Delete SSID "${name}"? All devices will lose access to this network.`)) return;
  try {
    await api('DELETE', `/api/ssids/${encodeURIComponent(name)}`);
    await loadSsids();
    renderSsidManagerList();
    await loadMacs();
  } catch (err) {
    alert('Error: ' + err.message);
  }
}

/* ── Bulk Text Import ────────────────────────────────────────────────────────── */
function renderBulkSsidCheckboxes(selected) {
  const container = document.getElementById('bulk-ssids');
  container.innerHTML = allSsids.map(s => `
    <label>
      <input type="checkbox" name="bulk-ssid" value="${escHtml(s.name)}"
        ${selected.includes(s.name) ? 'checked' : ''}>
      ${escHtml(s.name)}
    </label>
  `).join('');
}

function getBulkSelectedSsids() {
  return [...document.querySelectorAll('#bulk-ssids input[type="checkbox"]:checked')]
    .map(el => el.value);
}

function openBulk() {
  document.getElementById('bulk-text').value = '';
  document.getElementById('bulk-result').style.display = 'none';
  renderBulkSsidCheckboxes(allSsids.map(s => s.name));
  openModal('bulk-modal');
  document.getElementById('bulk-text').focus();
}

async function submitBulk() {
  const text = document.getElementById('bulk-text').value.trim();
  const ssids = getBulkSelectedSsids();
  const resultBox = document.getElementById('bulk-result');
  resultBox.style.display = 'none';

  if (!text) { alert('Please enter at least one MAC address.'); return; }
  if (!ssids.length) { alert('At least one SSID must be selected.'); return; }

  try {
    const data = await api('POST', '/api/import/bulk', { text, ssids });
    let msg = `✓ ${data.added} added, ${data.updated} updated (SSIDs).`;
    if (data.errors?.length) msg += '\n\nErrors:\n' + data.errors.join('\n');

    resultBox.className = 'import-result ' + (data.errors?.length ? 'error' : 'success');
    resultBox.style.whiteSpace = 'pre-wrap';
    resultBox.textContent = msg;
    resultBox.style.display = 'block';

    await loadMacs();
  } catch (err) {
    resultBox.className = 'import-result error';
    resultBox.textContent = 'Error: ' + err.message;
    resultBox.style.display = 'block';
  }
}

/* ── Import CSV ──────────────────────────────────────────────────────────────── */
function openImport() {
  document.getElementById('import-file').value = '';
  document.getElementById('import-result').style.display = 'none';
  openModal('import-modal');
}

async function submitImport() {
  const file = document.getElementById('import-file').files[0];
  const resultBox = document.getElementById('import-result');
  resultBox.style.display = 'none';

  if (!file) { alert('Please select a CSV file.'); return; }

  const form = new FormData();
  form.append('file', file);

  try {
    const res = await fetch('/api/import/csv', { method: 'POST', body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? `Error ${res.status}`);

    let msg = `✓ ${data.added} added, ${data.updated} updated (SSIDs).`;
    if (data.errors?.length) msg += '\n\nErrors:\n' + data.errors.join('\n');

    resultBox.className = 'import-result ' + (data.errors?.length ? 'error' : 'success');
    resultBox.style.whiteSpace = 'pre-wrap';
    resultBox.textContent = msg;
    resultBox.style.display = 'block';

    await loadMacs();
  } catch (err) {
    resultBox.className = 'import-result error';
    resultBox.textContent = 'Error: ' + err.message;
    resultBox.style.display = 'block';
  }
}

/* ── Init ────────────────────────────────────────────────────────────────────── */
(async () => {
  try {
    const me = await api('GET', '/api/me');
    document.getElementById('current-user').textContent = me.username;
  } catch (_) {}
  await loadSsids();
  await loadMacs();
})();
