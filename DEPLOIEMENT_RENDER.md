# Déployer Helixia sur Render (URL publique permanente)

Le dépôt GitHub est déjà prêt : https://github.com/mamadoukolykeita-arch/helixia


## Pourquoi le nom « Helixia » ?
**Helixia** vient du mot *helix* (hélice). En biologie, l’ADN possède une structure en **double hélice** : deux brins complémentaires enroulés en spirale, reliés par des paires de bases (A–T, C–G), qui portent l’information génétique. Les profils STR analysés par l’application sont des marqueurs situés sur cet ADN ; les comparer revient à comparer des signatures génétiques issues de cette même molécule.

Le nom **Helixia** évoque donc :
- la **double hélice de l’ADN** (cœur du thème visuel de l’interface) ;
- l’**identité génétique** (ce que les profils STR permettent de comparer) ;
- une approche **moderne et lisible** de l’analyse biologique (la terminaison « -ia » donne un nom court, mémorisable, adapté à une application mobile).
## 1) Compte Render
1. Va sur https://render.com et clique **Sign up**.
2. Choisis **Sign up with GitHub** (le dépôt est déjà poussé) **ou** crée un compte avec ton adresse iCloud puis connecte GitHub dans les réglages.
3. Valide l’e-mail de vérification envoyé à ton adresse.

## 2) Déploiement (une seule action)
1. Ouvre directement ce lien : https://render.com/deploy?repo=https://github.com/mamadoukolykeita-arch/helixia
2. Render détecte automatiquement `render.yaml` (blueprint).
3. Vérifie qu’il va créer :
   - une base **Postgres gratuite** `helixia-db`,
   - le service web `helixia-app` (Python, gunicorn).
4. Clique **Apply**.

Le build installe les dépendances, initialise la base Postgres et entraîne les modèles IA.

## 3) URL permanente
L’URL s’affiche dans le tableau de bord Render : `https://helixia-app.onrender.com` (déjà déployé).
Elle ne change pas et fonctionne sur téléphone, ordinateur et chez tes amis, même quand ton Mac est éteint.

- Plan gratuit : le service peut se mettre en veille après inactivité ; le premier chargement prend ~30-60 s.
- Inscris-toi sur l’URL, puis donne le lien à tes amis.

## 4) (Optionnel) Compte admin — sans Shell (plan gratuit)
Le **Shell Render n’est pas disponible sur le plan gratuit**. Pour créer ton compte admin :
1. Inscris-toi normalement sur `https://helixia-app.onrender.com` avec l’adresse que tu veux rendre administrateur.
2. Dans Render → `helixia-app` → **Environment**, ajoute la variable :
   `ADMIN_EMAIL = ton@email.com` (exactement la même adresse).
3. Redéploie (`Manual Deploy` → `Deploy latest commit`). Au démarrage, ce compte est promu administrateur (mot de passe inchangé).
4. Tu accèdes alors à **Audit** (`/admin/audit`) et **Utilisateurs** (`/admin/users`) depuis le menu du tableau de bord.

Alternative (plan payant avec Shell activé) : `flask --app app create-admin ton@email.com`.

## Notes techniques
- `render.yaml` utilise une **base Postgres managée** (`fromDatabase`) : les données survivent aux redéploiements.
- Un seul worker gunicorn avec 4 threads : le limiteur de débit en mémoire reste cohérent.
- `SECRET_KEY` est généré une fois par Render puis conservé ; `FORCE_HTTPS=1` active les cookies sécurisés.
- Pour les e-mails « mot de passe oublié », Render bloque souvent le SMTP sortant (port 587). Préférer un relais HTTPS : créer une clé sur https://resend.com, vérifier une adresse/domaine, puis ajouter dans Render `MAIL_API_URL=https://api.resend.com/emails`, `MAIL_API_KEY=re_…`, `SMTP_FROM=Helixia <no-reply@votre-domaine>`. Brevo est aussi pris en charge (`MAIL_API_URL=https://api.brevo.com/v3/smtp/email`).
- **Sans messagerie configurée**, la réinitialisation fonctionne quand même avec le **code de récupération** `HLX-XXXX-XXXX` remis à l’inscription (ou régénéré dans **Mon compte**) via `/forgot-password`, ou par un administrateur dans `/admin/users`.
- Ne commite jamais ton fichier `.env` (déjà ignoré par `.gitignore`).
