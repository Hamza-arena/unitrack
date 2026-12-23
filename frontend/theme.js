// Apply the reference theme before first paint (external file: CSP-safe).
// Older builds persisted a dark visual variant. Remove that one legacy value
// once so a saved browser preference cannot keep the old design on screen.
try {
  const migrationKey = 'unitrack-reference-theme-v1';
  if (localStorage.getItem(migrationKey) !== 'done') {
    localStorage.removeItem('unitrack-theme');
    localStorage.setItem(migrationKey, 'done');
  }
  document.documentElement.dataset.theme =
    localStorage.getItem('unitrack-theme') || 'light';
} catch (e) {
  document.documentElement.dataset.theme = 'light';
}
