/* Helixia — coque applicative : thème, navigation, palette, toasts, dialogues */
(function () {
  const $ = s => document.querySelector(s);
  const $$ = s => [...document.querySelectorAll(s)];
  const host = $('#overlayHost');

  /* Thème */
  const saved = localStorage.getItem('hlx-theme');
  if (saved === 'light' || saved === 'dark') document.documentElement.dataset.theme = saved;
  const themeBtn = $('#themeBtn');
  if (themeBtn) themeBtn.onclick = () => {
    const next = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
    document.documentElement.dataset.theme = next;
    localStorage.setItem('hlx-theme', next);
    const meta = document.querySelector('meta[name=theme-color]');
    if (meta) meta.content = next === 'light' ? '#f3f6fb' : '#0d9488';
  };

  /* Navigation par vues */
  const titles = {home:'Accueil', analyse:'Analyse', bio:'Biométrie', ia:'Intelligence', history:'Historique', admin:'Administration'};
  function view(name) {
    if (!titles[name] || !$('#view-' + name)) return;
    $$('.view').forEach(v => { v.hidden = v.id !== 'view-' + name; });
    $$('.nav-item[data-view]').forEach(b => {
      const on = b.dataset.view === name;
      b.classList.toggle('active', on);
      if (on) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
    });
    const crumb = $('#crumb'); if (crumb) crumb.textContent = titles[name];
    if (location.hash !== '#' + name && window.history && window.history.replaceState) window.history.replaceState(null, '', '#' + name);
    window.dispatchEvent(new CustomEvent('hlx:view', {detail: name}));
  }
  $$('[data-view]').forEach(b => b.addEventListener('click', () => view(b.dataset.view)));
  const initial = location.hash.replace('#', '');
  view(titles[initial] ? initial : 'home');
  window.addEventListener('hashchange', () => { const h = location.hash.replace('#',''); if (titles[h]) view(h); });

  /* Toasts */
  function toast(msg, kind = '') {
    const stack = $('#toastStack'); if (!stack) return;
    const t = document.createElement('div');
    t.className = 'toast ' + (kind || '');
    t.textContent = msg;
    stack.appendChild(t);
    setTimeout(() => { t.style.opacity = '0'; t.style.transition = 'opacity .25s'; setTimeout(() => t.remove(), 260); }, 3800);
  }

  /* Overlay générique */
  function closeOverlay() { if (host) host.textContent = ''; }
  function overlay(content) {
    if (!host) return null;
    host.textContent = '';
    const bg = document.createElement('div'); bg.className = 'overlay';
    bg.appendChild(content);
    bg.addEventListener('click', e => { if (e.target === bg) closeOverlay(); });
    host.appendChild(bg);
    return bg;
  }
  function confirmDialog(message, okLabel = 'Confirmer') {
    return new Promise(resolve => {
      const box = document.createElement('div'); box.className = 'dialog';
      const h = document.createElement('h3'); h.textContent = 'Confirmation';
      const p = document.createElement('p'); p.textContent = message;
      const row = document.createElement('div'); row.className = 'row';
      const no = document.createElement('button'); no.className = 'btn s'; no.type = 'button'; no.textContent = 'Annuler';
      const yes = document.createElement('button'); yes.className = 'btn'; yes.type = 'button'; yes.textContent = okLabel;
      row.append(no, yes); box.append(h, p, row);
      const bg = overlay(box);
      if (!bg) { resolve(confirm(message)); return; }
      const done = v => { closeOverlay(); resolve(v); };
      no.onclick = () => done(false); yes.onclick = () => done(true);
      yes.focus();
    });
  }
  function promptDialog(message, value = '') {
    return new Promise(resolve => {
      const box = document.createElement('div'); box.className = 'dialog';
      const h = document.createElement('h3'); h.textContent = 'Lien de partage';
      const p = document.createElement('p'); p.textContent = message;
      const inp = document.createElement('input'); inp.type = 'text'; inp.readOnly = true; inp.value = value;
      const row = document.createElement('div'); row.className = 'row';
      const copy = document.createElement('button'); copy.className = 'btn s'; copy.type = 'button'; copy.textContent = 'Copier';
      const ok = document.createElement('button'); ok.className = 'btn'; ok.type = 'button'; ok.textContent = 'Fermer';
      row.append(copy, ok); box.append(h, p, inp, row);
      const bg = overlay(box);
      if (!bg) { resolve(prompt(message, value)); return; }
      copy.onclick = async () => { try { await navigator.clipboard.writeText(value); toast('Copié.', 'ok'); } catch { inp.select(); } };
      ok.onclick = () => { closeOverlay(); resolve(value); };
      inp.focus(); inp.select();
    });
  }

  /* QR du rapport lié au PDF partagé + empreinte SHA-256 */
  function shareDialog(d) {
    const box = document.createElement('div'); box.className = 'dialog share-dialog';
    const h = document.createElement('h3'); h.textContent = 'QR du rapport';
    const p = document.createElement('p'); p.textContent = 'Scanne ce QR pour ouvrir le PDF partagé (actif 7 jours).';
    box.append(h, p);
    if (d.qr) {
      const img = document.createElement('img'); img.className = 'share-qr';
      img.src = d.qr; img.alt = 'QR menant au rapport PDF';
      box.appendChild(img);
    }
    const inp = document.createElement('input'); inp.type = 'text'; inp.readOnly = true; inp.value = d.url || '';
    box.appendChild(inp);
    if (d.fingerprint) {
      const fp = document.createElement('p'); fp.className = 'hash-line';
      fp.textContent = 'Empreinte SHA-256 du rapport : ' + d.fingerprint;
      box.appendChild(fp);
    }
    const row = document.createElement('div'); row.className = 'row';
    const copy = document.createElement('button'); copy.className = 'btn s'; copy.type = 'button'; copy.textContent = 'Copier le lien';
    const dl = document.createElement('a'); dl.className = 'btn s'; dl.textContent = 'QR PNG';
    if (d.qr) { dl.href = d.qr; dl.download = 'helixia-qr-rapport.png'; }
    else dl.hidden = true;
    const ok = document.createElement('button'); ok.className = 'btn'; ok.type = 'button'; ok.textContent = 'Fermer';
    row.append(copy, dl, ok); box.append(row);
    const bg = overlay(box);
    if (!bg) { promptDialog('Lien actif 7 jours', d.url); return; }
    copy.onclick = async () => { try { await navigator.clipboard.writeText(d.url); toast('Lien copié.', 'ok'); } catch { inp.select(); } };
    ok.onclick = () => closeOverlay();
    inp.focus(); inp.select();
  }

  /* Palette de commandes (tableau de bord uniquement) */
  const hasViews = !!$('.view');
  const commands = [
    {label:'Accueil', key:'G puis A', run:()=>view('home')},
    {label:'Nouvelle analyse', key:'⌘ K', run:()=>view('analyse')},
    {label:'Biométrie', key:'', run:()=>view('bio')},
    {label:'Intelligence', key:'', run:()=>view('ia')},
    {label:'Historique', key:'', run:()=>view('history')},
    {label:'Mon compte', key:'', run:()=>{ location.href='/account'; }},
  ];
  if ($('#view-admin')) commands.push({label:'Administration', key:'', run:()=>view('admin')});
  const paletteBtn = $('#paletteBtn');
  function openPalette() {
    const box = document.createElement('div'); box.className = 'palette';
    const inp = document.createElement('input'); inp.type = 'search'; inp.placeholder = 'Aller à…'; inp.setAttribute('aria-label','Recherche rapide');
    const list = document.createElement('div'); list.className = 'palette-list';
    box.append(inp, list);
    const render = q => {
      list.textContent = '';
      const items = commands.filter(c => c.label.toLowerCase().includes(q.toLowerCase()));
      items.forEach((c, i) => {
        const row = document.createElement('div'); row.className = 'palette-item' + (i === 0 ? ' sel' : '');
        row.textContent = c.label;
        if (c.key) { const k = document.createElement('kbd'); k.textContent = c.key; row.appendChild(k); }
        row.onclick = () => { closeOverlay(); c.run(); };
        list.appendChild(row);
      });
      if (!items.length) { const e = document.createElement('div'); e.className = 'palette-item mu'; e.textContent = 'Aucun résultat'; list.appendChild(e); }
    };
    render('');
    const bg = overlay(box);
    if (!bg) return;
    inp.oninput = () => render(inp.value);
    inp.onkeydown = e => {
      if (e.key === 'Escape') { closeOverlay(); return; }
      if (e.key === 'Enter') { const first = list.querySelector('.palette-item:not(.mu)'); if (first) first.click(); }
    };
    inp.focus();
  }
  /* L'identité affichée suit toujours la session active + jeton CSRF rafraîchi sans rechargement */
  const identityCode = $('#copyCode')?.dataset.code || $('.sidebar-foot .code')?.textContent.trim();
  let checking = false;
  const setCsrf = tok => {
    const m = document.querySelector('meta[name=csrf]');
    if (m && tok && m.content !== tok) m.content = tok;
  };
  const checkIdentity = async () => {
    if (checking || document.hidden || !identityCode) return;
    checking = true;
    try {
      const r = await fetch('/api/me', {cache:'no-store'});
      setCsrf(r.headers.get('X-CSRF-Token'));
      if (!r.ok || (await r.json()).code !== identityCode) location.reload();
    } catch {}
    finally { checking = false; }
  };
  if (identityCode) {
    document.addEventListener('visibilitychange', () => { if (!document.hidden) checkIdentity(); });
    window.addEventListener('focus', checkIdentity);
    setInterval(checkIdentity, 3 * 60 * 1000); // maintient la session active pendant une saisie
  }

  /* Onboarding en 3 gestes à la première connexion */
  const onboardKey = 'hlx-onboard-' + (identityCode || 'defaut');
  function onboarding(force) {
    if (!host || !$('#view-home')) return;
    if (!force) { try { if (localStorage.getItem(onboardKey) === '1') return; } catch {} }
    const box = document.createElement('div'); box.className = 'dialog onboard';
    const h = document.createElement('h3'); h.textContent = 'Bienvenue dans Helixia';
    const p = document.createElement('p'); p.className = 'mu small';
    p.textContent = 'Trois gestes pour prendre en main ton espace. Démonstration pédagogique.';
    box.append(h, p);
    const steps = document.createElement('div'); steps.className = 'onboard-steps';
    const makeStep = (n, title, desc, label, run) => {
      const card = document.createElement('div'); card.className = 'step-card';
      const head = document.createElement('div'); head.className = 'step-head';
      const badge = document.createElement('span'); badge.className = 'step-num'; badge.textContent = String(n);
      const b = document.createElement('b'); b.textContent = title;
      head.append(badge, b);
      const txt = document.createElement('p'); txt.textContent = desc;
      const btn = document.createElement('button'); btn.className = 'btn s'; btn.type = 'button'; btn.textContent = label;
      btn.onclick = () => {
        try { localStorage.setItem(onboardKey, '1'); } catch {}
        closeOverlay();
        if (window.HLX && window.HLX[run]) window.HLX[run]();
      };
      card.append(head, txt, btn);
      steps.appendChild(card);
    };
    makeStep(1, 'Enrôle ton visage', 'Autorise la caméra, place ton visage dans le cadre puis enrôle.', 'Ouvrir la caméra', 'onboardFace');
    makeStep(2, 'Lance une analyse', 'Charge deux profils STR (A et B) ou importe un CSV / QR.', 'Ouvrir Analyse', 'onboardAnalyze');
    makeStep(3, 'Lis ton rapport', 'Découvre un résultat commenté en phrases simples en un clic.', 'Voir un exemple', 'runExample');
    box.appendChild(steps);
    const row = document.createElement('div'); row.className = 'row';
    const skip = document.createElement('button'); skip.className = 'link-btn'; skip.type = 'button'; skip.textContent = 'Passer ce guide';
    skip.onclick = () => { try { localStorage.setItem(onboardKey, '1'); } catch {} closeOverlay(); };
    row.appendChild(skip); box.appendChild(row);
    overlay(box);
  }

  window.HLX = Object.assign({}, window.HLX, {
    toast, confirm:confirmDialog, prompt:promptDialog, shareDialog, view, closeOverlay, showGuide:() => onboarding(true),
    onboardFace:() => { if (window.HLX.startCamera) window.HLX.startCamera('face', 'enroll'); },
    onboardAnalyze:() => { view('analyse'); setTimeout(() => $('#ta') && $('#ta').focus(), 80); },
  });
  /* iPhone Safari : rappel discret pour installer la PWA (icône + plein écran) */
  const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent || '');
  const isStandalone = window.matchMedia?.('(display-mode: standalone)').matches || navigator.standalone === true;
  const iosKey = 'hlx-ios-hint';
  if (isIOS && !isStandalone && !host && (() => { try { return localStorage.getItem(iosKey) !== '1'; } catch { return true; } })()) {
    const bar = document.createElement('div'); bar.className = 'ios-install-hint';
    bar.innerHTML = '<span><b>Installer Helixia</b> · Partager → Sur l’écran d’accueil</span>';
    const close = document.createElement('button'); close.className = 'icon-btn'; close.type = 'button';
    close.setAttribute('aria-label', 'Fermer'); close.textContent = '✕';
    close.onclick = () => { try { localStorage.setItem(iosKey, '1'); } catch {} bar.remove(); };
    bar.appendChild(close); document.body.appendChild(bar);
  }

  setTimeout(() => onboarding(false), 700);
  if (paletteBtn && hasViews) paletteBtn.onclick = openPalette;
  if (!hasViews) return;
  document.addEventListener('keydown', e => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openPalette(); }
    else if (e.key === 'Escape' && host && host.firstChild) closeOverlay();
    else if (!e.metaKey && !e.ctrlKey && !e.altKey && !['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName)) {
      const map = {a:'analyse', h:'home', b:'bio', i:'ia', s:'history'};
      if (map[e.key.toLowerCase()] && $('#view-' + map[e.key.toLowerCase()])) view(map[e.key.toLowerCase()]);
    }
  });

})();
