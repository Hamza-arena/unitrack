// Apply saved theme before first paint (external file: CSP-safe).
try {
  document.documentElement.dataset.theme =
    localStorage.getItem('unitrack-theme') ||
    (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
} catch (e) { /* storage unavailable: default light */ }
