import { DurableObject } from "cloudflare:workers";

// Lutuputu Gun Game - Cloudflare edge Worker.
//  - /ws/room/<CODE>  -> SQLite Durable Object (WebSocket Hibernation) room server:
//    cross-IP room codes, unique usernames/colors, live map voting, fast relay.
//  - everything else  -> static game files (env.ASSETS if bound, otherwise the
//    GitHub Pages build, cached at Cloudflare's edge).
const ORIGIN = "https://frogslayer69.github.io/lutuputu-gun-game";
const BUILD = "f2b1d78"; // bump to bypass the edge cache after a new GitHub Pages build

export class GameRoom extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    ctx.blockConcurrencyWhile(async () => {
      this.ctx.storage.sql.exec(
        "CREATE TABLE IF NOT EXISTS room_cfg (id INTEGER PRIMARY KEY CHECK (id = 1), bot_count INTEGER NOT NULL DEFAULT 1, bot_diff TEXT NOT NULL DEFAULT 'easy', map_count INTEGER NOT NULL DEFAULT 5)"
      );
      this.ctx.storage.sql.exec(
        "INSERT OR IGNORE INTO room_cfg (id, bot_count, bot_diff, map_count) VALUES (1, 1, 'easy', 5)"
      );
    });
  }

  _getCfg() {
    const rows = this.ctx.storage.sql.exec("SELECT bot_count, bot_diff, map_count FROM room_cfg WHERE id = 1").toArray();
    return rows[0] || { bot_count: 1, bot_diff: "easy", map_count: 5 };
  }

  _saveCfg(botCount, botDiff, mapCount) {
    this.ctx.storage.sql.exec(
      "UPDATE room_cfg SET bot_count = ?, bot_diff = ?, map_count = ? WHERE id = 1",
      botCount, botDiff, mapCount
    );
  }

  async fetch(request) {
    const up = request.headers.get("Upgrade");
    if (!up || up.toLowerCase() !== "websocket") {
      return Response.json({ ok: true, connections: this.ctx.getWebSockets().length });
    }
    const pair = new WebSocketPair();
    const client = pair[0];
    const server = pair[1];
    const ip = request.headers.get("CF-Connecting-IP") || "";
    const colo = (request.cf && request.cf.colo) ? String(request.cf.colo) : "EDGE";
    server.serializeAttachment({ uid: "", slot: -1, name: "", color_idx: 0, vote: 0, ip_hash: ip.slice(-4), colo: colo });
    this.ctx.acceptWebSocket(server);
    return new Response(null, { status: 101, webSocket: client });
  }

  _activePlayers() {
    const list = [];
    for (const ws of this.ctx.getWebSockets()) {
      const att = ws.deserializeAttachment();
      if (att && att.slot >= 0 && att.uid) list.push({ ws: ws, att: att });
    }
    list.sort((a, b) => a.att.slot - b.att.slot);
    return list;
  }

  _broadcastLobby() {
    const cfg = this._getCfg();
    const active = this._activePlayers();
    if (active.length === 0) return;
    const hostSlot = active[0].att.slot;
    const votes = {};
    const players = {};
    for (const p of active) {
      const att = p.att;
      const v = Math.max(0, Math.min(15, Number(att.vote) || 0));
      votes[String(v)] = (votes[String(v)] || 0) + 1;
      players[String(att.slot)] = { uid: att.uid, name: att.name, color_idx: att.color_idx, vote: v, colo: att.colo || "EDGE" };
    }
    let winningMap = Number(active[0].att.vote) || 0;
    let bestCount = votes[String(winningMap)] || 0;
    for (const key of Object.keys(votes)) {
      if (votes[key] > bestCount) { bestCount = votes[key]; winningMap = Number(key); }
    }
    const msg = JSON.stringify({
      t: "lobby_state", host_slot: hostSlot, map_idx: winningMap, votes: votes,
      bot_count: cfg.bot_count, bot_diff: cfg.bot_diff, players: players
    });
    for (const ws of this.ctx.getWebSockets()) {
      try { ws.send(msg); } catch (e) {}
    }
  }

  async webSocketMessage(ws, message) {
    let pkt;
    try {
      pkt = JSON.parse(typeof message === "string" ? message : new TextDecoder().decode(message));
    } catch (e) {
      return;
    }
    const pt = pkt.t;

    if (pt === "ping") {
      try { ws.send(JSON.stringify({ t: "pong", target: pkt.uid, ts: pkt.ts })); } catch (e) {}
      return;
    }

    const att = ws.deserializeAttachment() || { uid: "", slot: -1, name: "AGENT", color_idx: 0, vote: 0 };

    if (pt === "join_req") {
      const uid = String(pkt.uid || ("u_" + crypto.randomUUID().slice(0, 6)));
      const rawName = String(pkt.name || "AGENT").trim().toUpperCase().slice(0, 9) || "AGENT";
      let reqColor = Math.abs(Number(pkt.color_idx) || 0) % 4;
      const reqMap = Math.max(0, Number(pkt.map_idx) || 0);
      const others = this._activePlayers().filter((x) => x.ws !== ws && x.att.uid !== uid);

      let slot = att.slot;
      const takenSlots = new Set(others.map((x) => x.att.slot));
      if (slot < 0 || takenSlots.has(slot)) {
        slot = -1;
        for (let s = 0; s < 4; s++) {
          if (!takenSlots.has(s)) { slot = s; break; }
        }
      }
      if (slot < 0) {
        try { ws.send(JSON.stringify({ t: "room_full" })); } catch (e) {}
        return;
      }

      const takenNames = new Set(others.map((x) => x.att.name));
      let finalName = rawName;
      if (takenNames.has(finalName)) {
        let suffix = 2;
        while (takenNames.has(rawName.slice(0, 7) + "-" + suffix)) suffix++;
        finalName = rawName.slice(0, 7) + "-" + suffix;
      }

      const takenColors = new Set(others.map((x) => x.att.color_idx));
      if (takenColors.has(reqColor)) {
        for (let c = 0; c < 4; c++) {
          if (!takenColors.has(c)) { reqColor = c; break; }
        }
      }

      att.uid = uid;
      att.slot = slot;
      att.name = finalName;
      att.color_idx = reqColor;
      att.vote = (att.slot >= 0 && att.vote) ? att.vote : reqMap;
      ws.serializeAttachment(att);

      if (pkt.is_creator && others.length === 0) {
        this._saveCfg(
          Math.max(0, Math.min(3, Number(pkt.bot_count == null ? 1 : pkt.bot_count))),
          pkt.bot_diff === "normal" ? "normal" : "easy",
          5
        );
      }
      this._broadcastLobby();
      return;
    }

    if (pt === "vote_map") {
      if (att.slot >= 0) {
        att.vote = Math.max(0, Math.min(15, Number(pkt.map_idx) || 0));
        ws.serializeAttachment(att);
        this._broadcastLobby();
      }
      return;
    }

    if (pt === "room_cfg") {
      const active = this._activePlayers();
      if (active.length > 0 && active[0].ws === ws) {
        const cfg = this._getCfg();
        const bc = pkt.bot_count !== undefined ? Math.max(0, Math.min(3, Number(pkt.bot_count))) : cfg.bot_count;
        const bd = pkt.bot_diff !== undefined ? (pkt.bot_diff === "normal" ? "normal" : "easy") : cfg.bot_diff;
        this._saveCfg(bc, bd, cfg.map_count);
        this._broadcastLobby();
      }
      return;
    }

    if (pt === "req_lobby") {
      this._broadcastLobby();
      return;
    }

    // Relay gameplay and start_match packets to every other player in the room.
    const wire = typeof message === "string" ? message : new TextDecoder().decode(message);
    for (const peer of this.ctx.getWebSockets()) {
      if (peer !== ws) {
        try { peer.send(wire); } catch (e) {}
      }
    }
  }

  async webSocketClose(ws, code) {
    try {
      if (code >= 1000 && code < 5000 && [1004, 1005, 1006, 1015].indexOf(code) < 0) ws.close(code, "bye");
      else ws.close();
    } catch (e) {}
    this._broadcastLobby();
  }

  async webSocketError(ws) {
    try { ws.close(); } catch (e) {}
    this._broadcastLobby();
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
    cf: { cacheEverything: true, cacheTtl: 60 }
  });
  const headers = new Headers(upstream.headers);
  headers.set("Cache-Control", "public, max-age=60");
  headers.set("Access-Control-Allow-Origin", "*");
  headers.delete("Set-Cookie");
  return new Response(upstream.body, { status: upstream.status, headers: headers });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/api/health") {
      return Response.json(
        { ok: true, game: "Lutuputu Gun Game", colo: (request.cf && request.cf.colo) || "EDGE" },
        { headers: { "Access-Control-Allow-Origin": "*" } }
      );
    }
    if (url.pathname.startsWith("/ws/room/")) {
      const code = url.pathname.slice("/ws/room/".length).trim().toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
      if (!code) return new Response("Invalid room code", { status: 400 });
      return env.ROOMS.getByName("room-v3-" + code).fetch(request);
    }
    return serveGame(request, env);
  }
};
