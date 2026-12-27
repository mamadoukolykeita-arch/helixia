# Installer Helixia comme une vraie application (mobile/ordinateur)

Une fois le site ouvert sur une URL **HTTPS** (Render) ou en local, tu peux l’installer sur ton téléphone/ordinateur.


## Pourquoi le nom « Helixia » ?
**Helixia** vient du mot *helix* (hélice). En biologie, l’ADN possède une structure en **double hélice** : deux brins complémentaires enroulés en spirale, reliés par des paires de bases (A–T, C–G), qui portent l’information génétique. Les profils STR analysés par l’application sont des marqueurs situés sur cet ADN ; les comparer revient à comparer des signatures génétiques issues de cette même molécule.

Le nom **Helixia** évoque donc :
- la **double hélice de l’ADN** (cœur du thème visuel de l’interface) ;
- l’**identité génétique** (ce que les profils STR permettent de comparer) ;
- une approche **moderne et lisible** de l’analyse biologique (la terminaison « -ia » donne un nom court, mémorisable, adapté à une application mobile).
## Android (Chrome)
1. Ouvre l’URL de l’application.
2. Menu Chrome (⋮) → **Installer l’application** (ou bandeau “Ajouter à l’écran d’accueil”).
3. L’icône Helixia apparaît sur l’écran d’accueil et s’ouvre en plein écran.

## iPhone (Safari)
1. Ouvre l’URL de l’application dans Safari.
2. Bouton **Partager** → **Sur l’écran d’accueil**.
3. Nomme l’appli si besoin → **Ajouter**.

## Ordinateur (Chrome/Edge)
1. Ouvre l’URL.
2. Clique sur **Installer l’application** (bouton en bas à droite si disponible) ou menu → **Enregistrer et partager** → **Installer la page en tant qu’application**.

## Important
- L’installation PWA nécessite **HTTPS** (ou `localhost` sur ordinateur). Sur iPhone, Safari exige HTTPS : utilise l’URL publique Render `https://helixia-app.onrender.com`.
- Le lien local `127.0.0.1` ne fonctionne jamais sur un autre appareil.
- Après une mise à jour du code, redéploie sur Render pour que l’interface/mise à jour soit visible partout. Si l’ancienne version reste affichée sur iPhone, supprime la PWA de l’écran d’accueil puis réinstalle-la (ou efface «Données du site» dans Safari → Réglages → Avancé) : le cache de service worker est nommé `helixia-v20`.

## Vérification rapide sur iPhone (Safari / PWA)
1. **Première minute** : onboarding en 3 gestes → « Voir un exemple » → bloc « Comment lire ce résultat » (13 pastilles, verdict/LR/p-valeur en clair, mention pédagogique).
2. **Caméra** : « Tester ma caméra » puis enrôler visage et empreinte (autorisation Safari → Caméra) ; les témoins *Lumière / Netteté / Centrage* guident la prise.
3. **Finition** : boutons confortables au doigt (≥ 44 px), navigation basse, « QR & lien du rapport » ouvrant le PDF partagé avec empreinte SHA-256.

