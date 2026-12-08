# /// script
# dependencies = [
#  "pygame-ce",
# ]
# ///
"""Lutuputu Gun Game — Pygbag & Desktop Async Main Loop, Menus, Keybind Options, Map Voting Lobby & Gameplay."""
import asyncio
import copy
import math
import random
import time
import pygame

from src.config import (
    GAME_TITLE,
    GAME_SUBTITLE,
    INTERNAL_W,
    INTERNAL_H,
    WINDOW_W,
    WINDOW_H,
    FPS,
    IS_WEB,
    PALETTE,
    PLAYER_COLORS,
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

CREDITS_TEXT = "Developed by Omio Kun & Shahriar Khadem"


class LutuputuGame:
    """Top-level game state machine driving Menu, Options, Singleplayer, Mini-Militia Multiplayer & Level Editor."""

    def __init__(self):
        pygame.init()
        pygame.display.set_caption(f"{GAME_TITLE} — {GAME_SUBTITLE}")
        self.screen = pygame.display.set_mode((WINDOW_W, WINDOW_H))
        pygame.mouse.set_visible(False)  # Replaced by ultra-visible Neon Tactical Crosshair Cursor!
        self.canvas = pygame.Surface((INTERNAL_W, INTERNAL_H))
        self.shake_buf = pygame.Surface((WINDOW_W, WINDOW_H))
        self.clock = pygame.time.Clock()
        self.fps_ema = 60.0

        self.settings = Settings()
        self.assets = AssetBank()
        self.audio = SoundManager(self.settings)
        self.vfx = VFXManager(self.settings)
        self.net = RoomNetworkManager()
        self.editor = LevelEditor(self.assets, self.audio)

        self.running = True
        self.state = "main_menu"
        self.prev_state_for_options = "main_menu"
        self.menu_cursor = 0
        self.bg_time = 0.0
        self.music_started = False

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
        self.mp_bot_diff = "easy"  # Easy fun bots by default!
        self.join_code_input = ""
        self.editing_nick = False
        self.exit_banner_timer = 0.0

        self.world = None
        self.mouse_world_moved_timer = 0.0
        self.last_mouse_pos = (INTERNAL_W // 2, INTERNAL_H // 2)

        self.just_pressed_actions = set()
        self.just_released_actions = set()

    def _screen_to_canvas(self, pos):
        sw, sh = self.screen.get_size()
        return (int(pos[0] * INTERNAL_W / max(1, sw)), int(pos[1] * INTERNAL_H / max(1, sh)))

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
        self.world = CombatWorld(lvl, "singleplayer", self.settings, self.assets, self.audio, self.vfx, local_slot=0, bot_difficulty=self.mp_bot_diff)
        _, col = PLAYER_COLORS[self.settings.color_idx % len(PLAYER_COLORS)]
        self.world.add_agent(0, self.settings.nickname, col, lives=DEFAULT_SP_LIVES)
        self.state = "playing"

    def start_editor_test(self):
        lvl = self.editor.get_playable_copy()
        self.vfx.clear()
        self.world = CombatWorld(lvl, "editor_test", self.settings, self.assets, self.audio, self.vfx, local_slot=0, bot_difficulty=self.mp_bot_diff)
        _, col = PLAYER_COLORS[self.settings.color_idx % len(PLAYER_COLORS)]
        ag = self.world.add_agent(0, self.settings.nickname, col, lives=DEFAULT_SP_LIVES)
        ag.unlock_all_powers()
        self.state = "playing"

    def start_quick_skirmish(self):
        maps = self._all_mp_maps()
        lvl = copy.deepcopy(maps[self.mp_map_index % len(maps)])
        self.vfx.clear()
        self.net.close()
        self.world = CombatWorld(lvl, "multiplayer", self.settings, self.assets, self.audio, self.vfx, local_slot=0, bot_difficulty=self.mp_bot_diff)
        _, my_col = PLAYER_COLORS[self.settings.color_idx % len(PLAYER_COLORS)]
        self.world.add_agent(0, self.settings.nickname, my_col, lives=DEFAULT_MP_LIVES, is_bot=False)
        bot_names = ["VIPER", "COBRA", "FALCON"]
        for b_i in range(max(1, self.mp_bot_count)):
            slot = b_i + 1
            _, bcol = PLAYER_COLORS[(self.settings.color_idx + slot) % len(PLAYER_COLORS)]
            self.world.add_agent(slot, bot_names[b_i % 3], bcol, lives=DEFAULT_MP_LIVES, is_bot=True)
        self.state = "playing"

    def start_networked_match(self, payload):
        maps = self._all_mp_maps()
        m_idx = int(payload.get("map_idx", 0)) % len(maps)
        b_diff = payload.get("bot_diff", self.mp_bot_diff)
        lvl = copy.deepcopy(maps[m_idx])
        self.vfx.clear()
        my_slot = max(0, self.net.my_slot)
        self.world = CombatWorld(lvl, "multiplayer", self.settings, self.assets, self.audio, self.vfx, local_slot=my_slot, bot_difficulty=b_diff)
        for entry in payload.get("roster", []):
            slot = int(entry["slot"])
            c_idx = int(entry.get("color_idx", slot)) % len(PLAYER_COLORS)
            _, col = PLAYER_COLORS[c_idx]
            is_bot = bool(entry.get("is_bot", False))
            is_remote = (slot != my_slot) and not (self.net.is_host and is_bot)
            self.world.add_agent(
                slot,
                entry.get("name", f"AGENT{slot + 1}"),
                col,
                lives=DEFAULT_MP_LIVES,
                is_bot=(self.net.is_host and is_bot),
                is_remote=is_remote,
            )
        self.state = "playing"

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
            em[1] -= em[2] * dt
            em[0] += math.sin(self.bg_time * 2.0 + em[1] * 0.05) * 8.0 * dt
            if em[1] < -4:
                em[1] = INTERNAL_H + 4
                em[0] = random.uniform(0, INTERNAL_W)
            col = (0, 215, 255) if int(em[0]) % 2 == 0 else (255, 150, 50)
            self.canvas.fill(col, (int(em[0]), int(em[1]), int(em[3]), int(em[3])))

    def _draw_button(self, rect, label, selected=False, accent=None, mx=-1, my=-1, text_size="md"):
        hovered = rect.collidepoint(mx, my)
        hi = selected or hovered
        acc = accent or PALETTE["ui_accent"]
        bg = (26, 44, 68) if hi else PALETTE["ui_panel"]
        pygame.draw.rect(self.canvas, bg, rect, border_radius=3)
        pygame.draw.rect(self.canvas, acc if hi else PALETTE["ui_border"], rect, 2 if hi else 1, border_radius=3)
        txt_col = acc if hi else PALETTE["white"]
        self.assets.draw_text(self.canvas, label, rect.centerx, rect.centery, txt_col, size=text_size, center=True)
        return hovered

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
        use_mouse = self.settings.mouse_aim and (self.mouse_world_moved_timer > 0 or mbtns[0])
        if use_mouse and self.world and self.world.local_agent:
            la = self.world.local_agent
            wx = mx + self.world.cam_x
            wy = my + self.world.cam_y
            aim_ang = math.atan2(wy - la.cy, wx - la.cx)

        return {
            "left": left,
            "right": right,
            "up": up,
            "down": down,
            "crawl_pressed": "crawl" in self.just_pressed_actions,
            "crawl_held": keys[kb["crawl"]],
            "crawl_released": "crawl" in self.just_released_actions,
            "jump_pressed": "jump" in self.just_pressed_actions,
            "jump_released": "jump" in self.just_released_actions,
            "jetpack": keys[kb["jetpack"]] or (self.settings.mouse_aim and mbtns[2]),
            "door_pressed": "door" in self.just_pressed_actions,
            "shield_pressed": "shield" in self.just_pressed_actions,
            "use_power": "power" in self.just_pressed_actions,
            "cycle_power": "cycle_power" in self.just_pressed_actions,
            "next_gun": "next_gun" in self.just_pressed_actions,
            "shoot": keys[kb["shoot"]] or (self.settings.mouse_aim and mbtns[0]),
            "mouse_aim_active": use_mouse,
            "aim_angle": aim_ang,
        }

    def handle_events(self, mx, my):
        self.just_pressed_actions.clear()
        self.just_released_actions.clear()
        kb = self.settings.keybinds
        rev_kb = {}
        for act, code in kb.items():
            rev_kb.setdefault(code, []).append(act)

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                self.running = False
                return

            if ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                if not self.music_started:
                    self.music_started = True
                self.audio.start_music()

            if ev.type == pygame.MOUSEMOTION:
                cm = self._screen_to_canvas(ev.pos)
                if cm != self.last_mouse_pos:
                    self.last_mouse_pos = cm
                    self.mouse_world_moved_timer = 2.5

            if self.state == "editor":
                res = self.editor.handle_event(ev, mx, my)
                if res == "test":
                    self.start_editor_test()
                elif res == "menu":
                    self.state = "start_menu"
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
                    self.state = "mp_menu"
                elif ev.key == pygame.K_BACKSPACE:
                    self.join_code_input = self.join_code_input[:-1]
                    self.audio.play("menu_move")
                elif ev.key == pygame.K_RETURN and len(self.join_code_input) >= 4:
                    if not self.settings.nickname:
                        self.settings.nickname = "AGENT"
                    self.net.join_room(self.join_code_input, self.settings.nickname, self.settings.color_idx)
                    self.state = "mp_lobby"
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
                    if ev.key == pygame.K_ESCAPE:
                        if self.world and self.world.mode == "editor_test":
                            self.state = "editor"
                        else:
                            self.state = "paused"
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
                    self.world.local_agent.cycle_weapon(1 if ev.y > 0 else -1)
                elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and self.world and self.world.match_over:
                    self._handle_ui_click(mx, my)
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
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                self._handle_ui_click(mx, my)

    def _handle_ui_click(self, mx, my):
        buttons = self.options_buttons if self.state == "options" else self.ui_buttons
        for rect, action in buttons:
            if rect.collidepoint(mx, my):
                self._trigger_action(action)
                break

    def _go_back(self):
        self.audio.play("menu_move")
        if self.state == "start_menu":
            self.state = "main_menu"
            self.menu_cursor = 0
        elif self.state == "options":
            self.settings.save()
            self.state = self.prev_state_for_options
            self.menu_cursor = 0
        elif self.state in ("sp_select", "mp_menu"):
            self.state = "start_menu"
            self.menu_cursor = 0
        elif self.state in ("mp_join", "mp_lobby"):
            self.net.close()
            self.state = "mp_menu"
            self.menu_cursor = 0
        elif self.state == "paused":
            self.state = "playing"

    def _trigger_action(self, action):
        self.audio.play("menu_select")
        if action == "goto_start":
            self.state = "start_menu"
            self.menu_cursor = 0
        elif action == "goto_options":
            self.prev_state_for_options = self.state
            self.state = "options"
            self.awaiting_rebind_key = None
        elif action == "exit_game":
            if IS_WEB:
                self.exit_banner_timer = 3.0
            else:
                self.running = False
        elif action == "goto_sp":
            self.state = "sp_select"
            self.menu_cursor = 0
            self.sp_scroll = 0
        elif action == "goto_mp":
            self.state = "mp_menu"
            self.menu_cursor = 0
            self.editing_nick = False
        elif action == "goto_editor":
            self.state = "editor"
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
            self.editing_nick = not self.editing_nick
        elif action == "cycle_color":
            self.settings.color_idx = (self.settings.color_idx + 1) % len(PLAYER_COLORS)
            self.settings.save()
        elif action == "toggle_bot_diff":
            self.mp_bot_diff = "normal" if self.mp_bot_diff == "easy" else "easy"
            if self.net.active and self.net.is_host:
                self.net.update_room_config(bot_diff=self.mp_bot_diff)
        elif action == "mp_create":
            if not self.settings.nickname:
                self.settings.nickname = "AGENT"
            self.net.create_room(self.settings.nickname, self.settings.color_idx, self.mp_map_index, self.mp_bot_count, self.mp_bot_diff)
            self.state = "mp_lobby"
            self.menu_cursor = 0
        elif action == "mp_goto_join":
            self.join_code_input = ""
            self.state = "mp_join"
            self.menu_cursor = 0
        elif action == "mp_skirmish":
            self.start_quick_skirmish()
        elif action == "skirmish_map":
            maps = self._all_mp_maps()
            self.mp_map_index = (self.mp_map_index + 1) % len(maps)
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
                except Exception:
                    pass
        elif action == "lobby_launch":
            if self.net.is_host:
                payload = self.net.host_launch_match()
                if payload:
                    self.start_networked_match(payload)
        elif action == "back_to_lobby":
            self.net.return_to_lobby()
            self.state = "mp_lobby"
        elif action.startswith("pad_"):
            ch = action.split("_")[1]
            if ch == "DEL":
                self.join_code_input = self.join_code_input[:-1]
            elif ch == "GO":
                if len(self.join_code_input) >= 4:
                    if not self.settings.nickname:
                        self.settings.nickname = "AGENT"
                    self.net.join_room(self.join_code_input, self.settings.nickname, self.settings.color_idx)
                    self.state = "mp_lobby"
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
        elif action == "opt_reset":
            self.settings.reset_defaults()
            self.audio.update_volumes()
        elif action == "resume":
            self.state = "playing"
        elif action == "restart":
            if self.world:
                if self.world.mode == "singleplayer":
                    self.start_singleplayer(self.sp_index)
                elif self.world.mode == "editor_test":
                    self.start_editor_test()
                elif self.net.active and self.net.is_host:
                    payload = self.net.host_launch_match()
                    if payload:
                        self.start_networked_match(payload)
                else:
                    self.start_quick_skirmish()
        elif action == "next_mission":
            self.start_singleplayer(self.sp_index + 1)
        elif action == "quit_to_menu":
            if self.world and self.world.mode == "editor_test":
                self.state = "editor"
            else:
                self.net.close()
                self.state = "main_menu"
                self.menu_cursor = 0

    def update(self, dt, mx, my):
        self.bg_time += dt
        self.audio.update(dt)
        if self.exit_banner_timer > 0:
            self.exit_banner_timer = max(0.0, self.exit_banner_timer - dt)
        if self.mouse_world_moved_timer > 0:
            self.mouse_world_moved_timer = max(0.0, self.mouse_world_moved_timer - dt)

        if self.state == "mp_lobby":
            self.net.update_lobby(dt)
            if not self.net.is_host and self.net.match_started and self.net.start_payload:
                payload = self.net.start_payload
                self.net.match_started = False
                self.start_networked_match(payload)
        elif self.state == "editor":
            self.editor.update(dt, pygame.key.get_pressed(), mx, my)
        elif self.state == "playing" and self.world:
            self.world.fps_display = int(round(self.fps_ema))
            self.world.ping_display = self.net.ping_ms if self.net.active else 0
            inp = self._collect_local_input(mx, my)
            if dt > 0.021:
                half = dt * 0.5
                self.world.update(half, inp)
                inp2 = dict(
                    inp, jump_pressed=False, jump_released=False, crawl_pressed=False, crawl_released=False,
                    door_pressed=False, shield_pressed=False, use_power=False, cycle_power=False, next_gun=False,
                )
                self.world.update(half, inp2)
            else:
                self.world.update(dt, inp)
            if self.world.mode == "multiplayer" and self.net.active:
                self.net.sync_world(dt, self.world)

    def draw(self, mx, my):
        self.assets.begin_text_frame()

        if self.state == "main_menu":
            self._draw_main_menu(mx, my)
        elif self.state == "start_menu":
            self._draw_start_submenu(mx, my)
        elif self.state == "options":
            self._draw_options_menu(mx, my)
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
            self.world.draw(self.canvas)
            if self.world.match_over:
                self._draw_match_over_overlay(mx, my)
            elif self.state == "paused":
                self._draw_pause_overlay(mx, my)

        # 1. Scale crisp 480x270 pixel world onto 960x540 window
        ox, oy = self.vfx.get_shake_offset() if self.state == "playing" else (0, 0)
        win_size = self.screen.get_size()
        if ox == 0 and oy == 0:
            pygame.transform.scale(self.canvas, win_size, self.screen)
        else:
            if self.shake_buf.get_size() != win_size:
                self.shake_buf = pygame.Surface(win_size)
            pygame.transform.scale(self.canvas, win_size, self.shake_buf)
            self.screen.fill((8, 10, 18))
            self.screen.blit(self.shake_buf, (ox * 2, oy * 2))

        # 2. Flush razor-sharp 960x540 outlined pixel text layer on top!
        self.assets.flush_text_layer(self.screen, ox * 2, oy * 2)

        # 3. Draw high-visibility Neon Tactical Mouse Pointer!
        in_live_combat = (self.state == "playing" and self.world is not None and not self.world.match_over)
        recoil = self.world.local_agent.gun_kick if (in_live_combat and self.world.local_agent) else 0.0
        self.assets.draw_custom_cursor(self.screen, in_gameplay=in_live_combat, recoil=recoil)

        pygame.display.flip()

    def _draw_title_header(self):
        pulse = int((math.sin(self.bg_time * 4.0) * 0.5 + 0.5) * 35)
        title_col = (min(255, 220 + pulse), 240, 255)
        self.assets.draw_text(self.canvas, GAME_TITLE, INTERNAL_W // 2, 28, title_col, size="xl", center=True)
        self.assets.draw_text(self.canvas, GAME_SUBTITLE, INTERNAL_W // 2, 50, PALETTE["ui_gold"], size="sm", center=True)

        # Animated Spy Agent + CC0 Mini-Person preview!
        pack = self.assets.get_agent_frames(PLAYER_COLORS[self.settings.color_idx][1])
        run_list = pack["r"]["run"]
        spr = run_list[int(self.bg_time * 10) % len(run_list)]
        self.canvas.blit(spr, (INTERNAL_W // 2 - 148, 19))
        self.canvas.blit(self.assets.guns["rpg"], (INTERNAL_W // 2 - 142, 27))
        self.canvas.blit(self.assets.shields["ok"], (INTERNAL_W // 2 + 136, 19))

    def _draw_credits_footer(self):
        pygame.draw.rect(self.canvas, (12, 16, 28), (INTERNAL_W // 2 - 150, 246, 300, 18), border_radius=3)
        pygame.draw.rect(self.canvas, PALETTE["ui_border"], (INTERNAL_W // 2 - 150, 246, 300, 18), 1, border_radius=3)
        self.assets.draw_text(
            self.canvas,
            CREDITS_TEXT,
            INTERNAL_W // 2,
            255,
            PALETTE["ui_gold"],
            size="sm",
            center=True,
        )

    def _draw_main_menu(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self._draw_title_header()
        self.ui_buttons = []
        items = [
            ("START", "goto_start", PALETTE["ui_accent"]),
            ("OPTIONS", "goto_options", PALETTE["ui_gold"]),
            ("EXIT", "exit_game", PALETTE["ui_red"]),
        ]
        for idx, (lbl, act, col) in enumerate(items):
            r = pygame.Rect(INTERNAL_W // 2 - 90, 82 + idx * 36, 180, 28)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx), accent=col, mx=mx, my=my)
            self.ui_buttons.append((r, act))

        self.assets.draw_text(
            self.canvas,
            "JUNGLE * SEA * CITY | 9 GUNS | RIOT SHIELD | JETPACK | 10 POWERS | MI3 DOORS",
            INTERNAL_W // 2,
            234,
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
                215,
                PALETTE["ui_green"],
                size="sm",
                center=True,
            )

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
            r = pygame.Rect(INTERNAL_W // 2 - 95, 76 + idx * 34, 190, 26)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx), accent=col, mx=mx, my=my)
            self.ui_buttons.append((r, act))
        self._draw_credits_footer()

    def _draw_sp_select(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "SINGLEPLAYER - JUNGLE, SEA & MI3 CAMPAIGN", INTERNAL_W // 2, 16, PALETTE["ui_green"], size="md", center=True)
        levels = self._all_sp_levels()
        self.ui_buttons = []

        vis_count = 5
        start_i = max(0, min(self.sp_scroll, max(0, len(levels) - vis_count)))
        visible = levels[start_i:start_i + vis_count]
        for row_i, lvl in enumerate(visible):
            real_idx = start_i + row_i
            r = pygame.Rect(34, 34 + row_i * 33, INTERNAL_W - 68, 27)
            hovered = self._draw_button(r, f"{lvl['name']} ({len(lvl['rooms'])} ROOMS)", selected=(self.menu_cursor == row_i), accent=PALETTE["ui_green"], mx=mx, my=my)
            if hovered:
                self.menu_cursor = row_i
            self.ui_buttons.append((r, f"play_sp_{real_idx}"))

        sel_idx = min(len(levels) - 1, start_i + (self.menu_cursor % max(1, len(visible))))
        self.assets.draw_text(self.canvas, levels[sel_idx].get("desc", ""), INTERNAL_W // 2, 212, PALETTE["ui_gold"], size="sm", center=True)

        if len(levels) > vis_count:
            r_up = pygame.Rect(68, 232, 86, 24)
            self._draw_button(r_up, "<< PREV", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
            self.ui_buttons.append((r_up, "sp_prev"))
            r_dn = pygame.Rect(326, 232, 86, 24)
            self._draw_button(r_dn, "NEXT >>", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
            self.ui_buttons.append((r_dn, "sp_next"))

        r_back = pygame.Rect(INTERNAL_W // 2 - 58, 232, 116, 24)
        self._draw_button(r_back, "BACK", accent=PALETTE["muted"], mx=mx, my=my)
        self.ui_buttons.append((r_back, "back"))

    def _draw_mp_menu(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "MULTIPLAYER - MINI MILITIA ROOMS, VOTING & SCORING", INTERNAL_W // 2, 16, PALETTE["ui_accent"], size="md", center=True)
        self.assets.draw_text(self.canvas, "CROSS-IP GLOBAL ROOM CODES | 5 LIVES | JUNGLE, SEA & CITY ARENAS", INTERNAL_W // 2, 31, PALETTE["ui_gold"], size="sm", center=True)

        self.ui_buttons = []
        r_nick = pygame.Rect(24, 46, 150, 24)
        nick_lbl = f"USER: {self.settings.nickname}_" if self.editing_nick else f"USER: {self.settings.nickname}"
        self._draw_button(r_nick, nick_lbl, selected=self.editing_nick, accent=PALETTE["ui_gold"], mx=mx, my=my, text_size="sm")
        self.ui_buttons.append((r_nick, "edit_nick"))

        cname, ccol = PLAYER_COLORS[self.settings.color_idx % len(PLAYER_COLORS)]
        r_col = pygame.Rect(180, 46, 146, 24)
        self._draw_button(r_col, f"SUIT: {cname.split()[1]}", accent=ccol, mx=mx, my=my, text_size="sm")
        self.ui_buttons.append((r_col, "cycle_color"))

        r_diff = pygame.Rect(332, 46, 124, 24)
        self._draw_button(r_diff, f"BOTS: {self.mp_bot_diff.upper()}", accent=PALETTE["ui_green"] if self.mp_bot_diff == "easy" else PALETTE["ui_red"], mx=mx, my=my, text_size="sm")
        self.ui_buttons.append((r_diff, "toggle_bot_diff"))

        maps = self._all_mp_maps()
        cur_m = maps[self.mp_map_index % len(maps)]["name"].split("(")[0].strip()

        actions = [
            ("CREATE ROOM (GLOBAL CODE)", "mp_create", PALETTE["ui_green"]),
            ("JOIN ROOM (ENTER CODE)", "mp_goto_join", PALETTE["ui_accent"]),
            (f"SOLO ARENA: {cur_m[:15]}", "mp_skirmish", PALETTE["ui_purple"]),
            ("CHANGE SOLO MAP", "skirmish_map", PALETTE["ui_gold"]),
            ("BACK", "back", PALETTE["muted"]),
        ]
        for idx, (lbl, act, col) in enumerate(actions):
            r = pygame.Rect(INTERNAL_W // 2 - 128, 80 + idx * 35, 256, 27)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx + 3), accent=col, mx=mx, my=my)
            self.ui_buttons.append((r, act))

    def _draw_mp_join(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "JOIN MULTIPLAYER ROOM", INTERNAL_W // 2, 18, PALETTE["ui_accent"], size="lg", center=True)
        self.assets.draw_text(self.canvas, f"JOINING AS '{self.settings.nickname}' - TYPE 5-CHAR CODE OR CLICK:", INTERNAL_W // 2, 38, PALETTE["ui_gold"], size="sm", center=True)

        box = pygame.Rect(INTERNAL_W // 2 - 90, 50, 180, 32)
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
            ry = 92 + (i // cols) * 26
            r = pygame.Rect(rx, ry, 26, 22)
            self._draw_button(r, ch, accent=PALETTE["ui_accent"], mx=mx, my=my)
            self.ui_buttons.append((r, f"pad_{ch}"))

        r_del = pygame.Rect(82, 210, 92, 28)
        self._draw_button(r_del, "CLEAR/DEL", accent=PALETTE["ui_red"], mx=mx, my=my)
        self.ui_buttons.append((r_del, "pad_DEL"))

        r_go = pygame.Rect(184, 210, 124, 28)
        self._draw_button(r_go, "JOIN ROOM >>", accent=PALETTE["ui_green"], mx=mx, my=my)
        self.ui_buttons.append((r_go, "pad_GO"))

        r_back = pygame.Rect(318, 210, 80, 28)
        self._draw_button(r_back, "BACK", accent=PALETTE["muted"], mx=mx, my=my)
        self.ui_buttons.append((r_back, "back"))

    def _draw_mp_lobby(self, mx, my):
        """Mini Militia Room Lobby with Separate Usernames + Interactive Live Map Voting!"""
        self._draw_menu_backdrop(1.0 / 60.0)
        self.ui_buttons = []
        self.assets.draw_text(self.canvas, "MULTIPLAYER ROOM & MAP VOTING", INTERNAL_W // 2, 13, PALETTE["ui_accent"], size="md", center=True)

        # Top Bar: Room Code Card + Bot Settings
        cbox = pygame.Rect(14, 25, 196, 34)
        pygame.draw.rect(self.canvas, (14, 22, 38), cbox, border_radius=4)
        pygame.draw.rect(self.canvas, PALETTE["ui_gold"], cbox, 2, border_radius=4)
        self.assets.draw_text(self.canvas, f"CODE: {self.net.room_code}", cbox.x + 8, cbox.y + 17, PALETTE["ui_gold"], size="md")
        if IS_WEB:
            r_copy = pygame.Rect(cbox.right - 52, cbox.y + 6, 44, 22)
            self._draw_button(r_copy, "COPY", accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
            self.ui_buttons.append((r_copy, "lobby_copy"))

        r_bots = pygame.Rect(218, 25, 120, 34)
        self._draw_button(r_bots, f"BOTS: {self.net.bot_count}", accent=PALETTE["ui_purple"], mx=mx, my=my, text_size="sm")
        if self.net.is_host:
            self.ui_buttons.append((r_bots, "lobby_bots"))

        r_diff = pygame.Rect(344, 25, 122, 34)
        self._draw_button(r_diff, f"AI: {self.net.bot_diff.upper()}", accent=PALETTE["ui_green"] if self.net.bot_diff == "easy" else PALETTE["ui_red"], mx=mx, my=my, text_size="sm")
        if self.net.is_host:
            self.ui_buttons.append((r_diff, "toggle_bot_diff"))

        # Left Column: Connected Players Roster (Distinct Usernames & Votes!)
        self.assets.draw_text(self.canvas, "PLAYERS IN ROOM:", 16, 68, PALETTE["muted"], size="sm")
        maps = self._all_mp_maps()
        for slot in range(4):
            ry = 77 + slot * 32
            sbox = pygame.Rect(14, ry, 212, 28)
            pygame.draw.rect(self.canvas, (15, 20, 32), sbox, border_radius=3)
            pinfo = self.net.players.get(slot)
            if pinfo:
                _, pcol = PLAYER_COLORS[int(pinfo.get("color_idx", slot)) % len(PLAYER_COLORS)]
                pygame.draw.rect(self.canvas, pcol, sbox, 2 if slot == self.net.my_slot else 1, border_radius=3)
                tag = "*HOST" if slot == self.net.host_slot else ("YOU" if slot == self.net.my_slot else pinfo.get("colo", "NET"))
                self.assets.draw_text(self.canvas, f"P{slot + 1} {pinfo['name']} [{tag}]", sbox.x + 6, sbox.y + 8, pcol, size="sm")
                v_m = maps[int(pinfo.get("vote", 0)) % len(maps)]["name"].split("(")[0].strip()[:14]
                self.assets.draw_text(self.canvas, f"VOTE: {v_m}", sbox.x + 6, sbox.y + 19, PALETTE["ui_gold"], size="sm")
            else:
                pygame.draw.rect(self.canvas, (42, 52, 72), sbox, 1, border_radius=3)
                human_cnt = len(self.net.players)
                empty_before = sum(1 for s_i in range(slot) if s_i not in self.net.players)
                lbl = f"P{slot + 1}: AI BOT ({self.net.bot_diff.upper()})" if empty_before < self.net.bot_count and human_cnt + empty_before < 4 else f"P{slot + 1}: OPEN SLOT (JOIN WITH CODE)"
                self.assets.draw_text(self.canvas, lbl, sbox.x + 6, sbox.y + 14, PALETTE["muted"], size="sm")

        # Right Column: Live Map Voting List (Click Any Map to Vote!)
        self.assets.draw_text(self.canvas, "CLICK MAP TO VOTE:", 236, 68, PALETTE["ui_gold"], size="sm")
        for m_i, mp in enumerate(maps[:5]):
            ry = 77 + m_i * 25
            r_vote = pygame.Rect(234, ry, 232, 22)
            v_cnt = int(self.net.votes.get(str(m_i), 0))
            is_winning = (m_i == (self.net.map_idx % len(maps)))
            my_pick = (m_i == self.net.my_vote)
            short_m = mp["name"].split("(")[0].strip()[:18]
            badge = f" [{v_cnt}V]" if v_cnt > 0 else ""
            prefix = "> " if is_winning else ("+ " if my_pick else "")
            acc = PALETTE["ui_green"] if is_winning else (PALETTE["ui_gold"] if my_pick else PALETTE["ui_accent"])
            self._draw_button(r_vote, f"{prefix}{short_m}{badge}", selected=my_pick, accent=acc, mx=mx, my=my, text_size="sm")
            self.ui_buttons.append((r_vote, f"vote_map_{m_i}"))

        win_name = maps[self.net.map_idx % len(maps)]["name"].split("(")[0].strip()
        self.assets.draw_text(self.canvas, f"{self.net.status_text}  |  WINNING MAP: {win_name}", INTERNAL_W // 2, 214, PALETTE["ui_green"], size="sm", center=True)

        if self.net.is_host:
            r_go = pygame.Rect(78, 228, 192, 30)
            self._draw_button(r_go, "START VOTED MAP >>", selected=True, accent=PALETTE["ui_green"], mx=mx, my=my)
            self.ui_buttons.append((r_go, "lobby_launch"))
        else:
            self.assets.draw_text(self.canvas, "VOTE ABOVE - WAITING FOR HOST TO LAUNCH...", 164, 243, PALETTE["ui_gold"], size="sm", center=True)

        r_leave = pygame.Rect(286, 228, 116, 30)
        self._draw_button(r_leave, "LEAVE ROOM", accent=PALETTE["ui_red"], mx=mx, my=my)
        self.ui_buttons.append((r_leave, "back"))

    def _draw_options_menu(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "OPTIONS & KEY BINDS (CLICK ACTION TO REBIND)", INTERNAL_W // 2, 13, PALETTE["ui_gold"], size="md", center=True)
        self.options_buttons = []

        for idx, (act_id, label) in enumerate(KEYBIND_LABELS):
            col_i = idx % 2
            row_i = idx // 2
            bx = 16 + col_i * 228
            by = 27 + row_i * 22
            r = pygame.Rect(bx, by, 218, 19)
            waiting = (self.awaiting_rebind_key == act_id)
            hovered = r.collidepoint(mx, my)
            bg = (70, 52, 18) if waiting else ((26, 42, 64) if hovered else (16, 20, 33))
            border = PALETTE["ui_gold"] if waiting else (PALETTE["ui_accent"] if hovered else PALETTE["ui_border"])
            pygame.draw.rect(self.canvas, bg, r, border_radius=2)
            pygame.draw.rect(self.canvas, border, r, 1, border_radius=2)
            self.assets.draw_text(self.canvas, label, r.x + 6, r.y + 9, PALETTE["white"], size="sm")
            ktxt = "PRESS KEY..." if waiting else f"[{self.settings.key_name(act_id)}]"
            self.assets.draw_text(self.canvas, ktxt, r.right - 6, r.y + 9, PALETTE["ui_gold"] if waiting else PALETTE["ui_accent"], size="sm", right=True)
            self.options_buttons.append((r, f"rebind_{act_id}"))

        toggles = [
            (f"SFX:{int(self.settings.sfx_volume * 100)}%", "opt_sfx"),
            (f"MUS:{int(self.settings.music_volume * 100)}%", "opt_music"),
            (f"SHAKE:{'ON' if self.settings.screen_shake else 'OFF'}", "opt_shake"),
            (f"MOUSE AIM:{'ON' if self.settings.mouse_aim else 'OFF'}", "opt_mouse"),
            (f"VFX:{'MED' if self.settings.particles_high else 'CLEAN'}", "opt_particles"),
        ]
        tx = 14
        for lbl, act in toggles:
            tw = 85 if "MOUSE" not in lbl else 108
            r = pygame.Rect(tx, 190, tw, 24)
            self._draw_button(r, lbl, accent=PALETTE["ui_accent"], mx=mx, my=my, text_size="sm")
            self.options_buttons.append((r, act))
            tx += tw + 4

        r_reset = pygame.Rect(84, 224, 146, 28)
        self._draw_button(r_reset, "RESET DEFAULTS", accent=PALETTE["ui_red"], mx=mx, my=my)
        self.options_buttons.append((r_reset, "opt_reset"))

        r_back = pygame.Rect(250, 224, 146, 28)
        self._draw_button(r_back, "SAVE & BACK", accent=PALETTE["ui_green"], mx=mx, my=my)
        self.options_buttons.append((r_back, "back"))
        self.ui_buttons = self.options_buttons

    def _draw_pause_overlay(self, mx, my):
        ov = pygame.Surface((INTERNAL_W, INTERNAL_H), pygame.SRCALPHA)
        ov.fill((8, 10, 18, 190))
        self.canvas.blit(ov, (0, 0))
        self.assets.draw_text(self.canvas, "GAME PAUSED", INTERNAL_W // 2, 50, PALETTE["ui_accent"], size="lg", center=True)

        self.ui_buttons = []
        items = [
            ("RESUME", "resume", PALETTE["ui_green"]),
            ("OPTIONS / KEYBINDS", "goto_options", PALETTE["ui_gold"]),
            ("RESTART", "restart", PALETTE["ui_accent"]),
            ("MAIN MENU", "quit_to_menu", PALETTE["ui_red"]),
        ]
        for idx, (lbl, act, col) in enumerate(items):
            r = pygame.Rect(INTERNAL_W // 2 - 95, 82 + idx * 35, 190, 27)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx), accent=col, mx=mx, my=my)
            self.ui_buttons.append((r, act))

    def _draw_match_over_overlay(self, mx, my):
        ov = pygame.Surface((INTERNAL_W, INTERNAL_H), pygame.SRCALPHA)
        ov.fill((8, 10, 18, 205))
        self.canvas.blit(ov, (0, 0))

        la = self.world.local_agent
        self.ui_buttons = []

        if self.world.mode == "multiplayer":
            self.assets.draw_text(self.canvas, f"WINNER: {self.world.winner_name}!", INTERNAL_W // 2, 26, PALETTE["ui_gold"], size="lg", center=True)
            self.assets.draw_text(self.canvas, "MINI MILITIA FINAL SCOREBOARD", INTERNAL_W // 2, 46, PALETTE["ui_accent"], size="sm", center=True)

            ranked = sorted(self.world.agents.values(), key=lambda a: (a.score, a.kills, a.lives), reverse=True)
            for idx, ag in enumerate(ranked[:4]):
                ry = 62 + idx * 28
                box = pygame.Rect(58, ry, INTERNAL_W - 116, 24)
                pygame.draw.rect(self.canvas, (16, 22, 36), box, border_radius=3)
                pygame.draw.rect(self.canvas, ag.color, box, 2 if idx == 0 else 1, border_radius=3)
                self.assets.draw_text(self.canvas, f"#{idx + 1}  {ag.name}", box.x + 10, box.centery, ag.color, size="md")
                self.assets.draw_text(
                    self.canvas,
                    f"SCORE: {ag.score}   K:{ag.kills}   D:{ag.deaths}   LIVES:{ag.lives}",
                    box.right - 10,
                    box.centery,
                    PALETTE["white"],
                    size="sm",
                    right=True,
                )

            bx = 58
            if self.net.active:
                r_lob = pygame.Rect(bx, 192, 180, 30)
                self._draw_button(r_lob, "ROOM & VOTE MAP", selected=True, accent=PALETTE["ui_green"], mx=mx, my=my)
                self.ui_buttons.append((r_lob, "back_to_lobby"))
                bx += 192
            else:
                r_re = pygame.Rect(bx, 192, 180, 30)
                self._draw_button(r_re, "PLAY AGAIN", selected=True, accent=PALETTE["ui_green"], mx=mx, my=my)
                self.ui_buttons.append((r_re, "restart"))
                bx += 192

            r_menu = pygame.Rect(bx, 192, 172, 30)
            self._draw_button(r_menu, "MAIN MENU", accent=PALETTE["ui_red"], mx=mx, my=my)
            self.ui_buttons.append((r_menu, "quit_to_menu"))
            return

        headline = "MISSION ACCOMPLISHED!" if self.world.victory else "AGENT ELIMINATED"
        hcol = PALETTE["ui_green"] if self.world.victory else PALETTE["ui_red"]
        self.assets.draw_text(self.canvas, headline, INTERNAL_W // 2, 58, hcol, size="lg", center=True)
        if la:
            stats = f"SCORE: {la.score}   |   KILLS: {la.kills}   |   LIVES LEFT: {la.lives}"
            self.assets.draw_text(self.canvas, stats, INTERNAL_W // 2, 88, PALETTE["white"], size="md", center=True)

        y0 = 118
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
                raw_dt = self.clock.tick(FPS) / 1000.0

            if raw_dt > 0.001:
                inst_fps = min(240.0, 1.0 / raw_dt)
                self.fps_ema = self.fps_ema * 0.90 + inst_fps * 0.10
            dt = max(0.002, min(0.045, raw_dt))

            mx, my = self._screen_to_canvas(pygame.mouse.get_pos())
            self.handle_events(mx, my)
            if not self.running:
                break
            self.update(dt, mx, my)
            self.draw(mx, my)
            await asyncio.sleep(0)
        self.net.close()
        pygame.quit()


async def main():
    game = LutuputuGame()
    await game.run()


if __name__ == "__main__":
    asyncio.run(main())
