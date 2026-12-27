# Helixia — Flask (SQLite local, Postgres en production)

Plateforme pédagogique de vérification de concordance génétique entre deux profils STR (13 loci CODIS).
Le logiciel n'analyse que des profils produits par un laboratoire : données synthétiques ou autorisées uniquement. **Aucun résultat probant juridiquement.**


## Pourquoi le nom « Helixia » ?
**Helixia** vient du mot *helix* (hélice). En biologie, l’ADN possède une structure en **double hélice** : deux brins complémentaires enroulés en spirale, reliés par des paires de bases (A–T, C–G), qui portent l’information génétique. Les profils STR analysés par l’application sont des marqueurs situés sur cet ADN ; les comparer revient à comparer des signatures génétiques issues de cette même molécule.

Le nom **Helixia** évoque donc :
- la **double hélice de l’ADN** (cœur du thème visuel de l’interface) ;
- l’**identité génétique** (ce que les profils STR permettent de comparer) ;
- une approche **moderne et lisible** de l’analyse biologique (la terminaison « -ia » donne un nom court, mémorisable, adapté à une application mobile).
## Lien public / mobile
- **Lien permanent (Render, 24h/24, même Mac éteint)** : https://helixia-app.onrender.com
- **Raccourci Bureau** : `HELIXIA-LIEN.txt` / `HELIXIA-PUBLIC.webloc` pointent vers ce lien permanent.

Déploiement : voir `DEPLOIEMENT_RENDER.md`. L’appli est une PWA installable (Safari iOS → Partager → Sur l’écran d’accueil ; Chrome → Installer l’application). L’installation PWA nécessite HTTPS.

## Parcours utilisateur
- **Identité de la personne** : inscription et connexion par **téléphone, nom/prénom, âge, sexe, ville, quartier, adresse, pays** et identifiant `HLX-…` (l’e-mail est facultatif ; conservé uniquement pour la récupération du mot de passe). Les comptes existants reçoivent automatiquement un identifiant `HLX-…` et un nom.
- **Biométrie OpenCV** : enrôlement, vérification et connexion par **visage** (Haar + descripteur v2 : LBP 8×8, orientation des gradients et luminance locale) ou **empreinte** (Zhang-Suen + minutiae/champ d’orientation), par capture caméra ou, en repli, fichier image. Seul le **descripteur numérique** est enregistré, jamais l’image ; il est supprimable à tout moment. Le descripteur facial est versionné (`v2`) : un ancien gabarit invite à ré-enrôler.

### Utiliser Visage / Empreinte
1. Connecte-toi (téléphone / identifiant `HLX-…`) puis ouvre **Biométrie**.
2. **Visage** : touche le bouton caméra → place ton visage dans l’ovale, bien éclairé, face à l’objectif → **Enrôler**. Vérifie avec **Vérifier**.
3. **Empreinte** : touche le bouton caméra → pose le doigt à plat sur une surface contrastée, crêtes nettes, dans le cercle → **Enrôler**. Vérifie avec **Vérifier**.
4. Ensuite, sur **Connexion**, touche **Visage** ou **Empreinte** : la caméra s’ouvre directement, puis **Entrer** ouvre ta session sans identifiant ni mot de passe. Seuls les comptes ayant enrôlé ce type sont reconnus.
5. Si la caméra est refusée ou absente, la feuille affiche la marche à suivre pour autoriser la caméra et un bouton **Réessayer**. **Choisir une photo** n’apparaît qu’en dernier repli. Autorise la caméra dans Safari/Chrome ou dans `Helixia.app` (fenêtre native avec permission caméra macOS) ; Helixia doit être ouvert en **HTTPS**, jamais en HTTP local.
6. **Qualité en direct** : pendant la capture, trois indicateurs (lumière, netteté, centrage) et un conseil guident la prise. Le bouton **Tester ma caméra** de l’accueil valide la permission et la qualité sans enrôlement.
- **Première minute** : guide en 3 gestes à la première connexion (Enrôle ton visage → Lance une analyse → Lis ton rapport) et bouton **Voir un exemple** qui charge et analyse un scénario « même origine » en un clic.
- **Résultat lisible** : « Comment lire ce résultat » traduit en phrases simples le verdict, `log10(LR)`, la p-valeur et l’indice d’anomalie, avec les 13 pastilles loci légendées et la mention *démonstration pédagogique* intégrée au résultat.
- **Performance biométrique** : vue **Biométrie → Performance mesurée (FAR / FRR)** : seuil actif (FAR ≤ 3 %), FAR/FRR à ce seuil, seuil et EER optimaux, calculés sur un jeu synthétique déterministe (6 identités × 3 variations) avec la chaîne d’extraction réelle. Le descripteur facial v2 a réduit l’EER synthétique de ~36 % à ~11 % (le LBP seul saturait à ~0,97 de similarité entre visages distincts). Pas de validation sur personnes réelles ni d’anti-spoofing.
- **Fréquences & parenté** : trois jeux comparatifs explicitement synthétiques (démo / uniforme prudente / conservative aplatie) sélectionnables en **Administration**, et scénario **Apparenté** (un allèle hérité par locus) montrant que le LR ne quantifie pas la parenté.
- **Session** : 8 heures, jeton CSRF sans expiration dans la session et rafraîchi via `/api/me` (plus de déconnexion en pleine saisie).
- **QR & carte PNG** : génération/lecture de QR code STR (OpenCV + `qrcode`), carte visuelle PNG d’une analyse ; le **QR du rapport** ouvre directement le PDF partagé et affiche son **empreinte SHA-256** (identique dans l’interface et dans le PDF).
- **Mot de passe oublié** : code de récupération `HLX-XXXX-XXXX` remis à l’inscription (ou régénérable dans **Mon compte**) permettant de choisir un nouveau mot de passe sans e-mail ; lien à usage unique valable 30 min envoyé par e-mail si `MAIL_API_*` ou `SMTP_*` est configuré ; un administrateur peut aussi réinitialiser un mot de passe.
- **Mon compte** : modification des informations personnelles et du mot de passe, suppression de l’historique, suppression du compte, export/confidentialité.
- **Import profils** : CSV, TSV, TXT ou XLSX (`LOCUS,allèle1,allèle2`) + modèle CSV téléchargeable.
- **Historique** : filtres/recherche/pagination, réouverture du détail d’une analyse, export CSV.
- **Rapport PDF / Graphiques** : rapport téléchargeable par analyse, partage par lien (7 jours), et graphiques (concordance, ROC, métriques, matrice de confusion).
- **PWA** : installable mobile, cache hors-ligne avec page dédiée ; sur iPhone Safari (hors plein écran), un bandeau discret rappelle « Partager → Sur l’écran d’accueil ».

## Démarrage local
```bash
cd helixia
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # adapter SECRET_KEY
flask --app app init-db
flask --app app run --host 0.0.0.0 --port 5001
```
Ouvrir http://127.0.0.1:5001

## Commandes
- `flask --app app init-db` — crée les tables (et applique les petites migrations de schéma).
- `flask --app app create-admin email@example.com` — crée un admin ou promeut un utilisateur existant en admin (met aussi à jour le mot de passe).
- `flask --app app train-ml` — entraîne les modèles IA (RF, arbre de décision, régression).
- `pytest -q` — lance les tests.

## Configuration
Voir `.env.example`. Variables clés : `SECRET_KEY`, `DATABASE_URL` (SQLite local / Postgres Render), `FORCE_HTTPS`, `ADMIN_EMAIL`, `SMTP_*`, `SHOW_RESET_LINK`.

`ADMIN_EMAIL` : sur Render (plan gratuit sans Shell), promeut au démarrage le compte inscrit avec cette adresse en administrateur (`/admin/audit`, `/admin/users`). Voir `DEPLOIEMENT_RENDER.md`.

## Limites assumées
- Fréquences alléliques **synthétiques** (pas de base populationnelle réelle) : le LR/p-valeur est pédagogique, pas une preuve d’identité.
- Apparentés non quantifiés par le LR (scénario « Apparenté » fourni pour l’illustrer ; risque de faux positif proche).
- Calibration FAR/FRR sur images synthétiques : mesure la sensibilité du descripteur, pas une validation sur personnes réelles ; pas d’anti-spoofing.
- Profils partiels et allèles hors plage signalés explicitement par locus.
- Les analyses sont stockées dans le compte (allèles, empreintes SHA-256, métriques) pour l’historique/le PDF ; l’utilisateur peut tout supprimer. IA entraînée sur données simulées (pédagogique).
