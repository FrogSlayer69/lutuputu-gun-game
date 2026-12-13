"""High-clarity pixel-art AssetBank:
- Loads packed CC0 Kenney Jungle, Sea, Foliage & Mini-People atlas (`gfx/cc0_sprites.png`).
- Crisp 960x540 outlined pixel text queue (pixelated look, razor-sharp readability!).
- High-visibility Neon Tactical Mouse Cursor.
- Smooth 6-frame run, idle-breathe, athletic jump, dedicated Jetpack flight, and 4-frame crawl animations aligned flush to the ground!
"""
import json
import math
import os
import pygame
from src.config import TILE_SIZE, INTERNAL_W, INTERNAL_H, PLAYER_CHARACTERS, WEAPONS
from src.meta import COSMETIC_BY_ID


AGENT_SUIT_PALETTES = {
    "spy": ((32, 42, 62), (56, 72, 102), (22, 26, 38), (242, 196, 158)),
    "commando": ((52, 28, 34), (84, 44, 50), (28, 20, 22), (226, 174, 136)),
    "ranger": ((28, 52, 34), (48, 86, 54), (34, 28, 20), (235, 188, 148)),
    "phantom": ((24, 24, 30), (46, 44, 54), (60, 50, 24), (240, 210, 165)),
    "valkyrie": ((48, 26, 68), (82, 46, 112), (34, 20, 48), (248, 204, 176)),
    "titan": ((46, 64, 88), (168, 192, 218), (34, 46, 64), (236, 194, 160)),
    "pyro": ((58, 34, 22), (108, 60, 28), (32, 24, 22), (232, 182, 142)),
    "ninja": ((20, 30, 36), (34, 52, 60), (16, 22, 28), (238, 194, 158)),
}


def add_pixel_outline(surf, outline_color=(10, 12, 20)):
    """1px crisp dark pixel outline around any SRCALPHA sprite."""
    w, h = surf.get_size()
    out = pygame.Surface((w + 2, h + 2), pygame.SRCALPHA)
    mask = pygame.mask.from_surface(surf)
    mask_surf = mask.to_surface(setcolor=outline_color, unsetcolor=(0, 0, 0, 0))
    for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        out.blit(mask_surf, (1 + ox, 1 + oy))
    out.blit(surf, (1, 1))
    return out


def white_flash_copy(surf):
    """Pure white hit-flash silhouette sprite."""
    mask = pygame.mask.from_surface(surf)
    return mask.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))


class AssetBank:
    """Generates and caches all crisp pixel-art sprites, CC0 tiles/NPCs, high-clarity text, and neon cursor."""

    HEART_GRID = [
        ".BB...BB.",
        "BRRB.BRRB",
        "BWRRBRRRB",
        "BWRRRRRRB",
        "BRRRRRRRB",
        ".BRRRRRB.",
        "..BRRRB..",
        "...BRB...",
        "....B....",
    ]

    def __init__(self):
        pygame.font.init()
        # High-clarity pixel-crisp fonts rendered at native 960x540 window resolution (antialias=False for pixel aesthetic!)
        font_names = "consolas,lucida console,couriernew,monospace"
        self.font_sm = pygame.font.SysFont(font_names, 14, bold=True)
        self.font_md = pygame.font.SysFont(font_names, 19, bold=True)
        self.font_lg = pygame.font.SysFont(font_names, 28, bold=True)
        self.font_xl = pygame.font.SysFont(font_names, 42, bold=True)
        self._text_cache = {}
        self._text_scale_cache = {}
        self._text_queue = []

        self.cc0 = self._load_cc0_atlas()
        self.hearts = self._build_hearts()
        self.tiles = self._build_tiles()
        self.shields = self._build_shields()
        self.guns = self._build_guns()
        for wid, spec in WEAPONS.items():
            if wid not in self.guns:
                self.guns[wid] = self._build_extra_gun(spec)
        self._gun_rot_cache = {}
        self._bg_cache = {}
        self.agent_cache = {}
        self.agent_cosmetic_cache = {}
        self.cosmetic_icon_cache = {}
        self.enemy_sprites = self._build_enemies()
        self.pickups = self._build_pickups()
        self.mini_people = self._build_mini_people()

    def _load_cc0_atlas(self):
        sprites = {}
        atlas_path = os.path.join("gfx", "cc0_sprites.png")
        meta_path = os.path.join("gfx", "cc0_meta.json")
        try:
            if os.path.exists(atlas_path) and os.path.exists(meta_path):
                atlas = pygame.image.load(atlas_path).convert_alpha()
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                for key, (x, y, w, h) in meta.items():
                    sub = pygame.Surface((w, h), pygame.SRCALPHA)
                    sub.blit(atlas, (0, 0), area=pygame.Rect(x, y, w, h))
                    sprites[key] = sub
        except Exception:
            pass
        return sprites

    # -------------------------------------------------------------------------
    # High-Clarity 960x540 Pixel-Art Text Pass
    # -------------------------------------------------------------------------
    def begin_text_frame(self):
        self._text_queue.clear()

    def draw_text(self, surf, text, x, y, color=(248, 250, 255), size="sm", center=False, right=False, shadow=True):
        """Queue text in 480x270 logical coords to be rendered razor-sharp on the 960x540 window pass!"""
        s = str(text)
        if not s:
            return (0, 0)
        rendered = self._get_rendered_text(s, tuple(color[:3]), size, shadow)
        self._text_queue.append((rendered, float(x), float(y), center, right))
        return (rendered.get_width() // 2, rendered.get_height() // 2)

    def _get_rendered_text(self, text, color, size, shadow):
        key = (text, color, size, shadow)
        rendered = self._text_cache.get(key)
        if rendered is None:
            if len(self._text_cache) > 1200:
                self._text_cache.clear()
                self._text_scale_cache.clear()
            fnt = {
                "sm": self.font_sm,
                "md": self.font_md,
                "lg": self.font_lg,
                "xl": self.font_xl,
            }.get(size, self.font_sm)
            # antialias=False keeps authentic crisp pixel edges while 2x resolution makes every letter effortless to read!
            fg = fnt.render(text, False, color)
            if shadow:
                bg = fnt.render(text, False, (6, 8, 15))
                box = pygame.Surface((fg.get_width() + 4, fg.get_height() + 4), pygame.SRCALPHA)
                # Full 8-direction crisp pixel outline + drop shadow for unbeatable contrast on dark, jungle & sea maps!
                for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1), (0, 2), (2, 2)):
                    box.blit(bg, (1 + ox, 1 + oy))
                box.blit(fg, (1, 1))
                rendered = box
            else:
                rendered = fg
            self._text_cache[key] = rendered
        return rendered

    def flush_text_layer(self, screen_surf, shake_dx=0, shake_dy=0, viewport=None):
        if viewport is None:
            viewport = pygame.Rect(0, 0, *screen_surf.get_size())
        sx_scale = viewport.w / float(INTERNAL_W)
        sy_scale = viewport.h / float(INTERNAL_H)
        text_scale = min(sx_scale, sy_scale) / 2.0
        for rendered, lx, ly, center, right in self._text_queue:
            image = rendered
            if abs(text_scale - 1.0) > 0.01:
                size = (max(1, int(round(rendered.get_width() * text_scale))), max(1, int(round(rendered.get_height() * text_scale))))
                key = (id(rendered), size)
                image = self._text_scale_cache.get(key)
                if image is None:
                    image = pygame.transform.scale(rendered, size)
                    self._text_scale_cache[key] = image
            px = int(viewport.x + lx * sx_scale) + shake_dx
            py = int(viewport.y + ly * sy_scale) + shake_dy
            if center:
                px -= image.get_width() // 2
                py -= image.get_height() // 2
            elif right:
                px -= image.get_width()
            screen_surf.blit(image, (px, py))
        self._text_queue.clear()

    def draw_custom_cursor(self, screen_surf, in_gameplay=False, recoil=0.0, viewport=None, cursor_scale=1.0):
        """Draw ultra-visible Neon Lime-Yellow + Cyan Tactical Cursor with dark high-contrast outline."""
        mx, my = pygame.mouse.get_pos()
        if viewport is not None:
            mx = int(viewport.x + mx * viewport.w / float(INTERNAL_W))
            my = int(viewport.y + my * viewport.h / float(INTERNAL_H))
        sc = max(0.25, float(cursor_scale))
        mx, my = int(mx), int(my)
        neon = (190, 255, 35)   # High-visibility neon chartreuse-lime (stands out on dark, blue sea, AND green jungle!)
        cyan = (0, 240, 255)
        dark = (6, 8, 14)

        if in_gameplay:
            gap = int(round((6 + min(10.0, recoil * 2.5)) * sc))
            arm = max(2, int(round(9 * sc)))
            line_w = max(1, int(round(3 * sc)))
            # Outer black contrast border
            pygame.draw.circle(screen_surf, dark, (mx, my), gap + int(round(5 * sc)), max(1, int(round(4 * sc))))
            for dx1, dy1, dx2, dy2 in (
                (-gap - arm, 0, -gap + 1, 0),
                (gap - 1, 0, gap + arm, 0),
                (0, -gap - arm, 0, -gap + 1),
                (0, gap - 1, 0, gap + arm),
            ):
                pygame.draw.line(screen_surf, dark, (mx + dx1, my + dy1), (mx + dx2, my + dy2), line_w + max(1, int(round(2 * sc))) )
                pygame.draw.line(screen_surf, neon, (mx + dx1, my + dy1), (mx + dx2, my + dy2), line_w)
            pygame.draw.circle(screen_surf, cyan, (mx, my), gap + int(round(5 * sc)), max(1, int(round(2 * sc))))
            pygame.draw.circle(screen_surf, dark, (mx, my), max(1, int(round(4 * sc))))
            pygame.draw.circle(screen_surf, (255, 80, 95), (mx, my), max(1, int(round(2 * sc))))
        else:
            # High-contrast pixel pointer arrow + neon target ring for menus & editor
            pts = [(mx, my), (mx, my + int(round(20 * sc))), (mx + int(round(5 * sc)), my + int(round(15 * sc))), (mx + int(round(10 * sc)), my + int(round(23 * sc))), (mx + int(round(14 * sc)), my + int(round(21 * sc))), (mx + int(round(9 * sc)), my + int(round(13 * sc))), (mx + int(round(16 * sc)), my + int(round(13 * sc)))]
            pygame.draw.polygon(screen_surf, dark, pts, 0)
            pygame.draw.polygon(screen_surf, dark, pts, max(1, int(round(4 * sc))))
            pygame.draw.polygon(screen_surf, neon, pts, 0)
            pygame.draw.polygon(screen_surf, dark, pts, max(1, int(round(2 * sc))))
            pygame.draw.circle(screen_surf, cyan, (mx + int(round(2 * sc)), my + int(round(2 * sc))), max(1, int(round(3 * sc))))

    # -------------------------------------------------------------------------
    # Weapon, Tile, Shield, Heart & CC0 Builders
    # -------------------------------------------------------------------------
    def get_rotated_gun(self, wid, aim_angle_rad, facing):
        deg_bucket = int(round(-math.degrees(aim_angle_rad) / 5.0)) * 5
        flip = facing < 0
        key = (wid, deg_bucket, flip)
        cached = self._gun_rot_cache.get(key)
        if cached is None:
            if len(self._gun_rot_cache) > 1400:
                self._gun_rot_cache.clear()
            base = self.guns.get(wid, self.guns["carbine"])
            if flip:
                base = pygame.transform.flip(base, False, True)
            cached = pygame.transform.rotate(base, deg_bucket)
            self._gun_rot_cache[key] = cached
        return cached

    def _build_hearts(self):
        full = pygame.Surface((9, 9), pygame.SRCALPHA)
        half = pygame.Surface((9, 9), pygame.SRCALPHA)
        empty = pygame.Surface((9, 9), pygame.SRCALPHA)
        flash = pygame.Surface((9, 9), pygame.SRCALPHA)
        border, border_flash = (18, 12, 20), (255, 255, 255)
        red, hi, dark = (238, 36, 58), (255, 190, 205), (54, 24, 34)
        for y, row in enumerate(self.HEART_GRID):
            for x, ch in enumerate(row):
                if ch == ".":
                    continue
                if ch == "B":
                    full.set_at((x, y), border)
                    half.set_at((x, y), border)
                    empty.set_at((x, y), border)
                    flash.set_at((x, y), border_flash)
                else:
                    col = hi if ch == "W" else red
                    full.set_at((x, y), col)
                    empty.set_at((x, y), dark)
                    flash.set_at((x, y), (255, 120, 135) if x >= 4 else (255, 255, 255))
                    half.set_at((x, y), col if x <= 4 else dark)
        return {"full": full, "half": half, "empty": empty, "flash": flash}

    def _build_tiles(self):
        """Build 16x16 Facility, Jungle, Sea, Pier, and Bunker tiles (integrating downloaded CC0 Kenney tiles!)."""
        tiles = {}

        # 1: Solid Steel/Concrete Wall
        t1 = pygame.Surface((TILE_SIZE, TILE_SIZE))
        t1.fill((46, 55, 76))
        pygame.draw.rect(t1, (68, 82, 110), (0, 0, 16, 3))
        pygame.draw.rect(t1, (28, 34, 50), (0, 13, 16, 3))
        pygame.draw.line(t1, (35, 42, 60), (7, 3), (7, 13))
        t1.set_at((3, 6), (95, 112, 145))
        t1.set_at((12, 10), (95, 112, 145))
        tiles[1] = t1

        # 2: Caution Catwalk / One-Way Platform
        t2 = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pygame.draw.rect(t2, (35, 42, 58), (0, 0, 16, 6))
        for i in range(0, 16, 4):
            pygame.draw.polygon(t2, (238, 185, 42), [(i, 1), (i + 2, 1), (i + 1, 4), (i - 1, 4)])
        pygame.draw.line(t2, (105, 125, 155), (0, 0), (15, 0))
        tiles[2] = t2

        # 3: Air Duct / Vent Frame
        t3 = pygame.Surface((TILE_SIZE, TILE_SIZE))
        t3.fill((58, 72, 92))
        pygame.draw.rect(t3, (88, 108, 132), (1, 1, 14, 14), 1)
        for y in (4, 7, 10, 13):
            pygame.draw.line(t3, (34, 43, 58), (3, y), (12, y))
        tiles[3] = t3

        # 4: Hazard Spikes
        t4 = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pygame.draw.rect(t4, (45, 25, 35), (0, 12, 16, 4))
        for x in (0, 4, 8, 12):
            pygame.draw.polygon(t4, (255, 62, 85), [(x, 12), (x + 2, 4), (x + 4, 12)])
            pygame.draw.line(t4, (255, 205, 210), (x + 2, 5), (x + 2, 9))
        tiles[4] = t4

        # 5: Reinforced Brick
        t5 = pygame.Surface((TILE_SIZE, TILE_SIZE))
        t5.fill((62, 52, 58))
        pygame.draw.line(t5, (38, 30, 36), (0, 7), (15, 7))
        pygame.draw.line(t5, (38, 30, 36), (0, 15), (15, 15))
        pygame.draw.line(t5, (38, 30, 36), (8, 0), (8, 7))
        pygame.draw.line(t5, (38, 30, 36), (4, 8), (4, 15))
        pygame.draw.line(t5, (86, 72, 80), (0, 0), (15, 0))
        tiles[5] = t5

        # 6: CC0 Lush Jungle Grass-Topped Terrain (Solid)
        if "grass_top" in self.cc0:
            tiles[6] = self.cc0["grass_top"]
        else:
            t6 = pygame.Surface((TILE_SIZE, TILE_SIZE))
            t6.fill((118, 76, 48))
            pygame.draw.rect(t6, (58, 185, 76), (0, 0, 16, 5))
            tiles[6] = t6

        # 7: CC0 Deep Jungle Earth / Subsoil (Solid)
        if "sand_fill" in self.cc0:
            t7 = self.cc0["sand_fill"].copy()
            t7.fill((155, 110, 78, 255), special_flags=pygame.BLEND_RGBA_MULT)
            tiles[7] = t7
        else:
            t7 = pygame.Surface((TILE_SIZE, TILE_SIZE))
            t7.fill((92, 58, 38))
            tiles[7] = t7

        # 8: CC0 Golden Coastal Beach Sand (Solid)
        if "sand_top" in self.cc0:
            tiles[8] = self.cc0["sand_top"]
        else:
            t8 = pygame.Surface((TILE_SIZE, TILE_SIZE))
            t8.fill((228, 186, 112))
            pygame.draw.rect(t8, (248, 218, 145), (0, 0, 16, 4))
            tiles[8] = t8

        # 9: CC0 Wooden Jungle Rope-Bridge / Sea Pier Catwalk (One-Way Platform!)
        if "wood_plank" in self.cc0:
            tiles[9] = self.cc0["wood_plank"]
        else:
            t9 = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
            pygame.draw.rect(t9, (148, 96, 52), (0, 0, 16, 6))
            pygame.draw.line(t9, (198, 140, 82), (0, 0), (15, 0))
            tiles[9] = t9

        # 10: CC0 Sparkling Ocean / Sea Hazard Wave Surface
        if "sea_wave1" in self.cc0:
            tiles[10] = self.cc0["sea_wave1"]
        else:
            t10 = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
            pygame.draw.rect(t10, (32, 168, 235), (0, 3, 16, 13))
            pygame.draw.line(t10, (230, 250, 255), (0, 3), (15, 3), 2)
            tiles[10] = t10

        return tiles

    def _build_mini_people(self):
        """Build animated Mini-People NPC sprites (using CC0 Kenney Tiny Dungeon & Pixel Platformer Characters!)."""
        npcs = {}
        cc0_roles = {
            "villager": ["npc_villager", "npc_girl"],
            "jungle_scout": ["npc_ranger", "npc_scout"],
            "sailor": ["npc_captain", "npc_worker"],
            "scientist": ["npc_tech1", "npc_tech2"],
            "astro": ["npc_astro1", "npc_astro2"],
            "elder": ["npc_elder", "npc_villager"],
            "crab": ["npc_crab"],
            "butterfly": ["npc_fly1", "npc_fly2"],
        }
        for role, keys in cc0_roles.items():
            frames_r = []
            for k in keys:
                if k in self.cc0:
                    base = self.cc0[k]
                    frames_r.append(base)
                    # Add a lively 1px hop/bob frame for charming idle/walk animation!
                    hop = pygame.Surface((base.get_width(), base.get_height() + 1), pygame.SRCALPHA)
                    hop.blit(base, (0, 0))
                    frames_r.append(hop)
            if not frames_r:
                # Procedural fallback mini-person (12x14)
                for step in range(2):
                    s = pygame.Surface((12, 14), pygame.SRCALPHA)
                    pygame.draw.rect(s, (240, 195, 155), (4, 1 + step, 4, 4))
                    pygame.draw.rect(s, (70, 185, 245), (3, 5 + step, 6, 5))
                    pygame.draw.rect(s, (40, 50, 70), (3, 10, 2, 3))
                    pygame.draw.rect(s, (40, 50, 70), (7, 10, 2, 3))
                    frames_r.append(add_pixel_outline(s))
            frames_l = [pygame.transform.flip(f, True, False) for f in frames_r]
            npcs[role] = {"r": frames_r, "l": frames_l}
        return npcs

    def get_parallax_strip(self, theme, height=270):
        """Pre-baked atmospheric parallax backgrounds for Jungle, Sea/Coastal, Rooftop, Vault, and Facility!"""
        surf = self._bg_cache.get(theme)
        if surf is not None:
            return surf

        if theme == "jungle":
            w = 512
            surf = pygame.Surface((w, height))
            # Lush tropical golden-emerald sky gradient
            for y in range(height):
                f = y / float(height)
                r = int(58 + 30 * (1.0 - f))
                g = int(148 + 52 * (1.0 - f) - 45 * f)
                b = int(175 + 45 * (1.0 - f) - 70 * f)
                pygame.draw.line(surf, (max(20, r), max(45, g), max(40, b)), (0, y), (w, y))
            # Sunbeams through canopy
            for sx in (70, 220, 390):
                pygame.draw.polygon(surf, (130, 205, 165), [(sx, 0), (sx + 28, 0), (sx + 78, height), (sx + 34, height)])
            # Distant misty jungle mountains
            m_pts = [(0, height)]
            for mx in range(0, w + 32, 32):
                mh = 115 + int(math.sin(mx * 0.03) * 24 + math.cos(mx * 0.07) * 14)
                m_pts.append((mx, height - mh))
            m_pts.append((w, height))
            pygame.draw.polygon(surf, (38, 105, 82), m_pts)
            # Midground tropical palm trees & dense jungle canopy
            for px in range(18, w, 64):
                trunk_h = 68 + (px * 13) % 34
                ty = height - 32 - trunk_h
                # Curved palm trunk
                pygame.draw.line(surf, (86, 58, 38), (px, height - 28), (px + 5, ty), 4)
                # Lush palm fronds
                for ang in (-2.4, -1.8, -1.1, -0.5, -2.9, 0.1):
                    fx = int(px + 5 + math.cos(ang) * 20)
                    fy = int(ty + math.sin(ang) * 14 + 4)
                    pygame.draw.line(surf, (32, 138, 72), (px + 5, ty), (fx, fy), 3)
                    pygame.draw.line(surf, (72, 188, 92), (px + 5, ty), (fx, fy - 1), 1)
            # Hanging jungle vines from top canopy
            for vx in range(12, w, 40):
                vh = 26 + (vx * 17) % 38
                pygame.draw.line(surf, (26, 98, 54), (vx, 0), (vx + 3, vh), 2)
                if "fern1" in self.cc0 and vx % 80 == 12:
                    surf.blit(self.cc0["fern1"], (vx - 6, height - 48))
            pygame.draw.rect(surf, (24, 78, 50), (0, height - 34, w, 34))

        elif theme == "sea":
            w = 512
            surf = pygame.Surface((w, height))
            # Crisp azure tropical ocean sky gradient
            for y in range(175):
                f = y / 175.0
                col = (int(78 + 75 * f), int(178 + 52 * f), int(242 + 12 * f))
                pygame.draw.line(surf, col, (0, y), (w, y))
            # Bright tropical sun + reflection
            pygame.draw.circle(surf, (255, 246, 195), (410, 48), 18)
            pygame.draw.circle(surf, (255, 255, 235), (410, 48), 12)
            # Fluffy pixel clouds
            for cx_pos, cy_pos in ((55, 36), (175, 52), (305, 30), (455, 60)):
                for ox, oy, cr in ((-12, 3, 9), (0, 0, 13), (13, 3, 10), (23, 5, 7)):
                    pygame.draw.circle(surf, (246, 252, 255), (cx_pos + ox, cy_pos + oy), cr)
            # Distant tropical volcano island & sailboat on the horizon (y=170)
            pygame.draw.polygon(surf, (58, 142, 118), [(90, 172), (138, 128), (168, 145), (195, 134), (242, 172)])
            pygame.draw.polygon(surf, (245, 250, 255), [(335, 170), (335, 150), (347, 167)])
            pygame.draw.rect(surf, (135, 82, 52), (330, 168, 18, 4))
            # Sparkling layered turquoise & deep blue Sea!
            pygame.draw.rect(surf, (24, 152, 218), (0, 172, w, 34))
            pygame.draw.rect(surf, (18, 118, 192), (0, 206, w, height - 206))
            for wy in (176, 190, 208, 228):
                for wx in range((wy * 7) % 36, w, 36):
                    pygame.draw.line(surf, (175, 240, 255), (wx, wy), (wx + 14, wy), 1)
            # Pixel seagulls in sky
            for gx, gy in ((115, 66), (132, 58), (268, 72)):
                pygame.draw.lines(surf, (245, 252, 255), False, [(gx - 4, gy - 2), (gx, gy + 1), (gx + 4, gy - 2)], 1)

        elif theme == "rooftop":
            w = 560
            surf = pygame.Surface((w, height))
            surf.fill((16, 22, 40))
            for i in range(10):
                bx = i * 56 + 6
                bh = 78 + (i * 37) % 96
                by = height - bh
                pygame.draw.rect(surf, (25, 34, 60), (bx, by, 42, bh))
                for wy in range(by + 8, height - 12, 12):
                    for wx in range(bx + 6, bx + 34, 10):
                        if (wx + wy + i) % 3 != 0:
                            surf.fill((255, 218, 115) if (wx + i) % 5 == 0 else (80, 155, 225), (wx, wy, 4, 5))
        elif theme == "vault":
            w = 512
            surf = pygame.Surface((w, height))
            surf.fill((14, 19, 32))
            for gx in range(0, w, 64):
                pygame.draw.rect(surf, (22, 30, 48), (gx + 8, 24, 36, height - 36))
                pygame.draw.rect(surf, (38, 52, 78), (gx + 8, 24, 36, height - 36), 1)
                for ly in range(36, height - 28, 16):
                    on = ((gx + ly) // 16) % 2 == 0
                    surf.fill((0, 220, 248) if on else (35, 65, 90), (gx + 14, ly, 8, 3))
                    surf.fill((255, 75, 95) if not on else (45, 75, 95), (gx + 28, ly, 6, 3))
        else:
            w = 504
            surf = pygame.Surface((w, height))
            surf.fill((17, 22, 35))
            for gx in range(0, w, 72):
                pygame.draw.rect(surf, (26, 33, 50), (gx, 0, 22, height))
                pygame.draw.line(surf, (40, 50, 74), (gx + 21, 0), (gx + 21, height))
                pygame.draw.rect(surf, (180, 228, 255), (gx + 28, 18, 22, 3))

        self._bg_cache[theme] = surf
        return surf

    def _build_shields(self):
        states = {}
        for state_name in ("ok", "cracked", "critical"):
            s = pygame.Surface((10, 22), pygame.SRCALPHA)
            pygame.draw.rect(s, (35, 68, 125), (1, 1, 7, 20), border_radius=2)
            pygame.draw.rect(s, (90, 175, 255), (2, 2, 5, 18), 1, border_radius=2)
            pygame.draw.rect(s, (185, 240, 255), (3, 4, 4, 5))
            pygame.draw.rect(s, (240, 246, 255), (2, 11, 5, 3))
            s.set_at((3, 12), (20, 40, 90))
            s.set_at((5, 12), (20, 40, 90))
            if state_name in ("cracked", "critical"):
                pygame.draw.line(s, (235, 248, 255), (2, 5), (6, 9))
                pygame.draw.line(s, (235, 248, 255), (5, 14), (2, 18))
            if state_name == "critical":
                pygame.draw.line(s, (255, 120, 140), (6, 3), (2, 11))
                pygame.draw.line(s, (255, 255, 255), (3, 9), (7, 16))
            r_spr = add_pixel_outline(s)
            states[state_name] = r_spr
            states[state_name + "_l"] = pygame.transform.flip(r_spr, True, False)
        return states

    def _build_guns(self):
        guns = {}

        def finish(surf):
            return add_pixel_outline(surf)

        s = pygame.Surface((11, 7), pygame.SRCALPHA)
        pygame.draw.rect(s, (165, 178, 198), (3, 1, 7, 3))
        pygame.draw.rect(s, (75, 85, 102), (3, 3, 2, 3))
        s.set_at((9, 1), (255, 230, 110))
        guns["pistol"] = finish(s)

        s = pygame.Surface((16, 8), pygame.SRCALPHA)
        pygame.draw.rect(s, (65, 78, 98), (1, 2, 11, 3))
        pygame.draw.rect(s, (150, 175, 205), (5, 1, 9, 2))
        pygame.draw.rect(s, (0, 225, 255), (7, 2, 4, 1))
        pygame.draw.rect(s, (55, 62, 78), (7, 4, 2, 3))
        pygame.draw.line(s, (200, 220, 240), (13, 2), (15, 2))
        guns["carbine"] = finish(s)

        s = pygame.Surface((16, 8), pygame.SRCALPHA)
        pygame.draw.rect(s, (125, 78, 44), (1, 3, 5, 3))
        pygame.draw.rect(s, (155, 165, 180), (5, 2, 10, 2))
        pygame.draw.rect(s, (95, 105, 120), (6, 4, 6, 2))
        guns["shotgun"] = finish(s)

        s = pygame.Surface((17, 9), pygame.SRCALPHA)
        pygame.draw.rect(s, (210, 68, 32), (1, 3, 6, 4))
        pygame.draw.rect(s, (130, 140, 156), (6, 2, 8, 3))
        pygame.draw.rect(s, (255, 165, 40), (14, 1, 2, 4))
        guns["flamethrower"] = finish(s)

        s = pygame.Surface((19, 9), pygame.SRCALPHA)
        pygame.draw.rect(s, (92, 112, 76), (0, 3, 14, 3))
        pygame.draw.polygon(s, (220, 72, 48), [(13, 2), (18, 4), (13, 6)])
        pygame.draw.rect(s, (120, 82, 48), (5, 5, 2, 3))
        guns["rpg"] = finish(s)

        s = pygame.Surface((19, 8), pygame.SRCALPHA)
        pygame.draw.rect(s, (48, 62, 88), (1, 2, 16, 4))
        pygame.draw.line(s, (0, 255, 240), (4, 3), (17, 3))
        for cx in (6, 10, 14):
            pygame.draw.line(s, (190, 250, 255), (cx, 1), (cx, 6))
        guns["railgun"] = finish(s)

        s = pygame.Surface((16, 9), pygame.SRCALPHA)
        pygame.draw.rect(s, (72, 58, 115), (2, 2, 10, 4))
        pygame.draw.circle(s, (185, 135, 255), (13, 4), 2)
        s.set_at((13, 4), (255, 255, 255))
        guns["tesla"] = finish(s)

        s = pygame.Surface((18, 10), pygame.SRCALPHA)
        pygame.draw.rect(s, (78, 86, 102), (1, 2, 7, 6))
        for by in (2, 4, 6):
            pygame.draw.line(s, (185, 198, 216), (8, by), (16, by))
        pygame.draw.rect(s, (245, 195, 65), (12, 2, 2, 5))
        guns["minigun"] = finish(s)

        s = pygame.Surface((15, 9), pygame.SRCALPHA)
        pygame.draw.rect(s, (58, 85, 76), (2, 2, 8, 5))
        pygame.draw.rect(s, (80, 255, 150), (9, 2, 5, 4))
        guns["plasma"] = finish(s)

        return guns

    @staticmethod
    def _build_extra_gun(spec):
        """Distinct small pixel silhouettes for expansion weapons."""
        col = tuple(spec["color"])
        dark = (20, 24, 36)
        surf = pygame.Surface((20, 10), pygame.SRCALPHA)
        kind = spec["kind"]
        if kind == "melee":
            pygame.draw.line(surf, dark, (2, 8), (16, 1), 4)
            pygame.draw.line(surf, col, (4, 7), (18, 0), 2)
            pygame.draw.line(surf, (255, 240, 210), (15, 2), (18, 0), 1)
        elif kind == "portal":
            pygame.draw.rect(surf, dark, (1, 3, 16, 4))
            pygame.draw.rect(surf, col, (4, 2, 12, 3))
            pygame.draw.circle(surf, (90, 220, 255), (17, 4), 3)
        elif kind == "gravity":
            pygame.draw.rect(surf, dark, (1, 3, 16, 5))
            pygame.draw.rect(surf, col, (3, 2, 12, 4))
            pygame.draw.circle(surf, (245, 250, 255), (15, 4), 2)
        elif kind == "net":
            pygame.draw.rect(surf, dark, (1, 3, 13, 4))
            pygame.draw.rect(surf, col, (3, 2, 12, 3))
            for x in range(6, 16, 3):
                pygame.draw.line(surf, (220, 255, 235), (x, 1), (x, 8), 1)
        elif kind in ("sniper", "laser"):
            pygame.draw.rect(surf, dark, (0, 3, 18, 4))
            pygame.draw.rect(surf, col, (2, 2, 14, 3))
            pygame.draw.line(surf, (240, 250, 255), (15, 3), (19, 3), 1)
            pygame.draw.rect(surf, dark, (6, 6, 2, 3))
        elif kind in ("bomb_arc", "missile"):
            pygame.draw.rect(surf, dark, (1, 3, 15, 4))
            pygame.draw.rect(surf, col, (3, 2, 10, 3))
            pygame.draw.polygon(surf, (255, 225, 120), [(14, 3), (19, 5), (14, 7)])
        else:
            pygame.draw.rect(surf, dark, (1, 2, 16, 6))
            pygame.draw.rect(surf, col, (3, 3, 12, 3))
            pygame.draw.rect(surf, dark, (7, 6, 3, 3))
        return add_pixel_outline(surf)

    @staticmethod
    def cosmetic_color(cosmetic_id):
        item = COSMETIC_BY_ID.get(str(cosmetic_id))
        return tuple(item["color"]) if item else (205, 215, 235)

    def get_cosmetic_icon(self, cosmetic_id):
        """Return a deterministic pixel icon for each cosmetic instead of a color swatch."""
        cosmetic_id = str(cosmetic_id)
        cached = self.cosmetic_icon_cache.get(cosmetic_id)
        if cached is not None:
            return cached
        item = COSMETIC_BY_ID.get(cosmetic_id)
        if item is None:
            return self._build_cosmetic_icon("hat", (140, 155, 185), 0)

        slot = item["slot"]
        style = int(cosmetic_id.rsplit("_", 1)[-1]) % 5
        color = tuple(item["color"])
        light = tuple(min(255, c + 65) for c in color)
        dark = tuple(max(0, c // 3) for c in color)
        icon = self._build_cosmetic_icon(slot, color, style, light, dark)
        self.cosmetic_icon_cache[cosmetic_id] = icon
        return icon

    @staticmethod
    def _build_cosmetic_icon(slot, color, style, light=None, dark=None):
        light = light or tuple(min(255, c + 65) for c in color)
        dark = dark or tuple(max(0, c // 3) for c in color)
        ink = (12, 16, 27)
        icon = pygame.Surface((24, 24), pygame.SRCALPHA)
        if slot == "hat":
            if style == 0:  # recon cap
                pygame.draw.rect(icon, ink, (4, 11, 17, 5))
                pygame.draw.rect(icon, color, (7, 6, 12, 6))
                pygame.draw.rect(icon, light, (9, 7, 8, 2))
            elif style == 1:  # stealth hood
                pygame.draw.rect(icon, ink, (4, 5, 16, 14))
                pygame.draw.rect(icon, color, (6, 4, 12, 13))
                pygame.draw.rect(icon, ink, (8, 10, 9, 3))
                pygame.draw.rect(icon, light, (7, 6, 10, 2))
            elif style == 2:  # pilot visor
                pygame.draw.rect(icon, ink, (3, 8, 18, 9))
                pygame.draw.rect(icon, color, (5, 6, 14, 5))
                pygame.draw.rect(icon, light, (5, 11, 14, 3))
                pygame.draw.line(icon, (230, 250, 255), (7, 12), (16, 12), 1)
            elif style == 3:  # crown
                pygame.draw.rect(icon, ink, (4, 10, 17, 8))
                pygame.draw.rect(icon, color, (6, 8, 13, 7))
                for x in (6, 10, 14, 18):
                    pygame.draw.polygon(icon, light, [(x, 9), (x + 2, 3 + (x % 3)), (x + 4, 9)])
                pygame.draw.rect(icon, light, (7, 12, 11, 2))
            else:  # jungle leaf
                pygame.draw.line(icon, ink, (4, 15), (20, 7), 5)
                pygame.draw.line(icon, color, (5, 14), (19, 7), 3)
                pygame.draw.line(icon, light, (7, 13), (15, 9), 1)
                pygame.draw.line(icon, color, (9, 14), (7, 8), 2)
                pygame.draw.line(icon, color, (14, 11), (14, 5), 2)
        elif slot == "clothing":
            pygame.draw.polygon(icon, ink, [(7, 4), (10, 6), (14, 6), (17, 4), (22, 9), (19, 13), (18, 21), (5, 21), (4, 13), (2, 9)])
            pygame.draw.polygon(icon, color, [(8, 6), (11, 7), (13, 7), (16, 6), (20, 10), (17, 12), (17, 19), (7, 19), (7, 12), (4, 10)])
            if style == 0:  # field jacket
                pygame.draw.line(icon, light, (12, 8), (12, 18), 2)
                pygame.draw.rect(icon, dark, (8, 13, 3, 3))
                pygame.draw.rect(icon, light, (9, 14, 1, 1))
            elif style == 1:  # neon suit
                pygame.draw.line(icon, light, (8, 9), (16, 17), 2)
                pygame.draw.line(icon, light, (16, 9), (8, 17), 2)
            elif style == 2:  # desert vest
                pygame.draw.polygon(icon, dark, [(8, 8), (11, 9), (12, 17), (8, 16)])
                pygame.draw.polygon(icon, dark, [(16, 8), (13, 9), (12, 17), (16, 16)])
                pygame.draw.rect(icon, light, (8, 13, 3, 2))
                pygame.draw.rect(icon, light, (13, 13, 3, 2))
            elif style == 3:  # arctic coat
                pygame.draw.rect(icon, light, (8, 7, 8, 3))
                pygame.draw.line(icon, light, (12, 10), (12, 18), 1)
                pygame.draw.rect(icon, dark, (8, 14, 3, 3))
            else:  # spy tux
                pygame.draw.polygon(icon, (236, 240, 248), [(9, 8), (12, 11), (10, 16), (7, 10)])
                pygame.draw.polygon(icon, (236, 240, 248), [(15, 8), (12, 11), (14, 16), (17, 10)])
                pygame.draw.line(icon, light, (12, 9), (12, 18), 1)
        elif slot == "boots":
            for x in (3, 13):
                pygame.draw.rect(icon, ink, (x, 6, 7, 12))
                pygame.draw.rect(icon, color, (x + 1, 7, 5, 9))
                pygame.draw.rect(icon, dark, (x - 1, 15, 9, 4))
                pygame.draw.rect(icon, light, (x + 2, 8, 2, 4))
            if style == 1:  # heavy treads
                for x in (3, 7, 13, 17):
                    pygame.draw.line(icon, light, (x, 16), (x, 18), 1)
            elif style == 2:  # sky boots
                pygame.draw.line(icon, (80, 225, 255), (5, 19), (5, 22), 2)
                pygame.draw.line(icon, (80, 225, 255), (15, 19), (15, 22), 2)
            elif style == 3:  # jungle shoes
                pygame.draw.line(icon, light, (4, 11), (9, 15), 1)
                pygame.draw.line(icon, light, (14, 11), (19, 15), 1)
            elif style == 4:  # chrome greaves
                pygame.draw.line(icon, (235, 247, 255), (5, 8), (5, 14), 1)
                pygame.draw.line(icon, (235, 247, 255), (15, 8), (15, 14), 1)
        else:  # glasses
            if style == 3:  # round lenses
                pygame.draw.circle(icon, ink, (8, 12), 6, 2)
                pygame.draw.circle(icon, ink, (17, 12), 6, 2)
                pygame.draw.circle(icon, color, (8, 12), 4, 1)
                pygame.draw.circle(icon, color, (17, 12), 4, 1)
            else:
                pygame.draw.rect(icon, ink, (2, 8, 10, 9), border_radius=2)
                pygame.draw.rect(icon, ink, (13, 8, 10, 9), border_radius=2)
                pygame.draw.rect(icon, color, (4, 10, 6, 4))
                pygame.draw.rect(icon, color, (15, 10, 6, 4))
                pygame.draw.line(icon, ink, (11, 11), (14, 11), 2)
                pygame.draw.line(icon, light, (5, 10), (8, 10), 1)
                pygame.draw.line(icon, light, (16, 10), (19, 10), 1)
                if style == 1:  # pixel shades
                    pygame.draw.rect(icon, light, (5, 11, 4, 2))
                    pygame.draw.rect(icon, light, (16, 11, 4, 2))
                elif style == 2:  # target visor
                    pygame.draw.line(icon, (255, 70, 90), (5, 12), (9, 12), 1)
                    pygame.draw.line(icon, (255, 70, 90), (16, 12), (20, 12), 1)
                elif style == 4:  # prism goggles
                    pygame.draw.line(icon, (80, 240, 255), (5, 13), (9, 10), 1)
                    pygame.draw.line(icon, (255, 100, 210), (16, 10), (20, 13), 1)
        icon.set_at((1, 22), (0, 0, 0, 0))
        return icon

    def compose_agent_cosmetics(self, sprite, char_idx, pose, frame, cosmetics, facing=1):
        """Apply tiny pixel-art accessories against the sprite's actual pose anchors.

        The base sprite remains the collision mask. Cosmetic pixels are kept inside its
        alpha mask, and footwear is recolored from the real per-character boot pixels.
        """
        equipped = tuple(sorted(
            (slot, str(item_id)) for slot, item_id in cosmetics.items()
            if slot in ("hat", "clothing", "boots", "glasses") and str(item_id) in COSMETIC_BY_ID
        ))
        if not equipped:
            return sprite
        char_idx = int(char_idx) % len(PLAYER_CHARACTERS)
        cache_key = (id(sprite), char_idx, pose, int(frame), -1 if facing < 0 else 1, equipped)
        cached = self.agent_cosmetic_cache.get(cache_key)
        if cached is not None:
            return cached

        result = sprite.copy()
        style = PLAYER_CHARACTERS[char_idx]["style"]
        boot_color = AGENT_SUIT_PALETTES[style][2]
        cosmetic_by_slot = {slot: item_id for slot, item_id in equipped}

        if "boots" in cosmetic_by_slot:
            boot_tint = self.cosmetic_color(cosmetic_by_slot["boots"])
            min_y = max(0, result.get_height() - (6 if pose == "crawl" else 7))
            for py in range(min_y, result.get_height()):
                for px in range(result.get_width()):
                    pixel = result.get_at((px, py))
                    if pixel.a and tuple(pixel[:3]) == boot_color:
                        result.set_at((px, py), (*boot_tint, pixel.a))

        # Pose anchors are the same source-pixel coordinates used in get_agent_frames,
        # plus the one-pixel outline border added by add_pixel_outline().
        if pose == "crawl":
            hx, hy = 14, 3
            tx, ty = 8, 5
        else:
            if pose == "idle":
                lean, bob = 0, int(frame) % 2
            elif pose == "run":
                lean = 1
                bob = (0, 1, 0, 0, 1, 0)[int(frame) % 6]
            elif pose in ("jump_up", "fly"):
                lean, bob = 1, 0
            else:
                lean, bob = 0, 0
            hx, hy = 6 + lean, 2 + bob
            tx, ty = 6 + lean, 7 + bob

        overlay = pygame.Surface(result.get_size(), pygame.SRCALPHA)
        if "hat" in cosmetic_by_slot:
            col = self.cosmetic_color(cosmetic_by_slot["hat"])
            style = int(cosmetic_by_slot["hat"].rsplit("_", 1)[-1]) % 5
            brim = (15, 18, 27)
            if style == 0:
                pygame.draw.rect(overlay, brim, (hx - 1, hy, 8, 1))
                pygame.draw.rect(overlay, col, (hx, hy - 1, 6, 1))
                overlay.set_at((hx + 2, hy - 1), (*tuple(min(255, c + 55) for c in col), 255))
            elif style == 1:
                pygame.draw.rect(overlay, col, (hx - 1, hy, 8, 4))
                pygame.draw.rect(overlay, brim, (hx + 1, hy + 2, 5, 1))
            elif style == 2:
                pygame.draw.rect(overlay, brim, (hx - 1, hy + 1, 8, 3))
                pygame.draw.rect(overlay, col, (hx, hy - 1, 6, 2))
                pygame.draw.line(overlay, (90, 235, 255), (hx + 1, hy + 3), (hx + 5, hy + 3), 1)
            elif style == 3:
                pygame.draw.rect(overlay, col, (hx, hy - 1, 6, 3))
                for px in (hx, hx + 2, hx + 4):
                    overlay.set_at((px, hy - 1), (*tuple(min(255, c + 70) for c in col), 255))
            else:
                pygame.draw.line(overlay, col, (hx - 1, hy + 2), (hx + 6, hy - 1), 2)
                pygame.draw.line(overlay, tuple(min(255, c + 55) for c in col), (hx, hy + 1), (hx + 4, hy - 1), 1)

        if "glasses" in cosmetic_by_slot:
            col = self.cosmetic_color(cosmetic_by_slot["glasses"])
            style = int(cosmetic_by_slot["glasses"].rsplit("_", 1)[-1]) % 5
            if style == 3:
                pygame.draw.rect(overlay, (15, 18, 27), (hx + 1, hy + 2, 5, 2))
                overlay.set_at((hx + 2, hy + 2), (*col, 255))
                overlay.set_at((hx + 4, hy + 2), (*col, 255))
            else:
                pygame.draw.rect(overlay, (15, 18, 27), (hx + 1, hy + 2, 5, 2))
                overlay.set_at((hx + 2, hy + 2), (*col, 255))
                overlay.set_at((hx + 4, hy + 2), (*col, 255))
                if style in (1, 2, 4):
                    overlay.set_at((hx + 2, hy + 3), (225, 245, 255, 255))
                    overlay.set_at((hx + 4, hy + 3), (225, 245, 255, 255))

        if "clothing" in cosmetic_by_slot:
            col = self.cosmetic_color(cosmetic_by_slot["clothing"])
            edge = tuple(max(0, c // 3) for c in col)
            style = int(cosmetic_by_slot["clothing"].rsplit("_", 1)[-1]) % 5
            pygame.draw.rect(overlay, edge, (tx + 1, ty + 1, 4, 6))
            pygame.draw.rect(overlay, col, (tx + 2, ty + 1, 2, 6))
            if style == 0:  # jacket and badge
                pygame.draw.line(overlay, tuple(min(255, c + 45) for c in col), (tx + 2, ty + 1), (tx + 2, ty + 6))
                overlay.set_at((tx + 4, ty + 3), (255, 228, 120, 255))
            elif style == 1:  # neon suit
                pygame.draw.line(overlay, tuple(min(255, c + 65) for c in col), (tx + 1, ty + 2), (tx + 4, ty + 4))
                pygame.draw.line(overlay, tuple(min(255, c + 65) for c in col), (tx + 4, ty + 2), (tx + 1, ty + 4))
            elif style == 2:  # utility vest
                pygame.draw.rect(overlay, edge, (tx + 2, ty + 2, 1, 2))
                pygame.draw.rect(overlay, edge, (tx + 4, ty + 2, 1, 2))
                pygame.draw.line(overlay, tuple(min(255, c + 40) for c in col), (tx + 3, ty + 1), (tx + 3, ty + 6))
            elif style == 3:  # arctic coat
                pygame.draw.rect(overlay, (230, 240, 250), (tx + 2, ty + 1, 2, 1))
                pygame.draw.line(overlay, tuple(min(255, c + 35) for c in col), (tx + 3, ty + 2), (tx + 3, ty + 6))
            else:  # tuxedo
                pygame.draw.polygon(overlay, (235, 240, 250), [(tx + 2, ty + 1), (tx + 3, ty + 2), (tx + 2, ty + 4)])
                pygame.draw.polygon(overlay, (235, 240, 250), [(tx + 4, ty + 1), (tx + 3, ty + 2), (tx + 4, ty + 4)])
                overlay.set_at((tx + 3, ty + 3), (245, 245, 255, 255))

        if facing < 0:
            overlay = pygame.transform.flip(overlay, True, False)
        for py in range(result.get_height()):
            for px in range(result.get_width()):
                detail = overlay.get_at((px, py))
                # Keep the exact sprite alpha mask used by hit detection while recoloring
                # the head's existing outline pixels so hats remain visible in-game.
                if detail.a and sprite.get_at((px, py)).a:
                    result.set_at((px, py), detail)

        if len(self.agent_cosmetic_cache) >= 512:
            self.agent_cosmetic_cache.clear()
        self.agent_cosmetic_cache[cache_key] = result
        return result

    def get_agent_frames(self, char_or_color):
        """Build 8 distinct playable Character archetypes pre-baked for Right, Left, and Hit-Flash!
        Accepts either `char_idx` (int 0..7) or RGB `team_color` tuple.
        Boot soles sit at the exact bottom pixel of the surface so characters stand flush on the ground!
        """
        if isinstance(char_or_color, int):
            spec = PLAYER_CHARACTERS[char_or_color % len(PLAYER_CHARACTERS)]
            cache_key = ("char", spec["id"])
            team_color = spec["color"]
            style = spec["style"]
        else:
            team_color = tuple(char_or_color)
            matched = next((c for c in PLAYER_CHARACTERS if c["color"] == team_color), None)
            style = matched["style"] if matched else "spy"
            cache_key = ("col", team_color, style)

        if cache_key in self.agent_cache:
            return self.agent_cache[cache_key]

        # Distinct outfit palettes per character archetype!
        dark_suit, mid_suit, boots, skin = AGENT_SUIT_PALETTES.get(style, AGENT_SUIT_PALETTES["spy"])
        jetpack_col = (132, 146, 168) if style != "titan" else (190, 210, 232)
        bright_band = (
            min(255, team_color[0] + 55),
            min(255, team_color[1] + 55),
            min(255, team_color[2] + 55),
        )

        raw = {"idle": [], "run": [], "jump_up": [], "jump_fall": [], "fly": [], "climb": [], "crawl": []}

        def draw_upper_body(s, bob, lean_x, ribbon_wave, jet_glow=False):
            # Jetpack on back (twin metallic cylinders)
            jx = 2 + lean_x
            pygame.draw.rect(s, jetpack_col, (jx, 6 + bob, 3, 7))
            pygame.draw.line(s, (195, 210, 232), (jx + 1, 6 + bob), (jx + 1, 11 + bob))
            nozzle_col = (255, 210, 75) if jet_glow else (225, 115, 35)
            s.set_at((jx + 1, 13 + bob), nozzle_col)
            if jet_glow:
                s.set_at((jx, 14 + bob), (255, 145, 35))
                s.set_at((jx + 2, 14 + bob), (255, 240, 150))

            hx = 5 + lean_x
            hy = 1 + bob
            tx = 5 + lean_x
            ty = 6 + bob

            # Archetype-specific Headgear, Hair, Visor & Armor Silhouette!
            if style == "commando":
                # Crimson slanted Beret + Tactical Sunglasses + Diagonal Bandolier
                pygame.draw.rect(s, skin, (hx, hy + 1, 6, 4))
                pygame.draw.rect(s, team_color, (hx - 1, hy, 7, 2))
                s.set_at((hx, hy), bright_band)
                pygame.draw.rect(s, (16, 18, 26), (hx + 2, hy + 2, 4, 2))
                s.set_at((hx + 4, hy + 2), (255, 190, 90))
            elif style == "ranger":
                # Jungle Combat Helmet + Twin Glowing Lime NVG Goggles
                pygame.draw.rect(s, skin, (hx, hy + 2, 6, 3))
                pygame.draw.rect(s, (56, 98, 58), (hx - 1, hy, 7, 3))
                s.set_at((hx + 3, hy + 2), team_color)
                s.set_at((hx + 5, hy + 2), bright_band)
            elif style == "phantom":
                # Dark Ballistic Hood + Golden Skull/Ghost Visor Mask
                pygame.draw.rect(s, dark_suit, (hx, hy, 6, 5))
                pygame.draw.rect(s, team_color, (hx + 2, hy + 1, 4, 3))
                s.set_at((hx + 3, hy + 2), (24, 22, 30))
                s.set_at((hx + 5, hy + 2), (255, 250, 210))
            elif style == "valkyrie":
                # Flowing Neon Magenta Ponytail + Cyber Visor
                pygame.draw.line(s, team_color, (hx - 3, hy + 1 + ribbon_wave), (hx, hy + 1))
                pygame.draw.line(s, bright_band, (hx - 4, hy + 3 + ribbon_wave), (hx - 2, hy + 2))
                pygame.draw.rect(s, skin, (hx, hy + 1, 6, 4))
                pygame.draw.rect(s, team_color, (hx, hy, 6, 2))
                pygame.draw.line(s, (40, 245, 255), (hx + 2, hy + 2), (hx + 5, hy + 2))
            elif style == "titan":
                # Heavy Arctic Riot Helmet + Glowing T-Visor
                pygame.draw.rect(s, (215, 232, 248), (hx, hy, 6, 5))
                pygame.draw.rect(s, (176, 199, 224), (hx - 1, hy + 1, 1, 3))
                pygame.draw.rect(s, (176, 199, 224), (hx + 6, hy + 1, 1, 3))
                pygame.draw.line(s, team_color, (hx + 2, hy + 2), (hx + 5, hy + 2))
                pygame.draw.line(s, (28, 42, 64), (hx + 4, hy + 2), (hx + 4, hy + 4))
            elif style == "pyro":
                # Flame Mohawk Crest + Industrial Respirator Mask & Goggles
                pygame.draw.line(s, (255, 220, 70), (hx + 1, max(0, hy - 1)), (hx + 4, max(0, hy - 1)))
                pygame.draw.rect(s, team_color, (hx + 1, hy, 4, 2))
                pygame.draw.rect(s, (46, 48, 58), (hx, hy + 1, 6, 4))
                s.set_at((hx + 3, hy + 2), (255, 225, 95))
                s.set_at((hx + 5, hy + 2), (255, 110, 35))
            elif style == "ninja":
                # Shinobi Face Mask + Long Flowing Mint Headband Tails
                pygame.draw.line(s, team_color, (hx - 4, hy + 2 + ribbon_wave), (hx, hy + 1))
                s.set_at((hx - 4, hy + 1 + ribbon_wave), bright_band)
                pygame.draw.rect(s, dark_suit, (hx, hy, 6, 5))
                pygame.draw.line(s, skin, (hx + 2, hy + 2), (hx + 5, hy + 2))
                s.set_at((hx + 4, hy + 2), team_color)
                pygame.draw.line(s, team_color, (hx, hy + 1), (hx + 5, hy + 1))
            else:
                # ETHAN Classic Cyber Spy: Flowing Headband + Glowing Tactical Spy Visor
                pygame.draw.line(s, team_color, (hx - 3, hy + 1 + ribbon_wave), (hx, hy))
                s.set_at((hx - 4, hy + 2 + ribbon_wave), bright_band)
                pygame.draw.rect(s, skin, (hx, hy, 6, 5))
                pygame.draw.rect(s, team_color, (hx, hy, 6, 2))
                s.set_at((hx + 1, hy), bright_band)
                pygame.draw.rect(s, (18, 24, 36), (hx + 2, hy + 2, 4, 2))
                s.set_at((hx + 4, hy + 2), team_color)
                s.set_at((hx + 5, hy + 2), (240, 255, 255))

            # Armored Tactical Vest Torso with archetype trim
            pygame.draw.rect(s, dark_suit, (tx, ty, 6, 8))
            pygame.draw.rect(s, mid_suit, (tx + 1, ty + 1, 4, 5))
            if style == "commando":
                pygame.draw.line(s, (220, 185, 95), (tx + 1, ty + 1), (tx + 4, ty + 5))
            elif style == "titan":
                pygame.draw.rect(s, team_color, (tx - 1, ty, 2, 3))  # heavy shoulder pauldron
                pygame.draw.line(s, team_color, (tx + 1, ty + 2), (tx + 4, ty + 2))
            elif style == "pyro":
                pygame.draw.line(s, (255, 210, 60), (tx + 1, ty + 2), (tx + 4, ty + 2))
                pygame.draw.line(s, team_color, (tx + 1, ty + 4), (tx + 4, ty + 4))
            else:
                pygame.draw.line(s, team_color, (tx + 1, ty + 3), (tx + 4, ty + 3))
            belt_col = team_color if style in ("ninja", "phantom") else (95, 110, 140)
            pygame.draw.line(s, belt_col, (tx, ty + 7), (tx + 5, ty + 7))

        # 1. Idle Breathing (2 frames, 16x21 base -> boots flush on row 20!)
        for f in range(2):
            s = pygame.Surface((16, 21), pygame.SRCALPHA)
            draw_upper_body(s, bob=f, lean_x=0, ribbon_wave=f)
            # Planted tactical stance legs reaching row 20 (bottom pixel!)
            pygame.draw.rect(s, dark_suit, (5, 14, 2, 5))
            pygame.draw.rect(s, boots, (5, 19, 3, 2))
            pygame.draw.rect(s, dark_suit, (9, 14, 2, 5))
            pygame.draw.rect(s, boots, (9, 19, 3, 2))
            raw["idle"].append(add_pixel_outline(s))

        # 2. Fluid 6-Frame Contra Run Cycle (boots reach row 20 on planted foot!)
        strides = [
            ((3, 14, 3, 5, 2, 19), (10, 14, 3, 4, 11, 18), 0, 0),
            ((4, 14, 3, 6, 4, 19), (9, 14, 3, 5, 10, 18), 1, 1),
            ((6, 14, 3, 6, 6, 19), (7, 14, 2, 5, 7, 18), 0, 1),
            ((10, 14, 3, 5, 11, 18), (3, 14, 3, 5, 2, 19), 0, 0),
            ((9, 14, 3, 5, 10, 18), (4, 14, 3, 6, 4, 19), 1, -1),
            ((7, 14, 2, 5, 7, 18), (6, 14, 3, 6, 6, 19), 0, 0),
        ]
        for leg_a, leg_b, bob, rib in strides:
            s = pygame.Surface((16, 21), pygame.SRCALPHA)
            draw_upper_body(s, bob=bob, lean_x=1, ribbon_wave=rib)
            pygame.draw.rect(s, dark_suit, leg_a[:4])
            pygame.draw.rect(s, boots, (leg_a[4], leg_a[5], 3, 2))
            pygame.draw.rect(s, mid_suit, leg_b[:4])
            pygame.draw.rect(s, boots, (leg_b[4], leg_b[5], 3, 2))
            raw["run"].append(add_pixel_outline(s))

        # 3. Athletic Full-Body Airborne Jump (Rising & Falling — NEVER shrinks or disappears!)
        s_up = pygame.Surface((16, 21), pygame.SRCALPHA)
        draw_upper_body(s_up, bob=0, lean_x=1, ribbon_wave=1)
        pygame.draw.rect(s_up, dark_suit, (5, 14, 3, 5))
        pygame.draw.rect(s_up, boots, (4, 18, 3, 2))
        pygame.draw.rect(s_up, mid_suit, (9, 13, 3, 4))  # front knee tucked up!
        pygame.draw.rect(s_up, boots, (10, 16, 3, 2))
        raw["jump_up"].append(add_pixel_outline(s_up))

        s_fall = pygame.Surface((16, 21), pygame.SRCALPHA)
        draw_upper_body(s_fall, bob=0, lean_x=0, ribbon_wave=-1)
        pygame.draw.rect(s_fall, dark_suit, (4, 14, 3, 5))
        pygame.draw.rect(s_fall, boots, (3, 19, 3, 2))
        pygame.draw.rect(s_fall, mid_suit, (9, 14, 3, 4))
        pygame.draw.rect(s_fall, boots, (10, 18, 3, 2))
        raw["jump_fall"].append(add_pixel_outline(s_fall))

        # 4. Dedicated Full-Body Jetpack Flight Pose (2 animated thruster frames — 100% solid & heroic!)
        for jf in range(2):
            sf = pygame.Surface((16, 21), pygame.SRCALPHA)
            draw_upper_body(sf, bob=0, lean_x=1, ribbon_wave=jf, jet_glow=True)
            pygame.draw.rect(sf, dark_suit, (4, 14, 3, 4))
            pygame.draw.rect(sf, boots, (3, 17 + jf, 3, 2))
            pygame.draw.rect(sf, mid_suit, (8, 14, 3, 5))
            pygame.draw.rect(sf, boots, (8, 18, 3, 2))
            raw["fly"].append(add_pixel_outline(sf))

        # 5. Four-frame rope climb: alternating reaches, braced boots, and a visible harness clip.
        for cf in range(4):
            cs = pygame.Surface((16, 21), pygame.SRCALPHA)
            draw_upper_body(cs, bob=cf % 2, lean_x=0, ribbon_wave=(cf % 2) * 2 - 1)
            reach_left = cf % 2 == 0
            high_hand = (5, 2) if reach_left else (12, 5)
            low_hand = (12, 7) if reach_left else (5, 3)
            for shoulder, hand in (((5, 8), high_hand), ((11, 9), low_hand)):
                pygame.draw.line(cs, (18, 21, 30), shoulder, hand, 3)
                pygame.draw.line(cs, mid_suit, shoulder, hand, 1)
                pygame.draw.rect(cs, skin, (hand[0] - 1, hand[1] - 1, 3, 2))
            # Crossing webbing and a tiny metal carabiner make the climbing kit readable at game scale.
            pygame.draw.line(cs, (20, 24, 34), (5, 10), (10, 14), 2)
            pygame.draw.line(cs, bright_band, (5, 10), (10, 14), 1)
            pygame.draw.rect(cs, (35, 42, 56), (10, 13, 3, 3))
            pygame.draw.rect(cs, (237, 195, 83), (11, 13, 1, 2))
            if reach_left:
                pygame.draw.rect(cs, dark_suit, (5, 14, 3, 4))
                pygame.draw.rect(cs, mid_suit, (9, 13, 3, 5))
                pygame.draw.rect(cs, boots, (4, 17, 3, 3))
                pygame.draw.rect(cs, boots, (10, 17, 3, 3))
            else:
                pygame.draw.rect(cs, mid_suit, (5, 13, 3, 5))
                pygame.draw.rect(cs, dark_suit, (9, 14, 3, 4))
                pygame.draw.rect(cs, boots, (5, 17, 3, 3))
                pygame.draw.rect(cs, boots, (9, 17, 3, 3))
            raw["climb"].append(add_pixel_outline(cs))

        # 6. Smooth 4-Frame Military Elbow-Crawl (20x10 base -> flush on row 9!)
        for cstep in range(4):
            cs = pygame.Surface((20, 10), pygame.SRCALPHA)
            off = cstep % 2
            pygame.draw.rect(cs, jetpack_col, (6, 1, 6, 2))
            pygame.draw.rect(cs, dark_suit, (2 + off, 5, 6, 4))
            pygame.draw.rect(cs, boots, (0 + off, 7, 3, 3))
            pygame.draw.rect(cs, dark_suit, (7, 4, 7, 6))
            pygame.draw.line(cs, team_color, (8, 6), (13, 6))
            pygame.draw.rect(cs, skin, (14, 2, 5, 5))
            pygame.draw.rect(cs, team_color, (13, 2, 6, 2))
            cs.set_at((17, 4), team_color)
            cs.set_at((18, 4), (240, 255, 255))
            raw["crawl"].append(add_pixel_outline(cs))

        # Pre-cache Right, Left, and Hit-Flash variants so draw() NEVER allocates or mutates surfaces!
        pack = {"r": raw, "l": {}, "flash_r": {}, "flash_l": {}}
        for state_key, flist in raw.items():
            pack["l"][state_key] = [pygame.transform.flip(sp, True, False) for sp in flist]
            pack["flash_r"][state_key] = [white_flash_copy(sp) for sp in flist]
            pack["flash_l"][state_key] = [white_flash_copy(sp) for sp in pack["l"][state_key]]

        self.agent_cache[cache_key] = pack
        return pack

    def _build_enemies(self):
        enemies = {}

        def make_humanoid(vest_col, visor_col, helmet_col):
            frames_r = []
            for step in range(4):
                s = pygame.Surface((14, 21), pygame.SRCALPHA)
                bob = 1 if step in (1, 3) else 0
                pygame.draw.rect(s, helmet_col, (4, 1 + bob, 6, 5))
                pygame.draw.rect(s, visor_col, (7, 3 + bob, 3, 2))
                pygame.draw.rect(s, vest_col, (4, 6 + bob, 6, 8))
                off = (-1, 0, 1, 0)[step]
                pygame.draw.rect(s, (30, 34, 44), (4 + off, 14, 2, 7))
                pygame.draw.rect(s, (30, 34, 44), (8 - off, 14, 2, 7))
                frames_r.append(add_pixel_outline(s))
            frames_l = [pygame.transform.flip(f, True, False) for f in frames_r]
            return {
                "r": frames_r,
                "l": frames_l,
                "flash_r": [white_flash_copy(f) for f in frames_r],
                "flash_l": [white_flash_copy(f) for f in frames_l],
            }

        enemies["guard"] = make_humanoid((85, 44, 56), (255, 75, 85), (52, 56, 70))
        enemies["shield_guard"] = make_humanoid((44, 68, 118), (110, 215, 255), (34, 48, 86))
        enemies["sniper"] = make_humanoid((46, 82, 62), (130, 255, 95), (34, 52, 42))
        enemies["rpg_heavy"] = make_humanoid((135, 72, 36), (255, 190, 50), (82, 50, 32))

        drone_r = []
        for f in range(2):
            ds = pygame.Surface((16, 11), pygame.SRCALPHA)
            pygame.draw.ellipse(ds, (76, 88, 114), (2, 3, 12, 7))
            pygame.draw.circle(ds, (255, 58, 76), (8, 6), 2)
            wing_x = 1 if f == 0 else 2
            pygame.draw.line(ds, (0, 225, 255), (wing_x, 2), (5, 2))
            pygame.draw.line(ds, (0, 225, 255), (10, 2), (15 - wing_x, 2))
            drone_r.append(add_pixel_outline(ds))
        enemies["drone"] = {
            "r": drone_r,
            "l": drone_r,
            "flash_r": [white_flash_copy(f) for f in drone_r],
            "flash_l": [white_flash_copy(f) for f in drone_r],
        }

        ts = pygame.Surface((16, 13), pygame.SRCALPHA)
        pygame.draw.rect(ts, (82, 92, 114), (3, 0, 10, 5))
        pygame.draw.circle(ts, (52, 60, 78), (8, 7), 5)
        pygame.draw.circle(ts, (255, 65, 80), (8, 7), 2)
        t_out = [add_pixel_outline(ts)]
        enemies["turret"] = {"r": t_out, "l": t_out, "flash_r": [white_flash_copy(t_out[0])], "flash_l": [white_flash_copy(t_out[0])]}

        boss_r = []
        for f in range(2):
            bs = pygame.Surface((34, 36), pygame.SRCALPHA)
            pygame.draw.rect(bs, (64, 74, 98), (4, 3, 26, 24), border_radius=4)
            pygame.draw.rect(bs, (110, 126, 158), (7, 6, 20, 16), 2, border_radius=3)
            core_col = (255, 65, 88) if f == 0 else (255, 165, 55)
            pygame.draw.circle(bs, core_col, (17, 14), 5)
            pygame.draw.circle(bs, (255, 245, 230), (17, 14), 2)
            pygame.draw.rect(bs, (45, 52, 70), (6, 27, 7, 9))
            pygame.draw.rect(bs, (45, 52, 70), (21, 27, 7, 9))
            pygame.draw.rect(bs, (185, 55, 65), (1, 10, 4, 10))
            pygame.draw.rect(bs, (185, 55, 65), (29, 10, 4, 10))
            boss_r.append(add_pixel_outline(bs))
        boss_l = [pygame.transform.flip(f, True, False) for f in boss_r]
        enemies["boss"] = {
            "r": boss_r,
            "l": boss_l,
            "flash_r": [white_flash_copy(f) for f in boss_r],
            "flash_l": [white_flash_copy(f) for f in boss_l],
        }

        return enemies

    def _build_pickups(self):
        p = {}
        s = pygame.Surface((12, 11), pygame.SRCALPHA)
        pygame.draw.rect(s, (238, 244, 252), (1, 2, 10, 8), border_radius=2)
        pygame.draw.rect(s, (235, 42, 64), (5, 3, 2, 6))
        pygame.draw.rect(s, (235, 42, 64), (3, 5, 6, 2))
        p["medkit"] = add_pixel_outline(s)

        s = pygame.Surface((12, 12), pygame.SRCALPHA)
        pygame.draw.polygon(s, (65, 175, 255), [(6, 1), (11, 3), (10, 8), (6, 11), (2, 8), (1, 3)])
        pygame.draw.polygon(s, (215, 245, 255), [(6, 3), (9, 4), (8, 7), (6, 9), (4, 7), (3, 4)], 1)
        p["shield_kit"] = add_pixel_outline(s)

        s = pygame.Surface((10, 13), pygame.SRCALPHA)
        pygame.draw.rect(s, (255, 142, 32), (1, 3, 8, 9), border_radius=2)
        pygame.draw.rect(s, (255, 230, 95), (3, 5, 4, 4))
        pygame.draw.rect(s, (150, 160, 175), (3, 1, 4, 2))
        p["fuel"] = add_pixel_outline(s)

        s = pygame.Surface((16, 11), pygame.SRCALPHA)
        pygame.draw.ellipse(s, (220, 52, 68), (2, 2, 12, 7))
        pygame.draw.ellipse(s, (255, 215, 75), (5, 3, 6, 5))
        pygame.draw.line(s, (240, 248, 255), (0, 3), (3, 3))
        pygame.draw.line(s, (240, 248, 255), (13, 3), (15, 3))
        p["power"] = add_pixel_outline(s)

        if "chest" in self.cc0:
            p["weapon"] = add_pixel_outline(self.cc0["chest"])
        else:
            s = pygame.Surface((15, 11), pygame.SRCALPHA)
            pygame.draw.rect(s, (58, 74, 98), (1, 1, 13, 9), border_radius=2)
            pygame.draw.rect(s, (0, 228, 255), (2, 4, 11, 3))
            p["weapon"] = add_pixel_outline(s)

        s = pygame.Surface((12, 9), pygame.SRCALPHA)
        pygame.draw.rect(s, (255, 208, 56), (1, 1, 10, 7), border_radius=1)
        pygame.draw.rect(s, (30, 36, 52), (2, 3, 8, 2))
        p["keycard"] = add_pixel_outline(s)

        s = pygame.Surface((13, 16), pygame.SRCALPHA)
        pygame.draw.rect(s, (210, 44, 52), (1, 1, 11, 14), border_radius=2)
        pygame.draw.line(s, (255, 195, 65), (1, 5), (11, 5))
        pygame.draw.line(s, (255, 195, 65), (1, 10), (11, 10))
        p["barrel"] = add_pixel_outline(s)

        return p
