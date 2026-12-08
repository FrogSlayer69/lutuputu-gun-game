"""5 Multi-room Singleplayer Missions (MI3 x Contra), 3 Multi-room Multiplayer Arenas, & Custom Level IO."""
import copy
import json
import os
from src.config import TILE_SIZE, IS_WEB


class RoomBuilder:
    """Ergonomic grid & entity builder for crisp multi-room spy facilities."""

    def __init__(self, room_id, name, cols=42, rows=19, theme="facility", border_tile=1):
        self.id = room_id
        self.name = name
        self.cols = cols
        self.rows = rows
        self.theme = theme
        self.grid = [[0 for _ in range(cols)] for _ in range(rows)]
        self.doors = []
        self.lasers = []
        self.terminals = []
        self.barrels = []
        self.spawns = []
        self.pickups = []
        self.enemies = []
        self.exit_door = None

        # Enclose perimeter
        for x in range(cols):
            if theme != "rooftop":
                self.grid[0][x] = border_tile
            self.grid[rows - 1][x] = border_tile
            self.grid[rows - 2][x] = border_tile
        for y in range(rows):
            self.grid[y][0] = border_tile
            self.grid[y][cols - 1] = border_tile

    def fill(self, x0, y0, w, h, tile=1):
        for y in range(max(0, y0), min(self.rows, y0 + h)):
            for x in range(max(0, x0), min(self.cols, x0 + w)):
                self.grid[y][x] = tile
        return self

    def catwalk(self, x0, y, w):
        return self.fill(x0, y, w, 1, tile=2)

    def vent_wall(self, x0, top_y, floor_y, w=4):
        """Creates a solid divider wall with a 1-tile-high crawl air-duct along floor_y - 1!"""
        self.fill(x0, top_y, w, max(1, (floor_y - 1) - top_y), tile=3)
        for x in range(x0, min(self.cols - 1, x0 + w)):
            self.grid[floor_y - 1][x] = 0
        return self

    def spikes(self, x0, floor_y, w):
        return self.fill(x0, floor_y - 1, w, 1, tile=4)

    def spawn(self, tx, floor_y):
        self.spawns.append((tx * TILE_SIZE + 2, floor_y * TILE_SIZE - 22))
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
        self.exit_door = {
            "x": tx * TILE_SIZE,
            "y": floor_y * TILE_SIZE - 28,
            "locked": locked,
        }
        return self

    def waist_laser(self, tx1, tx2, floor_y, blink=0.0):
        """Horizontal MI3 chest-level security laser: standing hits it, CRAWLING slips under!"""
        y = floor_y * TILE_SIZE - 15
        self.lasers.append({
            "x1": tx1 * TILE_SIZE,
            "y1": y,
            "x2": tx2 * TILE_SIZE,
            "y2": y,
            "active": True,
            "blink_period": blink,
        })
        return self

    def vert_laser(self, tx, ty1, ty2, blink=1.4):
        x = tx * TILE_SIZE + 8
        self.lasers.append({
            "x1": x,
            "y1": ty1 * TILE_SIZE,
            "x2": x,
            "y2": ty2 * TILE_SIZE,
            "active": True,
            "blink_period": blink,
        })
        return self

    def terminal(self, tx, floor_y):
        self.terminals.append({"x": tx * TILE_SIZE, "y": floor_y * TILE_SIZE - 20, "hacked": False})
        return self

    def barrel(self, tx, floor_y):
        self.barrels.append({"x": tx * TILE_SIZE + 1, "y": floor_y * TILE_SIZE - 16})
        return self

    def pickup(self, kind, tx, floor_y, sub="", respawn=False):
        self.pickups.append({
            "kind": kind,
            "sub": sub,
            "x": tx * TILE_SIZE + 1,
            "y": floor_y * TILE_SIZE - 14,
            "respawn": respawn,
        })
        return self

    def enemy(self, kind, tx, floor_y):
        if kind == "turret":
            y = floor_y * TILE_SIZE
        elif kind == "boss":
            y = floor_y * TILE_SIZE - 36
        elif kind == "drone":
            y = floor_y * TILE_SIZE - 34
        else:
            y = floor_y * TILE_SIZE - 21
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
            "exit_door": self.exit_door,
        }


def build_singleplayer_campaigns():
    """Build 5 handcrafted multi-room Mission Impossible 3 x Contra singleplayer levels."""
    levels = []

    # =========================================================================
    # MISSION 1: BERLIN WAREHOUSE (Infiltration, Crawl Vents, Lasers, Flamethrower)
    # =========================================================================
    m1_r0 = (
        RoomBuilder(0, "LOADING DOCK", cols=46, rows=18, theme="facility")
        .spawn(3, 16)
        .catwalk(8, 12, 8)
        .catwalk(20, 10, 9)
        .vent_wall(17, 11, 16, w=3)  # Crawl through vent OR jump catwalks!
        .fill(31, 13, 4, 3, tile=1)
        .catwalk(36, 11, 7)
        .barrel(13, 16)
        .barrel(25, 16)
        .pickup("weapon", 10, 12, "shotgun")
        .pickup("power", 23, 10, "spread_bullet")
        .pickup("fuel", 38, 11)
        .enemy("guard", 14, 16)
        .enemy("guard", 24, 10)
        .enemy("shield_guard", 35, 16)
        .door("d0_to_1", 42, 16, 1, "d1_from_0", "LASER HALL", (0, 225, 255))
        .build()
    )
    m1_r1 = (
        RoomBuilder(1, "LASER SECURITY HALL", cols=44, rows=18, theme="vault")
        .spawn(3, 16)
        .door("d1_from_0", 2, 16, 0, "d0_to_1", "DOCK", (0, 225, 255))
        .waist_laser(8, 16, 16)  # Crawl right underneath!
        .waist_laser(22, 30, 16)
        .catwalk(12, 11, 10)
        .catwalk(26, 9, 10)
        .vent_wall(31, 10, 16, w=3)
        .terminal(29, 9)  # Hacks lasers & unlocks Armory/Command!
        .pickup("weapon", 15, 11, "flamethrower")
        .pickup("power", 27, 9, "ricochet")
        .pickup("keycard", 36, 16)
        .pickup("medkit", 20, 16)
        .enemy("guard", 18, 16)
        .enemy("turret", 21, 1)
        .enemy("shield_guard", 37, 16)
        .door("d1_to_2", 40, 16, 2, "d2_from_1", "COMMAND BAY", (255, 200, 55), locked=True)
        .build()
    )
    m1_r2 = (
        RoomBuilder(2, "COMMAND EXTRACTION", cols=40, rows=18, theme="facility")
        .spawn(3, 16)
        .door("d2_from_1", 2, 16, 1, "d1_to_2", "LASER HALL", (255, 200, 55))
        .catwalk(9, 12, 8)
        .catwalk(21, 10, 8)
        .barrel(16, 16)
        .barrel(27, 16)
        .pickup("weapon", 11, 12, "rpg")
        .pickup("shield_kit", 23, 10)
        .enemy("drone", 16, 12)
        .enemy("sniper", 24, 10)
        .enemy("rpg_heavy", 31, 16)
        .extraction(36, 16)
        .build()
    )
    levels.append({
        "id": "sp_1",
        "name": "1. BERLIN WAREHOUSE",
        "desc": "Crawl under MI3 lasers, hack security terminals & extract!",
        "start_room": 0,
        "rooms": [m1_r0, m1_r1, m1_r2],
    })

    # =========================================================================
    # MISSION 2: SHANGHAI SKYSCRAPER (Jetpack Verticality, Elevators & Drones)
    # =========================================================================
    m2_r0 = (
        RoomBuilder(0, "PENTHOUSE ATRIUM", cols=42, rows=22, theme="facility")
        .spawn(3, 20)
        .catwalk(6, 16, 9)
        .catwalk(20, 15, 10)
        .catwalk(10, 11, 10)
        .catwalk(25, 9, 12)
        .catwalk(5, 6, 12)
        .pickup("fuel", 9, 16)
        .pickup("weapon", 13, 11, "tesla")
        .pickup("power", 28, 9, "emp_blast")
        .enemy("guard", 12, 16)
        .enemy("sniper", 29, 9)
        .enemy("drone", 19, 11)
        .enemy("shield_guard", 24, 20)
        .door("d0_vault", 37, 20, 1, "d1_back", "SERVER CORE", (190, 95, 255))
        .door("d0_roof", 8, 6, 2, "d2_back", "HELIPAD ROOF", (80, 245, 145), locked=True)
        .build()
    )
    m2_r1 = (
        RoomBuilder(1, "VAULT SERVER CORE", cols=40, rows=18, theme="vault")
        .spawn(3, 16)
        .door("d1_back", 2, 16, 0, "d0_vault", "ATRIUM", (190, 95, 255))
        .vent_wall(11, 1, 16, w=4)
        .waist_laser(17, 27, 16)
        .vert_laser(28, 8, 16, blink=1.3)
        .catwalk(17, 10, 10)
        .terminal(21, 10)
        .pickup("keycard", 34, 16)
        .pickup("medkit", 19, 10)
        .pickup("power", 31, 16, "stealth_camo")
        .enemy("turret", 18, 1)
        .enemy("turret", 26, 1)
        .enemy("shield_guard", 32, 16)
        .build()
    )
    m2_r2 = (
        RoomBuilder(2, "SKYBRIDGE HELIPAD", cols=48, rows=19, theme="rooftop")
        .spawn(3, 17)
        .door("d2_back", 2, 17, 0, "d0_roof", "ATRIUM", (80, 245, 145))
        .spikes(14, 17, 6)
        .spikes(28, 17, 6)
        .catwalk(12, 13, 10)
        .catwalk(26, 11, 10)
        .pickup("fuel", 8, 17)
        .pickup("weapon", 16, 13, "railgun")
        .pickup("shield_kit", 29, 11)
        .enemy("drone", 17, 9)
        .enemy("drone", 29, 8)
        .enemy("sniper", 31, 11)
        .enemy("rpg_heavy", 40, 17)
        .extraction(44, 17)
        .build()
    )
    levels.append({
        "id": "sp_2",
        "name": "2. SHANGHAI SKYSCRAPER",
        "desc": "Jetpack across penthouse tiers, raid the vault keycard & reach the roof!",
        "start_room": 0,
        "rooms": [m2_r0, m2_r1, m2_r2],
    })

    # =========================================================================
    # MISSION 3: VATICAN CATACOMBS (Optical Camo, Heavy Shield Guards & Crypts)
    # =========================================================================
    m3_r0 = (
        RoomBuilder(0, "MARBLE COURTYARD", cols=44, rows=18, theme="bunker", border_tile=5)
        .spawn(3, 16)
        .fill(14, 13, 3, 3, tile=5)
        .fill(28, 12, 3, 4, tile=5)
        .catwalk(8, 11, 6)
        .catwalk(19, 10, 8)
        .pickup("power", 10, 11, "vampire")
        .pickup("weapon", 22, 10, "plasma")
        .barrel(18, 16)
        .enemy("shield_guard", 17, 16)
        .enemy("sniper", 23, 10)
        .enemy("shield_guard", 34, 16)
        .door("d0_crypt", 40, 16, 1, "d1_entry", "LASER CRYPT", (255, 90, 120))
        .build()
    )
    m3_r1 = (
        RoomBuilder(1, "UNDERGROUND CRYPT", cols=46, rows=19, theme="vault", border_tile=5)
        .spawn(3, 17)
        .door("d1_entry", 2, 17, 0, "d0_crypt", "COURTYARD", (255, 90, 120))
        .vent_wall(9, 8, 17, w=4)
        .waist_laser(15, 23, 17)
        .vent_wall(24, 9, 17, w=4)
        .waist_laser(29, 36, 17)
        .catwalk(14, 11, 10)
        .catwalk(29, 10, 10)
        .terminal(33, 10)
        .pickup("power", 17, 11, "chrono_slow")
        .pickup("weapon", 31, 10, "flamethrower")
        .pickup("medkit", 27, 17)
        .enemy("drone", 19, 8)
        .enemy("turret", 22, 1)
        .enemy("rpg_heavy", 38, 17)
        .door("d1_sanctum", 42, 17, 2, "d2_entry", "SANCTUM", (255, 210, 65), locked=True)
        .build()
    )
    m3_r2 = (
        RoomBuilder(2, "SYNDICATE SANCTUM", cols=42, rows=18, theme="bunker", border_tile=5)
        .spawn(3, 16)
        .door("d2_entry", 2, 16, 1, "d1_sanctum", "CRYPT", (255, 210, 65))
        .catwalk(10, 11, 8)
        .catwalk(23, 11, 8)
        .barrel(16, 16)
        .barrel(27, 16)
        .pickup("weapon", 12, 11, "minigun")
        .pickup("shield_kit", 25, 11)
        .enemy("shield_guard", 18, 16)
        .enemy("sniper", 26, 11)
        .enemy("rpg_heavy", 32, 16)
        .extraction(37, 16)
        .build()
    )
    levels.append({
        "id": "sp_3",
        "name": "3. VATICAN CATACOMBS",
        "desc": "Slip through ancient crawl ducts, unleash Chrono Bullet-Time & clear the Sanctum!",
        "start_room": 0,
        "rooms": [m3_r0, m3_r1, m3_r2],
    })

    # =========================================================================
    # MISSION 4: CHESAPEAKE BRIDGE ASSAULT (Pure Contra Run-and-Gun + Mech Boss)
    # =========================================================================
    m4_r0 = (
        RoomBuilder(0, "WEST BRIDGE SPAN", cols=50, rows=18, theme="rooftop")
        .spawn(3, 16)
        .catwalk(9, 12, 8)
        .catwalk(21, 10, 9)
        .catwalk(34, 12, 8)
        .spikes(18, 16, 3)
        .spikes(31, 16, 3)
        .barrel(14, 16)
        .barrel(26, 16)
        .barrel(39, 16)
        .pickup("weapon", 6, 16, "minigun")
        .pickup("power", 12, 12, "micro_missiles")
        .pickup("weapon", 24, 10, "rpg")
        .pickup("fuel", 36, 12)
        .enemy("guard", 13, 16)
        .enemy("drone", 20, 7)
        .enemy("rpg_heavy", 26, 10)
        .enemy("shield_guard", 38, 16)
        .enemy("drone", 36, 8)
        .door("d0_girder", 46, 16, 1, "d1_west", "UNDER-BRIDGE", (0, 235, 255))
        .build()
    )
    m4_r1 = (
        RoomBuilder(1, "UNDER-BRIDGE GIRDERS", cols=44, rows=20, theme="facility")
        .spawn(3, 14)
        .fill(1, 15, 8, 3, tile=1)
        .spikes(9, 18, 26)  # Giant pit — Jetpack & catwalk across!
        .fill(35, 15, 8, 3, tile=1)
        .door("d1_west", 3, 15, 0, "d0_girder", "WEST SPAN", (0, 235, 255))
        .catwalk(10, 13, 6)
        .catwalk(18, 10, 7)
        .catwalk(27, 12, 7)
        .pickup("fuel", 12, 13)
        .pickup("power", 21, 10, "double_jump")
        .pickup("medkit", 29, 12)
        .enemy("drone", 15, 8)
        .enemy("turret", 21, 1)
        .enemy("drone", 29, 7)
        .door("d1_east", 39, 15, 2, "d2_west", "EAST BLOCKADE", (255, 120, 45))
        .build()
    )
    m4_r2 = (
        RoomBuilder(2, "EAST BRIDGE BLOCKADE", cols=42, rows=18, theme="rooftop")
        .spawn(3, 16)
        .door("d2_west", 2, 16, 1, "d1_east", "GIRDERS", (255, 120, 45))
        .catwalk(9, 11, 8)
        .catwalk(24, 11, 8)
        .pickup("weapon", 11, 11, "railgun")
        .pickup("power", 26, 11, "overcharge")
        .pickup("medkit", 7, 16)
        .enemy("rpg_heavy", 20, 16)
        .enemy("boss", 31, 16)
        .extraction(37, 16)
        .build()
    )
    levels.append({
        "id": "sp_4",
        "name": "4. BRIDGE CONVOY ASSAULT",
        "desc": "Contra bridge chaos: Miniguns, RPGs, Homing Missiles & Guard Mech!",
        "start_room": 0,
        "rooms": [m4_r0, m4_r1, m4_r2],
    })

    # =========================================================================
    # MISSION 5: DAVIAN'S BIO-FORTRESS (4-Room Finale & Omega Goliath Boss)
    # =========================================================================
    m5_r0 = (
        RoomBuilder(0, "FORTRESS OUTER GATE", cols=44, rows=18, theme="bunker")
        .spawn(3, 16)
        .catwalk(10, 11, 9)
        .catwalk(24, 10, 10)
        .vent_wall(19, 11, 16, w=3)
        .barrel(16, 16)
        .pickup("weapon", 12, 11, "railgun")
        .pickup("power", 27, 10, "overcharge")
        .enemy("shield_guard", 15, 16)
        .enemy("sniper", 28, 10)
        .enemy("rpg_heavy", 35, 16)
        .door("d0_lab", 40, 16, 1, "d1_gate", "CRYO LASER LAB", (0, 235, 255))
        .build()
    )
    m5_r1 = (
        RoomBuilder(1, "CRYO LASER LAB", cols=46, rows=19, theme="vault")
        .spawn(3, 17)
        .door("d1_gate", 2, 17, 0, "d0_lab", "GATE", (0, 235, 255))
        .waist_laser(8, 17, 17)
        .vert_laser(19, 8, 17, blink=1.2)
        .waist_laser(22, 31, 17)
        .catwalk(11, 11, 8)
        .catwalk(24, 10, 9)
        .terminal(27, 10)
        .pickup("keycard", 36, 17)
        .pickup("weapon", 14, 11, "tesla")
        .pickup("power", 26, 10, "emp_blast")
        .enemy("turret", 15, 1)
        .enemy("turret", 28, 1)
        .enemy("drone", 22, 7)
        .enemy("shield_guard", 35, 17)
        .door("d1_armory", 41, 17, 2, "d2_lab", "ARMORY HUB", (255, 200, 60), locked=True)
        .build()
    )
    m5_r2 = (
        RoomBuilder(2, "OMEGA ARMORY HUB", cols=36, rows=18, theme="facility")
        .spawn(3, 16)
        .door("d2_lab", 2, 16, 1, "d1_armory", "CRYO LAB", (255, 200, 60))
        .catwalk(9, 11, 18)
        .pickup("medkit", 10, 16)
        .pickup("shield_kit", 15, 16)
        .pickup("fuel", 20, 16)
        .pickup("weapon", 11, 11, "rpg")
        .pickup("weapon", 17, 11, "flamethrower")
        .pickup("weapon", 23, 11, "minigun")
        .pickup("power", 25, 16, "micro_missiles")
        .door("d2_boss", 31, 16, 3, "d3_armory", "OMEGA REACTOR", (255, 65, 85))
        .build()
    )
    m5_r3 = (
        RoomBuilder(3, "OMEGA REACTOR CORE", cols=46, rows=20, theme="vault")
        .spawn(4, 18)
        .door("d3_armory", 2, 18, 2, "d2_boss", "ARMORY", (255, 65, 85))
        .catwalk(8, 13, 9)
        .catwalk(29, 13, 9)
        .catwalk(18, 9, 10)
        .pickup("medkit", 11, 13, respawn=True)
        .pickup("fuel", 22, 9, respawn=True)
        .pickup("weapon", 33, 13, "railgun", respawn=True)
        .enemy("drone", 18, 6)
        .enemy("drone", 30, 6)
        .enemy("boss", 32, 18)
        .extraction(41, 18)
        .build()
    )
    levels.append({
        "id": "sp_5",
        "name": "5. DAVIAN'S BIO-FORTRESS",
        "desc": "Infiltrate 4 rooms, gear up in the Armory & destroy the Omega Goliath Mech!",
        "start_room": 0,
        "rooms": [m5_r0, m5_r1, m5_r2, m5_r3],
    })

    return levels


def build_multiplayer_maps():
    """Build 3 interconnected Multi-Room Mini-Militia x MI3 Multiplayer Arena Maps."""
    maps = []

    # =========================================================================
    # MP MAP 1: EMBASSY COMPOUND (4 Interconnected Rooms in a Tactical Loop!)
    # =========================================================================
    e_r0 = (
        RoomBuilder(0, "GRAND ATRIUM", cols=40, rows=20, theme="facility")
        .spawn(4, 18)
        .spawn(35, 18)
        .spawn(19, 9)
        .catwalk(7, 14, 9)
        .catwalk(24, 14, 9)
        .catwalk(14, 9, 12)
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
        .spawn(6, 16)
        .spawn(31, 16)
        .vent_wall(17, 10, 16, w=4)  # Crawl ambush tunnel!
        .waist_laser(8, 15, 16, blink=1.8)
        .waist_laser(23, 30, 16, blink=1.8)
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
        .spawn(5, 17)
        .spawn(36, 17)
        .catwalk(8, 12, 9)
        .catwalk(25, 12, 9)
        .catwalk(16, 7, 10)
        .spikes(18, 17, 6)
        .pickup("weapon", 20, 7, "rpg", respawn=True)
        .pickup("fuel", 11, 12, respawn=True)
        .pickup("power", 29, 12, "micro_missiles", respawn=True)
        .pickup("medkit", 6, 17, respawn=True)
        .door("r_from_a", 3, 17, 0, "a_to_roof", "ATRIUM", (85, 250, 145))
        .door("r_to_armory", 37, 17, 3, "m_from_r", "ARMORY", (255, 95, 125))
        .build()
    )
    e_r3 = (
        RoomBuilder(3, "ARMORY WING", cols=38, rows=18, theme="bunker")
        .spawn(5, 16)
        .spawn(32, 16)
        .catwalk(8, 11, 9)
        .catwalk(21, 11, 9)
        .barrel(18, 16)
        .pickup("weapon", 11, 11, "flamethrower", respawn=True)
        .pickup("weapon", 25, 11, "minigun", respawn=True)
        .pickup("power", 18, 16, "overcharge", respawn=True)
        .pickup("medkit", 19, 11, respawn=True)
        .door("m_from_a", 2, 16, 0, "a_to_armory", "ATRIUM", (255, 195, 55))
        .door("m_from_v", 34, 16, 1, "v_to_armory", "BASEMENT", (195, 100, 255))
        .door("m_from_r", 24, 11, 2, "r_to_armory", "ROOFTOP", (255, 95, 125))
        .build()
    )
    maps.append({
        "id": "mp_1",
        "name": "EMBASSY COMPOUND (4 ROOMS)",
        "desc": "4 interconnected halls with crawl vents, rooftop RPG & basement Railgun!",
        "start_room": 0,
        "rooms": [e_r0, e_r1, e_r2, e_r3],
    })

    # =========================================================================
    # MP MAP 2: SKYSCRAPER PENTHOUSE (Jetpack Dogfights & Vent Flanks)
    # =========================================================================
    s_r0 = (
        RoomBuilder(0, "SKY LOBBY", cols=42, rows=22, theme="facility")
        .spawn(5, 20)
        .spawn(36, 20)
        .catwalk(6, 15, 10)
        .catwalk(26, 15, 10)
        .catwalk(15, 11, 12)
        .catwalk(8, 6, 10)
        .catwalk(24, 6, 10)
        .pickup("fuel", 20, 20, respawn=True)
        .pickup("weapon", 20, 11, "tesla", respawn=True)
        .pickup("power", 12, 6, "emp_blast", respawn=True)
        .pickup("shield_kit", 28, 6, respawn=True)
        .door("s0_to_1", 2, 20, 1, "s1_from_0", "VENT CORE", (0, 225, 255))
        .door("s0_to_2", 28, 15, 2, "s2_from_0", "HELIPAD", (255, 185, 45))
        .build()
    )
    s_r1 = (
        RoomBuilder(1, "VENTILATION CORE", cols=38, rows=18, theme="vault")
        .spawn(6, 16)
        .spawn(31, 16)
        .vent_wall(12, 8, 16, w=4)
        .vent_wall(22, 8, 16, w=4)
        .catwalk(9, 10, 20)
        .pickup("weapon", 18, 16, "flamethrower", respawn=True)
        .pickup("power", 18, 10, "ricochet", respawn=True)
        .pickup("medkit", 6, 16, respawn=True)
        .door("s1_from_0", 2, 16, 0, "s0_to_1", "SKY LOBBY", (0, 225, 255))
        .door("s1_to_2", 34, 16, 2, "s2_from_1", "HELIPAD", (190, 100, 255))
        .build()
    )
    s_r2 = (
        RoomBuilder(2, "HELIPAD DECK", cols=44, rows=19, theme="rooftop")
        .spawn(6, 17)
        .spawn(38, 17)
        .catwalk(10, 12, 9)
        .catwalk(25, 12, 9)
        .catwalk(17, 7, 10)
        .barrel(21, 17)
        .pickup("weapon", 21, 7, "rpg", respawn=True)
        .pickup("weapon", 14, 12, "plasma", respawn=True)
        .pickup("power", 28, 12, "chrono_slow", respawn=True)
        .pickup("fuel", 22, 17, respawn=True)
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
    # MP MAP 3: SYNDICATE BUNKER (Close-Quarters Riot Shields, Ricochets & Traps)
    # =========================================================================
    b_r0 = (
        RoomBuilder(0, "COMMAND HALL", cols=40, rows=18, theme="bunker", border_tile=5)
        .spawn(5, 16)
        .spawn(34, 16)
        .catwalk(8, 11, 9)
        .catwalk(23, 11, 9)
        .barrel(19, 16)
        .pickup("weapon", 12, 11, "shotgun", respawn=True)
        .pickup("weapon", 27, 11, "minigun", respawn=True)
        .pickup("power", 19, 16, "vampire", respawn=True)
        .pickup("shield_kit", 20, 11, respawn=True)
        .door("b0_to_1", 2, 16, 1, "b1_from_0", "REACTOR PIT", (255, 85, 105))
        .door("b0_to_2", 36, 16, 2, "b2_from_0", "MUNITIONS BAY", (75, 245, 160))
        .build()
    )
    b_r1 = (
        RoomBuilder(1, "REACTOR PIT", cols=40, rows=19, theme="vault", border_tile=5)
        .spawn(5, 17)
        .spawn(34, 17)
        .spikes(16, 17, 8)
        .catwalk(10, 12, 8)
        .catwalk(22, 12, 8)
        .catwalk(15, 7, 10)
        .pickup("weapon", 19, 7, "railgun", respawn=True)
        .pickup("fuel", 13, 12, respawn=True)
        .pickup("power", 25, 12, "double_jump", respawn=True)
        .door("b1_from_0", 2, 17, 0, "b0_to_1", "COMMAND HALL", (255, 85, 105))
        .door("b1_to_2", 36, 17, 2, "b2_from_1", "MUNITIONS BAY", (0, 225, 255))
        .build()
    )
    b_r2 = (
        RoomBuilder(2, "MUNITIONS BAY", cols=38, rows=18, theme="bunker", border_tile=5)
        .spawn(5, 16)
        .spawn(32, 16)
        .vent_wall(17, 9, 16, w=4)
        .catwalk(9, 10, 20)
        .barrel(11, 16)
        .barrel(26, 16)
        .pickup("weapon", 18, 10, "rpg", respawn=True)
        .pickup("weapon", 10, 10, "flamethrower", respawn=True)
        .pickup("medkit", 27, 10, respawn=True)
        .pickup("power", 19, 16, "phase_dash", respawn=True)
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


def make_blank_editor_level(name="CUSTOM FACILITY"):
    """Create a ready-to-edit 2-room interconnected facility template for the Level Editor."""
    r0 = (
        RoomBuilder(0, "HALL ALPHA", cols=34, rows=17, theme="facility")
        .spawn(3, 15)
        .catwalk(9, 11, 8)
        .pickup("weapon", 12, 11, "rpg", respawn=True)
        .door("d0", 29, 15, 1, "d1", "TO HALL BETA", (0, 225, 255))
        .build()
    )
    r1 = (
        RoomBuilder(1, "HALL BETA", cols=34, rows=17, theme="vault")
        .spawn(5, 15)
        .door("d1", 2, 15, 0, "d0", "TO HALL ALPHA", (0, 225, 255))
        .catwalk(12, 11, 8)
        .pickup("power", 15, 11, "spread_bullet", respawn=True)
        .enemy("guard", 22, 15)
        .extraction(29, 15)
        .build()
    )
    return {
        "id": "custom_1",
        "name": name,
        "desc": "User-created multi-room tactical level",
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
