/**
 * Relais Telegram → GitHub (Cloudflare Worker, gratuit)
 *
 * Telegram envoie chaque message à ce relais. Le relais te répond « ⏳ reçu »
 * tout de suite, puis lance le bot sur GitHub en lui passant le message.
 *
 * À copier tel quel dans l'éditeur du Worker sur Cloudflare.
 * Secrets à ajouter dans le Worker (Settings → Variables and Secrets) :
 *   TELEGRAM_BOT_TOKEN        le token de BotFather
 *   GITHUB_TOKEN              ta clé GitHub (permission « Actions : Read and write » sur le repo)
 *   TELEGRAM_ALLOWED_USER_ID  ton ID Telegram
 * Puis ouvre une fois  https://<nom-du-worker>.<ton-compte>.workers.dev/setup
 */

const GITHUB_REPO = "sevenmaji/instatonotion";
const WORKFLOW_FILE = "bot.yml";
const BRANCH = "main";
const INSTAGRAM = /instagram\.com\/(?:[A-Za-z0-9_.]+\/)?(?:reels?|p|tv)\/[A-Za-z0-9_-]+/i;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === "/setup") return setup(url, env);

    if (url.pathname === "/telegram" && request.method === "POST") {
      if (request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== (await webhookSecret(env))) {
        return new Response("forbidden", { status: 403 });
      }
      const update = await request.json().catch(() => ({}));
      try {
        await handle(update, env);
      } catch (e) {
        console.log("Erreur relais :", e);
      }
      return new Response("ok"); // toujours 200, sinon Telegram renvoie le message en boucle
    }

    return text("Relais Insta → Notion actif. Ouvre /setup pour (re)brancher Telegram.");
  },
};

async function handle(update, env) {
  const msg = update.message;
  if (!msg) return;
  const chatId = msg.chat.id;
  const userId = String(msg.from?.id ?? "");
  const allowed = String(env.TELEGRAM_ALLOWED_USER_ID || "").split(/[,\s]+/).filter(Boolean);

  if (allowed.length === 0) {
    return send(env, chatId, msg.message_id,
      `Ton ID Telegram est : ${userId}\nAjoute-le dans les secrets du relais (TELEGRAM_ALLOWED_USER_ID).`);
  }
  if (!allowed.includes(userId)) return; // inconnu : on ignore

  const body = [msg.text, msg.caption, ...(msg.entities || []).map((e) => e.url),
    ...(msg.caption_entities || []).map((e) => e.url)].filter(Boolean).join(" ");
  if (!INSTAGRAM.test(body)) {
    return send(env, chatId, msg.message_id,
      "Envoie-moi un lien Instagram (reel ou post vidéo), avec une note si tu veux.\n" +
      "Je mets la vidéo dans une nouvelle carte « Idée » de ton pipeline Notion.");
  }

  // On ne transmet que le strict nécessaire au bot
  const slim = {
    message: {
      message_id: msg.message_id,
      chat: { id: chatId },
      from: { id: msg.from?.id },
      text: msg.text,
      caption: msg.caption,
      entities: msg.entities,
      caption_entities: msg.caption_entities,
    },
  };

  const res = await fetch(
    `https://api.github.com/repos/${GITHUB_REPO}/actions/workflows/${WORKFLOW_FILE}/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "insta-to-notion-relay",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: BRANCH, inputs: { update: JSON.stringify(slim) } }),
    },
  );

  if (res.ok) {
    await send(env, chatId, msg.message_id, "⏳ Reçu ! La carte arrive dans Notion d'ici 1 à 2 minutes.");
  } else {
    const detail = (await res.text()).slice(0, 200);
    await send(env, chatId, msg.message_id,
      `❌ GitHub a refusé de lancer le bot (${res.status}).\n` +
      (res.status === 401 || res.status === 403 || res.status === 404
        ? "Vérifie le secret GITHUB_TOKEN du relais (permission Actions : Read and write sur instatonotion)."
        : detail));
  }
}

async function setup(url, env) {
  const missing = ["TELEGRAM_BOT_TOKEN", "GITHUB_TOKEN", "TELEGRAM_ALLOWED_USER_ID"].filter((k) => !env[k]);
  if (missing.includes("TELEGRAM_BOT_TOKEN")) return text("❌ Il manque le secret TELEGRAM_BOT_TOKEN dans le Worker.");
  const hook = `${url.origin}/telegram`;
  const r = await tg(env, "setWebhook", {
    url: hook,
    secret_token: await webhookSecret(env),
    allowed_updates: ["message"],
  });
  if (!r.ok) return text("❌ Telegram a refusé : " + JSON.stringify(r));
  return text(
    "✅ Relais branché sur Telegram.\n" +
      (missing.length ? `⚠️ Secrets encore manquants : ${missing.join(", ")}\n` : "Tout est prêt : envoie un lien Instagram à ton bot.\n"),
  );
}

// Secret partagé avec Telegram, calculé à partir du token (pas besoin d'un secret de plus)
async function webhookSecret(env) {
  const data = new TextEncoder().encode("insta-relay:" + env.TELEGRAM_BOT_TOKEN);
  const hash = await crypto.subtle.digest("SHA-256", data);
  return [...new Uint8Array(hash)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 48);
}

async function tg(env, method, params) {
  const r = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  return r.json();
}

function send(env, chatId, replyTo, message) {
  return tg(env, "sendMessage", {
    chat_id: chatId,
    text: message,
    link_preview_options: { is_disabled: true },
    reply_parameters: { message_id: replyTo, allow_sending_without_reply: true },
  });
}

function text(body) {
  return new Response(body, { headers: { "content-type": "text/plain; charset=utf-8" } });
}
