"""Procedural pixel-art sprites, outlines, Minecraft hearts, weapons, tiles, and crisp text."""
import math
import pygame
from src.config import TILE_SIZE


def add_pixel_outline(surf, outline_color=(10, 12, 20)):
    """DaFluffyPotato 1px crisp dark pixel outline around any colorkey/SRCALPHA sprite."""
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
    """Generates and caches all crisp pixel-art sprites, fonts, hearts, shields, guns, and tiles."""

    # 9x9 Minecraft pixel heart template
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
        self.font_sm = pygame.font.SysFont("consolas,couriernew,monospace", 10, bold=True)
        self.font_md = pygame.font.SysFont("consolas,couriernew,monospace", 13, bold=True)
        self.font_lg = pygame.font.SysFont("consolas,couriernew,monospace", 20, bold=True)
        self.font_xl = pygame.font.SysFont("consolas,couriernew,monospace", 28, bold=True)
        self._text_cache = {}

        self.hearts = self._build_hearts()
        self.tiles = self._build_tiles()
        self.shields = self._build_shields()
        self.guns = self._build_guns()
        self._gun_rot_cache = {}
        self._flash_cache = {}
        self._bg_cache = {}
        self.agent_cache = {}
        self.enemy_sprites = self._build_enemies()
        self.pickups = self._build_pickups()

    def get_rotated_gun(self, wid, aim_angle_rad, facing):
        """Quantized 5-degree cached weapon rotation to eliminate per-frame Surface allocations."""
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

    def get_flash_sprite(self, surf):
        """Cached white hit-flash silhouette sprite."""
        key = id(surf)
        res = self._flash_cache.get(key)
        if res is None:
            if len(self._flash_cache) > 256:
                self._flash_cache.clear()
            res = white_flash_copy(surf)
            self._flash_cache[key] = res
        return res

    def get_parallax_strip(self, theme, height=270):
        """Pre-baked seamless parallax background strip for fast 2-blit room backgrounds."""
        surf = self._bg_cache.get(theme)
        if surf is not None:
            return surf
        if theme == "rooftop":
            w = 560
            surf = pygame.Surface((w, height))
            surf.fill((14, 18, 34))
            for i in range(10):
                bx = i * 56 + 6
                bh = 78 + (i * 37) % 96
                by = height - bh
                pygame.draw.rect(surf, (22, 29, 52), (bx, by, 42, bh))
                for wy in range(by + 8, height - 12, 12):
                    for wx in range(bx + 6, bx + 34, 10):
                        if (wx + wy + i) % 3 != 0:
                            surf.fill((255, 215, 110) if (wx + i) % 5 == 0 else (75, 145, 215), (wx, wy, 4, 5))
        elif theme == "vault":
            w = 512
            surf = pygame.Surface((w, height))
            surf.fill((12, 16, 26))
            for gx in range(0, w, 64):
                pygame.draw.rect(surf, (20, 27, 42), (gx + 8, 24, 36, height - 36))
                pygame.draw.rect(surf, (34, 46, 70), (gx + 8, 24, 36, height - 36), 1)
                for ly in range(36, height - 28, 16):
                    on = ((gx + ly) // 16) % 2 == 0
                    surf.fill((0, 220, 248) if on else (35, 65, 90), (gx + 14, ly, 8, 3))
                    surf.fill((255, 75, 95) if not on else (45, 75, 95), (gx + 28, ly, 6, 3))
        else:
            w = 504
            surf = pygame.Surface((w, height))
            surf.fill((15, 19, 30))
            for gx in range(0, w, 72):
                pygame.draw.rect(surf, (23, 29, 45), (gx, 0, 22, height))
                pygame.draw.line(surf, (35, 44, 66), (gx + 21, 0), (gx + 21, height))
                pygame.draw.rect(surf, (175, 225, 255), (gx + 28, 18, 22, 3))
        self._bg_cache[theme] = surf
        return surf

    def draw_text(self, surf, text, x, y, color=(245, 248, 255), size="sm", center=False, right=False, shadow=True):
        key = (text, color, size, shadow)
        rendered = self._text_cache.get(key)
        if rendered is None:
            if len(self._text_cache) > 900:
                self._text_cache.clear()
            fnt = {
                "sm": self.font_sm,
                "md": self.font_md,
                "lg": self.font_lg,
                "xl": self.font_xl,
            }.get(size, self.font_sm)
            fg = fnt.render(str(text), False, color)
            if shadow:
                bg = fnt.render(str(text), False, (8, 10, 18))
                box = pygame.Surface((fg.get_width() + 2, fg.get_height() + 2), pygame.SRCALPHA)
                box.blit(bg, (1, 2))
                box.blit(bg, (2, 1))
                box.blit(fg, (0, 0))
                rendered = box
            else:
                rendered = fg
            self._text_cache[key] = rendered

        rx = x
        ry = y
        if center:
            rx = x - rendered.get_width() // 2
            ry = y - rendered.get_height() // 2
        elif right:
            rx = x - rendered.get_width()
        surf.blit(rendered, (int(rx), int(ry)))
        return rendered.get_size()

    def _build_hearts(self):
        """Build Minecraft-style full, half, empty, and white-flash pixel hearts (9x9)."""
        full = pygame.Surface((9, 9), pygame.SRCALPHA)
        half = pygame.Surface((9, 9), pygame.SRCALPHA)
        empty = pygame.Surface((9, 9), pygame.SRCALPHA)
        flash = pygame.Surface((9, 9), pygame.SRCALPHA)

        border = (18, 12, 20)
        border_flash = (255, 255, 255)
        red = (238, 36, 58)
        hi = (255, 190, 205)
        dark = (54, 24, 34)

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
                    if x <= 4:
                        half.set_at((x, y), col)
                    else:
                        half.set_at((x, y), dark)
        return {"full": full, "half": half, "empty": empty, "flash": flash}

    def _build_tiles(self):
        """Build 16x16 MI3 tactical facility & Contra base tiles."""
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
        pygame.draw.line(t2, (16, 20, 30), (0, 5), (15, 5))
        tiles[2] = t2

        # 3: Air Duct / Vent Frame (Solid ceiling/wall metallic duct)
        t3 = pygame.Surface((TILE_SIZE, TILE_SIZE))
        t3.fill((58, 72, 92))
        pygame.draw.rect(t3, (88, 108, 132), (1, 1, 14, 14), 1)
        for y in (4, 7, 10, 13):
            pygame.draw.line(t3, (34, 43, 58), (3, y), (12, y))
        tiles[3] = t3

        # 4: Hazard Spikes / Electrified Floor Grate
        t4 = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pygame.draw.rect(t4, (45, 25, 35), (0, 12, 16, 4))
        for x in (0, 4, 8, 12):
            pygame.draw.polygon(t4, (255, 62, 85), [(x, 12), (x + 2, 4), (x + 4, 12)])
            pygame.draw.line(t4, (255, 205, 210), (x + 2, 5), (x + 2, 9))
        tiles[4] = t4

        # 5: Reinforced Brick / Bunker Exterior
        t5 = pygame.Surface((TILE_SIZE, TILE_SIZE))
        t5.fill((62, 52, 58))
        pygame.draw.line(t5, (38, 30, 36), (0, 7), (15, 7))
        pygame.draw.line(t5, (38, 30, 36), (0, 15), (15, 15))
        pygame.draw.line(t5, (38, 30, 36), (8, 0), (8, 7))
        pygame.draw.line(t5, (38, 30, 36), (4, 8), (4, 15))
        pygame.draw.line(t5, (86, 72, 80), (0, 0), (15, 0))
        tiles[5] = t5

        return tiles

    def _build_shields(self):
        """Build Police Riot Shield sprites (pristine, cracked, critical) facing right."""
        states = {}
        for state_name in ("ok", "cracked", "critical"):
            s = pygame.Surface((10, 22), pygame.SRCALPHA)
            # Ballistic curved riot shield body
            pygame.draw.rect(s, (35, 68, 125), (1, 1, 7, 20), border_radius=2)
            pygame.draw.rect(s, (90, 175, 255), (2, 2, 5, 18), 1, border_radius=2)
            # Armored polycarbonate visor window
            pygame.draw.rect(s, (185, 240, 255), (3, 4, 4, 5))
            # White POLICE band across center
            pygame.draw.rect(s, (240, 246, 255), (2, 11, 5, 3))
            s.set_at((3, 12), (20, 40, 90))
            s.set_at((5, 12), (20, 40, 90))
            if state_name in ("cracked", "critical"):
                pygame.draw.line(s, (235, 248, 255), (2, 5), (6, 9))
                pygame.draw.line(s, (235, 248, 255), (5, 14), (2, 18))
            if state_name == "critical":
                pygame.draw.line(s, (255, 120, 140), (6, 3), (2, 11))
                pygame.draw.line(s, (255, 255, 255), (3, 9), (7, 16))
            states[state_name] = add_pixel_outline(s)
        return states

    def _build_guns(self):
        """Build right-facing pixel gun sprites ready for 360/8-way rotation."""
        guns = {}

        def finish(surf):
            return add_pixel_outline(surf)

        # Pistol
        s = pygame.Surface((11, 7), pygame.SRCALPHA)
        pygame.draw.rect(s, (165, 178, 198), (3, 1, 7, 3))
        pygame.draw.rect(s, (75, 85, 102), (3, 3, 2, 3))
        s.set_at((9, 1), (255, 230, 110))
        guns["pistol"] = finish(s)

        # Carbine
        s = pygame.Surface((16, 8), pygame.SRCALPHA)
        pygame.draw.rect(s, (65, 78, 98), (1, 2, 11, 3))
        pygame.draw.rect(s, (150, 175, 205), (5, 1, 9, 2))
        pygame.draw.rect(s, (0, 225, 255), (7, 2, 4, 1))
        pygame.draw.rect(s, (55, 62, 78), (7, 4, 2, 3))
        pygame.draw.line(s, (200, 220, 240), (13, 2), (15, 2))
        guns["carbine"] = finish(s)

        # Shotgun
        s = pygame.Surface((16, 8), pygame.SRCALPHA)
        pygame.draw.rect(s, (125, 78, 44), (1, 3, 5, 3))
        pygame.draw.rect(s, (155, 165, 180), (5, 2, 10, 2))
        pygame.draw.rect(s, (95, 105, 120), (6, 4, 6, 2))
        guns["shotgun"] = finish(s)

        # Flamethrower
        s = pygame.Surface((17, 9), pygame.SRCALPHA)
        pygame.draw.rect(s, (210, 68, 32), (1, 3, 6, 4))  # fuel canister
        pygame.draw.rect(s, (130, 140, 156), (6, 2, 8, 3))
        pygame.draw.rect(s, (255, 165, 40), (14, 1, 2, 4))  # igniter nozzle
        guns["flamethrower"] = finish(s)

        # RPG-7
        s = pygame.Surface((19, 9), pygame.SRCALPHA)
        pygame.draw.rect(s, (92, 112, 76), (0, 3, 14, 3))
        pygame.draw.polygon(s, (220, 72, 48), [(13, 2), (18, 4), (13, 6)])  # warhead cone
        pygame.draw.rect(s, (120, 82, 48), (5, 5, 2, 3))
        guns["rpg"] = finish(s)

        # Hyper Railgun
        s = pygame.Surface((19, 8), pygame.SRCALPHA)
        pygame.draw.rect(s, (48, 62, 88), (1, 2, 16, 4))
        pygame.draw.line(s, (0, 255, 240), (4, 3), (17, 3))
        for cx in (6, 10, 14):
            pygame.draw.line(s, (190, 250, 255), (cx, 1), (cx, 6))
        guns["railgun"] = finish(s)

        # Tesla Arc Gun
        s = pygame.Surface((16, 9), pygame.SRCALPHA)
        pygame.draw.rect(s, (72, 58, 115), (2, 2, 10, 4))
        pygame.draw.circle(s, (185, 135, 255), (13, 4), 2)
        s.set_at((13, 4), (255, 255, 255))
        guns["tesla"] = finish(s)

        # Vulcan Minigun
        s = pygame.Surface((18, 10), pygame.SRCALPHA)
        pygame.draw.rect(s, (78, 86, 102), (1, 2, 7, 6))
        for by in (2, 4, 6):
            pygame.draw.line(s, (185, 198, 216), (8, by), (16, by))
        pygame.draw.rect(s, (245, 195, 65), (12, 2, 2, 5))
        guns["minigun"] = finish(s)

        # Plasma Thumper
        s = pygame.Surface((15, 9), pygame.SRCALPHA)
        pygame.draw.rect(s, (58, 85, 76), (2, 2, 8, 5))
        pygame.draw.rect(s, (80, 255, 150), (9, 2, 5, 4))
        guns["plasma"] = finish(s)

        return guns

    def get_agent_frames(self, team_color):
        """Generate/cache animated pixel-art Contra x MI3 Spy Agent frames for a color."""
        if team_color in self.agent_cache:
            return self.agent_cache[team_color]

        dark_suit = (32, 38, 54)
        mid_suit = (52, 62, 86)
        skin = (238, 192, 154)
        jetpack_col = (120, 132, 152)

        frames = {"idle": [], "run": [], "jump": [], "crawl": []}

        # Standing / Running frames (14x22 base -> 16x24 outlined)
        for step in range(4):
            s = pygame.Surface((14, 22), pygame.SRCALPHA)
            bob = 1 if step in (1, 3) else 0
            # Jetpack on back
            pygame.draw.rect(s, jetpack_col, (1, 7 + bob, 3, 7))
            s.set_at((2, 14 + bob), (255, 140, 40))
            # Head + Spy Visor + Contra Headband
            pygame.draw.rect(s, skin, (4, 1 + bob, 6, 5))
            pygame.draw.rect(s, team_color, (4, 1 + bob, 6, 2))  # headband
            # Fluttering Contra headband tail
            tail_y = 2 + bob + (1 if step % 2 else 0)
            pygame.draw.line(s, team_color, (1, tail_y), (3, 1 + bob))
            # Glowing MI3 spy goggles
            pygame.draw.rect(s, (20, 26, 38), (6, 3 + bob, 4, 2))
            s.set_at((8, 3 + bob), team_color)
            s.set_at((9, 3 + bob), (235, 255, 255))
            # Tactical vest torso
            pygame.draw.rect(s, dark_suit, (4, 6 + bob, 6, 8))
            pygame.draw.rect(s, mid_suit, (5, 7 + bob, 4, 5))
            pygame.draw.line(s, team_color, (5, 9 + bob), (8, 9 + bob))
            # Legs
            if step == 0:
                pygame.draw.rect(s, dark_suit, (4, 14, 2, 7))
                pygame.draw.rect(s, dark_suit, (8, 14, 2, 7))
            elif step == 1:
                pygame.draw.rect(s, dark_suit, (3, 14, 3, 6))
                pygame.draw.rect(s, dark_suit, (8, 14, 3, 7))
            elif step == 2:
                pygame.draw.rect(s, dark_suit, (5, 14, 2, 7))
                pygame.draw.rect(s, dark_suit, (7, 14, 2, 7))
            else:
                pygame.draw.rect(s, dark_suit, (8, 14, 3, 6))
                pygame.draw.rect(s, dark_suit, (3, 14, 3, 7))
            outlined = add_pixel_outline(s)
            frames["run"].append(outlined)
            if step == 0:
                frames["idle"].append(outlined)

        # Contra Somersault Jump frames (4 rotations of tucked ball)
        ball = pygame.Surface((14, 14), pygame.SRCALPHA)
        pygame.draw.circle(ball, dark_suit, (7, 7), 5)
        pygame.draw.circle(ball, mid_suit, (7, 7), 3)
        pygame.draw.line(ball, team_color, (3, 5), (11, 5), 2)
        ball.set_at((9, 6), (240, 255, 255))
        ball_out = add_pixel_outline(ball)
        for rot in (0, -90, -180, -270):
            frames["jump"].append(pygame.transform.rotate(ball_out, rot))

        # MI3 Prone Crawl frames (20x10 base -> 22x12 outlined, low profile fits 1-tile high vents!)
        for cstep in range(2):
            cs = pygame.Surface((20, 9), pygame.SRCALPHA)
            # Jetpack flat on back
            pygame.draw.rect(cs, jetpack_col, (6, 1, 6, 2))
            # Legs stretched back
            leg_off = 1 if cstep == 1 else 0
            pygame.draw.rect(cs, dark_suit, (1 + leg_off, 4, 7, 3))
            # Tactical torso horizontal
            pygame.draw.rect(cs, dark_suit, (7, 3, 7, 5))
            pygame.draw.line(cs, team_color, (8, 5), (12, 5))
            # Head low forward with spy visor
            pygame.draw.rect(cs, skin, (14, 2, 5, 5))
            pygame.draw.rect(cs, team_color, (13, 2, 6, 2))
            cs.set_at((17, 4), team_color)
            cs.set_at((18, 4), (240, 255, 255))
            frames["crawl"].append(add_pixel_outline(cs))

        self.agent_cache[team_color] = frames
        return frames

    def _build_enemies(self):
        """Build sprites for Guards, Shield Enforcers, Snipers, Drones, Turrets, RPG Heavies, and Bosses."""
        enemies = {}

        def make_humanoid(vest_col, visor_col, helmet_col):
            frames = []
            for step in range(2):
                s = pygame.Surface((14, 22), pygame.SRCALPHA)
                pygame.draw.rect(s, helmet_col, (4, 1, 6, 5))
                pygame.draw.rect(s, visor_col, (7, 3, 3, 2))
                pygame.draw.rect(s, vest_col, (4, 6, 6, 8))
                off = 1 if step == 1 else 0
                pygame.draw.rect(s, (30, 34, 44), (4 - off, 14, 2, 7))
                pygame.draw.rect(s, (30, 34, 44), (8 + off, 14, 2, 7))
                frames.append(add_pixel_outline(s))
            return frames

        enemies["guard"] = make_humanoid((75, 42, 52), (255, 70, 80), (48, 52, 64))
        enemies["shield_guard"] = make_humanoid((42, 65, 110), (110, 210, 255), (32, 46, 82))
        enemies["sniper"] = make_humanoid((45, 72, 58), (120, 255, 95), (34, 48, 40))
        enemies["rpg_heavy"] = make_humanoid((125, 68, 35), (255, 185, 50), (78, 48, 30))

        # Flying Hover Drone
        drone_frames = []
        for f in range(2):
            ds = pygame.Surface((16, 12), pygame.SRCALPHA)
            pygame.draw.ellipse(ds, (72, 84, 108), (2, 3, 12, 7))
            pygame.draw.circle(ds, (255, 58, 76), (8, 6), 2)
            ds.set_at((8, 6), (255, 230, 230))
            wing_x = 1 if f == 0 else 2
            pygame.draw.line(ds, (0, 225, 255), (wing_x, 2), (5, 2))
            pygame.draw.line(ds, (0, 225, 255), (10, 2), (15 - wing_x, 2))
            drone_frames.append(add_pixel_outline(ds))
        enemies["drone"] = drone_frames

        # Ceiling / Wall Auto-Turret
        ts = pygame.Surface((16, 14), pygame.SRCALPHA)
        pygame.draw.rect(ts, (82, 92, 114), (3, 0, 10, 5))
        pygame.draw.circle(ts, (52, 60, 78), (8, 7), 5)
        pygame.draw.circle(ts, (255, 65, 80), (8, 7), 2)
        enemies["turret"] = [add_pixel_outline(ts)]

        # Boss Armored Mech Core
        boss_frames = []
        for f in range(2):
            bs = pygame.Surface((34, 38), pygame.SRCALPHA)
            pygame.draw.rect(bs, (64, 74, 98), (4, 4, 26, 24), border_radius=4)
            pygame.draw.rect(bs, (110, 126, 158), (7, 7, 20, 16), 2, border_radius=3)
            core_col = (255, 65, 88) if f == 0 else (255, 165, 55)
            pygame.draw.circle(bs, core_col, (17, 15), 5)
            pygame.draw.circle(bs, (255, 245, 230), (17, 15), 2)
            # Mech legs / thrusters
            pygame.draw.rect(bs, (45, 52, 70), (6, 28, 7, 9))
            pygame.draw.rect(bs, (45, 52, 70), (21, 28, 7, 9))
            pygame.draw.rect(bs, (185, 55, 65), (1, 11, 4, 10))
            pygame.draw.rect(bs, (185, 55, 65), (29, 11, 4, 10))
            boss_frames.append(add_pixel_outline(bs))
        enemies["boss"] = boss_frames

        return enemies

    def _build_pickups(self):
        """Build glowing Contra capsules, weapon crates, medkits, shield kits, fuel pods, and keycards."""
        p = {}

        # Medkit (restores Minecraft hearts)
        s = pygame.Surface((12, 11), pygame.SRCALPHA)
        pygame.draw.rect(s, (238, 244, 252), (1, 2, 10, 8), border_radius=2)
        pygame.draw.rect(s, (235, 42, 64), (5, 3, 2, 6))
        pygame.draw.rect(s, (235, 42, 64), (3, 5, 6, 2))
        p["medkit"] = add_pixel_outline(s)

        # Shield Repair Kit
        s = pygame.Surface((12, 12), pygame.SRCALPHA)
        pygame.draw.polygon(s, (65, 175, 255), [(6, 1), (11, 3), (10, 8), (6, 11), (2, 8), (1, 3)])
        pygame.draw.polygon(s, (215, 245, 255), [(6, 3), (9, 4), (8, 7), (6, 9), (4, 7), (3, 4)], 1)
        p["shield_kit"] = add_pixel_outline(s)

        # Jetpack Fuel Canister
        s = pygame.Surface((10, 13), pygame.SRCALPHA)
        pygame.draw.rect(s, (255, 142, 32), (1, 3, 8, 9), border_radius=2)
        pygame.draw.rect(s, (255, 230, 95), (3, 5, 4, 4))
        pygame.draw.rect(s, (150, 160, 175), (3, 1, 4, 2))
        p["fuel"] = add_pixel_outline(s)

        # Contra Winged Power Capsule
        s = pygame.Surface((16, 11), pygame.SRCALPHA)
        pygame.draw.ellipse(s, (220, 52, 68), (2, 2, 12, 7))
        pygame.draw.ellipse(s, (255, 215, 75), (5, 3, 6, 5))
        pygame.draw.line(s, (240, 248, 255), (0, 3), (3, 3))
        pygame.draw.line(s, (240, 248, 255), (13, 3), (15, 3))
        p["power"] = add_pixel_outline(s)

        # Weapon Crate
        s = pygame.Surface((15, 11), pygame.SRCALPHA)
        pygame.draw.rect(s, (58, 74, 98), (1, 1, 13, 9), border_radius=2)
        pygame.draw.rect(s, (0, 228, 255), (2, 4, 11, 3))
        p["weapon"] = add_pixel_outline(s)

        # IMF Security Keycard
        s = pygame.Surface((12, 9), pygame.SRCALPHA)
        pygame.draw.rect(s, (255, 208, 56), (1, 1, 10, 7), border_radius=1)
        pygame.draw.rect(s, (30, 36, 52), (2, 3, 8, 2))
        p["keycard"] = add_pixel_outline(s)

        # Explosive Red Barrel
        s = pygame.Surface((13, 16), pygame.SRCALPHA)
        pygame.draw.rect(s, (210, 44, 52), (1, 1, 11, 14), border_radius=2)
        pygame.draw.line(s, (255, 195, 65), (1, 5), (11, 5))
        pygame.draw.line(s, (255, 195, 65), (1, 10), (11, 10))
        p["barrel"] = add_pixel_outline(s)

        return p
