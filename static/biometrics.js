/* Biométrie OpenCV : enrôlement, vérification et connexion par visage / empreinte */
(function () {
  const meta = document.querySelector('meta[name=csrf]');
  const csrf = meta ? meta.content : '';
  const $ = id => document.getElementById(id);

  function status(node, msg, ok) {
    if (!node) return;
    node.textContent = msg;
    node.className = ok === true ? 'mu ok' : (ok === false ? 'err' : 'mu');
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
      const face = d.enrolled.face ? 'enrôlé' : 'à enrôler';
      const fp = d.enrolled.fingerprint ? 'enrôlé' : 'à enrôler';
      status(st, `Visage : ${face} · Empreinte : ${fp}`, true);
    } catch (e) { status(st, e.message, false); }
  }

  async function action(kind, mode, file) {
    const st = $('bioStatus');
    status(st, 'Traitement OpenCV…');
    try {
      const url = mode === 'enroll' ? '/api/biometrics/enroll' : '/api/biometrics/verify';
      const d = await send(url, imageFd(kind, file));
      if (mode === 'enroll') {
        status(st, `${label(kind)} enrôlé.`, true);
        loadStatus();
      } else {
        const pct = Math.round((d.score || 0) * 100);
        const seuil = Math.round((d.threshold || 0) * 100);
        status(st, d.match ? `${label(kind)} reconnu (${pct} %).` : `${label(kind)} non reconnu (${pct} % / seuil ${seuil} %).`, !!d.match);
      }
    } catch (e) { status(st, e.message, false); }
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
      try {
        await send('/api/biometrics/' + kind, null, 'DELETE');
        status($('bioStatus'), `${label(kind)} supprimé.`, true);
        loadStatus();
      } catch (e) { status($('bioStatus'), e.message, false); }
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
    status(st, 'Vérification biométrique…');
    try {
      await send('/api/biometrics/login', new FormData(form));
      window.location.href = '/';
    } catch (err) { status(st, err.message, false); }
  };

  if ($('bioStatus')) loadStatus();
})();
