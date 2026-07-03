/**
 * feedback.js - Feedback form and correction submission.
 */

document.addEventListener('DOMContentLoaded', () => {
  const okBtn = document.getElementById('feedbackOkBtn');
  const missBtn = document.getElementById('feedbackMissBtn');
  const form = document.getElementById('feedbackForm');

  if (okBtn) {
    okBtn.addEventListener('click', () => {
      sendFeedback('correct');
    });
  }

  if (missBtn) {
    missBtn.addEventListener('click', () => {
      form.classList.toggle('hidden');
    });
  }
});

function submitFeedback() {
  const missedText = document.getElementById('missedText').value.trim();
  const entityType = document.getElementById('missedType').value;
  const sessionId = window._currentSessionId;

  if (!missedText) {
    showToast('Please paste the missed sensitive text.', 'error');
    return;
  }
  if (!sessionId) {
    showToast('No active session found.', 'error');
    return;
  }

  sendFeedback('missed', missedText, entityType);
}

function sendFeedback(type, missedText, entityType) {
  const sessionId = window._currentSessionId;
  if (!sessionId) return;

  const payload = {
    session_id: sessionId,
    feedback_type: type,
    missed_text: missedText || null,
    entity_type: entityType || null,
  };

  const base = window.API_BASE || '';
  fetch(base + '/api/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
    .then(r => r.json())
    .then(() => {
      if (type === 'correct') {
        showToast('Feedback recorded - detection marked correct.', 'success');
      } else {
        showToast('Correction submitted - will be used in next retraining.', 'success');
        document.getElementById('missedText').value = '';
        document.getElementById('feedbackForm').classList.add('hidden');

        const fbEl = document.getElementById('sbFeedback');
        if (fbEl) fbEl.textContent = parseInt(fbEl.textContent || '0', 10) + 1;
      }

      document.getElementById('feedbackWidget').classList.add('hidden');
      if (typeof loadStats === 'function') loadStats();
    })
    .catch(() => showToast('Failed to submit feedback.', 'error'));
}
