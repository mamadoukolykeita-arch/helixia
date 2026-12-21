const csrfMeta = document.querySelector('meta[name=csrf]');
const csrf = csrfMeta ? csrfMeta.content : '';
const $ = s => document.querySelector(s);
const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x !== undefined) e.textContent = x; return e; };
const statusBox = (node, msg, kind='mu') => { if (!node) return; node.className = kind; node.textContent = msg; };
const setBusy = (btn, busy, label) => {
  if (!btn) return;
  if (!btn.dataset.label) btn.dataset.label = btn.textContent.trim();
  btn.disabled = !!busy;
  btn.setAttribute('aria-busy', busy ? 'true' : 'false');
  btn.textContent = '';
  if (busy) { const sp = el('span', 'spinner'); sp.setAttribute('aria-hidden','true'); btn.appendChild(sp); btn.appendChild(document.createTextNode(' ' + (label || 'Chargement…'))); }
  else { btn.textContent = btn.dataset.label; }
};
async function api(url, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  if (opts.method && opts.method !== 'GET') headers['X-CSRFToken'] = csrf;
  if (opts.body && !(opts.body instanceof FormData) && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
  let r;
  try { r = await fetch(url, Object.assign({}, opts, { headers })); }
  catch (e) { throw new Error('Impossible de joindre le serveur. Vérifie ta connexion.'); }
  const ct = (r.headers.get('content-type') || '');
  const data = ct.includes('application/json') ? await r.json().catch(() => ({})) : await r.text().catch(() => '');
  if (!r.ok) {
    if (r.status === 401) { window.location.href = '/login?next=' + encodeURIComponent(location.pathname); throw new Error('Session expirée.'); }
    const msg = (data && (data.error || (data.errors && data.errors.join(' · ')))) || (typeof data === 'string' && data) || `Erreur ${r.status}. Réessaie.`;
    const err = new Error(msg); err.status = r.status; err.data = data; throw err;
  }
  return data;
}
const post = (u, b) => api(u, {method:'POST', body: JSON.stringify(b)});
document.querySelectorAll('[data-sc]').forEach(b => b.onclick = async () => {
  try { const d = await post('/api/scenario', {kind: b.dataset.sc}); $('#ta').value = d.a; $('#tb').value = d.b; statusBox($('#importStatus'), `Scénario « ${b.textContent.trim()} » chargé. Tu peux lancer l’analyse.`, 'mu ok'); $('#ta').focus(); }
  catch(e){ statusBox($('#importStatus'), e.message, 'err'); }
});
async function history() {
  const h = $('#hist'); if(!h) return; h.textContent = 'Chargement…';
  try {
    const rows = await api('/api/history'); h.textContent = '';
    if (!rows.length) { h.appendChild(el('p','empty','Aucune analyse pour le moment. Lance une première analyse pour voir ton historique ici.')); return; }
    rows.forEach(a => {
      const line = el('div', 'hist-row');
      line.appendChild(el('span', '', `${a.date} · ${a.verdict} · log10 LR ${a.lr}`));
      const pdf = el('a', '', 'PDF'); pdf.href = '/api/report/' + a.id;
      pdf.title = 'Télécharger le rapport PDF'; line.appendChild(pdf);
      h.appendChild(line);
    });
  } catch(e){ h.textContent = ''; h.appendChild(el('p','err', e.message)); }
}

async function importFile(file, target) {
  const st = $('#importStatus'); if (!file || !st) return;
  statusBox(st, 'Import en cours…', 'mu');
  try {
    const fd = new FormData(); fd.append('file', file);
    const d = await api('/api/import', {method: 'POST', body: fd});
    $(target).value = d.text;
    statusBox(st, `${d.loci} loci importés dans l’échantillon ${target === '#ta' ? 'A' : 'B'}.`, 'mu ok');
  } catch(e){ statusBox(st, e.message, 'err'); }
  finally { const inp = target === '#ta' ? $('#fileA') : $('#fileB'); if(inp) inp.value = ''; }
}
const fa = $('#fileA'); if (fa) fa.onchange = () => importFile(fa.files[0], '#ta');
const fb = $('#fileB'); if (fb) fb.onchange = () => importFile(fb.files[0], '#tb');

async function loadCharts() {
  const box = $('#charts'); if (!box) return;
  box.textContent = 'Chargement des graphiques…';
  try {
    const d = await api('/api/charts'); box.textContent = '';
    const items = [['Courbes ROC (un contre tous)', d.roc], ['Métriques des modèles', d.bars], ['Matrice de confusion', d.confusion]];
    let n = 0;
    items.forEach(([title, src]) => {
      if (!src) return; n++;
      const fig = el('figure'); const img = el('img');
      img.src = src; img.alt = title; img.loading = 'lazy'; fig.appendChild(img);
      fig.appendChild(el('figcaption', '', title)); box.appendChild(fig);
    });
    if (!n) box.appendChild(el('p','mu','Aucun graphique disponible pour le moment.'));
  } catch(e){ box.textContent=''; box.appendChild(el('p','err', e.message)); }
}

function renderConfusion(container, title, cm) {
  if (!cm || !cm.labels) return;
  const det = el('details'); det.appendChild(el('summary','', title));
  const t = el('table'); const hr = el('tr'); hr.appendChild(el('th','','Réel \\ Prédit'));
  cm.labels.forEach(l => hr.appendChild(el('th','',l))); t.appendChild(hr);
  cm.matrix.forEach((row,i) => { const tr = el('tr'); tr.appendChild(el('th','',cm.labels[i])); row.forEach(v => tr.appendChild(el('td','',String(v)))); t.appendChild(tr); });
  det.appendChild(t); container.appendChild(det);
}
function renderMetrics(d) {
  const box = $('#metrics'); if (!box) return; box.textContent = '';
  const cls = d.classification || {}; const reg = (d.regression || {}).linear_regression;
  box.appendChild(el('p', 'mu', `Jeu de test indépendant : ${d.dataset.test_size} échantillons (bruit ${d.dataset.test_noise}).`));
  const t = el('table'); const hr = el('tr'); ['Modèle', 'Type', 'Accuracy', 'Précision', 'Rappel', 'F1'].forEach(x => hr.appendChild(el('th', '', x))); t.appendChild(hr);
  const rows = [
    ['Forêt aléatoire', 'Classification', cls.random_forest],
    ['Arbre de décision', 'Classification', cls.decision_tree],
  ];
  rows.forEach(([name, type, m]) => { if (!m) return; const tr = el('tr'); [name, type, (m.accuracy*100).toFixed(1)+' %', (m.precision_macro*100).toFixed(1)+' %', (m.recall_macro*100).toFixed(1)+' %', (m.f1_macro*100).toFixed(1)+' %'].forEach(x => tr.appendChild(el('td', '', x))); t.appendChild(tr); });
  box.appendChild(t);
  if (reg) {
    box.appendChild(el('p', '', `Régression linéaire (cible : score d'anomalie) — MAE : ${reg.mae} · RMSE : ${reg.rmse} · R² : ${reg.r2}`));
  }
  const rf = cls.random_forest; if (rf && rf.per_class) {
    const det = el('details'); const sum = el('summary', '', 'Détail par classe (forêt aléatoire)'); det.appendChild(sum);
    const t2 = el('table'); const hr2 = el('tr'); ['Classe', 'Précision', 'Rappel', 'F1', 'Support'].forEach(x => hr2.appendChild(el('th','',x))); t2.appendChild(hr2);
    Object.entries(rf.per_class).forEach(([k, v]) => { const tr = el('tr'); [k, (v.precision*100).toFixed(1)+' %', (v.recall*100).toFixed(1)+' %', (v.f1*100).toFixed(1)+' %', String(v.support)].forEach(x => tr.appendChild(el('td','',x))); t2.appendChild(tr); });
    det.appendChild(t2); box.appendChild(det);
  }
  renderConfusion(box, 'Matrice de confusion — Forêt aléatoire', rf && rf.confusion_matrix);
  const dt = cls.decision_tree; renderConfusion(box, 'Matrice de confusion — Arbre de décision', dt && dt.confusion_matrix);
}

async function loadMetrics() {
  const box = $('#metrics'); if (!box) return;
  box.textContent = 'Chargement des métriques…';
  try { renderMetrics(await api('/api/metrics')); }
  catch(e){ box.textContent=''; box.appendChild(el('p','err', e.message)); }
}

async function loadFreqSets() {
  const sel = $('#freqSet'); if (!sel) return;
  try {
    const d = await api('/api/freq-sets'); sel.textContent='';
    d.sets.forEach(s => { const o = el('option','', `${s.label} (${s.id})`); o.value = s.id; if (s.active) o.selected = true; sel.appendChild(o); });
    const st = $('#freqStatus'); if (st) st.textContent = `Jeu actif : ${d.active}`;
  } catch(e){ const st=$('#freqStatus'); if(st) statusBox(st, e.message,'err'); }
}

const goBtn = $('#go');
if (goBtn) goBtn.onclick = async () => {
  const eb = $('#errs'); eb.textContent = '';
  const outCard = $('#res'); const o = $('#out'); const pdf = $('#dlPdf');
  setBusy(goBtn, true, 'Analyse en cours…');
  try {
    const d = await post('/api/analyze', {a: $('#ta').value, b: $('#tb').value});
    outCard.hidden = false; o.textContent = '';
    if (pdf && d.id) { pdf.hidden = false; pdf.href = '/api/report/' + d.id; }
    const v = el('div', 'verdict'); v.appendChild(el('b', '', d.verdict)); o.appendChild(v);
    const c = d.counts;
    const kp = el('div','kpis');
    const addKpi = (val, label) => { const k=el('div','kpi',''); k.appendChild(el('b','',val)); k.appendChild(el('span','',label)); kp.appendChild(k); };
    addKpi(`${c.identical}/13`, 'Loci identiques');
    addKpi(String(d.log10_lr), 'log10 LR cumulé');
    addKpi(d.p_value < 0.001 ? '< 0,001' : d.p_value.toFixed(3), 'p-valeur (simulation)');
    addKpi(String(d.anomaly), 'Indice d’anomalie /100');
    o.appendChild(kp);
    [`Loci identiques : ${c.identical}/13 · partiels : ${c.partial} · discordants : ${c.discordant} · manquants : ${c.missing}`,
     `log10 LR cumulé : ${d.log10_lr} · p-valeur (simulation) : ${d.p_value < 0.001 ? '< 0,001' : d.p_value.toFixed(3)}`,
     `Indice d’anomalie : ${d.anomaly}/100`,
     `IA (forêt aléatoire) : ${Object.entries(d.ml).map(([k, p]) => k + ' ' + Math.round(p * 100) + ' %').join(' · ')}`].forEach(t => o.appendChild(el('p', '', t)));
    if (d.ml_models) {
      if (d.ml_models.decision_tree) o.appendChild(el('p','', `IA (arbre de décision) : ${Object.entries(d.ml_models.decision_tree).map(([k,p])=>k+' '+Math.round(p*100)+' %').join(' · ')}`));
      if (d.ml_models.linear_regression) o.appendChild(el('p','', `Régression linéaire (score d'anomalie prédit) : ${d.ml_models.linear_regression.anomaly_score_pred} / 100`));
    }
    o.appendChild(el('p', '', `Empreintes SHA-256 : A ${d.hash_a} · B ${d.hash_b}`));
    o.appendChild(el('p', 'mu', 'Limites : fréquences alléliques synthétiques, 13 loci, résultat pédagogique non probant juridiquement.'));
    const t = $('#tbl'); t.textContent = ''; const hr = el('tr'); ['Locus', 'A', 'B', 'Statut', 'LR'].forEach(x => hr.appendChild(el('th', '', x))); t.appendChild(hr);
    d.rows.forEach(w => { const tr = el('tr'); [w.locus, w.a ? w.a.join('/') : '—', w.b ? w.b.join('/') : '—', w.status, w.lr >= 1000 ? w.lr.toExponential(1) : w.lr.toFixed(3)].forEach(x => tr.appendChild(el('td', '', x))); t.appendChild(tr); });
    try { localStorage.setItem('helixia_onboarding_done','1'); const ob=$('#onboarding'); if(ob) ob.hidden=true; const gd=$('#guideDetails'); if(gd) gd.open=true; } catch {}
    outCard.scrollIntoView({behavior:'smooth', block:'start'});
    history();
  } catch(e) {
    const errs = (e.data && e.data.errors) ? e.data.errors : [e.message || 'Erreur.'];
    errs.forEach(msg => eb.appendChild(el('div', 'err', msg)));
    eb.focus && eb.focus();
  } finally {
    setBusy(goBtn, false);
  }
};
async function exportCsv(){
  const btn = document.getElementById('exportCsv');
  setBusy(btn, true, 'Export…');
  try {
    const rows = await api('/api/export');
    if(!rows.length){ statusBox($('#exportStatus'), 'Aucune analyse à exporter.', 'mu'); return; }
    const cols = Object.keys(rows[0]);
    const esc = v => '"' + String(v ?? '').replace(/"/g,'""') + '"';
    const csv = [cols.join(',')].concat(rows.map(row => cols.map(c => esc(row[c])).join(','))).join('\n');
    const blob = new Blob([csv], {type:'text/csv;charset=utf-8;'});
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'helixia_historique.csv';
    document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(a.href);
    statusBox($('#exportStatus'), `${rows.length} analyse(s) exportée(s).`, 'mu ok');
  } catch(e){ statusBox($('#exportStatus'), e.message, 'err'); }
  finally { setBusy(btn, false); }
}
const ex = document.getElementById('exportCsv'); if(ex) ex.onclick = exportCsv;
const rm = document.getElementById('refreshMetrics'); if (rm) rm.onclick = async () => { setBusy(rm, true, 'Actualisation…'); try{ await loadMetrics(); } finally{ setBusy(rm,false);} };
const tm = document.getElementById('trainMl'); if (tm) tm.onclick = async () => {
  if (!confirm('Ré-entraîner les modèles maintenant ? Cela peut prendre un moment.')) return;
  setBusy(tm, true, 'Entraînement…');
  try {
    const m = await post('/api/admin/train-ml', {});
    renderMetrics({
      dataset: m.dataset || {test_size: (m.classification && 1500) || 0, test_noise: 0.08},
      classification: m.classification || {},
      regression: m.regression || {}
    });
    statusBox($('#metricsStatus'), 'Modèles ré-entraînés avec succès.', 'mu ok');
  } catch(e){ statusBox($('#metricsStatus'), e.message, 'err'); }
  finally { setBusy(tm, false); }
};
const af = document.getElementById('applyFreq'); if (af) af.onclick = async () => {
  const sel = $('#freqSet'); if(!sel) return;
  if (!confirm(`Appliquer le jeu de fréquences « ${sel.value} » ?`)) return;
  setBusy(af, true, 'Application…');
  try {
    const d = await post('/api/freq-sets', {name: sel.value});
    statusBox($('#freqStatus'), `Jeu actif : ${d.active} (appliqué).`, 'mu ok');
  } catch(e){ statusBox($('#freqStatus'), e.message, 'err'); }
  finally { setBusy(af, false); }
};
const onboard = $('#onboarding');
const hideOnboard = () => { if(onboard) onboard.hidden = true; try{ localStorage.setItem('helixia_onboarding_done','1'); }catch{} };
const showOnboard = () => { if(onboard) onboard.hidden = false; };
if (onboard) {
  try { if (localStorage.getItem('helixia_onboarding_done') === '1') onboard.hidden = true; } catch {}
}
const tryExample = $('#tryExample');
if (tryExample) tryExample.onclick = async () => {
  const btn = document.querySelector('[data-sc="same"]');
  if (btn) { btn.click(); statusBox($('#importStatus'), 'Exemple chargé. Clique sur « Analyser » pour voir le rapport.', 'mu ok'); }
  const gd = $('#guideDetails'); if (gd) gd.open = false;
  $('#go')?.scrollIntoView({behavior:'smooth', block:'center'});
};
const openGuide = $('#openGuide');
if (openGuide) openGuide.onclick = () => { const gd=$('#guideDetails'); if(gd){ gd.open = true; gd.scrollIntoView({behavior:'smooth', block:'start'}); } };
const dismissOnboarding = $('#dismissOnboarding');
if (dismissOnboarding) dismissOnboarding.onclick = hideOnboard;

if ($('#hist')) history().then?.(() => {});
if ($('#metrics')) loadMetrics();
if ($('#freqSet')) loadFreqSets();
if ($('#charts')) loadCharts();

// show onboarding again only when no history and no result? keep hidden once dismissed

