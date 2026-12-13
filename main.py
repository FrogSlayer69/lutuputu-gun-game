# /// script
# dependencies = [
#  "pygame-ce",
# ]
# ///
"""Lutuputu Gun Game — Pygbag & Desktop Async Main Loop:
- Menus with smooth Desktop-Only UI Entrance & Hover Animations (auto-disabled on Mobile phones!).
- Browser & Desktop Fullscreen button on all menus and HUD.
- Phone Auto-Detection + Mini Militia Twin-Stick Touch Controls + Interactive Mobile Control Editor in Options.
- Global Cloudflare Durable Object Multiplayer Rooms: 8 Non-Matching Characters (+ Random), Host Transfer,
  Host Game-Mode / Match-Timer / Lives / Bots Customization, Map Voting, & Auto-Return to Room Menu after Match.
"""
import asyncio
import copy
import json
import math
import random
import time
import pygame

from src.config import (
    GAME_TITLE,
    GAME_SUBTITLE,
    CREDITS_TEXT,
    INTERNAL_W,
    INTERNAL_H,
    WINDOW_W,
    WINDOW_H,
    FIXED_DT,
    IS_WEB,
    PALETTE,
    PLAYER_CHARACTERS,
    PLAYER_COLORS,
    MP_GAME_MODES,
    MP_MODE_BY_ID,
    MP_DURATION_OPTIONS,
    MP_LIVES_OPTIONS,
    KEYBIND_LABELS,
    WEAPON_ORDER,
    DEFAULT_SP_LIVES,
    DEFAULT_MP_LIVES,
    Settings,
)
from src.assets import AssetBank
from src.audio import SoundManager
from src.vfx import VFXManager
from src.world import CombatWorld
from src.levels import SINGLEPLAYER_LEVELS, MULTIPLAYER_MAPS, load_custom_levels
from src.net import RoomNetworkManager
from src.editor import LevelEditor
from src.touch import MobileTouchController, MobileControlEditor
from src.timing import consume_fixed_steps
from src.meta import COSMETIC_CATALOG, COSMETIC_SLOTS, COSMETIC_BY_ID, NEWS, STICKERS, apply_match_result, rank_name
from src.meta import COSMETIC_CATALOG, COSMETIC_SLOTS, COSMETIC_BY_ID, NEWS, STICKERS, apply_match_result, rank_name


class LutuputuGame:
    """Top-level game state machine driving Menu, Options, Mobile Control Editor, Singleplayer, MP Rooms & Level Editor."""

    def __init__(self):
        pygame.init()
        pygame.display.set_caption(f"{GAME_TITLE} - {GAME_SUBTITLE}")
        self.screen = pygame.display.set_mode((WINDOW_W, WINDOW_H))
        pygame.mouse.set_visible(False)
        self.canvas = pygame.Surface((INTERNAL_W, INTERNAL_H))
        self.shake_buf = pygame.Surface((WINDOW_W, WINDOW_H))
        self.canvas_viewport = pygame.Rect(0, 0, WINDOW_W, WINDOW_H)
        self.canvas_scale = WINDOW_W / float(INTERNAL_W)
        self.clock = pygame.time.Clock()
        self.fps_ema = 60.0
        self.sim_accumulator = 0.0

        self.settings = Settings()
        self.assets = AssetBank()
        self.audio = SoundManager(self.settings)
        self.vfx = VFXManager(self.settings)
        self.net = RoomNetworkManager()
        self.editor = LevelEditor(self.assets, self.audio)
        self.touch = MobileTouchController(self.settings)
        self.touch_editor = MobileControlEditor(self.settings, self.assets, self.audio)

        self.running = True
        self.state = "main_menu"
        self.prev_state_for_options = "main_menu"
        self.menu_cursor = 0
        self.bg_time = 0.0
        self.music_started = False

        # Desktop-only UI transition & hover animation state (disabled automatically on mobile!)
        self.ui_anim_t = 0.0
        self.overlay_anim_t = 0.0
        self.was_match_over = False
        self.ui_click_guard = 0.0
        self.btn_hover_lerp = {}
        self._last_dt = 1.0 / 60.0

        self.menu_embers = [
            [random.uniform(0, INTERNAL_W), random.uniform(0, INTERNAL_H), random.uniform(10, 28), random.uniform(1, 2)]
            for _ in range(24)
        ]

        self.awaiting_rebind_key = None
        self.options_buttons = []
        self.ui_buttons = []

        self.sp_index = 0
        self.sp_scroll = 0
        self.mp_map_index = 0
        self.mp_bot_count = 1
        self.mp_bot_diff = "easy"
        self.mp_game_mode = "dm"
        self.mp_duration = 210
        self.mp_lives = DEFAULT_MP_LIVES
        self.mp_random_char = True
        self.join_code_input = ""
        self.editing_nick = False
        self.exit_banner_timer = 0.0
        self.lobby_return_sent = False

        self.world = None
        self.mouse_world_moved_timer = 0.0
        self.last_mouse_pos = (INTERNAL_W // 2, INTERNAL_H // 2)

        self.just_pressed_actions = set()
        self.just_released_actions = set()
        self.profile_tab = "character"
        self.profile_slot_idx = 0
        self.profile_item_idx = 0
        self.friend_entry = ""
        self.friend_entry_active = False
        self.chat_open = False
        self.chat_input = ""
        self.api_pending = {}
        self.api_last_error = ""
        self.api_profile_ready = not IS_WEB
        self.api_data = {"leaderboard": [], "news": [], "tournaments": [], "friends": [], "chat": []}
        self.api_refresh_timer = 0.0
        self.match_result_recorded = False
        if IS_WEB:
            self._refresh_hq()

    def _api_request(self, path, payload=None, purpose=""):
        req_id = self.net.api_call(path, payload)
        if req_id is not None:
            self.api_pending[req_id] = purpose
            return True
        return False

    def _refresh_hq(self):
        if not IS_WEB:
            return
        player_id = self.settings.profile["player_id"]
        self._api_request(f"/api/profile?id={player_id}", purpose="profile")
        self._api_request("/api/leaderboard?limit=6", purpose="leaderboard")
        self._api_request("/api/announcements", purpose="news")
        self._api_request("/api/tournaments", purpose="tournaments")
        self._api_request(f"/api/friends?player_id={player_id}", purpose="friends")
        self._api_request("/api/chat?room=GLOBAL", purpose="chat_history")

    def _sync_profile(self):
        profile = self.settings.profile
        self._api_request("/api/profile/sync", {
            "player_id": profile["player_id"],
            "player_token": profile["player_token"],
            "username": self.settings.nickname,
        }, purpose="profile_sync")

    def _poll_api(self):
        for item in self.net.poll_api():
            req_id = int(item.get("id", -1))
            purpose = self.api_pending.pop(req_id, "")
            result = item.get("result", {})
            data = result.get("data", {})
            if not result.get("ok"):
                self.api_last_error = str(data.get("error", "Online service unavailable"))[:90]
                continue
            self.api_last_error = ""
            if purpose == "profile":
                profile = data.get("profile")
                if profile:
                    try:
                        owned = json.loads(profile.get("cosmetics_json") or "[]")
                        equipped = json.loads(profile.get("equipped_json") or "{}")
                        local = self.settings.profile
                        local.update({
                            "rating": max(0, min(4000, int(profile["rating"]))),
                            "rank": rank_name(profile["rating"]),
                            "currency": max(0, int(profile["currency"])),
                            "games_played": max(0, int(profile["games_played"])),
                            "wins": max(0, int(profile["wins"])),
                            "owned_cosmetics": [x for x in owned if x in COSMETIC_BY_ID] or local["owned_cosmetics"],
                            "equipped_cosmetics": {slot: equipped.get(slot, local["equipped_cosmetics"].get(slot, "")) for slot in COSMETIC_SLOTS},
                        })
                        self.settings.save()
                    except (TypeError, ValueError, json.JSONDecodeError):
                        pass
                else:
                    self.api_profile_ready = False
                    self._sync_profile()
                if profile:
                    self.api_profile_ready = True
            elif purpose == "profile_sync":
                self.api_profile_ready = True
            elif purpose == "leaderboard":
                self.api_data["leaderboard"] = data.get("players", [])
            elif purpose == "news":
                self.api_data["news"] = data.get("announcements", [])
            elif purpose == "tournaments":
                self.api_data["tournaments"] = data.get("tournaments", [])
            elif purpose == "friends":
                self.api_data["friends"] = data.get("friends", [])
            elif purpose == "chat_history":
                self.api_data["chat"] = data.get("messages", [])
            elif purpose == "friend_add":
                self.api_last_error = "FRIEND REQUEST SENT"
                self._api_request(f"/api/friends?player_id={self.settings.profile['player_id']}", purpose="friends")
            elif purpose == "tournament_join":
                self.api_last_error = "TOURNAMENT ENTRY SAVED"
            elif purpose == "store_purchase":
                row = data.get("profile", {})
                if row:
                    local = self.settings.profile
                    local["currency"] = max(0, int(row.get("currency", local["currency"])))
                    local["owned_cosmetics"] = [x for x in row.get("owned_cosmetics", []) if x in COSMETIC_BY_ID]
                    local["equipped_cosmetics"].update({k: v for k, v in row.get("equipped_cosmetics", {}).items() if k in COSMETIC_SLOTS and v in local["owned_cosmetics"]})
                    self.settings.save()
                    self.api_last_error = "PURCHASE / EQUIP COMPLETE"
                else:
                    self.api_last_error = "WARDROBE SAVE FAILED"
            elif purpose == "match_result":
                self._api_request(f"/api/profile?id={self.settings.profile['player_id']}", purpose="profile")
                self._api_request("/api/leaderboard?limit=6", purpose="leaderboard")
            elif purpose == "chat":
                pass

    def _record_match_result(self):
        if self.match_result_recorded or not self.world or self.world.mode != "multiplayer":
            return
        self.match_result_recorded = True
        local = self.world.local_agent
        if local is None:
            return
        ranked = True
        won = self.world.winner_name == local.name
        reward, delta = apply_match_result(self.settings.profile, won, local.score, ranked=ranked)
        self.settings.profile["rank"] = rank_name(self.settings.profile["rating"])
        self.settings.save()
        self.audio.play("powerup", 0.6)
        self.vfx.add_text(local.cx, local.y - 18, f"+{reward} CREDITS  {delta:+d} RATING", PALETTE["ui_gold"])
        if IS_WEB:
            self._api_request("/api/match/result", {
                "player_id": self.settings.profile["player_id"],
                "player_token": self.settings.profile["player_token"],
                "username": self.settings.nickname,
                "score": local.score,
                "won": won,
                "ranked": ranked,
                "tournament_id": int(self.settings.profile.get("tournament_id", 0)),
            }, purpose="match_result")
            self._sync_profile()

    def _send_menu_chat(self, text="", sticker=""):
        clean = "".join(ch for ch in str(text) if ch.isprintable() and ch not in "<>\x7f")[:120].strip()
        sticker = str(sticker)[:16]
        if not clean and not sticker:
            return
        entry = {"username": self.settings.nickname, "message": clean or f"[{sticker}]", "sticker": sticker}
        self.api_data["chat"].append(entry)
        self.api_data["chat"] = self.api_data["chat"][-20:]
        if IS_WEB:
            self._api_request("/api/chat", {
                "player_id": self.settings.profile["player_id"],
                "player_token": self.settings.profile["player_token"],
                "username": self.settings.nickname,
                "room": "GLOBAL",
                "message": clean or f"[{sticker}]",
            }, purpose="chat")
        self.chat_input = ""

    def _send_room_chat(self, text="", sticker=""):
        if not self.world:
            return
        clean = "".join(ch for ch in str(text) if ch.isprintable() and ch not in "<>\x7f")[:120].strip()
        sticker = str(sticker)[:16]
        if not clean and not sticker:
            return
        pkt = {"t": "chat", "text": clean, "sticker": sticker}
        local = self.world.local_agent
        pkt["name"] = local.name if local else self.settings.nickname
        self.world.chat_messages.append({"name": pkt["name"], "text": clean, "sticker": sticker, "time": self.world.clock_time})
        self.world.chat_messages = self.world.chat_messages[-30:]
        if self.net.active:
            self.net.send_packet(pkt)
        self.chat_input = ""

    def _set_state(self, new_state):
        if self.state != new_state:
            if self.state == "playing" and new_state != "playing":
                self.chat_open = False
            self.state = new_state
            self.ui_anim_t = 0.0
            self.overlay_anim_t = 0.0
            self.ui_click_guard = 0.12
            self.btn_hover_lerp.clear()

    def _ui_ease(self, delay=0.0, duration=0.28):
        """Smooth cubic ease-out for Desktop UI; returns 1.0 immediately on mobile devices!"""
        if self.touch.is_mobile_active():
            return 1.0
        t = max(0.0, min(1.0, (self.ui_anim_t - delay) / max(0.01, duration)))
        return 1.0 - ((1.0 - t) ** 3)

    def _overlay_ease(self, duration=0.24):
        if self.touch.is_mobile_active():
            return 1.0
        t = max(0.0, min(1.0, self.overlay_anim_t / max(0.01, duration)))
        return 1.0 - ((1.0 - t) ** 3)

    def _screen_to_canvas(self, pos):
        sw, sh = self.screen.get_size()
        scale = min(sw / float(INTERNAL_W), sh / float(INTERNAL_H))
        vw, vh = int(round(INTERNAL_W * scale)), int(round(INTERNAL_H * scale))
        left, top = (sw - vw) // 2, (sh - vh) // 2
        x, y = pos[0] - left, pos[1] - top
        if x < 0 or y < 0 or x >= vw or y >= vh:
            return (-INTERNAL_W, -INTERNAL_H)
        return (int(x * INTERNAL_W / max(1, vw)), int(y * INTERNAL_H / max(1, vh)))

    def _normalized_to_canvas(self, point):
        sw, sh = self.screen.get_size()
        return self._screen_to_canvas((float(point[0]) * sw, float(point[1]) * sh))

    def _all_sp_levels(self):
        return SINGLEPLAYER_LEVELS + load_custom_levels()

    def _all_mp_maps(self):
        return MULTIPLAYER_MAPS + load_custom_levels()

    def start_singleplayer(self, level_idx):
        levels = self._all_sp_levels()
        self.sp_index = level_idx % len(levels)
        lvl = copy.deepcopy(levels[self.sp_index])
        self.vfx.clear()
        self.net.close()
        self.world = CombatWorld(
            lvl, "singleplayer", self.settings, self.assets, self.audio, self.vfx,
            local_slot=0, bot_difficulty=self.mp_bot_diff,
        )
        c_idx = self.settings.color_idx % len(PLAYER_CHARACTERS)
        self.world.add_agent(0, self.settings.nickname, PLAYER_CHARACTERS[c_idx]["color"], lives=DEFAULT_SP_LIVES, char_idx=c_idx)
        self.was_match_over = False
        self.match_result_recorded = False
        self._set_state("playing")

    def start_editor_test(self):
        lvl = self.editor.get_playable_copy()
        self.vfx.clear()
        self.world = CombatWorld(
            lvl, "editor_test", self.settings, self.assets, self.audio, self.vfx,
            local_slot=0, bot_difficulty=self.mp_bot_diff,
        )
        c_idx = self.settings.color_idx % len(PLAYER_CHARACTERS)
        ag = self.world.add_agent(0, self.settings.nickname, PLAYER_CHARACTERS[c_idx]["color"], lives=DEFAULT_SP_LIVES, char_idx=c_idx)
        ag.unlock_all_powers()
        self.was_match_over = False
        self.match_result_recorded = False
        self._set_state("playing")

    def start_quick_skirmish(self):
        maps = self._all_mp_maps()
        lvl = copy.deepcopy(maps[self.mp_map_index % len(maps)])
        self.vfx.clear()
        self.net.close()
        self.world = CombatWorld(
            lvl, "multiplayer", self.settings, self.assets, self.audio, self.vfx,
            local_slot=0, bot_difficulty=self.mp_bot_diff,
            game_mode=self.mp_game_mode, match_duration=self.mp_duration, mp_lives=self.mp_lives,
        )
        nchar = len(PLAYER_CHARACTERS)
        my_char = random.randint(0, nchar - 1) if self.mp_random_char else (self.settings.color_idx % nchar)
        self.world.add_agent(0, self.settings.nickname, PLAYER_CHARACTERS[my_char]["color"], lives=self.mp_lives, is_bot=False, char_idx=my_char)
        taken = {my_char}
        bot_names = ["VIPER", "COBRA", "FALCON"]
        for b_i in range(max(1, self.mp_bot_count)):
            slot = b_i + 1
            free_c = [c for c in range(nchar) if c not in taken] or [slot % nchar]
            b_char = random.choice(free_c)
            taken.add(b_char)
            self.world.add_agent(
                slot, bot_names[b_i % 3], PLAYER_CHARACTERS[b_char]["color"],
                lives=self.mp_lives, is_bot=True, char_idx=b_char,
            )
        self.was_match_over = False
        self.match_result_recorded = False
        self._set_state("playing")

    def start_networked_match(self, payload):
        maps = self._all_mp_maps()
        m_idx = int(payload.get("map_idx", 0)) % len(maps)
        b_diff = payload.get("bot_diff", self.mp_bot_diff)
        g_mode = payload.get("game_mode", self.net.game_mode)
        dur = int(payload.get("remaining_sec", payload.get("duration", self.net.duration)))
        lvs = int(payload.get("lives", self.net.lives))
        host_slot = int(payload.get("host_slot", self.net.host_slot))

        lvl = copy.deepcopy(maps[m_idx])
        self.vfx.clear()
        my_slot = max(0, self.net.my_slot)
        am_match_host = (my_slot == host_slot)
        self.net.host_slot = host_slot
        self.net.is_host = am_match_host

        self.world = CombatWorld(
            lvl, "multiplayer", self.settings, self.assets, self.audio, self.vfx,
            local_slot=my_slot, bot_difficulty=b_diff,
            game_mode=g_mode, match_duration=dur, mp_lives=lvs,
        )
        nchar = len(PLAYER_CHARACTERS)
        for entry in payload.get("roster", []):
            slot = int(entry["slot"])
            c_idx = int(entry.get("char_idx", entry.get("color_idx", slot))) % nchar
            col = PLAYER_CHARACTERS[c_idx]["color"]
            is_bot = bool(entry.get("is_bot", False))
            sim_locally = (slot == my_slot) or (am_match_host and is_bot)
            self.world.add_agent(
                slot,
                entry.get("name", f"AGENT{slot + 1}"),
                col,
                lives=lvs,
                is_bot=(am_match_host and is_bot),
                is_remote=(not sim_locally),
                char_idx=c_idx,
            )
        self.lobby_return_sent = False
        self.was_match_over = False
        self.match_result_recorded = False
        self._set_state("playing")

    def _draw_menu_backdrop(self, dt):
        self.canvas.fill(PALETTE["bg_dark"])
        for gx in range(0, INTERNAL_W, 32):
            pygame.draw.line(self.canvas, (17, 22, 36), (gx, 0), (gx, INTERNAL_H))
        for gy in range(0, INTERNAL_H, 32):
            pygame.draw.line(self.canvas, (17, 22, 36), (0, gy), (INTERNAL_W, gy))

        ang1 = math.sin(self.bg_time * 0.9) * 0.45
        ang2 = math.cos(self.bg_time * 0.7) * 0.45
        pygame.draw.polygon(
            self.canvas, (18, 28, 46),
            [(90, INTERNAL_H), (int(90 + math.sin(ang1) * 190 - 38), 0), (int(90 + math.sin(ang1) * 190 + 38), 0)],
        )
        pygame.draw.polygon(
            self.canvas, (24, 22, 44),
            [(390, INTERNAL_H), (int(390 + math.sin(ang2) * 190 - 38), 0), (int(390 + math.sin(ang2) * 190 + 38), 0)],
        )

        for i in range(16):
            bx = i * 32 - 8
            bh = 24 + (i * 23) % 44
            pygame.draw.rect(self.canvas, (15, 19, 31), (bx, INTERNAL_H - bh, 28, bh))

        for em in self.menu_embers:
            col = (0, 215, 255) if int(em[0]) % 2 == 0 else (255, 150, 50)
            self.canvas.fill(col, (int(em[0]), int(em[1]), int(em[3]), int(em[3])))

    def _draw_button(self, rect, label, selected=False, accent=None, mx=-1, my=-1, text_size="md", anim_idx=0):
        mobile = self.touch.is_mobile_active()
        hovered = (not mobile) and rect.collidepoint(mx, my)
        hi = selected or hovered
        acc = accent or PALETTE["ui_accent"]

        if mobile:
            draw_r = rect
            h_amt = 1.0 if selected else 0.0
        else:
            p = self._ui_ease(delay=min(0.18, anim_idx * 0.022), duration=0.25)
            key = (rect.x, rect.y, rect.w, label[:10])
            cur_h = self.btn_hover_lerp.get(key, 0.0)
            target_h = 1.0 if hi else 0.0
            cur_h += (target_h - cur_h) * min(1.0, self._last_dt * 16.0)
            self.btn_hover_lerp[key] = cur_h
            h_amt = cur_h
            pad_w = int(round(cur_h * 4.0))
            dy = int(round((1.0 - p) * 11.0))
            draw_r = pygame.Rect(rect.x - pad_w // 2, rect.y + dy, rect.w + pad_w, rect.h)

        bg = (
            int(16 + 12 * h_amt),
            int(20 + 24 * h_amt),
            int(33 + 36 * h_amt),
        )
        pygame.draw.rect(self.canvas, bg, draw_r, border_radius=3)
        pygame.draw.rect(self.canvas, acc if hi else PALETTE["ui_border"], draw_r, 2 if hi else 1, border_radius=3)
        if not mobile and h_amt > 0.15 and draw_r.w >= 48:
            bar_h = max(4, int((draw_r.h - 6) * h_amt))
            pygame.draw.rect(self.canvas, acc, (draw_r.x + 2, draw_r.centery - bar_h // 2, 2, bar_h))
        txt_col = acc if hi else PALETTE["white"]
        self.assets.draw_text(self.canvas, label, draw_r.centerx, draw_r.centery, txt_col, size=text_size, center=True)
        return hovered

    def _draw_top_fullscreen_btn(self, mx, my, x=INTERNAL_W - 48, y=5, label="FULL"):
        r = self.touch.draw_fullscreen_badge(self.canvas, self.assets, x, y, 42, 17, mx=mx, my=my, label=label)
        if not IS_WEB:
            self.ui_buttons.append((r, "toggle_fullscreen"))
        return r

    def _collect_local_input(self, mx, my):
        keys = pygame.key.get_pressed()
        kb = self.settings.keybinds
        mbtns = pygame.mouse.get_pressed()

        bound_vals = set(kb.values())
        left = keys[kb["left"]] or (pygame.K_LEFT not in bound_vals and keys[pygame.K_LEFT])
        right = keys[kb["right"]] or (pygame.K_RIGHT not in bound_vals and keys[pygame.K_RIGHT])
        up = keys[kb["up"]] or (pygame.K_UP not in bound_vals and keys[pygame.K_UP])
        down = keys[kb["down"]] or (pygame.K_DOWN not in bound_vals and keys[pygame.K_DOWN])

        aim_ang = 0.0
        use_mouse = (not self.touch.is_mobile_active()) and self.settings.mouse_aim and (self.mouse_world_moved_timer > 0 or mbtns[0])
        if use_mouse and self.world and self.world.local_agent:
            la = self.world.local_agent
            wx = mx + self.world.cam_x
            wy = my + self.world.cam_y
            aim_ang = math.atan2(wy - la.cy, wx - la.cx)

        inp = {
            "left": left,
            "right": right,
            "up": up,
            "down": down,
            "crawl_pressed": "crawl" in self.just_pressed_actions,
            "crawl_held": keys[kb["crawl"]],
            "crawl_released": "crawl" in self.just_released_actions,
            "jump_pressed": "jump" in self.just_pressed_actions,
            "jump_released": "jump" in self.just_released_actions,
            "jetpack": keys[kb["jetpack"]],
            "dash_pressed": "dash" in self.just_pressed_actions,
            "grenade_pressed": "grenade" in self.just_pressed_actions,
            "mine_pressed": "mine" in self.just_pressed_actions,
            "door_pressed": "door" in self.just_pressed_actions,
            "door_held": bool(keys[kb["door"]]),
            "shield_pressed": "shield" in self.just_pressed_actions,
            "use_power": "power" in self.just_pressed_actions,
            "cycle_power": "cycle_power" in self.just_pressed_actions,
            "next_gun": "next_gun" in self.just_pressed_actions,
            "shoot": keys[kb["shoot"]] or ((not self.touch.is_mobile_active()) and self.settings.mouse_aim and mbtns[0]),
            "mouse_aim_active": use_mouse,
            "aim_angle": aim_ang,
        }

        # Merge Mini Militia Twin-Stick Mobile Touch Controls!
        t_inp = self.touch.update_gameplay(mx, my, mbtns[0], self.world, normalized_to_canvas=self._normalized_to_canvas)
        if t_inp["active"]:
            inp["left"] = inp["left"] or t_inp["left"]
            inp["right"] = inp["right"] or t_inp["right"]
            inp["up"] = inp["up"] or t_inp["up"]
            inp["down"] = inp["down"] or t_inp["down"]
            inp["jump_pressed"] = inp["jump_pressed"] or t_inp["jump_pressed"]
            inp["jump_released"] = inp["jump_released"] or t_inp["jump_released"]
            inp["dash_pressed"] = inp["dash_pressed"] or t_inp["dash_pressed"]
            inp["jetpack"] = inp["jetpack"] or t_inp["jetpack"]
            inp["shoot"] = inp["shoot"] or t_inp["shoot"]
            inp["crawl_pressed"] = inp["crawl_pressed"] or t_inp["crawl_pressed"]
            inp["shield_pressed"] = inp["shield_pressed"] or t_inp["shield_pressed"]
            inp["door_pressed"] = inp["door_pressed"] or t_inp["door_pressed"]
            inp["use_power"] = inp["use_power"] or t_inp["use_power"]
            inp["cycle_power"] = inp["cycle_power"] or t_inp["cycle_power"]
            inp["next_gun"] = inp["next_gun"] or t_inp["next_gun"]
            inp["grenade_pressed"] = inp["grenade_pressed"] or t_inp["grenade_pressed"]
            inp["mine_pressed"] = inp["mine_pressed"] or t_inp["mine_pressed"]
            inp["door_held"] = inp["door_held"] or t_inp["door_held"]
            if t_inp["aim_active"]:
                inp["mouse_aim_active"] = True
                inp["aim_angle"] = t_inp["aim_angle"]

        return inp

    def handle_events(self, mx, my):
        kb = self.settings.keybinds
        rev_kb = {}
        for act, code in kb.items():
            rev_kb.setdefault(code, []).append(act)

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                self.running = False
                return

            if ev.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                self.touch.feed_pygame_finger_event(ev, self._normalized_to_canvas)

            if ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.FINGERDOWN):
                if not self.music_started:
                    self.music_started = True
                self.audio.start_music()

            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_F11:
                self.touch.toggle_fullscreen_desktop()
                continue

            if ev.type == pygame.MOUSEMOTION:
                cm = self._screen_to_canvas(ev.pos)
                if cm != self.last_mouse_pos:
                    self.last_mouse_pos = cm
                    self.mouse_world_moved_timer = 2.5

            if self.state == "touch_editor":
                res = self.touch_editor.handle_event(ev, self._screen_to_canvas)
                if res == "done":
                    self._set_state("options")
                continue

            if self.state == "editor":
                res = self.editor.handle_event(ev, mx, my)
                if res == "test":
                    self.start_editor_test()
                elif res == "menu":
                    self._set_state("start_menu")
                    self.menu_cursor = 2
                continue

            if self.state == "options" and self.awaiting_rebind_key is not None:
                if ev.type == pygame.KEYDOWN:
                    if ev.key != pygame.K_ESCAPE:
                        self.settings.keybinds[self.awaiting_rebind_key] = ev.key
                        self.settings.save()
                        self.audio.play("menu_select")
                    self.awaiting_rebind_key = None
                continue

            if self.state == "profile" and ev.type == pygame.KEYDOWN and (self.friend_entry_active or self.chat_open):
                target = "chat" if self.chat_open else "friend"
                value = self.chat_input if target == "chat" else self.friend_entry
                if ev.key == pygame.K_ESCAPE:
                    self.chat_open = False
                    self.friend_entry_active = False
                elif ev.key == pygame.K_RETURN:
                    if target == "chat":
                        self._send_menu_chat(text=value)
                    else:
                        self._trigger_action("friend_add")
                elif ev.key == pygame.K_BACKSPACE:
                    if target == "chat":
                        self.chat_input = value[:-1]
                    else:
                        self.friend_entry = value[:-1]
                elif ev.unicode and ev.unicode.isprintable():
                    if target == "chat" and len(value) < 120:
                        self.chat_input += ev.unicode
                    elif target == "friend" and (ev.unicode.isalnum() or ev.unicode in "_-") and len(value) < 48:
                        self.friend_entry += ev.unicode
                continue

            if self.state == "mp_menu" and self.editing_nick and ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                    self.editing_nick = False
                    self.settings.save()
                elif ev.key == pygame.K_BACKSPACE:
                    self.settings.nickname = self.settings.nickname[:-1]
                else:
                    ch = ev.unicode.upper()
                    if ch.isalnum() and len(self.settings.nickname) < 9:
                        self.settings.nickname += ch
                continue

            if self.state == "mp_join" and ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    self._set_state("mp_menu")
                elif ev.key == pygame.K_BACKSPACE:
                    self.join_code_input = self.join_code_input[:-1]
                    self.audio.play("menu_move")
                elif ev.key == pygame.K_RETURN and len(self.join_code_input) >= 4:
                    if not self.settings.nickname:
                        self.settings.nickname = "AGENT"
                    self.net.join_room(self.join_code_input, self.settings.nickname, self.settings.color_idx, prefer_random=self.mp_random_char)
                    self._set_state("mp_lobby")
                    self.audio.play("menu_select")
                else:
                    ch = ev.unicode.upper()
                    if ch.isalnum() and len(self.join_code_input) < 6:
                        self.join_code_input += ch
                        self.audio.play("menu_move")
                continue

            if self.state == "sp_select" and ev.type == pygame.MOUSEWHEEL:
                levels = self._all_sp_levels()
                self.sp_scroll = max(0, min(max(0, len(levels) - 5), self.sp_scroll - ev.y))
                continue

            if self.state == "playing":
                if ev.type == pygame.KEYDOWN:
                    if self.chat_open:
                        if ev.key in (pygame.K_ESCAPE, pygame.K_t):
                            self.chat_open = False
                        elif ev.key == pygame.K_RETURN:
                            self._send_room_chat(text=self.chat_input)
                        elif ev.key == pygame.K_BACKSPACE:
                            self.chat_input = self.chat_input[:-1]
                        elif ev.unicode and ev.unicode.isprintable() and len(self.chat_input) < 120:
                            self.chat_input += ev.unicode
                        continue
                    if ev.key == pygame.K_t:
                        self.chat_open = True
                        self.chat_input = ""
                        continue
                    if pygame.K_F1 <= ev.key <= pygame.K_F8:
                        self._send_room_chat(sticker=STICKERS[ev.key - pygame.K_F1])
                        continue
                    if ev.key == pygame.K_ESCAPE:
                        if self.world and self.world.mode == "editor_test":
                            self._set_state("editor")
                        else:
                            self._set_state("paused")
                            self.menu_cursor = 0
                        continue
                    for act in rev_kb.get(ev.key, []):
                        self.just_pressed_actions.add(act)
                    if pygame.K_1 <= ev.key <= pygame.K_9 and self.world and self.world.local_agent:
                        w_i = ev.key - pygame.K_1
                        if w_i < len(WEAPON_ORDER):
                            wid = WEAPON_ORDER[w_i]
                            la = self.world.local_agent
                            if wid in la.weapons and (la.weapons[wid] == -1 or la.weapons[wid] > 0):
                                la.current_weapon = wid
                elif ev.type == pygame.KEYUP:
                    for act in rev_kb.get(ev.key, []):
                        self.just_released_actions.add(act)
                elif ev.type == pygame.MOUSEWHEEL and self.world and self.world.local_agent:
                    self.world.local_agent.cycle_power(1 if ev.y > 0 else -1)
                    self.audio.play("menu_move")
                elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 3:
                    self.just_pressed_actions.add("dash")
                elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    cmx, cmy = self._screen_to_canvas(ev.pos)
                    if self.world and self.world.match_over and self.ui_click_guard <= 0:
                        self._handle_ui_click(cmx, cmy)
                continue

            if self.state == "profile" and ev.type == pygame.KEYDOWN and ev.key == pygame.K_t:
                self.profile_tab = "social"
                self.chat_open = True
                self.friend_entry_active = False
                continue

            if self.state == "main_menu" and ev.type == pygame.KEYDOWN and ev.key == pygame.K_t:
                self.profile_tab = "social"
                self._set_state("profile")
                self.chat_open = True
                self.friend_entry_active = False
                continue

            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    self._go_back()
                elif ev.key in (pygame.K_UP, pygame.K_w) and self.ui_buttons:
                    self.menu_cursor = (self.menu_cursor - 1) % len(self.ui_buttons)
                    if self.state == "sp_select" and self.menu_cursor < len(self._all_sp_levels()):
                        self.sp_scroll = max(0, min(self.sp_scroll, self.menu_cursor))
                    self.audio.play("menu_move")
                elif ev.key in (pygame.K_DOWN, pygame.K_s) and self.ui_buttons:
                    self.menu_cursor = (self.menu_cursor + 1) % len(self.ui_buttons)
                    if self.state == "sp_select" and self.menu_cursor >= self.sp_scroll + 5 and self.menu_cursor < len(self._all_sp_levels()):
                        self.sp_scroll = min(max(0, len(self._all_sp_levels()) - 5), self.menu_cursor - 4)
                    self.audio.play("menu_move")
                elif ev.key in (pygame.K_RETURN, pygame.K_SPACE) and self.ui_buttons:
                    idx = self.menu_cursor % len(self.ui_buttons)
                    self._trigger_action(self.ui_buttons[idx][1])
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and self.ui_click_guard <= 0:
                cmx, cmy = self._screen_to_canvas(ev.pos)
                self._handle_ui_click(cmx, cmy)

    def _handle_ui_click(self, mx, my):
        buttons = self.options_buttons if self.state == "options" else self.ui_buttons
        for rect, action in buttons:
            if rect.collidepoint(mx, my):
                self._trigger_action(action)
                break

    def _go_back(self):
        self.audio.play("menu_move")
        if self.state == "start_menu":
            self._set_state("main_menu")
            self.menu_cursor = 0
        elif self.state == "touch_editor":
            self.settings.save()
            self._set_state("options")
        elif self.state == "options":
            self.settings.save()
            self._set_state(self.prev_state_for_options)
            self.menu_cursor = 0
        elif self.state in ("sp_select", "mp_menu"):
            self._set_state("start_menu")
            self.menu_cursor = 0
        elif self.state == "profile":
            self.friend_entry_active = False
            self.chat_open = False
            self._set_state("main_menu")
            self.menu_cursor = 0
        elif self.state in ("mp_join", "mp_lobby"):
            self.net.leave_room()
            self._set_state("mp_menu")
            self.menu_cursor = 0
        elif self.state == "paused":
            self._set_state("playing")

    def _trigger_action(self, action):
        self.audio.play("menu_select")
        if action == "toggle_fullscreen":
            self.touch.toggle_fullscreen_desktop()
        elif action == "goto_start":
            self._set_state("start_menu")
            self.menu_cursor = 0
        elif action == "goto_options":
            self.prev_state_for_options = self.state
            self._set_state("options")
            self.awaiting_rebind_key = None
        elif action == "goto_profile":
            self.profile_tab = "character"
            self.friend_entry_active = False
            self._set_state("profile")
            self.menu_cursor = 0
            self._refresh_hq()
        elif action == "goto_social":
            self.profile_tab = "social"
            self.friend_entry_active = False
            self._set_state("profile")
            self.menu_cursor = 0
            self._refresh_hq()
        elif action.startswith("hq_tab_"):
            self.profile_tab = action[len("hq_tab_"):]
            self.menu_cursor = 0
            self._refresh_hq()
        elif action == "profile_slot_prev":
            self.profile_slot_idx = (self.profile_slot_idx - 1) % len(COSMETIC_SLOTS)
            self.profile_item_idx = 0
        elif action == "profile_slot_next":
            self.profile_slot_idx = (self.profile_slot_idx + 1) % len(COSMETIC_SLOTS)
            self.profile_item_idx = 0
        elif action == "profile_item_prev":
            self.profile_item_idx = (self.profile_item_idx - 1) % 25
        elif action == "profile_item_next":
            self.profile_item_idx = (self.profile_item_idx + 1) % 25
        elif action == "profile_buy_equip":
            slot = COSMETIC_SLOTS[self.profile_slot_idx]
            item = [x for x in COSMETIC_CATALOG if x["slot"] == slot][self.profile_item_idx]
            profile = self.settings.profile
            if IS_WEB:
                if not self._api_request("/api/store/purchase", {"player_id": profile["player_id"], "player_token": profile["player_token"], "item_id": item["id"]}, purpose="store_purchase"):
                    self.api_last_error = "WARDROBE SYNC UNAVAILABLE"
                return
            if item["id"] in profile["owned_cosmetics"]:
                profile["equipped_cosmetics"][slot] = item["id"]
            elif profile["currency"] >= item["price"]:
                profile["currency"] -= item["price"]
                profile["owned_cosmetics"].append(item["id"])
                profile["equipped_cosmetics"][slot] = item["id"]
            else:
                self.api_last_error = "NOT ENOUGH CREDITS"
                return
            self.settings.save()
            self._sync_profile()
        elif action == "friend_focus":
            self.friend_entry_active = True
            self.chat_open = False
        elif action == "friend_add":
            friend_id = "".join(ch for ch in self.friend_entry if ch.isalnum() or ch in "_-")[:48]
            if len(friend_id) < 16 or friend_id == self.settings.profile["player_id"]:
                self.api_last_error = "ENTER ANOTHER PLAYER ID (16-48 CHARS)"
            elif not IS_WEB:
                self.api_last_error = "FRIENDS NEED THE WEB BUILD"
            else:
                self._api_request("/api/friends", {"player_id": self.settings.profile["player_id"], "player_token": self.settings.profile["player_token"], "friend_id": friend_id}, purpose="friend_add")
                self.friend_entry_active = False
        elif action.startswith("friend_accept_"):
            friend_id = action[len("friend_accept_"):]
            self._api_request("/api/friends/accept", {"player_id": self.settings.profile["player_id"], "player_token": self.settings.profile["player_token"], "friend_id": friend_id}, purpose="friends")
        elif action == "tournament_join":
            tournaments = self.api_data.get("tournaments", [])
            if tournaments and IS_WEB:
                tid = int(tournaments[0].get("id", 0))
                self.settings.profile["tournament_id"] = tid
                self.settings.save()
                self._api_request("/api/tournaments/join", {"player_id": self.settings.profile["player_id"], "player_token": self.settings.profile["player_token"], "tournament_id": tid}, purpose="tournament_join")
            else:
                self.api_last_error = "NO OPEN TOURNAMENTS"
        elif action == "profile_refresh":
            self._refresh_hq()
        elif action.startswith("send_sticker_"):
            self._send_menu_chat(sticker=STICKERS[int(action.rsplit("_", 1)[-1]) % len(STICKERS)])
        elif action == "send_menu_chat":
            self._send_menu_chat(text=self.chat_input)
        elif action == "chat_toggle":
            self.chat_open = not self.chat_open
            self.friend_entry_active = False
        elif action == "goto_touch_editor":
            self._set_state("touch_editor")
        elif action == "exit_game":
            if IS_WEB:
                self.exit_banner_timer = 3.0
            else:
                self.running = False
        elif action == "goto_sp":
            self._set_state("sp_select")
            self.menu_cursor = 0
            self.sp_scroll = 0
        elif action == "goto_mp":
            self._set_state("mp_menu")
            self.menu_cursor = 0
            self.editing_nick = False
        elif action == "goto_editor":
            self._set_state("editor")
        elif action == "back":
            self._go_back()
        elif action == "sp_prev":
            self.sp_scroll = max(0, self.sp_scroll - 1)
        elif action == "sp_next":
            self.sp_scroll = min(max(0, len(self._all_sp_levels()) - 5), self.sp_scroll + 1)
        elif action.startswith("play_sp_"):
            idx = int(action.split("_")[-1])
            self.start_singleplayer(idx)
        elif action == "edit_nick":
            if IS_WEB and self.touch.is_mobile_active():
                try:
                    import platform
                    entered = platform.window.prompt("Enter Agent Username (max 9 chars):", self.settings.nickname)
                    if entered:
                        clean = "".join(c for c in str(entered).upper() if c.isalnum())[:9]
                        if clean:
                            self.settings.nickname = clean
                            self.settings.save()
                except Exception:
                    self.editing_nick = not self.editing_nick
            else:
                self.editing_nick = not self.editing_nick
        elif action == "cycle_color":
            if self.mp_random_char:
                self.mp_random_char = False
                self.settings.color_idx = 0
            else:
                if self.settings.color_idx + 1 >= len(PLAYER_CHARACTERS):
                    self.mp_random_char = True
                else:
                    self.settings.color_idx = (self.settings.color_idx + 1) % len(PLAYER_CHARACTERS)
            self.settings.save()
        elif action == "lobby_char_prev":
            ch = self.net.select_character(self.net.my_char_idx - 1, direction=-1)
            self.settings.color_idx = ch
            self.mp_random_char = False
            self.settings.save()
        elif action == "lobby_char_next":
            ch = self.net.select_character(self.net.my_char_idx + 1, direction=1)
            self.settings.color_idx = ch
            self.mp_random_char = False
            self.settings.save()
        elif action == "lobby_char_rnd":
            ch = self.net.select_character(-1, direction=1)
            self.settings.color_idx = ch
            self.mp_random_char = True
        elif action.startswith("give_host_"):
            target_s = int(action.split("_")[-1])
            self.audio.play("host_crown")
            self.net.give_host(target_s)
        elif action == "lobby_mode":
            if self.net.is_host:
                ids = [m["id"] for m in MP_GAME_MODES]
                cur_i = ids.index(self.net.game_mode) if self.net.game_mode in ids else 0
                nxt_mode = ids[(cur_i + 1) % len(ids)]
                self.mp_game_mode = nxt_mode
                self.net.update_room_config(game_mode=nxt_mode)
        elif action == "lobby_time":
            if self.net.is_host:
                cur_d = self.net.duration
                nxt_d = MP_DURATION_OPTIONS[0]
                for i, d_opt in enumerate(MP_DURATION_OPTIONS):
                    if d_opt == cur_d:
                        nxt_d = MP_DURATION_OPTIONS[(i + 1) % len(MP_DURATION_OPTIONS)]
                        break
                self.mp_duration = nxt_d
                self.net.update_room_config(duration=nxt_d)
        elif action == "lobby_lives":
            if self.net.is_host and self.net.game_mode != "brawl":
                cur_l = self.net.lives
                nxt_l = MP_LIVES_OPTIONS[0]
                for i, l_opt in enumerate(MP_LIVES_OPTIONS):
                    if l_opt == cur_l:
                        nxt_l = MP_LIVES_OPTIONS[(i + 1) % len(MP_LIVES_OPTIONS)]
                        break
                self.mp_lives = nxt_l
                self.net.update_room_config(lives=nxt_l)
        elif action == "toggle_bot_diff":
            if self.state == "mp_lobby":
                if self.net.is_host:
                    nxt_bd = "normal" if self.net.bot_diff == "easy" else "easy"
                    self.mp_bot_diff = nxt_bd
                    self.net.update_room_config(bot_diff=nxt_bd)
            else:
                self.mp_bot_diff = "normal" if self.mp_bot_diff == "easy" else "easy"
        elif action == "mp_create":
            if not self.settings.nickname:
                self.settings.nickname = "AGENT"
            self.net.create_room(
                self.settings.nickname,
                char_idx=self.settings.color_idx,
                map_idx=self.mp_map_index,
                bot_count=self.mp_bot_count,
                bot_diff=self.mp_bot_diff,
                game_mode=self.mp_game_mode,
                duration=self.mp_duration,
                lives=self.mp_lives,
                prefer_random=self.mp_random_char,
            )
            self._set_state("mp_lobby")
            self.menu_cursor = 0
        elif action == "mp_goto_join":
            self.join_code_input = ""
            self._set_state("mp_join")
            self.menu_cursor = 0
        elif action == "mp_skirmish":
            self.start_quick_skirmish()
        elif action == "skirmish_map":
            maps = self._all_mp_maps()
            self.mp_map_index = (self.mp_map_index + 1) % len(maps)
        elif action == "skirmish_mode":
            ids = [m["id"] for m in MP_GAME_MODES]
            cur_i = ids.index(self.mp_game_mode) if self.mp_game_mode in ids else 0
            self.mp_game_mode = ids[(cur_i + 1) % len(ids)]
        elif action.startswith("vote_map_"):
            v_idx = int(action.split("_")[-1])
            self.mp_map_index = v_idx
            self.net.vote_for_map(v_idx)
        elif action == "lobby_bots":
            if self.net.is_host:
                self.mp_bot_count = (self.net.bot_count + 1) % 4
                self.net.update_room_config(bot_count=self.mp_bot_count)
        elif action == "lobby_copy":
            if IS_WEB and self.net.room_code:
                try:
                    import platform
                    platform.window.navigator.clipboard.writeText(self.net.room_code)
                    self.net.set_toast(f"COPIED CODE {self.net.room_code}!")
                except Exception:
                    pass
        elif action == "lobby_launch":
            if self.net.is_host:
                payload = self.net.host_launch_match()
                if payload:
                    self.start_networked_match(payload)
        elif action == "back_to_lobby":
            self.net.return_to_lobby(broadcast_all=self.net.is_host)
            self._set_state("mp_lobby")
        elif action.startswith("pad_"):
            ch = action.split("_")[1]
            if ch == "DEL":
                self.join_code_input = self.join_code_input[:-1]
            elif ch == "GO":
                if len(self.join_code_input) >= 4:
                    if not self.settings.nickname:
                        self.settings.nickname = "AGENT"
                    self.net.join_room(
                        self.join_code_input,
                        self.settings.nickname,
                        char_idx=self.settings.color_idx,
                        prefer_random=self.mp_random_char,
                    )
                    self._set_state("mp_lobby")
            elif len(self.join_code_input) < 6:
                self.join_code_input += ch
        elif action.startswith("rebind_"):
            self.awaiting_rebind_key = action[len("rebind_"):]
        elif action == "opt_sfx":
            self.settings.sfx_volume = round((self.settings.sfx_volume + 0.25) % 1.25, 2)
            if self.settings.sfx_volume > 1.0:
                self.settings.sfx_volume = 0.0
            self.audio.update_volumes()
            self.settings.save()
        elif action == "opt_music":
            self.settings.music_volume = round((self.settings.music_volume + 0.25) % 1.25, 2)
            if self.settings.music_volume > 1.0:
                self.settings.music_volume = 0.0
            self.audio.update_volumes()
            self.settings.save()
        elif action == "opt_shake":
            self.settings.screen_shake = not self.settings.screen_shake
            self.settings.save()
        elif action == "opt_mouse":
            self.settings.mouse_aim = not self.settings.mouse_aim
            self.settings.save()
        elif action == "opt_particles":
            self.settings.particles_high = not self.settings.particles_high
            self.settings.save()
        elif action == "opt_touch":
            order = ["auto", "on", "off"]
            cur = order.index(self.settings.touch_mode) if self.settings.touch_mode in order else 0
            self.settings.touch_mode = order[(cur + 1) % len(order)]
            self.settings.save()
        elif action == "opt_reset":
            self.settings.reset_defaults()
            self.audio.update_volumes()
        elif action == "resume":
            self._set_state("playing")
        elif action == "restart":
            if self.world:
                if self.world.mode == "singleplayer":
                    self.start_singleplayer(self.sp_index)
                elif self.world.mode == "editor_test":
                    self.start_editor_test()
                elif self.net.active:
                    self.net.return_to_lobby(broadcast_all=self.net.is_host)
                    self._set_state("mp_lobby")
                else:
                    self.start_quick_skirmish()
        elif action == "next_mission":
            self.start_singleplayer(self.sp_index + 1)
        elif action == "quit_to_menu":
            if self.world and self.world.mode == "editor_test":
                self._set_state("editor")
            else:
                self.net.leave_room()
                self._set_state("main_menu")
                self.menu_cursor = 0

    def update(self, dt, mx, my):
        self._last_dt = dt
        self._poll_api()
        self.bg_time += dt
        for ember in self.menu_embers:
            ember[1] -= ember[2] * dt
            ember[0] += math.sin(self.bg_time * 2.0 + ember[1] * 0.05) * 8.0 * dt
            if ember[1] < -4:
                ember[1] = INTERNAL_H + 4
                ember[0] = random.uniform(0, INTERNAL_W)
        self.ui_anim_t = min(2.0, self.ui_anim_t + dt)
        self.overlay_anim_t = min(2.0, self.overlay_anim_t + dt)
        if self.ui_click_guard > 0:
            self.ui_click_guard = max(0.0, self.ui_click_guard - dt)
        self.audio.update(dt)
        if self.exit_banner_timer > 0:
            self.exit_banner_timer = max(0.0, self.exit_banner_timer - dt)
        if self.mouse_world_moved_timer > 0:
            self.mouse_world_moved_timer = max(0.0, self.mouse_world_moved_timer - dt)
        self.api_refresh_timer += dt
        if self.api_refresh_timer >= 30.0 and self.state in ("main_menu", "profile"):
            self.api_refresh_timer = 0.0
            self._refresh_hq()

        if self.state == "mp_lobby":
            self.net.update_lobby(dt)
            if self.net.match_started and self.net.start_payload:
                payload = self.net.start_payload
                self.net.match_started = False
                self.start_networked_match(payload)
        elif self.state == "editor":
            self.editor.update(dt, pygame.key.get_pressed(), mx, my)
        elif self.state == "playing" and self.world:
            self.world.fps_display = int(round(self.fps_ema))
            self.world.ping_display = self.net.ping_ms if self.net.active else 0
            inp = self._collect_local_input(mx, my)
            if self.touch.pause_requested:
                self._set_state("paused")
                self.menu_cursor = 0
                return

            self.world.update(dt, inp)

            if self.world.match_over and not self.was_match_over:
                self.was_match_over = True
                self.overlay_anim_t = 0.0
                self._record_match_result()

            if self.world.mode == "multiplayer" and self.net.active:
                self.net.sync_world(dt, self.world)
                # Synchronized return to Room Lobby when match finishes!
                if self.net.force_return_lobby:
                    self.net.return_to_lobby(broadcast_all=False)
                    self._set_state("mp_lobby")
                    return
                if self.world.match_over and self.world.post_match_timer <= 0 and not self.lobby_return_sent:
                    self.lobby_return_sent = True
                    self.net.return_to_lobby(broadcast_all=self.net.is_host)
                    self._set_state("mp_lobby")
                    return

    def draw(self, mx, my, render_alpha=1.0):
        self.assets.begin_text_frame()
        self.touch.begin_frame()

        if self.state == "main_menu":
            self._draw_main_menu(mx, my)
        elif self.state == "profile":
            self._draw_profile_menu(mx, my)
        elif self.state == "start_menu":
            self._draw_start_submenu(mx, my)
        elif self.state == "options":
            self._draw_options_menu(mx, my)
        elif self.state == "touch_editor":
            self.touch_editor.draw(self.canvas, mx, my)
        elif self.state == "sp_select":
            self._draw_sp_select(mx, my)
        elif self.state == "mp_menu":
            self._draw_mp_menu(mx, my)
        elif self.state == "mp_join":
            self._draw_mp_join(mx, my)
        elif self.state == "mp_lobby":
            self._draw_mp_lobby(mx, my)
        elif self.state == "editor":
            self.editor.draw(self.canvas, mx, my)
        elif self.state in ("playing", "paused") and self.world:
            self.world.draw(self.canvas, render_alpha if self.state == "playing" else 1.0)
            if self.state == "playing" and not self.world.match_over:
                self.touch.draw_gameplay_hud(self.canvas, self.assets, self.world)
                self._draw_chat_overlay()
            if self.world.match_over:
                self._draw_match_over_overlay(mx, my)
            elif self.state == "paused":
                self._draw_pause_overlay(mx, my)

        self.touch.flush_fs_rects()

        # Preserve the game's 16:9 layout and keep the mouse cursor/pointer map aligned.
        ox, oy = self.vfx.get_shake_offset() if self.state == "playing" else (0, 0)
        sw, sh = self.screen.get_size()
        view_scale = min(sw / float(INTERNAL_W), sh / float(INTERNAL_H))
        view_w = max(1, int(round(INTERNAL_W * view_scale)))
        view_h = max(1, int(round(INTERNAL_H * view_scale)))
        view_x, view_y = (sw - view_w) // 2, (sh - view_h) // 2
        self.canvas_viewport = pygame.Rect(view_x, view_y, view_w, view_h)
        self.canvas_scale = view_scale
        self.screen.fill((5, 7, 13))
        if self.shake_buf.get_size() != (view_w, view_h):
            self.shake_buf = pygame.Surface((view_w, view_h))
        pygame.transform.scale(self.canvas, (view_w, view_h), self.shake_buf)
        self.screen.blit(self.shake_buf, (view_x + int(round(ox * view_scale)), view_y + int(round(oy * view_scale))))

        self.assets.flush_text_layer(
            self.screen,
            int(round(ox * view_scale)),
            int(round(oy * view_scale)),
            viewport=self.canvas_viewport,
        )

        # 3. Draw high-visibility Neon Tactical Mouse Pointer (Desktop only — hidden on touch phones!)
        if not self.touch.is_mobile_active():
            in_live_combat = (self.state == "playing" and self.world is not None and not self.world.match_over)
            recoil = self.world.local_agent.gun_kick if (in_live_combat and self.world.local_agent) else 0.0
            self.assets.draw_custom_cursor(
                self.screen,
                in_gameplay=in_live_combat,
                recoil=recoil,
                cursor_scale=view_scale / 2.0,
            )

        pygame.display.flip()

    def _draw_chat_overlay(self):
        if not self.world:
            return
        messages = self.world.chat_messages[-4:]
        if messages:
            panel = pygame.Rect(7, 78, 170, 14 * min(4, len(messages)) + 8)
            shade = pygame.Surface(panel.size, pygame.SRCALPHA)
            shade.fill((7, 10, 18, 170))
            self.canvas.blit(shade, panel.topleft)
            for i, msg in enumerate(messages):
                name = str(msg.get("name", "AGENT"))[:8]
                text_value = str(msg.get("text", ""))[:18]
                sticker = str(msg.get("sticker", ""))[:10]
                shown = f"[{sticker}]" if sticker else text_value
                self.assets.draw_text(self.canvas, f"{name}: {shown}", 11, panel.y + 5 + i * 14, PALETTE["ui_gold"] if sticker else PALETTE["white"], size="sm")
        if self.chat_open:
            y = INTERNAL_H - 29
            pygame.draw.rect(self.canvas, (8, 12, 22), (10, y, INTERNAL_W - 20, 23), border_radius=3)
            pygame.draw.rect(self.canvas, PALETTE["ui_accent"], (10, y, INTERNAL_W - 20, 23), 1, border_radius=3)
            label = f"CHAT › {self.chat_input or 'type a message'}"
            self.assets.draw_text(self.canvas, label[:70], 17, y + 11, PALETTE["white"], size="sm")
            self.assets.draw_text(self.canvas, "ENTER SEND  |  ESC CLOSE  |  F1-F8 STICKERS", INTERNAL_W - 12, y - 8, PALETTE["ui_accent"], size="sm", right=True)

    def _draw_title_header(self):
        p = self._ui_ease(0.0, 0.24)
        hy = int(round(-12 * (1.0 - p)))
        pulse = int((math.sin(self.bg_time * 4.0) * 0.5 + 0.5) * 35)
        title_col = (min(255, 220 + pulse), 240, 255)
        self.assets.draw_text(self.canvas, GAME_TITLE, INTERNAL_W // 2, 28 + hy, title_col, size="xl", center=True)
        self.assets.draw_text(self.canvas, GAME_SUBTITLE, INTERNAL_W // 2, 50 + hy, PALETTE["ui_gold"], size="sm", center=True)

        pack = self.assets.get_agent_frames(self.settings.color_idx)
        run_list = pack["r"]["run"]
        spr = run_list[int(self.bg_time * 10) % len(run_list)]
        self.canvas.blit(spr, (INTERNAL_W // 2 - 148, 19 + hy))
        self.canvas.blit(self.assets.guns["rpg"], (INTERNAL_W // 2 - 142, 27 + hy))
        self.canvas.blit(self.assets.shields["ok"], (INTERNAL_W // 2 + 136, 19 + hy))

    def _draw_credits_footer(self):
        p = self._ui_ease(0.06, 0.26)
        fy = int(round(10 * (1.0 - p)))
        pygame.draw.rect(self.canvas, (12, 16, 28), (INTERNAL_W // 2 - 150, 246 + fy, 300, 18), border_radius=3)
        pygame.draw.rect(self.canvas, PALETTE["ui_border"], (INTERNAL_W // 2 - 150, 246 + fy, 300, 18), 1, border_radius=3)
        self.assets.draw_text(
            self.canvas,
            CREDITS_TEXT,
            INTERNAL_W // 2,
            255 + fy,
            PALETTE["ui_gold"],
            size="sm",
            center=True,
        )

    def _draw_main_menu(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self._draw_title_header()
        self.ui_buttons = []
        items = [
            ("AGENT HQ", "goto_profile", PALETTE["ui_purple"]),
            ("START", "goto_start", PALETTE["ui_accent"]),
            ("OPTIONS", "goto_options", PALETTE["ui_gold"]),
            ("EXIT", "exit_game", PALETTE["ui_red"]),
        ]
        for idx, (lbl, act, col) in enumerate(items):
            r = pygame.Rect(22, 76 + idx * 32, 184, 27)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx), accent=col, mx=mx, my=my, anim_idx=idx)
            self.ui_buttons.append((r, act))

        news_rect = pygame.Rect(218, 72, 244, 88)
        pygame.draw.rect(self.canvas, (13, 19, 32), news_rect, border_radius=4)
        pygame.draw.rect(self.canvas, PALETTE["ui_border"], news_rect, 1, border_radius=4)
        self.assets.draw_text(self.canvas, "NEWS / ANNOUNCEMENTS", news_rect.centerx, news_rect.y + 10, PALETTE["ui_gold"], size="sm", center=True)
        news = self.api_data["news"] or [{"title": "FIELD REPORT", "body": msg} for msg in NEWS]
        for idx, item in enumerate(news[:3]):
            title = str(item.get("title", "UPDATE"))[:26]
            body = str(item.get("body", ""))
            self.assets.draw_text(self.canvas, title, news_rect.x + 8, news_rect.y + 25 + idx * 18, PALETTE["ui_accent"], size="sm")
            self.assets.draw_text(self.canvas, body[:30], news_rect.x + 8, news_rect.y + 34 + idx * 18, PALETTE["muted"], size="sm")

        social_rect = pygame.Rect(218, 165, 244, 38)
        pygame.draw.rect(self.canvas, (13, 19, 32), social_rect, border_radius=4)
        pygame.draw.rect(self.canvas, (72, 106, 147), social_rect, 1, border_radius=4)
        profile = self.settings.profile
        self.assets.draw_text(self.canvas, f"{profile['rank']}  {profile['rating']} RP  |  {profile['currency']} C", social_rect.x + 8, social_rect.y + 9, PALETTE["ui_green"], size="sm")
        friend_count = len(self.api_data["friends"] or profile.get("friends", []))
        latest = (self.api_data["chat"] or [{}])[-1]
        chat_preview = str(latest.get("message", "T = GLOBAL CHAT  |  F1-F8 = STICKERS"))
        self.assets.draw_text(self.canvas, f"FRIENDS {friend_count}  |  {chat_preview[:18]}", social_rect.x + 8, social_rect.y + 25, PALETTE["muted"], size="sm")
        open_social = pygame.Rect(218, 206, 244, 21)
        self._draw_button(open_social, "FRIENDS / CHAT / SHOP", accent=PALETTE["ui_purple"], mx=mx, my=my, text_size="sm")
        self.ui_buttons.append((open_social, "goto_social"))

        self._draw_top_fullscreen_btn(mx, my)

        if self.exit_banner_timer <= 0:
            self.assets.draw_text(
                self.canvas,
                "100 COSMETICS  |  11 MODES  |  CROSS-DEVICE ROOMS  |  PC & PHONE",
                INTERNAL_W // 2,
                235,
                PALETTE["muted"],
                size="sm",
                center=True,
            )
        self._draw_credits_footer()

        if self.exit_banner_timer > 0:
            self.assets.draw_text(
                self.canvas,
                "WEB BUILD ACTIVE - CLOSE BROWSER TAB ANYTIME TO EXIT!",
                INTERNAL_W // 2,
                235,
                PALETTE["ui_green"],
                size="sm",
                center=True,
            )

    def _draw_profile_menu(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "AGENT HEADQUARTERS", INTERNAL_W // 2, 15, PALETTE["ui_accent"], size="lg", center=True)
        self.ui_buttons = []
        tabs = [("CHARACTER", "character"), ("SOCIAL", "social"), ("NEWS / RANK", "news")]
        for i, (label, tab) in enumerate(tabs):
            rect = pygame.Rect(26 + i * 145, 31, 137, 21)
            self._draw_button(rect, label, selected=(self.profile_tab == tab), accent=PALETTE["ui_purple"] if tab == "social" else PALETTE["ui_accent"], mx=mx, my=my, text_size="sm", anim_idx=i)
            self.ui_buttons.append((rect, f"hq_tab_{tab}"))
        profile = self.settings.profile
        self.assets.draw_text(self.canvas, f"{self.settings.nickname}  |  {profile['rank']} {profile['rating']} RP  |  {profile['currency']} CREDITS", INTERNAL_W // 2, 59, PALETTE["ui_gold"], size="sm", center=True)

        if self.profile_tab == "character":
            left = pygame.Rect(24, 75, 152, 143)
            right = pygame.Rect(186, 75, 270, 143)
            for panel in (left, right):
                pygame.draw.rect(self.canvas, (13, 19, 32), panel, border_radius=4)
                pygame.draw.rect(self.canvas, PALETTE["ui_border"], panel, 1, border_radius=4)
            char_idx = self.settings.color_idx % len(PLAYER_CHARACTERS)
            pack = self.assets.get_agent_frames(char_idx)
            sprite = pack["r"]["idle"][0]
            sprite = self.assets.compose_agent_cosmetics(sprite, char_idx, "idle", 0, profile["equipped_cosmetics"], facing=1)
            preview = pygame.transform.scale(sprite, (sprite.get_width() * 2, sprite.get_height() * 2))
            self.canvas.blit(preview, (left.centerx - preview.get_width() // 2, left.y + 25))
            self.assets.draw_text(self.canvas, "LOADOUT PREVIEW", left.centerx, left.y + 13, PALETTE["muted"], size="sm", center=True)
            self.assets.draw_text(self.canvas, self.settings.nickname, left.centerx, left.y + 78, PALETTE["white"], size="sm", center=True)
            self.assets.draw_text(self.canvas, "EQUIPPED LOOK", left.centerx, left.y + 92, PALETTE["muted"], size="sm", center=True)
            for i, slot in enumerate(COSMETIC_SLOTS):
                item_id = profile["equipped_cosmetics"].get(slot, "")
                color = COSMETIC_BY_ID.get(item_id, {}).get("color", PALETTE["muted"])
                rect = pygame.Rect(left.x + 9 + i * 34, left.y + 100, 25, 25)
                icon = self.assets.get_cosmetic_icon(item_id or f"{slot}_00")
                self.canvas.blit(icon, (rect.centerx - 12, rect.centery - 12))
                pygame.draw.rect(self.canvas, color, rect, 1)
            self.assets.draw_text(self.canvas, f"OWNED: {len(profile['owned_cosmetics'])}/100", left.centerx, left.y + 132, PALETTE["ui_green"], size="sm", center=True)

            slot = COSMETIC_SLOTS[self.profile_slot_idx]
            items = [item for item in COSMETIC_CATALOG if item["slot"] == slot]
            selected = items[self.profile_item_idx % len(items)]
            owned = selected["id"] in profile["owned_cosmetics"]
            self.assets.draw_text(self.canvas, "PICK A COSMETIC SLOT AND ITEM", right.centerx, right.y + 13, PALETTE["muted"], size="sm", center=True)
            prev_slot = pygame.Rect(right.x + 10, right.y + 26, 62, 21)
            next_slot = pygame.Rect(right.right - 72, right.y + 26, 62, 21)
            self._draw_button(prev_slot, "< SLOT", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
            self._draw_button(next_slot, "SLOT >", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
            self.ui_buttons.extend([(prev_slot, "profile_slot_prev"), (next_slot, "profile_slot_next")])
            self.assets.draw_text(self.canvas, slot.upper(), right.centerx, right.y + 36, PALETTE["ui_gold"], size="sm", center=True)
            card = pygame.Rect(right.x + 16, right.y + 56, right.w - 32, 45)
            pygame.draw.rect(self.canvas, (22, 30, 48), card, border_radius=3)
            self.canvas.blit(self.assets.get_cosmetic_icon(selected["id"]), (card.x + 6, card.y + 10))
            self.assets.draw_text(self.canvas, selected["name"][:24], card.x + 39, card.y + 13, PALETTE["white"], size="sm")
            item_status = "OWNED" if owned else ("FREE" if selected["price"] == 0 else f"{selected['price']} C")
            status_color = PALETTE["ui_green"] if owned or selected["price"] == 0 else PALETTE["ui_gold"]
            self.assets.draw_text(self.canvas, f"{self.profile_item_idx + 1}/25  |  {item_status}", card.x + 39, card.y + 29, status_color, size="sm")
            r_prev = pygame.Rect(right.x + 16, right.y + 111, 59, 22)
            r_use = pygame.Rect(right.x + 82, right.y + 111, 104, 22)
            r_next = pygame.Rect(right.x + 193, right.y + 111, 59, 22)
            self._draw_button(r_prev, "< ITEM", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
            use_label = "EQUIP" if owned else ("GET FREE" if selected["price"] == 0 else "BUY / EQUIP")
            self._draw_button(r_use, use_label, accent=PALETTE["ui_green"], mx=mx, my=my, text_size="sm")
            self._draw_button(r_next, "ITEM >", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
            self.ui_buttons.extend([(r_prev, "profile_item_prev"), (r_use, "profile_buy_equip"), (r_next, "profile_item_next")])
        elif self.profile_tab == "social":
            chat_panel = pygame.Rect(20, 75, 236, 145)
            friend_panel = pygame.Rect(264, 75, 196, 145)
            for panel in (chat_panel, friend_panel):
                pygame.draw.rect(self.canvas, (13, 19, 32), panel, border_radius=4)
                pygame.draw.rect(self.canvas, PALETTE["ui_border"], panel, 1, border_radius=4)
            self.assets.draw_text(self.canvas, "GLOBAL LOBBY CHAT", chat_panel.centerx, chat_panel.y + 11, PALETTE["ui_purple"], size="sm", center=True)
            messages = self.api_data["chat"] or [{"username": "SYSTEM", "message": "Welcome agents. Keep it friendly."}]
            for i, message in enumerate(messages[-4:]):
                name = str(message.get("username", "AGENT"))[:10]
                body = str(message.get("message", ""))[:19]
                self.assets.draw_text(self.canvas, f"{name}: {body}", chat_panel.x + 8, chat_panel.y + 29 + i * 15, PALETTE["white"] if i else PALETTE["ui_green"], size="sm")
            entry = pygame.Rect(chat_panel.x + 7, chat_panel.y + 94, 153, 21)
            pygame.draw.rect(self.canvas, (24, 31, 49), entry)
            pygame.draw.rect(self.canvas, PALETTE["ui_accent"] if self.chat_open else PALETTE["ui_border"], entry, 1)
            self.assets.draw_text(self.canvas, (self.chat_input or "type here, press Enter")[:24], entry.x + 4, entry.centery, PALETTE["white"] if self.chat_input else PALETTE["muted"], size="sm")
            self.ui_buttons.append((entry, "chat_toggle"))
            send = pygame.Rect(chat_panel.x + 165, chat_panel.y + 94, 63, 21)
            self._draw_button(send, "SEND", accent=PALETTE["ui_green"], mx=mx, my=my, text_size="sm")
            self.ui_buttons.append((send, "send_menu_chat"))
            for i in range(4):
                rect = pygame.Rect(chat_panel.x + 8 + i * 55, chat_panel.y + 119, 50, 18)
                self._draw_button(rect, STICKERS[i], accent=PALETTE["ui_gold"], mx=mx, my=my, text_size="sm")
                self.ui_buttons.append((rect, f"send_sticker_{i}"))

            self.assets.draw_text(self.canvas, "FRIENDS", friend_panel.centerx, friend_panel.y + 11, PALETTE["ui_accent"], size="sm", center=True)
            id_box = pygame.Rect(friend_panel.x + 7, friend_panel.y + 25, friend_panel.w - 14, 19)
            pygame.draw.rect(self.canvas, (24, 31, 49), id_box)
            pygame.draw.rect(self.canvas, PALETTE["ui_accent"] if self.friend_entry_active else PALETTE["ui_border"], id_box, 1)
            self.assets.draw_text(self.canvas, (self.friend_entry or "friend ID")[:22], id_box.x + 4, id_box.centery, PALETTE["white"] if self.friend_entry else PALETTE["muted"], size="sm")
            focus = pygame.Rect(friend_panel.x + 7, friend_panel.y + 49, 87, 19)
            add = pygame.Rect(friend_panel.x + 101, friend_panel.y + 49, 88, 19)
            self._draw_button(focus, "ENTER ID", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
            self._draw_button(add, "ADD FRIEND", accent=PALETTE["ui_green"], mx=mx, my=my, text_size="sm")
            self.ui_buttons.extend([(focus, "friend_focus"), (add, "friend_add")])
            friends = self.api_data["friends"] or [{"username": n, "status": "local"} for n in profile.get("friends", [])]
            for i, friend in enumerate(friends[:3]):
                name = str(friend.get("username", friend.get("player_id", "AGENT")))[:15]
                status = str(friend.get("status", "friend")).upper()[:8]
                incoming = friend.get("direction") == "incoming" and status == "PENDING"
                shown_name = name[:9] if incoming else name
                shown_status = "PEND" if incoming else status
                self.assets.draw_text(self.canvas, f"{shown_name}  {shown_status}", friend_panel.x + 9, friend_panel.y + 78 + i * 15, PALETTE["ui_green"] if status == "ACCEPTED" else PALETTE["muted"], size="sm")
                if incoming:
                    accept = pygame.Rect(friend_panel.right - 58, friend_panel.y + 71 + i * 15, 50, 14)
                    self._draw_button(accept, "ACCEPT", accent=PALETTE["ui_green"], mx=mx, my=my, text_size="sm")
                    self.ui_buttons.append((accept, f"friend_accept_{friend.get('player_id', '')}"))
        else:
            left = pygame.Rect(20, 75, 218, 145)
            right = pygame.Rect(246, 75, 214, 145)
            for panel in (left, right):
                pygame.draw.rect(self.canvas, (13, 19, 32), panel, border_radius=4)
                pygame.draw.rect(self.canvas, PALETTE["ui_border"], panel, 1, border_radius=4)
            self.assets.draw_text(self.canvas, "FIELD NEWS", left.centerx, left.y + 12, PALETTE["ui_gold"], size="sm", center=True)
            news = self.api_data["news"] or [{"title": "UPDATE", "body": msg} for msg in NEWS]
            for i, item in enumerate(news[:4]):
                self.assets.draw_text(self.canvas, str(item.get("title", "UPDATE"))[:26], left.x + 8, left.y + 31 + i * 28, PALETTE["ui_accent"], size="sm")
                self.assets.draw_text(self.canvas, str(item.get("body", ""))[:32], left.x + 8, left.y + 43 + i * 28, PALETTE["muted"], size="sm")
            self.assets.draw_text(self.canvas, "RANKED LEADERS", right.centerx, right.y + 12, PALETTE["ui_accent"], size="sm", center=True)
            leaders = self.api_data["leaderboard"] or [{"username": self.settings.nickname, "rating": profile["rating"]}]
            for i, row in enumerate(leaders[:4]):
                self.assets.draw_text(self.canvas, f"{i+1}. {str(row.get('username','AGENT'))[:12]}", right.x + 9, right.y + 31 + i * 16, PALETTE["white"], size="sm")
                self.assets.draw_text(self.canvas, f"{int(row.get('rating',1000))} RP", right.right - 8, right.y + 31 + i * 16, PALETTE["ui_gold"], size="sm", right=True)
            tournaments = self.api_data["tournaments"]
            tournament = tournaments[0] if tournaments else {"title": "NO OPEN TOURNAMENT"}
            self.assets.draw_text(self.canvas, str(tournament.get("title", "ARENA CUP"))[:25], right.x + 8, right.y + 101, PALETTE["ui_purple"], size="sm")
            join = pygame.Rect(right.x + 8, right.y + 117, right.w - 16, 20)
            self._draw_button(join, "JOIN TOURNAMENT", accent=PALETTE["ui_green"], mx=mx, my=my, text_size="sm")
            self.ui_buttons.append((join, "tournament_join"))

        back = pygame.Rect(24, 230, 110, 23)
        refresh = pygame.Rect(INTERNAL_W - 134, 230, 110, 23)
        self._draw_button(back, "MAIN MENU", accent=PALETTE["ui_red"], mx=mx, my=my, text_size="sm")
        self._draw_button(refresh, "REFRESH", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
        self.ui_buttons.extend([(back, "back"), (refresh, "profile_refresh")])
        footer = self.api_last_error or ("Online account connected" if IS_WEB and self.api_profile_ready else "Web account sync is available in browser")
        self.assets.draw_text(self.canvas, footer[:72], INTERNAL_W // 2, 260, PALETTE["muted"], size="sm", center=True)

    def _draw_start_submenu(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self._draw_title_header()
        self.ui_buttons = []
        items = [
            ("SINGLEPLAYER", "goto_sp", PALETTE["ui_green"]),
            ("MULTIPLAYER", "goto_mp", PALETTE["ui_accent"]),
            ("LEVEL EDITOR", "goto_editor", PALETTE["ui_purple"]),
            ("BACK", "back", PALETTE["muted"]),
        ]
        for idx, (lbl, act, col) in enumerate(items):
            r = pygame.Rect(INTERNAL_W // 2 - 95, 76 + idx * 32, 190, 26)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx), accent=col, mx=mx, my=my, anim_idx=idx)
            self.ui_buttons.append((r, act))
        self._draw_top_fullscreen_btn(mx, my)
        self._draw_credits_footer()

    def _draw_sp_select(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "SINGLEPLAYER - JUNGLE, SEA & MI3 CAMPAIGN", INTERNAL_W // 2, 14, PALETTE["ui_green"], size="md", center=True)
        levels = self._all_sp_levels()
        self.ui_buttons = []

        vis_count = 5
        start_i = max(0, min(self.sp_scroll, max(0, len(levels) - vis_count)))
        visible = levels[start_i:start_i + vis_count]
        for row_i, lvl in enumerate(visible):
            real_idx = start_i + row_i
            r = pygame.Rect(34, 34 + row_i * 33, INTERNAL_W - 68, 27)
            hovered = self._draw_button(
                r, f"{lvl['name']} ({len(lvl['rooms'])} ROOMS)",
                selected=(self.menu_cursor == row_i), accent=PALETTE["ui_green"], mx=mx, my=my, anim_idx=row_i,
            )
            if hovered:
                self.menu_cursor = row_i
            self.ui_buttons.append((r, f"play_sp_{real_idx}"))

        sel_idx = min(len(levels) - 1, start_i + (self.menu_cursor % max(1, len(visible))))
        self.assets.draw_text(self.canvas, levels[sel_idx].get("desc", ""), INTERNAL_W // 2, 212, PALETTE["ui_gold"], size="sm", center=True)

        if len(levels) > vis_count:
            r_up = pygame.Rect(68, 232, 86, 24)
            self._draw_button(r_up, "<< PREV", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm", anim_idx=5)
            self.ui_buttons.append((r_up, "sp_prev"))
            r_dn = pygame.Rect(326, 232, 86, 24)
            self._draw_button(r_dn, "NEXT >>", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm", anim_idx=5)
            self.ui_buttons.append((r_dn, "sp_next"))

        r_back = pygame.Rect(INTERNAL_W // 2 - 58, 232, 116, 24)
        self._draw_button(r_back, "BACK", accent=PALETTE["muted"], mx=mx, my=my, anim_idx=6)
        self.ui_buttons.append((r_back, "back"))
        self._draw_top_fullscreen_btn(mx, my)

    def _draw_mp_menu(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "MULTIPLAYER - MINI MILITIA ROOMS & MODES", INTERNAL_W // 2, 14, PALETTE["ui_accent"], size="md", center=True)
        self.assets.draw_text(self.canvas, "8 UNIQUE HEROES | FLYING BOTS | CUSTOM MODES & TIMERS", INTERNAL_W // 2, 28, PALETTE["ui_gold"], size="sm", center=True)

        self.ui_buttons = []
        r_nick = pygame.Rect(18, 42, 146, 24)
        nick_lbl = f"USER: {self.settings.nickname}_" if self.editing_nick else f"USER: {self.settings.nickname}"
        self._draw_button(r_nick, nick_lbl, selected=self.editing_nick, accent=PALETTE["ui_gold"], mx=mx, my=my, text_size="sm", anim_idx=0)
        self.ui_buttons.append((r_nick, "edit_nick"))

        if self.mp_random_char:
            char_lbl = "HERO: RANDOM"
            ccol = PALETTE["ui_purple"]
        else:
            cspec = PLAYER_CHARACTERS[self.settings.color_idx % len(PLAYER_CHARACTERS)]
            char_lbl = f"HERO: {cspec['name']}"
            ccol = cspec["color"]
        r_col = pygame.Rect(170, 42, 154, 24)
        self._draw_button(r_col, char_lbl, accent=ccol, mx=mx, my=my, text_size="sm", anim_idx=0)
        self.ui_buttons.append((r_col, "cycle_color"))

        r_diff = pygame.Rect(330, 42, 132, 24)
        self._draw_button(
            r_diff, f"BOTS: {self.mp_bot_diff.upper()}",
            accent=PALETTE["ui_green"] if self.mp_bot_diff == "easy" else PALETTE["ui_red"],
            mx=mx, my=my, text_size="sm", anim_idx=0,
        )
        self.ui_buttons.append((r_diff, "toggle_bot_diff"))

        maps = self._all_mp_maps()
        cur_m = maps[self.mp_map_index % len(maps)]["name"].split("(")[0].strip()
        mode_nm = MP_MODE_BY_ID.get(self.mp_game_mode, MP_GAME_MODES[0])["name"]

        actions = [
            ("CREATE ROOM (GLOBAL CODE)", "mp_create", PALETTE["ui_green"]),
            ("JOIN ROOM (ENTER CODE)", "mp_goto_join", PALETTE["ui_accent"]),
            (f"SOLO ARENA: {cur_m[:14]}", "mp_skirmish", PALETTE["ui_purple"]),
            (f"SOLO MAP / MODE ({mode_nm[:8]})", "skirmish_map", PALETTE["ui_gold"]),
            ("BACK", "back", PALETTE["muted"]),
        ]
        for idx, (lbl, act, col) in enumerate(actions):
            r = pygame.Rect(INTERNAL_W // 2 - 134, 76 + idx * 35, 268, 27)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx + 3), accent=col, mx=mx, my=my, anim_idx=idx + 1)
            self.ui_buttons.append((r, act))
        self._draw_top_fullscreen_btn(mx, my)

    def _draw_mp_join(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "JOIN MULTIPLAYER ROOM", INTERNAL_W // 2, 16, PALETTE["ui_accent"], size="lg", center=True)
        self.assets.draw_text(self.canvas, f"JOINING AS '{self.settings.nickname}' - TAP 5-CHAR ROOM CODE:", INTERNAL_W // 2, 36, PALETTE["ui_gold"], size="sm", center=True)

        box = pygame.Rect(INTERNAL_W // 2 - 90, 48, 180, 32)
        pygame.draw.rect(self.canvas, (10, 14, 24), box, border_radius=4)
        pygame.draw.rect(self.canvas, PALETTE["ui_accent"], box, 2, border_radius=4)
        shown = self.join_code_input + ("_" if int(self.bg_time * 3) % 2 == 0 and len(self.join_code_input) < 6 else "")
        self.assets.draw_text(self.canvas, shown or "CODE...", box.centerx, box.centery, PALETTE["ui_gold"], size="lg", center=True)

        self.ui_buttons = []
        chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        cols = 8
        start_x = INTERNAL_W // 2 - (cols * 30) // 2
        for i, ch in enumerate(chars):
            rx = start_x + (i % cols) * 30
            ry = 90 + (i // cols) * 26
            r = pygame.Rect(rx, ry, 26, 22)
            self._draw_button(r, ch, accent=PALETTE["ui_accent"], mx=mx, my=my, anim_idx=i // 8)
            self.ui_buttons.append((r, f"pad_{ch}"))

        r_del = pygame.Rect(82, 210, 92, 28)
        self._draw_button(r_del, "CLEAR/DEL", accent=PALETTE["ui_red"], mx=mx, my=my, anim_idx=4)
        self.ui_buttons.append((r_del, "pad_DEL"))

        r_go = pygame.Rect(184, 210, 124, 28)
        self._draw_button(r_go, "JOIN ROOM >>", accent=PALETTE["ui_green"], mx=mx, my=my, anim_idx=4)
        self.ui_buttons.append((r_go, "pad_GO"))

        r_back = pygame.Rect(318, 210, 80, 28)
        self._draw_button(r_back, "BACK", accent=PALETTE["muted"], mx=mx, my=my, anim_idx=4)
        self.ui_buttons.append((r_back, "back"))
        self._draw_top_fullscreen_btn(mx, my)

    def _draw_mp_lobby(self, mx, my):
        """Mini Militia Room Lobby:
        - 8 Non-Matching Characters (`<`, `>`, `RND`) with live animated preview!
        - Host Transfer (`MAKE HOST` button on any other human player's card!).
        - Host Game Mode, Match Timer, Lives & Flying Bots customizer bar!
        - Live 5-Map Voting!
        """
        self._draw_menu_backdrop(1.0 / 60.0)
        self.ui_buttons = []

        # Row 1 (y = 4..23): Room Code + Character Picker + Fullscreen
        cbox = pygame.Rect(8, 4, 166, 19)
        pygame.draw.rect(self.canvas, (14, 22, 38), cbox, border_radius=3)
        pygame.draw.rect(self.canvas, PALETTE["ui_gold"], cbox, 1, border_radius=3)
        self.assets.draw_text(self.canvas, f"CODE: {self.net.room_code}", cbox.x + 6, cbox.centery, PALETTE["ui_gold"], size="sm")
        if IS_WEB:
            r_copy = pygame.Rect(cbox.right - 44, cbox.y + 2, 40, 15)
            self._draw_button(r_copy, "COPY", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
            self.ui_buttons.append((r_copy, "lobby_copy"))

        # Unique Character Selector (`<`, `HERO: NAME`, `>`, `RND`)
        my_cspec = PLAYER_CHARACTERS[max(0, self.net.my_char_idx) % len(PLAYER_CHARACTERS)]
        r_cprev = pygame.Rect(180, 4, 20, 19)
        self._draw_button(r_cprev, "<", accent=my_cspec["color"], mx=mx, my=my, text_size="sm")
        self.ui_buttons.append((r_cprev, "lobby_char_prev"))

        c_pill = pygame.Rect(202, 4, 150, 19)
        pygame.draw.rect(self.canvas, (14, 20, 34), c_pill, border_radius=3)
        pygame.draw.rect(self.canvas, my_cspec["color"], c_pill, 1, border_radius=3)
        self.assets.draw_text(
            self.canvas,
            f"HERO: {my_cspec['name']} ({my_cspec['role'].split()[0]})",
            c_pill.centerx,
            c_pill.centery,
            my_cspec["color"],
            size="sm",
            center=True,
        )

        r_cnext = pygame.Rect(354, 4, 20, 19)
        self._draw_button(r_cnext, ">", accent=my_cspec["color"], mx=mx, my=my, text_size="sm")
        self.ui_buttons.append((r_cnext, "lobby_char_next"))

        r_crnd = pygame.Rect(377, 4, 44, 19)
        self._draw_button(r_crnd, "RAND", accent=PALETTE["ui_purple"], mx=mx, my=my, text_size="sm")
        self.ui_buttons.append((r_crnd, "lobby_char_rnd"))

        self._draw_top_fullscreen_btn(mx, my, x=428, y=4, label="FULL")

        # Row 2 (y = 26..45): Host Match Customizer Bar (Mode, Timer, Lives, Bots, AI Diff)
        mode_spec = MP_MODE_BY_ID.get(self.net.game_mode, MP_GAME_MODES[0])
        dur_m, dur_s = self.net.duration // 60, self.net.duration % 60
        lv_label = "INF" if (self.net.game_mode == "brawl" or self.net.lives <= 0) else str(self.net.lives)

        rule_items = [
            (f"MODE:{mode_spec['name'][:10]}", "lobby_mode", 128, PALETTE["ui_green"]),
            (f"TIME:{dur_m}:{dur_s:02d}", "lobby_time", 84, PALETTE["ui_gold"]),
            (f"LIVES:{lv_label}", "lobby_lives", 82, PALETTE["ui_accent"]),
            (f"BOTS:{self.net.bot_count}", "lobby_bots", 74, PALETTE["ui_purple"]),
            (f"AI:{self.net.bot_diff.upper()[:4]}", "toggle_bot_diff", 80, PALETTE["ui_green"] if self.net.bot_diff == "easy" else PALETTE["ui_red"]),
        ]
        rx = 8
        for idx, (lbl, act, rw, col) in enumerate(rule_items):
            rr = pygame.Rect(rx, 26, rw, 19)
            self._draw_button(rr, lbl, accent=col, mx=mx, my=my, text_size="sm", anim_idx=idx)
            if self.net.is_host:
                self.ui_buttons.append((rr, act))
            rx += rw + 4

        # Left Column (y = 50..205): Connected Players Roster + Character Avatar + `[MAKE HOST]`
        self.assets.draw_text(self.canvas, "PLAYERS (UNIQUE HEROES):", 10, 52, PALETTE["muted"], size="sm")
        maps = self._all_mp_maps()
        for slot in range(4):
            ry = 60 + slot * 36
            sbox = pygame.Rect(8, ry, 224, 33)
            pygame.draw.rect(self.canvas, (15, 20, 32), sbox, border_radius=3)
            pinfo = self.net.players.get(slot)
            if pinfo:
                c_idx = int(pinfo.get("char_idx", pinfo.get("color_idx", slot))) % len(PLAYER_CHARACTERS)
                cspec = PLAYER_CHARACTERS[c_idx]
                pcol = cspec["color"]
                pygame.draw.rect(self.canvas, pcol, sbox, 2 if slot == self.net.my_slot else 1, border_radius=3)

                # Mini animated character sprite inside slot card!
                pack = self.assets.get_agent_frames(c_idx)
                spr = pack["r"]["idle"][int(self.bg_time * 2.4) % len(pack["r"]["idle"])]
                self.canvas.blit(spr, (sbox.x + 4, sbox.y + 5))

                tag = "*HOST" if slot == self.net.host_slot else ("YOU" if slot == self.net.my_slot else pinfo.get("colo", "EDGE"))
                self.assets.draw_text(self.canvas, f"P{slot + 1} {pinfo['name']} [{tag}]", sbox.x + 25, sbox.y + 9, pcol, size="sm")
                v_m = maps[int(pinfo.get("vote", 0)) % len(maps)]["name"].split("(")[0].strip()[:10]
                self.assets.draw_text(self.canvas, f"{cspec['name']} | V:{v_m}", sbox.x + 25, sbox.y + 22, PALETTE["ui_gold"], size="sm")

                # Host can transfer host crown to any other human player in the room!
                if self.net.is_host and slot != self.net.my_slot:
                    r_crown = pygame.Rect(sbox.right - 56, sbox.y + 7, 52, 19)
                    self._draw_button(r_crown, "HOST+", accent=PALETTE["ui_gold"], mx=mx, my=my, text_size="sm")
                    self.ui_buttons.append((r_crown, f"give_host_{slot}"))
            else:
                pygame.draw.rect(self.canvas, (42, 52, 72), sbox, 1, border_radius=3)
                human_cnt = len(self.net.players)
                empty_before = sum(1 for s_i in range(slot) if s_i not in self.net.players)
                lbl = (
                    f"P{slot + 1}: FLYING BOT ({self.net.bot_diff.upper()})"
                    if empty_before < self.net.bot_count and human_cnt + empty_before < 4
                    else f"P{slot + 1}: OPEN (JOIN CODE {self.net.room_code})"
                )
                self.assets.draw_text(self.canvas, lbl, sbox.x + 8, sbox.centery, PALETTE["muted"], size="sm")

        # Right Column (y = 50..205): Live 5-Map Voting List
        self.assets.draw_text(self.canvas, "CLICK MAP TO VOTE:", 240, 52, PALETTE["ui_gold"], size="sm")
        for m_i, mp in enumerate(maps[:5]):
            ry = 60 + m_i * 28
            r_vote = pygame.Rect(238, ry, 234, 24)
            v_cnt = int(self.net.votes.get(str(m_i), 0))
            is_winning = (m_i == (self.net.map_idx % len(maps)))
            my_pick = (m_i == self.net.my_vote)
            short_m = mp["name"].split("(")[0].strip()[:18]
            badge = f" [{v_cnt}V]" if v_cnt > 0 else ""
            prefix = "> " if is_winning else ("+ " if my_pick else "")
            acc = PALETTE["ui_green"] if is_winning else (PALETTE["ui_gold"] if my_pick else PALETTE["ui_accent"])
            self._draw_button(r_vote, f"{prefix}{short_m}{badge}", selected=my_pick, accent=acc, mx=mx, my=my, text_size="sm", anim_idx=m_i)
            self.ui_buttons.append((r_vote, f"vote_map_{m_i}"))

        # Status / Error / Toast Line
        win_name = maps[self.net.map_idx % len(maps)]["name"].split("(")[0].strip()[:15]
        if self.net.room_error:
            st_line, st_col = self.net.room_error, PALETTE["ui_red"]
        elif self.net.toast_timer > 0 and self.net.toast_text:
            st_line, st_col = f"{self.net.toast_text}  |  MAP: {win_name}", PALETTE["ui_gold"]
        else:
            st_line, st_col = f"{self.net.status_text} | MAP: {win_name}", PALETTE["ui_green"]
        self.assets.draw_text(self.canvas, st_line, INTERNAL_W // 2, 215, st_col, size="sm", center=True)

        if self.net.is_host and not self.net.room_error:
            r_go = pygame.Rect(68, 229, 202, 30)
            self._draw_button(r_go, "START VOTED MATCH >>", selected=True, accent=PALETTE["ui_green"], mx=mx, my=my, anim_idx=5)
            self.ui_buttons.append((r_go, "lobby_launch"))
        elif not self.net.room_error:
            self.assets.draw_text(self.canvas, "PICK HERO & VOTE - WAITING FOR HOST...", 164, 244, PALETTE["ui_gold"], size="sm", center=True)

        r_leave = pygame.Rect(286, 229, 122, 30)
        self._draw_button(r_leave, "LEAVE ROOM", accent=PALETTE["ui_red"], mx=mx, my=my, anim_idx=5)
        self.ui_buttons.append((r_leave, "back"))

    def _draw_options_menu(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "CONTROLS & OPTIONS", INTERNAL_W // 2, 12, PALETTE["ui_gold"], size="md", center=True)
        self.options_buttons = []

        for idx, (act_id, label) in enumerate(KEYBIND_LABELS):
            col_i = idx % 2
            row_i = idx // 2
            bx = 8 + col_i * 232
            by = 28 + row_i * 18
            r = pygame.Rect(bx, by, 224, 16)
            waiting = (self.awaiting_rebind_key == act_id)
            hovered = (not self.touch.is_mobile_active()) and r.collidepoint(mx, my)
            bg = (70, 52, 18) if waiting else ((26, 42, 64) if hovered else (16, 20, 33))
            border = PALETTE["ui_gold"] if waiting else (PALETTE["ui_accent"] if hovered else PALETTE["ui_border"])
            pygame.draw.rect(self.canvas, bg, r, border_radius=2)
            pygame.draw.rect(self.canvas, border, r, 1, border_radius=2)
            self.assets.draw_text(self.canvas, label, r.x + 6, r.y + 9, PALETTE["white"], size="sm")
            ktxt = "PRESS KEY..." if waiting else f"[{self.settings.key_name(act_id)}]"
            self.assets.draw_text(self.canvas, ktxt, r.right - 6, r.y + 9, PALETTE["ui_gold"] if waiting else PALETTE["ui_accent"], size="sm", right=True)
            self.options_buttons.append((r, f"rebind_{act_id}"))

        toggles = [
            (f"SFX:{int(self.settings.sfx_volume * 100)}%", "opt_sfx", 72),
            (f"MUS:{int(self.settings.music_volume * 100)}%", "opt_music", 72),
            (f"SHAKE:{'ON' if self.settings.screen_shake else 'OFF'}", "opt_shake", 76),
            (f"AIM:{'MOUSE' if self.settings.mouse_aim else 'KEYS'}", "opt_mouse", 80),
            (f"VFX:{'MED' if self.settings.particles_high else 'CLEAN'}", "opt_particles", 76),
            (f"TOUCH:{self.settings.touch_mode.upper()}", "opt_touch", 76),
        ]
        for idx, (lbl, act, _tw) in enumerate(toggles):
            row_i, col_i = divmod(idx, 3)
            r = pygame.Rect(8 + col_i * 156, 176 + row_i * 24, 148, 20)
            self._draw_button(r, lbl, accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
            self.options_buttons.append((r, act))

        r_medit = pygame.Rect(8, 232, 154, 25)
        self._draw_button(r_medit, "MOBILE HUD EDITOR", accent=PALETTE["ui_purple"], mx=mx, my=my, text_size="sm")
        self.options_buttons.append((r_medit, "goto_touch_editor"))

        r_reset = pygame.Rect(170, 232, 140, 25)
        self._draw_button(r_reset, "RESET DEFAULTS", accent=PALETTE["ui_red"], mx=mx, my=my, text_size="sm")
        self.options_buttons.append((r_reset, "opt_reset"))

        r_back = pygame.Rect(318, 232, 154, 25)
        self._draw_button(r_back, "SAVE & BACK", accent=PALETTE["ui_green"], mx=mx, my=my)
        self.options_buttons.append((r_back, "back"))

        fs_r = self.touch.draw_fullscreen_badge(self.canvas, self.assets, INTERNAL_W - 48, 3, 42, 17, mx=mx, my=my, label="FULL")
        if not IS_WEB:
            self.options_buttons.append((fs_r, "toggle_fullscreen"))
        self.ui_buttons = self.options_buttons

    def _draw_pause_overlay(self, mx, my):
        p = self._overlay_ease(0.20)
        ov = pygame.Surface((INTERNAL_W, INTERNAL_H), pygame.SRCALPHA)
        ov.fill((8, 10, 18, int(190 * p)))
        self.canvas.blit(ov, (0, 0))
        dy = int(round((1.0 - p) * 14))
        self.assets.draw_text(self.canvas, "GAME PAUSED", INTERNAL_W // 2, 46 - dy, PALETTE["ui_accent"], size="lg", center=True)

        self.ui_buttons = []
        items = [
            ("RESUME", "resume", PALETTE["ui_green"]),
            ("OPTIONS / MOBILE HUD", "goto_options", PALETTE["ui_gold"]),
            ("RESTART / ROOM", "restart", PALETTE["ui_accent"]),
            ("MAIN MENU", "quit_to_menu", PALETTE["ui_red"]),
        ]
        for idx, (lbl, act, col) in enumerate(items):
            r = pygame.Rect(INTERNAL_W // 2 - 102, 78 + idx * 35 + dy, 204, 27)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx), accent=col, mx=mx, my=my, anim_idx=idx)
            self.ui_buttons.append((r, act))
        self._draw_top_fullscreen_btn(mx, my)

    def _draw_match_over_overlay(self, mx, my):
        p = self._overlay_ease(0.24)
        ov = pygame.Surface((INTERNAL_W, INTERNAL_H), pygame.SRCALPHA)
        ov.fill((8, 10, 18, int(208 * p)))
        self.canvas.blit(ov, (0, 0))
        dy = int(round((1.0 - p) * 14))

        la = self.world.local_agent
        self.ui_buttons = []

        if self.world.mode == "multiplayer":
            self.assets.draw_text(self.canvas, f"WINNER: {self.world.winner_name}!", INTERNAL_W // 2, 22 - dy, PALETTE["ui_gold"], size="lg", center=True)
            mode_nm = MP_MODE_BY_ID.get(self.world.game_mode, MP_GAME_MODES[0])["name"]
            if self.net.active:
                ret_s = max(0, int(math.ceil(self.world.post_match_timer)))
                sub = f"{mode_nm} SCOREBOARD  |  BACK TO ROOM IN {ret_s}s..."
            else:
                sub = f"MINI MILITIA {mode_nm} FINAL SCOREBOARD"
            self.assets.draw_text(self.canvas, sub, INTERNAL_W // 2, 42 - dy, PALETTE["ui_accent"], size="sm", center=True)

            ranked = sorted(self.world.agents.values(), key=lambda a: (a.score, a.kills, a.lives), reverse=True)
            for idx, ag in enumerate(ranked[:4]):
                ry = 58 + idx * 29 + dy
                box = pygame.Rect(52, ry, INTERNAL_W - 104, 25)
                pygame.draw.rect(self.canvas, (16, 22, 36), box, border_radius=3)
                pygame.draw.rect(self.canvas, ag.color, box, 2 if idx == 0 else 1, border_radius=3)
                pack = self.assets.get_agent_frames(ag.char_idx)
                self.canvas.blit(pack["r"]["idle"][0], (box.x + 5, box.y + 1))
                self.assets.draw_text(self.canvas, f"#{idx + 1} {ag.name}", box.x + 26, box.centery, ag.color, size="md")
                lv_txt = "INF" if self.world.unlimited_lives else str(ag.lives)
                self.assets.draw_text(
                    self.canvas,
                    f"SCORE: {ag.score}   K:{ag.kills}   D:{ag.deaths}   L:{lv_txt}",
                    box.right - 10,
                    box.centery,
                    PALETTE["white"],
                    size="sm",
                    right=True,
                )

            bx = 58
            if self.net.active:
                r_lob = pygame.Rect(bx, 192 + dy, 184, 30)
                self._draw_button(r_lob, "ROOM MENU NOW >>", selected=True, accent=PALETTE["ui_green"], mx=mx, my=my)
                self.ui_buttons.append((r_lob, "back_to_lobby"))
                bx += 194
            else:
                r_re = pygame.Rect(bx, 192 + dy, 184, 30)
                self._draw_button(r_re, "PLAY AGAIN", selected=True, accent=PALETTE["ui_green"], mx=mx, my=my)
                self.ui_buttons.append((r_re, "restart"))
                bx += 194

            r_menu = pygame.Rect(bx, 192 + dy, 170, 30)
            self._draw_button(r_menu, "MAIN MENU", accent=PALETTE["ui_red"], mx=mx, my=my)
            self.ui_buttons.append((r_menu, "quit_to_menu"))
            return

        headline = "MISSION ACCOMPLISHED!" if self.world.victory else "AGENT ELIMINATED"
        hcol = PALETTE["ui_green"] if self.world.victory else PALETTE["ui_red"]
        self.assets.draw_text(self.canvas, headline, INTERNAL_W // 2, 58 - dy, hcol, size="lg", center=True)
        if la:
            stats = f"SCORE: {la.score}   |   KILLS: {la.kills}   |   LIVES LEFT: {la.lives}"
            self.assets.draw_text(self.canvas, stats, INTERNAL_W // 2, 88 - dy, PALETTE["white"], size="md", center=True)

        y0 = 118 + dy
        if self.world.mode == "singleplayer" and self.world.victory:
            r_next = pygame.Rect(INTERNAL_W // 2 - 95, y0, 190, 28)
            self._draw_button(r_next, "NEXT MISSION >>", selected=True, accent=PALETTE["ui_green"], mx=mx, my=my)
            self.ui_buttons.append((r_next, "next_mission"))
            y0 += 36

        r_re = pygame.Rect(INTERNAL_W // 2 - 95, y0, 190, 28)
        self._draw_button(r_re, "PLAY AGAIN", accent=PALETTE["ui_accent"], mx=mx, my=my)
        self.ui_buttons.append((r_re, "restart"))
        y0 += 36

        r_menu = pygame.Rect(INTERNAL_W // 2 - 95, y0, 190, 28)
        self._draw_button(r_menu, "BACK TO EDITOR" if self.world.mode == "editor_test" else "MAIN MENU", accent=PALETTE["ui_red"], mx=mx, my=my)
        self.ui_buttons.append((r_menu, "quit_to_menu"))

    async def run(self):
        last_t = time.perf_counter()
        while self.running:
            if IS_WEB:
                now = time.perf_counter()
                raw_dt = now - last_t
                last_t = now
            else:
                # Keep rendering uncapped; only the simulation uses FIXED_DT.
                raw_dt = self.clock.tick() / 1000.0

            if raw_dt > 0.001:
                inst_fps = 1.0 / raw_dt
                self.fps_ema = self.fps_ema * 0.90 + inst_fps * 0.10
            steps, self.sim_accumulator = consume_fixed_steps(self.sim_accumulator, raw_dt, FIXED_DT)

            mx, my = self._screen_to_canvas(pygame.mouse.get_pos())
            self.handle_events(mx, my)
            if not self.running:
                break
            updated = False
            for _ in range(steps):
                self.update(FIXED_DT, mx, my)
                updated = True
                # KEYDOWN/KEYUP edges are applied once even when one render frame
                # has several fixed simulation steps.
                self.just_pressed_actions.clear()
                self.just_released_actions.clear()
                if not self.running:
                    break
            if not updated:
                self._last_dt = FIXED_DT
            self.draw(mx, my, min(1.0, self.sim_accumulator / FIXED_DT))
            await asyncio.sleep(0)
        self.net.leave_room()
        pygame.quit()


async def main():
    game = LutuputuGame()
    await game.run()


if __name__ == "__main__":
    asyncio.run(main())
