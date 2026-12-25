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
  function badges(enrolled, updated) {
    const bf = $('badgeFace'), bp = $('badgeFp'), dot = $('bioDot');
    if (bf) { bf.textContent = enrolled.face ? 'Enrôlé' : 'À enrôler'; bf.className = 'pill ' + (enrolled.face ? '' : 'muted'); }
    if (bp) { bp.textContent = enrolled.fingerprint ? 'Enrôlé' : 'À enrôler'; bp.className = 'pill ' + (enrolled.fingerprint ? '' : 'muted'); }
    const df = $('dateFace'), dp = $('dateFp');
    if (df) df.textContent = (updated && updated.face) ? updated.face : '';
    if (dp) dp.textContent = (updated && updated.fingerprint) ? updated.fingerprint : '';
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
      badges(d.enrolled || {}, d.updated || {});
      const n = Number(d.enrolled?.face) + Number(d.enrolled?.fingerprint);
      status(st, n ? `${n} gabarit${n > 1 ? 's' : ''} actif${n > 1 ? 's' : ''}` : 'Aucun gabarit.', true, false);
    } catch (e) { status(st, e.message, false); }
  }

  let busy = false;
  async function action(kind, mode, file) {
    const st = $('bioStatus');
    if (busy) return;
    busy = true;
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
    finally { busy = false; }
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

  // Capture caméra avec cadre de guidage (visage / empreinte)
  let stream = null, camKind = null;
  function stopCamera() {
    if (stream) stream.getTracks().forEach(t => t.stop());
    stream = null; camKind = null;
    const v = $('bioCamVideo'); if (v) v.srcObject = null;
    const sheet = $('bioCamSheet'); if (sheet) sheet.hidden = true;
    const guide = $('bioCamGuide'); if (guide) guide.className = 'cam-guide';
  }
  async function startCamera(kind) {
    stopCamera();
    const v = $('bioCamVideo'), sheet = $('bioCamSheet'), guide = $('bioCamGuide');
    if (!v || !sheet || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      status($('bioStatus'), 'Caméra indisponible : utilise Enrôler / Vérifier.', false, true);
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: kind === 'face' ? 'user' : 'environment', width: { ideal: 1280 }, height: { ideal: 960 } },
        audio: false
      });
    } catch (e) {
      status($('bioStatus'), 'Caméra indisponible : utilise un fichier image.', false, true);
      return;
    }
    camKind = kind;
    v.srcObject = stream; sheet.hidden = false;
    guide.className = 'cam-guide ' + (kind === 'face' ? 'face' : 'fingerprint');
    try { await v.play(); } catch {}
    status($('bioStatus'), `${label(kind)} dans le cadre : Enrôler ou Vérifier.`, true);
  }
  // Ne garder que la zone du cadre de guidage (crêtes / visage cadrés)
  function cropToGuide(v, kind) {
    const rect = v.getBoundingClientRect();
    const vw = v.videoWidth, vh = v.videoHeight;
    if (!rect.width || !rect.height) return { x: 0, y: 0, w: vw, h: vh };
    const boxRatio = rect.width / rect.height, vidRatio = vw / vh;
    let visW = vw, visH = vh, offX = 0, offY = 0;
    if (vidRatio > boxRatio) { visW = vh * boxRatio; offX = (vw - visW) / 2; }
    else { visH = vw / boxRatio; offY = (vh - visH) / 2; }
    const scale = visW / rect.width;
    const gw = rect.width * (kind === 'face' ? 0.52 : 0.58);
    const gh = kind === 'face' ? rect.height * 0.66 : gw;
    let x = offX + (rect.width - gw) / 2 * scale;
    let y = offY + (rect.height - gh) / 2 * scale;
    let w = gw * scale, h = gh * scale;
    if (kind === 'face') {
      const mx = w * 0.15, my = h * 0.15;
      x -= mx; y -= my; w += 2 * mx; h += 2 * my;
    }
    x = Math.max(0, Math.round(x)); y = Math.max(0, Math.round(y));
    w = Math.min(vw - x, Math.round(w)); h = Math.min(vh - y, Math.round(h));
    return { x, y, w, h };
  }
  function captureCamera(mode) {
    const v = $('bioCamVideo');
    if (!v || !v.videoWidth || !camKind) return;
    const cr = cropToGuide(v, camKind);
    const canvas = document.createElement('canvas');
    canvas.width = cr.w; canvas.height = cr.h;
    canvas.getContext('2d').drawImage(v, cr.x, cr.y, cr.w, cr.h, 0, 0, cr.w, cr.h);
    const bin = atob(canvas.toDataURL('image/png').split(',')[1]);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const kind = camKind;
    stopCamera();
    action(kind, mode, new File([bytes], 'capture.png', { type: 'image/png' }));
  }
  const camFace = $('bioCamFace'), camFp = $('bioCamFingerprint');
  if (camFace) camFace.onclick = () => startCamera('face');
  if (camFp) camFp.onclick = () => startCamera('fingerprint');
  const camClose = $('bioCamClose');
  if (camClose) camClose.onclick = stopCamera;
  const camEnroll = $('bioCamEnroll'), camVerify = $('bioCamVerify');
  if (camEnroll) camEnroll.onclick = () => captureCamera('enroll');
  if (camVerify) camVerify.onclick = () => captureCamera('verify');
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && camKind) stopCamera(); });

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
