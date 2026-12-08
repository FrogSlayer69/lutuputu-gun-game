"""Ultra-low-latency Mini Militia style Room-Code Multiplayer:
Dual WebRTC DataChannels (Unreliable UDP-like fast channel + Reliable event channel) + BroadcastChannel on Web,
and non-blocking UDP on Desktop (lazy-imported so WASM never touches `socket`), plus Dead-Reckoning & RTT Ping!
"""
import json
import random
import time
from src.config import IS_WEB


JS_WEBRTC_BRIDGE = r"""
(function() {
    if (window.LutuNet) return;
    window.LutuNet = {
        peer: null,
        bc: null,
        fastConns: [],
        relConns: [],
        hostFast: null,
        hostRel: null,
        isHost: false,
        roomCode: "",
        status: "idle",
        inbox: [],
        seenSeq: {},
        myId: "p_" + Math.random().toString(36).slice(2, 9),
        seq: 1,

        ensurePeerJS: function(cb) {
            if (window.Peer) { cb(true); return; }
            var s = document.createElement("script");
            s.src = "https://unpkg.com/peerjs@1.5.4/dist/peerjs.min.js";
            s.onload = function() { cb(true); };
            s.onerror = function() { cb(false); };
            document.head.appendChild(s);
        },

        reset: function() {
            try { if (this.bc) this.bc.close(); } catch(e) {}
            try { if (this.peer) this.peer.destroy(); } catch(e) {}
            this.bc = null;
            this.peer = null;
            this.fastConns = [];
            this.relConns = [];
            this.hostFast = null;
            this.hostRel = null;
            this.isHost = false;
            this.roomCode = "";
            this.status = "idle";
            this.inbox = [];
            this.seenSeq = {};
        },

        _pushMsg: function(pkt) {
            if (!pkt || pkt._sender === this.myId) return;
            if (pkt._seq) {
                var key = pkt._sender + ":" + pkt._seq;
                if (this.seenSeq[key]) return;
                this.seenSeq[key] = true;
            }
            this.inbox.push(pkt);
            if (this.inbox.length > 220) this.inbox.shift();
        },

        _openBC: function(code) {
            var self = this;
            try {
                this.bc = new BroadcastChannel("lutuputu_room_v2_" + code);
                this.bc.onmessage = function(ev) {
                    try {
                        var pkt = (typeof ev.data === "string") ? JSON.parse(ev.data) : ev.data;
                        self._pushMsg(pkt);
                    } catch(e) {}
                };
            } catch(e) {}
        },

        hostRoom: function(code) {
            this.reset();
            this.isHost = true;
            this.roomCode = code;
            this.status = "hosting";
            this._openBC(code);
            var self = this;
            this.ensurePeerJS(function(ok) {
                if (!ok || self.roomCode !== code) return;
                try {
                    var peerId = "lutuputu-gun-v2-" + code;
                    self.peer = new Peer(peerId, {
                        config: {
                            iceServers: [
                                { urls: "stun:stun.l.google.com:19302" },
                                { urls: "stun:stun.cloudflare.com:3478" }
                            ]
                        }
                    });
                    self.peer.on("open", function() { self.status = "ready"; });
                    self.peer.on("connection", function(conn) {
                        var isFast = (conn.metadata && conn.metadata.ch === "fast");
                        var pool = isFast ? self.fastConns : self.relConns;
                        pool.push(conn);
                        conn.on("data", function(raw) {
                            try {
                                var pkt = (typeof raw === "string") ? JSON.parse(raw) : raw;
                                self._pushMsg(pkt);
                                for (var i = 0; i < pool.length; i++) {
                                    if (pool[i] !== conn && pool[i].open) {
                                        pool[i].send(raw);
                                    }
                                }
                            } catch(e) {}
                        });
                    });
                    self.peer.on("error", function() {
                        self.status = "ready_local";
                    });
                } catch(e) {}
            });
        },

        joinRoom: function(code) {
            this.reset();
            this.isHost = false;
            this.roomCode = code;
            this.status = "connecting";
            this._openBC(code);
            var self = this;
            this.ensurePeerJS(function(ok) {
                if (!ok || self.roomCode !== code) {
                    self.status = "ready_local";
                    return;
                }
                try {
                    self.peer = new Peer({
                        config: {
                            iceServers: [
                                { urls: "stun:stun.l.google.com:19302" },
                                { urls: "stun:stun.cloudflare.com:3478" }
                            ]
                        }
                    });
                    self.peer.on("open", function() {
                        var target = "lutuputu-gun-v2-" + code;
                        // 1. Reliable channel for discrete events & lobby
                        var rel = self.peer.connect(target, { reliable: true, serialization: "json", metadata: { ch: "rel" } });
                        // 2. Unreliable UDP-like zero-HOL-blocking channel for 30Hz physics snapshots!
                        var fast = self.peer.connect(target, { reliable: false, serialization: "json", metadata: { ch: "fast" } });
                        self.hostRel = rel;
                        self.hostFast = fast;
                        rel.on("open", function() { self.status = "connected"; });
                        var onData = function(raw) {
                            try {
                                var pkt = (typeof raw === "string") ? JSON.parse(raw) : raw;
                                self._pushMsg(pkt);
                            } catch(e) {}
                        };
                        rel.on("data", onData);
                        fast.on("data", onData);
                    });
                    self.peer.on("error", function() { self.status = "ready_local"; });
                } catch(e) {}
            });
        },

        send: function(jsonStr, fastMode) {
            try {
                var pkt = JSON.parse(jsonStr);
                pkt._sender = this.myId;
                pkt._seq = this.seq++;
                var wire = JSON.stringify(pkt);
                if (this.bc) {
                    try { this.bc.postMessage(wire); } catch(e) {}
                }
                if (this.isHost) {
                    var pool = (fastMode && this.fastConns.length > 0) ? this.fastConns : this.relConns;
                    var sentAny = false;
                    for (var i = 0; i < pool.length; i++) {
                        if (pool[i] && pool[i].open) {
                            pool[i].send(wire);
                            sentAny = true;
                        }
                    }
                    if (!sentAny && pool !== this.relConns) {
                        for (var j = 0; j < this.relConns.length; j++) {
                            if (this.relConns[j] && this.relConns[j].open) this.relConns[j].send(wire);
                        }
                    }
                } else {
                    if (fastMode && this.hostFast && this.hostFast.open) {
                        this.hostFast.send(wire);
                    } else if (this.hostRel && this.hostRel.open) {
                        this.hostRel.send(wire);
                    }
                }
            } catch(e) {}
        },

        poll: function() {
            if (this.inbox.length === 0) return "[]";
            var out = JSON.stringify(this.inbox);
            this.inbox = [];
            return out;
        }
    };
})();
"""


def generate_room_code():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(random.choice(alphabet) for _ in range(5))


def _port_for_code(code):
    h = 0
    for ch in code.upper():
        h = (h * 33 + ord(ch)) & 0xFFFF
    return 39100 + (h % 4000)


class RoomNetworkManager:
    """Unified Room-Code Multiplayer with 30Hz UDP/WebRTC fast channel, Dead-Reckoning, and RTT Ping."""

    def __init__(self):
        self.active = False
        self.is_host = False
        self.room_code = ""
        self.my_slot = 0
        self.my_uid = f"u_{random.randint(10000, 99999)}"
        self.status_text = "OFFLINE"
        self.ping_ms = 0
        self._ping_timer = 0.0

        # Lobby state
        self.map_idx = 0
        self.bot_count = 1
        self.players = {}
        self.match_started = False
        self.start_payload = None

        # Remote interpolation targets: slot -> (tx, ty)
        self.remote_targets = {}

        # Desktop UDP state
        self.sock = None
        self.host_port = 0
        self.peer_addrs = set()
        self.sync_accum = 0.0
        self.hello_accum = 0.0

        if IS_WEB:
            try:
                import platform
                platform.window.eval(JS_WEBRTC_BRIDGE)
            except Exception:
                pass

    def close(self):
        self.active = False
        self.is_host = False
        self.room_code = ""
        self.match_started = False
        self.start_payload = None
        self.ping_ms = 0
        self.players.clear()
        self.peer_addrs.clear()
        self.remote_targets.clear()
        if IS_WEB:
            try:
                import platform
                platform.window.LutuNet.reset()
            except Exception:
                pass
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None

    def create_room(self, nickname, color_idx, map_idx=0, bot_count=1):
        self.close()
        self.room_code = generate_room_code()
        self.is_host = True
        self.active = True
        self.my_slot = 0
        self.map_idx = map_idx
        self.bot_count = bot_count
        self.players = {
            0: {"uid": self.my_uid, "name": nickname, "color_idx": color_idx, "last_seen": time.monotonic()}
        }
        self.status_text = f"HOSTING ROOM {self.room_code} (P2P READY)"

        if IS_WEB:
            try:
                import platform
                platform.window.LutuNet.hostRoom(self.room_code)
            except Exception:
                pass
        else:
            import socket
            self.host_port = _port_for_code(self.room_code)
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("0.0.0.0", self.host_port))
                s.setblocking(False)
                self.sock = s
            except Exception as exc:
                self.status_text = f"PORT BUSY ({exc})"
        return self.room_code

    def join_room(self, code, nickname, color_idx):
        self.close()
        self.room_code = code.strip().upper()[:6]
        if not self.room_code:
            return False
        self.is_host = False
        self.active = True
        self.my_slot = -1
        self.my_join_info = {"uid": self.my_uid, "name": nickname, "color_idx": color_idx}
        self.status_text = f"CONNECTING TO {self.room_code}..."

        if IS_WEB:
            try:
                import platform
                platform.window.LutuNet.joinRoom(self.room_code)
            except Exception:
                pass
        else:
            import socket
            self.host_port = _port_for_code(self.room_code)
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.bind(("0.0.0.0", 0))
                s.setblocking(False)
                self.sock = s
            except Exception:
                pass
        self.send_packet({"t": "join_req", "uid": self.my_uid, "name": nickname, "color_idx": color_idx}, fast=False)
        return True

    def send_packet(self, pkt, fast=False):
        if not self.active:
            return
        pkt["code"] = self.room_code
        raw = json.dumps(pkt, separators=(",", ":"))
        if IS_WEB:
            try:
                import platform
                platform.window.LutuNet.send(raw, bool(fast))
            except Exception:
                pass
        elif self.sock:
            data = raw.encode("utf-8")
            if self.is_host:
                for addr in list(self.peer_addrs):
                    try:
                        self.sock.sendto(data, addr)
                    except Exception:
                        pass
            else:
                for target_ip in ("127.0.0.1", "255.255.255.255"):
                    try:
                        self.sock.sendto(data, (target_ip, self.host_port))
                    except Exception:
                        pass

    def _poll_raw(self):
        packets = []
        if not self.active:
            return packets
        if IS_WEB:
            try:
                import platform
                raw_list = platform.window.LutuNet.poll()
                if raw_list and raw_list != "[]":
                    packets.extend(json.loads(raw_list))
            except Exception:
                pass
        elif self.sock:
            for _ in range(64):
                try:
                    data, addr = self.sock.recvfrom(8192)
                except (BlockingIOError, OSError):
                    break
                try:
                    pkt = json.loads(data.decode("utf-8"))
                    if pkt.get("code") != self.room_code:
                        continue
                    if self.is_host:
                        self.peer_addrs.add(addr)
                        for oaddr in list(self.peer_addrs):
                            if oaddr != addr:
                                try:
                                    self.sock.sendto(data, oaddr)
                                except Exception:
                                    pass
                    packets.append(pkt)
                except Exception:
                    pass
        return packets

    def _tick_ping(self, dt):
        self._ping_timer += dt
        if self._ping_timer >= 1.2:
            self._ping_timer = 0.0
            self.send_packet({"t": "ping", "uid": self.my_uid, "ts": round(time.perf_counter() * 1000.0, 1)}, fast=True)

    def _handle_ping_pkt(self, pkt):
        pt = pkt.get("t")
        if pt == "ping" and pkt.get("uid") != self.my_uid:
            self.send_packet({"t": "pong", "target": pkt.get("uid"), "ts": pkt.get("ts", 0)}, fast=True)
            return True
        if pt == "pong" and pkt.get("target") == self.my_uid:
            rtt = max(1, int(time.perf_counter() * 1000.0 - float(pkt.get("ts", 0))))
            self.ping_ms = rtt if self.ping_ms == 0 else int(self.ping_ms * 0.6 + rtt * 0.4)
            return True
        return False

    def update_lobby(self, dt):
        if not self.active:
            return
        self._tick_ping(dt)
        self.hello_accum += dt
        if self.is_host and self.hello_accum >= 0.40:
            self.hello_accum = 0.0
            self.send_packet({
                "t": "lobby_state",
                "map_idx": self.map_idx,
                "bot_count": self.bot_count,
                "players": {str(k): {"uid": v["uid"], "name": v["name"], "color_idx": v["color_idx"]} for k, v in self.players.items()},
            }, fast=False)
        elif not self.is_host and self.my_slot < 0 and self.hello_accum >= 0.55:
            self.hello_accum = 0.0
            self.send_packet({"t": "join_req", **self.my_join_info}, fast=False)

        for pkt in self._poll_raw():
            if self._handle_ping_pkt(pkt):
                continue
            pt = pkt.get("t")
            if self.is_host and pt == "join_req":
                uid = pkt.get("uid")
                existing_slot = None
                for s, info in self.players.items():
                    if info["uid"] == uid:
                        existing_slot = s
                        break
                if existing_slot is None and len(self.players) < 4:
                    for candidate in range(1, 4):
                        if candidate not in self.players:
                            existing_slot = candidate
                            break
                if existing_slot is not None:
                    self.players[existing_slot] = {
                        "uid": uid,
                        "name": pkt.get("name", f"P{existing_slot + 1}")[:10],
                        "color_idx": int(pkt.get("color_idx", existing_slot)) % 4,
                        "last_seen": time.monotonic(),
                    }
                    self.hello_accum = 1.0
            elif not self.is_host and pt == "lobby_state":
                self.map_idx = int(pkt.get("map_idx", 0))
                self.bot_count = int(pkt.get("bot_count", 0))
                new_players = {}
                for sk, info in pkt.get("players", {}).items():
                    slot = int(sk)
                    new_players[slot] = info
                    if info.get("uid") == self.my_uid:
                        self.my_slot = slot
                        ping_str = f" | {self.ping_ms}ms" if self.ping_ms > 0 else ""
                        self.status_text = f"CONNECTED TO {self.room_code} (P{slot + 1}{ping_str})"
                self.players = new_players
            elif not self.is_host and pt == "start_match":
                self.start_payload = pkt
                self.match_started = True

    def host_launch_match(self):
        if not self.is_host:
            return None
        roster = []
        for s in sorted(self.players.keys()):
            p = self.players[s]
            roster.append({"slot": s, "name": p["name"], "color_idx": p["color_idx"], "is_bot": False})
        bot_names = ["SPECTRE", "COBRA", "FALCON", "VIPER"]
        added_bots = 0
        for candidate in range(4):
            if added_bots >= self.bot_count:
                break
            if candidate not in self.players:
                roster.append({
                    "slot": candidate,
                    "name": f"BOT-{bot_names[candidate % 4]}",
                    "color_idx": candidate % 4,
                    "is_bot": True,
                })
                added_bots += 1
        payload = {
            "t": "start_match",
            "map_idx": self.map_idx,
            "roster": roster,
        }
        for _ in range(3):
            self.send_packet(payload, fast=False)
        self.start_payload = payload
        self.match_started = True
        return payload

    def sync_world(self, dt, world):
        """30Hz unreliable UDP/WebRTC snapshots + instant reliable events + smooth dead-reckoning."""
        if not self.active or world is None:
            return

        self._tick_ping(dt)

        # 1. Flush immediate discrete events on Reliable channel
        while world.net_events_out:
            ev = world.net_events_out.pop(0)
            self.send_packet(ev, fast=False)

        # 2. Broadcast 30Hz (every 33ms) compact snapshots on Fast Unreliable channel
        self.sync_accum += dt
        if self.sync_accum >= 0.033:
            self.sync_accum = 0.0
            controlled = [
                ag for ag in world.agents.values()
                if ag.slot_id == world.local_slot or (self.is_host and ag.is_bot)
            ]
            states = []
            for ag in controlled:
                states.append({
                    "s": ag.slot_id,
                    "r": ag.room_id,
                    "x": round(ag.x, 1),
                    "y": round(ag.y, 1),
                    "vx": round(ag.vx, 1),
                    "vy": round(ag.vy, 1),
                    "a": round(ag.aim_angle, 2),
                    "f": ag.facing,
                    "hp": ag.hp,
                    "lv": ag.lives,
                    "al": int(ag.alive),
                    "cr": int(ag.crawling),
                    "sh": int(ag.shield_up),
                    "sd": round(ag.shield_durability, 1),
                    "jp": int(ag.jetpack_active),
                    "w": ag.current_weapon,
                    "cm": round(ag.camo_timer, 1),
                    "kl": ag.kills,
                })
            if states:
                self.send_packet({"t": "st", "agents": states}, fast=True)

        # 3. Receive incoming packets
        for pkt in self._poll_raw():
            if self._handle_ping_pkt(pkt):
                continue
            pt = pkt.get("t")
            if pt == "st":
                for st in pkt.get("agents", []):
                    slot = int(st["s"])
                    if slot == world.local_slot:
                        continue
                    ag = world.agents.get(slot)
                    if ag is None or (self.is_host and ag.is_bot):
                        continue
                    new_room = int(st["r"])
                    tx = float(st["x"])
                    ty = float(st["y"])
                    # Snap immediately on room change or large respawn delta, otherwise dead-reckon smoothly!
                    if ag.room_id != new_room or abs(tx - ag.x) > 64.0 or abs(ty - ag.y) > 64.0:
                        ag.x = tx
                        ag.y = ty
                    self.remote_targets[slot] = (tx, ty)
                    ag.room_id = new_room
                    ag.vx = float(st["vx"])
                    ag.vy = float(st["vy"])
                    ag.aim_angle = float(st["a"])
                    ag.facing = int(st["f"])
                    ag.hp = int(st["hp"])
                    ag.lives = int(st["lv"])
                    ag.alive = bool(st["al"])
                    ag.crawling = bool(st["cr"])
                    ag.shield_up = bool(st["sh"])
                    ag.shield_durability = float(st["sd"])
                    ag.jetpack_active = bool(st["jp"])
                    ag.current_weapon = st["w"]
                    ag.power_timers["stealth_camo"] = float(st.get("cm", 0.0))
                    ag.kills = max(ag.kills, int(st.get("kl", ag.kills)))
            elif pt == "shot":
                slot = int(pkt["slot"])
                if slot != world.local_slot:
                    world.spawn_projectile(
                        owner_id=slot,
                        team=f"agent_{slot}",
                        room_id=int(pkt["room"]),
                        x=float(pkt["x"]),
                        y=float(pkt["y"]),
                        vx=float(pkt["vx"]),
                        vy=float(pkt["vy"]),
                        damage=int(pkt["dmg"]),
                        kind=pkt["kind"],
                        color=tuple(pkt["col"]),
                        bounces=int(pkt.get("b", 0)),
                    )
            elif pt == "rail":
                slot = int(pkt["slot"])
                if slot != world.local_slot and slot in world.agents:
                    world.fire_railgun(
                        world.agents[slot],
                        float(pkt["mx"]),
                        float(pkt["my"]),
                        float(pkt["ang"]),
                        int(pkt["dmg"]),
                    )
            elif pt == "door":
                slot = int(pkt["slot"])
                if slot != world.local_slot and slot in world.agents:
                    ag = world.agents[slot]
                    old_room = world.rooms.get(ag.room_id)
                    if old_room:
                        for d in old_room.doors:
                            old_room.door_flash[d["id"]] = 0.4
                    ag.room_id = int(pkt["room"])
                    ag.x = float(pkt["x"])
                    ag.y = float(pkt["y"])
                    self.remote_targets[slot] = (ag.x, ag.y)
                    new_room = world.rooms.get(ag.room_id)
                    if new_room:
                        for d in new_room.doors:
                            new_room.door_flash[d["id"]] = 0.4
                    if world.local_agent and world.local_agent.room_id == ag.room_id:
                        world.audio.play("door", 0.7)

        # 4. Smooth Dead-Reckoning Extrapolation + Hermite Blending for remote agents every frame!
        blend = min(1.0, 20.0 * dt)
        for slot, (tx, ty) in list(self.remote_targets.items()):
            ag = world.agents.get(slot)
            if ag is None or not ag.is_remote or not ag.alive:
                continue
            # Velocity prediction + smooth positional convergence
            pred_x = tx + ag.vx * dt * 0.5
            pred_y = ty + ag.vy * dt * 0.5
            ag.x += (pred_x - ag.x) * blend
            ag.y += (pred_y - ag.y) * blend
            self.remote_targets[slot] = (tx + ag.vx * dt, ty + ag.vy * dt)
