# Insta → Notion (bot Telegram)

Tu envoies un lien Instagram au bot sur Telegram (avec une note si tu veux).
Le bot crée une carte dans **Pipeline contenu — Personal Brand** avec :
statut **Idée**, plateforme **Instagram Reel**, la vidéo, le lien, le @compte, les vues et la légende.
Il te répond avec le lien de la carte.

Tout est gratuit : Telegram, Notion (plan gratuit OK), GitHub Actions (repo public).

## Mise en route

1. **Telegram** : ouvre @BotFather → `/newbot` → choisis un nom et un identifiant finissant par `bot` → copie le token.
2. **Notion** : va sur notion.so/profile/integrations → *Nouvelle intégration* (interne, espace @matteoesd) → copie le *secret*.
   Puis ouvre la base *Pipeline contenu — Personal Brand* → `•••` → *Connexions* → ajoute ton intégration.
3. **GitHub** : dans ce repo → *Settings* → *Secrets and variables* → *Actions* → *New repository secret* :
   - `TELEGRAM_BOT_TOKEN` = le token de BotFather
   - `NOTION_TOKEN` = le secret de l'intégration Notion
4. Envoie un message au bot. Dans les 5 à 15 min il te répond ton ID Telegram
   (ou demande-le tout de suite à @userinfobot). Ajoute-le en secret : `TELEGRAM_ALLOWED_USER_ID`.
   Seul ce compte peut ensuite utiliser le bot.
5. Envoie un lien de reel. Pour ne pas attendre : onglet *Actions* → *Insta → Notion* → *Run workflow*.

## Avoir le fichier vidéo (et pas juste l'aperçu)

Instagram oblige à être connecté pour télécharger une vidéo. Sans cookies, la carte est créée
avec le lien et l'aperçu Instagram, mais sans le fichier.

1. Connecte-toi à un **compte Instagram secondaire** dans Chrome ou Firefox (pas ton compte principal :
   Instagram peut bloquer une session utilisée depuis les serveurs de GitHub).
2. Installe l'extension open source **Get cookies.txt LOCALLY**, va sur instagram.com, exporte les cookies.
3. Colle tout le contenu du fichier dans un secret GitHub `IG_COOKIES`.

Quand le bot répond « Instagram demande une connexion », refais l'export (les cookies expirent).

## Bon à savoir

- **Notion gratuit = 5 Mo max par fichier.** Le bot compresse la vidéo automatiquement pour passer
  (≈ 720p pour un reel de 45 s). Il détecte la limite tout seul : si tu passes en payant, il gardera la qualité d'origine (jusqu'à 20 Mo).
- **Délai** : GitHub lance le bot toutes les 5 min, parfois un peu plus tard. Ce n'est pas instantané.
- Un lien déjà présent dans la base n'est pas ajouté deux fois.
- Les noms de colonnes sont en haut de `bot.py` si tu en renommes une dans Notion.

## Option : le faire tourner sur ton ordi (réponse instantanée)

```bash
pip install -r requirements.txt
cp .env.example .env        # puis remplis le .env
python bot.py
```

Dans le `.env`, mets `IG_COOKIES_FROM_BROWSER=chrome` (ou firefox, safari…) : le bot utilise ta session
Instagram du navigateur. Ça marche seulement quand ton ordi est allumé ; Telegram garde les messages 24 h.
Ne lance pas le mode local et GitHub en même temps (désactive le workflow dans l'onglet *Actions*).
