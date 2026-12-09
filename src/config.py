"""Core configuration, 8 distinct playable characters, game modes, weapon & power specs, and persistent settings."""
import json
import os
import sys
import pygame

GAME_TITLE = "LUTUPUTU GUN GAME"
GAME_SUBTITLE = "CONTRA x MISSION IMPOSSIBLE III x MINI MILITIA"
CREDITS_TEXT = "Developed by Omio Kun & Shahriar Khadem"
VERSION = "3.0.0"

INTERNAL_W = 480
INTERNAL_H = 270
WINDOW_W = 960
WINDOW_H = 540
TILE_SIZE = 16
FPS = 60

IS_WEB = sys.platform == "emscripten"

# Health & Lives (Minecraft style: 20 half-hearts = 10 full hearts)
MAX_HALF_HEARTS = 20
DEFAULT_MP_LIVES = 5
DEFAULT_SP_LIVES = 5

# Police Shield & Jetpack
SHIELD_MAX_DURABILITY = 120.0
JETPACK_MAX_FUEL = 100.0

# Color Palette (DaFluffyPotato high-contrast neon + tactical spy noir)
PALETTE = {
    "bg_dark": (11, 13, 22),
    "bg_mid": (20, 25, 40),
    "bg_light": (34, 43, 66),
    "ui_panel": (16, 20, 33),
    "ui_border": (68, 88, 130),
    "ui_accent": (0, 228, 255),
    "ui_gold": (255, 208, 64),
    "ui_red": (255, 59, 78),
    "ui_green": (64, 245, 138),
    "ui_purple": (190, 95, 255),
    "white": (245, 248, 255),
    "muted": (140, 155, 185),
    "laser": (255, 36, 66),
    "shield": (70, 185, 255),
    "fuel": (255, 152, 36),
}

# 8 Distinct Playable Characters (Unique Headgear/Visor/Armor Silhouette + Color so players NEVER match!)
PLAYER_CHARACTERS = [
    {"id": 0, "name": "ETHAN", "role": "CYBER SPY", "color": (0, 218, 255), "style": "spy"},
    {"id": 1, "name": "VIPER", "role": "RED COMMANDO", "color": (255, 68, 85), "style": "commando"},
    {"id": 2, "name": "COBRA", "role": "JUNGLE RANGER", "color": (80, 245, 120), "style": "ranger"},
    {"id": 3, "name": "PHANTOM", "role": "GOLD SPEC-OPS", "color": (255, 205, 55), "style": "phantom"},
    {"id": 4, "name": "NOVA", "role": "NEON VALKYRIE", "color": (235, 95, 255), "style": "valkyrie"},
    {"id": 5, "name": "TITAN", "role": "ARCTIC BREACH", "color": (140, 210, 255), "style": "titan"},
    {"id": 6, "name": "BLAZE", "role": "SOLAR PYRO", "color": (255, 138, 42), "style": "pyro"},
    {"id": 7, "name": "SHADOW", "role": "MINT SHINOBI", "color": (72, 255, 198), "style": "ninja"},
]

PLAYER_COLORS = [(f"{c['name']} {c['role'].split()[0]}", c["color"]) for c in PLAYER_CHARACTERS]

# Host-Customizable Multiplayer Game Modes, Timers, & Lives
MP_GAME_MODES = [
    {"id": "dm", "name": "DEATHMATCH", "desc": "Mini Militia FFA: Lives + Combat Points!"},
    {"id": "brawl", "name": "TIMED BRAWL", "desc": "Unlimited Lives! Highest Score Before Time Ends!"},
    {"id": "sniper", "name": "SNIPER & RAIL", "desc": "Hyper Railgun + Tesla Arc + Jetpack Dogfights!"},
    {"id": "heavy", "name": "HEAVY CHAOS", "desc": "RPG-7 + Flamethrower + Minigun + Plasma Mayhem!"},
    {"id": "spy", "name": "MI3 SPY OPS", "desc": "Sidearms, Riot Shields, Optical Camo & Lasers!"},
]
MP_MODE_BY_ID = {m["id"]: m for m in MP_GAME_MODES}
MP_DURATION_OPTIONS = [60, 120, 210, 300, 480]  # 1:00, 2:00, 3:30, 5:00, 8:00
MP_LIVES_OPTIONS = [3, 5, 7, 10, 0]  # 0 = Unlimited (INF)

# Default Mini Militia Twin-Stick Mobile Touch Layout (480x270 canvas coordinates)
DEFAULT_MOBILE_LAYOUT = {
    "move_stick": {"x": 58, "y": 206, "r": 30, "label": "MOVE"},
    "aim_stick": {"x": 418, "y": 204, "r": 32, "label": "AIM/FIRE"},
    "jetpack": {"x": 438, "y": 134, "r": 18, "label": "JET"},
    "jump": {"x": 388, "y": 152, "r": 16, "label": "JUMP"},
    "fire": {"x": 356, "y": 216, "r": 17, "label": "FIRE"},
    "shield": {"x": 114, "y": 222, "r": 15, "label": "SHLD"},
    "crawl": {"x": 114, "y": 184, "r": 14, "label": "CRWL"},
    "door": {"x": 240, "y": 226, "r": 16, "label": "DOOR"},
    "power": {"x": 348, "y": 174, "r": 15, "label": "PWR"},
    "weapon": {"x": 308, "y": 226, "r": 14, "label": "GUN"},
}

# Default Remappable Keybinds
DEFAULT_KEYBINDS = {
    "left": pygame.K_a,
    "right": pygame.K_d,
    "up": pygame.K_w,
    "down": pygame.K_s,
    "crawl": pygame.K_c,
    "jump": pygame.K_SPACE,
    "jetpack": pygame.K_LSHIFT,
    "door": pygame.K_e,
    "shield": pygame.K_f,
    "power": pygame.K_q,
    "cycle_power": pygame.K_TAB,
    "shoot": pygame.K_j,
    "next_gun": pygame.K_r,
}

KEYBIND_LABELS = [
    ("left", "MOVE LEFT"),
    ("right", "MOVE RIGHT"),
    ("up", "AIM UP / LOOK"),
    ("down", "AIM DOWN / DROP"),
    ("crawl", "CRAWL (PRONE)"),
    ("jump", "JUMP"),
    ("jetpack", "JETPACK THRUST"),
    ("door", "GO THRU DOOR / HACK"),
    ("shield", "POLICE SHIELD"),
    ("power", "USE POWER"),
    ("cycle_power", "SWITCH POWER"),
    ("shoot", "SHOOT"),
    ("next_gun", "SWITCH WEAPON"),
]

# 9 Distinct Weapons (Contra + MI3 + Heavy Specials + Flamethrower + RPG)
WEAPONS = {
    "pistol": {
        "name": "IMF SIDEARM",
        "short": "PISTOL",
        "cooldown": 0.17,
        "damage": 2,
        "speed": 330.0,
        "ammo": -1,
        "spread": 0.02,
        "pellets": 1,
        "color": (255, 235, 130),
        "recoil": 12.0,
        "shake": 1.2,
        "kind": "bullet",
        "one_handed": True,
    },
    "carbine": {
        "name": "PULSE CARBINE",
        "short": "CARBINE",
        "cooldown": 0.095,
        "damage": 2,
        "speed": 370.0,
        "ammo": 140,
        "spread": 0.045,
        "pellets": 1,
        "color": (90, 235, 255),
        "recoil": 18.0,
        "shake": 1.6,
        "kind": "bullet",
        "one_handed": False,
    },
    "shotgun": {
        "name": "BREACHER 12G",
        "short": "SHOTGUN",
        "cooldown": 0.48,
        "damage": 2,
        "speed": 300.0,
        "ammo": 36,
        "spread": 0.22,
        "pellets": 5,
        "color": (255, 190, 85),
        "recoil": 75.0,
        "shake": 4.2,
        "kind": "bullet",
        "one_handed": False,
    },
    "flamethrower": {
        "name": "INFERNO FLAMER",
        "short": "FLAMER",
        "cooldown": 0.045,
        "damage": 1,
        "speed": 185.0,
        "ammo": 200,
        "spread": 0.18,
        "pellets": 2,
        "color": (255, 120, 30),
        "recoil": 8.0,
        "shake": 1.0,
        "kind": "flame",
        "one_handed": False,
    },
    "rpg": {
        "name": "RPG-7 WARHEAD",
        "short": "RPG-7",
        "cooldown": 0.85,
        "damage": 10,
        "speed": 235.0,
        "ammo": 12,
        "spread": 0.01,
        "pellets": 1,
        "color": (255, 80, 50),
        "recoil": 115.0,
        "shake": 7.5,
        "kind": "rocket",
        "one_handed": False,
    },
    "railgun": {
        "name": "HYPER RAILGUN",
        "short": "RAILGUN",
        "cooldown": 0.68,
        "damage": 8,
        "speed": 650.0,
        "ammo": 18,
        "spread": 0.0,
        "pellets": 1,
        "color": (0, 255, 240),
        "recoil": 95.0,
        "shake": 5.8,
        "kind": "rail",
        "one_handed": False,
    },
    "tesla": {
        "name": "TESLA ARC GUN",
        "short": "TESLA",
        "cooldown": 0.28,
        "damage": 3,
        "speed": 310.0,
        "ammo": 48,
        "spread": 0.05,
        "pellets": 1,
        "color": (165, 120, 255),
        "recoil": 22.0,
        "shake": 2.5,
        "kind": "tesla",
        "one_handed": False,
    },
    "minigun": {
        "name": "VULCAN MINIGUN",
        "short": "MINIGUN",
        "cooldown": 0.05,
        "damage": 1,
        "speed": 385.0,
        "ammo": 240,
        "spread": 0.11,
        "pellets": 1,
        "color": (255, 230, 90),
        "recoil": 26.0,
        "shake": 2.2,
        "kind": "bullet",
        "one_handed": False,
    },
    "plasma": {
        "name": "PLASMA THUMPER",
        "short": "PLASMA",
        "cooldown": 0.42,
        "damage": 6,
        "speed": 250.0,
        "ammo": 26,
        "spread": 0.04,
        "pellets": 1,
        "color": (90, 255, 150),
        "recoil": 55.0,
        "shake": 3.8,
        "kind": "plasma",
        "one_handed": False,
    },
}

WEAPON_ORDER = [
    "pistol",
    "carbine",
    "shotgun",
    "flamethrower",
    "rpg",
    "railgun",
    "tesla",
    "minigun",
    "plasma",
]

# 10 Tactical & Contra Powers
POWERS = [
    {
        "id": "double_jump",
        "name": "AERO DOUBLE JUMP",
        "short": "DBL-JUMP",
        "color": (70, 225, 255),
        "cooldown": 6.0,
        "duration": 6.0,
        "passive": True,
        "desc": "Mid-air somersault jump; activate for Triple-Jump Sky Boost!",
    },
    {
        "id": "spread_bullet",
        "name": "SPREAD BULLET",
        "short": "SPREAD",
        "color": (255, 75, 75),
        "cooldown": 9.0,
        "duration": 6.5,
        "passive": True,
        "desc": "Contra multi-angle volley! Activate for 5-way bullet storm!",
    },
    {
        "id": "phase_dash",
        "name": "PHANTOM DASH",
        "short": "DASH",
        "color": (0, 255, 210),
        "cooldown": 2.4,
        "duration": 0.22,
        "passive": False,
        "desc": "Invulnerable warp-dash slicing through bullets, lasers & foes!",
    },
    {
        "id": "chrono_slow",
        "name": "CHRONO REFLEX",
        "short": "CHRONO",
        "color": (195, 105, 255),
        "cooldown": 11.0,
        "duration": 5.5,
        "passive": False,
        "desc": "MI3 spy bullet-time: slows enemies & hostile fire by 65%!",
    },
    {
        "id": "ricochet",
        "name": "RICOCHET ROUNDS",
        "short": "BOUNCE",
        "color": (255, 215, 70),
        "cooldown": 8.5,
        "duration": 7.0,
        "passive": True,
        "desc": "Rounds bounce off corridor walls & floors with golden sparks!",
    },
    {
        "id": "vampire",
        "name": "VAMPIRIC LEECH",
        "short": "LEECH",
        "color": (255, 50, 120),
        "cooldown": 10.0,
        "duration": 7.0,
        "passive": True,
        "desc": "Combat hits & kills siphon half-hearts back to your health!",
    },
    {
        "id": "emp_blast",
        "name": "EMP SHOCKWAVE",
        "short": "EMP",
        "color": (85, 255, 190),
        "cooldown": 7.5,
        "duration": 0.4,
        "passive": False,
        "desc": "Vaporizes enemy bullets, disables lasers/turrets & stuns!",
    },
    {
        "id": "stealth_camo",
        "name": "OPTICAL CAMO",
        "short": "CLOAK",
        "color": (120, 255, 140),
        "cooldown": 11.0,
        "duration": 6.5,
        "passive": False,
        "desc": "MI3 active stealth cloak: breaks guard/turret lock-on!",
    },
    {
        "id": "overcharge",
        "name": "2X OVERCHARGE",
        "short": "2X-DMG",
        "color": (255, 140, 35),
        "cooldown": 11.5,
        "duration": 6.5,
        "passive": False,
        "desc": "Supercharges weapon rounds for 2x damage & electric sparks!",
    },
    {
        "id": "micro_missiles",
        "name": "HOMING SWARM",
        "short": "SWARM",
        "color": (255, 95, 220),
        "cooldown": 6.5,
        "duration": 0.5,
        "passive": False,
        "desc": "Launches 5 heat-seeking micro-missiles from shoulder pod!",
    },
]

POWER_BY_ID = {p["id"]: p for p in POWERS}


def _copy_default_mobile_layout():
    return {k: dict(v) for k, v in DEFAULT_MOBILE_LAYOUT.items()}


class Settings:
    """Manages keybinds, audio levels, visual options, character preference & customizable mobile HUD."""

    def __init__(self):
        self.keybinds = dict(DEFAULT_KEYBINDS)
        self.sfx_volume = 0.75
        self.music_volume = 0.45
        self.screen_shake = True
        self.mouse_aim = True
        self.particles_high = True
        self.nickname = "ETHAN"
        self.color_idx = 0
        self.touch_mode = "auto"  # "auto" | "on" | "off"
        self.mobile_scale = 1.0
        self.mobile_opacity = 0.68
        self.mobile_layout = _copy_default_mobile_layout()
        self.settings_path = os.path.join("data", "settings.json")
        self.load()

    def to_dict(self):
        return {
            "keybinds": self.keybinds,
            "sfx_volume": self.sfx_volume,
            "music_volume": self.music_volume,
            "screen_shake": self.screen_shake,
            "mouse_aim": self.mouse_aim,
            "particles_high": self.particles_high,
            "nickname": self.nickname,
            "color_idx": self.color_idx,
            "touch_mode": self.touch_mode,
            "mobile_scale": self.mobile_scale,
            "mobile_opacity": self.mobile_opacity,
            "mobile_layout": self.mobile_layout,
        }

    def apply_dict(self, data):
        if not isinstance(data, dict):
            return
        kb = data.get("keybinds", {})
        if isinstance(kb, dict):
            for k in DEFAULT_KEYBINDS:
                if k in kb and isinstance(kb[k], int):
                    self.keybinds[k] = kb[k]
        self.sfx_volume = float(data.get("sfx_volume", self.sfx_volume))
        self.music_volume = float(data.get("music_volume", self.music_volume))
        self.screen_shake = bool(data.get("screen_shake", self.screen_shake))
        self.mouse_aim = bool(data.get("mouse_aim", self.mouse_aim))
        self.particles_high = bool(data.get("particles_high", self.particles_high))
        nick = str(data.get("nickname", self.nickname)).strip()[:10]
        if nick:
            self.nickname = nick.upper()
        self.color_idx = int(data.get("color_idx", self.color_idx)) % len(PLAYER_CHARACTERS)
        tmode = str(data.get("touch_mode", self.touch_mode)).lower()
        if tmode in ("auto", "on", "off"):
            self.touch_mode = tmode
        self.mobile_scale = max(0.70, min(1.45, float(data.get("mobile_scale", self.mobile_scale))))
        self.mobile_opacity = max(0.30, min(0.95, float(data.get("mobile_opacity", self.mobile_opacity))))
        ml = data.get("mobile_layout", {})
        if isinstance(ml, dict):
            for k, dflt in DEFAULT_MOBILE_LAYOUT.items():
                if k in ml and isinstance(ml[k], dict):
                    self.mobile_layout[k] = {
                        "x": max(18, min(INTERNAL_W - 18, int(ml[k].get("x", dflt["x"])))),
                        "y": max(18, min(INTERNAL_H - 18, int(ml[k].get("y", dflt["y"])))),
                        "r": max(11, min(46, int(ml[k].get("r", dflt["r"])))),
                        "label": dflt["label"],
                    }

    def load(self):
        try:
            if IS_WEB:
                import platform
                raw = platform.window.localStorage.getItem("lutuputu_settings_v2") or platform.window.localStorage.getItem("lutuputu_settings_v1")
                if raw:
                    self.apply_dict(json.loads(raw))
            elif os.path.exists(self.settings_path):
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    self.apply_dict(json.load(f))
        except Exception:
            pass

    def save(self):
        payload = json.dumps(self.to_dict())
        try:
            if IS_WEB:
                import platform
                platform.window.localStorage.setItem("lutuputu_settings_v2", payload)
            else:
                os.makedirs(os.path.dirname(self.settings_path), exist_ok=True)
                with open(self.settings_path, "w", encoding="utf-8") as f:
                    f.write(payload)
        except Exception:
            pass

    def reset_defaults(self):
        self.keybinds = dict(DEFAULT_KEYBINDS)
        self.sfx_volume = 0.75
        self.music_volume = 0.45
        self.screen_shake = True
        self.mouse_aim = True
        self.particles_high = True
        self.reset_mobile_layout()
        self.save()

    def reset_mobile_layout(self):
        self.mobile_scale = 1.0
        self.mobile_opacity = 0.68
        self.mobile_layout = _copy_default_mobile_layout()
        self.save()

    def key_name(self, action):
        code = self.keybinds.get(action, DEFAULT_KEYBINDS[action])
        name = pygame.key.name(code).upper()
        replacements = {
            "LEFT SHIFT": "L-SHIFT",
            "RIGHT SHIFT": "R-SHIFT",
            "LEFT CTRL": "L-CTRL",
            "RIGHT CTRL": "R-CTRL",
            "SPACE": "SPACE",
            "RETURN": "ENTER",
        }
        return replacements.get(name, name)
