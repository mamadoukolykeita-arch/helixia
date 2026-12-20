const csrf = document.querySelector('meta[name=csrf]').content;
const $ = s => document.querySelector(s);
const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x !== undefined) e.textContent = x; return e; };
const post = (u, b) => fetch(u, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf}, body: JSON.stringify(b)});
document.querySelectorAll('[data-sc]').forEach(b => b.onclick = async () => { const r = await post('/api/scenario', {kind: b.dataset.sc}); if (r.ok) { const d = await r.json(); $('#ta').value = d.a; $('#tb').value = d.b; } });
async function history() {
  const h = $('#hist'); h.textContent = '';
  const r = await fetch('/api/history'); if (!r.ok) return;
  (await r.json()).forEach(a => {
    const line = el('div', 'hist-row');
    line.appendChild(el('span', '', `${a.date} · ${a.verdict} · log10 LR ${a.lr}`));
    const pdf = el('a', '', 'PDF'); pdf.href = '/api/report/' + a.id;
    pdf.title = 'Télécharger le rapport PDF'; line.appendChild(pdf);
    h.appendChild(line);
  });
}

async function importFile(file, target) {
  const st = $('#importStatus'); if (!file || !st) return;
  st.textContent = 'Import en cours…';
  const fd = new FormData(); fd.append('file', file);
  const r = await fetch('/api/import', {method: 'POST', headers: {'X-CSRFToken': csrf}, body: fd});
  const d = await r.json();
  if (!r.ok) { st.textContent = (d.errors || ['Import impossible.']).join(' · '); return; }
  $(target).value = d.text;
  st.textContent = `${d.loci} loci importés dans l’échantillon ${target === '#ta' ? 'A' : 'B'}.`;
}
const fa = $('#fileA'); if (fa) fa.onchange = () => importFile(fa.files[0], '#ta');
const fb = $('#fileB'); if (fb) fb.onchange = () => importFile(fb.files[0], '#tb');

async function loadCharts() {
  const box = $('#charts'); if (!box) return;
  const r = await fetch('/api/charts');
  if (!r.ok) { box.textContent = 'Graphiques indisponibles.'; return; }
  const d = await r.json(); box.textContent = '';
  [['Courbes ROC (un contre tous)', d.roc], ['Métriques des modèles', d.bars], ['Matrice de confusion', d.confusion]].forEach(([title, src]) => {
    if (!src) return;
    const fig = el('figure'); const img = el('img');
    img.src = src; img.alt = title; fig.appendChild(img);
    fig.appendChild(el('figcaption', '', title)); box.appendChild(fig);
  });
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
  const r = await fetch('/api/metrics');
  if (!r.ok) { box.textContent = 'Impossible de charger les métriques.'; return; }
  renderMetrics(await r.json());
}

async function loadFreqSets() {
  const sel = $('#freqSet'); if (!sel) return;
  const r = await fetch('/api/freq-sets'); if (!r.ok) return;
  const d = await r.json(); sel.textContent='';
  d.sets.forEach(s => { const o = el('option','', `${s.label} (${s.id})`); o.value = s.id; if (s.active) o.selected = true; sel.appendChild(o); });
  const st = $('#freqStatus'); if (st) st.textContent = `Jeu actif : ${d.active}`;
}

$('#go').onclick = async () => {
  const eb = $('#errs'); eb.textContent = '';
  const r = await post('/api/analyze', {a: $('#ta').value, b: $('#tb').value}); const d = await r.json();
  if (!r.ok) { (d.errors || ['Erreur.']).forEach(e => eb.appendChild(el('div', 'err', e))); return; }
  $('#res').hidden = false; const o = $('#out'); o.textContent = '';
  const pdf = $('#dlPdf'); if (pdf && d.id) { pdf.hidden = false; pdf.href = '/api/report/' + d.id; }
  const v = el('div', 'verdict'); v.appendChild(el('b', '', d.verdict)); o.appendChild(v);
  const c = d.counts;
  const kp = el('div','kpis');
  kp.appendChild(el('div','kpi','')); kp.lastChild.appendChild(el('b','', `${c.identical}/13`)); kp.lastChild.appendChild(el('span','','Loci identiques'));
  kp.appendChild(el('div','kpi','')); kp.lastChild.appendChild(el('b','', String(d.log10_lr))); kp.lastChild.appendChild(el('span','','log10 LR cumulé'));
  kp.appendChild(el('div','kpi','')); kp.lastChild.appendChild(el('b','', d.p_value < 0.001 ? '< 0,001' : d.p_value.toFixed(3))); kp.lastChild.appendChild(el('span','','p-valeur (simulation)'));
  kp.appendChild(el('div','kpi','')); kp.lastChild.appendChild(el('b','', String(d.anomaly))); kp.lastChild.appendChild(el('span','','Indice d’anomalie /100'));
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
  history();
};
async function exportCsv(){
  const r = await fetch('/api/export'); if(!r.ok){ alert('Export impossible.'); return; }
  const rows = await r.json(); if(!rows.length){ alert('Aucune analyse à exporter.'); return; }
  const cols = Object.keys(rows[0]);
  const esc = v => '"' + String(v ?? '').replace(/"/g,'""') + '"';
  const csv = [cols.join(',')].concat(rows.map(row => cols.map(c => esc(row[c])).join(','))).join('\n');
  const blob = new Blob([csv], {type:'text/csv;charset=utf-8;'});
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'helixia_historique.csv';
  document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(a.href);
}
const ex = document.getElementById('exportCsv'); if(ex) ex.onclick = exportCsv;
const rm = document.getElementById('refreshMetrics'); if (rm) rm.onclick = loadMetrics;
const tm = document.getElementById('trainMl'); if (tm) tm.onclick = async () => {
  tm.disabled = true; tm.textContent = 'Entraînement…';
  const r = await post('/api/admin/train-ml', {});
  tm.disabled = false; tm.textContent = 'Ré-entraîner les modèles (admin)';
  if (!r.ok) { alert("Entraînement impossible (droits admin requis)."); return; }
  const m = await r.json();
  // afficher les métriques retournées par le train
  renderMetrics({
    dataset: m.dataset || {test_size: (m.classification && 1500) || 0, test_noise: 0.08},
    classification: m.classification || {},
    regression: m.regression || {}
  });
};
const af = document.getElementById('applyFreq'); if (af) af.onclick = async () => {
  const sel = $('#freqSet'); if(!sel) return;
  const r = await post('/api/freq-sets', {name: sel.value});
  const st = $('#freqStatus');
  if(!r.ok){ if(st) st.textContent = 'Changement refusé.'; return; }
  const d = await r.json(); if(st) st.textContent = `Jeu actif : ${d.active} (appliqué)`;
};
history();
loadMetrics();
loadFreqSets();
loadCharts();
