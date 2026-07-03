// Determine backend URL
// Falls back to localhost:5000 when loaded via file:/// or a different dev server port.
const API_BASE = (
  window.location.protocol === 'file:' ||
  (window.location.port && window.location.port !== '5000')
) ? 'http://localhost:5000' : '';

window.API_BASE = API_BASE;

let socket = null;

// ── Socket.IO loading ─────────────────────────────────────────────────────────

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${src}"]`);
    if (existing) { resolve(); return; }
    const script = document.createElement('script');
    script.src = src;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error(`Failed to load ${src}`));
    document.head.appendChild(script);
  });
}

async function ensureSocketClient() {
  if (window.io) return window.io;
  const sources = [
    'https://cdn.socket.io/4.7.5/socket.io.min.js',
  ];
  for (const src of sources) {
    try {
      await loadScript(src);
      if (window.io) return window.io;
    } catch (_) { /* try next */ }
  }
  throw new Error('Socket.IO client could not be loaded.');
}

// ── Socket event registration ─────────────────────────────────────────────────

function registerSocketHandlers() {
  socket.on('connect', () => {
    setWsStatus('connected', 'Gateway Connected');
    addEvent('sentinel', 'WebSocket connected to Anaxion Gateway');
    loadStats();
  });

  socket.on('disconnect', () => {
    setWsStatus('disconnected', 'Disconnected');
    addEvent('disconnected', 'WebSocket disconnected');
  });

  socket.on('connect_error', () => {
    setWsStatus('disconnected', 'Connection Error');
  });

  socket.on('pipeline:prompt_received', data => {
    addEvent('prompt', `Prompt received — Session #${data.session_id}`);
    setTimelineStep('prompt', 'complete', `Session #${data.session_id}`);
    updateOriginalPanel(data.prompt);
    setProcessingLabel('Sentinel accepted request. Shield is scoring risk…');
  });

  socket.on('governance:sentinel', data => {
    addEvent('sentinel', `Sentinel → route: ${data.route} | policy: ${data.policy}`);
  });

  socket.on('governance:shield', data => {
    // risk_score is always 0–100 from the backend
    const risk = Number(data.risk_score) || 0;
    addEvent('shield', `Shield risk: ${risk.toFixed(1)} — ${data.action}`);
    setRiskScore(risk);
    if (data.action === 'reject' || data.action === 'restrict') {
      setProcessingLabel(`Shield ${data.action}ed the request: ${data.policy_reason || ''}`);
    } else {
      setProcessingLabel('Vault is scanning locally before any LLM call…');
    }
  });

  socket.on('governance:vault', data => {
    addEvent('vault', `Vault: ${data.entity_count} entities → ${data.token_count} tokens`);
  });

  socket.on('governance:lens', data => {
    addEvent('lens', `Lens trace: ${data.elapsed_ms} ms | route: ${data.route}`);
  });

  socket.on('governance:forge', data => {
    addEvent('forge', `Forge quality gate: ${data.passed ? '✓ passed' : '⚠ review'}`);
  });

  socket.on('governance:compass', data => {
    addEvent('compass', `Compass: ${(data.controls || []).length} controls logged`);
  });

  socket.on('pipeline:layer_regex', data => {
    addEvent('regex', `Regex: ${data.count} entities`);
    setTimelineStep('regex', 'running', `${data.count} found`);
    if (data.entities && data.entities.length) appendEntityLayer(data.entities, 'regex');
    setPanelStatus('entities', 'running');
    setTimeout(() => setTimelineStep('regex', 'complete', `${data.count} found`), 200);
    setProcessingLabel('Vault: running spaCy NER…');
  });

  socket.on('pipeline:layer_spacy', data => {
    addEvent('spacy', `spaCy NER: ${data.count} entities`);
    setTimelineStep('spacy', 'running', `${data.count} found`);
    if (data.entities && data.entities.length) appendEntityLayer(data.entities, 'spacy');
    setTimeout(() => setTimelineStep('spacy', 'complete', `${data.count} found`), 200);
    setProcessingLabel('Vault: running semantic similarity…');
  });

  socket.on('pipeline:layer_semantic', data => {
    addEvent('semantic', `Semantic: ${data.count} entities`);
    setTimelineStep('semantic', 'running', `${data.count} found`);
    if (data.entities && data.entities.length) appendEntityLayer(data.entities, 'semantic');
    setTimeout(() => setTimelineStep('semantic', 'complete', `${data.count} found`), 200);
    setProcessingLabel('Vault: running ML classification…');
  });

  socket.on('pipeline:ml_classification', data => {
    const n = (data.classifications || []).length;
    addEvent('ml', `ML classified ${n} entities`);
    setTimelineStep('ml', 'running', 'Classifying…');
    setTimeout(() => setTimelineStep('ml', 'complete', `${n} classified`), 300);
    setProcessingLabel('Pre-LLM check…');
  });

  socket.on('pipeline:layer_llm', data => {
    addEvent('llm', data.note || `Pre-LLM check: ${data.count} entities`);
    setTimelineStep('llmDetect', 'complete', 'Raw LLM discovery skipped');
    setProcessingLabel('Merging entity sets…');
  });

  socket.on('pipeline:entities_detected', data => {
    addEvent('merge', `Entity merge complete: ${data.total} total`);
    setTimelineStep('merge', 'complete', `${data.total} entities`);
    finalizeEntityPanel(data.entities || []);
    setProcessingLabel('Tokenizing…');
  });

  socket.on('pipeline:tokenization_complete', data => {
    const n = (data.token_map || []).length;
    addEvent('tokenize', `Tokenization done — ${n} tokens`);
    setTimelineStep('tokenize', 'complete', `${n} tokens`);
    updateTokenPanel(data.token_map);
    updateProtectedPanel(data.protected_prompt);
    setProcessingLabel('Sending vaulted prompt to LLM…');
  });

  socket.on('pipeline:sent_to_llm', data => {
    addEvent('send', 'Vaulted prompt sent to LLM');
    setTimelineStep('send', 'complete', 'Sent');
    updateSentPanel(data.protected_prompt);
    setTimelineStep('raw', 'running', 'Awaiting response…');
    setProcessingLabel('Waiting for LLM response…');
  });

  socket.on('pipeline:raw_response', data => {
    addEvent('raw', 'Raw LLM response received');
    setTimelineStep('raw', 'complete', 'Received');
    updateRawPanel(data.raw_response);
    window._lastRawResponse = data.raw_response;
    setTimelineStep('restore', 'running', 'Restoring tokens…');
    setProcessingLabel('Restoring original values…');
  });

  socket.on('pipeline:restoration_started', data => {
    addEvent('restore-start', `Restoration started — ${(data.token_map || []).length} tokens`);
  });

  socket.on('pipeline:final_response', data => {
    addEvent('final', 'Final response ready — tokens fully restored');
    setTimelineStep('restore', 'complete', 'Done');
    setTimelineStep('final', 'complete', 'Delivered');
    updateRestorePanel(window._lastRawResponse || '', data.restoration_steps || []);
    updateRestoreAfter(data.final_response);
    updateFinalPanel(data.final_response, data.session_id);
    setProcessingLabel('Saving audit record…');
  });

  socket.on('pipeline:audit_saved', data => {
    addEvent('audit', `Audit saved — Session #${data.session_id}`);
    setTimelineStep('audit', 'complete', 'Saved');
    setSubmitBusy(false);
    setProcessingLabel('');
    showToast('Pipeline complete!', 'success');
    loadStats();
  });

  socket.on('pipeline:monitor_warning', data => {
    addEvent('shield', `⚠ Elevated risk (${data.risk_score}) — monitoring mode`);
    showToast(`Risk elevated (${data.risk_score}/100). Proceeding with monitoring.`, 'info');
  });

  socket.on('pipeline:error', data => {
    addEvent('error', `Pipeline error: ${data.error}`);
    setSubmitBusy(false);
    setProcessingLabel('');
    showToast(`Error: ${data.error}`, 'error');
  });

  socket.on('feedback:stored', data => {
    addEvent('feedback', `Feedback stored (ID #${data.feedback_id})`);
    loadStats();
  });

  socket.on('model:retrain_complete', data => {
    handleRetrainComplete(data);
    const btn = document.getElementById('retrainBtn');
    const status = document.getElementById('retrainStatus');
    if (btn) btn.disabled = false;
    if (status) status.classList.add('hidden');
  });

  socket.on('model:retrain_error', data => {
    addEvent('model-error', `Retrain failed: ${data.error}`);
    const btn = document.getElementById('retrainBtn');
    const status = document.getElementById('retrainStatus');
    if (btn) btn.disabled = false;
    if (status) status.classList.add('hidden');
    showToast(`Retrain error: ${data.error}`, 'error');
  });
}

async function initSocket() {
  try {
    await ensureSocketClient();
    socket = io(API_BASE, { transports: ['websocket', 'polling'] });
    registerSocketHandlers();
  } catch (err) {
    setWsStatus('disconnected', 'Live Feed Unavailable');
    addEvent('warn', 'Live pipeline updates unavailable. The API still works (polling mode).');
  }
}

// ── Submit / Clear ────────────────────────────────────────────────────────────

async function submitPrompt() {
  const promptEl = document.getElementById('promptInput');
  if (!promptEl) return;
  const prompt = promptEl.value.trim();
  if (!prompt) {
    showToast('Please enter a prompt first.', 'error');
    return;
  }

  resetAllPanels();
  resetTimeline();
  setSubmitBusy(true);
  setProcessingLabel('Initializing pipeline…');

  const feed = document.getElementById('eventFeed');
  if (feed) feed.innerHTML = '';
  updateCounts();

  try {
    const response = await fetch(API_BASE + '/api/submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt }),
    });

    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      throw new Error(err.error || `Server returned ${response.status}`);
    }

    const data = await response.json();
    if (data && data.session_id) {
      window._currentSessionId = data.session_id;
      // Fall back to polling if WebSocket isn't connected
      if (!socket || !socket.connected) {
        startSessionPolling(data.session_id);
      }
    }
  } catch (err) {
    showToast(`Failed to reach server: ${err.message}`, 'error');
    setSubmitBusy(false);
    setProcessingLabel('');
  }
}

function clearAll() {
  const promptEl = document.getElementById('promptInput');
  if (promptEl) promptEl.value = '';
  updateCounts();
  resetAllPanels();
  resetTimeline();
  const feed = document.getElementById('eventFeed');
  if (feed) feed.innerHTML = '<div class="event-item idle-msg">Waiting for pipeline activity…</div>';
  const pi = document.getElementById('processingIndicator');
  if (pi) pi.classList.add('hidden');
  window._lastRawResponse = null;
  setRiskScore(null);
}

// ── ML Model retraining ───────────────────────────────────────────────────────

function triggerRetrain() {
  const btn    = document.getElementById('retrainBtn');
  const status = document.getElementById('retrainStatus');
  if (btn)    btn.disabled = true;
  if (status) status.classList.remove('hidden');
  addEvent('train', 'Model retraining started…');

  fetch(API_BASE + '/api/retrain', { method: 'POST' })
    .then(async response => {
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || `Server returned ${response.status}`);
      if (data.metrics) handleRetrainComplete(data.metrics);
    })
    .catch(err => showToast(`Retrain error: ${err.message}`, 'error'))
    .finally(() => {
      if (btn)    btn.disabled = false;
      if (status) status.classList.add('hidden');
    });
}

function handleRetrainComplete(data) {
  const key = [data.accuracy, data.precision, data.recall, data.f1, data.samples, data.classes].join('|');
  if (window._lastRetrainResultKey === key) return;
  window._lastRetrainResultKey = key;
  showRetrainMetrics(data);
  addEvent('model', `Model retrained — Accuracy: ${(data.accuracy * 100).toFixed(1)}%`);
  showToast(`Retraining complete — F1: ${(data.f1 * 100).toFixed(1)}%`, 'success');
}

function showRetrainMetrics(data) {
  const fmt = v => (v !== null && v !== undefined) ? (v * 100).toFixed(1) + '%' : '–';
  const set = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
  set('m-accuracy',  fmt(data.accuracy));
  set('m-precision', fmt(data.precision));
  set('m-recall',    fmt(data.recall));
  set('m-f1',        fmt(data.f1));

  const meta = document.getElementById('modelMeta');
  if (meta) meta.textContent = `Trained on ${data.samples} samples across ${data.classes} classes`;

  if (data.report) {
    const box = document.getElementById('reportBox');
    if (box) { box.textContent = data.report; box.classList.remove('hidden'); }
  }
}

// ── Risk score display ────────────────────────────────────────────────────────
// risk_score from backend is ALWAYS 0–100. No conversion needed.

function setRiskScore(value) {
  const chip = document.getElementById('riskChip');
  const val  = document.getElementById('riskVal');
  if (!chip || !val) return;

  if (value === null || value === undefined || value === '') {
    val.textContent = '–';
    chip.className = 'metric-chip risk-chip';
    return;
  }

  const score = Number(value);
  if (Number.isNaN(score)) {
    val.textContent = String(value);
    chip.className = 'metric-chip risk-chip';
    return;
  }

  // score is already 0–100
  const pct = Math.round(Math.max(0, Math.min(100, score)));
  val.textContent = `${pct}%`;
  chip.className = 'metric-chip risk-chip';
  if (pct <= 39)      chip.classList.add('low');
  else if (pct <= 50) chip.classList.add('medium');
  else if (pct <= 75) chip.classList.add('high');
  else                chip.classList.add('critical');
}

// ── Polling fallback (when WebSocket is unavailable) ─────────────────────────

function startSessionPolling(sessionId) {
  if (!sessionId) return;
  if (window._pollTimer) clearInterval(window._pollTimer);

  window._pollSessionId = sessionId;
  window._pollState     = { seenAudit: 0, completed: false };
  setWsStatus('disconnected', 'Polling Updates');
  addEvent('poll', `Polling session #${sessionId} for updates`);

  const tick = () => {
    fetch(API_BASE + `/api/session/${sessionId}`)
      .then(r => r.json())
      .then(session => {
        if (!session || session.error) return;
        if (session.original_prompt) updateOriginalPanel(session.original_prompt);

        const logs = session.audit_logs || [];
        const seen = (window._pollState || {}).seenAudit || 0;
        if (logs.length > seen) {
          logs.slice(seen).forEach(log => applyPollingAuditEvent(session, log));
          window._pollState.seenAudit = logs.length;
        }

        if (['complete', 'blocked'].includes(session.status) && !window._pollState.completed) {
          completePollingSession(session);
          window._pollState.completed = true;
          clearInterval(window._pollTimer);
          window._pollTimer = null;
        }

        if (session.status === 'error') {
          setSubmitBusy(false);
          showToast('Pipeline error. Check the audit log for details.', 'error');
          clearInterval(window._pollTimer);
          window._pollTimer = null;
        }
      })
      .catch(() => {});
  };

  tick();
  window._pollTimer = setInterval(tick, 1200);
}

function applyPollingAuditEvent(session, log) {
  const payload = safeJsonParse(log.payload);
  addEvent('audit', log.event_type);

  if (log.event_type === 'shield_prompt_defense' && payload.risk_score !== undefined) {
    setRiskScore(Number(payload.risk_score));
  }

  if (log.event_type === 'sent_to_llm' && payload.protected_prompt) {
    updateSentPanel(payload.protected_prompt);
    updateProtectedPanel(payload.protected_prompt);
    setTimelineStep('send', 'complete', 'Sent');
    setTimelineStep('raw', 'running', 'Awaiting response…');
  }

  if (log.event_type === 'raw_response_received' && payload.raw_response) {
    updateRawPanel(payload.raw_response);
    window._lastRawResponse = payload.raw_response;
    setTimelineStep('raw', 'complete', 'Received');
    setTimelineStep('restore', 'running', 'Restoring tokens…');
  }

  if (log.event_type === 'tokenization_complete') {
    const tc = payload.token_count || (session.token_maps || []).length || 0;
    setTimelineStep('tokenize', 'complete', `${tc} tokens`);
  }

  if (log.event_type === 'entities_detected') {
    const entities = (session.token_maps || []).map(tm => ({
      value: tm.original_value,
      type:  tm.entity_type,
      layer: tm.detection_layer,
    }));
    finalizeEntityPanel(entities);
    setTimelineStep('merge', 'complete', `${payload.count || entities.length} entities`);
  }
}

function completePollingSession(session) {
  const entities  = (session.token_maps || []).map(tm => ({
    value: tm.original_value,
    type:  tm.entity_type,
    layer: tm.detection_layer,
  }));
  const tokenMap = (session.token_maps || []).map(tm => ({
    token:          tm.token,
    original_value: tm.original_value,
    type:           tm.entity_type,
    layer:          tm.detection_layer,
  }));

  finalizeEntityPanel(entities);
  updateTokenPanel(tokenMap);
  if (session.protected_prompt) updateProtectedPanel(session.protected_prompt);
  if (session.raw_response)     updateRawPanel(session.raw_response);
  if (session.final_response) {
    updateRestoreAfter(session.final_response);
    updateFinalPanel(session.final_response, session.id);
  }

  // Get risk score from audit logs
  const shieldLog = [...(session.audit_logs || [])]
    .reverse()
    .find(l => l.event_type === 'shield_prompt_defense');
  if (shieldLog) {
    const p = safeJsonParse(shieldLog.payload);
    if (p.risk_score !== undefined) setRiskScore(Number(p.risk_score));
  }

  setTimelineStep('prompt',    'complete', 'Received');
  setTimelineStep('regex',     'complete', 'Checked');
  setTimelineStep('spacy',     'complete', 'Checked');
  setTimelineStep('semantic',  'complete', 'Checked');
  setTimelineStep('ml',        'complete', 'Classified');
  setTimelineStep('llmDetect', 'complete', 'Skipped');
  setTimelineStep('merge',     'complete', `${session.entity_count || entities.length} entities`);
  setTimelineStep('tokenize',  'complete', `${session.token_count || tokenMap.length} tokens`);
  setTimelineStep('restore',   'complete', 'Done');
  setTimelineStep('final',     'complete', 'Delivered');
  setTimelineStep('audit',     'complete', 'Saved');

  if (session.status === 'blocked') {
    showToast('Shield blocked this request before any LLM call.', 'error');
  } else {
    showToast('Pipeline complete!', 'success');
  }
  setSubmitBusy(false);
  setProcessingLabel('');
  loadStats();
}

function safeJsonParse(value) {
  if (!value) return {};
  try { return typeof value === 'string' ? JSON.parse(value) : value; }
  catch { return {}; }
}

// ── Navigation ────────────────────────────────────────────────────────────────

document.querySelectorAll('.nav-item').forEach(btn => {
  btn.addEventListener('click', () => {
    const view = btn.dataset.view;
    document.querySelectorAll('.nav-item').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
    const viewEl = document.getElementById(`view-${view}`);
    if (viewEl) viewEl.classList.add('active');
    if (view === 'history') loadHistory();
    if (view === 'audit')   loadAudit();
  });
});

// ── Stats & Metrics ───────────────────────────────────────────────────────────

function loadStats() {
  fetch(API_BASE + '/api/stats')
    .then(r => r.json())
    .then(data => {
      const sc = document.getElementById('sessionCount');
      if (sc) sc.textContent = data.total_sessions || 0;
      const fb = document.getElementById('sbFeedback');
      if (fb) fb.textContent = data.total_feedbacks || 0;
    })
    .catch(() => {});
}

function pollMetrics() {
  fetch(API_BASE + '/api/metrics')
    .then(r => r.json())
    .then(data => {
      const cpu = document.getElementById('cpuVal');
      const mem = document.getElementById('memVal');
      if (cpu) cpu.textContent = data.cpu_percent.toFixed(0) + '%';
      if (mem) mem.textContent = data.memory_percent.toFixed(0) + '%';
    })
    .catch(() => {});
}

// ── UI Helpers ────────────────────────────────────────────────────────────────

function setWsStatus(state, text) {
  const dot   = document.getElementById('statusDot');
  const label = document.getElementById('statusText');
  if (dot)   dot.className = `status-dot ${state}`;
  if (label) label.textContent = text;
}

function setSubmitBusy(busy) {
  const btn = document.getElementById('submitBtn');
  const ind = document.getElementById('processingIndicator');
  if (btn) btn.disabled = busy;
  if (ind) ind.classList.toggle('hidden', !busy);
}

function setProcessingLabel(text) {
  const el = document.getElementById('processingLabel');
  if (el) el.textContent = text;
}

function addEvent(icon, text) {
  const feed = document.getElementById('eventFeed');
  if (!feed) return;
  const idleMsg = feed.querySelector('.idle-msg');
  if (idleMsg) idleMsg.remove();

  const now  = new Date().toLocaleTimeString('en-IN', { hour12: false });
  const item = document.createElement('div');
  item.className = 'event-item';
  item.innerHTML = `
    <span class="event-icon">${escHtml(String(icon))}</span>
    <span class="event-text">${escHtml(String(text))}</span>
    <span class="event-time">${now}</span>
  `;
  feed.insertBefore(item, feed.firstChild);
  while (feed.children.length > 60) feed.removeChild(feed.lastChild);
}

function showToast(message, type = 'info') {
  const container = document.getElementById('toastContainer');
  if (!container) return;
  const icons = { success: '✓', error: '✕', info: 'ℹ' };
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.innerHTML = `<span>${icons[type] || 'ℹ'}</span><span>${escHtml(message)}</span>`;
  container.appendChild(toast);
  setTimeout(() => { if (toast.parentNode) toast.remove(); }, 4000);
}

// ── Word / char counter ───────────────────────────────────────────────────────

function updateCounts() {
  const promptEl = document.getElementById('promptInput');
  const charEl   = document.getElementById('charCount');
  const wordEl   = document.getElementById('wordCount');
  if (!promptEl) return;
  const text = promptEl.value || '';
  if (charEl) charEl.textContent = `${text.length} chars`;
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  if (wordEl) wordEl.textContent = `${words} words`;
}

const promptInput = document.getElementById('promptInput');
if (promptInput) promptInput.addEventListener('input', updateCounts);

// Ctrl/Cmd+Enter submits
document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') submitPrompt();
});

// ── Startup ───────────────────────────────────────────────────────────────────

setInterval(pollMetrics, 5000);
pollMetrics();
loadStats();
initSocket();
