import { DurableObject } from "cloudflare:workers";

/**
 * Lutuputu Gun Game — Cloudflare Edge Worker & SQLite Durable Object Room Server (v4)
 * - Persistent SQLite `room_state` + `room_players` with 60s mobile app-switch reconnect grace
 *   so switching to WhatsApp/Discord to share a room code NEVER drops the host or causes split rooms!
 * - Rejects joins to non-existent room codes (`room_not_found`) instead of creating phantom solo hosts.
 * - Enforces unique non-matching character archetypes (8 characters) + random free character assignment.
 * - Supports Host Transfer (`give_host`), Host Game-Mode / Timer / Lives / Bots customization,
 *   Map Voting, late/reconnected match catch-up, and synchronized post-match return to Room Lobby.
 */
const ORIGIN = "https://frogslayer69.github.io/lutuputu-gun-game";
const BUILD = "v5_phase8";

const MAX_SLOTS = 4;
const NCHAR = 8;
const MAP_COUNT = 5;
const RECONNECT_GRACE_MS = 60000;
const BOT_NAMES = ["VIPER", "COBRA", "FALCON", "SPECTRE"];
const GAME_MODES = ["dm", "brawl", "sniper", "heavy", "spy", "hack", "doors", "jet_bombing", "jet_fighter", "dismantle_bombs", "pass_bomb", "drones"];

const DEFAULT_CFG = {
  created: 0,
  host_token: "",
  game_mode: "dm",
  bot_count: 1,
  bot_diff: "easy",
  duration: 210,
  lives: 5,
  phase: "lobby",
  end_at: 0,
  active_match: null,
};

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type,Authorization",
  "Cache-Control": "no-store",
};

function apiJson(data, status = 200) {
  return Response.json(data, { status, headers: corsHeaders });
}

function safeText(value, max = 120) {
  return String(value || "").replace(/[\u0000-\u001f\u007f<>]/g, "").trim().slice(0, max);
}

function validPlayerId(value) {
  const id = String(value || "");
  return /^[A-Za-z0-9_-]{16,48}$/.test(id) ? id : "";
}

function validPlayerToken(value) {
  const token = String(value || "");
  return /^[A-Za-z0-9_-]{32,64}$/.test(token) ? token : "";
}

async function authorizePlayer(env, playerId, token) {
  if (!env.DB || !validPlayerId(playerId) || !validPlayerToken(token)) return false;
  const row = await env.DB.prepare("SELECT player_secret_hash FROM profiles WHERE player_id=?").bind(playerId).first();
  if (!row || !row.player_secret_hash) return false;
  return row.player_secret_hash === await sha256Hex(token);
}

async function readJson(request, maxBytes = 16_384) {
  const text = await request.text();
  if (text.length > maxBytes) throw new Error("Request too large");
  try { return JSON.parse(text || "{}"); } catch (_) { throw new Error("Invalid JSON"); }
}

async function sha256Hex(value) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, "0")).join("");
}

function randomHex(length = 32) {
  const bytes = crypto.getRandomValues(new Uint8Array(length));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

async function requireAdmin(request, env) {
  if (!env.DB || !env.ADMIN_EMAIL || !env.ADMIN_SESSION_SECRET) return false;
  const token = (request.headers.get("Authorization") || "").replace(/^Bearer\s+/i, "").trim();
  if (token.length < 40 || token.length > 128) return false;
  const hash = await sha256Hex(`${token}.${env.ADMIN_SESSION_SECRET}`);
  const row = await env.DB.prepare("SELECT email, expires_at FROM admin_sessions WHERE token_hash = ?").bind(hash).first();
  if (!row || row.email.toLowerCase() !== env.ADMIN_EMAIL.toLowerCase() || row.expires_at < Date.now()) return false;
  return true;
}

async function handleAdminApi(request, env, url) {
  if (!env.DB) return apiJson({ error: "D1 is not configured" }, 503);
  if (url.pathname === "/api/admin/request-code" && request.method === "POST") {
    if (!env.ADMIN_EMAIL || !env.RESEND_API_KEY || !env.ADMIN_FROM || !env.ADMIN_SESSION_SECRET) return apiJson({ error: "Admin email delivery is not configured" }, 503);
    const body = await readJson(request, 2048);
    const email = safeText(body.email, 160).toLowerCase();
    if (email !== env.ADMIN_EMAIL.toLowerCase()) return apiJson({ error: "Email is not authorized" }, 403);
    const previous = await env.DB.prepare("SELECT created_at FROM admin_codes WHERE email = ?").bind(email).first();
    if (previous && Date.now() - previous.created_at < 30_000) return apiJson({ error: "Wait 30 seconds before requesting another code" }, 429);
    const code = String(crypto.getRandomValues(new Uint32Array(1))[0] % 1_000_000).padStart(6, "0");
    const codeHash = await sha256Hex(`${email}.${code}.${env.ADMIN_SESSION_SECRET}`);
    const now = Date.now();
    await env.DB.prepare("INSERT OR REPLACE INTO admin_codes(email,code_hash,expires_at,attempts,created_at) VALUES(?,?,?,?,?)")
      .bind(email, codeHash, now + 10 * 60_000, 0, now).run();
    const mail = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { Authorization: `Bearer ${env.RESEND_API_KEY}`, "Content-Type": "application/json" },
      body: JSON.stringify({ from: env.ADMIN_FROM, to: [email], subject: "Lutuputu admin sign-in code", text: `Your one-time admin code is ${code}. It expires in 10 minutes.` }),
    });
    if (!mail.ok) return apiJson({ error: "Email delivery failed" }, 502);
    return apiJson({ ok: true });
  }
  if (url.pathname === "/api/admin/verify-code" && request.method === "POST") {
    if (!env.ADMIN_EMAIL || !env.ADMIN_SESSION_SECRET) return apiJson({ error: "Admin login is not configured" }, 503);
    const body = await readJson(request, 2048);
    const email = safeText(body.email, 160).toLowerCase();
    const code = String(body.code || "").replace(/\D/g, "").slice(0, 6);
    if (email !== env.ADMIN_EMAIL.toLowerCase() || code.length !== 6) return apiJson({ error: "Invalid email or code" }, 403);
    const row = await env.DB.prepare("SELECT code_hash, expires_at, attempts FROM admin_codes WHERE email = ?").bind(email).first();
    const expected = await sha256Hex(`${email}.${code}.${env.ADMIN_SESSION_SECRET}`);
    if (!row || row.expires_at < Date.now() || row.attempts >= 5 || row.code_hash !== expected) {
      if (row) await env.DB.prepare("UPDATE admin_codes SET attempts = attempts + 1 WHERE email = ?").bind(email).run();
      return apiJson({ error: "Invalid or expired code" }, 401);
    }
    await env.DB.prepare("DELETE FROM admin_codes WHERE email = ?").bind(email).run();
    const session = randomHex(32);
    const hash = await sha256Hex(`${session}.${env.ADMIN_SESSION_SECRET}`);
    const now = Date.now();
    await env.DB.prepare("INSERT INTO admin_sessions(token_hash,email,expires_at,created_at) VALUES(?,?,?,?)")
      .bind(hash, email, now + 12 * 60 * 60_000, now).run();
    return apiJson({ session, expires_in: 43_200 });
  }
  if (!(await requireAdmin(request, env))) return apiJson({ error: "Admin sign-in required" }, 401);
  if (url.pathname === "/api/admin/state" && request.method === "GET") {
    const { results: saves = [] } = await env.DB.prepare("SELECT save_key, state_json, updated_at FROM game_saves ORDER BY updated_at DESC LIMIT 20").all();
    const { results: announcements = [] } = await env.DB.prepare("SELECT id,title,body,active,created_at FROM announcements ORDER BY id DESC LIMIT 20").all();
    const { results: settings = [] } = await env.DB.prepare("SELECT setting_key,setting_value FROM admin_settings").all();
    const parsedSaves = Object.fromEntries(saves.map((s) => [s.save_key, (() => { try { return JSON.parse(s.state_json); } catch (_) { return {}; } })()]));
    return apiJson({ ok: true, saves: parsedSaves, announcements, settings: Object.fromEntries(settings.map((s) => [s.setting_key, s.setting_value])) });
  }
  if (url.pathname === "/api/admin/save" && request.method === "POST") {
    const body = await readJson(request, 128_000);
    const key = safeText(body.key, 48);
    if (!key || !body.state || typeof body.state !== "object") return apiJson({ error: "A save key and state object are required" }, 400);
    await env.DB.prepare("INSERT INTO game_saves(save_key,state_json,updated_by,updated_at) VALUES(?,?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now')) ON CONFLICT(save_key) DO UPDATE SET state_json=excluded.state_json,updated_by=excluded.updated_by,updated_at=excluded.updated_at")
      .bind(key, JSON.stringify(body.state), env.ADMIN_EMAIL.toLowerCase()).run();
    return apiJson({ ok: true });
  }
  if (url.pathname === "/api/admin/announcement" && request.method === "POST") {
    const body = await readJson(request, 4096);
    const title = safeText(body.title, 80), text = safeText(body.body, 500);
    if (!title || !text) return apiJson({ error: "Title and message are required" }, 400);
    await env.DB.prepare("INSERT INTO announcements(title,body,active) VALUES(?,?,1)").bind(title, text).run();
    return apiJson({ ok: true });
  }
  if (url.pathname === "/api/admin/control" && request.method === "POST") {
    const body = await readJson(request, 4096);
    const key = safeText(body.key, 40);
    if (!["maintenance", "global_message"].includes(key)) return apiJson({ error: "Unsupported control" }, 400);
    await env.DB.prepare("INSERT INTO admin_settings(setting_key,setting_value) VALUES(?,?) ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')")
      .bind(key, safeText(body.value, 500)).run();
    return apiJson({ ok: true });
  }
  return apiJson({ error: "Not found" }, 404);
}

async function handleGameApi(request, env, url) {
  if (url.pathname.startsWith("/api/admin/")) return handleAdminApi(request, env, url);
  if (url.pathname === "/api/admin/state" || url.pathname === "/api/admin/save" || url.pathname === "/api/admin/announcement" || url.pathname === "/api/admin/control") return handleAdminApi(request, env, url);
  if (!env.DB) return apiJson({ error: "D1 is not configured" }, 503);
  if (url.pathname === "/api/profile/sync" && request.method === "POST") {
    const body = await readJson(request, 12_000);
    const playerId = validPlayerId(body.player_id);
    const playerToken = validPlayerToken(body.player_token);
    if (!playerId || !playerToken) return apiJson({ error: "Invalid player credentials" }, 400);
    const secretHash = await sha256Hex(playerToken);
    const existing = await env.DB.prepare("SELECT player_secret_hash FROM profiles WHERE player_id=?").bind(playerId).first();
    if (existing && existing.player_secret_hash !== secretHash) return apiJson({ error: "Profile credentials do not match" }, 403);
    const username = safeText(body.username, 16).toUpperCase() || "AGENT";
    const starter = ["hat_00", "clothing_00", "boots_00", "glasses_00"];
    const equipped = { hat: "hat_00", clothing: "clothing_00", boots: "boots_00", glasses: "glasses_00" };
    await env.DB.prepare("INSERT INTO profiles(player_id,player_secret_hash,username,rating,currency,games_played,wins,cosmetics_json,equipped_json) VALUES(?,?,?,1000,500,0,0,?,?) ON CONFLICT(player_id) DO UPDATE SET username=excluded.username,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')")
      .bind(playerId,secretHash,username,JSON.stringify(starter),JSON.stringify(equipped)).run();
    return apiJson({ ok: true, player_id: playerId });
  }
  if (url.pathname === "/api/store/purchase" && request.method === "POST") {
    const body = await readJson(request, 2048);
    const playerId = validPlayerId(body.player_id), token = validPlayerToken(body.player_token);
    const itemId = safeText(body.item_id, 32);
    const match = /^(hat|clothing|boots|glasses)_(\d{2})$/.exec(itemId);
    if (!playerId || !token || !match || Number(match[2]) > 24) return apiJson({ error: "Invalid purchase" }, 400);
    if (!await authorizePlayer(env, playerId, token)) return apiJson({ error: "Profile credentials do not match" }, 403);
    const slot = match[1], index = Number(match[2]);
    // Every appearance item is free to unlock and equip; currency is for progression rewards.
    const price = 0;
    const current = await env.DB.prepare("SELECT currency,cosmetics_json,equipped_json FROM profiles WHERE player_id=?").bind(playerId).first();
    if (!current) return apiJson({ error: "Profile not found" }, 404);
    let owned = [], equipped = {};
    try { owned = JSON.parse(current.cosmetics_json || "[]"); } catch (_) {}
    try { equipped = JSON.parse(current.equipped_json || "{}"); } catch (_) {}
    const alreadyOwned = owned.includes(itemId);
    if (!alreadyOwned && Number(current.currency) < price) return apiJson({ error: "Not enough credits" }, 409);
    if (!alreadyOwned) owned.push(itemId);
    equipped[slot] = itemId;
    const balance = Math.max(0, Number(current.currency) - (alreadyOwned ? 0 : price));
    const result = await env.DB.prepare("UPDATE profiles SET currency=?,cosmetics_json=?,equipped_json=?,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE player_id=? AND player_secret_hash=? AND currency>=?")
      .bind(balance,JSON.stringify(owned),JSON.stringify(equipped),playerId,await sha256Hex(token),alreadyOwned ? 0 : price).run();
    if (result.meta?.changes === 0) return apiJson({ error: "Purchase could not be completed" }, 409);
    return apiJson({ ok: true, profile: { currency: balance, owned_cosmetics: owned, equipped_cosmetics: equipped } });
  }
  if (url.pathname === "/api/profile" && request.method === "GET") {
    const playerId = validPlayerId(url.searchParams.get("id"));
    if (!playerId) return apiJson({ error: "Invalid player id" }, 400);
    const profile = await env.DB.prepare("SELECT player_id,username,rating,currency,games_played,wins,cosmetics_json,equipped_json FROM profiles WHERE player_id = ?").bind(playerId).first();
    return apiJson({ profile: profile || null });
  }
  if (url.pathname === "/api/match/result" && request.method === "POST") {
    const body = await readJson(request, 2048);
    const playerId = validPlayerId(body.player_id);
    if (!await authorizePlayer(env, playerId, body.player_token)) return apiJson({ error: "Profile credentials do not match" }, 403);
    const score = clampInt(body.score, 0, 100_000, 0);
    const won = Boolean(body.won);
    const tournamentId = clampInt(body.tournament_id, 0, 2_000_000_000, 0);
    if (!playerId) return apiJson({ error: "Invalid player id" }, 400);
    let tournamentEligible = false;
    if (tournamentId > 0) {
      const entry = await env.DB.prepare("SELECT 1 FROM tournament_entries WHERE tournament_id=? AND player_id=?").bind(tournamentId,playerId).first();
      tournamentEligible = Boolean(entry);
    }
    const ranked = Boolean(body.ranked || tournamentEligible);
    const delta = ranked ? (won ? 24 : -14) : 0;
    const reward = Math.max(20, Math.min(150, 20 + Math.floor(score / 30)));
    const profile = await env.DB.prepare("SELECT rating FROM profiles WHERE player_id=?").bind(playerId).first();
    const oldRating = profile ? Number(profile.rating) : 1000;
    const newRating = Math.max(0, Math.min(4000, oldRating + delta));
    await env.DB.prepare("INSERT INTO profiles(player_id,player_secret_hash,username,rating,currency,games_played,wins) VALUES(?,?,?, ?,500+?,1,?) ON CONFLICT(player_id) DO UPDATE SET rating=?,currency=profiles.currency+?,games_played=profiles.games_played+1,wins=profiles.wins+?")
      .bind(playerId,await sha256Hex(body.player_token),safeText(body.username,16).toUpperCase()||"AGENT",newRating,reward,won?1:0,newRating,reward,won?1:0).run();
    if (tournamentEligible && won) await env.DB.prepare("UPDATE tournament_entries SET wins=wins+1 WHERE tournament_id=? AND player_id=?").bind(tournamentId,playerId).run();
    return apiJson({ ok: true, reward, rating_delta: delta, rating: newRating });
  }
  if (url.pathname === "/api/leaderboard" && request.method === "GET") {
    const limit = clampInt(url.searchParams.get("limit"), 1, 50, 20);
    const { results = [] } = await env.DB.prepare("SELECT username,rating,wins,games_played FROM profiles ORDER BY rating DESC,wins DESC LIMIT ?").bind(limit).all();
    return apiJson({ players: results });
  }
  if (url.pathname === "/api/announcements" && request.method === "GET") {
    const { results = [] } = await env.DB.prepare("SELECT id,title,body,created_at FROM announcements WHERE active=1 ORDER BY id DESC LIMIT 10").all();
    return apiJson({ announcements: results });
  }
  if (url.pathname === "/api/tournaments" && request.method === "GET") {
    const { results = [] } = await env.DB.prepare("SELECT t.id,t.title,t.mode,t.starts_at,t.max_players,t.status,(SELECT count(*) FROM tournament_entries e WHERE e.tournament_id=t.id) AS entrants FROM tournaments t WHERE t.status IN ('open','running') ORDER BY t.starts_at LIMIT 20").all();
    return apiJson({ tournaments: results });
  }
  if (url.pathname === "/api/tournaments/join" && request.method === "POST") {
    const body = await readJson(request, 2048);
    const playerId = validPlayerId(body.player_id), tournamentId = clampInt(body.tournament_id, 1, 2_000_000_000, 0);
    if (!playerId || !tournamentId) return apiJson({ error: "Invalid tournament or player" }, 400);
    if (!await authorizePlayer(env, playerId, body.player_token)) return apiJson({ error: "Profile credentials do not match" }, 403);
    const tournament = await env.DB.prepare("SELECT max_players,status FROM tournaments WHERE id=?").bind(tournamentId).first();
    if (!tournament || tournament.status !== "open") return apiJson({ error: "Tournament is closed" }, 409);
    const count = await env.DB.prepare("SELECT count(*) AS n FROM tournament_entries WHERE tournament_id=?").bind(tournamentId).first();
    if (count.n >= tournament.max_players) return apiJson({ error: "Tournament is full" }, 409);
    await env.DB.prepare("INSERT OR IGNORE INTO tournament_entries(tournament_id,player_id) VALUES(?,?)").bind(tournamentId,playerId).run();
    return apiJson({ ok: true });
  }
  if (url.pathname === "/api/friends" && request.method === "GET") {
    const playerId = validPlayerId(url.searchParams.get("player_id"));
    if (!playerId) return apiJson({ error: "Invalid player id" }, 400);
    const { results = [] } = await env.DB.prepare("SELECT p.player_id,p.username,f.status,CASE WHEN f.player_id=? THEN 'outgoing' ELSE 'incoming' END AS direction FROM friendships f JOIN profiles p ON p.player_id=CASE WHEN f.player_id=? THEN f.friend_id ELSE f.player_id END WHERE f.player_id=? OR f.friend_id=? ORDER BY f.created_at DESC LIMIT 40").bind(playerId,playerId,playerId,playerId).all();
    return apiJson({ friends: results });
  }
  if (url.pathname === "/api/friends" && request.method === "POST") {
    const body = await readJson(request, 2048);
    const playerId = validPlayerId(body.player_id), friendId = validPlayerId(body.friend_id);
    if (!playerId || !friendId || playerId === friendId) return apiJson({ error: "Invalid friend request" }, 400);
    if (!await authorizePlayer(env, playerId, body.player_token)) return apiJson({ error: "Profile credentials do not match" }, 403);
    await env.DB.prepare("INSERT OR IGNORE INTO friendships(player_id,friend_id,status) SELECT ?,?,'pending' WHERE EXISTS(SELECT 1 FROM profiles WHERE player_id=?) AND EXISTS(SELECT 1 FROM profiles WHERE player_id=?)")
      .bind(playerId,friendId,playerId,friendId).run();
    return apiJson({ ok: true });
  }
  if (url.pathname === "/api/friends/accept" && request.method === "POST") {
    const body = await readJson(request, 2048);
    const playerId = validPlayerId(body.player_id), friendId = validPlayerId(body.friend_id);
    if (!playerId || !friendId || playerId === friendId) return apiJson({ error: "Invalid friend request" }, 400);
    if (!await authorizePlayer(env, playerId, body.player_token)) return apiJson({ error: "Profile credentials do not match" }, 403);
    const requestRow = await env.DB.prepare("SELECT 1 FROM friendships WHERE player_id=? AND friend_id=? AND status='pending'").bind(friendId,playerId).first();
    if (!requestRow) return apiJson({ error: "No pending request from this player" }, 404);
    await env.DB.prepare("UPDATE friendships SET status='accepted' WHERE (player_id=? AND friend_id=?) OR (player_id=? AND friend_id=?)").bind(friendId,playerId,playerId,friendId).run();
    return apiJson({ ok: true });
  }
  if (url.pathname === "/api/chat" && request.method === "GET") {
    const room = safeText(url.searchParams.get("room"), 8).toUpperCase();
    const { results = [] } = await env.DB.prepare("SELECT username,message,created_at FROM chat_messages WHERE room_code=? ORDER BY id DESC LIMIT 40").bind(room).all();
    return apiJson({ messages: results.reverse() });
  }
  if (url.pathname === "/api/chat" && request.method === "POST") {
    const body = await readJson(request, 2048);
    const playerId = validPlayerId(body.player_id);
    const username = safeText(body.username, 16).toUpperCase() || "AGENT";
    const room = safeText(body.room, 8).toUpperCase() || "GLOBAL";
    const message = safeText(body.message, 120);
    if (!playerId || !message) return apiJson({ error: "Player and message are required" }, 400);
    if (!await authorizePlayer(env, playerId, body.player_token)) return apiJson({ error: "Profile credentials do not match" }, 403);
    await env.DB.prepare("INSERT INTO chat_messages(room_code,player_id,username,message) VALUES(?,?,?,?)").bind(room,playerId,username,message).run();
    return apiJson({ ok: true });
  }
  return apiJson({ error: "Not found" }, 404);
}

const ADMIN_PAGE = `<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Lutuputu Admin</title><style>body{background:#0b0d16;color:#eef5ff;font:15px Consolas,monospace;max-width:760px;margin:32px auto;padding:0 16px}h1{color:#00e4ff}section{background:#101421;border:1px solid #445882;padding:16px;margin:14px 0}input,textarea,button{font:inherit;color:inherit;background:#171e30;border:1px solid #536b9a;padding:8px;margin:4px}textarea{width:98%;min-height:90px}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>LUTUPUTU / ADMIN</h1><p>One-time email code access.</p><section id="login"><input id="email" type="email" placeholder="Admin email"><button id="send">Send code</button><input id="code" inputmode="numeric" maxlength="6" placeholder="6-digit code"><button id="verify">Sign in</button><p id="msg"></p></section><main id="app" hidden><section><h2>State</h2><pre id="state"></pre></section><section><h2>Save control</h2><input id="key" value="global"><textarea id="data">{}</textarea><button id="save">Save</button></section><section><h2>Announcement</h2><input id="title" placeholder="Title"><textarea id="body" placeholder="Message"></textarea><button id="news">Publish</button></section><button id="logout">Sign out</button></main><script>const $=x=>document.getElementById(x),k="lutu_admin_session";async function api(p,b){let r=await fetch(p,{method:b?"POST":"GET",headers:{"Content-Type":"application/json",...(localStorage.getItem(k)?{Authorization:"Bearer "+localStorage.getItem(k)}:{})},...(b?{body:JSON.stringify(b)}:{})});let d=await r.json();if(!r.ok)throw Error(d.error||r.statusText);return d}async function open(){let d=await api("/api/admin/state");$("state").textContent=JSON.stringify(d,null,2);$("login").hidden=true;$("app").hidden=false}$("send").onclick=async()=>{try{await api("/api/admin/request-code",{email:$("email").value});$("msg").textContent="Check your inbox"}catch(e){$("msg").textContent=e.message}};$("verify").onclick=async()=>{try{let d=await api("/api/admin/verify-code",{email:$("email").value,code:$("code").value});localStorage.setItem(k,d.session);await open()}catch(e){$("msg").textContent=e.message}};$("save").onclick=async()=>{try{await api("/api/admin/save",{key:$("key").value,state:JSON.parse($("data").value)});alert("Saved")}catch(e){alert(e.message)}};$("news").onclick=async()=>{try{await api("/api/admin/announcement",{title:$("title").value,body:$("body").value});alert("Published")}catch(e){alert(e.message)}};$("logout").onclick=()=>{localStorage.removeItem(k);location.reload()};if(localStorage.getItem(k))open().catch(()=>localStorage.removeItem(k));</script></html>`;

function clampInt(v, lo, hi, dflt) {
  const n = Math.round(Number(v));
  if (!Number.isFinite(n)) return dflt;
  return Math.max(lo, Math.min(hi, n));
}

export class GameRoom extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.env = env;
    ctx.blockConcurrencyWhile(async () => {
      this.ctx.storage.sql.exec(`
        CREATE TABLE IF NOT EXISTS room_kv (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          cfg TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS room_members (
          token TEXT PRIMARY KEY,
          slot INTEGER NOT NULL,
          name TEXT NOT NULL,
          char_idx INTEGER NOT NULL,
          vote INTEGER NOT NULL DEFAULT 0,
          colo TEXT NOT NULL DEFAULT 'EDGE',
          connected INTEGER NOT NULL DEFAULT 1,
          last_seen INTEGER NOT NULL DEFAULT 0
        );
      `);
    });
  }

  _cfg() {
    const rows = this.ctx.storage.sql.exec("SELECT cfg FROM room_kv WHERE id = 1").toArray();
    let parsed = {};
    if (rows.length > 0) {
      try { parsed = JSON.parse(rows[0].cfg); } catch (_) { parsed = {}; }
    }
    return Object.assign({}, DEFAULT_CFG, parsed);
  }

  _saveCfg(cfg) {
    this.ctx.storage.sql.exec("INSERT OR REPLACE INTO room_kv (id, cfg) VALUES (1, ?)", JSON.stringify(cfg));
  }

  _members() {
    return this.ctx.storage.sql.exec(
      "SELECT token, slot, name, char_idx, vote, colo, connected, last_seen FROM room_members ORDER BY slot ASC"
    ).toArray();
  }

  _upsertMember(m) {
    this.ctx.storage.sql.exec(
      `INSERT OR REPLACE INTO room_members (token, slot, name, char_idx, vote, colo, connected, last_seen)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
      m.token, m.slot, m.name, m.char_idx, m.vote, m.colo || "EDGE", m.connected ? 1 : 0, m.last_seen || Date.now()
    );
  }

  _removeMember(token) {
    this.ctx.storage.sql.exec("DELETE FROM room_members WHERE token = ?", token);
  }

  _pruneStaleMembers() {
    const now = Date.now();
    // Refresh connected status from live WebSockets first
    const liveTokens = new Set();
    for (const ws of this.ctx.getWebSockets()) {
      const att = ws.deserializeAttachment();
      if (att && att.token) liveTokens.add(att.token);
    }
    const members = this._members();
    let changed = false;
    for (const m of members) {
      if (liveTokens.has(m.token)) {
        if (!m.connected) {
          this.ctx.storage.sql.exec("UPDATE room_members SET connected = 1, last_seen = ? WHERE token = ?", now, m.token);
          changed = true;
        }
      } else {
        if (m.connected) {
          this.ctx.storage.sql.exec("UPDATE room_members SET connected = 0, last_seen = ? WHERE token = ?", now, m.token);
          m.connected = 0;
          m.last_seen = now;
        }
        if (now - Number(m.last_seen || 0) > RECONNECT_GRACE_MS) {
          this._removeMember(m.token);
          changed = true;
        }
      }
    }
    return changed;
  }

  _ensureHost(members, cfg) {
    if (members.length === 0) return null;
    let host = members.find((m) => m.token === cfg.host_token);
    // Prefer a currently connected player if previous host vanished completely
    if (!host) {
      host = members.find((m) => m.connected === 1) || members[0];
      cfg.host_token = host.token;
      this._saveCfg(cfg);
    }
    return host;
  }

  _randomFreeChar(takenSet) {
    const free = [];
    for (let c = 0; c < NCHAR; c++) {
      if (!takenSet.has(c)) free.push(c);
    }
    if (free.length === 0) return Math.floor(Math.random() * NCHAR);
    return free[Math.floor(Math.random() * free.length)];
  }

  _winningMap(members, host, votes) {
    let bestMap = host ? clampInt(host.vote, 0, MAP_COUNT - 1, 0) : 0;
    let bestCnt = votes[String(bestMap)] || 0;
    for (let m = 0; m < MAP_COUNT; m++) {
      const cnt = votes[String(m)] || 0;
      if (cnt > bestCnt) {
        bestCnt = cnt;
        bestMap = m;
      }
    }
    return bestMap;
  }

  _buildLobbyState() {
    this._pruneStaleMembers();
    const cfg = this._cfg();
    const members = this._members();
    if (members.length === 0) return null;
    const host = this._ensureHost(members, cfg);
    const votes = {};
    const players = {};
    for (const m of members) {
      const v = clampInt(m.vote, 0, MAP_COUNT - 1, 0);
      votes[String(v)] = (votes[String(v)] || 0) + 1;
      players[String(m.slot)] = {
        uid: m.token,
        name: m.name,
        char_idx: m.char_idx,
        color_idx: m.char_idx,
        vote: v,
        colo: m.connected ? (m.colo || "EDGE") : "WAIT",
        online: m.connected === 1,
      };
    }
    return {
      t: "lobby_state",
      phase: cfg.phase,
      host_slot: host ? host.slot : 0,
      map_idx: this._winningMap(members, host, votes),
      votes: votes,
      bot_count: cfg.bot_count,
      bot_diff: cfg.bot_diff,
      game_mode: cfg.game_mode,
      duration: cfg.duration,
      lives: cfg.lives,
      players: players,
    };
  }

  _send(ws, obj) {
    try { ws.send(JSON.stringify(obj)); } catch (_) {}
  }

  _broadcast(obj) {
    const raw = JSON.stringify(obj);
    for (const ws of this.ctx.getWebSockets()) {
      try { ws.send(raw); } catch (_) {}
    }
  }

  _broadcastLobby() {
    const st = this._buildLobbyState();
    if (st) this._broadcast(st);
  }

  _applyRules(cfg, pkt) {
    if (pkt.game_mode !== undefined && GAME_MODES.includes(pkt.game_mode)) {
      cfg.game_mode = pkt.game_mode;
      if (cfg.game_mode === "brawl") cfg.lives = 0; // 0 = infinite lives timed brawl
      else if (cfg.lives === 0) cfg.lives = 5;
    }
    if (pkt.bot_count !== undefined) cfg.bot_count = clampInt(pkt.bot_count, 0, 3, 1);
    if (pkt.bot_diff !== undefined) cfg.bot_diff = pkt.bot_diff === "normal" ? "normal" : "easy";
    if (pkt.duration !== undefined) cfg.duration = clampInt(pkt.duration, 45, 900, 210);
    if (pkt.lives !== undefined) {
      cfg.lives = cfg.game_mode === "brawl" ? 0 : clampInt(pkt.lives, 0, 15, 5);
    }
  }

  async fetch(request) {
    const up = request.headers.get("Upgrade");
    if (!up || up.toLowerCase() !== "websocket") {
      this._pruneStaleMembers();
      return Response.json({
        ok: true,
        created: this._cfg().created === 1,
        players: this._members().length,
        sockets: this.ctx.getWebSockets().length,
      });
    }
    const pair = new WebSocketPair();
    const client = pair[0];
    const server = pair[1];
    const colo = (request.cf && request.cf.colo) ? String(request.cf.colo) : "EDGE";
    server.serializeAttachment({ token: "", slot: -1, colo: colo });
    this.ctx.acceptWebSocket(server);
    return new Response(null, { status: 101, webSocket: client });
  }

  async alarm() {
    this._pruneStaleMembers();
    const cfg = this._cfg();
    const members = this._members();
    if (members.length === 0) {
      cfg.created = 0;
      cfg.phase = "lobby";
      cfg.active_match = null;
      cfg.host_token = "";
      this._saveCfg(cfg);
      return;
    }
    if (cfg.phase === "playing" && cfg.end_at > 0 && Date.now() >= cfg.end_at + 6000) {
      cfg.phase = "lobby";
      cfg.active_match = null;
      cfg.end_at = 0;
      this._saveCfg(cfg);
    }
    this._broadcastLobby();
    // Schedule another cleanup check if anyone is temporarily disconnected
    if (members.some((m) => !m.connected)) {
      await this.ctx.storage.setAlarm(Date.now() + 15000);
    }
  }

  async webSocketMessage(ws, message) {
    let pkt;
    try {
      pkt = JSON.parse(typeof message === "string" ? message : new TextDecoder().decode(message));
    } catch (_) {
      return;
    }
    const pt = pkt.t;
    const now = Date.now();

    if (pt === "ping") {
      const att = ws.deserializeAttachment();
      if (att && att.token) {
        this.ctx.storage.sql.exec("UPDATE room_members SET connected = 1, last_seen = ? WHERE token = ?", now, att.token);
      }
      this._send(ws, { t: "pong", target: pkt.uid, ts: pkt.ts });
      return;
    }

    const att = ws.deserializeAttachment() || { token: "", slot: -1, colo: "EDGE" };
    this._pruneStaleMembers();
    const cfg = this._cfg();

    if (pt === "join_req") {
      const rawToken = String(pkt.token || pkt.uid || "").trim().slice(0, 40);
      const token = rawToken || ("t_" + crypto.randomUUID().replace(/-/g, "").slice(0, 12));
      const isCreator = Boolean(pkt.is_creator);

      let members = this._members();
      const existing = members.find((m) => m.token === token);

      // If joining (not creating) a room that was NEVER created or already closed, reject cleanly!
      if (!isCreator && !existing && (!cfg.created || members.length === 0)) {
        this._send(ws, { t: "room_not_found" });
        return;
      }

      // Deduplicate any stale socket using the exact same session token
      for (const otherWs of this.ctx.getWebSockets()) {
        if (otherWs !== ws) {
          const oa = otherWs.deserializeAttachment();
          if (oa && oa.token === token) {
            try { otherWs.close(1000, "replaced"); } catch (_) {}
          }
        }
      }

      const others = members.filter((m) => m.token !== token);
      let slot = existing ? existing.slot : -1;
      const takenSlots = new Set(others.map((m) => m.slot));
      if (slot < 0 || takenSlots.has(slot)) {
        slot = -1;
        for (let s = 0; s < MAX_SLOTS; s++) {
          if (!takenSlots.has(s)) { slot = s; break; }
        }
      }
      if (slot < 0) {
        this._send(ws, { t: "room_full" });
        return;
      }

      const rawName = String(pkt.name || "AGENT").trim().toUpperCase().replace(/[^A-Z0-9 _-]/g, "").slice(0, 9) || "AGENT";
      const takenNames = new Set(others.map((m) => m.name));
      let finalName = rawName;
      if (takenNames.has(finalName)) {
        let suffix = 2;
        while (takenNames.has(rawName.slice(0, 7) + "-" + suffix)) suffix++;
        finalName = rawName.slice(0, 7) + "-" + suffix;
      }

      // Unique non-matching character assignment! (-1 or taken -> random unused character!)
      const takenChars = new Set(others.map((m) => m.char_idx));
      let reqChar = existing ? existing.char_idx : clampInt(pkt.char_idx, -1, NCHAR - 1, -1);
      if (pkt.prefer_random && !existing) reqChar = -1;
      if (reqChar < 0 || takenChars.has(reqChar)) {
        reqChar = this._randomFreeChar(takenChars);
      }

      const vote = existing ? existing.vote : clampInt(pkt.map_idx, 0, MAP_COUNT - 1, 0);
      this._upsertMember({
        token: token,
        slot: slot,
        name: finalName,
        char_idx: reqChar,
        vote: vote,
        colo: att.colo || "EDGE",
        connected: 1,
        last_seen: now,
      });

      att.token = token;
      att.slot = slot;
      ws.serializeAttachment(att);

      if (isCreator && others.length === 0) {
        cfg.created = 1;
        cfg.host_token = token;
        cfg.phase = "lobby";
        cfg.active_match = null;
        this._applyRules(cfg, pkt);
        this._saveCfg(cfg);
      } else if (!cfg.created) {
        cfg.created = 1;
        this._saveCfg(cfg);
      }

      this._send(ws, { t: "joined_ack", token: token, slot: slot, name: finalName, char_idx: reqChar });
      this._broadcastLobby();

      // If match is currently live and this player reconnected or joined right on launch, sync them into the match!
      if (cfg.phase === "playing" && cfg.active_match) {
        const rem = Math.max(10, Math.round((cfg.end_at - now) / 1000));
        const catchup = Object.assign({}, cfg.active_match, { remaining_sec: rem });
        // Ensure this player is in roster if they joined mid-launch
        if (!catchup.roster.some((r) => r.slot === slot)) {
          catchup.roster = catchup.roster.filter((r) => !(r.is_bot && r.slot === slot));
          catchup.roster.push({ slot: slot, name: finalName, char_idx: reqChar, color_idx: reqChar, is_bot: false });
        }
        this._send(ws, catchup);
      }
      return;
    }

    if (!att.token || att.slot < 0) return;

    if (pt === "leave_room") {
      this._removeMember(att.token);
      att.token = "";
      att.slot = -1;
      ws.serializeAttachment(att);
      const rem = this._members();
      if (rem.length === 0) {
        cfg.created = 0;
        cfg.phase = "lobby";
        cfg.active_match = null;
        cfg.host_token = "";
        this._saveCfg(cfg);
      } else {
        this._ensureHost(rem, cfg);
        this._broadcastLobby();
      }
      return;
    }

    const members = this._members();
    const me = members.find((m) => m.token === att.token);
    if (!me) return;
    const host = this._ensureHost(members, cfg);
    const isHost = Boolean(host && host.token === me.token);

    if (pt === "vote_map") {
      me.vote = clampInt(pkt.map_idx, 0, MAP_COUNT - 1, 0);
      me.last_seen = now;
      me.connected = 1;
      this._upsertMember(me);
      this._broadcastLobby();
      return;
    }

    if (pt === "set_char") {
      const others = members.filter((m) => m.token !== me.token);
      const takenChars = new Set(others.map((m) => m.char_idx));
      let nextChar = clampInt(pkt.char_idx, -1, NCHAR - 1, -1);
      if (nextChar < 0) {
        // Random unused character (different from current if possible)
        const pool = new Set(takenChars);
        if (pool.size < NCHAR - 1) pool.add(me.char_idx);
        nextChar = this._randomFreeChar(pool);
      } else if (takenChars.has(nextChar)) {
        // Step in requested direction (`dir`: 1 or -1) to the next free character!
        const step = Number(pkt.dir) < 0 ? -1 : 1;
        for (let i = 1; i <= NCHAR; i++) {
          const cand = (nextChar + step * i + NCHAR * 4) % NCHAR;
          if (!takenChars.has(cand)) { nextChar = cand; break; }
        }
      }
      if (!takenChars.has(nextChar)) {
        me.char_idx = nextChar;
        me.last_seen = now;
        this._upsertMember(me);
      }
      this._broadcastLobby();
      return;
    }

    if (pt === "room_cfg") {
      if (isHost) {
        this._applyRules(cfg, pkt);
        this._saveCfg(cfg);
        this._broadcastLobby();
      }
      return;
    }

    if (pt === "give_host") {
      if (isHost) {
        const targetSlot = clampInt(pkt.slot, 0, MAX_SLOTS - 1, -1);
        const target = members.find((m) => m.slot === targetSlot && m.token !== me.token);
        if (target) {
          cfg.host_token = target.token;
          this._saveCfg(cfg);
          this._broadcast({ t: "host_changed", slot: target.slot, name: target.name });
          this._broadcastLobby();
        }
      }
      return;
    }

    if (pt === "start_req") {
      if (!isHost) return;
      const matchMembers = cfg.game_mode === "hack" ? members.slice(0, 2) : members;
      const usedSlots = new Set(matchMembers.map((m) => m.slot));
      const takenChars = new Set(matchMembers.map((m) => m.char_idx));
      const roster = matchMembers.map((m) => ({
        slot: m.slot,
        name: m.name,
        char_idx: m.char_idx,
        color_idx: m.char_idx,
        is_bot: false,
      }));
      let addedBots = 0;
      const wantedBots = cfg.game_mode === "hack" ? (matchMembers.length === 1 ? 1 : 0) : cfg.bot_count;
      for (let s = 0; s < MAX_SLOTS && addedBots < wantedBots; s++) {
        if (usedSlots.has(s)) continue;
        const bChar = this._randomFreeChar(takenChars);
        takenChars.add(bChar);
        roster.push({
          slot: s,
          name: "BOT-" + BOT_NAMES[addedBots % BOT_NAMES.length].slice(0, 4),
          char_idx: bChar,
          color_idx: bChar,
          is_bot: true,
        });
        addedBots++;
      }
      const votes = {};
      for (const m of members) votes[String(m.vote)] = (votes[String(m.vote)] || 0) + 1;
      const winMap = this._winningMap(members, host, votes);

      const startPayload = {
        t: "start_match",
        match_id: "m_" + now,
        host_slot: host.slot,
        map_idx: winMap,
        bot_diff: cfg.bot_diff,
        game_mode: cfg.game_mode,
        duration: cfg.duration,
        lives: cfg.game_mode === "brawl" ? 0 : cfg.lives,
        roster: roster,
      };
      cfg.phase = "playing";
      cfg.end_at = now + cfg.duration * 1000;
      cfg.active_match = startPayload;
      this._saveCfg(cfg);
      await this.ctx.storage.setAlarm(cfg.end_at + 7000);
      this._broadcast(startPayload);
      return;
    }

    if (pt === "back_to_lobby" || pt === "req_lobby") {
      if (isHost && pt === "back_to_lobby" && cfg.phase !== "lobby") {
        cfg.phase = "lobby";
        cfg.active_match = null;
        cfg.end_at = 0;
        this._saveCfg(cfg);
        this._broadcast({ t: "return_lobby" });
      }
      this._broadcastLobby();
      return;
    }

    if (pt === "chat") {
      const text = safeText(pkt.text, 120);
      const sticker = safeText(pkt.sticker, 16);
      if (!text && !sticker) return;
      const roomCode = String(new URL(request.url).pathname.split("/").pop() || "").toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
      const chatPkt = { t: "chat", slot: me.slot, name: me.name, text, sticker, ts: now };
      if (this.env.DB) {
        await this.env.DB.prepare("INSERT INTO chat_messages(room_code,player_id,username,message) VALUES(?,?,?,?)")
          .bind(roomCode, me.token, me.name, text || `[${sticker}]`).run();
      }
      this._broadcast(chatPkt);
      return;
    }

    // Fast sub-millisecond combat packet relay to all other sockets in this room!
    const wire = typeof message === "string" ? message : new TextDecoder().decode(message);
    for (const peer of this.ctx.getWebSockets()) {
      if (peer !== ws) {
        try { peer.send(wire); } catch (_) {}
      }
    }
  }

  async _onDisconnect(ws) {
    const att = ws.deserializeAttachment();
    if (att && att.token) {
      this.ctx.storage.sql.exec(
        "UPDATE room_members SET connected = 0, last_seen = ? WHERE token = ?",
        Date.now(),
        att.token
      );
      await this.ctx.storage.setAlarm(Date.now() + 16000);
    }
    this._broadcastLobby();
  }

  async webSocketClose(ws, code) {
    try {
      if (code >= 1000 && code < 5000 && ![1004, 1005, 1006, 1015].includes(code)) ws.close(code, "bye");
      else ws.close();
    } catch (_) {}
    await this._onDisconnect(ws);
  }

  async webSocketError(ws) {
    try { ws.close(); } catch (_) {}
    await this._onDisconnect(ws);
  }
}

async function serveGame(request, env) {
  if (env.ASSETS) return env.ASSETS.fetch(request);
  const url = new URL(request.url);
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response("Method not allowed", { status: 405 });
  }
  const path = url.pathname === "/" ? "/index.html" : url.pathname;
  const upstream = await fetch(ORIGIN + path + "?v=" + BUILD, {
    cf: { cacheEverything: true, cacheTtl: 45 },
  });
  const headers = new Headers(upstream.headers);
  headers.set("Cache-Control", "public, max-age=30");
  headers.set("Access-Control-Allow-Origin", "*");
  headers.delete("Set-Cookie");
  return new Response(upstream.body, { status: upstream.status, headers: headers });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: corsHeaders });
    if (url.pathname === "/admin" || url.pathname === "/admin/") {
      return new Response(ADMIN_PAGE, { headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } });
    }
    if (url.pathname === "/api/health") {
      return Response.json(
        { ok: true, game: "Lutuputu Gun Game", proto: 5, build: BUILD, d1: Boolean(env.DB), admin_email_configured: Boolean(env.ADMIN_EMAIL && env.RESEND_API_KEY && env.ADMIN_FROM && env.ADMIN_SESSION_SECRET), colo: (request.cf && request.cf.colo) || "EDGE" },
        { headers: corsHeaders }
      );
    }
    if (url.pathname.startsWith("/api/")) return handleGameApi(request, env, url);
    if (url.pathname.startsWith("/ws/room/")) {
      const code = url.pathname.slice("/ws/room/".length).trim().toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
      if (!code) return new Response("Invalid room code", { status: 400 });
      return env.ROOMS.getByName("room-v4-" + code).fetch(request);
    }
    return serveGame(request, env);
  }
};
