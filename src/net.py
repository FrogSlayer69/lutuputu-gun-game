"""Mini Militia Global Room-Code Network Engine (v4):
- Connects across ANY different IPs/networks/phones worldwide via our Cloudflare Edge SQLite Durable Object
  (`wss://lutuputu-gun-game.frogslayer69.workers.dev/ws/room/<CODE>`), with offline BroadcastChannel & Desktop UDP fallback.
- Persistent per-tab `sessionStorage` token + JS background keepalive + instant auto-reconnect on tab/app switch
  (so copying & sharing a room code on WhatsApp/Discord NEVER drops your host slot!).
- Supports 8 unique non-matching characters (manual + random), Host Transfer, Game Mode & Match Timer customization,
  Map Voting, 30Hz combat + flying-bot sync, and synchronized post-match return to Room Lobby.
"""
import json
import math
import random
import time
from src.config import IS_WEB, PLAYER_CHARACTERS

EDGE_WS_BASE = "wss://lutuputu-gun-game.frogslayer69.workers.dev/ws/room/"
EDGE_HTTP_BASE = "https://lutuputu-gun-game.frogslayer69.workers.dev"

JS_EDGE_NET_BRIDGE = r"""
(function() {
    if (window.LutuNet && window.LutuNet.v === 5) return;
    if (window.LutuNet && window.LutuNet.keepTimer) {
        try { clearInterval(window.LutuNet.keepTimer); } catch(e) {}
    }

    function makeToken() {
        try {
            var existing = window.sessionStorage.getItem("lutu_tab_token_v5");
            if (existing && existing.length >= 8) return existing;
            var uid = "t_" + (window.crypto && crypto.randomUUID
                ? crypto.randomUUID().replace(/-/g, "").slice(0, 14)
                : (Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-6)));
            window.sessionStorage.setItem("lutu_tab_token_v5", uid);
            return uid;
        } catch (e) {
            return "t_" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-5);
        }
    }

    var net = {
        v: 5,
        ws: null,
        bc: null,
        wsOpen: false,
        wsUrl: "",
        roomCode: "",
        status: "idle",
        inbox: [],
        seenSeq: {},
        myToken: makeToken(),
        myId: "p_" + Math.random().toString(36).slice(2, 10),
        seq: 1,
        pendingQueue: [],
        apiInbox: [],
        apiSeq: 1,
        joinPayload: "",
        failCount: 0,
        reconnectTimer: null,
        keepTimer: null,

        getToken: function() {
            return this.myToken;
        },

        apiCall: function(path, bodyJson) {
            var id = this.apiSeq++;
            var body = null;
            try { body = bodyJson ? JSON.parse(bodyJson) : null; } catch(e) {}
            fetch("https://lutuputu-gun-game.frogslayer69.workers.dev" + path, {
                method: body === null ? "GET" : "POST",
                headers: { "Content-Type": "application/json" },
                body: body === null ? undefined : JSON.stringify(body)
            }).then(function(res) {
                return res.json().then(function(data) { return { ok: res.ok, status: res.status, data: data }; });
            }).catch(function(err) {
                return { ok: false, status: 0, data: { error: String(err) } };
            }).then(function(result) {
                window.LutuNet.apiInbox.push({ id: id, result: result });
                if (window.LutuNet.apiInbox.length > 40) window.LutuNet.apiInbox.shift();
            });
            return id;
        },

        pollApi: function() {
            var out = JSON.stringify(this.apiInbox);
            this.apiInbox = [];
            return out;
        },

        setJoinPayload: function(jsonStr) {
            this.joinPayload = jsonStr || "";
        },

        reset: function() {
            if (this.reconnectTimer) {
                clearTimeout(this.reconnectTimer);
                this.reconnectTimer = null;
            }
            this.roomCode = "";
            this.wsUrl = "";
            this.joinPayload = "";
            this.failCount = 0;
            try {
                if (this.ws) {
                    this.ws.onclose = null;
                    this.ws.onerror = null;
                    this.ws.onmessage = null;
                    this.ws.close();
                }
            } catch(e) {}
            try { if (this.bc) this.bc.close(); } catch(e) {}
            this.ws = null;
            this.bc = null;
            this.wsOpen = false;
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
            if (this.inbox.length > 320) this.inbox.shift();
        },

        _openSocket: function() {
            if (!this.roomCode || !this.wsUrl) return;
            if (this.ws && (this.ws.readyState === 0 || this.ws.readyState === 1)) return;
            var self = this;
            var codeAtOpen = this.roomCode;
            try {
                var sock = new WebSocket(this.wsUrl);
                this.ws = sock;
                sock.onopen = function() {
                    if (self.roomCode !== codeAtOpen) {
                        try { sock.close(); } catch(e) {}
                        return;
                    }
                    self.wsOpen = true;
                    self.failCount = 0;
                    self.status = "edge_connected";
                    if (self.joinPayload) {
                        try { sock.send(self.joinPayload); } catch(e) {}
                    }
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
                    self.ws = null;
                    if (self.roomCode === codeAtOpen && self.roomCode) {
                        self.failCount++;
                        self.status = self.failCount >= 3 ? "local_fallback" : "reconnecting";
                        if (self.reconnectTimer) clearTimeout(self.reconnectTimer);
                        self.reconnectTimer = setTimeout(function() {
                            self.reconnectTimer = null;
                            self._openSocket();
                        }, Math.min(3000, 700 + self.failCount * 400));
                    }
                };
                sock.onerror = function() {
                    self.wsOpen = false;
                };
            } catch(e) {
                this.failCount++;
                this.status = "local_fallback";
            }
        },

        connectRoom: function(wsUrl, code, initialJoinJson) {
            this.reset();
            this.roomCode = code;
            this.wsUrl = wsUrl;
            this.status = "connecting";
            if (initialJoinJson) {
                var jp = JSON.parse(initialJoinJson);
                jp._sender = this.myId;
                jp._seq = this.seq++;
                this.joinPayload = JSON.stringify(jp);
            }
            var self = this;

            // Offline BroadcastChannel fallback ONLY active if Edge WS cannot be reached (failCount >= 3)
            try {
                this.bc = new BroadcastChannel("lutuputu_room_v5_" + code);
                this.bc.onmessage = function(ev) {
                    if (self.wsOpen || self.failCount < 3) return;
                    try {
                        var pkt = (typeof ev.data === "string") ? JSON.parse(ev.data) : ev.data;
                        self._pushMsg(pkt);
                    } catch(e) {}
                };
            } catch(e) {}

            this._openSocket();
        },

        send: function(jsonStr) {
            try {
                var pkt = JSON.parse(jsonStr);
                pkt._sender = this.myId;
                pkt._seq = this.seq++;
                var wire = JSON.stringify(pkt);
                if (pkt.t === "join_req") {
                    this.joinPayload = wire;
                }
                if (this.wsOpen && this.ws && this.ws.readyState === 1) {
                    this.ws.send(wire);
                } else if (this.failCount < 3) {
                    if (pkt.t !== "st" && pkt.t !== "join_req" && this.pendingQueue.length < 24) {
                        this.pendingQueue.push(wire);
                    }
                    this._openSocket();
                } else if (this.bc) {
                    try { this.bc.postMessage(wire); } catch(e) {}
                }
            } catch(e) {}
        },

        isEdgeOpen: function() {
            return this.wsOpen ? 1 : 0;
        },

        isConnectingEdge: function() {
            return (this.roomCode && !this.wsOpen && this.failCount < 3) ? 1 : 0;
        },

        poll: function() {
            if (this.inbox.length === 0) return "[]";
            var out = JSON.stringify(this.inbox);
            this.inbox = [];
            return out;
        }
    };

    // Background-tab safe keepalive timer (runs even when requestAnimationFrame is paused!)
    net.keepTimer = setInterval(function() {
        if (!net.roomCode) return;
        if (net.wsOpen && net.ws && net.ws.readyState === 1) {
            try {
                net.ws.send(JSON.stringify({
                    t: "ping",
                    uid: net.myToken,
                    ts: Math.round(performance.now()),
                    _sender: net.myId
                }));
            } catch(e) {}
        } else if (net.roomCode) {
            net._openSocket();
        }
    }, 4500);

    document.addEventListener("visibilitychange", function() {
        if (!document.hidden && net.roomCode && !net.wsOpen) {
            net._openSocket();
        }
    });
    window.addEventListener("focus", function() {
        if (net.roomCode && !net.wsOpen) {
            net._openSocket();
        }
    });

    window.LutuNet = net;
})();
"""


def generate_room_code():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(random.choice(alphabet) for _ in range(5))


def normalize_room_code(raw):
    """Normalize mistyped ambiguous chars (O->0? Wait: our alphabet excludes 0/O/1/I, so map 0->Q? No, keep alnum uppercase cleanly)."""
    return "".join(ch for ch in str(raw).strip().upper() if ch.isalnum())[:6]


def _port_for_code(code):
    h = 0
    for ch in code.upper():
        h = (h * 33 + ord(ch)) & 0xFFFF
    return 39100 + (h % 4000)


class RoomNetworkManager:
    """Global Edge WebSocket + Local Fallback Room Manager with 8 Characters, Host Rules, & 30Hz Sync."""

    def __init__(self):
        self.active = False
        self.is_host = False
        self.room_code = ""
        self.my_slot = 0
        self.my_uid = f"t_{random.randint(100000, 999999)}_{int(time.time() * 1000) % 100000}"
        self.my_name = "AGENT"
        self.my_char_idx = 0
        self.my_vote = 0
        self.status_text = "OFFLINE"
        self.room_error = ""
        self.toast_text = ""
        self.toast_timer = 0.0
        self.ping_ms = 0
        self._ping_timer = 0.0

        # Authoritative Lobby, Mode, Timer & Voting state
        self.host_slot = 0
        self.map_idx = 0
        self.votes = {}
        self.bot_count = 1
        self.bot_diff = "easy"
        self.game_mode = "dm"
        self.duration = 210
        self.lives = 5
        self.players = {}
        self.match_started = False
        self.start_payload = None
        self.last_match_id = ""
        self.force_return_lobby = False

        self.remote_targets = {}
        self.remote_state_seq = {}
        self.remote_prediction_age = {}
        self.state_seq = 0
        self.sock = None
        self.host_port = 0
        self.peer_addrs = set()
        self.sync_accum = 0.0
        self.hello_accum = 0.0
        self.my_join_info = {}
        self._edge_joined = False

        if IS_WEB:
            try:
                import platform
                platform.window.eval(JS_EDGE_NET_BRIDGE)
                tok = str(platform.window.LutuNet.getToken())
                if tok:
                    self.my_uid = tok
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

    def _edge_connecting(self):
        if not IS_WEB:
            return False
        try:
            import platform
            return bool(platform.window.LutuNet.isConnectingEdge())
        except Exception:
            return False

    def api_call(self, path, payload=None):
        """Queue a same-origin-independent Cloudflare API request in the web bridge."""
        if not IS_WEB:
            return None
        try:
            import platform
            body = json.dumps(payload, separators=(",", ":")) if payload is not None else ""
            return int(platform.window.LutuNet.apiCall(path, body))
        except Exception:
            return None

    def poll_api(self):
        if not IS_WEB:
            return []
        try:
            import platform
            return json.loads(str(platform.window.LutuNet.pollApi()) or "[]")
        except Exception:
            return []

    def set_toast(self, msg, duration=2.8):
        self.toast_text = msg
        self.toast_timer = duration

    def leave_room(self):
        if self.active and self._edge_connected():
            self.send_packet({"t": "leave_room", "token": self.my_uid})
        self.close()

    def close(self):
        self.active = False
        self.is_host = False
        self.room_code = ""
        self.match_started = False
        self.start_payload = None
        self.force_return_lobby = False
        self.room_error = ""
        self.ping_ms = 0
        self._edge_joined = False
        self.players.clear()
        self.votes.clear()
        self.peer_addrs.clear()
        self.remote_targets.clear()
        self.remote_state_seq.clear()
        self.remote_prediction_age.clear()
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

    def create_room(
        self,
        nickname,
        char_idx=-1,
        map_idx=0,
        bot_count=1,
        bot_diff="easy",
        game_mode="dm",
        duration=210,
        lives=5,
        prefer_random=True,
    ):
        self.close()
        self.room_code = generate_room_code()
        self.is_host = True
        self.host_slot = 0
        self.active = True
        self.my_slot = 0
        self.my_name = (nickname.strip().upper()[:9] or "AGENT")
        if prefer_random or char_idx < 0:
            char_idx = random.randint(0, len(PLAYER_CHARACTERS) - 1)
        self.my_char_idx = char_idx % len(PLAYER_CHARACTERS)
        self.my_vote = map_idx
        self.map_idx = map_idx
        self.bot_count = bot_count
        self.bot_diff = bot_diff
        self.game_mode = game_mode
        self.duration = int(duration)
        self.lives = 0 if game_mode == "brawl" else int(lives)
        self.players = {
            0: {
                "uid": self.my_uid,
                "name": self.my_name,
                "char_idx": self.my_char_idx,
                "color_idx": self.my_char_idx,
                "vote": map_idx,
                "colo": "HOST",
                "online": True,
            }
        }
        self.votes = {str(map_idx): 1}
        self.status_text = f"CONNECTING ROOM {self.room_code} TO GLOBAL EDGE..."

        join_pkt = {
            "t": "join_req",
            "code": self.room_code,
            "token": self.my_uid,
            "uid": self.my_uid,
            "name": self.my_name,
            "char_idx": self.my_char_idx,
            "color_idx": self.my_char_idx,
            "map_idx": map_idx,
            "is_creator": True,
            "bot_count": self.bot_count,
            "bot_diff": self.bot_diff,
            "game_mode": self.game_mode,
            "duration": self.duration,
            "lives": self.lives,
        }
        # Keep creator privileges on retries so a lost first packet can recreate the room.
        # Once registered, the Durable Object treats this token as an existing member.
        self.my_join_info = dict(join_pkt)
        self._edge_joined = False

        if IS_WEB:
            try:
                import platform
                platform.window.LutuNet.connectRoom(
                    EDGE_WS_BASE + self.room_code,
                    self.room_code,
                    json.dumps(join_pkt, separators=(",", ":")),
                )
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
                self.status_text = f"HOSTING LAN ROOM {self.room_code}"
            except Exception as exc:
                self.status_text = f"PORT BUSY ({exc})"
        return self.room_code

    def join_room(self, code, nickname, char_idx=-1, prefer_random=True):
        self.close()
        self.room_code = normalize_room_code(code)
        if not self.room_code:
            return False
        self.is_host = False
        self.host_slot = 0
        self.active = True
        self.my_slot = -1
        self.my_name = (nickname.strip().upper()[:9] or "AGENT")
        self.my_char_idx = -1 if prefer_random else (char_idx % len(PLAYER_CHARACTERS))
        self.my_vote = 0
        self.room_error = ""
        self.status_text = f"JOINING GLOBAL ROOM {self.room_code}..."

        join_pkt = {
            "t": "join_req",
            "code": self.room_code,
            "token": self.my_uid,
            "uid": self.my_uid,
            "name": self.my_name,
            "char_idx": self.my_char_idx,
            "prefer_random": bool(prefer_random),
            "map_idx": 0,
            "is_creator": False,
        }
        self.my_join_info = join_pkt
        self._edge_joined = False

        if IS_WEB:
            try:
                import platform
                platform.window.LutuNet.connectRoom(
                    EDGE_WS_BASE + self.room_code,
                    self.room_code,
                    json.dumps(join_pkt, separators=(",", ":")),
                )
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
            self.send_packet(join_pkt)
        return True

    def select_character(self, char_idx=-1, direction=1):
        """Pick a specific/stepped character or random (-1), skipping any character used by other players!"""
        nchar = len(PLAYER_CHARACTERS)
        taken = {
            int(info.get("char_idx", info.get("color_idx", 0))) % nchar
            for s, info in self.players.items()
            if s != self.my_slot
        }
        if char_idx < 0:
            free = [c for c in range(nchar) if c not in taken and c != self.my_char_idx]
            if not free:
                free = [c for c in range(nchar) if c not in taken] or [0]
            chosen = random.choice(free)
        else:
            chosen = char_idx % nchar
            if chosen in taken:
                step = -1 if direction < 0 else 1
                for i in range(1, nchar + 1):
                    cand = (chosen + step * i) % nchar
                    if cand not in taken:
                        chosen = cand
                        break
        self.my_char_idx = chosen
        if self.my_slot in self.players:
            self.players[self.my_slot]["char_idx"] = chosen
            self.players[self.my_slot]["color_idx"] = chosen
        if self.my_join_info:
            self.my_join_info["char_idx"] = chosen
            self.my_join_info["prefer_random"] = False
            if IS_WEB:
                try:
                    import platform
                    platform.window.LutuNet.setJoinPayload(json.dumps(self.my_join_info, separators=(",", ":")))
                except Exception:
                    pass
        self.send_packet({"t": "set_char", "uid": self.my_uid, "char_idx": chosen, "dir": direction})
        return chosen

    def give_host(self, target_slot):
        if not self.is_host or target_slot == self.my_slot or target_slot not in self.players:
            return
        if self._edge_connected() or self._edge_connecting():
            self.send_packet({"t": "give_host", "slot": int(target_slot)})
        else:
            self.host_slot = int(target_slot)
            self.is_host = (self.my_slot == self.host_slot)
            tname = self.players[target_slot].get("name", f"P{target_slot + 1}")
            self.set_toast(f"HOST GIVEN TO {tname}!")
            self.send_packet({"t": "host_changed", "slot": self.host_slot, "name": tname})
            self.hello_accum = 1.0

    def vote_for_map(self, map_idx):
        self.my_vote = int(map_idx)
        if self.my_slot in self.players:
            self.players[self.my_slot]["vote"] = self.my_vote
        if self._edge_connected() or self._edge_connecting():
            self.send_packet({"t": "vote_map", "uid": self.my_uid, "map_idx": self.my_vote})
        elif self.is_host:
            self._recompute_local_votes()
        else:
            self.send_packet({"t": "vote_map", "uid": self.my_uid, "map_idx": self.my_vote})

    def update_room_config(self, bot_count=None, bot_diff=None, game_mode=None, duration=None, lives=None):
        if not self.is_host:
            return
        if bot_count is not None:
            self.bot_count = int(bot_count)
        if bot_diff is not None:
            self.bot_diff = bot_diff
        if game_mode is not None:
            self.game_mode = game_mode
            if game_mode == "brawl":
                self.lives = 0
            elif self.lives == 0:
                self.lives = 5
        if duration is not None:
            self.duration = int(duration)
        if lives is not None:
            self.lives = 0 if self.game_mode == "brawl" else int(lives)

        self.send_packet({
            "t": "room_cfg",
            "bot_count": self.bot_count,
            "bot_diff": self.bot_diff,
            "game_mode": self.game_mode,
            "duration": self.duration,
            "lives": self.lives,
        })

    def return_to_lobby(self, broadcast_all=False):
        self.match_started = False
        self.start_payload = None
        self.force_return_lobby = False
        self.remote_targets.clear()
        self.remote_state_seq.clear()
        self.remote_prediction_age.clear()
        if broadcast_all and self.is_host:
            self.send_packet({"t": "back_to_lobby"})
        else:
            self.send_packet({"t": "req_lobby"})

    def _recompute_local_votes(self):
        votes = {}
        for _, p in self.players.items():
            v = int(p.get("vote", 0))
            votes[str(v)] = votes.get(str(v), 0) + 1
        self.votes = votes
        best_map = int(self.players.get(self.host_slot, {}).get("vote", self.map_idx))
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
        if self.toast_timer > 0:
            self.toast_timer = max(0.0, self.toast_timer - dt)
        self._ping_timer += dt
        if self._ping_timer >= 1.5:
            self._ping_timer = 0.0
            self.send_packet({"t": "ping", "uid": self.my_uid, "ts": round(time.perf_counter() * 1000.0, 1)})

    def _handle_ping_pkt(self, pkt):
        pt = pkt.get("t")
        if pt == "ping" and pkt.get("uid") != self.my_uid:
            if not self._edge_connected():
                self.send_packet({"t": "pong", "target": pkt.get("uid"), "ts": pkt.get("ts", 0)})
            return True
        if pt == "pong" and pkt.get("target") == self.my_uid:
            now_ms = time.perf_counter() * 1000.0
            sent_ts = float(pkt.get("ts", 0))
            if 0 < now_ms - sent_ts < 5000:
                rtt = max(1, int(now_ms - sent_ts))
                self.ping_ms = rtt if self.ping_ms == 0 else int(self.ping_ms * 0.6 + rtt * 0.4)
            return True
        return False

    def _ingest_common_pkt(self, pkt, edge_ok):
        pt = pkt.get("t")
        if pt == "room_not_found":
            self.room_error = f"ROOM '{self.room_code}' NOT FOUND! CHECK CODE."
            self.status_text = self.room_error
            return True
        if pt == "room_full":
            self.room_error = f"ROOM '{self.room_code}' IS FULL (4/4)!"
            self.status_text = self.room_error
            return True
        if pt == "joined_ack":
            self.my_slot = int(pkt.get("slot", self.my_slot))
            self.my_name = pkt.get("name", self.my_name)
            self.my_char_idx = int(pkt.get("char_idx", self.my_char_idx)) % len(PLAYER_CHARACTERS)
            self.room_error = ""
            self._edge_joined = edge_ok
            return True
        if pt == "host_changed":
            new_h = int(pkt.get("slot", 0))
            hname = pkt.get("name", f"P{new_h + 1}")
            self.host_slot = new_h
            self.is_host = (self.my_slot == self.host_slot)
            self.set_toast(f"NEW HOST: {hname}!")
            return True
        if pt == "return_lobby":
            self.force_return_lobby = True
            self.match_started = False
            self.start_payload = None
            return True
        if pt == "lobby_state":
            self.room_error = ""
            self.host_slot = int(pkt.get("host_slot", 0))
            self.map_idx = int(pkt.get("map_idx", 0))
            self.votes = dict(pkt.get("votes", {}))
            self.bot_count = int(pkt.get("bot_count", self.bot_count))
            self.bot_diff = pkt.get("bot_diff", self.bot_diff)
            self.game_mode = pkt.get("game_mode", self.game_mode)
            self.duration = int(pkt.get("duration", self.duration))
            self.lives = int(pkt.get("lives", self.lives))
            new_players = {}
            for sk, info in pkt.get("players", {}).items():
                slot = int(sk)
                c_i = int(info.get("char_idx", info.get("color_idx", slot))) % len(PLAYER_CHARACTERS)
                info["char_idx"] = c_i
                info["color_idx"] = c_i
                new_players[slot] = info
                if info.get("uid") == self.my_uid:
                    self.my_slot = slot
                    self.my_name = info.get("name", self.my_name)
                    self.my_char_idx = c_i
                    self.my_vote = int(info.get("vote", self.my_vote))
                    self._edge_joined = edge_ok
            self.players = new_players
            self.is_host = (self.my_slot >= 0 and self.my_slot == self.host_slot)
            mode_tag = "GLOBAL EDGE" if edge_ok else "LAN/LOCAL"
            ping_tag = f" | {self.ping_ms}ms" if self.ping_ms > 0 else ""
            if self.my_slot >= 0:
                self.status_text = f"{mode_tag} {self.room_code} | P{self.my_slot + 1} {self.my_name} ({len(self.players)}P){ping_tag}"
            return True
        if pt == "start_match":
            mid = pkt.get("match_id", "")
            if not mid or mid != self.last_match_id:
                self.last_match_id = mid
                self.start_payload = pkt
                self.match_started = True
            return True
        return False

    def update_lobby(self, dt):
        if not self.active:
            return
        self._tick_ping(dt)
        edge_ok = self._edge_connected()
        edge_wait = self._edge_connecting()

        self.hello_accum += dt
        if not edge_ok and not edge_wait:
            # Pure LAN / Offline fallback host loop
            if self.is_host and self.hello_accum >= 0.45:
                self.hello_accum = 0.0
                self._recompute_local_votes()
                self.send_packet({
                    "t": "lobby_state",
                    "host_slot": self.host_slot,
                    "map_idx": self.map_idx,
                    "votes": self.votes,
                    "bot_count": self.bot_count,
                    "bot_diff": self.bot_diff,
                    "game_mode": self.game_mode,
                    "duration": self.duration,
                    "lives": self.lives,
                    "players": {str(k): v for k, v in self.players.items()},
                })
            elif not self.is_host and self.my_slot < 0 and not self.room_error and self.hello_accum >= 0.65:
                self.hello_accum = 0.0
                self.send_packet(self.my_join_info)
        elif edge_ok and not self._edge_joined and not self.room_error and self.hello_accum >= 0.90:
            self.hello_accum = 0.0
            self.send_packet(self.my_join_info)

        for pkt in self._poll_raw():
            if self._handle_ping_pkt(pkt):
                continue
            if self._ingest_common_pkt(pkt, edge_ok):
                continue
            pt = pkt.get("t")
            # LAN / Offline fallback handlers when no Edge DO is present
            if not edge_ok and not edge_wait and self.is_host:
                if pt == "join_req":
                    uid = pkt.get("token") or pkt.get("uid")
                    existing_slot = next((s for s, inf in self.players.items() if inf["uid"] == uid), None)
                    if existing_slot is None and len(self.players) < 4:
                        existing_slot = next((c for c in range(4) if c not in self.players), None)
                    if existing_slot is not None:
                        raw_name = str(pkt.get("name", f"P{existing_slot + 1}")).strip().upper()[:9] or "AGENT"
                        taken_names = {inf["name"] for s, inf in self.players.items() if s != existing_slot}
                        final_name = f"{raw_name[:7]}-{existing_slot + 1}" if raw_name in taken_names else raw_name
                        taken_chars = {inf["char_idx"] for s, inf in self.players.items() if s != existing_slot}
                        nchar = len(PLAYER_CHARACTERS)
                        req_c = int(pkt.get("char_idx", -1))
                        if req_c < 0 or (req_c % nchar) in taken_chars:
                            free_c = [c for c in range(nchar) if c not in taken_chars] or [0]
                            c_idx = random.choice(free_c)
                        else:
                            c_idx = req_c % nchar
                        self.players[existing_slot] = {
                            "uid": uid,
                            "name": final_name,
                            "char_idx": c_idx,
                            "color_idx": c_idx,
                            "vote": int(pkt.get("map_idx", 0)),
                            "colo": "LAN",
                            "online": True,
                        }
                        self._recompute_local_votes()
                        self.hello_accum = 1.0
                elif pt == "vote_map":
                    uid = pkt.get("uid")
                    for inf in self.players.values():
                        if inf.get("uid") == uid:
                            inf["vote"] = int(pkt.get("map_idx", 0))
                            self._recompute_local_votes()
                            self.hello_accum = 1.0
                            break
                elif pt == "set_char":
                    uid = pkt.get("uid")
                    for s, inf in self.players.items():
                        if inf.get("uid") == uid:
                            taken_c = {o["char_idx"] for os_i, o in self.players.items() if os_i != s}
                            rc = int(pkt.get("char_idx", 0)) % len(PLAYER_CHARACTERS)
                            if rc not in taken_c:
                                inf["char_idx"] = rc
                                inf["color_idx"] = rc
                            self.hello_accum = 1.0
                            break

    def host_launch_match(self):
        """Request authoritative match launch! On Edge DO, server broadcasts `start_match` to ALL players simultaneously."""
        if not self.is_host:
            return None
        if self._edge_connected():
            self.send_packet({"t": "start_req"})
            self.status_text = "LAUNCHING GLOBAL MATCH..."
            return None

        # LAN / Offline fallback launch
        nchar = len(PLAYER_CHARACTERS)
        roster = []
        for s in sorted(self.players.keys()):
            p = self.players[s]
            ch = int(p.get("char_idx", p.get("color_idx", s))) % nchar
            roster.append({"slot": s, "name": p["name"], "char_idx": ch, "color_idx": ch, "is_bot": False})

        bot_names = ["VIPER", "COBRA", "FALCON", "SPECTRE"]
        taken_chars = {r["char_idx"] for r in roster}
        added_bots = 0
        for candidate in range(4):
            if added_bots >= self.bot_count:
                break
            if candidate not in self.players:
                free_c = [c for c in range(nchar) if c not in taken_chars] or [candidate % nchar]
                bchar = random.choice(free_c)
                taken_chars.add(bchar)
                roster.append({
                    "slot": candidate,
                    "name": f"BOT-{bot_names[added_bots % 4][:4]}",
                    "char_idx": bchar,
                    "color_idx": bchar,
                    "is_bot": True,
                })
                added_bots += 1

        payload = {
            "t": "start_match",
            "match_id": f"lan_{int(time.time() * 1000)}",
            "host_slot": self.host_slot,
            "map_idx": self.map_idx,
            "bot_diff": self.bot_diff,
            "game_mode": self.game_mode,
            "duration": self.duration,
            "lives": 0 if self.game_mode == "brawl" else self.lives,
            "roster": roster,
        }
        for _ in range(2):
            self.send_packet(payload)
        self.last_match_id = payload["match_id"]
        self.start_payload = payload
        self.match_started = True
        return payload

    def sync_world(self, dt, world):
        if not self.active or world is None:
            return
        self._tick_ping(dt)
        edge_ok = self._edge_connected()

        while world.net_events_out:
            self.send_packet(world.net_events_out.pop(0))

        self.sync_accum += dt
        if self.sync_accum >= 0.033:
            self.sync_accum -= 0.033
            controlled = [
                ag for ag in world.agents.values()
                if not ag.is_remote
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
                    "ch": ag.char_idx,
                    "cm": round(ag.camo_timer, 1),
                    "kl": ag.kills,
                    "dt": ag.deaths,
                    "sc": ag.score,
                    "da": int(ag.drone_active),
                    "dx": round(ag.drone_x, 1),
                    "dy": round(ag.drone_y, 1),
                    "dh": int(ag.drone_hp),
                    "rll": round(ag.drone_roll, 2),
                    "dc": int(ag.drone_controller_slot),
                    "dr": round(ag.drone_hijack_timer, 2),
                    "rt": round(ag.respawn_timer, 2),
                    "gn": ag.grenades,
                    "mn": ag.mine_charges,
                    "wp": ag.weapons,
                    "cos": ag.cosmetics,
                    "pt": ag.power_timers,
                })
            if states:
                self.state_seq += 1
                self.send_packet({
                    "t": "st",
                    "q": self.state_seq,
                    "tm": round(world.match_timer, 1) if self.is_host else -1,
                    "agents": states,
                })
            for owner in world.agents.values():
                if owner.drone_active and owner.slot_id != self.my_slot and owner.drone_controller_slot == self.my_slot:
                    self.send_packet({"t": "drone_state", "owner": owner.slot_id, "room": owner.room_id, "x": round(owner.drone_x, 1), "y": round(owner.drone_y, 1), "roll": round(owner.drone_roll, 2), "hp": owner.drone_hp, "controller": self.my_slot, "timer": round(owner.drone_hijack_timer, 2)})

        for pkt in self._poll_raw():
            if self._handle_ping_pkt(pkt):
                continue
            if self._ingest_common_pkt(pkt, edge_ok):
                continue
            pt = pkt.get("t")
            if pt == "st":
                if not self.is_host and pkt.get("tm", -1) >= 0:
                    rem_t = float(pkt["tm"])
                    # Keep timer smoothly locked to host within 0.35s
                    if abs(world.match_timer - rem_t) > 0.35:
                        world.match_timer = rem_t
                for st in pkt.get("agents", []):
                    slot = int(st["s"])
                    seq = int(pkt.get("q", 0))
                    last_seq = self.remote_state_seq.get(slot, -1)
                    if seq and seq <= last_seq:
                        continue
                    if seq:
                        self.remote_state_seq[slot] = seq
                    ag = world.agents.get(slot)
                    if ag is None or not ag.is_remote:
                        continue
                    new_room = int(st["r"])
                    tx, ty = float(st["x"]), float(st["y"])
                    if ag.room_id != new_room or abs(tx - ag.x) > 64.0 or abs(ty - ag.y) > 64.0:
                        ag.x, ag.y = tx, ty
                    self.remote_targets[slot] = (tx, ty)
                    self.remote_prediction_age[slot] = 0.0
                    ag.room_id = new_room
                    ag.vx = float(st["vx"])
                    ag.vy = float(st["vy"])
                    ag.aim_angle = float(st["a"])
                    ag.facing = int(st["f"])
                    ag.hp = int(st["hp"])
                    ag.lives = int(st["lv"])
                    alive_now = bool(st["al"])
                    if ag.alive and not alive_now:
                        world.drop_cosmetics(ag)
                    ag.alive = alive_now
                    ag.crawling = bool(st["cr"])
                    ag.shield_up = bool(st["sh"])
                    ag.shield_durability = float(st["sd"])
                    ag.jetpack_active = bool(st["jp"])
                    ag.on_ground = bool(st.get("gr", abs(ag.vy) < 25.0))
                    ag.run_intent = bool(st.get("ri", abs(ag.vx) > 8.0))
                    ag.current_weapon = st["w"]
                    if "ch" in st:
                        ag.set_character(int(st["ch"]))
                    ag.power_timers["stealth_camo"] = float(st.get("cm", 0.0))
                    ag.kills = max(ag.kills, int(st.get("kl", ag.kills)))
                    ag.deaths = max(ag.deaths, int(st.get("dt", ag.deaths)))
                    ag.score = max(ag.score, int(st.get("sc", ag.score)))
                    ag.drone_active = bool(st.get("da", ag.drone_active))
                    ag.drone_controller_slot = int(st.get("dc", ag.drone_controller_slot))
                    ag.drone_hijack_timer = max(0.0, float(st.get("dr", ag.drone_hijack_timer)))
                    if ag.drone_controller_slot == ag.slot_id:
                        ag.drone_x = float(st.get("dx", ag.drone_x))
                        ag.drone_y = float(st.get("dy", ag.drone_y))
                    ag.drone_hp = int(st.get("dh", ag.drone_hp))
                    ag.drone_roll = max(-0.75, min(0.75, float(st.get("rll", ag.drone_roll))))
                    ag.respawn_timer = max(0.0, float(st.get("rt", ag.respawn_timer)))
                    ag.grenades = max(0, int(st.get("gn", ag.grenades)))
                    ag.mine_charges = max(0, int(st.get("mn", ag.mine_charges)))
                    if isinstance(st.get("wp"), dict):
                        for weapon_id, ammo in st["wp"].items():
                            if weapon_id in ag.weapons:
                                ag.weapons[weapon_id] = max(-1, int(ammo))
                    if isinstance(st.get("cos"), dict):
                        ag.cosmetics = {k: v for k, v in st["cos"].items() if k in ("hat", "clothing", "boots", "glasses")}
                    if isinstance(st.get("pt"), dict):
                        for power_id, timer in st["pt"].items():
                            if power_id in ag.power_timers:
                                ag.power_timers[power_id] = max(0.0, float(timer))
            elif pt == "shot":
                slot = int(pkt["slot"])
                shooter = world.agents.get(slot)
                if shooter is None or shooter.is_remote:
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
                        from_network=True,
                    )
            elif pt == "rail":
                slot = int(pkt["slot"])
                shooter = world.agents.get(slot)
                if shooter and shooter.is_remote:
                    world.fire_railgun(shooter, float(pkt["mx"]), float(pkt["my"]), float(pkt["ang"]), int(pkt["dmg"]), from_network=True)
            elif pt == "emp":
                slot = int(pkt["slot"])
                shooter = world.agents.get(slot)
                if shooter and shooter.is_remote:
                    world.trigger_emp(shooter, from_network=True)
            elif pt == "laser":
                shooter = world.agents.get(int(pkt.get("slot", -1)))
                if shooter and shooter.is_remote:
                    world.fire_laser(shooter, float(pkt["mx"]), float(pkt["my"]), float(pkt["ang"]), int(pkt["dmg"]), from_network=True)
            elif pt == "gravity":
                shooter = world.agents.get(int(pkt.get("slot", -1)))
                if shooter and shooter.is_remote:
                    shooter.aim_angle = float(pkt.get("ang", shooter.aim_angle))
                    world.apply_gravity_field(shooter, push=bool(pkt.get("push")), from_network=True)
            elif pt == "portal":
                shooter = world.agents.get(int(pkt.get("slot", -1)))
                if shooter and shooter.is_remote:
                    world.portals.append({"owner": shooter.slot_id, "room": int(pkt["room"]), "x": float(pkt["x"]), "y": float(pkt["y"]), "angle": float(pkt["ang"]), "created": world.clock_time, "color": tuple(pkt.get("col", shooter.color))})
            elif pt == "katana":
                shooter = world.agents.get(int(pkt.get("slot", -1)))
                if shooter and shooter.is_remote:
                    world.swing_katana(shooter, float(pkt["ang"]), from_network=True)
            elif pt == "grenade":
                shooter = world.agents.get(int(pkt.get("slot", -1)))
                if shooter and shooter.is_remote:
                    angle = float(pkt["ang"])
                    kind = str(pkt.get("kind", "grenade"))
                    damage, color = (20, (255, 75, 70)) if kind == "pass_bomb" else (8, (255, 170, 65))
                    world.spawn_projectile(shooter.slot_id, f"agent_{shooter.slot_id}", int(pkt["room"]), float(pkt["x"]) + math.cos(angle) * 9, float(pkt["y"]) + math.sin(angle) * 7, math.cos(angle) * 210, math.sin(angle) * 210 - 115, damage, kind, color)
                    world.projectiles[-1].bounces = 1
                    world.projectiles[-1].last_tick = 3
            elif pt == "mine":
                slot = int(pkt.get("slot", -1))
                world.mines.append({"owner": slot, "room": int(pkt["room"]), "x": float(pkt["x"]), "y": float(pkt["y"]), "arm": 0.75, "alive": True, "hidden": True})
            elif pt == "bomb_pass":
                world.pass_bomb_holder = int(pkt.get("slot", -1))
                world.pass_bomb_timer = float(pkt.get("timer", world.pass_bomb_timer))
            elif pt == "chat":
                text = str(pkt.get("text", ""))[:120]
                sticker = str(pkt.get("sticker", ""))[:24]
                name = str(pkt.get("name", f"P{int(pkt.get('slot', 0)) + 1}"))[:16]
                if (text or sticker) and int(pkt.get("slot", -1)) != self.my_slot:
                    world.chat_messages.append({"name": name, "text": text, "sticker": sticker, "time": world.clock_time})
                    world.chat_messages = world.chat_messages[-30:]
            elif pt == "drone_hijack":
                owner = world.agents.get(int(pkt.get("owner", -1)))
                if owner and owner.drone_active:
                    owner.drone_controller_slot = int(pkt.get("slot", -1))
                    owner.drone_hijack_timer = max(0.0, float(pkt.get("timer", 6.0)))
            elif pt == "drone_state":
                owner = world.agents.get(int(pkt.get("owner", -1)))
                if owner:
                    owner.drone_active = bool(int(pkt.get("hp", 0)) > 0)
                    owner.drone_controller_slot = int(pkt.get("controller", owner.slot_id))
                    owner.drone_hijack_timer = max(0.0, float(pkt.get("timer", 0.0)))
                    owner.drone_x = float(pkt.get("x", owner.drone_x))
                    owner.drone_y = float(pkt.get("y", owner.drone_y))
                    owner.drone_roll = max(-0.75, min(0.75, float(pkt.get("roll", owner.drone_roll))))
                    owner.drone_hp = max(0, int(pkt.get("hp", owner.drone_hp)))
            elif pt == "door":
                slot = int(pkt["slot"])
                ag = world.agents.get(slot)
                if ag and ag.is_remote:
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
                if killer and not killer.is_remote and victim_slot != killer_slot:
                    killer.kills += 1
                    killer.streak += 1
                    bonus = 100 + (50 if killer.streak >= 2 else 0)
                    killer.score += bonus
                    if killer.has_power("vampire"):
                        killer.heal_half_hearts(2, world.vfx, world.audio)
                    vname = victim.name if victim else f"P{victim_slot + 1}"
                    world.add_killfeed(f"{killer.name} KO'd {vname} (+{bonus})")
                elif victim and victim.is_remote:
                    kname = killer.name if killer else ""
                    if kname:
                        world.add_killfeed(f"{kname} KO'd {victim.name}")
                    else:
                        lv_txt = "INF" if world.unlimited_lives else str(pkt.get("lives", 0))
                        world.add_killfeed(f"{victim.name} DOWN ({lv_txt} LEFT)")

        blend = min(1.0, 1.0 - math.exp(-15.0 * max(0.0, dt)))
        for slot, (tx, ty) in list(self.remote_targets.items()):
            ag = world.agents.get(slot)
            if ag is None or not ag.is_remote or not ag.alive:
                continue
            age = min(0.55, self.remote_prediction_age.get(slot, 0.0) + dt)
            self.remote_prediction_age[slot] = age
            pred_x = tx + ag.vx * age
            pred_y = ty + ag.vy * age
            ag.x += (pred_x - ag.x) * blend
            ag.y += (pred_y - ag.y) * blend
