/**
 * panels.js — Updates each dashboard panel content live.
 * escHtml is defined in pipeline.v2.js (loaded first).
 */

// ── Panel Status helpers ──────────────────────────────────────────────────────
function setPanelStatus(panelId, state) {
  const el = document.getElementById(`ps-${panelId}`);
  if (!el) return;
  el.className = `panel-status ${state}`;
  el.textContent = state.toUpperCase();

  const panel = document.getElementById(`panel-${panelId}`);
  if (panel) {
    panel.classList.toggle('active-panel', state === 'running');
    if (state === 'running') {
      panel.classList.add('glowing');
      setTimeout(() => panel.classList.remove('glowing'), 1500);
    }
  }
}

function resetAllPanels() {
  ['original','entities','tokens','protected','sent','raw','restore','final'].forEach(id => {
    setPanelStatus(id, 'idle');
  });

  setText('pc-original',         'Awaiting prompt submission…', true);
  setText('restore-before-text', 'Awaiting restoration…', true);

  const restoreAfter = document.getElementById('restore-after-text');
  if (restoreAfter) restoreAfter.textContent = '';

  const restoreSteps = document.getElementById('restore-steps');
  if (restoreSteps) restoreSteps.innerHTML = '';

  const entitiesEl = document.getElementById('pc-entities');
  if (entitiesEl) entitiesEl.innerHTML = '<div class="placeholder-text">Entity detection results will appear here…</div>';

  const tokensEl = document.getElementById('pc-tokens');
  if (tokensEl) tokensEl.innerHTML = '<div class="placeholder-text pad">Token map will appear here after tokenization…</div>';

  setText('pc-protected', 'Tokenized prompt will appear here…', true);
  setText('pc-sent',      'Will display the exact prompt sent to Gemini…', true);
  setText('pc-raw',       'Raw response (with tokens) will appear here…', true);
  setText('pc-final',     'Final restored response will appear here…', true);

  const finalPanel = document.getElementById('panel-final');
  if (finalPanel) finalPanel.classList.remove('complete');

  const fw = document.getElementById('feedbackWidget');
  if (fw) fw.classList.add('hidden');

  const ff = document.getElementById('feedbackForm');
  if (ff) ff.classList.add('hidden');

  // Reset local entity cache
  _allEntities = [];
}

function setText(id, text, placeholder) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = text;
  el.className = placeholder
    ? 'panel-content mono placeholder-text'
    : 'panel-content mono';
}

// ── Panel 1: Original Prompt ──────────────────────────────────────────────────
function updateOriginalPanel(prompt) {
  setPanelStatus('original', 'complete');
  setText('pc-original', prompt, false);
}

// ── Panel 2: Detected Entities ────────────────────────────────────────────────
let _allEntities = [];

function appendEntityLayer(entities, layerLabel) {
  const container = document.getElementById('pc-entities');
  if (!container) return;

  const placeholder = container.querySelector('.placeholder-text');
  if (placeholder) placeholder.remove();

  setPanelStatus('entities', 'running');

  entities.forEach(ent => {
    const chip = document.createElement('div');
    const layerClass = `layer-${(ent.layer || 'unknown').replace(/[^a-z0-9]/gi, '_')}`;
    chip.className = `entity-chip ${layerClass}`;
    chip.innerHTML = `
      <span>${escHtml(ent.value)}</span>
      <span class="chip-type">${escHtml(ent.type)}</span>
    `;
    chip.title = `Layer: ${ent.layer || '?'} | Type: ${ent.type}`;
    container.appendChild(chip);
  });
}

function finalizeEntityPanel(allEntities) {
  _allEntities = allEntities || [];
  setPanelStatus('entities', 'complete');
  updateSidebarStats();
}

// ── Panel 3: Token Map ────────────────────────────────────────────────────────
function updateTokenPanel(tokenMap) {
  const container = document.getElementById('pc-tokens');
  if (!container) return;

  setPanelStatus('tokens', 'running');

  if (!tokenMap || tokenMap.length === 0) {
    container.innerHTML = '<div class="placeholder-text pad">No tokens created (no sensitive data detected).</div>';
    setPanelStatus('tokens', 'complete');
    return;
  }

  const table = document.createElement('table');
  table.className = 'token-table';
  table.innerHTML = `
    <thead>
      <tr>
        <th>Token</th>
        <th>Original Value</th>
        <th>Type</th>
        <th>Layer</th>
      </tr>
    </thead>
    <tbody id="tokenTbody"></tbody>
  `;
  container.innerHTML = '';
  container.appendChild(table);

  const tbody = document.getElementById('tokenTbody');
  tokenMap.forEach((t, i) => {
    const layerClass = `layer-${(t.layer || 'unknown').replace(/[^a-z0-9]/gi, '_')}`;
    const row = document.createElement('tr');
    row.style.animationDelay = `${i * 40}ms`;
    row.innerHTML = `
      <td class="token-col">${escHtml(t.token)}</td>
      <td class="val-col">${escHtml(t.original_value)}</td>
      <td><span class="entity-chip ${layerClass}" style="font-size:10px">${escHtml(t.type)}</span></td>
      <td style="color:var(--text-muted)">${escHtml(t.layer || '–')}</td>
    `;
    tbody.appendChild(row);
  });

  setPanelStatus('tokens', 'complete');
  updateSidebarStats(tokenMap.length);
}

// ── Panel 4: Protected Prompt ─────────────────────────────────────────────────
function updateProtectedPanel(protectedPrompt) {
  setPanelStatus('protected', 'running');
  const el = document.getElementById('pc-protected');
  if (!el) return;
  el.innerHTML = highlightTokens(protectedPrompt);
  el.className = 'panel-content mono';
  setPanelStatus('protected', 'complete');
}

// ── Panel 5: Sent to LLM ─────────────────────────────────────────────────────
function updateSentPanel(protectedPrompt) {
  setPanelStatus('sent', 'running');
  const el = document.getElementById('pc-sent');
  if (!el) return;
  el.innerHTML = highlightTokens(protectedPrompt);
  el.className = 'panel-content mono';
  setPanelStatus('sent', 'complete');
}

// ── Panel 6: Raw Response ─────────────────────────────────────────────────────
function updateRawPanel(rawResponse) {
  setPanelStatus('raw', 'running');
  const el = document.getElementById('pc-raw');
  if (!el) return;
  el.innerHTML = highlightTokens(rawResponse);
  el.className = 'panel-content mono';
  setPanelStatus('raw', 'complete');
}

// ── Panel 7: Restoration ──────────────────────────────────────────────────────
function updateRestorePanel(rawResponse, steps) {
  setPanelStatus('restore', 'running');

  const beforeEl = document.getElementById('restore-before-text');
  if (beforeEl) {
    beforeEl.innerHTML = highlightTokens(rawResponse);
    beforeEl.className = 'mono';
  }

  const stepsEl = document.getElementById('restore-steps');
  if (stepsEl) {
    stepsEl.innerHTML = '';
    (steps || []).forEach((step, i) => {
      setTimeout(() => {
        const div = document.createElement('div');
        div.className = 'restore-step';
        div.innerHTML = `
          <span class="step-token">${escHtml(step.token)}</span>
          <span class="step-arrow">→</span>
          <span class="step-value">${escHtml(step.original_value)}</span>
          <span style="color:var(--text-muted);font-size:10px;margin-left:auto">${escHtml(step.type)}</span>
        `;
        stepsEl.appendChild(div);
      }, i * 80);
    });
  }

  setPanelStatus('restore', 'complete');
}

function updateRestoreAfter(finalResponse) {
  const afterEl = document.getElementById('restore-after-text');
  if (afterEl) {
    afterEl.textContent = finalResponse;
    afterEl.className = 'mono';
  }
}

// ── Panel 8: Final Response ───────────────────────────────────────────────────
function updateFinalPanel(finalResponse, sessionId) {
  setPanelStatus('final', 'complete');
  const el = document.getElementById('pc-final');
  if (!el) return;
  el.textContent = finalResponse;
  el.className = 'panel-content final-text';

  const panel = document.getElementById('panel-final');
  if (panel) panel.classList.add('complete');

  window._currentSessionId = sessionId;
  const fw = document.getElementById('feedbackWidget');
  if (fw) fw.classList.remove('hidden');
}

// ── Helpers ───────────────────────────────────────────────────────────────────
function highlightTokens(text) {
  if (!text) return '';
  const safe = escHtml(text);
  return safe.replace(/\[([A-Z_]+_\d{3})\]/g,
    '<span class="token-highlight">[$1]</span>');
}

function updateSidebarStats(tokenCount) {
  const entEl = document.getElementById('sbEntities');
  const tokEl = document.getElementById('sbTokens');
  if (entEl) entEl.textContent = (_allEntities || []).length;
  if (tokEl && tokenCount !== undefined) tokEl.textContent = tokenCount;
}
