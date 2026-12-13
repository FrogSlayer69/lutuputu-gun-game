"""Multi-room tactical combat world:
- Supports Jungle, Sea/Coastal, Facility, Rooftop, Vault, and Bunker themes!
- Animated CC0 Mini-People NPCs, Beach Crabs, Butterflies, Foliage & Waterfalls inside rooms!
- Easier, human-like fun Bots (default Easy mode + toggleable Normal mode).
- Mini Militia Match Timer, Live Points Scoring, Same-Room Multiplayer Spawns, & Off-Screen Opponent Pointers!
"""
import math
import random
import pygame
from src.config import (
    INTERNAL_W,
    INTERNAL_H,
    TILE_SIZE,
    PALETTE,
    SHIELD_MAX_DURABILITY,
    JETPACK_MAX_FUEL,
    FIXED_DT,
    WEAPONS,
    WEAPON_ORDER,
    POWERS,
    POWER_BY_ID,
    MP_MODE_BY_ID,
)
from src.entities import Projectile, Agent, Enemy
from src.vfx import LightningArc, Shockwave, PixelParticle
from src.vehicles import draw_sprite_stack_vehicle


class MiniPerson:
    """Charming animated CC0 background mini-person / beach crab / butterfly inside rooms!"""

    SPEECH = {
        "villager": ["GO AGENT!", "WATCH OUT!", "HERO!", "CHEERS!"],
        "jungle_scout": ["CLEAR AHEAD!", "NICE SHOT!", "JUNGLE SAFE!"],
        "sailor": ["AHOY!", "HOLD THE PIER!", "SEA BREEZE!"],
        "scientist": ["SYSTEMS OK!", "HACK THE GRID!", "DON'T SHOOT!"],
        "elder": ["BE BRAVE!", "USE DOORS!"],
        "crab": ["*SNIP*", "*CLICK*"],
        "butterfly": [""],
    }

    def __init__(self, role, x, floor_px_y, min_x, max_x):
        self.role = role
        self.x = float(x)
        self.base_y = float(floor_px_y)
        self.min_x = float(min_x)
        self.max_x = float(max_x)
        self.dir = random.choice([-1, 1])
        self.speed = 18.0 if role != "crab" else 24.0
        if role == "butterfly":
            self.speed = 22.0
        self.anim = random.uniform(0, 6.2)
        self.pause_timer = random.uniform(0.0, 1.5)
        self.scared_timer = 0.0
        self.chat_timer = 0.0
        self.chat_text = ""

    def update(self, dt, near_agent, loud_combat):
        self.anim += dt * (7.5 if self.scared_timer > 0 else 4.2)
        if loud_combat:
            self.scared_timer = 1.6
            self.chat_text = "!"
            self.chat_timer = 1.0

        if self.scared_timer > 0:
            self.scared_timer -= dt

        if self.chat_timer > 0:
            self.chat_timer -= dt
        elif near_agent and self.role != "butterfly" and random.random() < 0.015:
            lines = self.SPEECH.get(self.role, ["GO!"])
            msg = random.choice(lines)
            if msg:
                self.chat_text = msg
                self.chat_timer = 1.8

        if self.pause_timer > 0 and self.scared_timer <= 0 and self.role != "butterfly":
            self.pause_timer -= dt
            if near_agent:
                self.dir = 1 if near_agent.cx >= self.x else -1
            return

        spd = self.speed * (1.7 if self.scared_timer > 0 else 1.0)
        self.x += self.dir * spd * dt
        if self.x <= self.min_x:
            self.x = self.min_x
            self.dir = 1
            self.pause_timer = random.uniform(0.6, 1.6)
        elif self.x >= self.max_x:
            self.x = self.max_x
            self.dir = -1
            self.pause_timer = random.uniform(0.6, 1.6)
        elif random.random() < 0.008:
            self.pause_timer = random.uniform(0.5, 1.4)

    def draw(self, surf, cam_x, cam_y, assets):
        pack = assets.mini_people.get(self.role)
        if not pack:
            return
        bank = pack["r" if self.dir >= 0 else "l"]
        spr = bank[int(self.anim) % len(bank)]
        sx = int(round(self.x - cam_x - spr.get_width() * 0.5))
        if self.role == "butterfly":
            bob = math.sin(self.anim * 0.9) * 6.0
            sy = int(round(self.base_y - 28 + bob - cam_y))
        else:
            hop = 2 if (self.scared_timer > 0 and int(self.anim * 2) % 2 == 0) else 0
            sy = int(round(self.base_y - cam_y - spr.get_height() - hop))
        surf.blit(spr, (sx, sy))
        if self.chat_timer > 0 and self.chat_text:
            assets.draw_text(surf, self.chat_text, int(self.x - cam_x), sy - 6, (255, 240, 150), size="sm", center=True)


class Room:
    """A single room/hall inside a multi-room Mission Impossible 3 / Contra / Mini Militia map."""

    SOLID_TILES = (1, 3, 5, 6, 7, 8)
    ONEWAY_TILES = (2, 9)
    HAZARD_TILES = (4, 10)

    def __init__(self, data):
        self.id = int(data["id"])
        self.name = data.get("name", f"HALL {self.id + 1}")
        self.theme = data.get("theme", "facility")
        self.cols = max(3, int(data["cols"]))
        self.rows = max(3, int(data["rows"]))
        source_grid = data.get("grid", [])
        if not isinstance(source_grid, list):
            source_grid = []
        self.grid = []
        for ty in range(self.rows):
            source_row = source_grid[ty] if ty < len(source_grid) and isinstance(source_grid[ty], list) else []
            row = []
            for tile in source_row[:self.cols]:
                try:
                    row.append(int(tile))
                except (TypeError, ValueError):
                    row.append(1)
            row.extend([1] * (self.cols - len(row)))
            self.grid.append(row)
        # Rooms use doors for transitions, so open side/bottom edges are malformed
        # geometry. Keep open skies on the top edge for outdoor maps.
        for row in self.grid:
            row[0] = row[-1] = 1
        self.grid[-1] = [1] * self.cols
        self.pixel_w = self.cols * TILE_SIZE
        self.pixel_h = self.rows * TILE_SIZE

        self.doors = [dict(d) for d in data.get("doors", [])]
        self.lasers = [dict(l) for l in data.get("lasers", [])]
        self.terminals = [dict(t) for t in data.get("terminals", [])]
        self.barrels = [{"x": float(b["x"]), "y": float(b["y"]), "hp": 3, "alive": True, "vx": 0.0, "vy": 0.0} for b in data.get("barrels", [])]
        self.spawns = [tuple(s) for s in data.get("spawns", [(32, self.pixel_h - 48)])]
        self.pickups = [dict(p, alive=True, timer=0.0, bob=random.uniform(0, 6.2)) for p in data.get("pickups", [])]
        self.ropes = [dict(r) for r in data.get("ropes", [])]
        if not self.ropes:
            self.ropes = [{"x": self.pixel_w * 0.62, "y1": 48.0, "y2": self.pixel_h - 28.0}]
        self.exit_door = dict(data["exit_door"]) if data.get("exit_door") else None

        # Scenic CC0 props & animated Mini-People!
        self.props = [dict(pr) for pr in data.get("props", [])]
        self.npcs = []
        for nd in data.get("npcs", []):
            self.npcs.append(MiniPerson(nd["role"], nd["x"], nd["y"], nd.get("min_x", nd["x"] - 24), nd.get("max_x", nd["x"] + 24)))
        if not self.npcs:
            self._auto_populate_mini_people()

        self.emp_disabled_timer = 0.0
        self.loud_noise_timer = 0.0
        self.door_flash = {}
        self._tile_surface = None

    def _auto_populate_mini_people(self):
        """Automatically populate safe ledges/floors with theme-appropriate CC0 Mini-People & Foliage!"""
        rng = random.Random(self.id * 97 + self.cols * 13)
        roles_by_theme = {
            "jungle": ["villager", "jungle_scout", "butterfly"],
            "sea": ["sailor", "villager", "crab"],
            "facility": ["scientist", "elder"],
            "vault": ["scientist", "astro"],
            "rooftop": ["jungle_scout", "scientist"],
            "bunker": ["scientist", "elder"],
        }
        roles = roles_by_theme.get(self.theme, ["villager", "scientist"])

        # Scan horizontal spans of safe solid floor or catwalks away from spikes/lasers
        candidates = []
        for ty in range(4, self.rows - 1):
            run_start = None
            for tx in range(3, self.cols - 3):
                below = self.grid[ty][tx]
                above = self.grid[ty - 1][tx]
                above2 = self.grid[ty - 2][tx]
                safe = (below in self.SOLID_TILES or below in self.ONEWAY_TILES) and above == 0 and above2 == 0
                if safe:
                    if run_start is None:
                        run_start = tx
                else:
                    if run_start is not None and (tx - run_start) >= 5:
                        candidates.append((run_start + 1, tx - 2, ty))
                    run_start = None
            if run_start is not None and (self.cols - 3 - run_start) >= 5:
                candidates.append((run_start + 1, self.cols - 4, ty))

        rng.shuffle(candidates)
        for sx0, sx1, fy in candidates[:3]:
            mid_px = ((sx0 + sx1) * 0.5) * TILE_SIZE
            role = rng.choice(roles)
            self.npcs.append(MiniPerson(role, mid_px, fy * TILE_SIZE, sx0 * TILE_SIZE + 4, sx1 * TILE_SIZE - 4))
            # Add scenic CC0 plants/trees/fences on Jungle & Sea ledges!
            if self.theme == "jungle":
                self.props.append({"kind": rng.choice(["fern1", "fern2", "bush_round", "tree_oak", "mushroom"]), "x": sx0 * TILE_SIZE, "y": fy * TILE_SIZE - 16})
            elif self.theme == "sea":
                self.props.append({"kind": rng.choice(["wood_fence", "sign_right"]), "x": sx0 * TILE_SIZE, "y": fy * TILE_SIZE - 16})

    def get_tile_surface(self, assets):
        if self._tile_surface is None:
            surf = pygame.Surface((self.pixel_w, self.pixel_h), pygame.SRCALPHA)
            tiles = assets.tiles
            for ty in range(self.rows):
                row = self.grid[ty]
                py = ty * TILE_SIZE
                for tx in range(self.cols):
                    t = row[tx]
                    if t in tiles:
                        surf.blit(tiles[t], (tx * TILE_SIZE, py))
            # Bake static CC0 foliage/fence props onto the fast single-blit tile layer!
            for pr in self.props:
                sp = assets.cc0.get(pr["kind"])
                if sp is not None:
                    surf.blit(sp, (int(pr["x"]), int(pr["y"])))
            self._tile_surface = surf
        return self._tile_surface

    def tile_at(self, tx, ty):
        if tx < 0 or ty < 0 or tx >= self.cols or ty >= self.rows:
            return 1
        return self.grid[ty][tx]

    def is_solid_tile(self, t):
        return t in self.SOLID_TILES

    def is_solid_px(self, px, py):
        return self.is_solid_tile(self.tile_at(int(px // TILE_SIZE), int(py // TILE_SIZE)))

    def is_oneway_px(self, px, py):
        return self.tile_at(int(px // TILE_SIZE), int(py // TILE_SIZE)) in self.ONEWAY_TILES

    def rect_collides_solid(self, rect):
        if rect.left < 0 or rect.right > self.pixel_w or rect.top < 0:
            return True
        x0 = max(0, rect.left // TILE_SIZE)
        x1 = min(self.cols - 1, (rect.right - 1) // TILE_SIZE)
        y0 = max(0, rect.top // TILE_SIZE)
        y1 = min(self.rows - 1, (rect.bottom - 1) // TILE_SIZE)
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                if self.is_solid_tile(self.grid[ty][tx]):
                    return True
        return False

    def get_solid_rects_near(self, rect):
        out = []
        x0 = max(0, (rect.left // TILE_SIZE) - 1)
        x1 = min(self.cols - 1, (rect.right // TILE_SIZE) + 1)
        y0 = max(0, (rect.top // TILE_SIZE) - 1)
        y1 = min(self.rows - 1, (rect.bottom // TILE_SIZE) + 1)
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                if self.is_solid_tile(self.grid[ty][tx]):
                    out.append(pygame.Rect(tx * TILE_SIZE, ty * TILE_SIZE, TILE_SIZE, TILE_SIZE))
        return out

    def get_oneway_rects_near(self, rect):
        out = []
        x0 = max(0, (rect.left // TILE_SIZE) - 1)
        x1 = min(self.cols - 1, (rect.right // TILE_SIZE) + 1)
        y0 = max(0, (rect.top // TILE_SIZE) - 1)
        y1 = min(self.rows - 1, (rect.bottom // TILE_SIZE) + 1)
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                if self.grid[ty][tx] in self.ONEWAY_TILES:
                    out.append(pygame.Rect(tx * TILE_SIZE, ty * TILE_SIZE, TILE_SIZE, 5))
        return out

    def standing_on_oneway_only(self, rect):
        foot_y = (rect.bottom + 1) // TILE_SIZE
        if foot_y >= self.rows:
            return False
        x0 = max(0, rect.left // TILE_SIZE)
        x1 = min(self.cols - 1, (rect.right - 1) // TILE_SIZE)
        saw_ow = False
        for tx in range(x0, x1 + 1):
            t = self.grid[foot_y][tx]
            if self.is_solid_tile(t):
                return False
            if t in self.ONEWAY_TILES:
                saw_ow = True
        return saw_ow

    def touches_hazard(self, rect):
        x0 = max(0, rect.left // TILE_SIZE)
        x1 = min(self.cols - 1, (rect.right - 1) // TILE_SIZE)
        y0 = max(0, rect.top // TILE_SIZE)
        y1 = min(self.rows - 1, (rect.bottom - 1) // TILE_SIZE)
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                if self.grid[ty][tx] in self.HAZARD_TILES:
                    spike_rect = pygame.Rect(tx * TILE_SIZE + 1, ty * TILE_SIZE + 6, TILE_SIZE - 2, TILE_SIZE - 6)
                    if rect.colliderect(spike_rect):
                        return True
        return False

    def has_line_of_sight(self, x1, y1, x2, y2):
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(2, int(dist // 10))
        for i in range(1, steps):
            f = i / steps
            if self.is_solid_px(x1 + (x2 - x1) * f, y1 + (y2 - y1) * f):
                return False
        return True


class CombatWorld:
    """Simulates multi-room combat, doors, Mini-People, Mini-Militia scoring/timer, & multiplayer sync."""

    def __init__(
        self,
        level_data,
        mode,
        settings,
        assets,
        audio,
        vfx,
        local_slot=0,
        bot_difficulty="easy",
        game_mode="dm",
        match_duration=210,
        mp_lives=5,
    ):
        self.level_data = level_data
        self.mode = mode
        self.settings = settings
        self.assets = assets
        self.audio = audio
        self.vfx = vfx
        self.local_slot = local_slot
        self.bot_difficulty = bot_difficulty  # "easy" (default!) or "normal"
        self.game_mode = game_mode if game_mode in MP_MODE_BY_ID else "dm"
        self.unlimited_lives = (mode == "multiplayer" and (self.game_mode == "brawl" or int(mp_lives) <= 0))

        self.title = level_data.get("name", "FACILITY")
        self.rooms = {int(r["id"]): Room(r) for r in level_data["rooms"]}
        for room in self.rooms.values():
            for pickup in room.pickups:
                self._snap_pickup_to_surface(room, pickup)
        self.agents = {}
        self.enemies = []
        self.projectiles = []
        self.portals = []
        self.mines = []
        self.cosmetic_drops = []
        self.chat_messages = []
        self.hide_boxes = []
        self.hack_progress = {0: 0.0, 1: 0.0}
        self.hack_radius = 32.0
        start_room_id = int(level_data.get("start_room", min(self.rooms)))
        start_room = self.rooms.get(start_room_id, self.rooms[min(self.rooms)])
        self.hack_node = (start_room.id, start_room.pixel_w * 0.5, start_room.pixel_h - 32.0)
        self.mode_bomb_site = (start_room.id, start_room.pixel_w - 40.0, start_room.pixel_h - 28.0)
        self.mode_bomb = {"planted": False, "timer": 0.0, "team": 0, "progress": 0.0}
        self.pass_bomb_holder = 0
        self.pass_bomb_timer = 12.0
        self.jet_warning = None
        self.next_jet_bomb = 14.0
        self.jet_fighter_run = None
        self.next_jet_fighter = 7.0
        self.next_medkit_spawn = random.uniform(12.0, 18.0)
        self.next_grenade_spawn = random.uniform(23.0, 34.0)
        self.next_steel_umbrella_spawn = random.uniform(58.0, 82.0)
        for rid, room in self.rooms.items():
            # Place the 20px crate on top of the guaranteed bottom floor row. The
            # previous y=height-32 embedded it in the floor, so bullets hit terrain first.
            self.hide_boxes.append({"id": rid, "room": rid, "x": room.pixel_w * 0.5 - 8, "y": room.pixel_h - 52, "hp": 3, "max_hp": 3, "alive": True, "occupant": None, "cracks": [], "damage_flash": 0.0})
        if self.game_mode == "doors":
            self._add_extra_door_links()
        self.next_proj_id = 1
        self.next_enemy_id = 1

        self.cam_x = 0.0
        self.cam_look_x = 0.0
        self.cam_y = 0.0
        self._render_previous = {"agents": {}, "enemies": {}, "projectiles": {}, "camera": (0.0, 0.0)}
        self.room_wipe_timer = 0.0
        self.room_wipe_label = ""
        self.clock_time = 0.0
        self.match_timer = float(max(20, int(match_duration)))
        self.last_countdown_sec = -1
        self.post_match_timer = 5.5
        self.killfeed = []

        self.match_over = False
        self.victory = False
        self.winner_name = ""
        self.net_events_out = []
        self.fps_display = 60
        self.ping_display = 0

        for r_data in level_data["rooms"]:
            rid = int(r_data["id"])
            for e in r_data.get("enemies", []):
                self.enemies.append(Enemy(self.next_enemy_id, e["kind"], e["x"], e["y"], room_id=rid))
                self.next_enemy_id += 1

    def _snap_pickup_to_surface(self, room, pickup):
        """Ground a pickup on the nearest platform below its authored position."""
        sprite = self.assets.pickups.get(pickup.get("kind"), self.assets.pickups["weapon"])
        column = max(0, min(room.cols - 1, int((pickup["x"] + sprite.get_width() * 0.5) // TILE_SIZE)))
        first_row = max(0, min(room.rows - 1, int(pickup["y"] // TILE_SIZE)))
        for tile_row in range(first_row, room.rows):
            if room.tile_at(column, tile_row) in room.SOLID_TILES + room.ONEWAY_TILES:
                surface_y = tile_row * TILE_SIZE
                pickup["y"] = float(surface_y - sprite.get_height())
                pickup["support_y"] = surface_y
                return surface_y
        pickup["support_y"] = None
        return None

    def add_agent(self, slot_id, name, color, lives=5, is_bot=False, is_remote=False, char_idx=None):
        """Spawn ALL players in start_room (Room 0) at clear visible positions so players IMMEDIATELY see each other!"""
        start_room = int(self.level_data.get("start_room", 0))
        if start_room not in self.rooms:
            start_room = sorted(self.rooms.keys())[0]
        spawns = self.rooms[start_room].spawns
        sx, sy = spawns[slot_id % len(spawns)]
        if len(spawns) == 1 and slot_id > 0:
            sx = min(self.rooms[start_room].pixel_w - 48, sx + slot_id * 36)
        eff_lives = 99 if self.unlimited_lives else max(1, int(lives))
        ag = Agent(
            slot_id, name, color, sx, sy, room_id=start_room, lives=eff_lives,
            is_bot=is_bot, is_remote=is_remote, char_idx=char_idx,
        )
        if slot_id == self.local_slot:
            profile = getattr(self.settings, "profile", {})
            ag.cosmetics = dict(profile.get("equipped_cosmetics", {}))
        if self.mode == "multiplayer":
            ag.give_power("spread_bullet")
            ag.give_power("phase_dash")
            ag.give_power("double_jump")
            ag.apply_mode_loadout(self.game_mode)
        self.agents[slot_id] = ag
        if slot_id == self.local_slot:
            self.snap_camera_to(ag)
        return ag

    def _add_extra_door_links(self):
        """Add safe, paired room shortcuts for the dedicated Doors arena mode."""
        room_ids = sorted(self.rooms)
        if len(room_ids) < 2:
            return
        for index, rid in enumerate(room_ids):
            target = room_ids[(index + 1) % len(room_ids)]
            room, dest = self.rooms[rid], self.rooms[target]
            did = f"arena_link_{rid}_{target}"
            back = f"arena_link_{target}_{rid}"
            if not any(d.get("id") == did for d in room.doors):
                room.doors.append({"id": did, "x": room.pixel_w * 0.50 - 10, "y": room.pixel_h - 54, "target_room": target, "target_door": back, "label": "FAST LINK", "color": (100, 235, 255)})
            if not any(d.get("id") == back for d in dest.doors):
                dest.doors.append({"id": back, "x": dest.pixel_w * 0.32 - 10, "y": dest.pixel_h - 54, "target_room": rid, "target_door": did, "label": "FAST LINK", "color": (100, 235, 255)})

    def is_near_interactable(self, agent):
        if not agent or not agent.alive:
            return False
        if agent.hidden_box_id is not None:
            return True
        room = self.rooms.get(agent.room_id)
        if not room:
            return False
        for box in self.hide_boxes:
            if box["alive"] and box["room"] == agent.room_id and box["occupant"] is None:
                if math.hypot(agent.cx - (box["x"] + 8), agent.cy - (box["y"] + 8)) <= 24.0:
                    return True
        for term in room.terminals:
            if not term.get("hacked") and math.hypot((term["x"] + 7) - agent.cx, (term["y"] + 10) - agent.cy) <= 24.0:
                return True
        if room.exit_door and self.mode in ("singleplayer", "editor_test"):
            ed = room.exit_door
            if math.hypot((ed["x"] + 10) - agent.cx, (ed["y"] + 14) - agent.cy) <= 24.0:
                return True
        for door in room.doors:
            if math.hypot((door["x"] + 10) - agent.cx, (door["y"] + 14) - agent.cy) <= 24.0:
                return True
        return False

    def get_agent(self, slot_id):
        return self.agents.get(slot_id)

    @property
    def local_agent(self):
        return self.agents.get(self.local_slot)

    def pick_spawn_for(self, agent):
        if self.mode == "multiplayer":
            # Prefer spawning in the room where most action/players are so players always find each other!
            living_rooms = [a.room_id for a in self.agents.values() if a.alive and a.slot_id != agent.slot_id]
            rid = random.choice(living_rooms) if living_rooms else int(self.level_data.get("start_room", 0))
            sx, sy = random.choice(self.rooms[rid].spawns)
            return sx, sy, rid
        rid = agent.room_id if agent.room_id in self.rooms else sorted(self.rooms.keys())[0]
        sx, sy = self.rooms[rid].spawns[0]
        return sx, sy, rid

    def snap_camera_to(self, agent):
        room = self.rooms[agent.room_id]
        self.cam_look_x = 0.0
        self.cam_x = float(max(0.0, min(max(0.0, room.pixel_w - INTERNAL_W), math.floor(agent.cx) - INTERNAL_W // 2)))
        self.cam_y = float(max(0.0, min(max(0.0, room.pixel_h - INTERNAL_H), math.floor(agent.cy - INTERNAL_H * 0.5))))

    def add_killfeed(self, msg):
        self.killfeed.append([msg, 4.2])
        if len(self.killfeed) > 4:
            self.killfeed.pop(0)

    def spawn_projectile(
        self, owner_id, team, room_id, x, y, vx, vy, damage,
        kind="bullet", color=(255, 235, 130), bounces=0, pierce=False, homing=False, from_network=False,
    ):
        if room_id in self.rooms:
            self.rooms[room_id].loud_noise_timer = 0.4
        p = Projectile(
            self.next_proj_id, owner_id, team, room_id, x, y, vx, vy, damage,
            kind=kind, color=color, bounces=bounces, pierce=pierce, homing=homing,
        )
        self.next_proj_id += 1
        self.projectiles.append(p)
        shooter_ag = self.get_agent(owner_id)
        if self.mode == "multiplayer" and not from_network and shooter_ag is not None and not shooter_ag.is_remote:
            self.net_events_out.append({
                "t": "shot",
                "slot": owner_id,
                "room": room_id,
                "x": round(x, 1),
                "y": round(y, 1),
                "vx": round(vx, 1),
                "vy": round(vy, 1),
                "dmg": damage,
                "kind": kind,
                "col": list(color),
                "b": bounces,
            })
        return p

    def fire_laser(self, agent, mx, my, angle, damage, from_network=False):
        """Short, limited-charge hitscan beam that stops at the first wall."""
        room = self.rooms[agent.room_id]
        ex, ey = mx, my
        distance = 0
        for distance in range(0, 361, 2):
            px = mx + math.cos(angle) * distance
            py = my + math.sin(angle) * distance
            if px < 0 or py < 0 or px >= room.pixel_w or py >= room.pixel_h or room.is_solid_px(px, py):
                break
            ex, ey = px, py
        beam_length = math.hypot(ex - mx, ey - my)
        box_hit = self._first_hide_box_on_ray(agent.room_id, mx, my, ex, ey)
        if box_hit:
            box, hx, hy, beam_length = box_hit
            ex, ey = hx, hy
            self._damage_hide_box(box, damage, hx, hy, agent.slot_id, angle)
        targets = self.enemies if self.mode in ("singleplayer", "editor_test") else self.agents.values()
        for target in targets:
            if not target.alive or target.room_id != agent.room_id or target is agent:
                continue
            if self.mode == "multiplayer" and target.slot_id == agent.slot_id:
                continue
            for step in range(0, max(1, int(beam_length)), 2):
                hx = mx + math.cos(angle) * step
                hy = my + math.sin(angle) * step
                if target.hit_test_point(hx, hy, self.assets, self.cam_x, self.cam_y):
                    dealt = damage
                    if isinstance(target, Agent):
                        region = target.body_region_at(hx, hy, self.assets, self.cam_x, self.cam_y)
                        dealt = max(1, int(damage * {"head": 3.0, "torso": 1.0, "limb": 0.7}[region]))
                        target.take_damage(dealt, hx, self, attacker_slot=agent.slot_id, ignore_shield=not target.shield_blocks_point(hx, hy, self.assets, self.cam_x, self.cam_y))
                    else:
                        target.take_damage(dealt, hx, self, attacker_agent=agent, ignore_shield=not self._enemy_shield_blocks(target, hx, hy))
                    break
        if self.local_agent and agent.room_id == self.local_agent.room_id:
            self.vfx.arcs.append(LightningArc(mx, my, ex, ey, color=(255, 35, 90), life=0.12, jitter=0.7))
            self.vfx.emit_sparks(ex, ey, 4, angle + math.pi, 0.5, (80, 160), (255, 45, 95))
        if not agent.is_remote and not from_network and self.mode == "multiplayer":
            self.net_events_out.append({"t": "laser", "slot": agent.slot_id, "room": agent.room_id, "mx": round(mx, 1), "my": round(my, 1), "ang": round(angle, 3), "dmg": damage})

    def _enemy_shield_blocks(self, enemy, x, y):
        parts = enemy.hit_parts(self.assets, self.cam_x, self.cam_y)
        if enemy.shield_hp <= 0 or len(parts) < 2:
            return False
        mask, rect = parts[-1]
        px, py = int(x - self.cam_x) - rect.x, int(y - self.cam_y) - rect.y
        return 0 <= px < rect.w and 0 <= py < rect.h and bool(mask.get_at((px, py)))

    def apply_gravity_field(self, agent, push=False, from_network=False):
        """Directional tractor/repulsor field that changes motion without dealing damage."""
        angle = agent.aim_angle
        ux, uy = math.cos(angle), math.sin(angle)
        origin_x, origin_y = agent.cx + ux * 10, agent.cy + uy * 4
        sign = 1.0 if push else -1.0
        radius = 150.0
        for target in list(self.agents.values()) + self.enemies:
            if not target.alive or target.room_id != agent.room_id or target is agent:
                continue
            if isinstance(target, Agent) and (target.is_remote or target.hidden_box_id is not None):
                continue
            dx, dy = target.cx - origin_x, target.cy - origin_y
            distance = math.hypot(dx, dy)
            if distance > radius or distance < 1.0 or (dx * ux + dy * uy) / distance < 0.45:
                continue
            strength = 520.0 * (1.0 - distance / radius) * sign
            target.vx += (dx / distance) * strength * FIXED_DT
            target.vy += (dy / distance) * strength * FIXED_DT
        room = self.rooms[agent.room_id]
        for barrel in room.barrels:
            if not barrel["alive"]:
                continue
            dx, dy = barrel["x"] + 6 - origin_x, barrel["y"] + 8 - origin_y
            distance = math.hypot(dx, dy)
            if 1 < distance < radius and (dx * ux + dy * uy) / distance > 0.35:
                strength = 360.0 * (1.0 - distance / radius) * sign
                barrel["vx"] = barrel.get("vx", 0.0) + dx / distance * strength * FIXED_DT
                barrel["vy"] = barrel.get("vy", 0.0) + dy / distance * strength * FIXED_DT
        for projectile in self.projectiles:
            if not projectile.alive or projectile.room_id != agent.room_id or projectile.owner_id == agent.slot_id:
                continue
            dx, dy = projectile.x - origin_x, projectile.y - origin_y
            distance = math.hypot(dx, dy)
            if 1 < distance < radius and (dx * ux + dy * uy) / distance > 0.25:
                strength = 480.0 * (1.0 - distance / radius) * sign
                projectile.vx += dx / distance * strength * FIXED_DT
                projectile.vy += dy / distance * strength * FIXED_DT
        if not agent.is_remote and not from_network and self.mode == "multiplayer":
            self.net_events_out.append({"t": "gravity", "slot": agent.slot_id, "room": agent.room_id, "x": round(origin_x, 1), "y": round(origin_y, 1), "ang": round(angle, 3), "push": bool(push)})

    def fire_portal(self, agent, mx, my, angle, from_network=False):
        room = self.rooms[agent.room_id]
        x = y = None
        for distance in range(0, 361, 2):
            px, py = mx + math.cos(angle) * distance, my + math.sin(angle) * distance
            if px < 0 or py < 0 or px >= room.pixel_w or py >= room.pixel_h or room.is_solid_px(px, py):
                if 0 <= px < room.pixel_w and 0 <= py < room.pixel_h:
                    x, y = px - math.cos(angle) * 2, py - math.sin(angle) * 2
                break
        if x is None:
            self.vfx.add_text(agent.cx, agent.y - 12, "PORTAL NEEDS A WALL", (255, 160, 90))
            return False
        owned = [p for p in self.portals if p["owner"] == agent.slot_id and p["room"] == agent.room_id]
        if len(owned) >= 2:
            oldest = min(owned, key=lambda p: p["created"])
            self.portals.remove(oldest)
        portal = {"owner": agent.slot_id, "room": agent.room_id, "x": x, "y": y, "angle": (angle + math.pi) % math.tau, "created": self.clock_time, "color": tuple(agent.color)}
        self.portals.append(portal)
        if not agent.is_remote and not from_network and self.mode == "multiplayer":
            self.net_events_out.append({"t": "portal", "slot": agent.slot_id, "room": agent.room_id, "x": round(x, 1), "y": round(y, 1), "ang": round(portal["angle"], 3), "col": list(agent.color)})
        return True

    def _portal_pair(self, portal):
        pair = [p for p in self.portals if p["owner"] == portal["owner"] and p["room"] == portal["room"]]
        return next((p for p in pair if p is not portal), None)

    def _teleport_agent(self, agent):
        if getattr(agent, "portal_cooldown", 0.0) > 0:
            return
        for portal in self.portals:
            if portal["room"] != agent.room_id or math.hypot(agent.cx - portal["x"], agent.cy - portal["y"]) > 9.0:
                continue
            exit_portal = self._portal_pair(portal)
            if not exit_portal:
                continue
            rotation = exit_portal["angle"] - portal["angle"] + math.pi
            c, s = math.cos(rotation), math.sin(rotation)
            vx, vy = agent.vx, agent.vy
            agent.vx, agent.vy = vx * c - vy * s, vx * s + vy * c
            agent.x = exit_portal["x"] + math.cos(exit_portal["angle"]) * 12 - agent.w * 0.5
            agent.y = exit_portal["y"] + math.sin(exit_portal["angle"]) * 12 - agent.h * 0.5
            agent.portal_cooldown = 0.45
            if not agent.is_remote and self.mode == "multiplayer":
                self.net_events_out.append({"t": "door", "slot": agent.slot_id, "room": agent.room_id, "x": round(agent.x, 1), "y": round(agent.y, 1)})
            return

    def _teleport_projectile(self, projectile):
        for portal in self.portals:
            if portal["room"] != projectile.room_id or portal["owner"] != projectile.owner_id or math.hypot(projectile.x - portal["x"], projectile.y - portal["y"]) > 7.0:
                continue
            exit_portal = self._portal_pair(portal)
            if not exit_portal:
                continue
            rotation = exit_portal["angle"] - portal["angle"] + math.pi
            c, s = math.cos(rotation), math.sin(rotation)
            vx, vy = projectile.vx, projectile.vy
            projectile.vx, projectile.vy = vx * c - vy * s, vx * s + vy * c
            projectile.x = exit_portal["x"] + math.cos(exit_portal["angle"]) * 10
            projectile.y = exit_portal["y"] + math.sin(exit_portal["angle"]) * 10
            return

    def swing_katana(self, agent, angle, from_network=False):
        """Damage only if the drawn blade segment overlaps a non-transparent target pixel."""
        samples = []
        for distance in range(12, 31, 2):
            px = agent.cx + math.cos(angle) * distance
            py = agent.cy + math.sin(angle) * distance
            for side in (-2, 0, 2):
                samples.append((px - math.sin(angle) * side, py + math.cos(angle) * side))
        targets = self.enemies if self.mode in ("singleplayer", "editor_test") else self.agents.values()
        for target in targets:
            if not target.alive or target is agent or target.room_id != agent.room_id:
                continue
            if isinstance(target, Agent) and target.slot_id == agent.slot_id:
                continue
            hit = next(((x, y) for x, y in samples if target.hit_test_point(x, y, self.assets, self.cam_x, self.cam_y)), None)
            if hit is None:
                continue
            if isinstance(target, Agent):
                target.take_damage(target.max_hp, hit[0], self, attacker_slot=agent.slot_id, ignore_shield=not target.shield_blocks_point(hit[0], hit[1], self.assets, self.cam_x, self.cam_y))
            else:
                target.take_damage(target.hp, hit[0], self, attacker_agent=agent, ignore_shield=not self._enemy_shield_blocks(target, hit[0], hit[1]))
        if not agent.is_remote and not from_network and self.mode == "multiplayer":
            self.net_events_out.append({"t": "katana", "slot": agent.slot_id, "room": agent.room_id, "ang": round(angle, 3)})

    def throw_grenade(self, agent, from_network=False):
        if self.game_mode == "pass_bomb":
            if agent.slot_id != self.pass_bomb_holder:
                return False
            kind, damage, color = "pass_bomb", 20, (255, 75, 70)
            self.pass_bomb_holder = -1
        else:
            if agent.grenades <= 0:
                return False
            agent.grenades -= 1
            kind, damage, color = "grenade", 8, (255, 170, 65)
        angle = agent.aim_angle
        self.spawn_projectile(agent.slot_id, f"agent_{agent.slot_id}" if self.mode == "multiplayer" else "player", agent.room_id, agent.cx + math.cos(angle) * 9, agent.cy + math.sin(angle) * 7, math.cos(angle) * 210, math.sin(angle) * 210 - 115, damage, kind, color)
        self.projectiles[-1].bounces = 1
        self.projectiles[-1].last_tick = 3
        if not agent.is_remote and not from_network and self.mode == "multiplayer":
            self.net_events_out.append({"t": "grenade", "slot": agent.slot_id, "room": agent.room_id, "x": round(agent.cx, 1), "y": round(agent.cy, 1), "ang": round(angle, 3), "kind": kind})
        return True

    def place_mine(self, agent, from_network=False):
        if agent.mine_charges <= 0:
            return False
        agent.mine_charges -= 1
        mine = {"owner": agent.slot_id, "room": agent.room_id, "x": agent.cx, "y": agent.y + agent.h - 2, "arm": 0.75, "alive": True, "hidden": True}
        self.mines.append(mine)
        if not agent.is_remote and not from_network and self.mode == "multiplayer":
            self.net_events_out.append({"t": "mine", "slot": agent.slot_id, "room": agent.room_id, "x": round(mine["x"], 1), "y": round(mine["y"], 1)})
        return True

    def fire_drone(self, agent, angle, damage=2):
        if not agent.drone_active or not agent.power_active("remote_drone"):
            return False
        self.spawn_projectile(agent.slot_id, f"agent_{agent.slot_id}" if self.mode == "multiplayer" else "player", agent.room_id, agent.drone_x, agent.drone_y, math.cos(angle) * 330, math.sin(angle) * 330, max(1, damage), "bullet", (90, 230, 255))
        return True

    def pick_seeker_target(self, agent, angle):
        targets = self.enemies if self.mode in ("singleplayer", "editor_test") else self.agents.values()
        candidates = []
        for target in targets:
            if not target.alive or target is agent or target.room_id != agent.room_id:
                continue
            if isinstance(target, Agent) and (target.slot_id == agent.slot_id or target.hidden_box_id is not None):
                continue
            if getattr(target, "camo_timer", 0.0) > 0:
                continue
            dx, dy = target.cx - agent.cx, target.cy - agent.cy
            distance = math.hypot(dx, dy)
            diff = (math.atan2(dy, dx) - angle + math.pi) % math.tau - math.pi
            if distance <= 280.0 and abs(diff) <= math.radians(34.0):
                candidates.append((distance, getattr(target, "slot_id", getattr(target, "id", None))))
        return min(candidates, default=(0.0, None))[1]

    def fire_railgun(self, agent, mx, my, angle, damage, from_network=False):
        room = self.rooms[agent.room_id]
        room.loud_noise_timer = 0.6
        step = 6.0
        ex, ey = mx, my
        wall_hits = 0
        for i in range(1, int(420.0 / step)):
            px = mx + math.cos(angle) * (i * step)
            py = my + math.sin(angle) * (i * step)
            if px < 0 or py < 0 or px >= room.pixel_w or py >= room.pixel_h:
                ex, ey = px, py
                break
            if room.is_solid_px(px, py):
                wall_hits += 1
                if wall_hits > 3:
                    ex, ey = px, py
                    break
            ex, ey = px, py

        box_hit = self._first_hide_box_on_ray(agent.room_id, mx, my, ex, ey)
        if box_hit:
            box, hx, hy, _ = box_hit
            self._damage_hide_box(box, damage, hx, hy, agent.slot_id, angle)

        if self.local_agent and agent.room_id == self.local_agent.room_id:
            self.vfx.arcs.append(LightningArc(mx, my, ex, ey, color=(0, 255, 240), life=0.16, jitter=1.4))
            self.vfx.emit_sparks(ex, ey, 5, angle + math.pi, 0.7, (80, 190), (0, 255, 240))

        if self.mode in ("singleplayer", "editor_test"):
            for e in self.enemies:
                if e.alive and e.room_id == agent.room_id:
                    if any(e.hit_test_point(mx + math.cos(angle) * d, my + math.sin(angle) * d, self.assets, self.cam_x, self.cam_y)
                           for d in range(0, int(math.hypot(ex - mx, ey - my)) + 1)):
                        e.take_damage(damage, mx, self, attacker_agent=agent, ignore_shield=True)
        else:
            for other in self.agents.values():
                if other.slot_id != agent.slot_id and other.alive and other.room_id == agent.room_id:
                    if any(other.hit_test_point(mx + math.cos(angle) * d, my + math.sin(angle) * d, self.assets, self.cam_x, self.cam_y)
                           for d in range(0, int(math.hypot(ex - mx, ey - my)) + 1)):
                        bleed = max(2, damage // 2) if other.shield_up else damage
                        other.take_damage(bleed, mx, self, attacker_slot=agent.slot_id, ignore_shield=True)

        for b in room.barrels:
            if b["alive"] and self._point_line_dist(b["x"] + 6, b["y"] + 8, mx, my, ex, ey) <= 10.0:
                b["alive"] = False
                self._explode_at(agent.room_id, b["x"] + 6, b["y"] + 8, 42.0, 8, agent.slot_id)

        if not agent.is_remote and not from_network and self.mode == "multiplayer":
            self.net_events_out.append({
                "t": "rail",
                "slot": agent.slot_id,
                "room": agent.room_id,
                "mx": round(mx, 1),
                "my": round(my, 1),
                "ang": round(angle, 3),
                "dmg": damage,
            })

    @staticmethod
    def _point_line_dist(px, py, x1, y1, x2, y2):
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        if l2 <= 0.01:
            return math.hypot(px - x1, py - y1)
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
        return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

    def expose_hidden_agent(self, agent):
        box_id = agent.hidden_box_id
        for box in self.hide_boxes:
            if box["id"] == box_id and box.get("occupant") == agent.slot_id:
                box["occupant"] = None
                box["alive"] = False
                break
        agent.hidden_box_id = None

    def _first_hide_box_on_ray(self, room_id, x1, y1, x2, y2):
        distance = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(distance / 2.0))
        boxes = [box for box in self.hide_boxes if box["alive"] and box["room"] == room_id]
        for step in range(steps + 1):
            along = distance * step / steps
            x = x1 + (x2 - x1) * step / steps
            y = y1 + (y2 - y1) * step / steps
            for box in boxes:
                if pygame.Rect(int(box["x"]), int(box["y"]), 16, 20).inflate(2, 2).collidepoint(int(x), int(y)):
                    return box, x, y, along
        return None

    def _damage_hide_box(self, box, damage, x, y, owner_id, angle=0.0):
        if not box.get("alive") or int(damage) <= 0:
            return False
        impact = max(1, min(3, int(damage) // 3))
        box["hp"] = max(0, int(box.get("hp", 3)) - impact)
        box["damage_flash"] = 0.10
        local_x = max(2, min(13, int(x - box["x"])))
        local_y = max(2, min(17, int(y - box["y"])))
        box.setdefault("cracks", []).append((local_x, local_y))
        self.vfx.emit_wood_splinters(x, y, count=3, direction=angle + math.pi, spread=0.75, speed_range=(35, 105), life_range=(0.20, 0.43))
        self.audio.play("hit", 0.26)
        self.rooms[box["room"]].loud_noise_timer = max(self.rooms[box["room"]].loud_noise_timer, 0.45)
        if box["hp"] > 0:
            return True

        box["alive"] = False
        center_x, center_y = box["x"] + 8, box["y"] + 10
        self.vfx.emit_wood_splinters(center_x, center_y, count=18, direction=angle + math.pi, spread=math.pi, speed_range=(65, 205), life_range=(0.48, 0.95))
        self.vfx.emit_sparks(x, y, 5, angle + math.pi, 1.2, (70, 155), (225, 181, 117), scale=1.25, gravity=240.0)
        self.vfx.shockwaves.append(Shockwave(center_x, center_y, max_radius=15.0, speed=185.0, color=(213, 165, 101)))
        self.vfx.add_shake(1.5)
        self.audio.play("hit", 0.9)
        self.add_killfeed("HIDEOUT DESTROYED")
        self.vfx.add_text(center_x, box["y"] - 2, "COVER BROKEN", (230, 184, 116))

        occupant = self.agents.get(box.get("occupant"))
        if occupant and occupant.alive:
            self.leave_hide_box(occupant)
            occupant.vx = math.cos(angle) * 70.0
            occupant.vy = min(occupant.vy, -62.0)
            occupant.take_damage(max(1, min(4, int(damage) // 4)), x, self, attacker_slot=owner_id, ignore_shield=True)
        box["occupant"] = None
        return True

    def _projectile_contact(self, projectile, target):
        """Return the first visible pixel touched by the drawn projectile footprint."""
        if projectile.kind in ("plasma", "tesla", "flame", "fireworks", "net", "grenade", "bomb_arc", "pass_bomb", "jet_bomb") or projectile.team == "enemy":
            radius = 3 if projectile.kind in ("plasma", "tesla", "flame") else (6 if projectile.kind == "net" else 2)
            for oy in range(-radius, radius + 1):
                for ox in range(-radius, radius + 1):
                    if ox * ox + oy * oy > radius * radius:
                        continue
                    x, y = projectile.x + ox, projectile.y + oy
                    region = target.collision_region_at(x, y, self.assets, self.cam_x, self.cam_y)
                    if region:
                        return x, y, region
            return None
        speed = math.hypot(projectile.vx, projectile.vy)
        if speed <= 0.001:
            speed = 1.0
        ux, uy = projectile.vx / speed, projectile.vy / speed
        length = 6 if projectile.kind in ("rocket", "missile", "seeker") else 5
        for back in range(length + 1):
            cx, cy = projectile.x - ux * back, projectile.y - uy * back
            for side in (-1, 0, 1):
                x, y = cx - uy * side, cy + ux * side
                region = target.collision_region_at(x, y, self.assets, self.cam_x, self.cam_y)
                if region:
                    return x, y, region
        return None

    def _apply_projectile_hit(self, projectile, target, shooter):
        contact = self._projectile_contact(projectile, target)
        if not contact:
            return False
        x, y, region = contact
        if projectile.kind == "net":
            if isinstance(target, Agent):
                target.trapped_timer = max(target.trapped_timer, 3.0)
                self.vfx.add_text(target.cx, target.y - 10, "TRAPPED!", (120, 255, 190))
            return True
        if projectile.kind == "pass_bomb":
            if isinstance(target, Agent) and target.slot_id != projectile.owner_id:
                self.pass_bomb_holder = target.slot_id
                self.pass_bomb_timer = max(3.0, projectile.fuse)
                self.add_killfeed(f"{target.name} CAUGHT THE BOMB")
                if self.mode == "multiplayer":
                    self.net_events_out.append({"t": "bomb_pass", "slot": target.slot_id, "timer": round(self.pass_bomb_timer, 1)})
            return True
        if projectile.kind == "fireworks":
            self._firework_burst(x, y, projectile.color)
        if isinstance(target, Agent):
            if target.is_remote:
                self.vfx.emit_blood_or_hit(x, y, target.color)
                self.audio.play("hit", 0.65)
                if shooter and not shooter.is_remote:
                    shooter.score += projectile.damage * 10
                return True
            multiplier = {"head": 4.0, "torso": 1.0, "limb": 0.7, "shield": 1.0}.get(region, 1.0)
            if projectile.kind == "fireworks":
                multiplier = 1.0
            damage = max(1, int(projectile.damage * multiplier))
            dealt = target.take_damage(damage, x, self, attacker_slot=projectile.owner_id, shield_contact=(region == "shield"))
            if dealt and projectile.kind == "flame":
                target.burn_timer = 1.8
                target.burn_attacker = projectile.owner_id
            if dealt and shooter and shooter.power_active("vampire"):
                shooter.leech_hits += 1
                if shooter.leech_hits >= 2:
                    shooter.leech_hits = 0
                    shooter.heal_half_hearts(1, self.vfx, self.audio)
        else:
            multiplier = {"head": 4.0, "torso": 1.0, "limb": 0.7, "shield": 1.0}.get(region, 1.0)
            if projectile.kind == "fireworks":
                multiplier = 1.0
            damage = max(1, int(projectile.damage * multiplier))
            target.take_damage(damage, x, self, attacker_agent=shooter, shield_contact=(region == "shield"))
            if projectile.kind == "flame":
                target.burn_timer = 2.0
            elif projectile.kind == "tesla":
                if isinstance(target, Enemy):
                    self._chain_tesla_enemies(target.room_id, target, projectile.damage, shooter)
                else:
                    self._chain_tesla_agents(target.room_id, target, projectile.damage, projectile.owner_id)
        return True

    def _damage_drones_at(self, room_id, x, y, owner_slot, damage, radius=10.0):
        hit = False
        for owner in self.agents.values():
            if not owner.drone_active or owner.slot_id == owner_slot or owner.room_id != room_id:
                continue
            if math.hypot(owner.drone_x - x, owner.drone_y - y) > radius:
                continue
            owner.drone_hp = max(0, owner.drone_hp - max(1, int(damage)))
            hit = True
            if owner.drone_hp <= 0:
                owner.drone_active = False
                owner.power_timers["remote_drone"] = 0.0
                owner.drone_rebuild_timer = 4.0 if self.game_mode == "drones" else 0.0
                self.vfx.add_text(owner.drone_x, owner.drone_y - 9, "DRONE DOWN", (255, 105, 110))
                self.add_killfeed(f"{owner.name}'S DRONE SHOT DOWN")
            else:
                self.vfx.add_text(owner.drone_x, owner.drone_y - 8, f"DRONE {owner.drone_hp} HP", (110, 225, 255))
        return hit

    def _firework_burst(self, x, y, primary_color):
        colors = [tuple(primary_color), (255, 92, 105), (255, 222, 76), (92, 245, 180), (98, 185, 255), (210, 110, 255)]
        for index in range(6):
            ang = math.tau * index / 6
            col = colors[index % len(colors)]
            self.vfx.particles.append(PixelParticle(x, y, math.cos(ang) * random.uniform(36, 82), math.sin(ang) * random.uniform(36, 82), 0.42, 2.2, [col], drag=0.8))
        self.vfx.shockwaves.append(Shockwave(x, y, max_radius=13.0, speed=155.0, color=tuple(primary_color)))

    def trigger_emp(self, agent, from_network=False):
        room = self.rooms[agent.room_id]
        room.emp_disabled_timer = 8.0
        radius = 135.0
        self.audio.play("emp")
        if self.local_agent and agent.room_id == self.local_agent.room_id:
            self.vfx.shockwaves.append(Shockwave(agent.cx, agent.cy, max_radius=radius, speed=320.0, color=(85, 255, 200)))
            self.vfx.add_text(agent.cx, agent.y - 12, "EMP BLAST!", (85, 255, 200))

        if not agent.is_remote and not from_network and self.mode == "multiplayer":
            self.net_events_out.append({"t": "emp", "slot": agent.slot_id, "room": agent.room_id})

        for p in self.projectiles:
            if p.alive and p.room_id == agent.room_id and p.owner_id != agent.slot_id:
                if math.hypot(p.x - agent.cx, p.y - agent.cy) <= radius:
                    p.alive = False

        if self.mode in ("singleplayer", "editor_test"):
            for e in self.enemies:
                if e.alive and e.room_id == agent.room_id and math.hypot(e.cx - agent.cx, e.cy - agent.cy) <= radius:
                    e.shield_hp = 0
                    e.stun_timer = 2.5
                    e.take_damage(3, agent.cx, self, attacker_agent=agent, ignore_shield=True)
        else:
            for other in self.agents.values():
                if other.slot_id != agent.slot_id and other.alive and other.room_id == agent.room_id:
                    if math.hypot(other.cx - agent.cx, other.cy - agent.cy) <= radius:
                        other.take_damage(3, agent.cx, self, attacker_slot=agent.slot_id, is_emp=True)

    def fire_micro_missiles(self, agent):
        self.audio.play("rpg", 0.75)
        self.vfx.add_text(agent.cx, agent.y - 12, "SWARM!", (255, 105, 225))
        base = agent.aim_angle
        for off in (-0.52, -0.26, 0.0, 0.26, 0.52):
            ang = base + off
            self.spawn_projectile(
                owner_id=agent.slot_id,
                team=f"agent_{agent.slot_id}" if self.mode == "multiplayer" else "player",
                room_id=agent.room_id,
                x=agent.cx,
                y=agent.y + 3,
                vx=math.cos(ang) * 190.0,
                vy=math.sin(ang) * 190.0 - 30.0,
                damage=3,
                kind="missile",
                color=(255, 95, 220),
                homing=True,
            )

    def dash_damage_check(self, agent):
        if self.mode in ("singleplayer", "editor_test"):
            for e in self.enemies:
                if e.alive and e.room_id == agent.room_id and e.hit_flash <= 0 and agent.hit_overlaps(e, self.assets, self.cam_x, self.cam_y):
                    e.take_damage(4, agent.cx, self, attacker_agent=agent, ignore_shield=True)
        else:
            for other in self.agents.values():
                if other.slot_id != agent.slot_id and other.alive and other.room_id == agent.room_id:
                    if other.invuln_timer <= 0 and agent.hit_overlaps(other, self.assets, self.cam_x, self.cam_y):
                        other.take_damage(4, agent.cx, self, attacker_slot=agent.slot_id)

    def try_use_door_or_terminal(self, agent):
        room = self.rooms[agent.room_id]

        if self.game_mode == "drones":
            for owner in self.agents.values():
                if not owner.drone_active or owner.slot_id == agent.slot_id or owner.room_id != agent.room_id:
                    continue
                if math.hypot(owner.drone_x - agent.cx, owner.drone_y - agent.cy) <= 24.0:
                    owner.drone_controller_slot = agent.slot_id
                    owner.drone_hijack_timer = 6.0
                    self.vfx.add_text(owner.drone_x, owner.drone_y - 10, "DRONE HIJACKED", (120, 235, 255))
                    self.net_events_out.append({"t": "drone_hijack", "slot": agent.slot_id, "owner": owner.slot_id, "timer": 6.0})
                    return True

        if self.game_mode == "dismantle_bombs":
            bomb_room, bx, by = self.mode_bomb_site
            near_site = agent.room_id == bomb_room and math.hypot(agent.cx - bx, agent.cy - by) <= 25.0
            if near_site and agent.slot_id % 2 == 0 and not self.mode_bomb["planted"]:
                self.mode_bomb.update({"planted": True, "timer": 30.0, "team": 0, "progress": 0.0, "defuser": None})
                self.add_killfeed(f"{agent.name} PLANTED THE BOMB!")
                if not agent.is_remote:
                    self.net_events_out.append({"t": "objective_action", "action": "plant", "slot": agent.slot_id})
                return True
            if near_site and self.mode_bomb["planted"] and agent.slot_id % 2 == 1:
                self.mode_bomb["defuser"] = agent.slot_id
                self.vfx.add_text(bx, by - 10, "DEFUSING...", (100, 240, 180))
                return True

        for box in self.hide_boxes:
            if not box["alive"] or box["room"] != agent.room_id or math.hypot(agent.cx - (box["x"] + 8), agent.cy - (box["y"] + 8)) > 20.0:
                continue
            if box["occupant"] == agent.slot_id:
                self.leave_hide_box(agent)
            elif box["occupant"] is None:
                box["occupant"] = agent.slot_id
                agent.hidden_box_id = box["id"]
                self.vfx.add_text(agent.cx, agent.y - 10, "HIDDEN", (130, 235, 255))
            return True

        for term in room.terminals:
            if not term.get("hacked") and math.hypot((term["x"] + 7) - agent.cx, (term["y"] + 10) - agent.cy) <= 22.0:
                term["hacked"] = True
                room.emp_disabled_timer = max(room.emp_disabled_timer, 999.0)
                for l in room.lasers:
                    l["active"] = False
                for d in room.doors:
                    d["locked"] = False
                if room.exit_door:
                    room.exit_door["locked"] = False
                agent.score += 150
                self.audio.play("hack")
                self.vfx.add_text(term["x"] + 7, term["y"] - 8, "SECURITY HACKED!", (80, 255, 150))
                self.vfx.shockwaves.append(Shockwave(term["x"] + 7, term["y"] + 8, max_radius=40.0, speed=190.0, color=(80, 255, 150)))
                return True

        if room.exit_door and self.mode in ("singleplayer", "editor_test"):
            ed = room.exit_door
            if math.hypot((ed["x"] + 10) - agent.cx, (ed["y"] + 14) - agent.cy) <= 22.0:
                if any(e.alive and e.kind == "boss" for e in self.enemies):
                    self.vfx.add_text(ed["x"] + 10, ed["y"] - 8, "DEFEAT BOSS FIRST!", (255, 75, 90))
                    return False
                if ed.get("locked"):
                    if agent.keycards > 0:
                        agent.keycards -= 1
                        ed["locked"] = False
                        self.audio.play("hack")
                    else:
                        self.vfx.add_text(ed["x"] + 10, ed["y"] - 8, "NEED KEYCARD!", (255, 85, 95))
                        return False
                self.victory = True
                self.match_over = True
                self.audio.play("win")
                return True

        for door in room.doors:
            dx = door["x"] + 10
            dy = door["y"] + 14
            if math.hypot(dx - agent.cx, dy - agent.cy) <= 22.0:
                if door.get("locked"):
                    if agent.keycards > 0:
                        agent.keycards -= 1
                        door["locked"] = False
                        self.audio.play("hack")
                    else:
                        self.vfx.add_text(dx, door["y"] - 8, "LOCKED! NEED KEYCARD", (255, 75, 90))
                        return False

                target_rid = int(door["target_room"])
                target_did = door.get("target_door")
                if target_rid not in self.rooms:
                    return False
                dest_room = self.rooms[target_rid]
                dest_x, dest_y = dest_room.spawns[0]
                for dd in dest_room.doors:
                    if dd["id"] == target_did:
                        dest_x = dd["x"] + 4
                        dest_y = dd["y"] + 28 - agent.h
                        dest_room.door_flash[dd["id"]] = 0.45
                        break

                room.door_flash[door["id"]] = 0.45
                agent.room_id = target_rid
                agent.x = float(dest_x)
                agent.y = float(dest_y)
                agent.vx = 0.0
                agent.vy = 0.0
                agent.door_grace = 0.65
                self.audio.play("door")

                if self.mode == "multiplayer":
                    self.add_killfeed(f"{agent.name} -> {dest_room.name}")

                if agent.slot_id == self.local_slot:
                    self.room_wipe_timer = 0.22
                    self.room_wipe_label = dest_room.name
                    self.snap_camera_to(agent)
                if not agent.is_remote and self.mode == "multiplayer":
                    self.net_events_out.append({
                        "t": "door",
                        "slot": agent.slot_id,
                        "room": target_rid,
                        "x": round(agent.x, 1),
                        "y": round(agent.y, 1),
                    })
                return True
        return False

    def leave_hide_box(self, agent):
        """Clear a hide-box occupant even if their current position drifted slightly."""
        box_id = agent.hidden_box_id
        if box_id is None:
            return False
        for box in self.hide_boxes:
            if box["id"] == box_id and box["occupant"] == agent.slot_id:
                box["occupant"] = None
                break
        agent.hidden_box_id = None
        self.vfx.add_text(agent.cx, agent.y - 10, "OUT OF COVER", (255, 230, 135))
        return True

    def maybe_spawn_drop(self, x, y, room_id, guaranteed=False):
        if not guaranteed and random.random() > 0.45:
            return
        room = self.rooms[room_id]
        roll = random.random()
        if roll < 0.30:
            kind, sub = "medkit", ""
        elif roll < 0.48:
            kind, sub = "fuel", ""
        elif roll < 0.64:
            kind, sub = "shield_kit", ""
        elif roll < 0.83:
            kind, sub = "weapon", random.choice(["carbine", "shotgun", "flamethrower", "rpg", "railgun", "tesla", "minigun", "plasma"])
        else:
            kind, sub = "power", random.choice(POWERS)["id"]
        room.pickups.append({
            "kind": kind,
            "sub": sub,
            "x": max(18, min(room.pixel_w - 28, int(x))),
            "y": max(18, min(room.pixel_h - 30, int(y - 6))),
            "respawn": False,
            "alive": True,
            "timer": 0.0,
            "bob": random.uniform(0, 6.2),
        })

    def _blast_contact(self, target, x, y, radius):
        """Find the nearest opaque sprite pixel inside an explosion disk."""
        best = None
        local_x, local_y = x - self.cam_x, y - self.cam_y
        for mask, rect in target.hit_parts(self.assets, self.cam_x, self.cam_y):
            left = max(rect.left, int(local_x - radius) - 1)
            right = min(rect.right - 1, int(local_x + radius) + 1)
            top = max(rect.top, int(local_y - radius) - 1)
            bottom = min(rect.bottom - 1, int(local_y + radius) + 1)
            for sy in range(top, bottom + 1, 2):
                for sx in range(left, right + 1, 2):
                    dx, dy = sx - local_x, sy - local_y
                    dist_sq = dx * dx + dy * dy
                    if dist_sq > radius * radius:
                        continue
                    mx, my = sx - rect.x, sy - rect.y
                    if mask.get_at((mx, my)) and (best is None or dist_sq < best[0]):
                        best = (dist_sq, sx + self.cam_x, sy + self.cam_y)
        if best is None:
            return None
        hx, hy = best[1], best[2]
        region = target.collision_region_at(hx, hy, self.assets, self.cam_x, self.cam_y)
        return hx, hy, region

    def _explode_at(self, room_id, x, y, radius, max_dmg, owner_slot, explosion_kind=""):
        room = self.rooms[room_id]
        room.loud_noise_timer = 0.9
        self._damage_drones_at(room_id, x, y, owner_slot, max_dmg, radius)
        if self.local_agent and self.local_agent.room_id == room_id:
            self.vfx.emit_explosion(x, y, radius=radius)
            self.audio.play("explosion")

        attacker_agent = self.get_agent(owner_slot)
        if self.mode in ("singleplayer", "editor_test"):
            for e in self.enemies:
                if e.alive and e.room_id == room_id:
                    d = math.hypot(e.cx - x, e.cy - y)
                    contact = self._blast_contact(e, x, y, radius)
                    if contact:
                        falloff = max(0.35, 1.0 - d / (radius * 1.25))
                        e.take_damage(max(1, int(max_dmg * falloff)), x, self, attacker_agent=attacker_agent, shield_contact=(contact[2] == "shield"))
            la = self.local_agent
            if la and la.alive and la.room_id == room_id and owner_slot != la.slot_id and la.hidden_box_id is None:
                d = math.hypot(la.cx - x, la.cy - y)
                contact = self._blast_contact(la, x, y, radius)
                if contact:
                    if explosion_kind == "jet_bomb" and la.umbrella_kind == "steel" and la.umbrella_durability > 0:
                        la.umbrella_durability = 0.0
                        la.umbrella_kind = ""
                        self.vfx.add_text(la.cx, la.y - 10, "BOMB BLOCKED", (200, 240, 255))
                    else:
                        la.take_damage(max(1, int(max_dmg * max(0.35, 1.0 - d / radius))), x, self, attacker_slot=owner_slot, shield_contact=(contact[2] == "shield"))
        else:
            for ag in self.agents.values():
                if ag.alive and ag.room_id == room_id and ag.hidden_box_id is None:
                    d = math.hypot(ag.cx - x, ag.cy - y)
                    contact = self._blast_contact(ag, x, y, radius)
                    if contact:
                        if ag.slot_id == owner_slot and d > radius * 0.45:
                            continue
                        if explosion_kind == "jet_bomb" and ag.umbrella_kind == "steel" and ag.umbrella_durability > 0:
                            ag.umbrella_durability = 0.0
                            ag.umbrella_kind = ""
                            self.vfx.add_text(ag.cx, ag.y - 10, "BOMB BLOCKED", (200, 240, 255))
                            continue
                        scale = 0.35 if ag.slot_id == owner_slot else 1.0
                        falloff = max(0.35, 1.0 - d / (radius * 1.15))
                        ag.take_damage(max(1, int(max_dmg * falloff * scale)), x, self, attacker_slot=owner_slot, shield_contact=(contact[2] == "shield"))

        for b in room.barrels:
            if b["alive"] and math.hypot((b["x"] + 6) - x, (b["y"] + 8) - y) <= radius * 0.9:
                b["alive"] = False
                self._explode_at(room_id, b["x"] + 6, b["y"] + 8, 42.0, 8, owner_slot)

    def _build_bot_input(self, bot, dt):
        """Human-like Mini Militia Bot AI with smooth Jetpack aerial dogfights, burst pauses & aim wobble!"""
        inp = {
            "left": False, "right": False, "up": False, "down": False,
            "crawl_pressed": False, "crawl_held": False, "crawl_released": False,
            "jump_pressed": False, "jump_released": False, "jetpack": False,
            "door_pressed": False, "shield_pressed": False, "use_power": False,
            "cycle_power": False, "next_gun": False, "dash_pressed": False, "shoot": False,
            "mouse_aim_active": True,
            "aim_angle": 0.0 if bot.facing > 0 else math.pi,
            "bot_fire_angle": None,
        }
        if not bot.alive:
            return inp

        easy = (self.bot_difficulty == "easy")
        bot.bot_think_timer -= dt
        bot.bot_fire_burst -= dt
        bot.bot_fly_cooldown -= dt
        if bot.bot_fly_timer > 0:
            bot.bot_fly_timer = max(0.0, bot.bot_fly_timer - dt)

        if bot.bot_think_timer <= 0:
            bot.bot_think_timer = random.uniform(0.55, 1.05) if easy else random.uniform(0.35, 0.70)
            bot.bot_strafe = random.choice([-1, 0, 1]) if easy else random.choice([-1, 1])
            spread_lim = 0.30 if easy else 0.14
            bot.bot_aim_offset = random.uniform(-spread_lim, spread_lim)
            bot.bot_fire_burst = random.uniform(0.28, 0.48) if easy else random.uniform(0.45, 0.70)

        room = self.rooms[bot.room_id]
        # Detect hazard/pit directly ahead so bots automatically fly over water, spikes, and gaps!
        move_sign = 1 if bot.facing >= 0 else -1
        probe_x = max(8.0, min(room.pixel_w - 8.0, bot.cx + move_sign * 18.0))
        hazard_ahead = room.touches_hazard(pygame.Rect(int(probe_x - 4), int(bot.y + bot.h - 4), 8, 12))
        wall_ahead = bot.on_ground and room.is_solid_px(bot.cx + move_sign * 13.0, bot.y + bot.h - 6.0)
        if (hazard_ahead or wall_ahead) and bot.jetpack_fuel > 18.0:
            bot.bot_fly_timer = max(bot.bot_fly_timer, 0.65)

        same_room_foes = [
            a for a in self.agents.values()
            if a.slot_id != bot.slot_id and a.alive and a.room_id == bot.room_id and a.camo_timer <= 0
        ]

        if same_room_foes:
            target = min(same_room_foes, key=lambda a: math.hypot(a.cx - bot.cx, a.cy - bot.cy))
            dx = target.cx - bot.cx
            dy = target.cy - bot.cy
            dist = math.hypot(dx, dy)
            true_ang = math.atan2(dy, dx)
            inp["aim_angle"] = true_ang + bot.bot_aim_offset * 0.5
            inp["bot_fire_angle"] = true_ang + bot.bot_aim_offset

            if dist > 110.0:
                inp["right"] = dx > 0
                inp["left"] = dx < 0
            elif dist < 48.0:
                inp["right"] = dx < 0
                inp["left"] = dx > 0
            else:
                inp["right"] = bot.bot_strafe > 0
                inp["left"] = bot.bot_strafe < 0

            # Mini Militia Aerial Jetpack Sorties: fly up to high opponents OR launch periodic aerial dogfights!
            if dy < -20.0 and bot.jetpack_fuel > 24.0:
                bot.bot_fly_timer = max(bot.bot_fly_timer, 0.55)
            elif bot.bot_fly_cooldown <= 0 and bot.jetpack_fuel > 45.0:
                bot.bot_fly_timer = random.uniform(0.75, 1.35) if easy else random.uniform(0.95, 1.65)
                bot.bot_fly_cooldown = random.uniform(2.6, 4.4) if easy else random.uniform(1.8, 3.2)
            elif random.random() < 0.015 and bot.on_ground:
                inp["jump_pressed"] = True

            if not easy and bot.hp <= 6 and not bot.shield_up and bot.shield_durability > 40 and random.random() < 0.03:
                inp["shield_pressed"] = True
            elif bot.shield_up and random.random() < 0.05:
                inp["shield_pressed"] = True

            if bot.bot_fire_burst > 0 and dist < (215.0 if easy else 255.0) and room.has_line_of_sight(bot.cx, bot.cy, target.cx, target.cy):
                inp["shoot"] = True
                if random.random() < (0.004 if easy else 0.016):
                    inp["use_power"] = True
        else:
            any_foes = [a for a in self.agents.values() if a.slot_id != bot.slot_id and a.alive]
            active_pickups = [p for p in room.pickups if p["alive"]]
            goal_x, goal_y, want_door = None, None, False
            if any_foes and room.doors:
                foe = any_foes[0]
                matching = [d for d in room.doors if int(d["target_room"]) == foe.room_id]
                chosen = matching[0] if matching else room.doors[int(self.clock_time) % len(room.doors)]
                goal_x, goal_y, want_door = chosen["x"] + 10, chosen["y"] + 14, True
            elif active_pickups:
                pk = min(active_pickups, key=lambda p: math.hypot(p["x"] - bot.cx, p["y"] - bot.cy))
                goal_x, goal_y = pk["x"], pk["y"]

            if goal_x is not None:
                dx, dy = goal_x - bot.cx, goal_y - bot.cy
                inp["right"] = dx > 6
                inp["left"] = dx < -6
                inp["aim_angle"] = 0.0 if dx >= 0 else math.pi
                if dy < -16 and bot.jetpack_fuel > 18:
                    bot.bot_fly_timer = max(bot.bot_fly_timer, 0.50)
                elif bot.bot_fly_cooldown <= 0 and bot.jetpack_fuel > 55:
                    bot.bot_fly_timer = 0.65
                    bot.bot_fly_cooldown = random.uniform(2.8, 4.5)
                if want_door and math.hypot(dx, dy) <= 20.0:
                    inp["door_pressed"] = True

        # Smooth Jetpack Altitude Feathering (hovers mid-air without slamming ceiling!)
        if bot.bot_fly_timer > 0 and bot.jetpack_fuel > 10.0:
            ceiling_near = bot.y < 34.0 or room.is_solid_px(bot.cx, max(4.0, bot.y - 12.0))
            if not ceiling_near and bot.vy > -118.0:
                inp["jetpack"] = True
        elif bot.bot_fly_timer > 0 and bot.jetpack_fuel <= 10.0:
            bot.bot_fly_timer = 0.0

        if bot.crawling and bot.can_stand_up(room):
            inp["crawl_pressed"] = True
        return inp

    def update(self, dt, local_input):
        self._render_previous = {
            "agents": {id(a): (a.x, a.y) for a in self.agents.values()},
            "enemies": {id(e): (e.x, e.y) for e in self.enemies},
            "projectiles": {id(p): (p.x, p.y) for p in self.projectiles},
            "camera": (self.cam_x, self.cam_y),
        }
        self.clock_time += dt
        for box in self.hide_boxes:
            box["damage_flash"] = max(0.0, box.get("damage_flash", 0.0) - dt)
        if self.room_wipe_timer > 0:
            self.room_wipe_timer = max(0.0, self.room_wipe_timer - dt)

        for item in self.killfeed:
            item[1] -= dt
        self.killfeed = [k for k in self.killfeed if k[1] > 0]

        if self.match_over:
            self.post_match_timer = max(0.0, self.post_match_timer - dt)
            self.vfx.update(dt)
            return

        if self.vfx.hitstop > 0 and self.mode != "multiplayer":
            self.vfx.hitstop = max(0.0, self.vfx.hitstop - dt)
            return

        # Mini Militia Match Countdown Timer + Comforting Final 10-Second Chimes!
        if self.mode == "multiplayer":
            self.match_timer = max(0.0, self.match_timer - dt)
            if 0.0 < self.match_timer <= 10.0:
                sec_left = int(math.ceil(self.match_timer))
                if 1 <= sec_left <= 10 and sec_left != self.last_countdown_sec:
                    self.last_countdown_sec = sec_left
                    self.audio.play("countdown_low" if sec_left <= 3 else "countdown_tick")
            if self.match_timer <= 0:
                self.audio.play("countdown_end")
                self._finish_mp_by_score(play_win_sound=False)
                return

        la = self.local_agent
        for rid, room in self.rooms.items():
            if room.emp_disabled_timer > 0 and room.emp_disabled_timer < 900:
                room.emp_disabled_timer = max(0.0, room.emp_disabled_timer - dt)
            loud = room.loud_noise_timer > 0
            if loud:
                room.loud_noise_timer = max(0.0, room.loud_noise_timer - dt)
            for did in list(room.door_flash.keys()):
                room.door_flash[did] -= dt
                if room.door_flash[did] <= 0:
                    del room.door_flash[did]
            for pk in room.pickups:
                pk["bob"] += dt * 3.4
                if not pk["alive"] and pk.get("respawn", self.mode == "multiplayer"):
                    pk["timer"] -= dt
                    if pk["timer"] <= 0:
                        pk["alive"] = True
            # Animate Mini-People in the active room!
            if la and rid == la.room_id:
                for npc in room.npcs:
                    near = la if (la.alive and math.hypot(la.cx - npc.x, la.cy - npc.base_y) < 54.0) else None
                    npc.update(dt, near, loud)

        for slot_id, ag in list(self.agents.items()):
            room = self.rooms[ag.room_id]
            frames = self.assets.get_agent_frames(ag.char_idx)
            if ag.is_remote:
                ag.idle_timer += dt
                if ag.hit_flash_timer > 0:
                    ag.hit_flash_timer = max(0.0, ag.hit_flash_timer - dt)
                if ag.invuln_timer > 0:
                    ag.invuln_timer = max(0.0, ag.invuln_timer - dt)
                if ag.door_grace > 0:
                    ag.door_grace = max(0.0, ag.door_grace - dt)
                if ag.run_intent and ag.on_ground and abs(ag.vx) > 8.0:
                    ag.anim_timer += dt * 1.4 * (abs(ag.vx) / 132.0)
                elif not ag.run_intent:
                    ag.anim_timer = 0.0
                if ag.jetpack_active:
                    ag.jetpack_visual_hold = 0.18
                    if la and ag.room_id == la.room_id:
                        self.vfx.emit_jetpack(ag.cx - ag.facing * 5, ag.y + 14)
                elif ag.jetpack_visual_hold > 0:
                    ag.jetpack_visual_hold = max(0.0, ag.jetpack_visual_hold - dt)
            elif ag.is_bot:
                ag.update_physics(dt, self._build_bot_input(ag, dt), room, self, frames)
            else:
                ag.update_physics(dt, local_input, room, self, frames)

            room = self.rooms[ag.room_id]
            if ag.alive and not ag.is_remote and room.emp_disabled_timer <= 0:
                ag_rect = ag.rect
                for l in room.lasers:
                    if not l.get("active", True):
                        continue
                    period = l.get("blink_period", 0.0)
                    if period > 0 and (int(self.clock_time / period) % 2 == 1):
                        continue
                    lx1, ly1, lx2, ly2 = l["x1"], l["y1"], l["x2"], l["y2"]
                    if ag_rect.colliderect(pygame.Rect(min(lx1, lx2), min(ly1, ly2), max(2, abs(lx2 - lx1)), max(2, abs(ly2 - ly1)))):
                        ag.take_damage(2, (lx1 + lx2) * 0.5, self, ignore_shield=True)

            if ag.alive and not ag.is_remote:
                ag_rect = ag.rect.inflate(4, 4)
                for pk in room.pickups:
                    if pk["alive"] and ag_rect.colliderect(pygame.Rect(int(pk["x"]), int(pk["y"]), 14, 12)):
                        self._collect_pickup(ag, pk)

            ag.portal_cooldown = max(0.0, ag.portal_cooldown - dt)
            if ag.alive and not ag.is_remote:
                self._teleport_agent(ag)
            if ag.drone_hijack_timer > 0:
                ag.drone_hijack_timer = max(0.0, ag.drone_hijack_timer - dt)
                if ag.drone_hijack_timer <= 0:
                    ag.drone_controller_slot = ag.slot_id
            if ag.drone_active and not ag.power_active("remote_drone"):
                ag.drone_active = False
            if self.game_mode == "drones" and not ag.drone_active and ag.drone_rebuild_timer > 0.0:
                ag.drone_rebuild_timer = max(0.0, ag.drone_rebuild_timer - dt)
                if ag.drone_rebuild_timer <= 0.0 and ag.alive:
                    ag.give_power("remote_drone")
                    ag.power_timers["remote_drone"] = 999.0
                    ag.drone_active = True
                    ag.drone_hp = ag.drone_max_hp = 6
                    ag.drone_x, ag.drone_y = ag.cx, ag.cy - 30.0
                    ag.drone_controller_slot = ag.slot_id
                    self.vfx.add_text(ag.drone_x, ag.drone_y - 9, "DRONE REBUILT", (115, 235, 255))
            controller = self.agents.get(ag.drone_controller_slot, ag)
            if ag.drone_active and ag.power_active("remote_drone") and not controller.is_remote:
                drone_input = local_input if controller.slot_id == self.local_slot else self._build_bot_input(controller, dt)
                speed = 115.0
                move_x = (1 if drone_input.get("right") else 0) - (1 if drone_input.get("left") else 0)
                move_y = (1 if drone_input.get("down") else 0) - (1 if drone_input.get("up") else 0)
                ag.drone_vx, ag.drone_vy = move_x * speed, move_y * speed
                ag.drone_x = max(8.0, min(room.pixel_w - 8.0, ag.drone_x + ag.drone_vx * dt))
                ag.drone_y = max(8.0, min(room.pixel_h - 8.0, ag.drone_y + ag.drone_vy * dt))
                target_roll = max(-0.48, min(0.48, -move_x * 0.38 + move_y * 0.16))
                ag.drone_roll += (target_roll - ag.drone_roll) * min(1.0, dt * 8.0)
                if controller.slot_id == self.local_slot and controller.slot_id != ag.slot_id and drone_input.get("shoot"):
                    if ag.drone_fire_cooldown <= 0:
                        ang = float(drone_input.get("aim_angle", controller.aim_angle))
                        projectile = self.spawn_projectile(ag.slot_id, f"agent_{ag.slot_id}", ag.room_id, ag.drone_x, ag.drone_y, math.cos(ang) * 330, math.sin(ang) * 330, 2, "bullet", (90, 230, 255))
                        ag.drone_fire_cooldown = 0.26
                        if self.mode == "multiplayer":
                            self.net_events_out.append({"t": "shot", "slot": ag.slot_id, "room": ag.room_id, "x": round(projectile.x, 1), "y": round(projectile.y, 1), "vx": round(projectile.vx, 1), "vy": round(projectile.vy, 1), "dmg": projectile.damage, "kind": projectile.kind, "col": list(projectile.color), "b": 0})
            ag.drone_fire_cooldown = max(0.0, ag.drone_fire_cooldown - dt)

        self._update_side_items(dt)
        self._update_mode_objectives(dt, local_input)
        chrono_rooms = {ag.room_id for ag in self.agents.values() if ag.alive and ag.power_active("chrono_slow")}

        if self.mode in ("singleplayer", "editor_test"):
            for e in self.enemies:
                if e.alive:
                    e.update(dt * (0.35 if e.room_id in chrono_rooms else 1.0), self.rooms[e.room_id], la, self)

        surviving = []
        for p in self.projectiles:
            if not p.alive:
                continue
            room = self.rooms[p.room_id]
            pdt = dt * (0.35 if (p.team == "enemy" and p.room_id in chrono_rooms) else 1.0)
            if self.mode in ("singleplayer", "editor_test"):
                targets = [e for e in self.enemies if e.alive and e.room_id == p.room_id] if p.team == "player" else []
            else:
                targets = [a for a in self.agents.values() if a.alive and a.room_id == p.room_id and a.slot_id != p.owner_id]

            res = p.update(pdt, room, targets, self.vfx)
            if res == "explode":
                if p.kind == "fireworks":
                    self._firework_burst(p.x, p.y, p.color)
                else:
                    radius = 40.0 if p.kind in ("rocket", "seeker", "missile") else (34.0 if p.kind == "jet_bomb" else 26.0)
                    self._explode_at(p.room_id, p.x, p.y, radius, p.damage, p.owner_id, explosion_kind=p.kind)
                    if p.kind == "pass_bomb":
                        alive = [a for a in self.agents.values() if a.alive]
                        self.pass_bomb_holder = random.choice(alive).slot_id if alive else -1
                        self.pass_bomb_timer = 12.0
                continue
            if not res or not p.alive:
                continue

            if p.kind == "grenade":
                fuse_tick = max(0, int(math.ceil(p.life)))
                if fuse_tick < p.last_tick and fuse_tick > 0:
                    self.audio.play("countdown_tick", 0.32)
                p.last_tick = fuse_tick

            self._teleport_projectile(p)

            fighter = self.jet_fighter_run
            if (self.game_mode == "jet_fighter" and fighter and fighter["room"] == p.room_id
                    and p.team != "hazard" and p.damage > 0
                    and abs(p.x - fighter["x"]) <= 30.0 and abs(p.y - fighter["y"]) <= 12.0):
                fighter["hp"] -= max(1, int(p.damage))
                self.vfx.emit_sparks(p.x, p.y, 3, math.atan2(p.vy, p.vx) + math.pi, 0.8,
                                     (55, 125), (255, 212, 128))
                if fighter["hp"] <= 0:
                    crash_x, crash_y = fighter["x"], fighter["y"]
                    self.vfx.emit_explosion(crash_x, crash_y, radius=38.0)
                    self.vfx.add_text(crash_x, crash_y - 12, "INTERCEPTOR DOWN +300", (255, 205, 105))
                    self.audio.play("explosion", 0.9)
                    shooter = self.agents.get(p.owner_id)
                    if shooter and not shooter.is_remote:
                        shooter.score += 300
                    self.add_killfeed("JET INTERCEPTOR SHOT DOWN")
                    self.jet_fighter_run = None
                    self.next_jet_fighter = self.clock_time + 10.0
                p.alive = False
                continue

            hit_barrel = False
            for b in room.barrels:
                if b["alive"] and pygame.Rect(int(b["x"]), int(b["y"]), 13, 16).inflate(2, 2).collidepoint(int(p.x), int(p.y)):
                    b["hp"] -= p.damage
                    if b["hp"] <= 0 or p.kind in ("rocket", "seeker", "missile", "plasma", "flame", "grenade", "bomb_arc", "fireworks"):
                        b["alive"] = False
                        self._explode_at(p.room_id, b["x"] + 6, b["y"] + 8, 42.0, 8, p.owner_id)
                    hit_barrel = True
                    break
            if hit_barrel and not p.pierce:
                p.alive = False
                continue

            box_explosive_kinds = ("rocket", "seeker", "missile", "plasma", "grenade", "bomb_arc", "jet_bomb", "fireworks", "pass_bomb")
            hit_box = False
            for box in self.hide_boxes:
                if not box["alive"] or box["room"] != p.room_id:
                    continue
                box_rect = pygame.Rect(int(box["x"]), int(box["y"]), 16, 20)
                if not box_rect.collidepoint(int(p.x), int(p.y)):
                    continue
                if p.damage > 0:
                    self._damage_hide_box(box, p.damage, p.x, p.y, p.owner_id, math.atan2(p.vy, p.vx))
                hit_box = True
                break
            if hit_box:
                if p.kind in box_explosive_kinds:
                    radius = 38.0 if p.kind in ("rocket", "seeker", "missile") else 25.0
                    self._explode_at(p.room_id, p.x, p.y, radius, p.damage, p.owner_id, explosion_kind=p.kind)
                p.alive = False
                continue

            if p.kind in box_explosive_kinds:
                for drone_owner in self.agents.values():
                    if drone_owner.drone_active and drone_owner.slot_id != p.owner_id and drone_owner.room_id == p.room_id and math.hypot(drone_owner.drone_x - p.x, drone_owner.drone_y - p.y) <= 10.0:
                        self._explode_at(p.room_id, p.x, p.y, 38.0 if p.kind in ("rocket", "seeker", "missile") else 25.0, p.damage, p.owner_id, explosion_kind=p.kind)
                        p.alive = False
                        break
            elif self._damage_drones_at(p.room_id, p.x, p.y, p.owner_id, p.damage, radius=12.0):
                p.alive = False
            if not p.alive:
                continue

            if self.mode in ("singleplayer", "editor_test"):
                if p.team == "player":
                    shooter = self.get_agent(p.owner_id)
                    for e in self.enemies:
                        if not e.alive or e.room_id != p.room_id or e.id in p.hit_ids:
                            continue
                        if self._projectile_contact(p, e):
                            p.hit_ids.add(e.id)
                            if p.kind in ("rocket", "seeker", "plasma", "missile", "bomb_arc", "grenade"):
                                self._explode_at(p.room_id, p.x, p.y, 38.0 if p.kind in ("rocket", "seeker", "missile") else 25.0, p.damage, p.owner_id, explosion_kind=p.kind)
                            else:
                                self._apply_projectile_hit(p, e, shooter)
                            if not p.pierce and p.kind != "flame":
                                p.alive = False
                                break
                elif la and la.alive and la.room_id == p.room_id and self._projectile_contact(p, la):
                    if p.kind in ("rocket", "seeker", "plasma", "missile", "bomb_arc", "grenade", "jet_bomb"):
                        self._explode_at(p.room_id, p.x, p.y, 32.0, p.damage, p.owner_id, explosion_kind=p.kind)
                    else:
                        self._apply_projectile_hit(p, la, None)
                    p.alive = False
            else:
                shooter = self.get_agent(p.owner_id)
                for ag in self.agents.values():
                    if ag.slot_id == p.owner_id or not ag.alive or ag.room_id != p.room_id:
                        continue
                    if self._projectile_contact(p, ag):
                        if p.kind in ("rocket", "seeker", "plasma", "missile", "bomb_arc", "grenade", "jet_bomb"):
                            self._explode_at(p.room_id, p.x, p.y, 38.0 if p.kind in ("rocket", "seeker", "missile") else 25.0, p.damage, p.owner_id, explosion_kind=p.kind)
                        else:
                            self._apply_projectile_hit(p, ag, shooter)
                        if p.kind != "flame":
                            p.alive = False
                            break

            if p.alive:
                surviving.append(p)
        self.projectiles = surviving

        if la:
            cur_room = self.rooms[la.room_id]
            max_cam_x = max(0.0, cur_room.pixel_w - INTERNAL_W)
            max_cam_y = max(0.0, cur_room.pixel_h - INTERNAL_H)
            # Gentle look-ahead toward the aim direction, heavily smoothed so a cursor moving
            # around the avatar never makes the whole screen (and the avatar) wobble.
            look_target = math.cos(la.aim_angle) * 14.0
            self.cam_look_x += (look_target - self.cam_look_x) * min(1.0, 3.0 * dt)
            # Horizontal camera is locked to whole pixels relative to the avatar: while running or
            # standing the avatar keeps a perfectly steady spot on screen (no 1px shimmer).
            self.cam_x = float(max(0.0, min(max_cam_x, math.floor(la.cx) - INTERNAL_W // 2 + int(round(self.cam_look_x)))))
            # Vertical camera uses a dead-zone so tiny hops / landing settles do not move the screen.
            target_cy = max(0.0, min(max_cam_y, la.cy - INTERNAL_H * 0.5))
            dy = target_cy - self.cam_y
            beyond = dy - max(-9.0, min(9.0, dy))
            self.cam_y = float(max(0.0, min(max_cam_y, self.cam_y + beyond * min(1.0, 9.0 * dt))))
            self.vfx.update(dt, solid_check=cur_room.is_solid_px)

            if self.mode == "singleplayer" and not la.alive and la.lives <= 0:
                self.match_over = True
                self.victory = False
            elif self.mode == "multiplayer" and not self.unlimited_lives and len(self.agents) >= 2:
                contenders = [a for a in self.agents.values() if a.alive or a.lives > 0]
                if len(contenders) <= 1:
                    self._finish_mp_by_score(last_standing=contenders[0] if contenders else None)

    def _finish_mp_by_score(self, last_standing=None, play_win_sound=True):
        if self.match_over:
            return
        self.match_over = True
        self.post_match_timer = 5.5
        if last_standing is not None and not self.unlimited_lives:
            last_standing.score += 150  # Survival bonus!
        ranked = sorted(
            self.agents.values(),
            key=lambda a: (self.unlimited_lives or a.lives > 0, a.score, a.kills, a.lives),
            reverse=True,
        )
        if ranked:
            self.winner_name = ranked[0].name
            self.victory = (ranked[0].slot_id == self.local_slot)
        else:
            self.winner_name = "DRAW"
        if play_win_sound:
            self.audio.play("win")

    def _chain_tesla_enemies(self, room_id, primary, dmg, shooter):
        chained = 0
        for e in self.enemies:
            if e.alive and e.room_id == room_id and e.id != primary.id and math.hypot(e.cx - primary.cx, e.cy - primary.cy) <= 82.0:
                e.take_damage(max(1, dmg - 1), primary.cx, self, attacker_agent=shooter, ignore_shield=True)
                self.vfx.arcs.append(LightningArc(primary.cx, primary.cy, e.cx, e.cy, color=(185, 130, 255), life=0.14))
                chained += 1
                if chained >= 3:
                    break

    def _chain_tesla_agents(self, room_id, primary, dmg, owner_slot):
        chained = 0
        for ag in self.agents.values():
            if ag.alive and ag.room_id == room_id and ag.slot_id not in (primary.slot_id, owner_slot) and math.hypot(ag.cx - primary.cx, ag.cy - primary.cy) <= 82.0:
                if not ag.is_remote:
                    ag.take_damage(max(1, dmg - 1), primary.cx, self, attacker_slot=owner_slot)
                if self.local_agent and self.local_agent.room_id == room_id:
                    self.vfx.arcs.append(LightningArc(primary.cx, primary.cy, ag.cx, ag.cy, color=(185, 130, 255), life=0.14))
                chained += 1
                if chained >= 2:
                    break

    def _collect_pickup(self, agent, pk):
        kind = pk["kind"]
        sub = pk.get("sub", "")
        if kind == "medkit":
            if agent.hp >= agent.max_hp:
                return
            agent.heal_half_hearts(6, self.vfx, self.audio)
        elif kind == "shield_kit":
            agent.shield_durability = SHIELD_MAX_DURABILITY
            agent.shield_broken_timer = 0.0
            self.audio.play("powerup")
            self.vfx.add_text(agent.cx, agent.y - 10, "SHIELD 100%", (90, 205, 255))
        elif kind == "fuel":
            agent.jetpack_fuel = JETPACK_MAX_FUEL
            agent.jetpack_overboost = 4.5
            self.audio.play("powerup")
            self.vfx.add_text(agent.cx, agent.y - 10, "JET BOOST!", (255, 165, 45))
        elif kind == "keycard":
            agent.keycards += 1
            self.audio.play("hack")
            self.vfx.add_text(agent.cx, agent.y - 10, "+KEYCARD!", (255, 220, 65))
        elif kind == "weapon":
            wid = sub if sub in WEAPONS else random.choice(WEAPON_ORDER[1:])
            agent.give_weapon(wid)
            self.audio.play("powerup")
            self.vfx.add_text(agent.cx, agent.y - 10, f"+{WEAPONS[wid]['short']}", WEAPONS[wid]["color"])
        elif kind == "power":
            pid = sub if sub in POWER_BY_ID else random.choice(POWERS)["id"]
            if pid == "invisibility":
                agent.power_timers[pid] = POWER_BY_ID[pid]["duration"]
                agent.power_cooldowns[pid] = POWER_BY_ID[pid]["cooldown"]
            else:
                agent.give_power(pid)
            self.audio.play("powerup")
            spec = POWER_BY_ID[pid]
            self.vfx.add_text(agent.cx, agent.y - 10, f"+{spec['short']}", spec["color"])
        elif kind == "grenade":
            agent.grenades = min(5, agent.grenades + 1)
            self.vfx.add_text(agent.cx, agent.y - 10, "+GRENADE", (255, 180, 80))
            self.audio.play("powerup")
        elif kind in ("umbrella", "steel_umbrella"):
            if not agent.shield_up:
                agent.umbrella_kind = "steel" if kind == "steel_umbrella" else "color"
                agent.umbrella_durability = 28.0 if kind == "steel_umbrella" else 18.0
                agent._umbrella_cache.clear()
                self.vfx.add_text(agent.cx, agent.y - 10, "STEEL UMBRELLA" if kind == "steel_umbrella" else "UMBRELLA", (155, 235, 255))
            else:
                return

        agent.score += 25
        pk["alive"] = False
        pk["timer"] = 9.0

    def drop_cosmetics(self, agent):
        for kind, cosmetic_id in getattr(agent, "cosmetics", {}).items():
            if cosmetic_id:
                self.cosmetic_drops.append({"id": cosmetic_id, "kind": kind, "x": agent.cx, "y": agent.y + 4, "vx": random.uniform(-70, 70), "vy": -random.uniform(80, 145), "room": agent.room_id, "life": 4.0, "color": self.assets.cosmetic_color(cosmetic_id)})

    def _spawn_dynamic_pickup(self, kind):
        candidates = []
        for room in self.rooms.values():
            for sx, sy in room.spawns:
                candidates.extend(((room, (sx, sy)), (room, (sx + 64, sy)), (room, (sx + 128, sy))))
            candidates.extend((room, (x, room.pixel_h - TILE_SIZE - 22)) for x in (room.pixel_w * 0.35, room.pixel_w * 0.65))
        if not candidates:
            return
        room, (sx, sy) = random.choice(candidates)
        if any(pk["alive"] and pk.get("dynamic") and pk["kind"] == kind for r in self.rooms.values() for pk in r.pickups):
            return
        pickup = {"kind": kind, "sub": "", "x": max(18, min(room.pixel_w - 30, int(sx))), "y": max(18, min(room.pixel_h - 32, int(sy - 6))), "respawn": False, "alive": True, "timer": 0.0, "bob": random.uniform(0, 6.2), "dynamic": True}
        self._snap_pickup_to_surface(room, pickup)
        room.pickups.append(pickup)

    def _update_side_items(self, dt):
        if self.clock_time >= self.next_medkit_spawn:
            self._spawn_dynamic_pickup("medkit")
            self.next_medkit_spawn = self.clock_time + random.uniform(14.0, 22.0)
        if self.clock_time >= self.next_grenade_spawn:
            self._spawn_dynamic_pickup("grenade")
            self.next_grenade_spawn = self.clock_time + random.uniform(28.0, 42.0)
        if self.game_mode == "jet_bombing" and self.clock_time >= self.next_steel_umbrella_spawn:
            self._spawn_dynamic_pickup("steel_umbrella")
            self.next_steel_umbrella_spawn = self.clock_time + random.uniform(60.0, 90.0)

        for mine in self.mines:
            if not mine["alive"]:
                continue
            mine["arm"] = max(0.0, mine["arm"] - dt)
            if mine["arm"] > 0:
                continue
            targets = list(self.agents.values()) + self.enemies
            for target in targets:
                if not target.alive or target.room_id != mine["room"]:
                    continue
                if isinstance(target, Agent) and target.slot_id == mine["owner"]:
                    continue
                if math.hypot(target.cx - mine["x"], target.cy - mine["y"]) <= 22.0:
                    mine["alive"] = False
                    self._explode_at(mine["room"], mine["x"], mine["y"], 38.0, 9, mine["owner"])
                    break

        for barrel in (b for room in self.rooms.values() for b in room.barrels if b["alive"]):
            barrel["vx"] = max(-120.0, min(120.0, barrel.get("vx", 0.0) * (1 - dt * 1.5)))
            barrel["x"] += barrel["vx"] * dt
            barrel["y"] += barrel.get("vy", 0.0) * dt
            barrel["vy"] = min(360.0, barrel.get("vy", 0.0) + 540.0 * dt)
            room = next((r for r in self.rooms.values() if barrel in r.barrels), None)
            if room:
                barrel["x"] = max(2.0, min(room.pixel_w - 15.0, barrel["x"]))
                if barrel["y"] + 16 >= room.pixel_h - TILE_SIZE:
                    barrel["y"] = room.pixel_h - TILE_SIZE - 16
                    barrel["vy"] = 0.0

        for drop in self.cosmetic_drops:
            drop["life"] -= dt
            drop["vy"] = min(300.0, drop["vy"] + 420.0 * dt)
            drop["x"] += drop["vx"] * dt
            drop["y"] += drop["vy"] * dt
            room = self.rooms.get(drop["room"])
            if room and drop["y"] > room.pixel_h - TILE_SIZE - 6:
                drop["y"] = room.pixel_h - TILE_SIZE - 6
                drop["vy"] *= -0.3
                drop["vx"] *= 0.72
        self.cosmetic_drops = [d for d in self.cosmetic_drops if d["life"] > 0]

    def _update_mode_objectives(self, dt, local_input):
        if self.game_mode == "hack":
            rid, nx, ny = self.hack_node
            present = {0: False, 1: False}
            for ag in self.agents.values():
                if ag.alive and ag.room_id == rid and math.hypot(ag.cx - nx, ag.cy - ny) <= self.hack_radius:
                    present[ag.slot_id % 2] = True
            if present[0] != present[1]:
                team = 0 if present[0] else 1
                self.hack_progress[team] = min(100.0, self.hack_progress[team] + dt * 6.0)
                self.hack_progress[1 - team] = max(0.0, self.hack_progress[1 - team] - dt * 2.0)
                if self.hack_progress[team] >= 100:
                    winner = next((a for a in self.agents.values() if a.slot_id % 2 == team), None)
                    self.winner_name = winner.name if winner else f"TEAM {team + 1}"
                    self.match_over = True
                    self.post_match_timer = 5.5
                    self.victory = bool(winner and winner.slot_id == self.local_slot)
            elif not present[0] and not present[1]:
                self.hack_progress[0] = max(0.0, self.hack_progress[0] - dt)
                self.hack_progress[1] = max(0.0, self.hack_progress[1] - dt)
            return

        if self.game_mode == "dismantle_bombs":
            if self.mode_bomb["planted"]:
                self.mode_bomb["timer"] = max(0.0, self.mode_bomb["timer"] - dt)
                rid, bx, by = self.mode_bomb_site
                defuser = next((a for a in self.agents.values() if a.alive and a.slot_id % 2 == 1 and a.room_id == rid and math.hypot(a.cx - bx, a.cy - by) <= 28.0), None)
                if defuser:
                    self.mode_bomb["defuser"] = defuser.slot_id
                    self.mode_bomb["progress"] = min(2.0, self.mode_bomb["progress"] + dt)
                    if self.mode_bomb["progress"] >= 2.0:
                        self.mode_bomb["planted"] = False
                        self.winner_name = f"{defuser.name} DEFUSED"
                        self.match_over = True
                        self.victory = defuser.slot_id == self.local_slot
                        self.post_match_timer = 5.5
                        self.add_killfeed("BOMB DEFUSED!")
                        if not defuser.is_remote:
                            self.net_events_out.append({"t": "objective_action", "action": "defuse", "slot": defuser.slot_id})
                        return
                else:
                    self.mode_bomb["progress"] = 0.0
                    self.mode_bomb["defuser"] = None
                if self.mode_bomb["timer"] <= 0:
                    self.winner_name = next((a.name for a in self.agents.values() if a.slot_id % 2 == self.mode_bomb["team"]), "ATTACKERS")
                    self.match_over = True
                    self.victory = any(a.slot_id == self.local_slot and a.slot_id % 2 == self.mode_bomb["team"] for a in self.agents.values())
                    self.post_match_timer = 5.5
            return

        if self.game_mode == "pass_bomb":
            if self.pass_bomb_holder >= 0:
                holder = self.agents.get(self.pass_bomb_holder)
                if holder and holder.alive:
                    self.pass_bomb_timer -= dt
                    if self.pass_bomb_timer <= 0:
                        self._explode_at(holder.room_id, holder.cx, holder.cy, 48.0, 20, -1)
                        holder.take_damage(holder.max_hp, holder.cx, self, ignore_shield=True)
                        alive = [a for a in self.agents.values() if a.alive and a.slot_id != holder.slot_id]
                        self.pass_bomb_holder = random.choice(alive).slot_id if alive else holder.slot_id
                        self.pass_bomb_timer = 12.0
                else:
                    alive = [a for a in self.agents.values() if a.alive]
                    self.pass_bomb_holder = random.choice(alive).slot_id if alive else -1
                    self.pass_bomb_timer = 12.0
            return

        if self.game_mode == "jet_bombing":
            if self.jet_warning:
                self.jet_warning["timer"] -= dt
                if self.jet_warning["timer"] <= 0:
                    room = self.rooms[self.jet_warning["room"]]
                    self.spawn_projectile(-2, "hazard", room.id, self.jet_warning["x"], 20.0, 0.0, 250.0, 12, "jet_bomb", (255, 80, 65))
                    self.jet_warning = None
                    self.next_jet_bomb = self.clock_time + 18.0
            elif self.clock_time >= self.next_jet_bomb:
                room_id = self.local_agent.room_id if self.local_agent else min(self.rooms)
                room = self.rooms[room_id]
                phase = int(self.clock_time // 18)
                x = 24 + ((phase * 107 + room_id * 53) % max(1, room.pixel_w - 48))
                direction = 1 if phase % 2 == 0 else -1
                self.jet_warning = {"room": room_id, "x": float(x), "timer": 2.2, "direction": direction}
            return

        if self.game_mode == "jet_fighter":
            self._update_jet_fighter_mode(dt)

    def _update_jet_fighter_mode(self, dt):
        run = self.jet_fighter_run
        if run:
            run["phase"] += dt
            run["x"] += run["direction"] * run["speed"] * dt
            run["y"] = run["base_y"] + math.sin(run["phase"] * 4.2) * 4.0
            run["roll"] = max(-0.55, min(0.55, -math.sin(run["phase"] * 4.2) * 0.30 + run["direction"] * 0.10))
            run["burst_timer"] -= dt
            if run["burst_timer"] <= 0.0:
                target = min(
                    (agent for agent in self.agents.values() if agent.alive and agent.room_id == run["room"]),
                    key=lambda agent: math.hypot(agent.cx - run["x"], agent.cy - run["y"]),
                    default=None,
                )
                if target:
                    angle = math.atan2(target.cy - run["y"], target.cx - run["x"])
                    for spread in (-0.14, 0.0, 0.14):
                        shot_angle = angle + spread
                        self.spawn_projectile(-3, "hazard", run["room"], run["x"], run["y"] + 3,
                                              math.cos(shot_angle) * 245.0, math.sin(shot_angle) * 245.0,
                                              2, "bullet", (255, 178, 72))
                run["burst_timer"] = 0.48
            room = self.rooms[run["room"]]
            if run["x"] < -64 or run["x"] > room.pixel_w + 64:
                self.jet_fighter_run = None
                self.next_jet_fighter = self.clock_time + 12.0
            return

        if self.jet_warning:
            self.jet_warning["timer"] -= dt
            if self.jet_warning["timer"] <= 0.0:
                warning = self.jet_warning
                room = self.rooms[warning["room"]]
                direction = int(warning.get("direction", 1))
                self.jet_fighter_run = {
                    "room": room.id,
                    "x": -58.0 if direction > 0 else room.pixel_w + 58.0,
                    "y": float(warning["y"]),
                    "base_y": float(warning["y"]),
                    "direction": direction,
                    "speed": 285.0,
                    "hp": 8,
                    "phase": 0.0,
                    "roll": 0.0,
                    "burst_timer": 0.45,
                }
                self.jet_warning = None
            return

        if self.clock_time < self.next_jet_fighter:
            return
        alive = sorted((agent for agent in self.agents.values() if agent.alive), key=lambda agent: agent.slot_id)
        if not alive:
            self.next_jet_fighter = self.clock_time + 2.0
            return
        target = alive[int(self.clock_time // 12.0) % len(alive)]
        room = self.rooms[target.room_id]
        direction = 1 if target.cx < room.pixel_w * 0.5 else -1
        flight_y = max(38.0, min(room.pixel_h - 48.0, target.cy - 66.0))
        self.jet_warning = {
            "room": target.room_id,
            "x": float(target.cx),
            "y": float(flight_y),
            "timer": 1.65,
            "direction": direction,
        }
        self.next_jet_fighter = self.clock_time + 12.0

    def draw(self, surf, render_alpha=1.0):
        """Interpolate presentation between fixed updates without altering simulation state."""
        alpha = max(0.0, min(1.0, float(render_alpha)))
        old_camera = (self.cam_x, self.cam_y)
        old_positions = []

        def interpolate(objects, previous):
            for obj in objects:
                pos = previous.get(id(obj))
                if pos is None:
                    continue
                old_positions.append((obj, obj.x, obj.y))
                px, py = pos
                if abs(obj.x - px) > 64.0 or abs(obj.y - py) > 64.0:
                    continue
                obj.x = px + (obj.x - px) * alpha
                obj.y = py + (obj.y - py) * alpha

        interpolate(self.agents.values(), self._render_previous["agents"])
        interpolate(self.enemies, self._render_previous["enemies"])
        interpolate(self.projectiles, self._render_previous["projectiles"])
        prev_cam_x, prev_cam_y = self._render_previous["camera"]
        self.cam_x = prev_cam_x + (self.cam_x - prev_cam_x) * alpha
        self.cam_y = prev_cam_y + (self.cam_y - prev_cam_y) * alpha
        try:
            self._draw_current(surf)
        finally:
            self.cam_x, self.cam_y = old_camera
            for obj, x, y in old_positions:
                obj.x, obj.y = x, y

    def _draw_current(self, surf):
        la = self.local_agent
        if not la:
            return
        room = self.rooms[la.room_id]
        cx = int(self.cam_x)
        cy = int(self.cam_y)

        # 1. Atmospheric Parallax Background (Jungle, Sea, Rooftop, Vault, Facility!)
        self._draw_background(surf, room, cx, cy)

        # 2. MI3 Doors, Security Terminals, Exit Doors
        self._draw_doors_and_terminals(surf, room, la, cx, cy)

        # 3. Pre-baked Single-Blit Room Tilemap + CC0 Props
        tile_layer = room.get_tile_surface(self.assets)
        surf.blit(tile_layer, (0, 0), area=pygame.Rect(cx, cy, INTERNAL_W, INTERNAL_H))

        # 4. Animated CC0 Mini-People & Beach Crabs / Butterflies!
        for npc in room.npcs:
            npc.draw(surf, cx, cy, self.assets)

        # 5. Security Lasers
        if room.emp_disabled_timer <= 0:
            for l in room.lasers:
                if not l.get("active", True):
                    continue
                period = l.get("blink_period", 0.0)
                if period > 0 and (int(self.clock_time / period) % 2 == 1):
                    continue
                x1p, y1p = int(l["x1"] - cx), int(l["y1"] - cy)
                x2p, y2p = int(l["x2"] - cx), int(l["y2"] - cy)
                pygame.draw.line(surf, (255, 32, 68), (x1p, y1p), (x2p, y2p), 3)
                pygame.draw.line(surf, (255, 225, 232), (x1p, y1p), (x2p, y2p), 1)

        # 6. Explosive Barrels & Pickups
        for b in room.barrels:
            if b["alive"]:
                surf.blit(self.assets.pickups["barrel"], (int(b["x"] - cx), int(b["y"] - cy)))

        for pk in room.pickups:
            if not pk["alive"]:
                continue
            bob_y = int(math.sin(pk["bob"]) * 0.5)
            px = int(pk["x"] - cx)
            py = int(pk["y"] - cy + bob_y)
            spr = self.assets.pickups.get(pk["kind"], self.assets.pickups["weapon"])
            surf.blit(spr, (px, py))

        self._draw_special_objects(surf, room, la, cx, cy)

        # 7. Back VFX (particles, ghosts, shell casings drawn BEHIND fighters so fighters stay 100% readable!)
        self.vfx.draw_back(surf, cx, cy)

        # 8. Enemies & Agents in current room
        for e in self.enemies:
            if e.alive and e.room_id == la.room_id:
                e.draw(surf, cx, cy, self.assets, self.vfx)

        for ag in self.agents.values():
            if ag.room_id == la.room_id and ag.slot_id != self.local_slot:
                ag.draw(surf, cx, cy, self.assets, self.vfx, is_local=False)
        la.draw(surf, cx, cy, self.assets, self.vfx, is_local=True)

        # 9. High-Contrast Outlined Projectiles
        for p in self.projectiles:
            if p.alive and p.room_id == la.room_id:
                p.draw(surf, cx, cy, self.vfx)

        # 10. Front VFX (thin shockwaves, arcs, sparks) + Floating Combat Texts
        self.vfx.draw_front(surf, cx, cy)
        for t in self.vfx.texts:
            self.assets.draw_text(surf, t.text, int(t.x - cx), int(t.y - cy), t.color, size="sm", center=True)

        # 11. Off-Screen & Cross-Room Opponent Directional Trackers (so players ALWAYS find each other in MP!)
        if self.mode == "multiplayer":
            self._draw_opponent_locators(surf, la, room, cx, cy)

        # 12. MI3 Room-Switch Wipe
        if self.room_wipe_timer > 0:
            frac = self.room_wipe_timer / 0.22
            bar_h = int((INTERNAL_H // 2) * frac)
            if bar_h > 0:
                pygame.draw.rect(surf, (8, 10, 18), (0, 0, INTERNAL_W, bar_h))
                pygame.draw.rect(surf, (8, 10, 18), (0, INTERNAL_H - bar_h, INTERNAL_W, bar_h))
                pygame.draw.line(surf, PALETTE["ui_accent"], (0, bar_h), (INTERNAL_W, bar_h), 2)
                pygame.draw.line(surf, PALETTE["ui_accent"], (0, INTERNAL_H - bar_h), (INTERNAL_W, INTERNAL_H - bar_h), 2)
            self.assets.draw_text(surf, f">> {self.room_wipe_label} <<", INTERNAL_W // 2, INTERNAL_H // 2, PALETTE["ui_accent"], size="md", center=True)

        # 13. Crisp HUD
        self.draw_hud(surf, la, room)

    def _draw_special_objects(self, surf, room, la, cx, cy):
        for rope in room.ropes:
            rx = int(rope["x"] - cx)
            y1, y2 = int(rope["y1"] - cy), int(rope["y2"] - cy)
            # A single twisted cord with a staggered strand highlight; no horizontal
            # crossbars, so it reads as rope rather than a ladder.
            pygame.draw.line(surf, (48, 38, 29), (rx, y1), (rx, y2), 3)
            pygame.draw.line(surf, (126, 91, 55), (rx, y1), (rx, y2), 1)
            for ry in range(y1 + 1, y2, 3):
                strand_x = rx + (1 if ((ry - y1) // 3) % 2 == 0 else -1)
                if 0 <= strand_x < surf.get_width() and 0 <= ry < surf.get_height():
                    surf.set_at((strand_x, ry), (220, 184, 126))
            for ry, offset in ((y1 + 1, -1), (y1 + 2, 1), (y2 - 3, 1), (y2 - 2, -1)):
                knot_x = rx + offset
                if 0 <= knot_x < surf.get_width() and 0 <= ry < surf.get_height():
                    surf.set_at((knot_x, ry), (184, 140, 87))

        for box in self.hide_boxes:
            if box["room"] != room.id or not box["alive"]:
                continue
            bx, by = int(box["x"] - cx), int(box["y"] - cy)
            pygame.draw.rect(surf, (29, 25, 23), (bx, by + 2, 16, 18))
            pygame.draw.rect(surf, (107, 70, 42), (bx + 1, by + 1, 14, 18))
            pygame.draw.rect(surf, (171, 119, 69), (bx + 2, by + 2, 12, 16))
            pygame.draw.line(surf, (211, 158, 95), (bx + 3, by + 3), (bx + 12, by + 3), 1)
            pygame.draw.line(surf, (113, 75, 46), (bx + 2, by + 7), (bx + 13, by + 7), 1)
            pygame.draw.line(surf, (113, 75, 46), (bx + 2, by + 13), (bx + 13, by + 13), 1)
            pygame.draw.line(surf, (207, 150, 84), (bx + 4, by + 8), (bx + 4, by + 12), 1)
            pygame.draw.line(surf, (207, 150, 84), (bx + 11, by + 14), (bx + 11, by + 17), 1)
            for nail_x, nail_y in ((3, 4), (12, 4), (3, 15), (12, 15)):
                nx, ny = bx + nail_x, by + nail_y
                if 0 <= nx < surf.get_width() and 0 <= ny < surf.get_height():
                    surf.set_at((nx, ny), (70, 61, 49))
            for crack_index, (crack_x, crack_y) in enumerate(box.get("cracks", ())):
                sx, sy = bx + crack_x, by + crack_y
                direction = -1 if crack_index % 2 == 0 else 1
                crack = [(sx, sy), (sx + direction, sy + 2), (sx - direction, sy + 4), (sx, sy + 6)]
                pygame.draw.lines(surf, (67, 43, 28), False, crack, 1)
                pygame.draw.line(surf, (224, 174, 110), (sx - 1, sy + 1), (sx, sy + 2), 1)
            if box.get("damage_flash", 0.0) > 0:
                pygame.draw.rect(surf, (239, 205, 146), (bx + 1, by + 1, 14, 18), 1)
            near_box = math.hypot(la.cx - (box["x"] + 8), la.cy - (box["y"] + 8)) <= 25.0
            if box["occupant"] == la.slot_id:
                key = self.settings.key_name("door")
                self.assets.draw_text(surf, f"[{key}] OR MOVE: EXIT", bx + 8, by - 7, (255, 230, 135), size="sm", center=True)
            elif near_box and box["occupant"] is None:
                key = self.settings.key_name("door")
                self.assets.draw_text(surf, f"[{key}] HIDE", bx + 8, by - 7, (130, 235, 255), size="sm", center=True)

        for mine in self.mines:
            if not mine["alive"] or mine["room"] != room.id:
                continue
            visible = mine["owner"] == la.slot_id or math.hypot(la.cx - mine["x"], la.cy - mine["y"]) < 34.0
            if not visible:
                continue
            mx, my = int(mine["x"] - cx), int(mine["y"] - cy)
            col = (255, 76, 91) if mine["arm"] <= 0 else (230, 185, 85)
            pygame.draw.rect(surf, (22, 24, 30), (mx - 4, my - 2, 8, 4))
            pygame.draw.rect(surf, col, (mx - 3, my - 2, 6, 3))
            if mine["arm"] <= 0:
                surf.set_at((mx, my - 1), (255, 255, 220))

        for portal in self.portals:
            if portal["room"] != room.id:
                continue
            x, y = int(portal["x"] - cx), int(portal["y"] - cy)
            color = tuple(portal["color"])
            pygame.draw.ellipse(surf, (16, 20, 34), (x - 7, y - 12, 14, 24), 3)
            pygame.draw.ellipse(surf, color, (x - 5, y - 10, 10, 20), 2)
            pygame.draw.line(surf, (230, 245, 255), (x - 2, y + 6), (x + 3, y - 5), 1)

        for drop in self.cosmetic_drops:
            if drop["room"] == room.id:
                icon = self.assets.get_cosmetic_icon(drop["id"])
                surf.blit(icon, (int(drop["x"] - cx - icon.get_width() // 2), int(drop["y"] - cy - icon.get_height() // 2)))

        if self.game_mode == "hack" and self.mode == "multiplayer":
            rid, x, y = self.hack_node
            if rid == room.id:
                sx, sy = int(x - cx), int(y - cy)
                pygame.draw.circle(surf, (20, 24, 38), (sx, sy), 11)
                pygame.draw.circle(surf, (85, 240, 255), (sx, sy), 8, 2)
                pygame.draw.circle(surf, (255, 85, 130), (sx, sy), 4, 1)
                pygame.draw.line(surf, (235, 250, 255), (sx, sy - 5), (sx, sy + 5), 1)
                pygame.draw.line(surf, (235, 250, 255), (sx - 5, sy), (sx + 5, sy), 1)

        if self.game_mode == "dismantle_bombs" and self.mode == "multiplayer":
            rid, x, y = self.mode_bomb_site
            if rid == room.id:
                bx, by = int(x - cx), int(y - cy)
                pygame.draw.circle(surf, (255, 70, 78), (bx, by), 8, 2)
                self.assets.draw_text(surf, "SITE", bx, by - 12, (255, 130, 130), size="sm", center=True)

        if self.game_mode == "jet_bombing" and self.jet_warning and self.jet_warning["room"] == room.id:
            direction = int(self.jet_warning.get("direction", 1))
            progress = 1.0 - max(0.0, self.jet_warning["timer"]) / 2.2
            plane_x = self.jet_warning["x"] + direction * (-112.0 + progress * 224.0)
            plane_y = 48.0 + math.sin(self.clock_time * 5.0) * 2.0
            draw_sprite_stack_vehicle(
                surf, "jet", (plane_x - cx, plane_y - cy),
                roll=math.sin(self.clock_time * 3.2) * 0.18,
                facing=direction, phase=self.clock_time,
            )
            target_x = int(self.jet_warning["x"] - cx)
            pygame.draw.line(surf, (55, 19, 31), (target_x, int(plane_y - cy + 8)), (target_x, INTERNAL_H - 33), 3)
            pygame.draw.line(surf, (255, 81, 86), (target_x, int(plane_y - cy + 8)), (target_x, INTERNAL_H - 33), 1)

        if self.game_mode == "jet_fighter":
            fighter = self.jet_fighter_run
            if fighter and fighter["room"] == room.id:
                plane_center = (fighter["x"] - cx, fighter["y"] - cy)
                draw_sprite_stack_vehicle(
                    surf, "jet", plane_center, roll=fighter["roll"],
                    facing=fighter["direction"], phase=fighter["phase"],
                )
                engine_x = int(fighter["x"] - cx - fighter["direction"] * 31)
                engine_y = int(fighter["y"] - cy)
                pygame.draw.line(surf, (255, 110, 58), (engine_x, engine_y), (engine_x - fighter["direction"] * 10, engine_y), 2)
                self.assets.draw_text(surf, f"JET {fighter['hp']}/8", int(fighter["x"] - cx), int(fighter["y"] - cy - 17), (255, 211, 125), size="sm", center=True)
            elif self.jet_warning and self.jet_warning["room"] == room.id:
                lane_y = int(self.jet_warning["y"] - cy)
                for sx in range(16, INTERNAL_W - 16, 12):
                    pygame.draw.line(surf, (255, 86, 82), (sx, lane_y), (sx + 5, lane_y), 1)
                edge_x = 8 if self.jet_warning.get("direction", 1) > 0 else INTERNAL_W - 8
                arrow = [(edge_x, lane_y), (edge_x - 7 if edge_x > INTERNAL_W // 2 else edge_x + 7, lane_y - 4),
                         (edge_x - 7 if edge_x > INTERNAL_W // 2 else edge_x + 7, lane_y + 4)]
                pygame.draw.polygon(surf, (255, 125, 87), arrow)

        if self.game_mode == "pass_bomb" and self.pass_bomb_holder == la.slot_id:
            pygame.draw.circle(surf, (255, 70, 75), (int(la.cx - cx), int(la.y - cy - 5)), 4)
            pygame.draw.circle(surf, (255, 230, 120), (int(la.cx - cx), int(la.y - cy - 5)), 1)

    def _draw_opponent_locators(self, surf, la, room, cx, cy):
        """Draw Mini-Militia directional edge arrows pointing toward off-screen or adjacent-room opponents!"""
        for other in self.agents.values():
            if other.slot_id == la.slot_id or not other.alive or other.camo_timer > 0:
                continue
            if other.room_id == la.room_id:
                sx = other.cx - cx
                sy = other.cy - cy
                if 8 <= sx <= INTERNAL_W - 8 and 8 <= sy <= INTERNAL_H - 8:
                    continue
                ix = max(24, min(INTERNAL_W - 24, int(sx)))
                iy = max(44, min(INTERNAL_H - 36, int(sy)))
                pygame.draw.circle(surf, (10, 12, 20), (ix, iy), 5)
                pygame.draw.circle(surf, other.color, (ix, iy), 3)
                self.assets.draw_text(surf, other.name[:6], ix, iy - 8, other.color, size="sm", center=True)
            else:
                # Point toward the door in our room that leads to their room!
                best_door = None
                for d in room.doors:
                    if int(d["target_room"]) == other.room_id:
                        best_door = d
                        break
                if best_door is None and room.doors:
                    best_door = room.doors[0]
                if best_door:
                    dx = max(36, min(INTERNAL_W - 36, int(best_door["x"] + 10 - cx)))
                    dy = max(46, min(INTERNAL_H - 38, int(best_door["y"] - 16 - cy)))
                    rname = self.rooms[other.room_id].name[:8]
                    self.assets.draw_text(surf, f"v {other.name[:6]} ({rname})", dx, dy, other.color, size="sm", center=True)

    def _draw_background(self, surf, room, cx, cy):
        strip = self.assets.get_parallax_strip(room.theme, INTERNAL_H)
        sw = strip.get_width()
        factor = 0.22 if room.theme in ("rooftop", "sea", "jungle") else 0.38
        off = -(int(cx * factor) % sw)
        surf.blit(strip, (off, 0))
        if off + sw < INTERNAL_W:
            surf.blit(strip, (off + sw, 0))

        # Animated sparkling ocean wave crests on Sea maps!
        if room.theme == "sea":
            wave_shift = int(self.clock_time * 22) % 32
            for wx in range(-wave_shift, INTERNAL_W, 32):
                pygame.draw.line(surf, (215, 250, 255), (wx, 184), (wx + 12, 184), 1)

    def _draw_doors_and_terminals(self, surf, room, la, cx, cy):
        door_key = self.settings.key_name("door")
        for d in room.doors:
            dx = int(d["x"] - cx)
            dy = int(d["y"] - cy)
            col = tuple(d.get("color", (0, 225, 255)))
            if d.get("locked"):
                col = (255, 68, 85)
            flashing = room.door_flash.get(d["id"], 0.0) > 0

            pygame.draw.rect(surf, (24, 30, 46), (dx, dy, 20, 28), border_radius=2)
            pygame.draw.rect(surf, col, (dx, dy, 20, 28), 2, border_radius=2)
            if flashing:
                pygame.draw.rect(surf, (215, 250, 255), (dx + 3, dy + 3, 14, 23))
            else:
                pygame.draw.rect(surf, (38, 48, 72), (dx + 3, dy + 4, 6, 22))
                pygame.draw.rect(surf, (38, 48, 72), (dx + 11, dy + 4, 6, 22))
                pygame.draw.line(surf, col, (dx + 10, dy + 4), (dx + 10, dy + 25))
            pygame.draw.rect(surf, col, (dx + 5, dy - 4, 10, 3))

            if math.hypot((d["x"] + 10) - la.cx, (d["y"] + 14) - la.cy) <= 26.0:
                lbl = f"[{door_key}] {d.get('label', 'ENTER')}"
                if d.get("locked"):
                    lbl = f"[{door_key}] UNLOCK" if la.keycards > 0 else "LOCKED (KEYCARD)"
                self.assets.draw_text(surf, lbl, dx + 10, dy - 11, col, center=True)

        if room.exit_door:
            ed = room.exit_door
            dx, dy = int(ed["x"] - cx), int(ed["y"] - cy)
            col = (255, 75, 90) if ed.get("locked") else (75, 255, 145)
            pygame.draw.rect(surf, (20, 42, 34), (dx, dy, 22, 28), border_radius=2)
            pygame.draw.rect(surf, col, (dx, dy, 22, 28), 2, border_radius=2)
            self.assets.draw_text(surf, "EXIT", dx + 11, dy + 14, col, center=True)
            if math.hypot((ed["x"] + 11) - la.cx, (ed["y"] + 14) - la.cy) <= 26.0:
                prompt = f"[{door_key}] EXTRACT!" if not ed.get("locked") else f"[{door_key}] KEYCARD EXIT"
                self.assets.draw_text(surf, prompt, dx + 11, dy - 10, col, center=True)

        for term in room.terminals:
            tx, ty = int(term["x"] - cx), int(term["y"] - cy)
            hacked = term.get("hacked", False)
            scol = (75, 255, 145) if hacked else (255, 195, 55)
            pygame.draw.rect(surf, (42, 52, 74), (tx, ty + 6, 14, 14))
            pygame.draw.rect(surf, (16, 22, 34), (tx + 1, ty, 12, 9))
            pygame.draw.rect(surf, scol, (tx + 2, ty + 1, 10, 7), 1)
            surf.fill(scol, (tx + 4, ty + 3, 6, 3))
            if not hacked and math.hypot((term["x"] + 7) - la.cx, (term["y"] + 10) - la.cy) <= 24.0:
                self.assets.draw_text(surf, f"[{door_key}] HACK", tx + 7, ty - 8, scol, center=True)

    def draw_hud(self, surf, la, room):
        # Top-Left Status Panel
        pygame.draw.rect(surf, (12, 15, 26), (4, 4, 160, 40), border_radius=3)
        pygame.draw.rect(surf, PALETTE["ui_border"], (4, 4, 160, 40), 1, border_radius=3)

        flash = la.heart_flash_timer > 0 and int(la.heart_flash_timer * 24) % 2 == 0
        for i in range(10):
            hx, hy = 8 + i * 10, 8
            rem = la.hp - i * 2
            spr = self.assets.hearts["full"] if rem >= 2 else (self.assets.hearts["half"] if rem == 1 else self.assets.hearts["empty"])
            surf.blit(spr, (hx, hy))
            if flash:
                surf.blit(self.assets.hearts["flash"], (hx, hy))

        lv_str = "INF LIVES" if self.unlimited_lives else f"x{la.lives} LIVES"
        self.assets.draw_text(surf, lv_str, 112, 12, PALETTE["ui_gold"], size="sm")

        # Shield Bar
        sh_x, sh_y, sh_w = 8, 21, 70
        pygame.draw.rect(surf, (24, 32, 48), (sh_x, sh_y, sh_w, 7))
        sh_frac = max(0.0, la.shield_durability / SHIELD_MAX_DURABILITY)
        sh_col = (255, 75, 95) if la.shield_broken_timer > 0 else ((90, 215, 255) if la.shield_up else (55, 145, 215))
        pygame.draw.rect(surf, sh_col, (sh_x, sh_y, int(sh_w * sh_frac), 7))
        pygame.draw.rect(surf, (110, 145, 190), (sh_x, sh_y, sh_w, 7), 1)
        self.assets.draw_text(surf, "SHLD ON" if la.shield_up else ("BROKEN" if la.shield_broken_timer > 0 else "SHIELD"), sh_x + 3, sh_y + 1, (245, 250, 255), size="sm")

        # Jetpack Fuel Bar
        jp_x, jp_y, jp_w = 84, 21, 74
        pygame.draw.rect(surf, (38, 26, 18), (jp_x, jp_y, jp_w, 7))
        jp_frac = max(0.0, la.jetpack_fuel / JETPACK_MAX_FUEL)
        jp_col = (255, 230, 85) if la.jetpack_overboost > 0 else PALETTE["fuel"]
        pygame.draw.rect(surf, jp_col, (jp_x, jp_y, int(jp_w * jp_frac), 7))
        pygame.draw.rect(surf, (185, 125, 68), (jp_x, jp_y, jp_w, 7), 1)
        self.assets.draw_text(surf, "JET BOOST" if la.jetpack_overboost > 0 else "JETPACK", jp_x + 3, jp_y + 1, (255, 248, 235), size="sm")

        status_line = f"{'CRAWLING' if la.crawling else 'STANDING'} | SCORE: {la.score}"
        if la.keycards > 0:
            status_line += f" | KEY x{la.keycards}"
        self.assets.draw_text(surf, status_line, 8, 33, PALETTE["ui_green"] if la.crawling else PALETTE["white"], size="sm")
        self.assets.draw_text(surf, f"GREN {la.grenades} | MINE {la.mine_charges}", 8, 47, (255, 190, 105), size="sm")
        if la.umbrella_kind:
            self.assets.draw_text(surf, f"UMBRELLA {int(la.umbrella_durability)}", 112, 47, (150, 230, 255), size="sm")

        if self.mode == "multiplayer" and self.game_mode == "hack":
            pygame.draw.rect(surf, (15, 20, 32), (174, 34, 132, 16), border_radius=3)
            pygame.draw.rect(surf, (70, 210, 230), (174, 34, 132, 16), 1, border_radius=3)
            pygame.draw.rect(surf, (70, 230, 160), (177, 42, int(60 * self.hack_progress[0] / 100), 5))
            pygame.draw.rect(surf, (255, 82, 120), (243, 42, int(60 * self.hack_progress[1] / 100), 5))
            self.assets.draw_text(surf, "HACK  A     B", 240, 37, (235, 245, 255), size="sm", center=True)
        elif self.mode == "multiplayer" and self.game_mode == "dismantle_bombs":
            if self.mode_bomb["planted"]:
                self.assets.draw_text(surf, f"BOMB {self.mode_bomb['timer']:.0f}s DEFUSE {self.mode_bomb['progress']:.1f}/2", INTERNAL_W // 2, 42, (255, 120, 110), size="sm", center=True)
            else:
                self.assets.draw_text(surf, "E: PLANT AT SITE", INTERNAL_W // 2, 42, (255, 180, 120), size="sm", center=True)
        elif self.mode == "multiplayer" and self.game_mode == "pass_bomb":
            holder = self.agents.get(self.pass_bomb_holder)
            self.assets.draw_text(surf, f"BOMB: {holder.name if holder else 'IN FLIGHT'} {max(0, self.pass_bomb_timer):.1f}s", INTERNAL_W // 2, 42, (255, 120, 110), size="sm", center=True)
        elif self.mode == "multiplayer" and self.game_mode == "jet_bombing" and self.jet_warning:
            self.assets.draw_text(surf, f"BOMBING RUN IN {self.jet_warning['timer']:.1f}s - MOVE!", INTERNAL_W // 2, 42, (255, 120, 100), size="sm", center=True)
        elif self.mode == "multiplayer" and self.game_mode == "drones":
            drone_state = "REBUILDING" if la.drone_rebuild_timer > 0 else (f"{la.drone_hp} HP" if la.drone_active else "DOWN")
            self.assets.draw_text(surf, f"DRONE {drone_state} | SHOOT: FIRE  HIJACK: {self.settings.key_name('door')}", INTERNAL_W // 2, 42, (129, 226, 255), size="sm", center=True)
        elif self.mode == "multiplayer" and self.game_mode == "jet_fighter":
            if self.jet_fighter_run:
                msg = f"INTERCEPTOR {self.jet_fighter_run['hp']}/8 HP | SHOOT IT DOWN +300"
            elif self.jet_warning:
                msg = f"STRAFE IN {self.jet_warning['timer']:.1f}s — LEAVE THE MARKED LANE"
            else:
                msg = "INTERCEPTOR SWEEP INBOUND"
            self.assets.draw_text(surf, msg, INTERNAL_W // 2, 42, (255, 190, 110), size="sm", center=True)

        # Top-Center Mini Militia Match Timer & Mode Pill (Multiplayer)
        if self.mode == "multiplayer":
            disp_t = max(0, int(math.ceil(self.match_timer)))
            mins = disp_t // 60
            secs = disp_t % 60
            final_ten = (0 < self.match_timer <= 10.0)
            mode_short = MP_MODE_BY_ID.get(self.game_mode, {"name": "DM"})["name"].split()[0][:6]
            pill_w = 132
            pill_r = pygame.Rect(INTERNAL_W // 2 - pill_w // 2, 4, pill_w, 19)
            bg_c = (32, 26, 14) if (final_ten and int(self.clock_time * 4) % 2 == 0) else (12, 15, 26)
            bd_c = PALETTE["ui_gold"] if final_ten else PALETTE["ui_accent"]
            pygame.draw.rect(surf, bg_c, pill_r, border_radius=3)
            pygame.draw.rect(surf, bd_c, pill_r, 2 if final_ten else 1, border_radius=3)
            t_col = (255, 236, 130) if final_ten else PALETTE["ui_gold"]
            self.assets.draw_text(surf, f"{mode_short} {mins:02d}:{secs:02d}", INTERNAL_W // 2, 13, t_col, size="sm", center=True)

        # Bottom-Left Weapon & Power Cards
        pygame.draw.rect(surf, (12, 15, 26), (4, INTERNAL_H - 28, 224, 24), border_radius=3)
        pygame.draw.rect(surf, PALETTE["ui_border"], (4, INTERNAL_H - 28, 224, 24), 1, border_radius=3)

        wid = "pistol" if la.shield_up else la.current_weapon
        wspec = WEAPONS[wid]
        ammo = la.weapons.get(wid, -1)
        ammo_txt = "INF" if ammo == -1 else str(ammo)
        surf.blit(self.assets.guns[wid], (8, INTERNAL_H - 20))
        self.assets.draw_text(surf, f"{wspec['short'][:7]}:{ammo_txt}", 30, INTERNAL_H - 23, wspec["color"], size="sm")
        self.assets.draw_text(surf, f"[{self.settings.key_name('next_gun')}] SWITCH", 30, INTERNAL_H - 13, PALETTE["muted"], size="sm")

        pid = la.current_power_id
        pspec = POWER_BY_ID[pid]
        cd = la.power_cooldowns.get(pid, 0.0)
        act = la.power_timers.get(pid, 0.0)
        pygame.draw.line(surf, PALETTE["ui_border"], (112, INTERNAL_H - 26), (112, INTERNAL_H - 6), 1)
        px = 118
        self.assets.draw_text(surf, f"PWR: {pspec['short'][:8]}", px, INTERNAL_H - 23, pspec["color"], size="sm")
        if act > 0:
            pstat, pcol = f"ON {act:.1f}s", PALETTE["ui_green"]
        elif cd > 0:
            pstat, pcol = f"WAIT {cd:.1f}s", PALETTE["ui_red"]
        else:
            pstat, pcol = "READY", PALETTE["white"]
        self.assets.draw_text(surf, pstat, px, INTERNAL_H - 13, pcol, size="sm")

        # Top-Right Multi-Room Radar
        rids = sorted(self.rooms.keys())
        radar_w = min(164, max(96, min(6, len(rids)) * 23 + 16))
        rx = INTERNAL_W - radar_w - 4
        pygame.draw.rect(surf, (12, 15, 26), (rx, 4, radar_w, 33), border_radius=3)
        pygame.draw.rect(surf, PALETTE["ui_border"], (rx, 4, radar_w, 33), 1, border_radius=3)
        self.assets.draw_text(surf, room.name[:16], rx + 5, 7, PALETTE["ui_accent"], size="sm")

        radar_rooms = rids[:6]
        if la.room_id in rids and la.room_id not in radar_rooms:
            radar_rooms[-1] = la.room_id
        for idx, rid in enumerate(radar_rooms):
            nx, ny = rx + 8 + idx * 23, 20
            is_here = (rid == la.room_id)
            pygame.draw.rect(surf, (25, 58, 74) if is_here else (24, 28, 42), (nx, ny, 18, 12), border_radius=2)
            pygame.draw.rect(surf, PALETTE["ui_accent"] if is_here else (75, 88, 118), (nx, ny, 18, 12), 1, border_radius=2)
            occupants = [a for a in self.agents.values() if a.alive and a.room_id == rid and (a.slot_id == self.local_slot or a.camo_timer <= 0)]
            for oi, occ in enumerate(occupants[:4]):
                surf.fill(occ.color, (nx + 3 + oi * 4, ny + 4, 3, 4))

        # Mini Militia Ranked Scoreboard Strip (Multiplayer) or Hostiles Counter (Singleplayer)
        if self.mode == "multiplayer":
            sy = 61
            if self.ping_display > 0:
                pcol = PALETTE["ui_green"] if self.ping_display < 80 else PALETTE["ui_gold"]
                self.assets.draw_text(surf, f"{self.fps_display}FPS | PING {self.ping_display}ms", INTERNAL_W - 6, sy, pcol, size="sm", right=True)
                sy += 11
            for rank_i, ag in enumerate(sorted(self.agents.values(), key=lambda a: (a.score, a.kills, a.lives), reverse=True)):
                col = ag.color if (self.unlimited_lives or ag.lives > 0) else PALETTE["muted"]
                l_tag = "" if self.unlimited_lives else f" L:{ag.lives}"
                txt = f"#{rank_i + 1} {ag.name[:8]} {ag.score}PT K:{ag.kills}{l_tag}"
                self.assets.draw_text(surf, txt, INTERNAL_W - 6, sy, col, size="sm", right=True)
                sy += 11
        else:
            rem_enemies = sum(1 for e in self.enemies if e.alive)
            self.assets.draw_text(surf, f"HOSTILES: {rem_enemies} | {self.fps_display}FPS", INTERNAL_W - 6, 61, PALETTE["ui_gold"], size="sm", right=True)

        ky = INTERNAL_H - 38
        for msg, _ in reversed(self.killfeed):
            self.assets.draw_text(surf, msg, INTERNAL_W - 6, ky, PALETTE["ui_gold"], size="sm", right=True)
            ky -= 11

        if not la.alive and (self.unlimited_lives or la.lives > 0):
            pygame.draw.rect(surf, (12, 14, 24), (INTERNAL_W // 2 - 88, INTERNAL_H // 2 - 18, 176, 34), border_radius=4)
            pygame.draw.rect(surf, PALETTE["ui_red"], (INTERNAL_W // 2 - 88, INTERNAL_H // 2 - 18, 176, 34), 1, border_radius=4)
            self.assets.draw_text(surf, f"RESPAWNING IN {max(0.1, la.respawn_timer):.1f}s", INTERNAL_W // 2, INTERNAL_H // 2 - 4, PALETTE["ui_red"], size="md", center=True)
            rem_lbl = "UNLIMITED LIVES" if self.unlimited_lives else f"{la.lives} LIVES REMAINING"
            self.assets.draw_text(surf, rem_lbl, INTERNAL_W // 2, INTERNAL_H // 2 + 10, PALETTE["white"], size="sm", center=True)
            if self.mode == "multiplayer":
                board = sorted(self.agents.values(), key=lambda a: (a.score, a.kills, a.lives), reverse=True)
                top = INTERNAL_H // 2 + 24
                pygame.draw.rect(surf, (10, 14, 23), (INTERNAL_W // 2 - 91, top, 182, 13 + len(board[:4]) * 12), border_radius=3)
                self.assets.draw_text(surf, "MATCH SCOREBOARD  |  T CHAT", INTERNAL_W // 2, top + 2, PALETTE["ui_accent"], size="sm", center=True)
                for i, agent in enumerate(board[:4]):
                    self.assets.draw_text(surf, f"{i+1}. {agent.name[:8]}  {agent.score}PT  K:{agent.kills}", INTERNAL_W // 2 - 82, top + 14 + i * 12, agent.color, size="sm")
