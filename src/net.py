"""Mini Militia Global Room-Code Network Engine:
- Connects across ANY different IPs/networks worldwide via our Cloudflare Edge Durable Object WebSocket Server
  (`wss://lutuputu-gun-game.frogslayer69.workers.dev/ws/room/<CODE>`), with automatic local BroadcastChannel fallback & Desktop UDP!
- Supports separate disambiguated usernames, live Multi-Player Map Voting, Bot Difficulty sync, 30Hz combat sync, & live RTT Ping!
"""
import json
import random
import time
from src.config import IS_WEB

EDGE_WS_BASE = "wss://lutuputu-gun-game.frogslayer69.workers.dev/ws/room/"

JS_EDGE_NET_BRIDGE = r"""
(function() {
    if (window.LutuNet && window.LutuNet.v === 3) return;
    window.LutuNet = {
        v: 3,
        ws: null,
        bc: null,
        wsOpen: false,
        roomCode: "",
        status: "idle",
        inbox: [],
        seenSeq: {},
        myId: "p_" + Math.random().toString(36).slice(2, 9),
        seq: 1,
        pendingQueue: [],

        reset: function() {
            try { if (this.ws) { this.ws.onclose = null; this.ws.close(); } } catch(e) {}
            try { if (this.bc) this.bc.close(); } catch(e) {}
            this.ws = null;
            this.bc = null;
            this.wsOpen = false;
            this.roomCode = "";
            this.status = "idle";
            this.inbox = [];
            this.seenSeq = {};
            this.pendingQueue = [];
        },

        _pushMsg: function(pkt) {
            if (!pkt || pkt._sender === this.myId) return;
            if (pkt._seq && pkt._sender) {
                var key = pkt._sender + ":" + pkt._seq;
                if (this.seenSeq[key]) return;
                this.seenSeq[key] = true;
            }
            this.inbox.push(pkt);
            if (this.inbox.length > 260) this.inbox.shift();
        },

        connectRoom: function(wsUrl, code) {
            this.reset();
            this.roomCode = code;
            this.status = "connecting";
            var self = this;

            // Local BroadcastChannel fallback ONLY used when offline / before Edge WS opens
            try {
                this.bc = new BroadcastChannel("lutuputu_room_v3_" + code);
                this.bc.onmessage = function(ev) {
                    if (self.wsOpen) return;
                    try {
                        var pkt = (typeof ev.data === "string") ? JSON.parse(ev.data) : ev.data;
                        self._pushMsg(pkt);
                    } catch(e) {}
                };
            } catch(e) {}

            try {
                var sock = new WebSocket(wsUrl);
                this.ws = sock;
                sock.onopen = function() {
                    self.wsOpen = true;
                    self.status = "edge_connected";
                    while (self.pendingQueue.length > 0) {
                        var msg = self.pendingQueue.shift();
                        try { sock.send(msg); } catch(e) {}
                    }
                };
                sock.onmessage = function(ev) {
                    try {
                        var pkt = JSON.parse(ev.data);
                        self._pushMsg(pkt);
                    } catch(e) {}
                };
                sock.onclose = function() {
                    self.wsOpen = false;
                    if (self.roomCode === code) {
                        self.status = "local_fallback";
                    }
                };
                sock.onerror = function() {
                    self.wsOpen = false;
                };
            } catch(e) {
                this.status = "local_fallback";
            }
        },

        send: function(jsonStr) {
            try {
                var pkt = JSON.parse(jsonStr);
                pkt._sender = this.myId;
                pkt._seq = this.seq++;
                var wire = JSON.stringify(pkt);
                if (this.wsOpen && this.ws && this.ws.readyState === 1) {
                    this.ws.send(wire);
                } else {
                    if (this.ws && this.ws.readyState === 0 && this.pendingQueue.length < 16) {
                        this.pendingQueue.push(wire);
                    }
                    if (this.bc) {
                        try { this.bc.postMessage(wire); } catch(e) {}
                    }
                }
            } catch(e) {}
        },

        isEdgeOpen: function() {
            return this.wsOpen ? 1 : 0;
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
    """Global Edge WebSocket + Local Fallback Room Manager with Map Voting, Distinct Usernames, & 30Hz Sync."""

    def __init__(self):
        self.active = False
        self.is_host = False
        self.room_code = ""
        self.my_slot = 0
        self.my_uid = f"u_{random.randint(100000, 999999)}"
        self.my_name = "AGENT"
        self.my_vote = 0
        self.status_text = "OFFLINE"
        self.ping_ms = 0
        self._ping_timer = 0.0

        # Lobby & Voting state
        self.host_slot = 0
        self.map_idx = 0
        self.votes = {}  # str(map_idx) -> count
        self.bot_count = 1
        self.bot_diff = "easy"
        self.players = {}  # slot_id -> {"uid", "name", "color_idx", "vote", "colo"}
        self.match_started = False
        self.start_payload = None

        self.remote_targets = {}
        self.sock = None
        self.host_port = 0
        self.peer_addrs = set()
        self.sync_accum = 0.0
        self.hello_accum = 0.0

        if IS_WEB:
            try:
                import platform
                platform.window.eval(JS_EDGE_NET_BRIDGE)
            except Exception:
                pass

    def _edge_connected(self):
        if not IS_WEB:
            return False
        try:
            import platform
            return bool(platform.window.LutuNet.isEdgeOpen())
        except Exception:
            return False

    def close(self):
        self.active = False
        self.is_host = False
        self.room_code = ""
        self.match_started = False
        self.start_payload = None
        self.ping_ms = 0
        self.players.clear()
        self.votes.clear()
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

    def create_room(self, nickname, color_idx, map_idx=0, bot_count=1, bot_diff="easy"):
        self.close()
        self.room_code = generate_room_code()
        self.is_host = True
        self.host_slot = 0
        self.active = True
        self.my_slot = 0
        self.my_name = (nickname.strip().upper()[:9] or "AGENT")
        self.my_vote = map_idx
        self.map_idx = map_idx
        self.bot_count = bot_count
        self.bot_diff = bot_diff
        self.players = {
            0: {"uid": self.my_uid, "name": self.my_name, "color_idx": color_idx, "vote": map_idx, "colo": "HOST"}
        }
        self.votes = {str(map_idx): 1}
        self.status_text = f"CONNECTING ROOM {self.room_code} TO GLOBAL EDGE..."

        if IS_WEB:
            try:
                import platform
                platform.window.LutuNet.connectRoom(EDGE_WS_BASE + self.room_code, self.room_code)
            except Exception:
                pass
            self.send_packet({
                "t": "join_req",
                "uid": self.my_uid,
                "name": self.my_name,
                "color_idx": color_idx,
                "map_idx": map_idx,
                "is_creator": True,
                "bot_count": bot_count,
                "bot_diff": bot_diff,
            })
        else:
            import socket
            self.host_port = _port_for_code(self.room_code)
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("0.0.0.0", self.host_port))
                s.setblocking(False)
                self.sock = s
                self.status_text = f"HOSTING LAN ROOM {self.room_code}"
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
        self.my_name = (nickname.strip().upper()[:9] or "AGENT")
        self.my_vote = 0
        self.my_join_info = {"uid": self.my_uid, "name": self.my_name, "color_idx": color_idx, "map_idx": 0}
        self.status_text = f"JOINING ROOM {self.room_code}..."

        if IS_WEB:
            try:
                import platform
                platform.window.LutuNet.connectRoom(EDGE_WS_BASE + self.room_code, self.room_code)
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
        self.send_packet({"t": "join_req", **self.my_join_info})
        return True

    def vote_for_map(self, map_idx):
        self.my_vote = int(map_idx)
        if self.my_slot in self.players:
            self.players[self.my_slot]["vote"] = self.my_vote
        if self._edge_connected():
            self.send_packet({"t": "vote_map", "uid": self.my_uid, "map_idx": self.my_vote})
        elif self.is_host:
            self._recompute_local_votes()
        else:
            self.send_packet({"t": "vote_map", "uid": self.my_uid, "map_idx": self.my_vote})

    def update_room_config(self, bot_count=None, bot_diff=None):
        if not self.is_host:
            return
        if bot_count is not None:
            self.bot_count = int(bot_count)
        if bot_diff is not None:
            self.bot_diff = bot_diff
        if self._edge_connected():
            self.send_packet({"t": "room_cfg", "bot_count": self.bot_count, "bot_diff": self.bot_diff})

    def return_to_lobby(self):
        self.match_started = False
        self.start_payload = None
        self.remote_targets.clear()
        if self._edge_connected():
            self.send_packet({"t": "req_lobby"})

    def _recompute_local_votes(self):
        votes = {}
        for s, p in self.players.items():
            v = int(p.get("vote", 0))
            votes[str(v)] = votes.get(str(v), 0) + 1
        self.votes = votes
        best_map = int(self.players.get(0, {}).get("vote", self.map_idx))
        best_cnt = votes.get(str(best_map), 0)
        for m_str, cnt in votes.items():
            if cnt > best_cnt:
                best_cnt = cnt
                best_map = int(m_str)
        self.map_idx = best_map

    def send_packet(self, pkt):
        if not self.active:
            return
        pkt["code"] = self.room_code
        raw = json.dumps(pkt, separators=(",", ":"))
        if IS_WEB:
            try:
                import platform
                platform.window.LutuNet.send(raw)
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
            self.send_packet({"t": "ping", "uid": self.my_uid, "ts": round(time.perf_counter() * 1000.0, 1)})

    def _handle_ping_pkt(self, pkt):
        pt = pkt.get("t")
        if pt == "ping" and pkt.get("uid") != self.my_uid:
            if not self._edge_connected():
                self.send_packet({"t": "pong", "target": pkt.get("uid"), "ts": pkt.get("ts", 0)})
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
        edge_ok = self._edge_connected()

        # When running locally (Desktop UDP or offline BroadcastChannel without Edge DO), host broadcasts lobby_state
        self.hello_accum += dt
        if not edge_ok:
            if self.is_host and self.hello_accum >= 0.45:
                self.hello_accum = 0.0
                self._recompute_local_votes()
                self.send_packet({
                    "t": "lobby_state",
                    "host_slot": 0,
                    "map_idx": self.map_idx,
                    "votes": self.votes,
                    "bot_count": self.bot_count,
                    "bot_diff": self.bot_diff,
                    "players": {str(k): v for k, v in self.players.items()},
                })
            elif not self.is_host and self.my_slot < 0 and self.hello_accum >= 0.60:
                self.hello_accum = 0.0
                self.send_packet({"t": "join_req", **self.my_join_info})
        elif self.my_slot < 0 and self.hello_accum >= 0.80:
            self.hello_accum = 0.0
            self.send_packet({"t": "join_req", **getattr(self, "my_join_info", {"uid": self.my_uid, "name": self.my_name, "color_idx": 0})})

        for pkt in self._poll_raw():
            if self._handle_ping_pkt(pkt):
                continue
            pt = pkt.get("t")

            if pt == "lobby_state":
                # Authoritative lobby state (from Cloudflare Edge Durable Object OR Local Host!)
                self.host_slot = int(pkt.get("host_slot", 0))
                self.map_idx = int(pkt.get("map_idx", 0))
                self.votes = dict(pkt.get("votes", {}))
                self.bot_count = int(pkt.get("bot_count", self.bot_count))
                self.bot_diff = pkt.get("bot_diff", self.bot_diff)
                new_players = {}
                for sk, info in pkt.get("players", {}).items():
                    slot = int(sk)
                    new_players[slot] = info
                    if info.get("uid") == self.my_uid:
                        self.my_slot = slot
                        self.my_name = info.get("name", self.my_name)
                        self.my_vote = int(info.get("vote", self.my_vote))
                self.players = new_players
                self.is_host = (self.my_slot == self.host_slot)
                mode_tag = "GLOBAL EDGE" if edge_ok else "LAN/LOCAL"
                ping_tag = f" | {self.ping_ms}ms" if self.ping_ms > 0 else ""
                if self.my_slot >= 0:
                    self.status_text = f"{mode_tag} ROOM {self.room_code} | SLOT P{self.my_slot + 1} ({self.my_name}){ping_tag}"

            elif not edge_ok and self.is_host and pt == "join_req":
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
                    raw_name = str(pkt.get("name", f"P{existing_slot + 1}")).strip().upper()[:9] or "AGENT"
                    taken_names = {info["name"] for s, info in self.players.items() if s != existing_slot}
                    final_name = raw_name
                    if final_name in taken_names:
                        final_name = f"{raw_name[:7]}-{existing_slot + 1}"
                    taken_cols = {info["color_idx"] for s, info in self.players.items() if s != existing_slot}
                    c_idx = int(pkt.get("color_idx", existing_slot)) % 4
                    if c_idx in taken_cols:
                        for c in range(4):
                            if c not in taken_cols:
                                c_idx = c
                                break
                    self.players[existing_slot] = {
                        "uid": uid,
                        "name": final_name,
                        "color_idx": c_idx,
                        "vote": int(pkt.get("map_idx", 0)),
                        "colo": "LAN",
                    }
                    self._recompute_local_votes()
                    self.hello_accum = 1.0

            elif not edge_ok and self.is_host and pt == "vote_map":
                uid = pkt.get("uid")
                for s, info in self.players.items():
                    if info.get("uid") == uid:
                        info["vote"] = int(pkt.get("map_idx", 0))
                        self._recompute_local_votes()
                        self.hello_accum = 1.0
                        break

            elif pt == "start_match":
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
        taken_cols = {p["color_idx"] for p in self.players.values()}
        added_bots = 0
        for candidate in range(4):
            if added_bots >= self.bot_count:
                break
            if candidate not in self.players:
                bcol = candidate % 4
                for c in range(4):
                    if c not in taken_cols:
                        bcol = c
                        taken_cols.add(c)
                        break
                roster.append({
                    "slot": candidate,
                    "name": f"BOT-{bot_names[candidate % 4][:4]}",
                    "color_idx": bcol,
                    "is_bot": True,
                })
                added_bots += 1

        payload = {
            "t": "start_match",
            "map_idx": self.map_idx,
            "bot_diff": self.bot_diff,
            "roster": roster,
        }
        for _ in range(2):
            self.send_packet(payload)
        self.start_payload = payload
        self.match_started = True
        return payload

    def sync_world(self, dt, world):
        if not self.active or world is None:
            return
        self._tick_ping(dt)

        while world.net_events_out:
            self.send_packet(world.net_events_out.pop(0))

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
                    "gr": int(ag.on_ground),
                    "ri": int(ag.run_intent),
                    "w": ag.current_weapon,
                    "cm": round(ag.camo_timer, 1),
                    "kl": ag.kills,
                    "dt": ag.deaths,
                    "sc": ag.score,
                })
            if states:
                self.send_packet({"t": "st", "tm": round(world.match_timer, 1) if self.is_host else -1, "agents": states})

        for pkt in self._poll_raw():
            if self._handle_ping_pkt(pkt):
                continue
            pt = pkt.get("t")
            if pt == "st":
                if not self.is_host and pkt.get("tm", -1) >= 0:
                    world.match_timer = float(pkt["tm"])
                for st in pkt.get("agents", []):
                    slot = int(st["s"])
                    if slot == world.local_slot:
                        continue
                    ag = world.agents.get(slot)
                    if ag is None or (self.is_host and ag.is_bot):
                        continue
                    new_room = int(st["r"])
                    tx, ty = float(st["x"]), float(st["y"])
                    if ag.room_id != new_room or abs(tx - ag.x) > 64.0 or abs(ty - ag.y) > 64.0:
                        ag.x, ag.y = tx, ty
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
                    ag.on_ground = bool(st.get("gr", abs(ag.vy) < 25.0))
                    ag.run_intent = bool(st.get("ri", abs(ag.vx) > 8.0))
                    ag.current_weapon = st["w"]
                    ag.power_timers["stealth_camo"] = float(st.get("cm", 0.0))
                    ag.kills = max(ag.kills, int(st.get("kl", ag.kills)))
                    ag.deaths = max(ag.deaths, int(st.get("dt", ag.deaths)))
                    ag.score = max(ag.score, int(st.get("sc", ag.score)))
            elif pt == "shot":
                slot = int(pkt["slot"])
                if slot != world.local_slot:
                    world.spawn_projectile(
                        owner_id=slot, team=f"agent_{slot}", room_id=int(pkt["room"]),
                        x=float(pkt["x"]), y=float(pkt["y"]), vx=float(pkt["vx"]), vy=float(pkt["vy"]),
                        damage=int(pkt["dmg"]), kind=pkt["kind"], color=tuple(pkt["col"]), bounces=int(pkt.get("b", 0)),
                    )
            elif pt == "rail":
                slot = int(pkt["slot"])
                if slot != world.local_slot and slot in world.agents:
                    world.fire_railgun(world.agents[slot], float(pkt["mx"]), float(pkt["my"]), float(pkt["ang"]), int(pkt["dmg"]))
            elif pt == "door":
                slot = int(pkt["slot"])
                if slot != world.local_slot and slot in world.agents:
                    ag = world.agents[slot]
                    old_room = world.rooms.get(ag.room_id)
                    if old_room:
                        for d in old_room.doors:
                            old_room.door_flash[d["id"]] = 0.4
                    ag.room_id = int(pkt["room"])
                    ag.x, ag.y = float(pkt["x"]), float(pkt["y"])
                    self.remote_targets[slot] = (ag.x, ag.y)
                    new_room = world.rooms.get(ag.room_id)
                    if new_room:
                        for d in new_room.doors:
                            new_room.door_flash[d["id"]] = 0.4
                        world.add_killfeed(f"{ag.name} -> {new_room.name}")
                    if world.local_agent and world.local_agent.room_id == ag.room_id:
                        world.audio.play("door", 0.7)
            elif pt == "ko":
                victim_slot = int(pkt.get("victim", -1))
                killer_slot = int(pkt.get("killer", -1))
                victim = world.get_agent(victim_slot)
                killer = world.get_agent(killer_slot)
                if killer and killer_slot == world.local_slot and victim_slot != killer_slot:
                    killer.kills += 1
                    killer.streak += 1
                    bonus = 100 + (50 if killer.streak >= 2 else 0)
                    killer.score += bonus
                    if killer.has_power("vampire"):
                        killer.heal_half_hearts(2, world.vfx, world.audio)
                    vname = victim.name if victim else f"P{victim_slot + 1}"
                    world.add_killfeed(f"{killer.name} KO'd {vname} (+{bonus})")
                elif victim and victim_slot != world.local_slot:
                    kname = killer.name if killer else ""
                    if kname:
                        world.add_killfeed(f"{kname} KO'd {victim.name}")
                    else:
                        world.add_killfeed(f"{victim.name} DOWN ({pkt.get('lives', 0)} LIVES)")

        blend = min(1.0, 20.0 * dt)
        for slot, (tx, ty) in list(self.remote_targets.items()):
            ag = world.agents.get(slot)
            if ag is None or not ag.is_remote or not ag.alive:
                continue
            pred_x = tx + ag.vx * dt * 0.45
            pred_y = ty + ag.vy * dt * 0.45
            ag.x += (pred_x - ag.x) * blend
            ag.y += (pred_y - ag.y) * blend
            self.remote_targets[slot] = (tx + ag.vx * dt, ty + ag.vy * dt)
