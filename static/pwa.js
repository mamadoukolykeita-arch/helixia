(function () {
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () {});
    });
  }
  // install prompt
  let deferred = null;
  window.addEventListener('beforeinstallprompt', function (e) {
    e.preventDefault();
    deferred = e;
    const btn = document.getElementById('installBtn');
    if (btn) btn.style.display = 'inline-flex';
  });
  document.addEventListener('click', function (e) {
    const btn = e.target.closest && e.target.closest('#installBtn');
    if (!btn || !deferred) return;
    deferred.prompt();
    deferred.userChoice.finally(function () { deferred = null; btn.style.display = 'none'; });
  });
  // Afficher / masquer le mot de passe (connexion, inscription, compte)
  document.addEventListener('click', function (e) {
    const t = e.target.closest && e.target.closest('[data-pw-toggle]');
    if (!t) return;
    const input = t.parentElement && t.parentElement.querySelector('input');
    if (!input) return;
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    t.textContent = show ? 'Masquer' : 'Voir';
    t.setAttribute('aria-label', show ? 'Masquer le mot de passe' : 'Afficher le mot de passe');
  });
})();
