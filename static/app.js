const csrfToken = () => (document.querySelector('meta[name=csrf]') || {}).content || '';
const UI = window.HLX || {toast:()=>{}, confirm:(m)=>Promise.resolve(confirm(m)), prompt:(m,v)=>Promise.resolve(prompt(m,v))};
const $ = s => document.querySelector(s);
const copyText = async (txt) => { try { await navigator.clipboard.writeText(txt); UI.toast('Copié.', 'ok'); } catch { UI.toast('Copie impossible.', 'err'); } };
const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x !== undefined) e.textContent = x; return e; };
const statusBox = (node, msg, kind='mu') => { if (!node) return; node.className = (node.id === 'bioStatus' ? 'mu ' : '') + kind; node.textContent = msg; };
const fmtP = p => typeof p === 'number' ? (p < 0.001 ? '< 0,001' : p.toFixed(3).replace('.', ',')) : '—';
const statusFr = s => s === 'identical' ? 'identique' : s === 'partial' ? 'partiel' : s === 'discordant' ? 'discordant' : 'manquant';
const verdictPlain = v => {
  if (/Exclusion/i.test(v)) return 'Les deux profils ne correspondent pas : trop de loci sont discordants.';
  if (/forte/i.test(v)) return 'Les deux profils correspondent sur presque tous les loci.';
  if (/parenté/i.test(v)) return 'Un allèle est partagé à chaque locus : piste de parenté (non quantifiée par ce modèle).';
  if (/compatible/i.test(v)) return 'Les profils sont compatibles, mais le résultat reste à confirmer.';
  return 'Données insuffisantes ou ambiguës : vérifie la saisie ou ajoute des loci.';
};
const lrPlain = x => {
  const lr = Number(x);
  if (!isFinite(lr)) return 'Rapport de vraisemblance non disponible.';
  if (lr < 0) return `Rapport négatif (${lr.toFixed(1)}) : les données penchent plutôt vers deux origines distinctes.`;
  const approx = lr >= 3 ? ` (≈ ${new Intl.NumberFormat('fr-FR', {notation:'compact', maximumFractionDigits:1}).format(Math.pow(10, lr))})` : '';
  return `B est ≈ 10^${lr.toFixed(1)} fois plus probable si A et B viennent de la même personne que de deux personnes au hasard${approx}.`;
};
const pPlain = (p, identical) => {
  const val = Number(p);
  if (!isFinite(val)) return 'Probabilité non disponible.';
  const pct = val < 0.001 ? 'moins de 0,1 %' : (val * 100).toFixed(1).replace('.', ',') + ' %';
  return `Sur 3 000 profils tirés au hasard, obtenir au moins ${identical} loci identiques arrive dans ${pct} des cas : plus c’est petit, plus la concordance est rare par hasard.`;
};
const downloadBlob = (blob, name) => {
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000); // iOS Safari annule si révoqué immédiatement
};
const setBusy = (btn, busy, label) => {
  if (!btn) return;
  if (busy) {
    if (btn.dataset.html === undefined) btn.dataset.html = btn.innerHTML;
    btn.disabled = true;
    btn.setAttribute('aria-busy', 'true');
    btn.textContent = '';
    const sp = el('span', 'spinner'); sp.setAttribute('aria-hidden', 'true');
    btn.appendChild(sp);
    if (label) btn.appendChild(document.createTextNode(' ' + label));
  } else {
    if (btn.dataset.html !== undefined) btn.innerHTML = btn.dataset.html;
    btn.disabled = false;
    btn.setAttribute('aria-busy', 'false');
  }
};
async function api(url, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  if (opts.method && opts.method !== 'GET') headers['X-CSRFToken'] = csrfToken();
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
  try {
    const d = await post('/api/scenario', {kind: b.dataset.sc});
    $('#ta').value = d.a; $('#tb').value = d.b;
    $('#ta').dispatchEvent(new Event('input')); $('#tb').dispatchEvent(new Event('input'));
    statusBox($('#importStatus'), 'Scénario chargé.', 'mu ok'); $('#ta').focus();
  }
  catch(e){ statusBox($('#importStatus'), e.message, 'err'); }
});
let histPage = 1;
function renderAnalysis(d, opts={}) {
  const outCard = $('#res'); const o = $('#out'); const pdf = $('#dlPdf');
  outCard.hidden = false; o.textContent = '';
  if (pdf && d.id) { pdf.hidden = false; pdf.href = '/api/report/' + d.id; }
  const card = $('#dlCard');
  if (card) { card.hidden = !d.id; card.href = d.id ? ('/api/analysis/' + d.id + '/card.png') : '#'; }
  const shareBtn = $('#shareReport');
  if (shareBtn) { shareBtn.hidden = !d.id; shareBtn.dataset.id = d.id || ''; }
  const c = d.counts || {};
  const pct = Math.round((Number(c.identical ?? 0) / 13) * 100);
  const bad = /exclusion|différent/i.test(d.verdict);
  const warn = /mosaï|partiel|faible/i.test(d.verdict);
  const hero = el('div', 'res-hero');
  const ring = el('div', 'score-ring' + (bad ? ' bad' : warn ? ' warn' : ''));
  ring.style.setProperty('--pct', pct + '%');
  ring.appendChild(el('b', '', `${c.identical ?? 0}/13`));
  const v = el('div', 'verdict' + (bad ? ' bad' : warn ? ' warn' : ''));
  if (opts.fromHistory) v.appendChild(el('small', 'mu small', `#${d.id} · ${d.date || ''}`));
  v.appendChild(el('b', '', d.verdict));
  hero.append(ring, v);
  o.appendChild(hero);
  const kp = el('div','kpis');
  const addKpi = (val, label) => { const k=el('div','kpi-mini',''); k.appendChild(el('b','',val)); k.appendChild(el('span','',label)); kp.appendChild(k); };
  addKpi(String(d.log10_lr ?? '—'), 'log10 LR');
  addKpi(fmtP(d.p_value), 'p-valeur');
  addKpi(String(d.anomaly ?? '—'), 'Anomalie');
  addKpi(`${c.discordant ?? 0}`, 'Discordants');
  o.appendChild(kp);
  if (d.rows && d.rows.length) {
    const strip = el('div','locus-strip');
    d.rows.forEach(w => {
      const cell = el('div','locus-cell' + (w.status === 'identical' ? ' same' : /discord|diff/i.test(w.status||'') ? ' diff' : ' warn'));
      cell.title = `${w.locus} : ${statusFr(w.status)}`;
      cell.appendChild(el('small','',w.locus));
      cell.appendChild(el('b','', w.a ? w.a.join('/') : '—'));
      strip.appendChild(cell);
    });
    o.appendChild(strip);
  }
  const read = el('div', 'read-box');
  read.appendChild(el('h4', '', 'Comment lire ce résultat'));
  const legend = el('div', 'legend');
  [['same', 'Vert : locus identique'], ['warn', 'Orange : partiel ou manquant'], ['diff', 'Rouge : discordant']].forEach(([cls, txt]) => {
    const s = el('span', 'legend-item'); s.appendChild(el('i', 'dot ' + cls)); s.appendChild(document.createTextNode(txt)); legend.appendChild(s);
  });
  read.appendChild(legend);
  [verdictPlain(d.verdict), lrPlain(d.log10_lr), pPlain(d.p_value, c.identical ?? 0),
   `Indice d’anomalie : ${d.anomaly ?? '—'}/100 — signaux inhabituels (allèles en plus, crêtes manquantes, discordances).`
  ].forEach(txt => read.appendChild(el('p', 'read-line', txt)));
  const note = el('p', 'pedagogic-note', 'Démonstration pédagogique · fréquences alléliques synthétiques · parenté non quantifiée · résultat non probant juridiquement.');
  read.appendChild(note);
  if (d.fingerprint) read.appendChild(el('p', 'hash-line', 'Empreinte SHA-256 du rapport : ' + d.fingerprint));
  if (d.id) {
    const qrBtn = el('button', 'btn s', 'QR & lien du rapport');
    qrBtn.type = 'button'; qrBtn.onclick = () => $('#shareReport')?.click();
    read.appendChild(qrBtn);
  }
  o.appendChild(read);
  const fold = el('details','tech-fold');
  fold.appendChild(el('summary','','Détails'));
  const body = el('div','tech-body');
  if (d.ml) body.appendChild(el('p','small mu', `Forêt aléatoire : ${Object.entries(d.ml).map(([k,p])=>k+' '+Math.round(p*100)+' %').join(' · ')}`));
  if (d.ml_models) {
    if (d.ml_models.decision_tree) body.appendChild(el('p','small mu', `Arbre de décision : ${Object.entries(d.ml_models.decision_tree).map(([k,p])=>k+' '+Math.round(p*100)+' %').join(' · ')}`));
    if (d.ml_models.linear_regression) body.appendChild(el('p','small mu', `Anomalie prédite : ${d.ml_models.linear_regression.anomaly_score_pred} / 100`));
  }
  body.appendChild(el('p', 'hash-line', `SHA-256 · A ${d.hash_a || '—'} · B ${d.hash_b || '—'}`));
  const t = el('table'); t.id = 'tbl';
  if (d.rows && d.rows.length) {
    const hr = el('tr'); ['Locus', 'A', 'B', 'Statut', 'LR'].forEach(x => hr.appendChild(el('th', '', x))); t.appendChild(hr);
    d.rows.forEach(w => { const tr = el('tr'); [w.locus, w.a ? w.a.join('/') : '—', w.b ? w.b.join('/') : '—', w.status, w.lr >= 1000 ? w.lr.toExponential(1) : Number(w.lr).toFixed(3)].forEach(x => tr.appendChild(el('td', '', x))); t.appendChild(tr); });
  }
  const wrap = el('div','scroll'); wrap.appendChild(t); body.appendChild(wrap);
  fold.appendChild(body); o.appendChild(fold);
  return outCard;
}

async function openAnalysis(id) {
  try {
    const d = await api('/api/analysis/' + id);
    const card = renderAnalysis(d, {fromHistory:true});
    card.scrollIntoView({behavior:'smooth', block:'start'});
  } catch(e){ statusBox($('#exportStatus'), e.message, 'err'); }
}

async function loadHistory(page) {
  const h = $('#hist'); if(!h) return;
  if (typeof page === 'number') histPage = page;
  h.textContent = 'Chargement…';
  try {
    const verdict = ($('#histFilter')?.value || '').trim();
    const q = ($('#histSearch')?.value || '').trim();
    const params = new URLSearchParams({page: String(histPage), per_page: '8'});
    if (verdict) params.set('verdict', verdict);
    if (q) params.set('q', q);
    const data = await api('/api/history?' + params.toString());
    const rows = data.items || [];
    h.textContent = '';
    if (!rows.length) { h.appendChild(el('p','empty','Aucune analyse trouvée.')); }
    rows.forEach(a => {
      const line = el('div', 'hist-row');
      const leftWrap = el('div','hist-left');
      const cb = document.createElement('input'); cb.type='checkbox'; cb.className='cmp-check'; cb.value=String(a.id); cb.dataset.label=`#${a.id} · ${a.date}`;
      cb.onchange = () => { const checked=[...document.querySelectorAll('.cmp-check:checked')]; if(checked.length>2){ cb.checked=false; statusBox($('#exportStatus'),'Choisis 2 analyses maximum pour comparer.','mu'); } };
      const left = el('button', 'hist-link'); left.type='button';
      left.textContent = `${a.date} · ${a.verdict} · log10 LR ${a.lr}`;
      left.onclick = () => { if (UI && UI.view) UI.view('analyse'); openAnalysis(a.id); };
      leftWrap.appendChild(cb); leftWrap.appendChild(left);
      line.appendChild(leftWrap);
      const actions = el('span','hist-actions');
      const pdf = el('a', '', 'PDF'); pdf.href = '/api/report/' + a.id; pdf.title = 'Télécharger le rapport PDF';
      const del = el('button','btn s danger-mini','Supprimer'); del.type='button';
      del.onclick = async () => {
        if (!await UI.confirm(`Supprimer l’analyse #${a.id} ?`, 'Supprimer')) return;
        setBusy(del,true,'…');
        try { await api('/api/analysis/'+a.id,{method:'DELETE'}); statusBox($('#exportStatus'),'Analyse supprimée.','mu ok'); UI.toast('Analyse supprimée.','ok'); loadHistory(histPage); refreshHome(); }
        catch(e){ statusBox($('#exportStatus'), e.message, 'err'); UI.toast(e.message,'err'); }
        finally { setBusy(del,false); }
      };
      actions.appendChild(pdf); actions.appendChild(del); line.appendChild(actions);
      h.appendChild(line);
    });
    const pager = $('#histPager');
    if (pager) {
      pager.textContent = '';
      pager.appendChild(el('span','mu', `Page ${data.page || 1} / ${data.pages || 1} · ${data.total || 0} analyse(s)`));
      const prev = el('button','btn s','Précédent'); prev.type='button'; prev.disabled = (data.page||1) <= 1; prev.onclick = () => loadHistory((data.page||1)-1);
      const next = el('button','btn s','Suivant'); next.type='button'; next.disabled = (data.page||1) >= (data.pages||1); next.onclick = () => loadHistory((data.page||1)+1);
      pager.appendChild(prev); pager.appendChild(next);
    }
  } catch(e){ h.textContent = ''; h.appendChild(el('p','err', e.message)); }
}

async function importFile(file, target) {
  const st = $('#importStatus'); if (!file || !st) return;
  statusBox(st, 'Import en cours…', 'mu');
  try {
    const fd = new FormData(); fd.append('file', file);
    const d = await api('/api/import', {method: 'POST', body: fd});
    $(target).value = d.text;
    $(target).dispatchEvent(new Event('input'));
    statusBox(st, `${d.loci} loci importés (${target === '#ta' ? 'A' : 'B'}).`, 'mu ok');
  } catch(e){ statusBox(st, e.message, 'err'); }
  finally { const inp = target === '#ta' ? $('#fileA') : $('#fileB'); if(inp) inp.value = ''; }
}
const fa = $('#fileA'); if (fa) fa.onchange = () => importFile(fa.files[0], '#ta');
const fb = $('#fileB'); if (fb) fb.onchange = () => importFile(fb.files[0], '#tb');

async function makeQr(target) {
  const st = $('#importStatus'); if (!st) return;
  const text = $(target).value.trim();
  if (!text) { statusBox(st, 'Champ vide.', 'err'); return; }
  statusBox(st, 'QR en cours…', 'mu');
  try {
    const r = await fetch('/api/vision/qr', { method: 'POST', headers: { 'X-CSRFToken': csrfToken(), 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) });
    if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(d.error || 'Erreur QR.'); }
    const blob = await r.blob();
    downloadBlob(blob, 'helixia-qr-' + (target === '#ta' ? 'A' : 'B') + '.png');
    statusBox(st, 'QR généré.', 'mu ok');
  } catch (e) { statusBox(st, e.message, 'err'); }
}
async function readQr(file, target) {
  const st = $('#importStatus'); if (!file || !st) return;
  statusBox(st, 'Lecture QR…', 'mu');
  try {
    const fd = new FormData(); fd.append('image', file);
    const d = await api('/api/vision/qr-read', { method: 'POST', body: fd });
    if (!d.ok) { statusBox(st, (d.errors || ['QR invalide.']).join(' · '), 'err'); return; }
    $(target).value = d.text;
    $(target).dispatchEvent(new Event('input'));
    statusBox(st, `${d.loci} loci lus dans l’échantillon ${target === '#ta' ? 'A' : 'B'}.`, 'mu ok');
  } catch (e) { statusBox(st, e.message, 'err'); }
}
const qma = $('#qrMakeA'), qmb = $('#qrMakeB');
if (qma) qma.onclick = () => makeQr('#ta');
if (qmb) qmb.onclick = () => makeQr('#tb');
const qra = $('#qrA'), qrb = $('#qrB');
if (qra) qra.onchange = () => { readQr(qra.files[0], '#ta'); qra.value = ''; };
if (qrb) qrb.onchange = () => { readQr(qrb.files[0], '#tb'); qrb.value = ''; };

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
  if (!$('#freqSet') && !$('#activeFreqNote')) return;
  try {
    const d = await api('/api/freq-sets');
    const sel = $('#freqSet'); if (sel) sel.textContent='';
    d.sets.forEach(s => { if (!sel) return; const o = el('option','', `${s.label} (${s.id})`); o.value = s.id; if (s.active) o.selected = true; sel.appendChild(o); });
    const st = $('#freqStatus');
    const active = d.sets.find(s => s.id === d.active);
    if (st) st.textContent = `Jeu actif : ${d.active}` + (active ? ` — ${active.description}` : '');
    const note = $('#activeFreqNote');
    if (note) note.textContent = active ? `${active.label} : ${active.description}` : d.active;
  } catch(e){ const st=$('#freqStatus'); if(st) statusBox(st, e.message,'err'); }
}

const goBtn = $('#go');
if (goBtn) goBtn.onclick = async () => {
  const eb = $('#errs'); eb.textContent = '';
  const outCard = $('#res'); const o = $('#out'); const pdf = $('#dlPdf');
  setBusy(goBtn, true, 'Analyse en cours…');
  try {
    const d = await post('/api/analyze', {a: $('#ta').value, b: $('#tb').value});
    renderAnalysis(d);
    statusBox($('#anStatus'), '', 'status-line');
    UI.toast('Analyse enregistrée.', 'ok');
    $('#res').scrollIntoView({behavior:'smooth', block:'start'});
    histPage = 1; loadHistory(1); refreshHome();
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
    downloadBlob(blob, 'helixia_historique.csv');
    statusBox($('#exportStatus'), `${rows.length} exportée(s).`, 'mu ok');
  } catch(e){ statusBox($('#exportStatus'), e.message, 'err'); }
  finally { setBusy(btn, false); }
}
const ex = document.getElementById('exportCsv'); if(ex) ex.onclick = exportCsv;
const rm = document.getElementById('refreshMetrics'); if (rm) rm.onclick = async () => { setBusy(rm, true, 'Actualisation…'); try{ await loadMetrics(); } finally{ setBusy(rm,false);} };
const downloadTemplate = document.getElementById('downloadTemplate');
if (downloadTemplate) downloadTemplate.onclick = () => {
  const sample = ['locus,allele1,allele2','D8S1179,13,14','D21S11,29,30','D7S820,10,11','CSF1PO,12,12','D3S1358,15,16','TH01,7,9.3','D13S317,11,12','D16S539,11,13','vWA,17,18','TPOX,8,8','D18S51,12,14','D5S818,11,12','FGA,21,22'].join('\n');
  const blob = new Blob([sample], {type:'text/csv;charset=utf-8;'});
  downloadBlob(blob, 'helixia_modele_profil.csv');
  statusBox($('#importStatus'), 'Modèle CSV téléchargé.', 'mu ok');
};

const shareReport = document.getElementById('shareReport');
if (shareReport) shareReport.onclick = async () => {
  const id = shareReport.dataset.id;
  if (!id) return;
  setBusy(shareReport, true, 'Création du lien…');
  try {
    const d = await post('/api/report/' + id + '/share', {});
    if (UI.shareDialog) UI.shareDialog(d);
    else await UI.prompt('Lien actif 7 jours', d.url);
    statusBox($('#exportStatus'), 'QR et lien du rapport créés.', 'mu ok');
  } catch(e){ statusBox($('#exportStatus'), e.message, 'err'); }
  finally { setBusy(shareReport, false); }
};

const tm = document.getElementById('trainMl'); if (tm) tm.onclick = async () => {
  if (!await UI.confirm('Ré-entraîner les modèles maintenant ?')) return;
  setBusy(tm, true, 'Entraînement…');
  statusBox($('#metricsStatus'), 'Entraînement des modèles lancé…', 'mu');
  try {
    const r = await post('/api/admin/train-ml', {});
    statusBox($('#metricsStatus'), r.message || 'Entraînement lancé.', 'mu ok');
    for (let i=0;i<30;i++) {
      await new Promise(res=>setTimeout(res, 2000));
      const st = await api('/api/admin/train-ml/status');
      if (!st.running) {
        if (st.error) statusBox($('#metricsStatus'), "Erreur entraînement : " + st.error, 'err');
        else { await loadMetrics(); statusBox($('#metricsStatus'), 'Modèles ré-entraînés.', 'mu ok'); }
        break;
      }
    }
  } catch(e){ statusBox($('#metricsStatus'), e.message, 'err'); }
  finally { setBusy(tm, false); }
};
const af = document.getElementById('applyFreq'); if (af) af.onclick = async () => {
  const sel = $('#freqSet'); if(!sel) return;
  if (!await UI.confirm(`Appliquer « ${sel.value} » ?`)) return;
  setBusy(af, true, 'Application…');
  try {
    const d = await post('/api/freq-sets', {name: sel.value});
    statusBox($('#freqStatus'), `Jeu actif : ${d.active} (appliqué).`, 'mu ok');
  } catch(e){ statusBox($('#freqStatus'), e.message, 'err'); }
  finally { setBusy(af, false); }
};


const histFilter = $('#histFilter');
const histSearch = $('#histSearch');
const histRefresh = $('#histRefresh');
if (histFilter) histFilter.onchange = () => loadHistory(1);
if (histRefresh) histRefresh.onclick = () => loadHistory(1);
if (histSearch) histSearch.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); loadHistory(1); } };

async function compareSelected() {
  const ids = [...document.querySelectorAll('.cmp-check:checked')].map(x=>x.value);
  const box = $('#compareBox');
  if (ids.length !== 2) { statusBox($('#exportStatus'), 'Sélectionne exactement 2 analyses à comparer.', 'mu'); return; }
  try {
    const [a,b] = await Promise.all(ids.map(id => api('/api/analysis/' + id)));
    box.hidden = false; box.textContent = '';
    box.appendChild(el('h3','',`Comparaison #${a.id} vs #${b.id}`));
    const t = el('table'); const hr = el('tr'); ['Indicateur', `#${a.id}`, `#${b.id}`, 'Delta'].forEach(x=>hr.appendChild(el('th','',x))); t.appendChild(hr);
    const rows = [
      ['Verdict', a.verdict, b.verdict, (a.verdict===b.verdict?'identique':'différent')],
      ['Loci identiques', `${a.counts?.identical??0}/13`, `${b.counts?.identical??0}/13`, `${(b.counts?.identical??0)-(a.counts?.identical??0)}`],
      ['Discordants', String(a.counts?.discordant??0), String(b.counts?.discordant??0), `${(b.counts?.discordant??0)-(a.counts?.discordant??0)}`],
      ['log10(LR)', String(a.log10_lr), String(b.log10_lr), (Number(b.log10_lr)-Number(a.log10_lr)).toFixed(2)],
      ['p-valeur', String(a.p_value), String(b.p_value), '—'],
      ['Anomalie', String(a.anomaly), String(b.anomaly), `${(b.anomaly??0)-(a.anomaly??0)}`],
    ];
    rows.forEach(r => { const tr=el('tr'); r.forEach(v=>tr.appendChild(el('td','',String(v)))); t.appendChild(tr); });
    const wrap = el('div','scroll'); wrap.appendChild(t); box.appendChild(wrap);
    box.scrollIntoView({behavior:'smooth', block:'start'});
  } catch(e){ statusBox($('#exportStatus'), e.message, 'err'); }
}
const compareBtn = $('#compareBtn');
if (compareBtn) compareBtn.onclick = compareSelected;
if ($('#hist')) loadHistory(1);
if ($('#metrics')) loadMetrics();
loadFreqSets();
if ($('#charts')) loadCharts();

/* ==== Accueil : indicateurs et analyses récentes ==== */
async function refreshHome() {
  const total = $('#kTotal'), match = $('#kMatch'), bio = $('#kBio'), recent = $('#homeRecent');
  if (!total && !recent) return;
  try {
    const [h, c, b] = await Promise.all([
      api('/api/history?page=1&per_page=5'),
      $('#kMatch') ? api('/api/history?verdict=concordant&page=1&per_page=5') : Promise.resolve(null),
      $('#kBio') ? api('/api/biometrics') : Promise.resolve(null)
    ]);
    if (total) total.textContent = h.total ?? 0;
    if (match && c) match.textContent = c.total ?? 0;
    if (b && b.enrolled) {
      const n = Number(b.enrolled.face) + Number(b.enrolled.fingerprint);
      if (bio) bio.textContent = `${n}/2`;
      const dot = $('#bioDot'); if (dot) dot.hidden = n === 0;
      const bf = $('#badgeFace'), bp = $('#badgeFp');
      if (bf) { bf.textContent = b.enrolled.face ? 'Enrôlé' : 'À enrôler'; bf.className = 'pill ' + (b.enrolled.face ? '' : 'muted'); }
      if (bp) { bp.textContent = b.enrolled.fingerprint ? 'Enrôlé' : 'À enrôler'; bp.className = 'pill ' + (b.enrolled.fingerprint ? '' : 'muted'); }
    }
    if (recent) {
      recent.textContent = '';
      const items = (h.items || []).slice(0, 5);
      if (!items.length) { recent.appendChild(el('p','empty small','Aucune analyse')); return; }
      items.forEach(a => {
        const row = el('div','recent-row');
        row.appendChild(el('span','pill ' + (/exclusion|différent/i.test(a.verdict) ? 'bad' : /mosaï|partiel/i.test(a.verdict) ? 'warn' : ''), `${a.identical ?? a.iscore ?? '—'}/13`));
        row.appendChild(el('span','', (a.verdict || '').split(':')[0]));
        row.appendChild(el('span','date', a.date || ''));
        row.onclick = () => { if (UI && UI.view) UI.view('analyse'); openAnalysis(a.id); };
        recent.appendChild(row);
      });
    }
  } catch (e) { if (recent) recent.textContent = ''; }
}
if ($('#kTotal')) refreshHome();

/* Compteurs loci & actions rapides de l’atelier */
function updateLoci(sel, meta) {
  const node = $(sel), out = $(meta); if (!node || !out) return;
  const lines = node.value.split(/\r?\n/).filter(l => l.trim() && !/^locus/i.test(l.trim()));
  out.textContent = `${lines.length} locus`;
}
['#ta', '#tb'].forEach((s, i) => {
  const n = $(s); if (!n) return;
  n.addEventListener('input', () => updateLoci(s, i ? '#metaB' : '#metaA'));
  updateLoci(s, i ? '#metaB' : '#metaA');
});
document.querySelectorAll('[data-clear]').forEach(b => b.onclick = () => {
  const n = $(b.dataset.clear); if (!n) return;
  n.value = ''; n.dispatchEvent(new Event('input'));
  n.focus();
});
document.querySelectorAll('.pane[data-pane]').forEach(p => {
  const target = $(p.dataset.pane); if (!target) return;
  ['dragenter','dragover'].forEach(ev => p.addEventListener(ev, e => { e.preventDefault(); p.classList.add('drag'); }));
  ['dragleave','drop'].forEach(ev => p.addEventListener(ev, e => { e.preventDefault(); p.classList.remove('drag'); }));
  p.addEventListener('drop', e => {
    const f = e.dataTransfer?.files?.[0]; if (!f) return;
    const inp = p.dataset.pane === '#ta' ? $('#fileA') : $('#fileB');
    if (!inp) return;
    const dt = new DataTransfer(); dt.items.add(f); inp.files = dt.files; inp.dispatchEvent(new Event('change'));
  });
});

/* Rafraîchissement à l’ouverture d’une vue */
window.addEventListener('hlx:view', e => {
  if (e.detail === 'history' && $('#hist')) loadHistory(1);
  if (e.detail === 'ia' && $('#metrics')) { loadMetrics(); loadCharts(); }
  if (e.detail === 'home') refreshHome();
  if (e.detail === 'bio') loadBioPerformance();
});

const copyCode = $('#copyCode');
if (copyCode) copyCode.onclick = () => copyText(copyCode.dataset.code || document.querySelector('.sidebar-foot .code')?.textContent.trim() || '');

/* Exemple en un clic : charge un scénario « même origine » et affiche son rapport commenté */
async function runExample() {
  if (UI.view) UI.view('analyse');
  try {
    statusBox($('#importStatus'), 'Chargement de l’exemple…', 'mu');
    const d = await post('/api/scenario', {kind: 'same'});
    $('#ta').value = d.a; $('#tb').value = d.b;
    $('#ta').dispatchEvent(new Event('input')); $('#tb').dispatchEvent(new Event('input'));
    statusBox($('#importStatus'), 'Exemple chargé.', 'mu ok');
    if (goBtn) goBtn.click();
  } catch (e) { statusBox($('#importStatus'), e.message, 'err'); }
}

/* Accueil : une action principale, trois outils discrets */
const testCamBtn = $('#testCamBtn');
if (testCamBtn) testCamBtn.onclick = () => window.HLX?.startCamera?.('face', 'test');
const tryExampleBtn = $('#tryExampleBtn');
if (tryExampleBtn) tryExampleBtn.onclick = runExample;
const showGuideBtn = $('#showGuideBtn');
if (showGuideBtn) showGuideBtn.onclick = () => window.HLX?.showGuide?.();

window.HLX = Object.assign({}, window.HLX, {runExample});

/* Performance biométrique mesurée : FAR / FRR et seuils recommandés */
let perfLoaded = false;
async function loadBioPerformance() {
  const body = $('#bioPerfBody'); if (!body || perfLoaded) return;
  perfLoaded = true;
  try {
    const d = await api('/api/biometrics/performance');
    body.textContent = '';
    const t = el('table');
    const hr = el('tr'); ['Modèle', 'Seuil actif (FAR ≤ 3 %)', 'FAR actif', 'FRR actif', 'Seuil EER', 'EER'].forEach(x => hr.appendChild(el('th', '', x)));
    t.appendChild(hr);
    [['Visage', 'face'], ['Empreinte', 'fingerprint']].forEach(([name, kind]) => {
      const r = d.kinds?.[kind]; if (!r) return;
      const pct = x => (Number(x) * 100).toFixed(1).replace('.', ',') + ' %';
      const tr = el('tr');
      [name, r.active_threshold, pct(r.strict_far), pct(r.strict_frr), r.eer_threshold, pct(r.eer)].forEach(x => tr.appendChild(el('td', '', String(x))));
      t.appendChild(tr);
    });
    body.appendChild(t);
    const note = el('p', 'small mu', d.kinds?.face?.note || 'Calibration sur images synthétiques, non substituable à une validation sur personnes réelles.');
    body.appendChild(note);
    const bf = $('#badgeFace'), bp = $('#badgeFp');
    if (bf && d.kinds?.face) bf.title = `Seuil actif ${d.thresholds?.face}`;
    if (bp && d.kinds?.fingerprint) bp.title = `Seuil actif ${d.thresholds?.fingerprint}`;
  } catch (e) { body.textContent = ''; body.appendChild(el('p', 'err', e.message)); perfLoaded = false; }
}
if ($('#bioPerfBody')) loadBioPerformance();


