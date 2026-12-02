# Insta → Notion (bot Telegram @flashyingbot)

Tu envoies un lien Instagram au bot sur Telegram (avec une note si tu veux).
Il crée une carte dans **Pipeline contenu — Personal Brand** : statut **Idée**, plateforme **Instagram Reel**,
la vidéo, le lien, le @compte, les vues et la légende. Puis il te répond avec le lien de la carte.

```
Telegram ──► relais Cloudflare (répond « ⏳ reçu ») ──► GitHub Actions (télécharge, compresse, crée la carte) ──► Notion
```

Tout est gratuit : Telegram, Notion (plan gratuit OK), Cloudflare Workers, GitHub Actions.

## Ce qui est déjà en place

- Secrets GitHub du repo : `TELEGRAM_BOT_TOKEN`, `NOTION_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`
- Connexion Notion « Insta → Notion » ouverte sur la base Pipeline contenu

## Le relais (pour que ça tourne tout seul)

**1. Clé GitHub**
github.com/settings/personal-access-tokens/new
- Nom : `insta relay` — Expiration : la plus longue possible
- *Repository access* : **Only select repositories** → `instatonotion`
- *Permissions* → *Repository permissions* → **Actions : Read and write**
- *Generate token* → copie la clé (commence par `github_pat_`)

**2. Le relais sur Cloudflare**
- Crée un compte gratuit sur dash.cloudflare.com (pas de carte bancaire)
- *Workers & Pages* → *Create* → *Start with Hello World* → nom `insta-relay` → *Deploy*
- *Edit code* → efface tout → colle le contenu de `relay/worker.js` → *Deploy*
- Retour au Worker → *Settings* → *Variables and Secrets* → *Add*, type **Secret**, trois fois :
  - `TELEGRAM_BOT_TOKEN` = le token de BotFather
  - `GITHUB_TOKEN` = la clé `github_pat_…` de l'étape 1
  - `TELEGRAM_ALLOWED_USER_ID` = ton ID Telegram
- Ouvre une fois `https://insta-relay.<ton-compte>.workers.dev/setup` → tu dois voir « ✅ Relais branché ».

Envoie un lien au bot : il répond « ⏳ Reçu ! » tout de suite, puis le lien de la carte 1 à 2 min plus tard.

## Avoir le fichier vidéo quand Instagram bloque

Instagram demande parfois d'être connecté. Dans ce cas la carte est créée avec le lien et l'aperçu Instagram,
mais sans le fichier, et le bot te le dit. Pour corriger :
1. Connecte-toi à un **compte Instagram secondaire** dans Chrome ou Firefox (pas ton compte principal).
2. Installe l'extension open source **Get cookies.txt LOCALLY**, va sur instagram.com, exporte les cookies.
3. Colle tout le contenu du fichier dans un secret GitHub `IG_COOKIES`.

## Bon à savoir

- **Notion gratuit = 5 Mo max par fichier.** Le bot compresse la vidéo automatiquement (≈ 720p pour un reel de 45 s).
  S'il passe sur un espace payant, il garde la qualité d'origine (jusqu'à 20 Mo).
- Un lien déjà dans la base n'est pas ajouté deux fois.
- Les noms de colonnes sont en haut de `bot.py` si tu en renommes une dans Notion.
- Chaque lien utilise environ 1 minute de GitHub Actions (2 000 min gratuites par mois en repo privé).

## Option : faire tourner le bot sur ton ordi

```bash
pip install -r requirements.txt
cp .env.example .env        # puis remplis le .env
python bot.py
```

Ça débranche le relais tant que ça tourne. Pour le rebrancher ensuite, rouvre l'adresse `/setup` du relais.
