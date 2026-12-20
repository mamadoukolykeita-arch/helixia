# CELL-ID AI — Flask (SQLite local, Postgres en production)

Plateforme pédagogique de vérification de concordance génétique entre deux profils STR (13 loci CODIS).
Le logiciel n'analyse que des profils produits par un laboratoire : données synthétiques ou autorisées uniquement. **Aucun résultat probant juridiquement.**

## Lien public / mobile
- **Lien permanent (Render, 24h/24, même Mac éteint)** : https://cell-id-ai.onrender.com (après déploiement).
- **Lien temporaire** : voir `/tmp/cellid_public_url.txt` / raccourci Bureau `CELL-ID-AI-PUBLIC.webloc` (dépend du Mac allumé ; change à chaque redémarrage du tunnel).

Déploiement permanent : voir `DEPLOIEMENT_RENDER.md`. L’appli est une PWA (mobile, installable : Safari → Sur l’écran d’accueil / Chrome → Installer l’application).

## Parcours utilisateur
- **Mot de passe oublié** : lien à usage unique valable 30 min. Envoyé par e-mail si `SMTP_*` est configuré. En local (démo) le lien peut s’afficher à l’écran ; en production (`FORCE_HTTPS=1`) il n’est jamais affiché sans SMTP (`SHOW_RESET_LINK`).
- **Mon compte** : modification e-mail/mot de passe, suppression de l’historique, suppression du compte, export/confidentialité.
- **Import profils** : CSV, TSV, TXT ou XLSX (`LOCUS,allèle1,allèle2`).
- **Rapport PDF / Graphiques** : rapport téléchargeable par analyse, et graphiques (concordance, ROC, métriques, matrice de confusion).

## Démarrage local
```bash
cd cell-id-ai
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # adapter SECRET_KEY
flask --app app init-db
flask --app app run --host 0.0.0.0 --port 5001
```
Ouvrir http://127.0.0.1:5001

## Commandes
- `flask --app app init-db` — crée les tables + admin `admin@cellid.local` / `ChangeMe!2026` (à changer immédiatement).
- `flask --app app create-admin email@example.com` — promeut un utilisateur existant en admin.
- `pytest -q` — lance les tests.

## Configuration
Voir `.env.example`. Variables clés : `SECRET_KEY`, `DATABASE_URL` (SQLite local / Postgres Render), `FORCE_HTTPS`, `SMTP_*`, `SHOW_RESET_LINK`.

## Limites assumées
- Pas de calcul de probabilités d'appariement aléatoire (fréquences populationnelles non intégrées).
- Apparentés non modélisés (risque faux positif proche).
- Profil partiel (`incomplet`) rendu explicite.
- Profils bruts jamais stockés (empreintes SHA-256 uniquement). IA entraînée sur données simulées (pédagogique).
