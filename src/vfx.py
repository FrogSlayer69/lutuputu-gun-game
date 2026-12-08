"""DaFluffyPotato-inspired pixel visual effects, polygon sparks, fire, casings, and additive glow."""
import math
import random
import pygame
from src.config import TILE_SIZE


class LightCache:
    """Caches low-res additive glow circles for fast 60 FPS dynamic 2D lighting."""

    def __init__(self):
        self._cache = {}

    def get(self, radius, color):
        r = max(4, min(72, int(radius // 2) * 2))
        key = (r, color[0] // 16, color[1] // 16, color[2] // 16)
        surf = self._cache.get(key)
        if surf is None:
            surf = pygame.Surface((r * 2, r * 2))
            surf.fill((0, 0, 0))
            steps = 5
            for i in range(steps, 0, -1):
                frac = i / steps
                cr = int(r * frac)
                intensity = ((1.0 - frac) ** 1.35 + 0.16) * 0.42
                c = (
                    min(255, int(color[0] * intensity)),
                    min(255, int(color[1] * intensity)),
                    min(255, int(color[2] * intensity)),
                )
                pygame.draw.circle(surf, c, (r, r), max(1, cr))
            self._cache[key] = surf
        return surf


class Spark:
    """DaFluffyPotato directional diamond polygon spark."""

    __slots__ = ("x", "y", "angle", "speed", "color", "scale", "gravity", "decay")

    def __init__(self, x, y, angle, speed, color=(255, 235, 160), scale=2.4, gravity=0.0, decay=11.0):
        self.x = x
        self.y = y
        self.angle = angle
        self.speed = speed
        self.color = color
        self.scale = scale
        self.gravity = gravity
        self.decay = decay

    def update(self, dt, solid_check=None):
        vx = math.cos(self.angle) * self.speed
        vy = math.sin(self.angle) * self.speed + self.gravity * dt
        if self.gravity != 0.0:
            self.angle = math.atan2(vy, vx)
            self.speed = math.hypot(vx, vy)
        nx = self.x + vx * dt
        ny = self.y + vy * dt
        if solid_check and solid_check(nx, ny):
            if solid_check(nx, self.y):
                vx = -vx * 0.65
            if solid_check(self.x, ny):
                vy = -vy * 0.65
            self.angle = math.atan2(vy, vx)
            self.speed *= 0.72
        else:
            self.x = nx
            self.y = ny
        self.speed -= self.decay * 14.0 * dt
        return self.speed > 8.0

    def draw(self, surf, cam_x, cam_y):
        sx = self.x - cam_x
        sy = self.y - cam_y
        spd = max(10.0, min(220.0, self.speed))
        s = self.scale * (0.4 + spd / 165.0)
        ca = math.cos(self.angle)
        sa = math.sin(self.angle)
        pts = [
            (sx + ca * s * 3.2, sy + sa * s * 3.2),
            (sx + math.cos(self.angle + math.pi * 0.5) * s * 0.65, sy + math.sin(self.angle + math.pi * 0.5) * s * 0.65),
            (sx - ca * s * 2.5, sy - sa * s * 2.5),
            (sx + math.cos(self.angle - math.pi * 0.5) * s * 0.65, sy + math.sin(self.angle - math.pi * 0.5) * s * 0.65),
        ]
        pygame.draw.polygon(surf, self.color, pts)


class PixelParticle:
    """Multi-purpose pixel square/circle particle for fire, smoke, blood, plasma, and dust."""

    __slots__ = ("x", "y", "vx", "vy", "life", "max_life", "size", "colors", "gravity", "drag", "glow")

    def __init__(self, x, y, vx, vy, life, size, colors, gravity=0.0, drag=1.5, glow=False):
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.life = life
        self.max_life = max(0.01, life)
        self.size = size
        self.colors = colors  # list of RGB tuples from birth -> death
        self.gravity = gravity
        self.drag = drag
        self.glow = glow

    def update(self, dt, solid_check=None):
        self.life -= dt
        if self.life <= 0:
            return False
        self.vy += self.gravity * dt
        damp = max(0.0, 1.0 - self.drag * dt)
        self.vx *= damp
        self.vy *= damp
        nx = self.x + self.vx * dt
        ny = self.y + self.vy * dt
        if solid_check and solid_check(nx, ny):
            if solid_check(nx, self.y):
                self.vx = -self.vx * 0.45
            else:
                self.x = nx
            if solid_check(self.x, ny):
                self.vy = -self.vy * 0.45
            else:
                self.y = ny
        else:
            self.x = nx
            self.y = ny
        return True

    def current_color(self):
        t = 1.0 - max(0.0, min(1.0, self.life / self.max_life))
        idx = min(len(self.colors) - 1, int(t * len(self.colors)))
        return self.colors[idx]

    def draw(self, surf, cam_x, cam_y, lights=None):
        t = max(0.0, self.life / self.max_life)
        r = max(1, int(self.size * (0.45 + 0.65 * t)))
        sx = int(self.x - cam_x)
        sy = int(self.y - cam_y)
        col = self.current_color()
        if r <= 1:
            surf.fill(col, (sx, sy, 2, 2))
        else:
            pygame.draw.circle(surf, col, (sx, sy), r)
        if self.glow and lights is not None and r >= 2:
            lights.append((sx, sy, r * 4 + 4, col))


class ShellCasing:
    """Bouncing ejected brass casing / shield shard."""

    __slots__ = ("x", "y", "vx", "vy", "life", "color", "w", "h")

    def __init__(self, x, y, vx, vy, color=(235, 190, 75), w=3, h=2, life=1.3):
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.life = life
        self.color = color
        self.w = w
        self.h = h

    def update(self, dt, solid_check=None):
        self.life -= dt
        if self.life <= 0:
            return False
        self.vy += 460.0 * dt
        nx = self.x + self.vx * dt
        ny = self.y + self.vy * dt
        if solid_check:
            if solid_check(nx, self.y):
                self.vx = -self.vx * 0.5
            else:
                self.x = nx
            if solid_check(self.x, ny):
                self.vy = -self.vy * 0.42
                self.vx *= 0.72
            else:
                self.y = ny
        else:
            self.x = nx
            self.y = ny
        return True

    def draw(self, surf, cam_x, cam_y):
        sx = int(self.x - cam_x)
        sy = int(self.y - cam_y)
        surf.fill(self.color, (sx, sy, self.w, self.h))


class Shockwave:
    """Expanding pixel ring shockwave."""

    __slots__ = ("x", "y", "radius", "max_radius", "speed", "color")

    def __init__(self, x, y, max_radius=44.0, speed=210.0, color=(255, 240, 190)):
        self.x = x
        self.y = y
        self.radius = 3.0
        self.max_radius = max_radius
        self.speed = speed
        self.color = color

    def update(self, dt):
        self.radius += self.speed * dt
        return self.radius < self.max_radius

    def draw(self, surf, cam_x, cam_y):
        t = 1.0 - (self.radius / self.max_radius)
        width = max(1, int(3.2 * t))
        pygame.draw.circle(surf, self.color, (int(self.x - cam_x), int(self.y - cam_y)), int(self.radius), width)


class LightningArc:
    """Jagged multi-segment Tesla / Rail beam visual."""

    __slots__ = ("points", "life", "max_life", "color")

    def __init__(self, x1, y1, x2, y2, color=(165, 130, 255), life=0.14, jitter=6.0):
        self.life = life
        self.max_life = life
        self.color = color
        dist = max(1.0, math.hypot(x2 - x1, y2 - y1))
        steps = max(3, min(14, int(dist // 12)))
        pts = [(x1, y1)]
        for i in range(1, steps):
            f = i / steps
            px = x1 + (x2 - x1) * f + random.uniform(-jitter, jitter)
            py = y1 + (y2 - y1) * f + random.uniform(-jitter, jitter)
            pts.append((px, py))
        pts.append((x2, y2))
        self.points = pts

    def update(self, dt):
        self.life -= dt
        return self.life > 0

    def draw(self, surf, cam_x, cam_y):
        shifted = [(int(px - cam_x), int(py - cam_y)) for px, py in self.points]
        if len(shifted) >= 2:
            pygame.draw.lines(surf, self.color, False, shifted, 2)
            pygame.draw.lines(surf, (245, 250, 255), False, shifted, 1)


class GhostTrail:
    """Translucent tinted silhouette afterimage for Dash, Chrono, and Double-Jump."""

    __slots__ = ("x", "y", "surf", "life", "max_life")

    def __init__(self, x, y, sprite_surf, tint=(0, 240, 255), life=0.22):
        self.x = x
        self.y = y
        self.life = life
        self.max_life = life
        ghost = sprite_surf.copy()
        ghost.fill(tint + (0,), special_flags=pygame.BLEND_RGB_MAX)
        self.surf = ghost

    def update(self, dt):
        self.life -= dt
        return self.life > 0

    def draw(self, surf, cam_x, cam_y):
        alpha = int(155 * max(0.0, self.life / self.max_life))
        self.surf.set_alpha(alpha)
        surf.blit(self.surf, (int(self.x - cam_x), int(self.y - cam_y)))


class FloatingText:
    """Crisp pixel combat/status popup."""

    __slots__ = ("x", "y", "vy", "text", "color", "life", "max_life")

    def __init__(self, x, y, text, color=(255, 240, 120), life=0.75):
        self.x = x
        self.y = y
        self.vy = -26.0
        self.text = text
        self.color = color
        self.life = life
        self.max_life = life

    def update(self, dt):
        self.life -= dt
        self.y += self.vy * dt
        self.vy *= 0.94
        return self.life > 0


class VFXManager:
    """Central high-performance DaFluffyPotato pixel VFX & screen-shake orchestrator."""

    FIRE_COLORS = [
        (255, 255, 225),
        (255, 230, 85),
        (255, 138, 28),
        (215, 45, 24),
        (64, 58, 68),
    ]
    SMOKE_COLORS = [
        (150, 155, 168),
        (105, 110, 124),
        (65, 68, 80),
        (38, 40, 50),
    ]

    def __init__(self, settings):
        self.settings = settings
        self.sparks = []
        self.particles = []
        self.casings = []
        self.shockwaves = []
        self.arcs = []
        self.ghosts = []
        self.texts = []
        self.lights = LightCache()
        self.frame_lights = []
        self.shake_trauma = 0.0
        self.hitstop = 0.0
        self.flash_alpha = 0.0
        self.flash_color = (255, 255, 255)

    def clear(self):
        self.sparks.clear()
        self.particles.clear()
        self.casings.clear()
        self.shockwaves.clear()
        self.arcs.clear()
        self.ghosts.clear()
        self.texts.clear()
        self.frame_lights.clear()
        self.shake_trauma = 0.0
        self.hitstop = 0.0
        self.flash_alpha = 0.0

    def add_shake(self, amount):
        if self.settings.screen_shake:
            self.shake_trauma = min(14.0, max(self.shake_trauma, amount))

    def add_light(self, sx, sy, radius, color):
        self.frame_lights.append((int(sx), int(sy), radius, color))

    def add_text(self, x, y, text, color=(255, 235, 110), life=0.8):
        if len(self.texts) < 40:
            self.texts.append(FloatingText(x, y, text, color, life))

    def emit_sparks(self, x, y, count, base_angle=0.0, spread=math.pi, speed_range=(90, 220), color=(255, 235, 150), scale=2.2, gravity=0.0):
        mult = 1.0 if self.settings.particles_high else 0.5
        n = max(1, int(count * mult))
        for _ in range(n):
            if len(self.sparks) > 260:
                break
            ang = base_angle + random.uniform(-spread, spread)
            spd = random.uniform(speed_range[0], speed_range[1])
            self.sparks.append(Spark(x, y, ang, spd, color=color, scale=scale, gravity=gravity))

    def emit_explosion(self, x, y, radius=38.0, color=(255, 150, 45)):
        self.add_shake(7.5)
        self.shockwaves.append(Shockwave(x, y, max_radius=radius * 1.35, speed=250.0, color=(255, 240, 185)))
        self.shockwaves.append(Shockwave(x, y, max_radius=radius * 0.85, speed=165.0, color=color))
        self.emit_sparks(x, y, 18, 0, math.pi, (110, 290), (255, 235, 130), scale=2.8, gravity=220.0)
        mult = 1.0 if self.settings.particles_high else 0.55
        for _ in range(int(22 * mult)):
            if len(self.particles) > 340:
                break
            ang = random.uniform(0, math.tau)
            spd = random.uniform(20, 145)
            self.particles.append(
                PixelParticle(
                    x + random.uniform(-4, 4),
                    y + random.uniform(-4, 4),
                    math.cos(ang) * spd,
                    math.sin(ang) * spd - 20.0,
                    random.uniform(0.28, 0.62),
                    random.uniform(3.0, 6.2),
                    self.FIRE_COLORS,
                    gravity=-35.0,
                    drag=3.0,
                    glow=True,
                )
            )
        for _ in range(int(8 * mult)):
            self.casings.append(
                ShellCasing(
                    x,
                    y,
                    random.uniform(-130, 130),
                    random.uniform(-190, -50),
                    color=random.choice([(95, 100, 112), (255, 135, 45), (55, 60, 72)]),
                    w=3,
                    h=3,
                    life=0.95,
                )
            )

    def emit_muzzle(self, x, y, angle, color=(255, 230, 130), casing=True, facing=1):
        self.emit_sparks(x, y, 4, angle, 0.42, (85, 175), color, scale=1.8)
        if casing and len(self.casings) < 120:
            self.casings.append(
                ShellCasing(
                    x - facing * 4,
                    y - 2,
                    -facing * random.uniform(35, 85),
                    random.uniform(-135, -75),
                )
            )

    def emit_jetpack(self, x, y):
        if len(self.particles) < 340:
            self.particles.append(
                PixelParticle(
                    x + random.uniform(-2.0, 2.0),
                    y,
                    random.uniform(-22, 22),
                    random.uniform(65, 135),
                    random.uniform(0.16, 0.30),
                    random.uniform(2.2, 4.0),
                    self.FIRE_COLORS,
                    gravity=-15.0,
                    drag=2.2,
                    glow=True,
                )
            )

    def emit_blood_or_hit(self, x, y, color=(255, 65, 85), count=7):
        self.emit_sparks(x, y, max(3, count // 2), 0, math.pi, (65, 165), color, scale=1.9, gravity=260.0)
        for _ in range(count):
            if len(self.particles) > 340:
                break
            ang = random.uniform(0, math.tau)
            spd = random.uniform(30, 115)
            self.particles.append(
                PixelParticle(
                    x,
                    y,
                    math.cos(ang) * spd,
                    math.sin(ang) * spd - 25.0,
                    random.uniform(0.22, 0.45),
                    random.uniform(1.8, 3.0),
                    [color, (165, 28, 46), (85, 18, 30)],
                    gravity=320.0,
                    drag=2.0,
                    glow=False,
                )
            )

    def update(self, dt, solid_check=None):
        if self.hitstop > 0:
            self.hitstop = max(0.0, self.hitstop - dt)
        if self.shake_trauma > 0:
            self.shake_trauma = max(0.0, self.shake_trauma - 26.0 * dt)
        if self.flash_alpha > 0:
            self.flash_alpha = max(0.0, self.flash_alpha - 420.0 * dt)

        self.sparks = [s for s in self.sparks if s.update(dt, solid_check)]
        self.particles = [p for p in self.particles if p.update(dt, solid_check)]
        self.casings = [c for c in self.casings if c.update(dt, solid_check)]
        self.shockwaves = [w for w in self.shockwaves if w.update(dt)]
        self.arcs = [a for a in self.arcs if a.update(dt)]
        self.ghosts = [g for g in self.ghosts if g.update(dt)]
        self.texts = [t for t in self.texts if t.update(dt)]

    def get_shake_offset(self):
        if self.shake_trauma <= 0.1 or not self.settings.screen_shake:
            return (0, 0)
        s = self.shake_trauma
        return (int(random.uniform(-s, s)), int(random.uniform(-s, s)))

    def draw_back(self, surf, cam_x, cam_y):
        for g in self.ghosts:
            g.draw(surf, cam_x, cam_y)
        for c in self.casings:
            c.draw(surf, cam_x, cam_y)

    def draw_front(self, surf, cam_x, cam_y, font_fn):
        for p in self.particles:
            p.draw(surf, cam_x, cam_y, self.frame_lights)
        for w in self.shockwaves:
            w.draw(surf, cam_x, cam_y)
        for a in self.arcs:
            a.draw(surf, cam_x, cam_y)
        for s in self.sparks:
            s.draw(surf, cam_x, cam_y)

        # Render accumulated additive glow lights
        for lx, ly, rad, col in self.frame_lights:
            if -72 <= lx <= surf.get_width() + 72 and -72 <= ly <= surf.get_height() + 72:
                lsurf = self.lights.get(rad, col)
                surf.blit(lsurf, (lx - lsurf.get_width() // 2, ly - lsurf.get_height() // 2), special_flags=pygame.BLEND_RGB_ADD)
        self.frame_lights.clear()

        for t in self.texts:
            font_fn(surf, t.text, int(t.x - cam_x), int(t.y - cam_y), t.color, center=True)

        if self.flash_alpha > 1.0:
            ov = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
            ov.fill((*self.flash_color, min(160, int(self.flash_alpha))))
            surf.blit(ov, (0, 0))
