# /// script
# dependencies = [
#  "pygame-ce",
# ]
# ///
"""Lutuputu Gun Game — Pygbag & Desktop Async Main Loop, Menus, Keybind Options, Multiplayer Lobby & Gameplay."""
import asyncio
import copy
import math
import random
import sys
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


class LutuputuGame:
    """Top-level game state machine driving Menu, Options, Singleplayer, Room-Code Multiplayer, and Level Editor."""

    def __init__(self):
        pygame.init()
        pygame.display.set_caption(f"{GAME_TITLE} — {GAME_SUBTITLE}")
        self.screen = pygame.display.set_mode((WINDOW_W, WINDOW_H))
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

        # Menu embers background decoration
        self.menu_embers = [
            [random.uniform(0, INTERNAL_W), random.uniform(0, INTERNAL_H), random.uniform(12, 36), random.uniform(1, 2.5)]
            for _ in range(38)
        ]

        # Keybind remapping state
        self.awaiting_rebind_key = None
        self.options_buttons = []
        self.ui_buttons = []

        # Campaign & Multiplayer selections
        self.sp_index = 0
        self.mp_map_index = 0
        self.mp_bot_count = 1
        self.join_code_input = ""
        self.editing_nick = False
        self.exit_banner_timer = 0.0

        # Active gameplay world
        self.world = None
        self.mouse_world_moved_timer = 0.0
        self.last_mouse_pos = (INTERNAL_W // 2, INTERNAL_H // 2)

        # Edge-triggered input tracking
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
        self.world = CombatWorld(lvl, "singleplayer", self.settings, self.assets, self.audio, self.vfx, local_slot=0)
        _, col = PLAYER_COLORS[self.settings.color_idx % len(PLAYER_COLORS)]
        self.world.add_agent(0, self.settings.nickname, col, lives=DEFAULT_SP_LIVES)
        self.state = "playing"

    def start_editor_test(self):
        lvl = self.editor.get_playable_copy()
        self.vfx.clear()
        self.world = CombatWorld(lvl, "editor_test", self.settings, self.assets, self.audio, self.vfx, local_slot=0)
        _, col = PLAYER_COLORS[self.settings.color_idx % len(PLAYER_COLORS)]
        ag = self.world.add_agent(0, self.settings.nickname, col, lives=DEFAULT_SP_LIVES)
        ag.unlock_all_powers()
        self.state = "playing"

    def start_quick_skirmish(self):
        maps = self._all_mp_maps()
        lvl = copy.deepcopy(maps[self.mp_map_index % len(maps)])
        self.vfx.clear()
        self.net.close()
        self.world = CombatWorld(lvl, "multiplayer", self.settings, self.assets, self.audio, self.vfx, local_slot=0)
        _, my_col = PLAYER_COLORS[self.settings.color_idx % len(PLAYER_COLORS)]
        self.world.add_agent(0, self.settings.nickname, my_col, lives=DEFAULT_MP_LIVES, is_bot=False)
        bot_names = ["VIPER", "COBRA", "PHANTOM"]
        for b_i in range(3):
            slot = b_i + 1
            _, bcol = PLAYER_COLORS[(self.settings.color_idx + slot) % len(PLAYER_COLORS)]
            self.world.add_agent(slot, bot_names[b_i], bcol, lives=DEFAULT_MP_LIVES, is_bot=True)
        self.state = "playing"

    def start_networked_match(self, payload):
        maps = self._all_mp_maps()
        m_idx = int(payload.get("map_idx", 0)) % len(maps)
        lvl = copy.deepcopy(maps[m_idx])
        self.vfx.clear()
        my_slot = max(0, self.net.my_slot)
        self.world = CombatWorld(lvl, "multiplayer", self.settings, self.assets, self.audio, self.vfx, local_slot=my_slot)
        for entry in payload.get("roster", []):
            slot = int(entry["slot"])
            c_idx = int(entry.get("color_idx", slot)) % len(PLAYER_COLORS)
            _, col = PLAYER_COLORS[c_idx]
            is_bot = bool(entry.get("is_bot", False))
            # Host simulates AI bots; clients treat both other humans and host-simulated bots as remote!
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
        # Parallax tactical city silhouettes & radar grid
        for gx in range(0, INTERNAL_W, 32):
            pygame.draw.line(self.canvas, (17, 22, 36), (gx, 0), (gx, INTERNAL_H))
        for gy in range(0, INTERNAL_H, 32):
            pygame.draw.line(self.canvas, (17, 22, 36), (0, gy), (INTERNAL_W, gy))

        # Sweeping spy searchlights
        ang1 = math.sin(self.bg_time * 0.9) * 0.45
        ang2 = math.cos(self.bg_time * 0.7) * 0.45
        pygame.draw.polygon(
            self.canvas,
            (18, 28, 46),
            [(90, INTERNAL_H), (int(90 + math.sin(ang1) * 190 - 38), 0), (int(90 + math.sin(ang1) * 190 + 38), 0)],
        )
        pygame.draw.polygon(
            self.canvas,
            (24, 22, 44),
            [(390, INTERNAL_H), (int(390 + math.sin(ang2) * 190 - 38), 0), (int(390 + math.sin(ang2) * 190 + 38), 0)],
        )

        # Skyline silhouette along bottom
        for i in range(16):
            bx = i * 32 - 8
            bh = 26 + (i * 23) % 48
            pygame.draw.rect(self.canvas, (16, 20, 32), (bx, INTERNAL_H - bh, 28, bh))

        # Rising DaFluffyPotato pixel embers
        for em in self.menu_embers:
            em[1] -= em[2] * dt
            em[0] += math.sin(self.bg_time * 2.0 + em[1] * 0.05) * 9.0 * dt
            if em[1] < -4:
                em[1] = INTERNAL_H + 4
                em[0] = random.uniform(0, INTERNAL_W)
            col = (0, 215, 255) if int(em[0]) % 2 == 0 else (255, 130, 45)
            self.canvas.fill(col, (int(em[0]), int(em[1]), int(em[3]), int(em[3])))

    def _draw_button(self, rect, label, selected=False, accent=None, mx=-1, my=-1):
        hovered = rect.collidepoint(mx, my)
        hi = selected or hovered
        acc = accent or PALETTE["ui_accent"]
        bg = (26, 44, 68) if hi else PALETTE["ui_panel"]
        pygame.draw.rect(self.canvas, bg, rect, border_radius=3)
        pygame.draw.rect(self.canvas, acc if hi else PALETTE["ui_border"], rect, 2 if hi else 1, border_radius=3)
        txt_col = acc if hi else PALETTE["white"]
        self.assets.draw_text(self.canvas, label, rect.centerx, rect.centery, txt_col, size="md", center=True)
        return hovered

    def _collect_local_input(self, mx, my):
        keys = pygame.key.get_pressed()
        kb = self.settings.keybinds
        mbtns = pygame.mouse.get_pressed()

        # Allow arrow keys as convenient secondary movement if unbound elsewhere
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

            if ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN) and not self.music_started:
                self.music_started = True
                self.audio.start_music()

            if ev.type == pygame.MOUSEMOTION:
                cm = self._screen_to_canvas(ev.pos)
                if cm != self.last_mouse_pos:
                    self.last_mouse_pos = cm
                    self.mouse_world_moved_timer = 2.5

            # Level Editor forwards its own events
            if self.state == "editor":
                res = self.editor.handle_event(ev, mx, my)
                if res == "test":
                    self.start_editor_test()
                elif res == "menu":
                    self.state = "start_menu"
                    self.menu_cursor = 2
                continue

            # Waiting for key press in Options > Keybinds
            if self.state == "options" and self.awaiting_rebind_key is not None:
                if ev.type == pygame.KEYDOWN:
                    if ev.key != pygame.K_ESCAPE:
                        self.settings.keybinds[self.awaiting_rebind_key] = ev.key
                        self.settings.save()
                        self.audio.play("menu_select")
                    self.awaiting_rebind_key = None
                continue

            # Typing Nickname in Multiplayer Hub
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

            # Typing Room Code in Join Room Screen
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

            # Active Gameplay Events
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
                    # Direct 1-9 weapon hotkeys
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

            # Generic Menu Keyboard Navigation & Mouse Clicks
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    self._go_back()
                elif ev.key in (pygame.K_UP, pygame.K_w) and self.ui_buttons:
                    self.menu_cursor = (self.menu_cursor - 1) % len(self.ui_buttons)
                    self.audio.play("menu_move")
                elif ev.key in (pygame.K_DOWN, pygame.K_s) and self.ui_buttons:
                    self.menu_cursor = (self.menu_cursor + 1) % len(self.ui_buttons)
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
        elif action == "goto_mp":
            self.state = "mp_menu"
            self.menu_cursor = 0
            self.editing_nick = False
        elif action == "goto_editor":
            self.state = "editor"
        elif action == "back":
            self._go_back()
        elif action.startswith("play_sp_"):
            idx = int(action.split("_")[-1])
            self.start_singleplayer(idx)
        elif action == "edit_nick":
            self.editing_nick = not self.editing_nick
        elif action == "cycle_color":
            self.settings.color_idx = (self.settings.color_idx + 1) % len(PLAYER_COLORS)
            self.settings.save()
        elif action == "mp_create":
            if not self.settings.nickname:
                self.settings.nickname = "ETHAN"
            self.net.create_room(self.settings.nickname, self.settings.color_idx, self.mp_map_index, self.mp_bot_count)
            self.state = "mp_lobby"
            self.menu_cursor = 0
        elif action == "mp_goto_join":
            self.join_code_input = ""
            self.state = "mp_join"
            self.menu_cursor = 0
        elif action == "mp_skirmish":
            self.start_quick_skirmish()
        elif action == "lobby_map":
            if self.net.is_host:
                maps = self._all_mp_maps()
                self.mp_map_index = (self.mp_map_index + 1) % len(maps)
                self.net.map_idx = self.mp_map_index
        elif action == "lobby_bots":
            if self.net.is_host:
                self.mp_bot_count = (self.mp_bot_count + 1) % 4
                self.net.bot_count = self.mp_bot_count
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
            key_id = action[len("rebind_"):]
            self.awaiting_rebind_key = key_id
        elif action == "opt_sfx":
            self.settings.sfx_volume = round((self.settings.sfx_volume + 0.25) % 1.25, 2)
            if self.settings.sfx_volume > 1.0:
                self.settings.sfx_volume = 0.0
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
            # Sub-step physics if dt spikes > 20ms so collision & jump timing stay razor-sharp!
            if dt > 0.021:
                half = dt * 0.5
                self.world.update(half, inp)
                # Clear single-frame edge triggers for second sub-step
                inp2 = dict(inp, jump_pressed=False, jump_released=False, crawl_pressed=False, crawl_released=False, door_pressed=False, shield_pressed=False, use_power=False, cycle_power=False, next_gun=False)
                self.world.update(half, inp2)
            else:
                self.world.update(dt, inp)
            if self.world.mode == "multiplayer" and self.net.active:
                self.net.sync_world(dt, self.world)

    def draw(self, mx, my):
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

        # Zero-allocation scaling onto 960x540 window with DaFluffyPotato screen-shake offset!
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
        pygame.display.flip()

    def _draw_title_header(self):
        # Glowing Pixel Title Banner
        pulse = int((math.sin(self.bg_time * 4.0) * 0.5 + 0.5) * 40)
        title_col = (min(255, 215 + pulse), 235, 255)
        self.assets.draw_text(self.canvas, GAME_TITLE, INTERNAL_W // 2, 34, title_col, size="xl", center=True)
        self.assets.draw_text(self.canvas, GAME_SUBTITLE, INTERNAL_W // 2, 56, PALETTE["ui_gold"], size="sm", center=True)

        # Decorative animated Spy Agent + Minecraft Hearts preview on Main Menu
        frames = self.assets.get_agent_frames(PLAYER_COLORS[self.settings.color_idx][1])
        spr = frames["run"][int(self.bg_time * 8) % 4]
        self.canvas.blit(spr, (INTERNAL_W // 2 - 118, 25))
        self.canvas.blit(self.assets.guns["rpg"], (INTERNAL_W // 2 - 112, 33))
        self.canvas.blit(self.assets.shields["ok"], (INTERNAL_W // 2 + 106, 25))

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
            r = pygame.Rect(INTERNAL_W // 2 - 85, 96 + idx * 36, 170, 28)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx), accent=col, mx=mx, my=my)
            self.ui_buttons.append((r, act))

        # Feature highlight strip at bottom
        self.assets.draw_text(
            self.canvas,
            "9 GUNS (FLAMER + RPG + RAILGUN) | POLICE SHIELD | JETPACK | 10 POWERS | MI3 DOORS",
            INTERNAL_W // 2,
            246,
            PALETTE["muted"],
            size="sm",
            center=True,
        )
        if self.exit_banner_timer > 0:
            self.assets.draw_text(
                self.canvas,
                "RUNNING IN WEB BROWSER — CLOSE TAB ANYTIME TO EXIT!",
                INTERNAL_W // 2,
                224,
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
            r = pygame.Rect(INTERNAL_W // 2 - 95, 84 + idx * 34, 190, 26)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx), accent=col, mx=mx, my=my)
            self.ui_buttons.append((r, act))

    def _draw_sp_select(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "SINGLEPLAYER — MI3 x CONTRA CAMPAIGN", INTERNAL_W // 2, 18, PALETTE["ui_green"], size="md", center=True)
        levels = self._all_sp_levels()
        self.ui_buttons = []
        max_vis = 6
        for idx, lvl in enumerate(levels[:max_vis]):
            r = pygame.Rect(34, 36 + idx * 31, INTERNAL_W - 68, 26)
            hovered = self._draw_button(r, f"{lvl['name']} ({len(lvl['rooms'])} ROOMS)", selected=(self.menu_cursor == idx), accent=PALETTE["ui_green"], mx=mx, my=my)
            if hovered:
                self.menu_cursor = idx
            self.ui_buttons.append((r, f"play_sp_{idx}"))

        sel_lvl = levels[min(len(levels) - 1, self.menu_cursor % max(1, len(levels)))]
        self.assets.draw_text(self.canvas, sel_lvl.get("desc", ""), INTERNAL_W // 2, 229, PALETTE["ui_gold"], size="sm", center=True)

        r_back = pygame.Rect(INTERNAL_W // 2 - 55, 242, 110, 22)
        self._draw_button(r_back, "BACK", selected=(self.menu_cursor == len(self.ui_buttons)), accent=PALETTE["muted"], mx=mx, my=my)
        self.ui_buttons.append((r_back, "back"))

    def _draw_mp_menu(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "MULTIPLAYER — MINI MILITIA ROOM CODES + MI3 ROOMS", INTERNAL_W // 2, 18, PALETTE["ui_accent"], size="md", center=True)
        self.assets.draw_text(self.canvas, "5 LIVES | MINECRAFT HALF-HEARTS | GO THRU DOORS ACROSS ROOMS!", INTERNAL_W // 2, 34, PALETTE["ui_gold"], size="sm", center=True)

        self.ui_buttons = []
        # Agent Identity Row
        r_nick = pygame.Rect(58, 50, 178, 24)
        nick_lbl = f"NAME: {self.settings.nickname}_" if self.editing_nick else f"NAME: {self.settings.nickname} (EDIT)"
        self._draw_button(r_nick, nick_lbl, selected=self.editing_nick, accent=PALETTE["ui_gold"], mx=mx, my=my)
        self.ui_buttons.append((r_nick, "edit_nick"))

        cname, ccol = PLAYER_COLORS[self.settings.color_idx % len(PLAYER_COLORS)]
        r_col = pygame.Rect(244, 50, 178, 24)
        self._draw_button(r_col, f"SUIT: {cname}", selected=False, accent=ccol, mx=mx, my=my)
        self.ui_buttons.append((r_col, "cycle_color"))

        actions = [
            ("CREATE ROOM (GET CODE)", "mp_create", PALETTE["ui_green"]),
            ("JOIN ROOM (ENTER CODE)", "mp_goto_join", PALETTE["ui_accent"]),
            ("INSTANT 4P ARENA (VS BOTS)", "mp_skirmish", PALETTE["ui_purple"]),
            ("BACK", "back", PALETTE["muted"]),
        ]
        for idx, (lbl, act, col) in enumerate(actions):
            r = pygame.Rect(INTERNAL_W // 2 - 118, 88 + idx * 36, 236, 28)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx + 2), accent=col, mx=mx, my=my)
            self.ui_buttons.append((r, act))

    def _draw_mp_join(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "JOIN MULTIPLAYER ROOM", INTERNAL_W // 2, 20, PALETTE["ui_accent"], size="lg", center=True)
        self.assets.draw_text(self.canvas, "TYPE THE 5-CHARACTER ROOM CODE OR CLICK KEYS BELOW:", INTERNAL_W // 2, 42, PALETTE["muted"], size="sm", center=True)

        # Code Display Box
        box = pygame.Rect(INTERNAL_W // 2 - 90, 54, 180, 32)
        pygame.draw.rect(self.canvas, (10, 14, 24), box, border_radius=4)
        pygame.draw.rect(self.canvas, PALETTE["ui_accent"], box, 2, border_radius=4)
        shown = self.join_code_input + ("_" if int(self.bg_time * 3) % 2 == 0 and len(self.join_code_input) < 6 else "")
        self.assets.draw_text(self.canvas, shown or "CODE...", box.centerx, box.centery, PALETTE["ui_gold"], size="lg", center=True)

        # Clickable On-Screen Keypad (great for web & mouse play!)
        self.ui_buttons = []
        chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        cols = 8
        start_x = INTERNAL_W // 2 - (cols * 30) // 2
        for i, ch in enumerate(chars):
            rx = start_x + (i % cols) * 30
            ry = 96 + (i // cols) * 26
            r = pygame.Rect(rx, ry, 26, 22)
            self._draw_button(r, ch, accent=PALETTE["ui_accent"], mx=mx, my=my)
            self.ui_buttons.append((r, f"pad_{ch}"))

        r_del = pygame.Rect(90, 212, 86, 26)
        self._draw_button(r_del, "CLEAR/DEL", accent=PALETTE["ui_red"], mx=mx, my=my)
        self.ui_buttons.append((r_del, "pad_DEL"))

        r_go = pygame.Rect(186, 212, 118, 26)
        self._draw_button(r_go, "CONNECT >>", accent=PALETTE["ui_green"], mx=mx, my=my)
        self.ui_buttons.append((r_go, "pad_GO"))

        r_back = pygame.Rect(314, 212, 76, 26)
        self._draw_button(r_back, "BACK", accent=PALETTE["muted"], mx=mx, my=my)
        self.ui_buttons.append((r_back, "back"))

    def _draw_mp_lobby(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.ui_buttons = []
        self.assets.draw_text(self.canvas, "MULTIPLAYER TACTICAL LOBBY", INTERNAL_W // 2, 18, PALETTE["ui_accent"], size="lg", center=True)

        # Prominent Shareable Room Code Card
        cbox = pygame.Rect(28, 34, 210, 42)
        pygame.draw.rect(self.canvas, (14, 22, 38), cbox, border_radius=4)
        pygame.draw.rect(self.canvas, PALETTE["ui_gold"], cbox, 2, border_radius=4)
        self.assets.draw_text(self.canvas, "SHARE ROOM CODE:", cbox.x + 10, cbox.y + 6, PALETTE["muted"], size="sm")
        self.assets.draw_text(self.canvas, self.net.room_code, cbox.x + 12, cbox.y + 18, PALETTE["ui_gold"], size="lg")

        if IS_WEB:
            r_copy = pygame.Rect(cbox.right - 56, cbox.y + 11, 48, 20)
            self._draw_button(r_copy, "COPY", accent=PALETTE["ui_accent"], mx=mx, my=my)
            self.ui_buttons.append((r_copy, "lobby_copy"))

        # Map & Bot Settings Card
        maps = self._all_mp_maps()
        cur_map = maps[self.net.map_idx % len(maps)]
        r_map = pygame.Rect(248, 34, 204, 20)
        self._draw_button(r_map, f"MAP: {cur_map['name'][:17]}", accent=PALETTE["ui_accent"], mx=mx, my=my)
        if self.net.is_host:
            self.ui_buttons.append((r_map, "lobby_map"))

        r_bots = pygame.Rect(248, 56, 204, 20)
        self._draw_button(r_bots, f"AI COMBAT BOTS: {self.net.bot_count}", accent=PALETTE["ui_purple"], mx=mx, my=my)
        if self.net.is_host:
            self.ui_buttons.append((r_bots, "lobby_bots"))

        # Connected Squad Roster (4 Slots)
        for slot in range(4):
            ry = 86 + slot * 28
            sbox = pygame.Rect(28, ry, INTERNAL_W - 56, 24)
            pygame.draw.rect(self.canvas, (16, 20, 32), sbox, border_radius=3)
            pinfo = self.net.players.get(slot)
            if pinfo:
                _, pcol = PLAYER_COLORS[int(pinfo.get("color_idx", slot)) % len(PLAYER_COLORS)]
                pygame.draw.rect(self.canvas, pcol, sbox, 1, border_radius=3)
                tag = " (HOST)" if slot == 0 else " (CONNECTED)"
                self.assets.draw_text(self.canvas, f"P{slot + 1}: {pinfo['name']}{tag}", sbox.x + 10, sbox.y + 7, pcol, size="md")
            else:
                pygame.draw.rect(self.canvas, (45, 55, 76), sbox, 1, border_radius=3)
                lbl = f"P{slot + 1}: AI BOT FILL" if slot <= len(self.net.players) - 1 + self.net.bot_count else f"P{slot + 1}: WAITING FOR FRIEND..."
                self.assets.draw_text(self.canvas, lbl, sbox.x + 10, sbox.y + 7, PALETTE["muted"], size="sm")

        self.assets.draw_text(self.canvas, self.net.status_text, INTERNAL_W // 2, 206, PALETTE["ui_green"], size="sm", center=True)

        if self.net.is_host:
            r_go = pygame.Rect(92, 224, 174, 30)
            self._draw_button(r_go, "LAUNCH MATCH >>", selected=True, accent=PALETTE["ui_green"], mx=mx, my=my)
            self.ui_buttons.append((r_go, "lobby_launch"))
        else:
            self.assets.draw_text(self.canvas, "WAITING FOR HOST TO START MATCH...", 168, 238, PALETTE["ui_gold"], size="sm", center=True)

        r_leave = pygame.Rect(284, 224, 110, 30)
        self._draw_button(r_leave, "LEAVE ROOM", accent=PALETTE["ui_red"], mx=mx, my=my)
        self.ui_buttons.append((r_leave, "back"))

    def _draw_options_menu(self, mx, my):
        self._draw_menu_backdrop(1.0 / 60.0)
        self.assets.draw_text(self.canvas, "OPTIONS & KEY BINDS (CLICK ANY ACTION TO REBIND)", INTERNAL_W // 2, 14, PALETTE["ui_gold"], size="md", center=True)
        self.options_buttons = []

        # 2-Column Compact Keybind Grid (all 13 controls visible at once!)
        for idx, (act_id, label) in enumerate(KEYBIND_LABELS):
            col_i = idx % 2
            row_i = idx // 2
            bx = 16 + col_i * 228
            by = 29 + row_i * 22
            r = pygame.Rect(bx, by, 218, 19)
            waiting = (self.awaiting_rebind_key == act_id)
            hovered = r.collidepoint(mx, my)
            bg = (70, 52, 18) if waiting else ((26, 42, 64) if hovered else (16, 20, 33))
            border = PALETTE["ui_gold"] if waiting else (PALETTE["ui_accent"] if hovered else PALETTE["ui_border"])
            pygame.draw.rect(self.canvas, bg, r, border_radius=2)
            pygame.draw.rect(self.canvas, border, r, 1, border_radius=2)
            self.assets.draw_text(self.canvas, label, r.x + 6, r.y + 4, PALETTE["white"], size="sm")
            ktxt = "PRESS KEY..." if waiting else f"[{self.settings.key_name(act_id)}]"
            self.assets.draw_text(self.canvas, ktxt, r.right - 6, r.y + 4, PALETTE["ui_gold"] if waiting else PALETTE["ui_accent"], size="sm", right=True)
            self.options_buttons.append((r, f"rebind_{act_id}"))

        # Audio & Gameplay Toggles Row
        toggles = [
            (f"SFX:{int(self.settings.sfx_volume * 100)}%", "opt_sfx"),
            (f"MUS:{int(self.settings.music_volume * 100)}%", "opt_music"),
            (f"SHAKE:{'ON' if self.settings.screen_shake else 'OFF'}", "opt_shake"),
            (f"MOUSE AIM:{'ON' if self.settings.mouse_aim else 'OFF'}", "opt_mouse"),
            (f"VFX:{'HIGH' if self.settings.particles_high else 'LOW'}", "opt_particles"),
        ]
        tx = 16
        for lbl, act in toggles:
            tw = 86 if "MOUSE" not in lbl else 104
            r = pygame.Rect(tx, 192, tw, 22)
            self._draw_button(r, lbl, accent=PALETTE["ui_accent"], mx=mx, my=my)
            self.options_buttons.append((r, act))
            tx += tw + 4

        r_reset = pygame.Rect(90, 224, 140, 26)
        self._draw_button(r_reset, "RESET DEFAULTS", accent=PALETTE["ui_red"], mx=mx, my=my)
        self.options_buttons.append((r_reset, "opt_reset"))

        r_back = pygame.Rect(250, 224, 140, 26)
        self._draw_button(r_back, "SAVE & BACK", accent=PALETTE["ui_green"], mx=mx, my=my)
        self.options_buttons.append((r_back, "back"))
        self.ui_buttons = self.options_buttons

    def _draw_pause_overlay(self, mx, my):
        ov = pygame.Surface((INTERNAL_W, INTERNAL_H), pygame.SRCALPHA)
        ov.fill((8, 10, 18, 185))
        self.canvas.blit(ov, (0, 0))
        self.assets.draw_text(self.canvas, "MISSION PAUSED", INTERNAL_W // 2, 54, PALETTE["ui_accent"], size="lg", center=True)

        self.ui_buttons = []
        items = [
            ("RESUME", "resume", PALETTE["ui_green"]),
            ("OPTIONS / KEYBINDS", "goto_options", PALETTE["ui_gold"]),
            ("RESTART", "restart", PALETTE["ui_accent"]),
            ("MAIN MENU", "quit_to_menu", PALETTE["ui_red"]),
        ]
        for idx, (lbl, act, col) in enumerate(items):
            r = pygame.Rect(INTERNAL_W // 2 - 90, 84 + idx * 34, 180, 26)
            self._draw_button(r, lbl, selected=(self.menu_cursor == idx), accent=col, mx=mx, my=my)
            self.ui_buttons.append((r, act))

    def _draw_match_over_overlay(self, mx, my):
        ov = pygame.Surface((INTERNAL_W, INTERNAL_H), pygame.SRCALPHA)
        ov.fill((8, 10, 18, 195))
        self.canvas.blit(ov, (0, 0))

        la = self.world.local_agent
        if self.world.mode == "multiplayer":
            headline = f"CHAMPION: {self.world.winner_name}!"
            hcol = PALETTE["ui_gold"]
        else:
            headline = "MISSION ACCOMPLISHED!" if self.world.victory else "AGENT ELIMINATED"
            hcol = PALETTE["ui_green"] if self.world.victory else PALETTE["ui_red"]

        self.assets.draw_text(self.canvas, headline, INTERNAL_W // 2, 62, hcol, size="lg", center=True)
        if la:
            stats = f"KILLS: {la.kills}   SCORE: {la.score}   LIVES LEFT: {la.lives}"
            self.assets.draw_text(self.canvas, stats, INTERNAL_W // 2, 92, PALETTE["white"], size="md", center=True)

        self.ui_buttons = []
        y0 = 124
        if self.world.mode == "singleplayer" and self.world.victory:
            r_next = pygame.Rect(INTERNAL_W // 2 - 95, y0, 190, 28)
            self._draw_button(r_next, "NEXT MISSION >>", selected=True, accent=PALETTE["ui_green"], mx=mx, my=my)
            self.ui_buttons.append((r_next, "next_mission"))
            y0 += 36

        if self.world.mode != "multiplayer" or not self.net.active or self.net.is_host:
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
                # Sync directly to browser requestAnimationFrame via asyncio.sleep(0) with zero busy-wait stutter!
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
            # Mandatory Pygbag yield to browser requestAnimationFrame every frame!
            await asyncio.sleep(0)
        self.net.close()
        pygame.quit()


async def main():
    game = LutuputuGame()
    await game.run()


if __name__ == "__main__":
    asyncio.run(main())
