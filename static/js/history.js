/**
 * history.js — Session history and audit log loaders.
 */

function loadHistory() {
  const base = window.API_BASE || '';
  fetch(base + '/api/history')
    .then(r => r.json())
    .then(sessions => {
      const tbody = document.getElementById('historyBody');
      if (!sessions.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="empty-row">No sessions yet.</td></tr>';
        return;
      }
      tbody.innerHTML = sessions.map(s => `
        <tr>
          <td style="font-family:var(--font-mono);color:var(--accent-indigo)">#${s.id}</td>
          <td style="color:var(--text-muted);white-space:nowrap">${formatDate(s.created_at)}</td>
          <td style="max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${escHtml(s.original_prompt)}">
            ${escHtml((s.original_prompt || '').substring(0, 80))}…
          </td>
          <td style="font-family:var(--font-mono);color:var(--accent-cyan)">${s.entity_count ?? 0}</td>
          <td style="font-family:var(--font-mono);color:var(--accent-indigo)">${s.token_count ?? 0}</td>
          <td><span class="status-badge ${s.status}">${s.status}</span></td>
          <td>
            <button class="link-btn" onclick="viewSession(${s.id})">View</button>
          </td>
        </tr>
      `).join('');
    })
    .catch(() => showToast('Failed to load history.', 'error'));
}

function viewSession(id) {
  const base = window.API_BASE || '';
  fetch(base + `/api/session/${id}`)
    .then(r => r.json())
    .then(s => {
      document.getElementById('modalTitle').textContent = `Session #${s.id}`;

      const tokenRows = (s.token_maps || []).map(tm => `
        <tr>
          <td style="color:var(--accent-indigo);font-family:var(--font-mono)">${escHtml(tm.token)}</td>
          <td style="font-family:var(--font-mono)">${escHtml(tm.original_value)}</td>
          <td>${escHtml(tm.entity_type)}</td>
          <td style="color:var(--text-muted)">${escHtml(tm.detection_layer)}</td>
        </tr>
      `).join('');

      document.getElementById('modalBody').innerHTML = `
        <div class="modal-section">
          <div class="modal-section-title">Original Prompt</div>
          <div class="modal-text">${escHtml(s.original_prompt)}</div>
        </div>
        <div class="modal-section">
          <div class="modal-section-title">Vaulted Prompt</div>
          <div class="modal-text">${escHtml(s.protected_prompt || '–')}</div>
        </div>
        <div class="modal-section">
          <div class="modal-section-title">Final Response</div>
          <div class="modal-text">${escHtml(s.final_response || '–')}</div>
        </div>
        ${tokenRows ? `
        <div class="modal-section">
          <div class="modal-section-title">Token Map (${s.token_maps.length} entries)</div>
          <table class="token-table">
            <thead><tr><th>Token</th><th>Original</th><th>Type</th><th>Layer</th></tr></thead>
            <tbody>${tokenRows}</tbody>
          </table>
        </div>` : ''}
      `;

      document.getElementById('sessionModal').classList.remove('hidden');
    })
    .catch(() => showToast('Failed to load session.', 'error'));
}

function closeModal() {
  document.getElementById('sessionModal').classList.add('hidden');
}

function loadAudit() {
  const base = window.API_BASE || '';
  fetch(base + '/api/audit?limit=100')
    .then(r => r.json())
    .then(logs => {
      const tbody = document.getElementById('auditBody');
      if (!logs.length) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-row">No audit entries yet.</td></tr>';
        return;
      }
      tbody.innerHTML = logs.map(log => {
        let preview = '';
        try {
          const p = JSON.parse(log.payload || '{}');
          preview = Object.entries(p).slice(0,2).map(([k,v]) =>
            `${k}: ${String(v).substring(0,40)}`).join(', ');
        } catch { preview = (log.payload || '').substring(0, 60); }

        return `
          <tr>
            <td style="font-family:var(--font-mono);color:var(--text-muted)">${log.id}</td>
            <td style="font-family:var(--font-mono);color:var(--accent-indigo)">${log.session_id ?? '–'}</td>
            <td><span class="badge badge-semantic">${escHtml(log.event_type)}</span></td>
            <td style="color:var(--text-muted);font-size:11px;max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escHtml(preview)}</td>
            <td style="color:var(--text-muted);white-space:nowrap;font-size:11px">${formatDate(log.created_at)}</td>
          </tr>
        `;
      }).join('');
    })
    .catch(() => showToast('Failed to load audit log.', 'error'));
}

function formatDate(iso) {
  if (!iso) return '–';
  try {
    const d = new Date(iso);
    return d.toLocaleString('en-IN', {
      month: 'short', day: 'numeric',
      hour: '2-digit', minute: '2-digit', second: '2-digit',
    });
  } catch { return iso; }
}
