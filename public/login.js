// Fills and locks the unused email field on Chainlit's login page.
const lockEmail = () => {
  const field = document.querySelector('input#email');
  if (!field || field.readOnly) return;
  // set through the native setter so the form's React state sees the value
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(field, 'guest@neon-tetra.com');
  field.dispatchEvent(new Event('input', { bubbles: true }));
  field.readOnly = true;
  field.tabIndex = -1;
  field.style.opacity = '0.5';
  document.querySelector('input#password')?.focus();
};
new MutationObserver(lockEmail).observe(document.documentElement, { childList: true, subtree: true });

// The agent can end the session: lock the chat box so nothing more is sent.
window.addEventListener('message', (event) => {
  if (event.data?.type !== 'session_ended') return;
  const box = document.querySelector('#chat-input');
  if (box) {
    box.setAttribute('contenteditable', 'false');
    box.dataset.placeholder = 'This session has ended';
    box.querySelectorAll('[data-placeholder]').forEach((p) => { p.dataset.placeholder = 'This session has ended'; });
    box.style.opacity = '0.5';
  }
  document.querySelectorAll('button#chat-submit').forEach((b) => { b.disabled = true; });
});
