#!/usr/bin/env python3
"""
Bot Telegram -> Notion
----------------------
Tu envoies un lien Instagram (reel ou post) au bot sur Telegram.
Le bot télécharge la vidéo, la met dans une nouvelle carte de ta base Notion
avec le statut « Idée », puis te répond avec le lien de la carte.

Deux façons de le lancer :
  python bot.py          -> tourne en continu sur ton ordi (réponse instantanée)
  python bot.py --once   -> traite les messages en attente puis s'arrête
                            (c'est ce que fait GitHub Actions toutes les 5 min)
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests

# ─────────────────────────────────────────────────────────────
# Réglages (à modifier ici si tu renommes des colonnes dans Notion)
# ─────────────────────────────────────────────────────────────

# Base « Pipeline contenu — Personal Brand » (dans AGENDA - @matteoesd)
DEFAULT_DATABASE_ID = "4241a82917a68142baa9f1f26c80318b"

PROP_STATUS = "Statut"            # colonne statut
STATUS_VALUE = "Idée"             # valeur donnée à chaque nouvelle carte
PROP_PLATFORM = "Plateforme"
PLATFORM_VALUE = "Instagram Reel"
PROP_LINK = "Lien source"         # lien Instagram (sert aussi à éviter les doublons)
PROP_ACCOUNT = "Compte source"    # @compte qui a posté la vidéo
PROP_VIEWS = "Vues source"        # nombre de vues, si Instagram le donne

AUDIO_KBPS = 64                   # qualité audio après compression
MIN_VIDEO_KBPS = 120              # en dessous, la vidéo serait illisible : on garde juste le lien
NOTION_SINGLE_UPLOAD_MAX = 20 * 1024 * 1024  # limite d'un envoi simple de l'API Notion

# ─────────────────────────────────────────────────────────────


def load_dotenv(path=".env"):
    """Lit un fichier .env (mode local) sans dépendance externe."""
    p = Path(__file__).with_name(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv()

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
NOTION_TOKEN = os.environ.get("NOTION_TOKEN", "").strip()
DATABASE_ID = (os.environ.get("NOTION_DATABASE_ID") or DEFAULT_DATABASE_ID).strip().replace("-", "")
ALLOWED_USER_IDS = {
    int(x) for x in re.split(r"[,\s]+", os.environ.get("TELEGRAM_ALLOWED_USER_ID", "").strip()) if x.isdigit()
}
IG_COOKIES = os.environ.get("IG_COOKIES", "")                      # contenu d'un cookies.txt (GitHub)
IG_COOKIES_FILE = os.environ.get("IG_COOKIES_FILE", "").strip()    # chemin d'un cookies.txt (local)
IG_COOKIES_FROM_BROWSER = os.environ.get("IG_COOKIES_FROM_BROWSER", "").strip()  # ex : chrome, firefox, safari

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"


def log(*args):
    print(time.strftime("[%H:%M:%S]"), *args, flush=True)


# ─────────────────────────── Telegram ───────────────────────────

def tg(method, **params):
    r = requests.post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}", json=params, timeout=70)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram {method} : {data.get('description', data)}")
    return data["result"]


def reply(chat_id, text, reply_to=None):
    params = {"chat_id": chat_id, "text": text, "link_preview_options": {"is_disabled": True}}
    if reply_to:
        params["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
    try:
        tg("sendMessage", **params)
    except Exception as e:  # une réponse ratée ne doit jamais bloquer le bot
        log("Réponse Telegram impossible :", e)


# ─────────────────────────── Notion ───────────────────────────

def notion(method, path, **kwargs):
    headers = {"Authorization": f"Bearer {NOTION_TOKEN}", "Notion-Version": NOTION_VERSION}
    r = requests.request(method, NOTION_API + path, headers=headers, timeout=180, **kwargs)
    if r.status_code >= 400:
        raise RuntimeError(f"Notion {method} {path} -> {r.status_code} : {r.text[:400]}")
    return r.json()


def notion_upload_limit():
    """Taille max d'un fichier dans ton espace Notion (5 Mo en gratuit, 5 Go en payant)."""
    try:
        me = notion("GET", "/users/me")
        return int(me["bot"]["workspace_limits"]["max_file_upload_size_in_bytes"])
    except Exception as e:
        log("Limite Notion inconnue, on prend 5 Mo :", e)
        return 5 * 1024 * 1024


def notion_schema():
    """Colonnes de la base : {nom: type}. Permet de ne remplir que les colonnes qui existent."""
    db = notion("GET", f"/databases/{DATABASE_ID}")
    return {name: prop["type"] for name, prop in db["properties"].items()}


def find_existing_card(link, schema):
    if schema.get(PROP_LINK) != "url":
        return None
    res = notion("POST", f"/databases/{DATABASE_ID}/query",
                 json={"filter": {"property": PROP_LINK, "url": {"equals": link}}, "page_size": 1})
    return res["results"][0]["url"] if res["results"] else None


def notion_upload_video(path):
    name = Path(path).name
    upload = notion("POST", "/file_uploads", json={"filename": name, "content_type": "video/mp4"})
    with open(path, "rb") as f:
        notion("POST", f"/file_uploads/{upload['id']}/send", files={"file": (name, f, "video/mp4")})
    return upload["id"]


def rich_text(text):
    """Notion limite chaque bloc de texte à 2000 caractères."""
    text = text or ""
    return [{"type": "text", "text": {"content": text[i:i + 1900]}} for i in range(0, len(text), 1900)] or []


def paragraph(text):
    return {"type": "paragraph", "paragraph": {"rich_text": rich_text(text)}}


def heading(text):
    return {"type": "heading_3", "heading_3": {"rich_text": rich_text(text)}}


def build_properties(schema, title, link, account, views):
    title_prop = next((n for n, t in schema.items() if t == "title"), "Nom")
    props = {title_prop: {"title": rich_text(title[:200])}}

    def put(name, value_by_type):
        kind = schema.get(name)
        if kind in value_by_type and value_by_type[kind] is not None:
            props[name] = value_by_type[kind]

    put(PROP_STATUS, {"status": {"status": {"name": STATUS_VALUE}},
                      "select": {"select": {"name": STATUS_VALUE}}})
    put(PROP_PLATFORM, {"select": {"select": {"name": PLATFORM_VALUE}},
                        "multi_select": {"multi_select": [{"name": PLATFORM_VALUE}]}})
    put(PROP_LINK, {"url": {"url": link}})
    if account:
        put(PROP_ACCOUNT, {"rich_text": {"rich_text": rich_text(account)}})
    if views is not None:
        put(PROP_VIEWS, {"number": {"number": views}})
    return props


def build_children(link, note, caption, file_upload_id, video_problem):
    children = []
    if note:
        children += [heading("📝 Ma note"), paragraph(note)]
    if file_upload_id:
        children.append({"type": "video", "video": {"type": "file_upload", "file_upload": {"id": file_upload_id}}})
    else:
        # Pas de fichier : on met l'aperçu Instagram pour pouvoir quand même regarder la vidéo
        children.append({"type": "embed", "embed": {"url": instagram_embed_url(link)}})
        if video_problem:
            children.append({"type": "callout", "callout": {
                "rich_text": rich_text(f"Vidéo non téléchargée : {video_problem}"),
                "icon": {"type": "emoji", "emoji": "⚠️"}}})
    children.append({"type": "bookmark", "bookmark": {"url": link}})
    if caption:
        children.append(heading("Légende originale"))
        children += [paragraph(block) for block in caption.split("\n\n") if block.strip()][:80]
    return children


# ─────────────────────────── Instagram ───────────────────────────

IG_LINK = re.compile(
    r"https?://(?:www\.|m\.)?instagram\.com/(?:(?P<user>[A-Za-z0-9_.]+)/)?(?P<kind>reels?|p|tv)/(?P<code>[A-Za-z0-9_-]+)",
    re.IGNORECASE,
)


def find_instagram_links(text):
    """Renvoie [(lien propre, @compte si présent dans le lien)] sans doublons."""
    found, seen = [], set()
    for m in IG_LINK.finditer(text or ""):
        kind = m.group("kind").lower()
        kind = "reel" if kind.startswith("reel") else kind
        clean = f"https://www.instagram.com/{kind}/{m.group('code')}/"
        if clean not in seen:
            seen.add(clean)
            user = m.group("user")
            found.append((clean, user if user and user.lower() not in {"reel", "reels", "p", "tv"} else None))
    return found


def instagram_embed_url(link):
    return link.rstrip("/") + "/embed/"


def ffmpeg_path():
    path = shutil.which("ffmpeg")
    if path:
        return path
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def cookie_options(workdir):
    opts = {}
    if IG_COOKIES.strip():
        cookie_file = Path(workdir) / "cookies.txt"
        cookie_file.write_text(IG_COOKIES.strip() + "\n", encoding="utf-8")
        opts["cookiefile"] = str(cookie_file)
    elif IG_COOKIES_FILE:
        opts["cookiefile"] = IG_COOKIES_FILE
    elif IG_COOKIES_FROM_BROWSER:
        opts["cookiesfrombrowser"] = (IG_COOKIES_FROM_BROWSER,)
    return opts


def download_instagram(link, workdir):
    """Télécharge la vidéo. Renvoie (infos, chemin du mp4 ou None)."""
    import yt_dlp

    opts = {
        "outtmpl": str(Path(workdir) / "%(id)s.%(ext)s"),
        "format": "bv*[height<=1920]+ba/b",
        "merge_output_format": "mp4",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        **cookie_options(workdir),
    }
    ff = ffmpeg_path()
    if ff:
        opts["ffmpeg_location"] = ff
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(link, download=True)
    if info.get("entries"):  # post carrousel : on garde la première vidéo
        info = next((e for e in info["entries"] if e and e.get("vcodec") != "none"), info["entries"][0]) or info
    videos = sorted(Path(workdir).glob("*.mp4"), key=lambda p: p.stat().st_mtime)
    return info, (videos[0] if videos else None)


def media_duration(path):
    """Durée en secondes, lue avec ffmpeg."""
    ff = ffmpeg_path()
    out = subprocess.run([ff, "-i", str(path)], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.?\d*)", out)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None


def fit_to_size(src, limit_bytes, duration=None):
    """Compresse la vidéo pour qu'elle passe sous la limite Notion. Renvoie le chemin, ou None."""
    target = int(limit_bytes * 0.93)
    if src.stat().st_size <= target:
        return src
    ff = ffmpeg_path()
    if not ff:
        return None
    duration = duration or media_duration(src)
    if not duration:
        return None
    for attempt, factor in enumerate((1.0, 0.85, 0.7)):
        video_kbps = int(target * 8 / 1000 / duration * factor) - AUDIO_KBPS
        if video_kbps < MIN_VIDEO_KBPS:
            return None
        long_side = 1280 if video_kbps >= 1500 else 960 if video_kbps >= 700 else 720 if video_kbps >= 350 else 540
        scale = (f"scale='if(gt(iw,ih),min({long_side},iw),-2)':'if(gt(iw,ih),-2,min({long_side},ih))'")
        out = src.with_name(f"compressed_{attempt}.mp4")
        cmd = [ff, "-y", "-loglevel", "error", "-i", str(src), "-vf", scale,
               "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{video_kbps}k",
               "-maxrate", f"{int(video_kbps * 1.2)}k", "-bufsize", f"{video_kbps * 2}k",
               "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k", "-ac", "2", "-movflags", "+faststart", str(out)]
        subprocess.run(cmd, check=True)
        if out.stat().st_size <= target:
            return out
    return None


def short_error(e):
    text = str(e)
    if "login" in text.lower() or "cookies" in text.lower() or "rate-limit" in text.lower():
        return "Instagram demande une connexion (ajoute des cookies Instagram, voir le README)"
    if "private" in text.lower():
        return "compte privé"
    return text.splitlines()[-1][:200] if text else "erreur inconnue"


# ─────────────────────────── Traitement ───────────────────────────

class Context:
    def __init__(self):
        self._limit = None
        self._schema = None

    @property
    def upload_limit(self):
        if self._limit is None:
            self._limit = notion_upload_limit()
        return self._limit

    @property
    def schema(self):
        if self._schema is None:
            self._schema = notion_schema()
        return self._schema


def make_title(note, caption, account):
    for source in (note, caption):
        line = next((l.strip() for l in (source or "").splitlines() if l.strip()), "")
        if line:
            return line[:90] + ("…" if len(line) > 90 else "")
    return f"Reel de @{account}" if account else "Reel Instagram"


def process_link(link, account_from_url, note, ctx):
    existing = find_existing_card(link, ctx.schema)
    if existing:
        return f"🔁 Déjà dans Notion : {existing}"

    with tempfile.TemporaryDirectory() as workdir:
        info, video, problem = {}, None, None
        try:
            info, video = download_instagram(link, workdir)
            if not video:
                problem = "ce post ne contient pas de vidéo"
        except Exception as e:
            problem = short_error(e)
            log("Téléchargement raté :", e)

        account = info.get("channel") or info.get("uploader_id") or account_from_url or info.get("uploader")
        if account and str(account).isdigit():
            account = account_from_url or info.get("uploader")
        caption = info.get("description") or ""
        views = info.get("view_count")

        upload_id = None
        if video:
            limit = min(ctx.upload_limit, NOTION_SINGLE_UPLOAD_MAX)
            try:
                small = fit_to_size(video, limit, info.get("duration"))
                if small:
                    upload_id = notion_upload_video(small)
                else:
                    problem = f"vidéo trop longue pour la limite Notion ({limit // (1024 * 1024)} Mo)"
            except Exception as e:
                problem = f"envoi vers Notion raté ({short_error(e)})"
                log("Upload raté :", e)

        page = notion("POST", "/pages", json={
            "parent": {"database_id": DATABASE_ID},
            "properties": build_properties(ctx.schema, make_title(note, caption, account), link,
                                           f"@{account}" if account else None, views),
            "children": build_children(link, note, caption, upload_id, problem),
        })

    if upload_id:
        return f"✅ Ajouté dans Notion avec la vidéo :\n{page['url']}"
    return f"⚠️ Carte créée, mais sans le fichier vidéo ({problem}).\nLe lien et l'aperçu Instagram sont dedans :\n{page['url']}"


HELP = (
    "Envoie-moi un lien Instagram (reel ou post vidéo), avec une note si tu veux.\n"
    "Je mets la vidéo dans une nouvelle carte « Idée » de ton pipeline Notion."
)


def handle_message(msg, ctx):
    chat_id = msg["chat"]["id"]
    user_id = (msg.get("from") or {}).get("id")
    text = msg.get("text") or msg.get("caption") or ""
    log("Message reçu de", user_id)

    if not ALLOWED_USER_IDS:
        reply(chat_id, f"Ton ID Telegram est : {user_id}\n"
                       "Ajoute-le dans le secret TELEGRAM_ALLOWED_USER_ID pour activer le bot.", msg["message_id"])
        return
    if user_id not in ALLOWED_USER_IDS:
        log("Message ignoré d'un inconnu :", user_id)
        return

    # Liens cachés derrière du texte cliquable
    entity_urls = " ".join(e.get("url", "") for e in (msg.get("entities") or msg.get("caption_entities") or []))
    links = find_instagram_links(text + " " + entity_urls)

    if not links:
        reply(chat_id, HELP, msg["message_id"])
        return

    note = re.sub(r"https?://\S+", "", text).strip(" \n-–—:")
    for link, account in links:
        log("Traitement :", link)
        try:
            answer = process_link(link, account, note, ctx)
        except Exception as e:
            log("Erreur :", e)
            answer = f"❌ Impossible de créer la carte pour {link}\n{str(e)[:300]}"
        reply(chat_id, answer, msg["message_id"])


def check_config():
    missing = [n for n, v in (("TELEGRAM_BOT_TOKEN", TELEGRAM_TOKEN), ("NOTION_TOKEN", NOTION_TOKEN)) if not v]
    if missing:
        # Sortie « normale » : pas d'e-mail d'échec de GitHub toutes les 5 min pendant l'installation
        log(f"Pas encore configuré, il manque : {', '.join(missing)} (voir le README)")
        sys.exit(0)


def run(once):
    check_config()
    ctx = Context()

    try:
        me = tg("getMe")
        log(f"Bot @{me.get('username')} ({me.get('first_name')})")
    except Exception as e:
        log("getMe :", e)
    log("ID autorisé :", "oui" if ALLOWED_USER_IDS else "pas encore (le bot répondra ton ID)")

    # Mode relais : le relais Cloudflare a transmis UN message via GitHub
    update_json = os.environ.get("TELEGRAM_UPDATE", "").strip()
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if not update_json and event_path and Path(event_path).exists():
        # lu depuis le fichier d'événement GitHub : le message n'apparaît pas dans les journaux
        update_json = ((json.loads(Path(event_path).read_text()).get("inputs") or {}).get("update") or "").strip()
    if update_json:
        msg = json.loads(update_json).get("message")
        if msg:
            handle_message(msg, ctx)
        log("Message du relais traité.")
        return

    # Mode « une passe » (lancement manuel) : on ne touche pas au relais s'il est actif
    if once:
        try:
            hook = tg("getWebhookInfo").get("url")
        except Exception:
            hook = None
        if hook:
            log("Relais actif (" + hook.split("/")[2] + ") : les messages arrivent par lui, rien à faire.")
            return
    else:
        try:
            if tg("getWebhookInfo").get("url"):
                log("⚠️ Le relais Cloudflare est désactivé tant que le mode local tourne.",
                    "Pour le réactiver ensuite : ouvre https://<ton-relais>.workers.dev/setup")
            tg("deleteWebhook")  # getUpdates ne marche pas si un webhook est actif
        except Exception as e:
            log("deleteWebhook :", e)

    offset = None
    log("Bot démarré", "(une passe)" if once else "(en continu, Ctrl+C pour arrêter)")
    while True:
        try:
            updates = tg("getUpdates", offset=offset, timeout=0 if once else 50, allowed_updates=["message"])
        except Exception as e:
            if once:
                log("getUpdates :", e)
                return
            log("getUpdates, nouvel essai dans 10 s :", e)
            time.sleep(10)
            continue

        if not updates and once:
            # cet appel a aussi confirmé à Telegram les messages déjà traités
            log("Plus rien en attente.")
            return

        for update in updates:
            offset = update["update_id"] + 1
            msg = update.get("message")
            if msg:
                try:
                    handle_message(msg, ctx)
                except Exception as e:
                    log("Message non traité :", e)


if __name__ == "__main__":
    run(once="--once" in sys.argv)
