/**
 * pipeline.js — Live pipeline timeline updater.
 * Updates the execution timeline dots and connectors as events arrive.
 *
 * NOTE: escHtml and other shared utilities are defined here (first-loaded
 * script) so they are available to all subsequent scripts.
 */

// ── Shared global utilities ───────────────────────────────────────────────────

/**
 * Escape HTML special characters to prevent XSS.
 * Defined here so it is available to all scripts loaded after this one.
 */
function escHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g,  '&amp;')
    .replace(/</g,  '&lt;')
    .replace(/>/g,  '&gt;')
    .replace(/"/g,  '&quot;')
    .replace(/'/g,  '&#39;');
}

// ── Timeline step map ─────────────────────────────────────────────────────────
const TL_STEPS = {
  prompt:    'tl-prompt',
  regex:     'tl-regex',
  spacy:     'tl-spacy',
  semantic:  'tl-semantic',
  ml:        'tl-ml',
  llmDetect: 'tl-llm-detect',
  merge:     'tl-merge',
  tokenize:  'tl-tokenize',
  send:      'tl-send',
  raw:       'tl-raw',
  restore:   'tl-restore',
  final:     'tl-final',
  audit:     'tl-audit',
};

function setTimelineStep(stepKey, state, descText) {
  const item = document.getElementById(TL_STEPS[stepKey]);
  if (!item) return;

  const dot    = item.querySelector('.tl-dot');
  const stepEl = item.querySelector('.tl-step');
  const descEl = item.querySelector('.tl-desc');

  dot.className = `tl-dot ${state}`;

  if (state === 'complete') {
    stepEl.classList.add('done');
    const connector = item.previousElementSibling;
    if (connector && connector.classList.contains('tl-connector')) {
      connector.classList.add('done');
    }
  }

  if (descText && descEl) descEl.textContent = descText;
}

function resetTimeline() {
  Object.values(TL_STEPS).forEach(id => {
    const item = document.getElementById(id);
    if (!item) return;
    const dot  = item.querySelector('.tl-dot');
    const step = item.querySelector('.tl-step');
    if (dot)  dot.className = 'tl-dot idle';
    if (step) step.classList.remove('done');
  });
  document.querySelectorAll('.tl-connector').forEach(c => c.classList.remove('done'));
}
