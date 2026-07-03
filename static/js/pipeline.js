/**
 * pipeline.js — Live pipeline timeline updater.
 * Updates the execution timeline dots and connectors as events arrive.
 */

const TL_STEPS = {
  prompt:     'tl-prompt',
  regex:      'tl-regex',
  spacy:      'tl-spacy',
  semantic:   'tl-semantic',
  ml:         'tl-ml',
  llmDetect:  'tl-llm-detect',
  merge:      'tl-merge',
  tokenize:   'tl-tokenize',
  send:       'tl-send',
  raw:        'tl-raw',
  restore:    'tl-restore',
  final:      'tl-final',
  audit:      'tl-audit',
};

function setTimelineStep(stepKey, state, descText) {
  const item = document.getElementById(TL_STEPS[stepKey]);
  if (!item) return;

  const dot     = item.querySelector('.tl-dot');
  const stepEl  = item.querySelector('.tl-step');
  const descEl  = item.querySelector('.tl-desc');

  dot.className = `tl-dot ${state}`;

  if (state === 'complete') {
    stepEl.classList.add('done');
    // Mark the connector above as done
    const connector = item.previousElementSibling;
    if (connector && connector.classList.contains('tl-connector')) {
      connector.classList.add('done');
    }
  }

  if (descText) descEl.textContent = descText;
}

function resetTimeline() {
  Object.values(TL_STEPS).forEach(id => {
    const item = document.getElementById(id);
    if (!item) return;
    const dot   = item.querySelector('.tl-dot');
    const step  = item.querySelector('.tl-step');
    dot.className = 'tl-dot idle';
    step.classList.remove('done');
  });
  document.querySelectorAll('.tl-connector').forEach(c => c.classList.remove('done'));
}
