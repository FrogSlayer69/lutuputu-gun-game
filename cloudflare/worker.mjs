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
const BUILD = "v3_final";

const MAX_SLOTS = 4;
const NCHAR = 8;
const MAP_COUNT = 5;
const RECONNECT_GRACE_MS = 60000;
const BOT_NAMES = ["VIPER", "COBRA", "FALCON", "SPECTRE"];
const GAME_MODES = ["dm", "brawl", "sniper", "heavy", "spy"];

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

function clampInt(v, lo, hi, dflt) {
  const n = Math.round(Number(v));
  if (!Number.isFinite(n)) return dflt;
  return Math.max(lo, Math.min(hi, n));
}

export class GameRoom extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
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
      const usedSlots = new Set(members.map((m) => m.slot));
      const takenChars = new Set(members.map((m) => m.char_idx));
      const roster = members.map((m) => ({
        slot: m.slot,
        name: m.name,
        char_idx: m.char_idx,
        color_idx: m.char_idx,
        is_bot: false,
      }));
      let addedBots = 0;
      for (let s = 0; s < MAX_SLOTS && addedBots < cfg.bot_count; s++) {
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
    if (url.pathname === "/api/health") {
      return Response.json(
        { ok: true, game: "Lutuputu Gun Game", proto: 4, build: BUILD, colo: (request.cf && request.cf.colo) || "EDGE" },
        { headers: { "Access-Control-Allow-Origin": "*" } }
      );
    }
    if (url.pathname.startsWith("/ws/room/")) {
      const code = url.pathname.slice("/ws/room/".length).trim().toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
      if (!code) return new Response("Invalid room code", { status: 400 });
      return env.ROOMS.getByName("room-v4-" + code).fetch(request);
    }
    return serveGame(request, env);
  }
};
