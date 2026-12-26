/* Biométrie OpenCV : enrôlement, vérification et connexion par visage / empreinte */
(function () {
  const csrfToken = () => (document.querySelector('meta[name=csrf]') || {}).content || '';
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
    const opts = { method: method || 'POST', headers: { 'X-CSRFToken': csrfToken() } };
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

  // Feuille caméra partagée (connexion + biométrie)
  const mainStatus = () => $('bioLoginStatus') || $('bioStatus');
  let stream = null, camKind = null, camMode = null, camRetry = null, qualityTimer = null, lastQuality = null;

  function ensureCamSheet() {
    if ($('bioCamSheet')) return;
    const sheet = document.createElement('div');
    sheet.id = 'bioCamSheet'; sheet.className = 'cam-sheet'; sheet.hidden = true;
    sheet.innerHTML = '<div class="cam-box"><div class="cam-head"><b id="bioCamTitle">Caméra</b></div><div class="cam-view">' +
      '<video id="bioCamVideo" autoplay playsinline muted></video>' +
      '<div id="bioCamGuide" class="cam-guide" aria-hidden="true"></div>' +
      '<button class="icon-btn cam-close" id="bioCamClose" type="button" aria-label="Fermer">✕</button>' +
      '</div><div id="bioCamQuality" class="q-chips" aria-live="polite"></div>' +
      '<p id="bioCamTip" class="cam-tip"></p>' +
      '<p id="bioCamMsg" class="status-line" role="status" aria-live="polite"></p>' +
      '<div class="cam-actions">' +
      '<button class="btn" id="bioCamEnroll" type="button">Enrôler</button>' +
      '<button class="btn" id="bioCamVerify" type="button">Vérifier</button>' +
      '<button class="btn s" id="bioCamTestEnroll" type="button" hidden>Enrôler mon visage</button>' +
      '<button class="btn s" id="bioCamRetry" type="button" hidden>Réessayer</button>' +
      '<button class="btn s" id="bioCamFile" type="button" hidden>Choisir une photo</button>' +
      '</div></div>';
    document.body.appendChild(sheet);
    $('bioCamClose').onclick = stopCamera;
    $('bioCamEnroll').onclick = () => { if (!busy) captureCamera(camMode); };
    $('bioCamVerify').onclick = () => { if (!busy) captureCamera('verify'); };
    $('bioCamTestEnroll').onclick = () => startCamera('face', 'enroll');
    $('bioCamRetry').onclick = () => { const r = camRetry; camRetry = null; if (r) r(); };
    $('bioCamFile').onclick = fallbackFile;
  }

  function stopCamera() {
    if (qualityTimer) { clearInterval(qualityTimer); qualityTimer = null; }
    lastQuality = null;
    if (stream) stream.getTracks().forEach(t => t.stop());
    stream = null; camKind = null;
    const v = $('bioCamVideo'); if (v) v.srcObject = null;
    const sheet = $('bioCamSheet'); if (sheet) sheet.hidden = true;
    const guide = $('bioCamGuide'); if (guide) guide.className = 'cam-guide';
    const q = $('bioCamQuality'); if (q) q.textContent = '';
    const tip = $('bioCamTip'); if (tip) tip.textContent = '';
  }

  /* Qualité de capture en direct : luminance, netteté (variance du Laplacian), centrage. */
  function measureQuality(v, kind) {
    const W = 96, H = 72, N = W * H;
    const c = document.createElement('canvas'); c.width = W; c.height = H;
    const ctx = c.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(v, 0, 0, W, H);
    const d = ctx.getImageData(0, 0, W, H).data;
    const g = new Float32Array(N);
    let sum = 0, sum2 = 0;
    for (let i = 0; i < N; i++) {
      const lum = 0.299 * d[i * 4] + 0.587 * d[i * 4 + 1] + 0.114 * d[i * 4 + 2];
      g[i] = lum; sum += lum; sum2 += lum * lum;
    }
    const mean = sum / N, sd = Math.sqrt(Math.max(0, sum2 / N - mean * mean));
    let lap = 0, n = 0, ex = 0, ey = 0, ew = 0;
    for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
      const vLap = Math.abs(4 * g[y * W + x] - g[(y - 1) * W + x] - g[(y + 1) * W + x]
        - g[y * W + x - 1] - g[y * W + x + 1]);
      lap += vLap; n++;
      ex += vLap * (x / (W - 1)); ey += vLap * (y / (H - 1)); ew += vLap;
    }
    const sharp = lap / Math.max(1, n);
    const cx = ew > 1e-6 ? ex / ew : .5, cy = ew > 1e-6 ? ey / ew : .5;
    const center = Math.max(0, Math.round(100 - 160 * Math.hypot(cx - .5, cy - .5)));
    const lightOk = mean >= 65 && mean <= 195 && sd >= 18;
    const sharpOk = sharp >= 11;
    const centerOk = center >= (kind === 'face' ? 52 : 45);
    const tips = [];
    if (mean < 65) tips.push('Éclaire ton visage / ton doigt.');
    else if (mean > 195) tips.push('Évite le contre-jour ou la lumière directe.');
    if (sd < 18) tips.push('Place-toi devant un fond contrasté.');
    if (!sharpOk) tips.push('Tiens l’appareil stable, à ~40 cm.');
    if (!centerOk) tips.push(kind === 'face' ? 'Centre ton visage dans le cadre.' : 'Centre ton doigt dans le cercle.');
    return {
      lightOk, sharpOk, centerOk, ready: lightOk && sharpOk && centerOk,
      mean: Math.round(mean), sharp: Math.round(sharp), center,
      tip: tips.length ? tips.join(' ') : 'Bonne capture · tu peux enrôler ou vérifier.',
    };
  }

  function renderQuality(q) {
    const box = $('bioCamQuality'), tip = $('bioCamTip');
    if (!box || !q) return;
    box.textContent = '';
    const chip = (label, ok) => {
      const s = document.createElement('span');
      s.className = 'q-chip ' + (ok ? 'q-ok' : 'q-warn');
      s.textContent = (ok ? '✓ ' : '! ') + label;
      box.appendChild(s);
    };
    chip('Lumière', q.lightOk); chip('Netteté', q.sharpOk); chip('Centrage', q.centerOk);
    if (tip) tip.textContent = q.tip;
  }

  function startQualityLoop() {
    if (qualityTimer) clearInterval(qualityTimer);
    const tick = () => {
      const v = $('bioCamVideo');
      if (!stream || !v || !v.videoWidth || v.readyState < 2) return;
      lastQuality = measureQuality(v, camKind);
      renderQuality(lastQuality);
      if (camMode === 'test') {
        status($('bioCamMsg'), lastQuality.ready
          ? 'Caméra opérationnelle : lumière, netteté et centrage validés.'
          : 'Caméra active · ajuste la prise selon les conseils ci-dessus.', lastQuality.ready);
      }
    };
    tick();
    qualityTimer = setInterval(tick, 450);
  }

  function permissionHelp() {
    const iphone = /iPhone|iPad|iPod/i.test(navigator.userAgent);
    if (!window.isSecureContext) return 'Caméra impossible en HTTP. Ouvre https://helixia-app.onrender.com';
    return iphone
      ? 'Autorise la caméra : Réglages → Safari → Caméra (ou Réglages → Helixia → Caméra), puis Réessayer.'
      : 'Autorise la caméra dans la barre d’adresse (icône cadenas → Caméra), puis Réessayer.';
  }

  function cameraUnavailable(msg) {
    status($('bioCamMsg'), msg + ' ' + permissionHelp(), false, true);
    status(mainStatus(), msg, false, false);
    $('bioCamEnroll').hidden = true;
    $('bioCamVerify').hidden = true;
    $('bioCamTestEnroll').hidden = true;
    $('bioCamRetry').hidden = false;
    $('bioCamFile').hidden = false;
    $('bioCamSheet').hidden = false;
  }

  function fallbackFile() {
    const kind = camKind, mode = camMode;
    stopCamera();
    if (!kind) return;
    if (mode === 'login') {
      const inp = $(kind === 'face' ? 'quickFaceFile' : 'quickFpFile');
      if (!inp) return;
      inp.onchange = () => {
        const f = inp.files && inp.files[0]; inp.value = '';
        if (f) loginWithFile(kind, f);
      };
      inp.click();
    } else {
      const inp = $(mode === 'enroll'
        ? (kind === 'face' ? 'bioEnrollFace' : 'bioEnrollFingerprint')
        : (kind === 'face' ? 'bioVerifyFace' : 'bioVerifyFingerprint'));
      if (inp) inp.click();
    }
  }

  function openWithConstraints(constraints, timeoutMs) {
    const camPromise = navigator.mediaDevices.getUserMedia(constraints);
    let t;
    const timer = new Promise((_, rej) => {
      t = setTimeout(() => rej(Object.assign(new Error('timeout'), { name: 'TimeoutError' })), timeoutMs);
    });
    return Promise.race([camPromise, timer]).then(s => {
      clearTimeout(t);
      return s;
    }, e => {
      clearTimeout(t);
      camPromise.then(s => s.getTracks().forEach(t => t.stop())).catch(() => {});
      throw e;
    });
  }

  async function startCamera(kind, mode) {
    stopCamera();
    ensureCamSheet();
    camMode = mode || 'enroll';
    const v = $('bioCamVideo'), sheet = $('bioCamSheet'), guide = $('bioCamGuide');
    const bEnroll = $('bioCamEnroll'), bVerify = $('bioCamVerify');
    $('bioCamTitle').textContent = camMode === 'test' ? 'Tester ma caméra' : label(kind);
    bEnroll.textContent = camMode === 'login' ? 'Entrer' : 'Enrôler';
    bEnroll.hidden = camMode === 'verify' || camMode === 'test';
    bVerify.hidden = camMode !== 'verify';
    $('bioCamTestEnroll').hidden = camMode !== 'test';
    $('bioCamRetry').hidden = true;
    $('bioCamFile').hidden = true;
    status($('bioCamMsg'), 'Ouverture caméra…');
    sheet.hidden = false;
    if (!window.isSecureContext) {
      cameraUnavailable('Caméra indisponible ici.');
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      cameraUnavailable('Caméra indisponible dans ce navigateur. Ouvre Helixia dans Safari.');
      return;
    }
    const preferred = {
      video: { facingMode: kind === 'face' ? 'user' : 'environment', width: { ideal: 1280 }, height: { ideal: 960 } },
      audio: false
    };
    let s;
    try {
      s = await openWithConstraints(preferred, 8000);
    } catch (e) {
      if (e && e.name === 'NotAllowedError') {
        camRetry = () => startCamera(kind, mode);
        cameraUnavailable('Accès caméra refusé.');
        return;
      }
      // Certains appareils rejettent les contraintes : on réessaie en mode simple.
      try { s = await openWithConstraints({ video: true, audio: false }, 6000); }
      catch (e2) {
        camRetry = () => startCamera(kind, mode);
        const why = e2 && e2.name === 'NotAllowedError' ? 'Accès caméra refusé'
          : (e2 && e2.name === 'TimeoutError' ? 'Caméra non disponible' : 'Caméra inaccessible');
        cameraUnavailable(why + '.');
        return;
      }
    }
    stream = s; camKind = kind;
    v.srcObject = stream; sheet.hidden = false;
    guide.className = 'cam-guide ' + (kind === 'face' ? 'face' : 'fingerprint');
    try { await v.play(); } catch {}
    status(mainStatus(), camMode === 'test'
      ? 'Caméra ouverte · suis les indications de qualité.'
      : `${label(kind)} dans le cadre : ${camMode === 'login' ? 'Entrer' : (camMode === 'enroll' ? 'Enrôler' : 'Vérifier')}.`, true);
    startQualityLoop();
  }

  // Visage : image complète (Haar recadre côté serveur, cohérent avec une photo importée).
  // Empreinte : ne garder que la zone du cercle de guidage pour isoler les crêtes.
  function cropToGuide(v, kind) {
    const vw = v.videoWidth, vh = v.videoHeight;
    if (kind === 'face') return { x: 0, y: 0, w: vw, h: vh };
    const rect = v.getBoundingClientRect();
    if (!rect.width || !rect.height) return { x: 0, y: 0, w: vw, h: vh };
    const boxRatio = rect.width / rect.height, vidRatio = vw / vh;
    let visW = vw, visH = vh, offX = 0, offY = 0;
    if (vidRatio > boxRatio) { visW = vh * boxRatio; offX = (vw - visW) / 2; }
    else { visH = vw / boxRatio; offY = (vh - visH) / 2; }
    const scale = visW / rect.width;
    const gw = rect.width * 0.58;
    const x = Math.max(0, Math.round(offX + (rect.width - gw) / 2 * scale));
    const y = Math.max(0, Math.round(offY + (rect.height - gw) / 2 * scale));
    const w = Math.min(vw - x, Math.round(gw * scale)), h = Math.min(vh - y, Math.round(gw * scale));
    return { x, y, w, h };
  }
  async function captureCamera(mode) {
    const v = $('bioCamVideo');
    if (!v || !v.videoWidth || !camKind || busy) return;
    busy = true;
    if (lastQuality && !lastQuality.ready) UI.toast('Qualité perfectible : ' + lastQuality.tip, 'err');
    status($('bioCamMsg'), 'Traitement…');
    const cr = cropToGuide(v, camKind);
    const canvas = document.createElement('canvas');
    canvas.width = cr.w; canvas.height = cr.h;
    canvas.getContext('2d').drawImage(v, cr.x, cr.y, cr.w, cr.h, 0, 0, cr.w, cr.h);
    const bin = atob(canvas.toDataURL('image/png').split(',')[1]);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const kind = camKind;
    stopCamera();
    const file = new File([bytes], 'capture.png', { type: 'image/png' });
    try {
      if (mode === 'login') await loginWithFile(kind, file);
      else await action(kind, mode, file);
    } finally { busy = false; }
  }
  const camFace = $('bioCamFace'), camFp = $('bioCamFingerprint');
  if (camFace) camFace.onclick = () => startCamera('face', 'enroll');
  if (camFp) camFp.onclick = () => startCamera('fingerprint', 'enroll');

  // Enrôler / Vérifier ouvrent la caméra directement ; "Choisir une photo" reste un repli explicite.
  const actionBtn = (id, kind, mode) => {
    const b = $(id); if (!b) return;
    b.onclick = () => startCamera(kind, mode);
  };
  actionBtn('bioEnrollFaceBtn', 'face', 'enroll');
  actionBtn('bioVerifyFaceBtn', 'face', 'verify');
  actionBtn('bioEnrollFingerprintBtn', 'fingerprint', 'enroll');
  actionBtn('bioVerifyFingerprintBtn', 'fingerprint', 'verify');
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && $('bioCamSheet') && !$('bioCamSheet').hidden) stopCamera();
  });

  async function loginWithFile(kind, file) {
    const st = $('bioLoginStatus');
    status(st, 'Vérification…');
    const fd = new FormData(); fd.append('kind', kind); fd.append('image', file);
    try { await send('/api/biometrics/login', fd); window.location.href = '/'; }
    catch (err) { status(st, err.message, false, true); }
  }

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

  // Accès direct : Visage / Empreinte en un geste → caméra (1:N, sans identifiant)
  document.querySelectorAll('[data-quick]').forEach(btn => {
    btn.onclick = () => startCamera(btn.dataset.quick, 'login');
  });

  if ($('bioStatus')) loadStatus();

  // API publique pour l'onboarding et le bouton « Tester ma caméra » de l'accueil
  window.HLX = Object.assign({}, window.HLX, {startCamera, stopCamera, measureQuality});
})();
