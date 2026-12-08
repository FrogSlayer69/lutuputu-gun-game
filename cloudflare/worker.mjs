import { DurableObject } from "cloudflare:workers";

/**
 * Lutuputu Gun Game — Cloudflare Edge Durable Object Room Server & Static Assets Worker
 * Coordinates Mini Militia style room codes across any IPs worldwide with WebSocket Hibernation,
 * separate username & suit-color disambiguation, live Map Voting, and sub-millisecond combat relay.
 */
export class GameRoom extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    ctx.blockConcurrencyWhile(async () => {
      this.ctx.storage.sql.exec(`
        CREATE TABLE IF NOT EXISTS room_cfg (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          bot_count INTEGER NOT NULL DEFAULT 1,
          bot_diff TEXT NOT NULL DEFAULT 'easy',
          map_count INTEGER NOT NULL DEFAULT 5
        );
        INSERT OR IGNORE INTO room_cfg (id, bot_count, bot_diff, map_count) VALUES (1, 1, 'easy', 5);
      `);
    });
  }

  _getCfg() {
    const rows = this.ctx.storage.sql.exec("SELECT bot_count, bot_diff, map_count FROM room_cfg WHERE id = 1").toArray();
    return rows[0] || { bot_count: 1, bot_diff: "easy", map_count: 5 };
  }

  _saveCfg(botCount, botDiff, mapCount) {
    this.ctx.storage.sql.exec(
      "UPDATE room_cfg SET bot_count = ?, bot_diff = ?, map_count = ? WHERE id = 1",
      botCount,
      botDiff,
      mapCount
    );
  }

  async fetch(request) {
    const upgradeHeader = request.headers.get("Upgrade");
    if (!upgradeHeader || upgradeHeader.toLowerCase() !== "websocket") {
      return Response.json({ ok: true, connections: this.ctx.getWebSockets().length });
    }
    const pair = new WebSocketPair();
    const [client, server] = Object.values(pair);
    const ip = request.headers.get("CF-Connecting-IP") || "";
    const colo = (request.cf && request.cf.colo) ? String(request.cf.colo) : "EDGE";
    // Store minimal initial attachment; populated on join_req
    server.serializeAttachment({ uid: "", slot: -1, name: "", color_idx: 0, vote: 0, ip_hash: ip.slice(-4), colo });
    this.ctx.acceptWebSocket(server);
    return new Response(null, { status: 101, webSocket: client });
  }

  _activePlayers() {
    const sockets = this.ctx.getWebSockets();
    const list = [];
    for (const ws of sockets) {
      const att = ws.deserializeAttachment();
      if (att && att.slot >= 0 && att.uid) {
        list.push({ ws, att });
      }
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
    for (const { att } of active) {
      const v = Math.max(0, Math.min(15, Number(att.vote) || 0));
      votes[String(v)] = (votes[String(v)] || 0) + 1;
      players[String(att.slot)] = {
        uid: att.uid,
        name: att.name,
        color_idx: att.color_idx,
        vote: v,
        colo: att.colo || "EDGE",
      };
    }

    // Determine winning voted map (ties broken by host's vote)
    let winningMap = Number(active[0].att.vote) || 0;
    let bestCount = votes[String(winningMap)] || 0;
    for (const [mStr, cnt] of Object.entries(votes)) {
      if (cnt > bestCount) {
        bestCount = cnt;
        winningMap = Number(mStr);
      }
    }

    const msg = JSON.stringify({
      t: "lobby_state",
      host_slot: hostSlot,
      map_idx: winningMap,
      votes,
      bot_count: cfg.bot_count,
      bot_diff: cfg.bot_diff,
      players,
    });

    for (const ws of this.ctx.getWebSockets()) {
      try { ws.send(msg); } catch (_) {}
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

    // Fast RTT ping reply directly from Edge DO
    if (pt === "ping") {
      try {
        ws.send(JSON.stringify({ t: "pong", target: pkt.uid, ts: pkt.ts }));
      } catch (_) {}
      return;
    }

    const att = ws.deserializeAttachment() || { uid: "", slot: -1, name: "AGENT", color_idx: 0, vote: 0 };

    if (pt === "join_req") {
      const uid = String(pkt.uid || ("u_" + crypto.randomUUID().slice(0, 6)));
      let rawName = String(pkt.name || "AGENT").trim().toUpperCase().slice(0, 9) || "AGENT";
      let reqColor = Math.abs(Number(pkt.color_idx) || 0) % 4;
      const reqMap = Math.max(0, Number(pkt.map_idx) || 0);

      const others = this._activePlayers().filter((x) => x.ws !== ws && x.att.uid !== uid);

      // Assign lowest available slot 0..3
      let slot = att.slot;
      const takenSlots = new Set(others.map((x) => x.att.slot));
      if (slot < 0 || takenSlots.has(slot)) {
        slot = -1;
        for (let s = 0; s < 4; s++) {
          if (!takenSlots.has(s)) { slot = s; break; }
        }
      }
      if (slot < 0) {
        try { ws.send(JSON.stringify({ t: "room_full" })); } catch (_) {}
        return;
      }

      // Disambiguate username if another player from another IP/tab has the exact same name!
      const takenNames = new Set(others.map((x) => x.att.name));
      let finalName = rawName;
      if (takenNames.has(finalName)) {
        let suffix = 2;
        while (takenNames.has(`${rawName.slice(0, 7)}-${suffix}`)) suffix++;
        finalName = `${rawName.slice(0, 7)}-${suffix}`;
      }

      // Disambiguate suit color if taken so players easily distinguish each other visually!
      const takenColors = new Set(others.map((x) => x.att.color_idx));
      if (takenColors.has(reqColor)) {
        for (let c = 0; c < 4; c++) {
          if (!takenColors.has(c)) { reqColor = c; break; }
        }
      }

      const newAtt = {
        ...att,
        uid,
        slot,
        name: finalName,
        color_idx: reqColor,
        vote: att.slot >= 0 ? att.vote : reqMap,
      };
      ws.serializeAttachment(newAtt);

      if (pkt.is_creator && others.length === 0) {
        this._saveCfg(
          Math.max(0, Math.min(3, Number(pkt.bot_count ?? 1))),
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

    // Relay all gameplay & start_match packets to every other connected player in <1ms!
    const wire = typeof message === "string" ? message : new TextDecoder().decode(message);
    for (const peer of this.ctx.getWebSockets()) {
      if (peer !== ws) {
        try { peer.send(wire); } catch (_) {}
      }
    }
  }

  async webSocketClose(ws, code, reason) {
    try {
      if (code >= 1000 && code < 5000 && ![1004, 1005, 1006, 1015].includes(code)) {
        ws.close(code, reason);
      } else {
        ws.close();
      }
    } catch (_) {}
    this._broadcastLobby();
  }

  async webSocketError(ws) {
    try { ws.close(); } catch (_) {}
    this._broadcastLobby();
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    // Health & Edge Region endpoint
    if (url.pathname === "/api/health") {
      return Response.json({
        ok: true,
        game: "Lutuputu Gun Game",
        colo: (request.cf && request.cf.colo) || "EDGE",
      }, {
        headers: { "Access-Control-Allow-Origin": "*" }
      });
    }

    // WebSocket Multiplayer Room Routing (/ws/room/<ROOM_CODE>)
    if (url.pathname.startsWith("/ws/room/")) {
      const rawCode = url.pathname.slice("/ws/room/".length).trim().toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
      if (!rawCode) {
        return new Response("Invalid room code", { status: 400 });
      }
      const stub = env.ROOMS.getByName("room-v3-" + rawCode);
      return stub.fetch(request);
    }

    return env.ASSETS.fetch(request);
  }
};
