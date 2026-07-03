// Determine backend URL (fallback to localhost:5000 if loaded via file:/// or a different dev server port)
const API_BASE = (window.location.protocol === 'file:' || (window.location.port && window.location.port !== '5000'))
  ? 'http://localhost:5000'
  : '';

window.API_BASE = API_BASE;

let socket = null;

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${src}"]`);
    if (existing) {
      resolve();
      return;
    }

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
    `${API_BASE || ''}/socket.io/socket.io.js`,
  ];

  for (const src of sources) {
    try {
      await loadScript(src);
      if (window.io) return window.io;
    } catch (err) {
      // Try the next source.
    }
  }

  throw new Error('Socket.IO client could not be loaded.');
}

function registerSocketHandlers() {
  socket.on('connect', () => {
    setWsStatus('connected', 'Gateway Connected');
    addEvent('sentinel', 'WebSocket connected to AI Governance Gateway');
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
    addEvent('prompt', `Prompt received - Session #${data.session_id}`);
    setTimelineStep('prompt', 'complete', `Session #${data.session_id}`);
    updateOriginalPanel(data.prompt);
    setProcessingLabel('Sentinel accepted request. Shield is scoring risk...');
  });

  socket.on('governance:shield', data => {
    addEvent('shield', `Shield risk: ${data.risk_score} - ${data.action}`);
    setRiskScore(data.risk_score);
    setProcessingLabel(data.action === 'block'
      ? 'Shield blocked the request.'
      : 'Vault is scanning locally before any LLM call...');
  });

  socket.on('pipeline:layer_regex', data => {
    addEvent('regex', `Regex: ${data.count} entities found`);
    setTimelineStep('regex', 'running', `${data.count} found`);
    if (data.entities && data.entities.length) appendEntityLayer(data.entities, 'regex');
    setPanelStatus('entities', 'running');
    setTimeout(() => setTimelineStep('regex', 'complete', `${data.count} found`), 200);
    setProcessingLabel('Vault spaCy NER...');
  });

  socket.on('pipeline:layer_spacy', data => {
    addEvent('spacy', `spaCy NER: ${data.count} entities found`);
    setTimelineStep('spacy', 'running', `${data.count} found`);
    if (data.entities && data.entities.length) appendEntityLayer(data.entities, 'spacy');
    setTimeout(() => setTimelineStep('spacy', 'complete', `${data.count} found`), 200);
    setProcessingLabel('Vault semantic matching...');
  });

  socket.on('pipeline:layer_semantic', data => {
    addEvent('semantic', `Semantic: ${data.count} entities found`);
    setTimelineStep('semantic', 'running', `${data.count} found`);
    if (data.entities && data.entities.length) appendEntityLayer(data.entities, 'semantic');
    setTimeout(() => setTimelineStep('semantic', 'complete', `${data.count} found`), 200);
    setProcessingLabel('Vault scikit-learn classification...');
  });

  socket.on('pipeline:ml_classification', data => {
    addEvent('ml', `ML classified ${(data.classifications || []).length} entities`);
    setTimelineStep('ml', 'running', 'Classifying...');
    setTimeout(() => setTimelineStep('ml', 'complete', `${(data.classifications || []).length} classified`), 300);
    setProcessingLabel('Pre-LLM check: raw LLM discovery skipped...');
  });

  socket.on('pipeline:layer_llm', data => {
    addEvent('llm', data.note || `Pre-LLM check: ${data.count} entities found`);
    setTimelineStep('llmDetect', 'running', `${data.count} found`);
    if (data.entities && data.entities.length) appendEntityLayer(data.entities, 'llm');
    setTimeout(() => setTimelineStep('llmDetect', 'complete', `${data.count} found`), 200);
    setProcessingLabel('Merging entity sets...');
  });

  socket.on('pipeline:entities_detected', data => {
    addEvent('merge', `Unified entity set: ${data.total} total entities`);
    setTimelineStep('merge', 'complete', `${data.total} entities`);
    finalizeEntityPanel(data.entities || []);
    setProcessingLabel('Tokenizing...');
  });

  socket.on('pipeline:tokenization_complete', data => {
    addEvent('tokenize', `Tokenization done - ${data.token_map.length} tokens created`);
    setTimelineStep('tokenize', 'complete', `${data.token_map.length} tokens`);
    updateTokenPanel(data.token_map);
    updateProtectedPanel(data.protected_prompt);
    setProcessingLabel('Sending vaulted prompt to LLM...');
  });

  socket.on('pipeline:sent_to_llm', data => {
    addEvent('send', 'Vaulted prompt sent to LLM');
    setTimelineStep('send', 'complete', 'Sent');
    updateSentPanel(data.protected_prompt);
    setTimelineStep('raw', 'running', 'Awaiting response...');
    setProcessingLabel('Waiting for LLM response...');
  });

  socket.on('pipeline:raw_response', data => {
    addEvent('raw', 'Raw LLM response received');
    setTimelineStep('raw', 'complete', 'Received');
    updateRawPanel(data.raw_response);
    window._lastRawResponse = data.raw_response;
    setTimelineStep('restore', 'running', 'Restoring tokens...');
    setProcessingLabel('Restoring original values...');
  });

  socket.on('pipeline:restoration_started', data => {
    addEvent('restore-start', `Reverse restoration started - ${(data.token_map || []).length} tokens`);
  });

  socket.on('pipeline:final_response', data => {
    addEvent('final', 'Final response ready - tokens fully restored');
    setTimelineStep('restore', 'complete', 'Done');
    setTimelineStep('final', 'complete', 'Delivered');

    updateRestorePanel(window._lastRawResponse || '', data.restoration_steps || []);
    updateRestoreAfter(data.final_response);
    updateFinalPanel(data.final_response, data.session_id);
    setProcessingLabel('Saving audit log...');
  });

  socket.on('pipeline:audit_saved', data => {
    addEvent('audit', `Audit log saved - Session #${data.session_id}`);
    setTimelineStep('audit', 'complete', 'Saved');
    setSubmitBusy(false);
    setProcessingLabel('');
    showToast('Pipeline complete!', 'success');
    loadStats();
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
    document.getElementById('retrainBtn').disabled = false;
    document.getElementById('retrainStatus').classList.add('hidden');
  });

  socket.on('model:retrain_error', data => {
    addEvent('model-error', `Retrain failed: ${data.error}`);
    document.getElementById('retrainBtn').disabled = false;
    document.getElementById('retrainStatus').classList.add('hidden');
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
    addEvent('warn', 'Live pipeline updates could not load. The API will still work.');
  }
}

async function submitPrompt() {
  const prompt = document.getElementById('promptInput').value.trim();
  if (!prompt) {
    showToast('Please enter a prompt first.', 'error');
    return;
  }

  resetAllPanels();
  resetTimeline();
  setSubmitBusy(true);
  setProcessingLabel('Initializing pipeline...');

  const feed = document.getElementById('eventFeed');
  feed.innerHTML = '';
  updateCounts();

  try {
    const response = await fetch(API_BASE + '/api/submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt }),
    });

    if (!response.ok) {
      throw new Error(`Server returned ${response.status}`);
    }

    const data = await response.json();
    if (data && data.session_id) {
      window._currentSessionId = data.session_id;
      if (!socket || !socket.connected) {
        startSessionPolling(data.session_id);
      }
    }
  } catch (err) {
    showToast('Failed to reach server.', 'error');
    setSubmitBusy(false);
  }
}

function clearAll() {
  document.getElementById('promptInput').value = '';
  updateCounts();
  resetAllPanels();
  resetTimeline();
  document.getElementById('eventFeed').innerHTML =
    '<div class="event-item idle-msg">Waiting for pipeline activity...</div>';
  document.getElementById('processingIndicator').classList.add('hidden');
}

function triggerRetrain() {
  const btn = document.getElementById('retrainBtn');
  const status = document.getElementById('retrainStatus');

  btn.disabled = true;
  status.classList.remove('hidden');
  addEvent('train', 'Model retraining started...');

  fetch(API_BASE + '/api/retrain', { method: 'POST' })
    .then(async response => {
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(data.error || `Server returned ${response.status}`);
      }

      if (data.metrics) {
        handleRetrainComplete(data.metrics);
      }
    })
    .catch(err => {
      showToast(`Retrain error: ${err.message}`, 'error');
    })
    .finally(() => {
      btn.disabled = false;
      status.classList.add('hidden');
    });
}

function handleRetrainComplete(data) {
  const key = [data.accuracy, data.precision, data.recall, data.f1, data.samples, data.classes].join('|');
  if (window._lastRetrainResultKey === key) return;
  window._lastRetrainResultKey = key;

  showRetrainMetrics(data);
  addEvent('model', `Model retrained - Accuracy: ${(data.accuracy * 100).toFixed(1)}%`);
  showToast(`Retraining complete - F1: ${(data.f1 * 100).toFixed(1)}%`, 'success');
}

function showRetrainMetrics(data) {
  const fmt = v => v !== null && v !== undefined ? (v * 100).toFixed(1) + '%' : 'â€“';
  document.getElementById('m-accuracy').textContent = fmt(data.accuracy);
  document.getElementById('m-precision').textContent = fmt(data.precision);
  document.getElementById('m-recall').textContent = fmt(data.recall);
  document.getElementById('m-f1').textContent = fmt(data.f1);

  document.getElementById('modelMeta').textContent =
    `Trained on ${data.samples} samples across ${data.classes} classes`;

  if (data.report) {
    const box = document.getElementById('reportBox');
    box.textContent = data.report;
    box.classList.remove('hidden');
  }
}

function setRiskScore(value) {
  const chip = document.getElementById('riskChip');
  const val = document.getElementById('riskVal');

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

  const percent = score > 1 ? Math.round(score) : Math.round(score * 100);

  val.textContent = `${percent}%`;

  chip.className = 'metric-chip risk-chip';

  if (percent <= 20) {
    chip.classList.add('low');
  }
  else if (percent <= 60) {
    chip.classList.add('medium');
  }
  else if (percent <= 80) {
    chip.classList.add('high');
  }
  else {
    chip.classList.add('critical');
  }
}

function startSessionPolling(sessionId) {
  if (!sessionId) return;

  if (window._pollTimer) {
    clearInterval(window._pollTimer);
  }

  window._pollSessionId = sessionId;
  window._pollState = { seenAudit: 0, completed: false };
  setWsStatus('disconnected', 'Polling Updates');
  addEvent('poll', `Polling session #${sessionId} for updates`);

  const tick = () => {
    fetch(API_BASE + `/api/session/${sessionId}`)
      .then(r => r.json())
      .then(session => {
        if (!session || session.error) return;

        if (session.original_prompt) {
          updateOriginalPanel(session.original_prompt);
        }

        const logs = session.audit_logs || [];
        const seen = window._pollState?.seenAudit || 0;
        if (logs.length > seen) {
          logs.slice(seen).forEach(log => applyPollingAuditEvent(session, log));
          window._pollState.seenAudit = logs.length;
        }

        if ((session.status === 'complete' || session.status === 'blocked') && !window._pollState.completed) {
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
  window._pollTimer = setInterval(tick, 1000);
}

function applyPollingAuditEvent(session, log) {
  const payload = safeJsonParse(log.payload);
  addEvent('audit', `${log.event_type}`);

  if (log.event_type === 'sent_to_llm' && payload.protected_prompt) {
    updateSentPanel(payload.protected_prompt);
    updateProtectedPanel(payload.protected_prompt);
    setTimelineStep('send', 'complete', 'Sent');
    setTimelineStep('raw', 'running', 'Awaiting response...');
  }

  if (log.event_type === 'raw_response_received' && payload.raw_response) {
    updateRawPanel(payload.raw_response);
    window._lastRawResponse = payload.raw_response;
    setTimelineStep('raw', 'complete', 'Received');
    setTimelineStep('restore', 'running', 'Restoring tokens...');
  }

  if (log.event_type === 'tokenization_complete') {
    const tokenCount = payload.token_count || (session.token_maps || []).length || 0;
    setTimelineStep('tokenize', 'complete', `${tokenCount} tokens`);
  }

  if (log.event_type === 'entities_detected') {
    const entities = (session.token_maps || []).map(tm => ({
      value: tm.original_value,
      type: tm.entity_type,
      layer: tm.detection_layer,
    }));
    finalizeEntityPanel(entities);
    setTimelineStep('merge', 'complete', `${payload.count || entities.length} entities`);
  }
}

function completePollingSession(session) {
  const entities = (session.token_maps || []).map(tm => ({
    value: tm.original_value,
    type: tm.entity_type,
    layer: tm.detection_layer,
  }));
  const tokenMap = (session.token_maps || []).map(tm => ({
    token: tm.token,
    original_value: tm.original_value,
    type: tm.entity_type,
    layer: tm.detection_layer,
  }));

  finalizeEntityPanel(entities);
  updateTokenPanel(tokenMap);
  if (session.protected_prompt) updateProtectedPanel(session.protected_prompt);
  if (session.raw_response) updateRawPanel(session.raw_response);
  if (session.final_response) {
    updateRestoreAfter(session.final_response);
    updateFinalPanel(session.final_response, session.id);
  }

  const shieldLog = [...(session.audit_logs || [])].reverse().find(log => log.event_type === 'shield_prompt_defense');
  if (shieldLog) {
    const payload = safeJsonParse(shieldLog.payload);
    setRiskScore(payload.risk_score);
  }

  setTimelineStep('prompt', 'complete', 'Received');
  setTimelineStep('regex', 'complete', 'Checked');
  setTimelineStep('spacy', 'complete', 'Checked');
  setTimelineStep('semantic', 'complete', 'Checked');
  setTimelineStep('ml', 'complete', 'Classified');
  setTimelineStep('llmDetect', 'complete', 'Skipped');
  setTimelineStep('merge', 'complete', `${session.entity_count || entities.length} entities`);
  setTimelineStep('tokenize', 'complete', `${session.token_count || tokenMap.length} tokens`);
  setTimelineStep('restore', 'complete', 'Done');
  setTimelineStep('final', 'complete', 'Delivered');
  setTimelineStep('audit', 'complete', 'Saved');
  if (session.status === 'blocked') {
    showToast('Shield blocked the request before any LLM call.', 'error');
  }
  setSubmitBusy(false);
  setProcessingLabel('');
  loadStats();
}

function safeJsonParse(value) {
  if (!value) return {};
  try {
    return typeof value === 'string' ? JSON.parse(value) : value;
  } catch {
    return {};
  }
}

document.querySelectorAll('.nav-item').forEach(btn => {
  btn.addEventListener('click', () => {
    const view = btn.dataset.view;
    document.querySelectorAll('.nav-item').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');

    document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
    const viewEl = document.getElementById(`view-${view}`);
    if (viewEl) viewEl.classList.add('active');

    if (view === 'history') loadHistory();
    if (view === 'audit') loadAudit();
  });
});

function loadStats() {
  fetch(API_BASE + '/api/stats')
    .then(r => r.json())
    .then(data => {
      document.getElementById('sessionCount').textContent = data.total_sessions || 0;
      const fbEl = document.getElementById('sbFeedback');
      if (fbEl) fbEl.textContent = data.total_feedbacks || 0;
    })
    .catch(() => {});
}

function pollMetrics() {
  fetch(API_BASE + '/api/metrics')
    .then(r => r.json())
    .then(data => {
      document.getElementById('cpuVal').textContent = data.cpu_percent.toFixed(0) + '%';
      document.getElementById('memVal').textContent = data.memory_percent.toFixed(0) + '%';
    })
    .catch(() => {});
}

function setWsStatus(state, text) {
  const dot = document.getElementById('statusDot');
  const label = document.getElementById('statusText');
  dot.className = `status-dot ${state}`;
  label.textContent = text;
}

function setSubmitBusy(busy) {
  const btn = document.getElementById('submitBtn');
  const ind = document.getElementById('processingIndicator');
  btn.disabled = busy;
  ind.classList.toggle('hidden', !busy);
}

function setProcessingLabel(text) {
  const el = document.getElementById('processingLabel');
  if (el) el.textContent = text;
}

function addEvent(icon, text) {
  const feed = document.getElementById('eventFeed');
  const idleMsg = feed.querySelector('.idle-msg');
  if (idleMsg) idleMsg.remove();

  const now = new Date().toLocaleTimeString('en-IN', { hour12: false });
  const item = document.createElement('div');
  item.className = 'event-item';
  item.innerHTML = `
    <span class="event-icon">${icon}</span>
    <span class="event-text">${escHtml(text)}</span>
    <span class="event-time">${now}</span>
  `;
  feed.insertBefore(item, feed.firstChild);

  while (feed.children.length > 50) {
    feed.removeChild(feed.lastChild);
  }
}

function showToast(message, type = 'info') {
  const container = document.getElementById('toastContainer');
  const icons = { success: 'âœ“', error: 'âœ•', info: 'i' };
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.innerHTML = `<span>${icons[type] || 'i'}</span><span>${escHtml(message)}</span>`;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 4000);
}

const promptInput = document.getElementById('promptInput');
if (promptInput) {
  promptInput.addEventListener('input', updateCounts);
}

function updateCounts() {
  const text = document.getElementById('promptInput').value || '';
  document.getElementById('charCount').textContent = `${text.length} chars`;
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  document.getElementById('wordCount').textContent = `${words} words`;
}

document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') submitPrompt();
});

setInterval(pollMetrics, 3000);
pollMetrics();
loadStats();
initSocket();
