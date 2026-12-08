"""Interactive Multi-Room Level Editor (Tiles, Doors between Rooms, Lasers, Terminals, Guns, 10 Powers, Enemies)."""
import copy
import pygame
from src.config import INTERNAL_W, INTERNAL_H, TILE_SIZE, PALETTE, WEAPON_ORDER, POWERS
from src.levels import RoomBuilder, make_blank_editor_level, save_custom_level


class LevelEditor:
    """Full visual pixel-art multi-room level editor with instant Test-Play and Save."""

    TOOLS = [
        ("wall", "1:WALL"),
        ("catwalk", "2:CATWALK"),
        ("vent", "3:VENT"),
        ("spikes", "4:SPIKES"),
        ("door", "5:DOOR"),
        ("laser", "6:LASER"),
        ("weapon", "7:GUN"),
        ("power", "8:POWER"),
        ("enemy", "9:ENEMY"),
        ("spawn", "0:SPAWN/EXIT"),
    ]

    ENEMY_TYPES = ["guard", "shield_guard", "sniper", "drone", "turret", "rpg_heavy", "boss"]
    THEMES = ["jungle", "sea", "facility", "vault", "rooftop", "bunker"]

    def __init__(self, assets, audio):
        self.assets = assets
        self.audio = audio
        self.level = make_blank_editor_level("CUSTOM OPS 1")
        self.room_idx = 0
        self.tool_idx = 0
        self.weapon_sub_idx = 3  # Flamethrower / RPG etc.
        self.power_sub_idx = 1
        self.enemy_sub_idx = 0
        self.spawn_mode_exit = False
        self.cam_x = 0.0
        self.cam_y = 0.0
        self.status_msg = "L-CLICK: PLACE | R-CLICK: ERASE | ARROWS/WASD: PAN | WHEEL: SUB-ITEM"
        self.status_timer = 5.0
        self.buttons = []

    @property
    def cur_room(self):
        self.room_idx %= len(self.level["rooms"])
        return self.level["rooms"][self.room_idx]

    def set_status(self, msg):
        self.status_msg = msg
        self.status_timer = 3.2

    def add_room(self):
        if len(self.level["rooms"]) >= 5:
            self.set_status("MAX 5 INTERCONNECTED ROOMS REACHED")
            return
        new_id = len(self.level["rooms"])
        rb = RoomBuilder(new_id, f"HALL {new_id + 1}", cols=34, rows=17, theme="vault" if new_id % 2 else "facility")
        rb.spawn(4, 15)
        self.level["rooms"].append(rb.build())
        self.room_idx = new_id
        self.cam_x = 0.0
        self.cam_y = 0.0
        self.audio.play("menu_select")
        self.set_status(f"ADDED ROOM {new_id + 1}! PLACE DOORS TO LINK ROOMS")

    def cycle_sub_item(self, step=1):
        tname = self.TOOLS[self.tool_idx][0]
        if tname == "weapon":
            self.weapon_sub_idx = (self.weapon_sub_idx + step) % len(WEAPON_ORDER)
            self.set_status(f"WEAPON CRATE: {WEAPON_ORDER[self.weapon_sub_idx].upper()}")
        elif tname == "power":
            self.power_sub_idx = (self.power_sub_idx + step) % len(POWERS)
            self.set_status(f"POWER CAPSULE: {POWERS[self.power_sub_idx]['name']}")
        elif tname == "enemy":
            self.enemy_sub_idx = (self.enemy_sub_idx + step) % len(self.ENEMY_TYPES)
            self.set_status(f"HOSTILE: {self.ENEMY_TYPES[self.enemy_sub_idx].upper()}")
        elif tname == "spawn":
            self.spawn_mode_exit = not self.spawn_mode_exit
            self.set_status("MODE: EXTRACTION EXIT" if self.spawn_mode_exit else "MODE: PLAYER SPAWN")

    def handle_event(self, ev, mx, my):
        """Returns action string ('test', 'menu', None)."""
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                return "menu"
            if pygame.K_1 <= ev.key <= pygame.K_9:
                self.tool_idx = ev.key - pygame.K_1
                self.cycle_sub_item(0)
            elif ev.key == pygame.K_0:
                self.tool_idx = 9
                self.cycle_sub_item(0)
            elif ev.key == pygame.K_q:
                self.cycle_sub_item(-1)
            elif ev.key == pygame.K_e:
                self.cycle_sub_item(1)
            elif ev.key == pygame.K_TAB:
                self.room_idx = (self.room_idx + 1) % len(self.level["rooms"])
                self.set_status(f"EDITING {self.cur_room['name']}")

        elif ev.type == pygame.MOUSEWHEEL:
            self.cycle_sub_item(1 if ev.y > 0 else -1)

        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            # Check UI toolbar buttons first
            for rect, act in self.buttons:
                if rect.collidepoint(mx, my):
                    self.audio.play("menu_select")
                    if act.startswith("tool_"):
                        self.tool_idx = int(act.split("_")[1])
                        self.cycle_sub_item(0)
                        return None
                    elif act.startswith("room_"):
                        self.room_idx = int(act.split("_")[1])
                        return None
                    elif act == "add_room":
                        self.add_room()
                        return None
                    elif act == "sub_next":
                        self.cycle_sub_item(1)
                        return None
                    elif act == "theme":
                        cur_t = self.cur_room.get("theme", "jungle")
                        nxt_t = self.THEMES[(self.THEMES.index(cur_t) + 1) % len(self.THEMES)] if cur_t in self.THEMES else "jungle"
                        self.cur_room["theme"] = nxt_t
                        self.set_status(f"ROOM THEME: {nxt_t.upper()} (WITH MINI PEOPLE!)")
                        return None
                    elif act == "save":
                        save_custom_level(self.level)
                        self.set_status(f"SAVED '{self.level['name']}' TO CAMPAIGN & MP!")
                        return None
                    elif act == "clear":
                        self.level = make_blank_editor_level(self.level["name"])
                        self.room_idx = 0
                        self.set_status("RESET TO CLEAN 2-ROOM TEMPLATE")
                        return None
                    elif act == "test":
                        return "test"
                    elif act == "menu":
                        return "menu"

            if my > 34:
                self._place_at(mx, my, erase=False)

        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 3:
            if my > 34:
                self._place_at(mx, my, erase=True)

        return None

    def _place_at(self, mx, my, erase=False):
        room = self.cur_room
        wx = int(mx + self.cam_x)
        wy = int(my + self.cam_y)
        tx = wx // TILE_SIZE
        ty = wy // TILE_SIZE
        if tx <= 0 or ty <= 0 or tx >= room["cols"] - 1 or ty >= room["rows"] - 1:
            return

        if erase:
            room["grid"][ty][tx] = 0
            room["doors"] = [d for d in room["doors"] if abs(d["x"] - tx * TILE_SIZE) > 14 or abs(d["y"] - ty * TILE_SIZE) > 22]
            room["lasers"] = [l for l in room["lasers"] if not (min(l["x1"], l["x2"]) <= wx <= max(l["x1"], l["x2"]) and abs(l["y1"] - wy) < 10)]
            room["pickups"] = [p for p in room["pickups"] if abs(p["x"] - wx) > 12 or abs(p["y"] - wy) > 12]
            room["enemies"] = [e for e in room["enemies"] if abs(e["x"] - wx) > 14 or abs(e["y"] - wy) > 16]
            return

        tname = self.TOOLS[self.tool_idx][0]
        cur_theme = room.get("theme", "facility")
        if tname == "wall":
            room["grid"][ty][tx] = 6 if cur_theme == "jungle" else (8 if cur_theme == "sea" else 1)
        elif tname == "catwalk":
            room["grid"][ty][tx] = 9 if cur_theme in ("jungle", "sea") else 2
        elif tname == "vent":
            room["grid"][ty][tx] = 3
        elif tname == "spikes":
            room["grid"][ty][tx] = 10 if cur_theme in ("jungle", "sea") else 4
        elif tname == "door":
            if len(self.level["rooms"]) < 2:
                self.add_room()
            next_rid = (self.room_idx + 1) % len(self.level["rooms"])
            did_here = f"ed_{self.room_idx}_{len(room['doors'])}"
            did_there = f"ed_{next_rid}_{len(self.level['rooms'][next_rid]['doors'])}"
            col = [(0, 225, 255), (255, 195, 55), (90, 250, 145), (195, 100, 255)][len(room["doors"]) % 4]
            room["doors"].append({
                "id": did_here,
                "x": tx * TILE_SIZE,
                "y": (ty + 1) * TILE_SIZE - 28,
                "target_room": next_rid,
                "target_door": did_there,
                "label": f"ROOM {next_rid + 1}",
                "color": list(col),
                "locked": False,
            })
            # Auto-create paired return door in target room so door transitions work immediately!
            dest = self.level["rooms"][next_rid]
            dest["doors"].append({
                "id": did_there,
                "x": min((dest["cols"] - 4) * TILE_SIZE, tx * TILE_SIZE),
                "y": (dest["rows"] - 2) * TILE_SIZE - 28,
                "target_room": self.room_idx,
                "target_door": did_here,
                "label": f"ROOM {self.room_idx + 1}",
                "color": list(col),
                "locked": False,
            })
            self.audio.play("door")
            self.set_status(f"LINKED DOOR: ROOM {self.room_idx + 1} <-> ROOM {next_rid + 1}")
        elif tname == "laser":
            # Waist-high horizontal MI3 crawl-under laser spanning 6 tiles
            y = (ty + 1) * TILE_SIZE - 15
            room["lasers"].append({
                "x1": tx * TILE_SIZE,
                "y1": y,
                "x2": min(room["cols"] - 1, tx + 6) * TILE_SIZE,
                "y2": y,
                "active": True,
                "blink_period": 0.0,
            })
            self.set_status("PLACED MI3 WAIST LASER (CRAWL UNDERNEATH!)")
        elif tname == "weapon":
            wid = WEAPON_ORDER[self.weapon_sub_idx]
            room["pickups"].append({
                "kind": "weapon",
                "sub": wid,
                "x": tx * TILE_SIZE + 1,
                "y": (ty + 1) * TILE_SIZE - 14,
                "respawn": True,
            })
        elif tname == "power":
            pid = POWERS[self.power_sub_idx]["id"]
            room["pickups"].append({
                "kind": "power",
                "sub": pid,
                "x": tx * TILE_SIZE + 1,
                "y": (ty + 1) * TILE_SIZE - 14,
                "respawn": True,
            })
        elif tname == "enemy":
            ek = self.ENEMY_TYPES[self.enemy_sub_idx]
            ey = ty * TILE_SIZE if ek == "turret" else ((ty + 1) * TILE_SIZE - (36 if ek == "boss" else 21))
            room["enemies"].append({"kind": ek, "x": tx * TILE_SIZE, "y": ey})
        elif tname == "spawn":
            if self.spawn_mode_exit:
                room["exit_door"] = {"x": tx * TILE_SIZE, "y": (ty + 1) * TILE_SIZE - 28, "locked": False}
                self.set_status("PLACED MISSION EXTRACTION EXIT")
            else:
                room["spawns"] = [(tx * TILE_SIZE + 2, (ty + 1) * TILE_SIZE - 22)]
                self.set_status("MOVED ROOM PLAYER SPAWN")

    def update(self, dt, keys, mx, my):
        if self.status_timer > 0:
            self.status_timer -= dt
        room = self.cur_room
        pan = 220.0 * dt
        if keys[pygame.K_LEFT] or keys[pygame.K_a]:
            self.cam_x -= pan
        if keys[pygame.K_RIGHT] or keys[pygame.K_d]:
            self.cam_x += pan
        if keys[pygame.K_UP] or keys[pygame.K_w]:
            self.cam_y -= pan
        if keys[pygame.K_DOWN] or keys[pygame.K_s]:
            self.cam_y += pan
        self.cam_x = max(0.0, min(max(0.0, room["cols"] * TILE_SIZE - INTERNAL_W), self.cam_x))
        self.cam_y = max(-34.0, min(max(0.0, room["rows"] * TILE_SIZE - INTERNAL_H + 20), self.cam_y))

        # Continuous tile painting while holding mouse for walls/catwalks/vents/erasing
        btns = pygame.mouse.get_pressed()
        tname = self.TOOLS[self.tool_idx][0]
        if my > 34 and tname in ("wall", "catwalk", "vent", "spikes"):
            if btns[0]:
                self._place_at(mx, my, erase=False)
            elif btns[2]:
                self._place_at(mx, my, erase=True)

    def get_playable_copy(self):
        return copy.deepcopy(self.level)

    def draw(self, surf, mx, my):
        room = self.cur_room
        cx = int(self.cam_x)
        cy = int(self.cam_y)
        surf.fill((14, 18, 28))

        # Grid lines
        for tx in range(room["cols"] + 1):
            gx = tx * TILE_SIZE - cx
            if 0 <= gx <= INTERNAL_W:
                pygame.draw.line(surf, (24, 30, 46), (gx, max(34, -cy)), (gx, room["rows"] * TILE_SIZE - cy))
        for ty in range(room["rows"] + 1):
            gy = ty * TILE_SIZE - cy
            if 34 <= gy <= INTERNAL_H:
                pygame.draw.line(surf, (24, 30, 46), (max(0, -cx), gy), (room["cols"] * TILE_SIZE - cx, gy))

        # Tiles
        for ty in range(room["rows"]):
            for tx in range(room["cols"]):
                t = room["grid"][ty][tx]
                if t in self.assets.tiles:
                    surf.blit(self.assets.tiles[t], (tx * TILE_SIZE - cx, ty * TILE_SIZE - cy))

        # Doors, Lasers, Pickups, Enemies, Spawns
        for d in room["doors"]:
            dx, dy = int(d["x"] - cx), int(d["y"] - cy)
            col = tuple(d.get("color", (0, 225, 255)))
            pygame.draw.rect(surf, (30, 40, 62), (dx, dy, 20, 28))
            pygame.draw.rect(surf, col, (dx, dy, 20, 28), 2)
            self.assets.draw_text(surf, d.get("label", "DOOR"), dx + 10, dy - 6, col, center=True)

        if room.get("exit_door"):
            ed = room["exit_door"]
            pygame.draw.rect(surf, (75, 255, 145), (int(ed["x"] - cx), int(ed["y"] - cy), 22, 28), 2)
            self.assets.draw_text(surf, "EXIT", int(ed["x"] - cx + 11), int(ed["y"] - cy + 14), (75, 255, 145), center=True)

        for l in room["lasers"]:
            pygame.draw.line(surf, (255, 45, 75), (int(l["x1"] - cx), int(l["y1"] - cy)), (int(l["x2"] - cx), int(l["y2"] - cy)), 2)

        for pk in room["pickups"]:
            spr = self.assets.pickups.get(pk["kind"], self.assets.pickups["weapon"])
            surf.blit(spr, (int(pk["x"] - cx), int(pk["y"] - cy)))
            if pk.get("sub"):
                self.assets.draw_text(surf, pk["sub"][:5].upper(), int(pk["x"] - cx + 7), int(pk["y"] - cy - 5), PALETTE["ui_gold"], center=True)

        for e in room["enemies"]:
            pack = self.assets.enemy_sprites.get(e["kind"], self.assets.enemy_sprites["guard"])
            spr = pack["r"][0] if isinstance(pack, dict) else pack[0]
            surf.blit(spr, (int(e["x"] - cx), int(e["y"] - cy)))

        for sx, sy in room["spawns"]:
            pygame.draw.rect(surf, PALETTE["ui_green"], (int(sx - cx), int(sy - cy), 11, 21), 1)
            self.assets.draw_text(surf, "SPW", int(sx - cx + 5), int(sy - cy - 5), PALETTE["ui_green"], center=True)

        # Hover cursor tile highlight
        if my > 34:
            htx = int((mx + cx) // TILE_SIZE)
            hty = int((my + cy) // TILE_SIZE)
            pygame.draw.rect(surf, PALETTE["ui_accent"], (htx * TILE_SIZE - cx, hty * TILE_SIZE - cy, TILE_SIZE, TILE_SIZE), 1)

        # Top 2-Row Editor Toolbar
        pygame.draw.rect(surf, (11, 14, 24), (0, 0, INTERNAL_W, 34))
        pygame.draw.line(surf, PALETTE["ui_border"], (0, 34), (INTERNAL_W, 34))
        self.buttons.clear()

        # Row 1: Tool Palette
        bx = 3
        for idx, (_, label) in enumerate(self.TOOLS):
            short_lbl = label.split(":")[1][:5]
            bw = 36
            r = pygame.Rect(bx, 2, bw, 14)
            sel = (idx == self.tool_idx)
            pygame.draw.rect(surf, (0, 95, 130) if sel else (24, 30, 46), r, border_radius=2)
            pygame.draw.rect(surf, PALETTE["ui_accent"] if sel else (60, 74, 102), r, 1, border_radius=2)
            self.assets.draw_text(surf, short_lbl, r.centerx, r.centery, PALETTE["white"], center=True)
            self.buttons.append((r, f"tool_{idx}"))
            bx += bw + 2

        # Sub-item cycle button
        r_sub = pygame.Rect(386, 2, 90, 14)
        pygame.draw.rect(surf, (38, 30, 58), r_sub, border_radius=2)
        pygame.draw.rect(surf, PALETTE["ui_purple"], r_sub, 1, border_radius=2)
        self.assets.draw_text(surf, "[E] SUB-TYPE", r_sub.centerx, r_sub.centery, PALETTE["ui_gold"], center=True)
        self.buttons.append((r_sub, "sub_next"))

        # Row 2: Room Tabs + TEST / SAVE / CLEAR / MENU
        bx = 3
        for r_i in range(len(self.level["rooms"])):
            r = pygame.Rect(bx, 18, 36, 14)
            sel = (r_i == self.room_idx)
            pygame.draw.rect(surf, (32, 78, 56) if sel else (24, 30, 46), r, border_radius=2)
            pygame.draw.rect(surf, PALETTE["ui_green"] if sel else (60, 74, 102), r, 1, border_radius=2)
            self.assets.draw_text(surf, f"RM {r_i + 1}", r.centerx, r.centery, PALETTE["white"], center=True)
            self.buttons.append((r, f"room_{r_i}"))
            bx += 38

        r_add = pygame.Rect(bx, 18, 34, 14)
        pygame.draw.rect(surf, (28, 44, 62), r_add, border_radius=2)
        pygame.draw.rect(surf, PALETTE["ui_accent"], r_add, 1, border_radius=2)
        self.assets.draw_text(surf, "+RM", r_add.centerx, r_add.centery, PALETTE["ui_accent"], center=True)
        self.buttons.append((r_add, "add_room"))

        actions = [
            (f"BG:{room.get('theme','jungle')[:4].upper()}", "theme", (38, 62, 46), PALETTE["ui_gold"], 212, 54),
            ("TEST", "test", (30, 95, 58), PALETTE["ui_green"], 270, 48),
            ("SAVE", "save", (32, 68, 108), PALETTE["ui_accent"], 322, 46),
            ("RESET", "clear", (78, 38, 46), PALETTE["ui_red"], 372, 48),
            ("MENU", "menu", (42, 48, 68), PALETTE["white"], 424, 52),
        ]
        for lbl, act, bg, fg, ax, aw in actions:
            r = pygame.Rect(ax, 18, aw, 14)
            pygame.draw.rect(surf, bg, r, border_radius=2)
            pygame.draw.rect(surf, fg, r, 1, border_radius=2)
            self.assets.draw_text(surf, lbl, r.centerx, r.centery, fg, center=True)
            self.buttons.append((r, act))

        # Bottom Status Bar
        pygame.draw.rect(surf, (10, 12, 20), (0, INTERNAL_H - 13, INTERNAL_W, 13))
        self.assets.draw_text(surf, self.status_msg, 6, INTERNAL_H - 11, PALETTE["ui_gold"])
