"""7 Multi-Room Singleplayer Missions & 5 Votable Multi-Room Multiplayer Arenas:
Featuring vibrant CC0 Jungle Outposts, Tropical Sea Piers, Mini-People Villages, & MI3 Spy Facilities!
"""
import copy
import json
import os
from src.config import TILE_SIZE, IS_WEB


class RoomBuilder:
    """Ergonomic multi-theme room builder supporting Jungle (grass/wood), Sea (sand/waves/piers), & Spy Facilities."""

    THEME_DEFAULTS = {
        "jungle": (6, 7, 9, 10, True),    # top_floor=6(grass), sub=7(earth), catwalk=9(wood), hazard=10(water), open_sky=True
        "sea": (8, 8, 9, 10, True),       # top_floor=8(sand), sub=8(sand), catwalk=9(pier), hazard=10(sea_wave), open_sky=True
        "rooftop": (1, 1, 2, 4, True),
        "facility": (1, 1, 2, 4, False),
        "vault": (1, 1, 2, 4, False),
        "bunker": (5, 5, 2, 4, False),
    }

    def __init__(self, room_id, name, cols=42, rows=19, theme="facility", border_tile=None):
        self.id = room_id
        self.name = name
        self.cols = cols
        self.rows = rows
        self.theme = theme
        top_t, sub_t, cw_t, haz_t, open_sky = self.THEME_DEFAULTS.get(theme, (1, 1, 2, 4, False))
        if border_tile is not None:
            top_t = sub_t = border_tile
        self.top_tile = top_t
        self.sub_tile = sub_t
        self.cw_tile = cw_t
        self.haz_tile = haz_t

        self.grid = [[0 for _ in range(cols)] for _ in range(rows)]
        self.doors = []
        self.lasers = []
        self.terminals = []
        self.barrels = []
        self.spawns = []
        self.pickups = []
        self.enemies = []
        self.props = []
        self.npcs = []
        self.exit_door = None

        for x in range(cols):
            if not open_sky:
                self.grid[0][x] = sub_t
            self.grid[rows - 2][x] = top_t
            self.grid[rows - 1][x] = sub_t
        for y in range(rows):
            self.grid[y][0] = sub_t
            self.grid[y][cols - 1] = sub_t

    def fill(self, x0, y0, w, h, tile=None):
        t = self.top_tile if tile is None else tile
        for y in range(max(0, y0), min(self.rows, y0 + h)):
            for x in range(max(0, x0), min(self.cols, x0 + w)):
                self.grid[y][x] = t
        return self

    def catwalk(self, x0, y, w, tile=None):
        return self.fill(x0, y, w, 1, tile=(self.cw_tile if tile is None else tile))

    def vent_wall(self, x0, top_y, floor_y, w=4):
        self.fill(x0, top_y, w, max(1, (floor_y - 1) - top_y), tile=3)
        for x in range(x0, min(self.cols - 1, x0 + w)):
            self.grid[floor_y - 1][x] = 0
        return self

    def spikes(self, x0, floor_y, w, tile=None):
        return self.fill(x0, floor_y - 1, w, 1, tile=(self.haz_tile if tile is None else tile))

    def sea_gap(self, x0, floor_y, w):
        """Carve an open sparkling ocean water channel across the beach/pier!"""
        for x in range(max(1, x0), min(self.cols - 1, x0 + w)):
            self.grid[floor_y][x] = 10
        return self

    def prop(self, kind, tx, floor_y):
        self.props.append({"kind": kind, "x": tx * TILE_SIZE, "y": floor_y * TILE_SIZE - 16})
        return self

    def npc(self, role, tx, floor_y, patrol_tiles=3):
        px = tx * TILE_SIZE
        self.npcs.append({
            "role": role,
            "x": px,
            "y": floor_y * TILE_SIZE,
            "min_x": max(24, px - patrol_tiles * TILE_SIZE),
            "max_x": min((self.cols - 2) * TILE_SIZE, px + patrol_tiles * TILE_SIZE),
        })
        return self

    def spawn(self, tx, floor_y):
        self.spawns.append((tx * TILE_SIZE + 2, floor_y * TILE_SIZE - 21))
        return self

    def door(self, door_id, tx, floor_y, target_room, target_door, label, color=(0, 225, 255), locked=False):
        self.doors.append({
            "id": door_id,
            "x": tx * TILE_SIZE,
            "y": floor_y * TILE_SIZE - 28,
            "target_room": target_room,
            "target_door": target_door,
            "label": label,
            "color": list(color),
            "locked": locked,
        })
        return self

    def extraction(self, tx, floor_y, locked=False):
        self.exit_door = {"x": tx * TILE_SIZE, "y": floor_y * TILE_SIZE - 28, "locked": locked}
        return self

    def waist_laser(self, tx1, tx2, floor_y, blink=0.0):
        y = floor_y * TILE_SIZE - 15
        self.lasers.append({"x1": tx1 * TILE_SIZE, "y1": y, "x2": tx2 * TILE_SIZE, "y2": y, "active": True, "blink_period": blink})
        return self

    def vert_laser(self, tx, ty1, ty2, blink=1.4):
        x = tx * TILE_SIZE + 8
        self.lasers.append({"x1": x, "y1": ty1 * TILE_SIZE, "x2": x, "y2": ty2 * TILE_SIZE, "active": True, "blink_period": blink})
        return self

    def terminal(self, tx, floor_y):
        self.terminals.append({"x": tx * TILE_SIZE, "y": floor_y * TILE_SIZE - 20, "hacked": False})
        return self

    def barrel(self, tx, floor_y):
        self.barrels.append({"x": tx * TILE_SIZE + 1, "y": floor_y * TILE_SIZE - 16})
        return self

    def pickup(self, kind, tx, floor_y, sub="", respawn=False):
        self.pickups.append({"kind": kind, "sub": sub, "x": tx * TILE_SIZE + 1, "y": floor_y * TILE_SIZE - 14, "respawn": respawn})
        return self

    def enemy(self, kind, tx, floor_y):
        y = floor_y * TILE_SIZE if kind == "turret" else (floor_y * TILE_SIZE - (36 if kind == "boss" else (34 if kind == "drone" else 21)))
        self.enemies.append({"kind": kind, "x": tx * TILE_SIZE, "y": y})
        return self

    def build(self):
        if not self.spawns:
            self.spawn(3, self.rows - 2)
        return {
            "id": self.id,
            "name": self.name,
            "theme": self.theme,
            "cols": self.cols,
            "rows": self.rows,
            "grid": self.grid,
            "doors": self.doors,
            "lasers": self.lasers,
            "terminals": self.terminals,
            "barrels": self.barrels,
            "spawns": self.spawns,
            "pickups": self.pickups,
            "enemies": self.enemies,
            "props": self.props,
            "npcs": self.npcs,
            "exit_door": self.exit_door,
        }


def build_singleplayer_campaigns():
    """Build 7 handcrafted Multi-Room Singleplayer Missions (Jungle, Sea, & MI3 Spy Facilities!)."""
    levels = []

    # =========================================================================
    # MISSION 1: CONTRA JUNGLE OUTPOST (Lush Tropical Jungle, Rope Bridges & Mini-People!)
    # =========================================================================
    j_r0 = (
        RoomBuilder(0, "JUNGLE CANOPY TRAIL", cols=46, rows=18, theme="jungle")
        .spawn(3, 16)
        .catwalk(8, 12, 9)
        .catwalk(20, 10, 10)
        .catwalk(33, 12, 8)
        .sea_gap(17, 16, 3)
        .prop("tree_oak", 6, 16).prop("fern1", 11, 12).prop("bush_round", 23, 10).prop("mushroom", 35, 16)
        .npc("villager", 7, 16, 2).npc("jungle_scout", 24, 10, 3).npc("butterfly", 15, 12, 4)
        .pickup("weapon", 12, 12, "carbine")
        .pickup("power", 25, 10, "spread_bullet")
        .pickup("fuel", 36, 12)
        .enemy("guard", 15, 16)
        .enemy("guard", 27, 10)
        .door("j0_1", 42, 16, 1, "j1_0", "WATERFALL GROTTO", (80, 250, 145))
        .build()
    )
    j_r1 = (
        RoomBuilder(1, "WATERFALL RUINS", cols=44, rows=18, theme="jungle")
        .spawn(3, 16)
        .door("j1_0", 2, 16, 0, "j0_1", "CANOPY TRAIL", (80, 250, 145))
        .sea_gap(14, 16, 6)
        .catwalk(12, 12, 10)
        .catwalk(25, 10, 9)
        .prop("waterfall1", 16, 15).prop("waterfall2", 16, 16).prop("fern2", 27, 10).prop("pine_tree", 36, 16)
        .npc("villager", 15, 12, 2).npc("elder", 34, 16, 2)
        .pickup("weapon", 17, 12, "flamethrower")
        .pickup("medkit", 28, 10)
        .enemy("drone", 18, 8)
        .enemy("shield_guard", 31, 16)
        .door("j1_2", 40, 16, 2, "j2_1", "TEMPLE BRIDGE", (255, 205, 65))
        .build()
    )
    j_r2 = (
        RoomBuilder(2, "ANCIENT TEMPLE BRIDGE", cols=42, rows=18, theme="jungle")
        .spawn(3, 16)
        .door("j2_1", 2, 16, 1, "j1_2", "WATERFALL", (255, 205, 65))
        .catwalk(10, 11, 9)
        .catwalk(23, 11, 9)
        .barrel(17, 16)
        .prop("tree_oak", 8, 16).prop("fern1", 26, 11)
        .npc("jungle_scout", 13, 11, 2).npc("villager", 35, 16, 2)
        .pickup("weapon", 14, 11, "rpg")
        .pickup("shield_kit", 25, 11)
        .enemy("sniper", 27, 11)
        .enemy("rpg_heavy", 31, 16)
        .extraction(37, 16)
        .build()
    )
    levels.append({
        "id": "sp_jungle",
        "name": "1. CONTRA JUNGLE OUTPOST",
        "desc": "Lush tropical jungle, rope bridges, waterfalls & friendly village scouts!",
        "start_room": 0,
        "rooms": [j_r0, j_r1, j_r2],
    })

    # =========================================================================
    # MISSION 2: TROPICAL SEA NAVAL PIER (Sunny Ocean Waves, Beach Crabs & Sailors!)
    # =========================================================================
    sea_r0 = (
        RoomBuilder(0, "SUNNY CORAL BEACH PIER", cols=46, rows=18, theme="sea")
        .spawn(3, 16)
        .sea_gap(13, 16, 6)
        .sea_gap(27, 16, 6)
        .catwalk(11, 12, 10)
        .catwalk(25, 11, 10)
        .prop("wood_fence", 6, 16).prop("sign_right", 9, 16).prop("wood_fence", 36, 16)
        .npc("crab", 7, 16, 2).npc("sailor", 15, 12, 3).npc("crab", 38, 16, 2)
        .pickup("fuel", 8, 16)
        .pickup("weapon", 16, 12, "shotgun")
        .pickup("power", 29, 11, "double_jump")
        .enemy("guard", 21, 16)
        .enemy("drone", 29, 7)
        .door("s0_1", 42, 16, 1, "s1_0", "CARGO HOLD", (0, 225, 255))
        .build()
    )
    sea_r1 = (
        RoomBuilder(1, "SHIP CARGO HOLD", cols=42, rows=18, theme="facility")
        .spawn(3, 16)
        .door("s1_0", 2, 16, 0, "s0_1", "BEACH PIER", (0, 225, 255))
        .vent_wall(14, 9, 16, w=4)
        .waist_laser(20, 28, 16)
        .catwalk(18, 10, 12)
        .terminal(24, 10)
        .npc("scientist", 9, 16, 2).npc("sailor", 33, 16, 2)
        .pickup("weapon", 21, 10, "tesla")
        .pickup("medkit", 31, 16)
        .enemy("shield_guard", 29, 16)
        .door("s1_2", 38, 16, 2, "s2_1", "OCEAN DECK", (80, 245, 165))
        .build()
    )
    sea_r2 = (
        RoomBuilder(2, "OFFSHORE RADAR DECK", cols=44, rows=18, theme="sea")
        .spawn(3, 16)
        .door("s2_1", 2, 16, 1, "s1_2", "CARGO HOLD", (80, 245, 165))
        .sea_gap(16, 16, 8)
        .catwalk(13, 12, 14)
        .catwalk(29, 10, 8)
        .npc("sailor", 8, 16, 2).npc("villager", 32, 10, 2)
        .pickup("fuel", 10, 16)
        .pickup("weapon", 19, 12, "railgun")
        .enemy("drone", 20, 7)
        .enemy("rpg_heavy", 34, 16)
        .extraction(39, 16)
        .build()
    )
    levels.append({
        "id": "sp_sea",
        "name": "2. TROPICAL SEA NAVAL PIER",
        "desc": "Jetpack over sparkling ocean waves, rescue sailors & raid the offshore deck!",
        "start_room": 0,
        "rooms": [sea_r0, sea_r1, sea_r2],
    })

    # =========================================================================
    # MISSION 3: BERLIN WAREHOUSE (MI3 Crawl Vents, Lasers & Terminals)
    # =========================================================================
    m1_r0 = (
        RoomBuilder(0, "LOADING DOCK", cols=46, rows=18, theme="facility")
        .spawn(3, 16)
        .catwalk(8, 12, 8)
        .catwalk(20, 10, 9)
        .vent_wall(17, 11, 16, w=3)
        .fill(31, 13, 4, 3, tile=1)
        .catwalk(36, 11, 7)
        .barrel(13, 16).barrel(25, 16)
        .npc("scientist", 7, 16, 2)
        .pickup("weapon", 10, 12, "shotgun")
        .pickup("power", 23, 10, "spread_bullet")
        .pickup("fuel", 38, 11)
        .enemy("guard", 14, 16).enemy("guard", 24, 10).enemy("shield_guard", 35, 16)
        .door("d0_to_1", 42, 16, 1, "d1_from_0", "LASER HALL", (0, 225, 255))
        .build()
    )
    m1_r1 = (
        RoomBuilder(1, "LASER SECURITY HALL", cols=44, rows=18, theme="vault")
        .spawn(3, 16)
        .door("d1_from_0", 2, 16, 0, "d0_to_1", "DOCK", (0, 225, 255))
        .waist_laser(8, 16, 16)
        .waist_laser(22, 30, 16)
        .catwalk(12, 11, 10)
        .catwalk(26, 9, 10)
        .vent_wall(31, 10, 16, w=3)
        .terminal(29, 9)
        .npc("scientist", 15, 11, 2)
        .pickup("weapon", 14, 11, "flamethrower")
        .pickup("power", 27, 9, "ricochet")
        .pickup("keycard", 36, 16)
        .pickup("medkit", 20, 16)
        .enemy("guard", 18, 16).enemy("turret", 21, 1).enemy("shield_guard", 37, 16)
        .door("d1_to_2", 40, 16, 2, "d2_from_1", "COMMAND BAY", (255, 200, 55), locked=True)
        .build()
    )
    m1_r2 = (
        RoomBuilder(2, "COMMAND EXTRACTION", cols=40, rows=18, theme="facility")
        .spawn(3, 16)
        .door("d2_from_1", 2, 16, 1, "d1_to_2", "LASER HALL", (255, 200, 55))
        .catwalk(9, 12, 8).catwalk(21, 10, 8)
        .barrel(16, 16).barrel(27, 16)
        .pickup("weapon", 11, 12, "rpg").pickup("shield_kit", 23, 10)
        .enemy("drone", 16, 12).enemy("sniper", 24, 10).enemy("rpg_heavy", 31, 16)
        .extraction(36, 16)
        .build()
    )
    levels.append({
        "id": "sp_1",
        "name": "3. BERLIN SPY WAREHOUSE",
        "desc": "Crawl under MI3 lasers, hack security terminals & extract!",
        "start_room": 0,
        "rooms": [m1_r0, m1_r1, m1_r2],
    })

    # =========================================================================
    # MISSION 4: SHANGHAI SKYSCRAPER
    # =========================================================================
    m2_r0 = (
        RoomBuilder(0, "PENTHOUSE ATRIUM", cols=42, rows=22, theme="facility")
        .spawn(3, 20)
        .catwalk(6, 16, 9).catwalk(20, 15, 10).catwalk(10, 11, 10).catwalk(25, 9, 12).catwalk(5, 6, 12)
        .pickup("fuel", 9, 16).pickup("weapon", 13, 11, "tesla").pickup("power", 28, 9, "emp_blast")
        .enemy("guard", 12, 16).enemy("sniper", 29, 9).enemy("drone", 19, 11)
        .door("d0_vault", 37, 20, 1, "d1_back", "SERVER CORE", (190, 95, 255))
        .door("d0_roof", 8, 6, 2, "d2_back", "HELIPAD ROOF", (80, 245, 145), locked=True)
        .build()
    )
    m2_r1 = (
        RoomBuilder(1, "VAULT SERVER CORE", cols=40, rows=18, theme="vault")
        .spawn(3, 16)
        .door("d1_back", 2, 16, 0, "d0_vault", "ATRIUM", (190, 95, 255))
        .vent_wall(11, 1, 16, w=4)
        .waist_laser(17, 27, 16).vert_laser(28, 8, 16, blink=1.3)
        .catwalk(17, 10, 10).terminal(21, 10)
        .pickup("keycard", 34, 16).pickup("medkit", 19, 10).pickup("power", 31, 16, "stealth_camo")
        .enemy("turret", 18, 1).enemy("shield_guard", 32, 16)
        .build()
    )
    m2_r2 = (
        RoomBuilder(2, "SKYBRIDGE HELIPAD", cols=48, rows=19, theme="rooftop")
        .spawn(3, 17)
        .door("d2_back", 2, 17, 0, "d0_roof", "ATRIUM", (80, 245, 145))
        .spikes(14, 17, 6).spikes(28, 17, 6)
        .catwalk(12, 13, 10).catwalk(26, 11, 10)
        .pickup("fuel", 8, 17).pickup("weapon", 16, 13, "railgun").pickup("shield_kit", 29, 11)
        .enemy("drone", 17, 9).enemy("sniper", 31, 11).enemy("rpg_heavy", 40, 17)
        .extraction(44, 17)
        .build()
    )
    levels.append({
        "id": "sp_2",
        "name": "4. SHANGHAI SKYSCRAPER",
        "desc": "Jetpack across penthouse tiers, raid the vault keycard & reach the roof!",
        "start_room": 0,
        "rooms": [m2_r0, m2_r1, m2_r2],
    })

    # =========================================================================
    # MISSION 5: VATICAN CATACOMBS
    # =========================================================================
    m3_r0 = (
        RoomBuilder(0, "MARBLE COURTYARD", cols=44, rows=18, theme="bunker", border_tile=5)
        .spawn(3, 16)
        .fill(14, 13, 3, 3, tile=5).fill(28, 12, 3, 4, tile=5)
        .catwalk(8, 11, 6).catwalk(19, 10, 8)
        .pickup("power", 10, 11, "vampire").pickup("weapon", 22, 10, "plasma")
        .barrel(18, 16)
        .enemy("shield_guard", 17, 16).enemy("sniper", 23, 10)
        .door("d0_crypt", 40, 16, 1, "d1_entry", "LASER CRYPT", (255, 90, 120))
        .build()
    )
    m3_r1 = (
        RoomBuilder(1, "UNDERGROUND CRYPT", cols=46, rows=19, theme="vault", border_tile=5)
        .spawn(3, 17)
        .door("d1_entry", 2, 17, 0, "d0_crypt", "COURTYARD", (255, 90, 120))
        .vent_wall(9, 8, 17, w=4).waist_laser(15, 23, 17)
        .vent_wall(24, 9, 17, w=4).waist_laser(29, 36, 17)
        .catwalk(14, 11, 10).catwalk(29, 10, 10).terminal(33, 10)
        .pickup("power", 17, 11, "chrono_slow").pickup("weapon", 31, 10, "flamethrower").pickup("medkit", 27, 17)
        .enemy("drone", 19, 8).enemy("rpg_heavy", 38, 17)
        .door("d1_sanctum", 42, 17, 2, "d2_entry", "SANCTUM", (255, 210, 65), locked=True)
        .build()
    )
    m3_r2 = (
        RoomBuilder(2, "SYNDICATE SANCTUM", cols=42, rows=18, theme="bunker", border_tile=5)
        .spawn(3, 16)
        .door("d2_entry", 2, 16, 1, "d1_sanctum", "CRYPT", (255, 210, 65))
        .catwalk(10, 11, 8).catwalk(23, 11, 8)
        .barrel(16, 16).barrel(27, 16)
        .pickup("weapon", 12, 11, "minigun").pickup("shield_kit", 25, 11)
        .enemy("shield_guard", 18, 16).enemy("rpg_heavy", 32, 16)
        .extraction(37, 16)
        .build()
    )
    levels.append({
        "id": "sp_3",
        "name": "5. VATICAN CATACOMBS",
        "desc": "Slip through ancient crawl ducts, unleash Chrono Bullet-Time & clear the Sanctum!",
        "start_room": 0,
        "rooms": [m3_r0, m3_r1, m3_r2],
    })

    # =========================================================================
    # MISSION 6: BRIDGE CONVOY ASSAULT
    # =========================================================================
    m4_r0 = (
        RoomBuilder(0, "WEST BRIDGE SPAN", cols=50, rows=18, theme="sea")
        .spawn(3, 16)
        .catwalk(9, 12, 8).catwalk(21, 10, 9).catwalk(34, 12, 8)
        .sea_gap(18, 16, 3).sea_gap(31, 16, 3)
        .barrel(14, 16).barrel(26, 16).barrel(39, 16)
        .pickup("weapon", 6, 16, "minigun").pickup("power", 12, 12, "micro_missiles")
        .pickup("weapon", 24, 10, "rpg").pickup("fuel", 36, 12)
        .enemy("guard", 13, 16).enemy("drone", 20, 7).enemy("rpg_heavy", 26, 10)
        .door("d0_girder", 46, 16, 1, "d1_west", "UNDER-BRIDGE", (0, 235, 255))
        .build()
    )
    m4_r1 = (
        RoomBuilder(1, "UNDER-BRIDGE GIRDERS", cols=44, rows=20, theme="sea")
        .spawn(3, 14)
        .fill(1, 15, 8, 3, tile=1).sea_gap(9, 18, 26).fill(35, 15, 8, 3, tile=1)
        .door("d1_west", 3, 15, 0, "d0_girder", "WEST SPAN", (0, 235, 255))
        .catwalk(10, 13, 6).catwalk(18, 10, 7).catwalk(27, 12, 7)
        .pickup("fuel", 12, 13).pickup("power", 21, 10, "double_jump").pickup("medkit", 29, 12)
        .enemy("drone", 15, 8).enemy("drone", 29, 7)
        .door("d1_east", 39, 15, 2, "d2_west", "EAST BLOCKADE", (255, 120, 45))
        .build()
    )
    m4_r2 = (
        RoomBuilder(2, "EAST BRIDGE BLOCKADE", cols=42, rows=18, theme="sea")
        .spawn(3, 16)
        .door("d2_west", 2, 16, 1, "d1_east", "GIRDERS", (255, 120, 45))
        .catwalk(9, 11, 8).catwalk(24, 11, 8)
        .pickup("weapon", 11, 11, "railgun").pickup("power", 26, 11, "overcharge").pickup("medkit", 7, 16)
        .enemy("boss", 31, 16)
        .extraction(37, 16)
        .build()
    )
    levels.append({
        "id": "sp_4",
        "name": "6. SEA BRIDGE ASSAULT",
        "desc": "Coastal bridge chaos: Miniguns, RPGs, Homing Missiles & Guard Mech!",
        "start_room": 0,
        "rooms": [m4_r0, m4_r1, m4_r2],
    })

    # =========================================================================
    # MISSION 7: DAVIAN'S BIO-FORTRESS (4-Room Finale)
    # =========================================================================
    m5_r0 = (
        RoomBuilder(0, "FORTRESS OUTER GATE", cols=44, rows=18, theme="jungle")
        .spawn(3, 16)
        .catwalk(10, 11, 9).catwalk(24, 10, 10)
        .vent_wall(19, 11, 16, w=3)
        .pickup("weapon", 12, 11, "railgun").pickup("power", 27, 10, "overcharge")
        .enemy("shield_guard", 15, 16).enemy("rpg_heavy", 35, 16)
        .door("d0_lab", 40, 16, 1, "d1_gate", "CRYO LASER LAB", (0, 235, 255))
        .build()
    )
    m5_r1 = (
        RoomBuilder(1, "CRYO LASER LAB", cols=46, rows=19, theme="vault")
        .spawn(3, 17)
        .door("d1_gate", 2, 17, 0, "d0_lab", "GATE", (0, 235, 255))
        .waist_laser(8, 17, 17).vert_laser(19, 8, 17, blink=1.2).waist_laser(22, 31, 17)
        .catwalk(11, 11, 8).catwalk(24, 10, 9).terminal(27, 10)
        .pickup("keycard", 36, 17).pickup("weapon", 14, 11, "tesla").pickup("power", 26, 10, "emp_blast")
        .enemy("turret", 15, 1).enemy("shield_guard", 35, 17)
        .door("d1_armory", 41, 17, 2, "d2_lab", "ARMORY HUB", (255, 200, 60), locked=True)
        .build()
    )
    m5_r2 = (
        RoomBuilder(2, "OMEGA ARMORY HUB", cols=36, rows=18, theme="facility")
        .spawn(3, 16)
        .door("d2_lab", 2, 16, 1, "d1_armory", "CRYO LAB", (255, 200, 60))
        .catwalk(9, 11, 18)
        .pickup("medkit", 10, 16).pickup("shield_kit", 15, 16).pickup("fuel", 20, 16)
        .pickup("weapon", 11, 11, "rpg").pickup("weapon", 17, 11, "flamethrower").pickup("weapon", 23, 11, "minigun")
        .pickup("power", 25, 16, "micro_missiles")
        .door("d2_boss", 31, 16, 3, "d3_armory", "OMEGA REACTOR", (255, 65, 85))
        .build()
    )
    m5_r3 = (
        RoomBuilder(3, "OMEGA REACTOR CORE", cols=46, rows=20, theme="vault")
        .spawn(4, 18)
        .door("d3_armory", 2, 18, 2, "d2_boss", "ARMORY", (255, 65, 85))
        .catwalk(8, 13, 9).catwalk(29, 13, 9).catwalk(18, 9, 10)
        .pickup("medkit", 11, 13, respawn=True).pickup("fuel", 22, 9, respawn=True).pickup("weapon", 33, 13, "railgun", respawn=True)
        .enemy("drone", 18, 6).enemy("boss", 32, 18)
        .extraction(41, 18)
        .build()
    )
    levels.append({
        "id": "sp_5",
        "name": "7. DAVIAN'S BIO-FORTRESS",
        "desc": "Infiltrate 4 rooms, gear up in the Armory & destroy the Omega Goliath Mech!",
        "start_room": 0,
        "rooms": [m5_r0, m5_r1, m5_r2, m5_r3],
    })

    return levels


def build_multiplayer_maps():
    """Build 5 Votable Multi-Room Mini-Militia x MI3 Multiplayer Maps (Jungle, Sea, Embassy, Skyscraper, Bunker!)."""
    maps = []

    # =========================================================================
    # MP MAP 1: JUNGLE OUTPOST (Mini Militia Outpost x Contra Jungle — 3 Rooms!)
    # =========================================================================
    mj_r0 = (
        RoomBuilder(0, "JUNGLE CLEARING", cols=40, rows=20, theme="jungle")
        .spawn(5, 18).spawn(34, 18).spawn(12, 13).spawn(27, 13)
        .catwalk(7, 13, 9).catwalk(24, 13, 9).catwalk(14, 8, 12)
        .prop("tree_oak", 4, 18).prop("fern1", 10, 13).prop("bush_round", 19, 8).prop("pine_tree", 35, 18)
        .npc("villager", 19, 18, 3).npc("jungle_scout", 18, 8, 3).npc("butterfly", 11, 13, 4)
        .barrel(19, 18)
        .pickup("weapon", 10, 13, "carbine", respawn=True)
        .pickup("weapon", 28, 13, "flamethrower", respawn=True)
        .pickup("weapon", 19, 8, "rpg", respawn=True)
        .pickup("fuel", 15, 18, respawn=True).pickup("medkit", 24, 18, respawn=True)
        .door("mj0_1", 2, 18, 1, "mj1_0", "TEMPLE VAULT", (255, 205, 65))
        .door("mj0_2", 36, 18, 2, "mj2_0", "WATERFALL CLIFF", (80, 250, 145))
        .build()
    )
    mj_r1 = (
        RoomBuilder(1, "TEMPLE RUIN VAULT", cols=36, rows=18, theme="jungle")
        .spawn(6, 16).spawn(29, 16)
        .vent_wall(16, 10, 16, w=4)
        .catwalk(9, 10, 18)
        .npc("elder", 17, 10, 3)
        .pickup("weapon", 18, 10, "railgun", respawn=True)
        .pickup("power", 12, 10, "spread_bullet", respawn=True)
        .pickup("shield_kit", 24, 10, respawn=True)
        .door("mj1_0", 2, 16, 0, "mj0_1", "CLEARING", (255, 205, 65))
        .door("mj1_2", 32, 16, 2, "mj2_1", "WATERFALL", (0, 230, 255))
        .build()
    )
    mj_r2 = (
        RoomBuilder(2, "WATERFALL CLIFF", cols=38, rows=19, theme="jungle")
        .spawn(6, 17).spawn(31, 17)
        .sea_gap(16, 17, 6)
        .catwalk(8, 12, 9).catwalk(21, 12, 9).catwalk(14, 7, 10)
        .prop("waterfall1", 18, 16).prop("waterfall2", 18, 17).prop("fern2", 16, 7)
        .npc("jungle_scout", 18, 7, 2)
        .pickup("weapon", 18, 7, "minigun", respawn=True)
        .pickup("power", 25, 12, "micro_missiles", respawn=True)
        .pickup("fuel", 11, 12, respawn=True)
        .door("mj2_0", 2, 17, 0, "mj0_2", "CLEARING", (80, 250, 145))
        .door("mj2_1", 34, 17, 1, "mj1_2", "TEMPLE VAULT", (0, 230, 255))
        .build()
    )
    maps.append({
        "id": "mp_jungle",
        "name": "JUNGLE OUTPOST (3 ROOMS)",
        "desc": "Lush Mini-Militia x Contra tropical jungle, rope bridges & temple ruins!",
        "start_room": 0,
        "rooms": [mj_r0, mj_r1, mj_r2],
    })

    # =========================================================================
    # MP MAP 2: TROPICAL SEA PIER (Sunny Ocean Beach, Crabs, Sailors & Naval Deck!)
    # =========================================================================
    ms_r0 = (
        RoomBuilder(0, "TROPICAL BEACH PIER", cols=42, rows=20, theme="sea")
        .spawn(5, 18).spawn(36, 18).spawn(13, 13).spawn(28, 13)
        .sea_gap(17, 18, 8)
        .catwalk(8, 13, 10).catwalk(24, 13, 10).catwalk(15, 8, 12)
        .prop("wood_fence", 4, 18).prop("sign_right", 14, 18).prop("wood_fence", 37, 18)
        .npc("crab", 9, 18, 2).npc("sailor", 20, 8, 3).npc("crab", 32, 18, 2)
        .pickup("weapon", 12, 13, "shotgun", respawn=True)
        .pickup("weapon", 29, 13, "tesla", respawn=True)
        .pickup("weapon", 20, 8, "rpg", respawn=True)
        .pickup("fuel", 6, 18, respawn=True).pickup("medkit", 35, 18, respawn=True)
        .door("ms0_1", 2, 18, 1, "ms1_0", "SHIP ENGINE BAY", (0, 225, 255))
        .door("ms0_2", 38, 18, 2, "ms2_0", "LIGHTHOUSE DECK", (255, 195, 55))
        .build()
    )
    ms_r1 = (
        RoomBuilder(1, "SHIP ENGINE BAY", cols=36, rows=18, theme="vault")
        .spawn(6, 16).spawn(29, 16)
        .vent_wall(16, 9, 16, w=4)
        .catwalk(9, 10, 18)
        .npc("scientist", 18, 10, 3)
        .pickup("weapon", 18, 10, "flamethrower", respawn=True)
        .pickup("power", 12, 10, "ricochet", respawn=True)
        .pickup("shield_kit", 24, 10, respawn=True)
        .door("ms1_0", 2, 16, 0, "ms0_1", "BEACH PIER", (0, 225, 255))
        .door("ms1_2", 32, 16, 2, "ms2_1", "LIGHTHOUSE", (190, 105, 255))
        .build()
    )
    ms_r2 = (
        RoomBuilder(2, "LIGHTHOUSE SEA DECK", cols=40, rows=19, theme="sea")
        .spawn(6, 17).spawn(33, 17)
        .sea_gap(15, 17, 10)
        .catwalk(9, 12, 9).catwalk(22, 12, 9).catwalk(15, 7, 10)
        .npc("sailor", 19, 7, 2).npc("villager", 7, 17, 2)
        .pickup("weapon", 19, 7, "railgun", respawn=True)
        .pickup("power", 26, 12, "overcharge", respawn=True)
        .pickup("fuel", 12, 12, respawn=True)
        .door("ms2_0", 2, 17, 0, "ms0_2", "BEACH PIER", (255, 195, 55))
        .door("ms2_1", 36, 17, 1, "ms1_2", "ENGINE BAY", (190, 105, 255))
        .build()
    )
    maps.append({
        "id": "mp_sea",
        "name": "TROPICAL SEA PIER (3 ROOMS)",
        "desc": "Sunny turquoise ocean docks, beach crabs, sailors & jetpack wave gaps!",
        "start_room": 0,
        "rooms": [ms_r0, ms_r1, ms_r2],
    })

    # =========================================================================
    # MP MAP 3: EMBASSY COMPOUND (4 Interconnected Rooms)
    # =========================================================================
    e_r0 = (
        RoomBuilder(0, "GRAND ATRIUM", cols=40, rows=20, theme="facility")
        .spawn(5, 18).spawn(34, 18).spawn(11, 14).spawn(28, 14)
        .catwalk(7, 14, 9).catwalk(24, 14, 9).catwalk(14, 9, 12)
        .barrel(19, 18)
        .pickup("weapon", 10, 14, "carbine", respawn=True)
        .pickup("weapon", 27, 14, "shotgun", respawn=True)
        .pickup("power", 19, 9, "spread_bullet", respawn=True)
        .pickup("fuel", 19, 18, respawn=True)
        .door("a_to_vault", 2, 18, 1, "v_from_a", "LASER VAULT", (0, 225, 255))
        .door("a_to_roof", 18, 9, 2, "r_from_a", "ROOFTOP", (85, 250, 145))
        .door("a_to_armory", 36, 18, 3, "m_from_a", "ARMORY", (255, 195, 55))
        .build()
    )
    e_r1 = (
        RoomBuilder(1, "LASER BASEMENT", cols=38, rows=18, theme="vault")
        .spawn(6, 16).spawn(31, 16)
        .vent_wall(17, 10, 16, w=4)
        .waist_laser(8, 15, 16, blink=1.8).waist_laser(23, 30, 16, blink=1.8)
        .catwalk(11, 10, 16)
        .pickup("weapon", 18, 10, "railgun", respawn=True)
        .pickup("power", 13, 10, "stealth_camo", respawn=True)
        .pickup("shield_kit", 24, 10, respawn=True)
        .door("v_from_a", 2, 16, 0, "a_to_vault", "ATRIUM", (0, 225, 255))
        .door("v_to_armory", 34, 16, 3, "m_from_v", "ARMORY", (195, 100, 255))
        .build()
    )
    e_r2 = (
        RoomBuilder(2, "EMBASSY ROOFTOP", cols=42, rows=19, theme="rooftop")
        .spawn(5, 17).spawn(36, 17)
        .catwalk(8, 12, 9).catwalk(25, 12, 9).catwalk(16, 7, 10)
        .spikes(18, 17, 6)
        .pickup("weapon", 20, 7, "rpg", respawn=True).pickup("fuel", 11, 12, respawn=True)
        .pickup("power", 29, 12, "micro_missiles", respawn=True).pickup("medkit", 6, 17, respawn=True)
        .door("r_from_a", 3, 17, 0, "a_to_roof", "ATRIUM", (85, 250, 145))
        .door("r_to_armory", 37, 17, 3, "m_from_r", "ARMORY", (255, 95, 125))
        .build()
    )
    e_r3 = (
        RoomBuilder(3, "ARMORY WING", cols=38, rows=18, theme="bunker")
        .spawn(5, 16).spawn(32, 16)
        .catwalk(8, 11, 9).catwalk(21, 11, 9).barrel(18, 16)
        .pickup("weapon", 11, 11, "flamethrower", respawn=True).pickup("weapon", 25, 11, "minigun", respawn=True)
        .pickup("power", 18, 16, "overcharge", respawn=True).pickup("medkit", 19, 11, respawn=True)
        .door("m_from_a", 2, 16, 0, "a_to_armory", "ATRIUM", (255, 195, 55))
        .door("m_from_v", 34, 16, 1, "v_to_armory", "BASEMENT", (195, 100, 255))
        .door("m_from_r", 24, 11, 2, "r_to_armory", "ROOFTOP", (255, 95, 125))
        .build()
    )
    maps.append({
        "id": "mp_1",
        "name": "EMBASSY COMPOUND (4 ROOMS)",
        "desc": "4 interconnected MI3 spy halls with crawl vents, rooftop RPG & basement Railgun!",
        "start_room": 0,
        "rooms": [e_r0, e_r1, e_r2, e_r3],
    })

    # =========================================================================
    # MP MAP 4: SKYSCRAPER PENTHOUSE
    # =========================================================================
    s_r0 = (
        RoomBuilder(0, "SKY LOBBY", cols=42, rows=22, theme="facility")
        .spawn(5, 20).spawn(36, 20).spawn(11, 15).spawn(30, 15)
        .catwalk(6, 15, 10).catwalk(26, 15, 10).catwalk(15, 11, 12).catwalk(8, 6, 10).catwalk(24, 6, 10)
        .pickup("fuel", 20, 20, respawn=True).pickup("weapon", 20, 11, "tesla", respawn=True)
        .pickup("power", 12, 6, "emp_blast", respawn=True).pickup("shield_kit", 28, 6, respawn=True)
        .door("s0_to_1", 2, 20, 1, "s1_from_0", "VENT CORE", (0, 225, 255))
        .door("s0_to_2", 28, 15, 2, "s2_from_0", "HELIPAD", (255, 185, 45))
        .build()
    )
    s_r1 = (
        RoomBuilder(1, "VENTILATION CORE", cols=38, rows=18, theme="vault")
        .spawn(6, 16).spawn(31, 16)
        .vent_wall(12, 8, 16, w=4).vent_wall(22, 8, 16, w=4).catwalk(9, 10, 20)
        .pickup("weapon", 18, 16, "flamethrower", respawn=True).pickup("power", 18, 10, "ricochet", respawn=True).pickup("medkit", 6, 16, respawn=True)
        .door("s1_from_0", 2, 16, 0, "s0_to_1", "SKY LOBBY", (0, 225, 255))
        .door("s1_to_2", 34, 16, 2, "s2_from_1", "HELIPAD", (190, 100, 255))
        .build()
    )
    s_r2 = (
        RoomBuilder(2, "HELIPAD DECK", cols=44, rows=19, theme="rooftop")
        .spawn(6, 17).spawn(38, 17)
        .catwalk(10, 12, 9).catwalk(25, 12, 9).catwalk(17, 7, 10).barrel(21, 17)
        .pickup("weapon", 21, 7, "rpg", respawn=True).pickup("weapon", 14, 12, "plasma", respawn=True)
        .pickup("power", 28, 12, "chrono_slow", respawn=True).pickup("fuel", 22, 17, respawn=True)
        .door("s2_from_0", 3, 17, 0, "s0_to_2", "SKY LOBBY", (255, 185, 45))
        .door("s2_from_1", 39, 17, 1, "s1_to_2", "VENT CORE", (190, 100, 255))
        .build()
    )
    maps.append({
        "id": "mp_2",
        "name": "SKYSCRAPER HUB (3 ROOMS)",
        "desc": "Mini-Militia high-altitude jetpack arenas linked by crawl ducts!",
        "start_room": 0,
        "rooms": [s_r0, s_r1, s_r2],
    })

    # =========================================================================
    # MP MAP 5: SYNDICATE BUNKER
    # =========================================================================
    b_r0 = (
        RoomBuilder(0, "COMMAND HALL", cols=40, rows=18, theme="bunker", border_tile=5)
        .spawn(5, 16).spawn(34, 16).spawn(12, 11).spawn(27, 11)
        .catwalk(8, 11, 9).catwalk(23, 11, 9).barrel(19, 16)
        .pickup("weapon", 12, 11, "shotgun", respawn=True).pickup("weapon", 27, 11, "minigun", respawn=True)
        .pickup("power", 19, 16, "vampire", respawn=True).pickup("shield_kit", 20, 11, respawn=True)
        .door("b0_to_1", 2, 16, 1, "b1_from_0", "REACTOR PIT", (255, 85, 105))
        .door("b0_to_2", 36, 16, 2, "b2_from_0", "MUNITIONS BAY", (75, 245, 160))
        .build()
    )
    b_r1 = (
        RoomBuilder(1, "REACTOR PIT", cols=40, rows=19, theme="vault", border_tile=5)
        .spawn(5, 17).spawn(34, 17).spikes(16, 17, 8)
        .catwalk(10, 12, 8).catwalk(22, 12, 8).catwalk(15, 7, 10)
        .pickup("weapon", 19, 7, "railgun", respawn=True).pickup("fuel", 13, 12, respawn=True).pickup("power", 25, 12, "double_jump", respawn=True)
        .door("b1_from_0", 2, 17, 0, "b0_to_1", "COMMAND HALL", (255, 85, 105))
        .door("b1_to_2", 36, 17, 2, "b2_from_1", "MUNITIONS BAY", (0, 225, 255))
        .build()
    )
    b_r2 = (
        RoomBuilder(2, "MUNITIONS BAY", cols=38, rows=18, theme="bunker", border_tile=5)
        .spawn(5, 16).spawn(32, 16).vent_wall(17, 9, 16, w=4).catwalk(9, 10, 20)
        .barrel(11, 16).barrel(26, 16)
        .pickup("weapon", 18, 10, "rpg", respawn=True).pickup("weapon", 10, 10, "flamethrower", respawn=True)
        .pickup("medkit", 27, 10, respawn=True).pickup("power", 19, 16, "phase_dash", respawn=True)
        .door("b2_from_0", 2, 16, 0, "b0_to_2", "COMMAND HALL", (75, 245, 160))
        .door("b2_from_1", 34, 16, 1, "b1_to_2", "REACTOR PIT", (0, 225, 255))
        .build()
    )
    maps.append({
        "id": "mp_3",
        "name": "SYNDICATE BUNKER (3 ROOMS)",
        "desc": "Tight tactical hallways built for Riot Shields, Flamethrowers & RPG ambushes!",
        "start_room": 0,
        "rooms": [b_r0, b_r1, b_r2],
    })

    return maps


def make_blank_editor_level(name="CUSTOM JUNGLE OPS"):
    r0 = (
        RoomBuilder(0, "JUNGLE HALL A", cols=34, rows=17, theme="jungle")
        .spawn(3, 15)
        .catwalk(9, 11, 8)
        .pickup("weapon", 12, 11, "rpg", respawn=True)
        .door("d0", 29, 15, 1, "d1", "TO SEA PIER B", (0, 225, 255))
        .build()
    )
    r1 = (
        RoomBuilder(1, "SEA PIER B", cols=34, rows=17, theme="sea")
        .spawn(5, 15)
        .door("d1", 2, 15, 0, "d0", "TO JUNGLE A", (0, 225, 255))
        .catwalk(12, 11, 8)
        .pickup("power", 15, 11, "spread_bullet", respawn=True)
        .enemy("guard", 22, 15)
        .extraction(29, 15)
        .build()
    )
    return {
        "id": "custom_1",
        "name": name,
        "desc": "User-created multi-room Jungle & Sea tactical level",
        "start_room": 0,
        "rooms": [r0, r1],
    }


CUSTOM_LEVELS_PATH = os.path.join("data", "custom_levels.json")


def load_custom_levels():
    try:
        if IS_WEB:
            import platform
            raw = platform.window.localStorage.getItem("lutuputu_custom_levels_v1")
            if raw:
                return json.loads(raw)
        elif os.path.exists(CUSTOM_LEVELS_PATH):
            with open(CUSTOM_LEVELS_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return []


def save_custom_level(level_dict):
    levels = load_custom_levels()
    replaced = False
    for idx, lv in enumerate(levels):
        if lv.get("name") == level_dict.get("name"):
            levels[idx] = copy.deepcopy(level_dict)
            replaced = True
            break
    if not replaced:
        levels.append(copy.deepcopy(level_dict))
    raw = json.dumps(levels)
    try:
        if IS_WEB:
            import platform
            platform.window.localStorage.setItem("lutuputu_custom_levels_v1", raw)
        else:
            os.makedirs(os.path.dirname(CUSTOM_LEVELS_PATH), exist_ok=True)
            with open(CUSTOM_LEVELS_PATH, "w", encoding="utf-8") as f:
                f.write(raw)
    except Exception:
        pass


SINGLEPLAYER_LEVELS = build_singleplayer_campaigns()
MULTIPLAYER_MAPS = build_multiplayer_maps()
