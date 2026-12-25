/* Biométrie OpenCV : enrôlement, vérification et connexion par visage / empreinte */
(function () {
  const meta = document.querySelector('meta[name=csrf]');
  const csrf = meta ? meta.content : '';
  const $ = id => document.getElementById(id);
  const UI = window.HLX || {toast:()=>{}, confirm:m=>Promise.resolve(confirm(m))};

  function status(node, msg, ok, toast) {
    if (!node) return;
    node.textContent = msg;
    node.className = 'status-line' + (ok === true ? ' ok' : (ok === false ? ' err' : ''));
    if (toast && msg && ok !== undefined) UI.toast(msg, ok === true ? 'ok' : 'err');
  }
  function badges(enrolled) {
    const bf = $('badgeFace'), bp = $('badgeFp'), dot = $('bioDot');
    if (bf) { bf.textContent = enrolled.face ? 'Enrôlé' : 'À enrôler'; bf.className = 'pill ' + (enrolled.face ? '' : 'muted'); }
    if (bp) { bp.textContent = enrolled.fingerprint ? 'Enrôlé' : 'À enrôler'; bp.className = 'pill ' + (enrolled.fingerprint ? '' : 'muted'); }
    if (dot) dot.hidden = !enrolled.face && !enrolled.fingerprint;
    const kb = $('kBio'); if (kb) kb.textContent = `${Number(enrolled.face) + Number(enrolled.fingerprint)}/2`;
  }

  async function send(url, fd, method) {
    const opts = { method: method || 'POST', headers: { 'X-CSRFToken': csrf } };
    if (fd) opts.body = fd;
    const r = await fetch(url, opts);
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || ('Erreur ' + r.status));
    return d;
  }

  const imageFd = (kind, file) => {
    const fd = new FormData();
    fd.append('kind', kind);
    fd.append('image', file);
    return fd;
  };
  const label = k => (k === 'face' ? 'Visage' : 'Empreinte');

  async function loadStatus() {
    const st = $('bioStatus');
    if (!st) return;
    try {
      const d = await send('/api/biometrics', null, 'GET');
      badges(d.enrolled || {});
      const n = Number(d.enrolled?.face) + Number(d.enrolled?.fingerprint);
      status(st, n ? `${n} gabarit${n > 1 ? 's' : ''} actif${n > 1 ? 's' : ''}` : 'Aucun gabarit.', true, false);
    } catch (e) { status(st, e.message, false); }
  }

  async function action(kind, mode, file) {
    const st = $('bioStatus');
    status(st, 'Traitement OpenCV…');
    try {
      const url = mode === 'enroll' ? '/api/biometrics/enroll' : '/api/biometrics/verify';
      const d = await send(url, imageFd(kind, file));
      if (mode === 'enroll') {
        status(st, `${label(kind)} enrôlé.`, true, true);
        loadStatus();
      } else {
        const pct = Math.round((d.score || 0) * 100);
        const seuil = Math.round((d.threshold || 0) * 100);
        status(st, d.match ? `${label(kind)} reconnu (${pct} %).` : `${label(kind)} non reconnu (${pct} % / seuil ${seuil} %).`, !!d.match, true);
      }
    } catch (e) { status(st, e.message, false, true); }
  }

  [['bioEnrollFace', 'face', 'enroll'], ['bioVerifyFace', 'face', 'verify'],
   ['bioEnrollFingerprint', 'fingerprint', 'enroll'], ['bioVerifyFingerprint', 'fingerprint', 'verify']
  ].forEach(([id, kind, mode]) => {
    const inp = $(id);
    if (inp) inp.onchange = () => {
      const f = inp.files && inp.files[0];
      if (f) action(kind, mode, f);
      inp.value = '';
    };
  });

  document.querySelectorAll('[data-bio-del]').forEach(btn => {
    btn.onclick = async () => {
      const kind = btn.dataset.bioDel;
      if (!await UI.confirm(`Supprimer le gabarit ${label(kind).toLowerCase()} ?`, 'Supprimer')) return;
      try {
        await send('/api/biometrics/' + kind, null, 'DELETE');
        status($('bioStatus'), `${label(kind)} supprimé.`, true, true);
        loadStatus();
      } catch (e) { status($('bioStatus'), e.message, false, true); }
    };
  });

  // Capture caméra (desktop / mobile)
  let stream = null, camKind = null, camMode = null, capBtn = null;
  function stopCamera() {
    if (stream) stream.getTracks().forEach(t => t.stop());
    stream = null; camKind = null; camMode = null;
    const v = $('bioCamVideo'); if (v) { v.hidden = true; v.srcObject = null; v.onclick = null; }
    if (capBtn) { capBtn.remove(); capBtn = null; }
  }
  async function startCamera(kind, mode) {
    stopCamera();
    const v = $('bioCamVideo');
    if (!v || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      status($('bioStatus'), 'Caméra indisponible : importe une image.', false);
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: kind === 'face' ? 'user' : 'environment', width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false
      });
    } catch (e) {
      status($('bioStatus'), 'Accès caméra refusé : importe une image.', false);
      return;
    }
    camKind = kind; camMode = mode;
    v.srcObject = stream; v.hidden = false;
    await v.play();
    capBtn = document.createElement('button');
    capBtn.type = 'button'; capBtn.className = 'btn s';
    capBtn.textContent = `Capturer (${label(kind)} — ${mode === 'enroll' ? 'enrôler' : 'vérifier'})`;
    capBtn.onclick = captureCamera;
    v.after(capBtn);
    status($('bioStatus'), 'Cadre prêt : clique sur Capturer.', true);
  }
  function captureCamera() {
    const v = $('bioCamVideo');
    if (!v || !v.videoWidth || !camKind) return;
    const canvas = document.createElement('canvas');
    canvas.width = v.videoWidth; canvas.height = v.videoHeight;
    canvas.getContext('2d').drawImage(v, 0, 0);
    const kind = camKind, mode = camMode;
    canvas.toBlob(blob => {
      stopCamera();
      if (blob) action(kind, mode, new File([blob], 'capture.png', { type: 'image/png' }));
    }, 'image/png');
  }
  const camFace = $('bioCamFace'), camFp = $('bioCamFingerprint');
  if (camFace) camFace.onclick = () => startCamera('face', 'enroll');
  if (camFp) camFp.onclick = () => startCamera('fingerprint', 'enroll');

  // Connexion par biométrie (page de connexion)
  const form = $('bioLoginForm');
  if (form) form.onsubmit = async e => {
    e.preventDefault();
    const st = $('bioLoginStatus');
    status(st, 'Vérification…');
    try {
      await send('/api/biometrics/login', new FormData(form));
      window.location.href = '/';
    } catch (err) { status(st, err.message, false, true); }
  };

  // Accès direct : Visage / Empreinte en un geste (1:N, sans identifiant)
  document.querySelectorAll('[data-quick]').forEach(btn => {
    btn.onclick = () => {
      const kind = btn.dataset.quick;
      const inp = $(kind === 'face' ? 'quickFaceFile' : 'quickFpFile');
      if (!inp) return;
      inp.onchange = async () => {
        const f = inp.files && inp.files[0];
        if (!f) return;
        inp.value = '';
        const st = $('bioLoginStatus');
        status(st, 'Vérification…');
        const fd = new FormData(); fd.append('kind', kind); fd.append('image', f);
        try { await send('/api/biometrics/login', fd); window.location.href = '/'; }
        catch (err) { status(st, err.message, false, true); }
      };
      inp.click();
    };
  });

  if ($('bioStatus')) loadStatus();
})();
