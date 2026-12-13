"""Clean, high-clarity DaFluffyPotato-style pixel VFX (crisp micro-sparks, subtle glow, zero screen clutter!)."""
import math
import random
import pygame


class LightCache:
    """Subtle low-intensity additive glow accents that never wash out gameplay readability."""

    def __init__(self):
        self._cache = {}

    def get(self, radius, color):
        r = max(3, min(28, int(radius // 2) * 2))
        key = (r, color[0] // 24, color[1] // 24, color[2] // 24)
        surf = self._cache.get(key)
        if surf is None:
            surf = pygame.Surface((r * 2, r * 2))
            surf.fill((0, 0, 0))
            steps = 3
            for i in range(steps, 0, -1):
                frac = i / steps
                cr = int(r * frac)
                intensity = ((1.0 - frac) ** 1.5 + 0.12) * 0.18
                c = (
                    min(255, int(color[0] * intensity)),
                    min(255, int(color[1] * intensity)),
                    min(255, int(color[2] * intensity)),
                )
                pygame.draw.circle(surf, c, (r, r), max(1, cr))
            self._cache[key] = surf
        return surf


class Spark:
    """Crisp thin directional diamond needle spark."""

    __slots__ = ("x", "y", "angle", "speed", "color", "scale", "gravity", "decay")

    def __init__(self, x, y, angle, speed, color=(255, 235, 160), scale=1.4, gravity=0.0, decay=15.0):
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
            self.speed *= 0.45
        else:
            self.x = nx
            self.y = ny
        self.speed -= self.decay * 16.0 * dt
        return self.speed > 14.0

    def draw(self, surf, cam_x, cam_y):
        sx = self.x - cam_x
        sy = self.y - cam_y
        spd = max(14.0, min(190.0, self.speed))
        s = self.scale * (0.35 + spd / 190.0)
        ca = math.cos(self.angle)
        sa = math.sin(self.angle)
        pts = [
            (sx + ca * s * 2.8, sy + sa * s * 2.8),
            (sx + math.cos(self.angle + math.pi * 0.5) * s * 0.5, sy + math.sin(self.angle + math.pi * 0.5) * s * 0.5),
            (sx - ca * s * 2.0, sy - sa * s * 2.0),
            (sx + math.cos(self.angle - math.pi * 0.5) * s * 0.5, sy + math.sin(self.angle - math.pi * 0.5) * s * 0.5),
        ]
        pygame.draw.polygon(surf, self.color, pts)


class PixelParticle:
    """Compact pixel particle for thruster exhaust & explosions — never blocks sightlines."""

    __slots__ = ("x", "y", "vx", "vy", "life", "max_life", "size", "colors", "gravity", "drag", "glow")

    def __init__(self, x, y, vx, vy, life, size, colors, gravity=0.0, drag=2.0, glow=False):
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.life = life
        self.max_life = max(0.01, life)
        self.size = size
        self.colors = colors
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
            return False
        self.x = nx
        self.y = ny
        return True

    def draw(self, surf, cam_x, cam_y, lights=None):
        t = max(0.0, self.life / self.max_life)
        r = max(1, int(self.size * (0.4 + 0.6 * t)))
        sx = int(self.x - cam_x)
        sy = int(self.y - cam_y)
        idx = min(len(self.colors) - 1, int((1.0 - t) * len(self.colors)))
        col = self.colors[idx]
        if r <= 1:
            surf.fill(col, (sx, sy, 2, 2))
        else:
            pygame.draw.circle(surf, col, (sx, sy), r)


class WoodSplinter:
    """Small rotating wood fragments that kick out and tumble after a crate breaks."""

    __slots__ = ("x", "y", "vx", "vy", "angle", "spin", "w", "h", "color", "life", "max_life")

    def __init__(self, x, y, vx, vy, angle, spin, w, h, color, life):
        self.x, self.y = float(x), float(y)
        self.vx, self.vy = float(vx), float(vy)
        self.angle, self.spin = float(angle), float(spin)
        self.w, self.h = float(w), float(h)
        self.color = color
        self.life = self.max_life = float(life)

    def update(self, dt, solid_check=None):
        self.life -= dt
        if self.life <= 0.0:
            return False
        self.vy += 430.0 * dt
        nx, ny = self.x + self.vx * dt, self.y + self.vy * dt
        if solid_check and solid_check(nx, self.y):
            self.vx = -self.vx * 0.38
            self.spin *= 0.72
        else:
            self.x = nx
        if solid_check and solid_check(self.x, ny):
            if self.vy > 34.0:
                self.vy = -self.vy * 0.30
                self.vx *= 0.72
            if abs(self.vy) < 38.0:
                self.vy = 0.0
                self.spin *= 0.55
        else:
            self.y = ny
        self.angle += self.spin * dt
        self.vx *= max(0.0, 1.0 - 0.35 * dt)
        self.spin *= max(0.0, 1.0 - 0.45 * dt)
        return True

    def draw(self, surf, cam_x, cam_y):
        if self.life < 0.10 and int(self.life * 90) % 2:
            return
        cx, cy = self.x - cam_x, self.y - cam_y
        ca, sa = math.cos(self.angle), math.sin(self.angle)
        hw, hh = self.w * 0.5, self.h * 0.5
        local = [(-hw, -hh * 0.7), (hw * 0.42, -hh), (hw, -hh * 0.1), (hw * 0.68, hh), (-hw * 0.72, hh * 0.7)]
        points = [(int(cx + px * ca - py * sa), int(cy + px * sa + py * ca)) for px, py in local]
        pygame.draw.polygon(surf, (55, 38, 27), points)
        pygame.draw.polygon(surf, self.color, points, 0)
        if len(points) >= 3:
            pygame.draw.line(surf, (224, 176, 112), points[0], points[1], 1)


class ShellCasing:
    """Tiny bouncing brass shell casing."""

    __slots__ = ("x", "y", "vx", "vy", "life", "color", "w", "h")

    def __init__(self, x, y, vx, vy, color=(235, 190, 75), w=2, h=1, life=0.75):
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
                self.vx = -self.vx * 0.45
            else:
                self.x = nx
            if solid_check(self.x, ny):
                self.vy = -self.vy * 0.35
                self.vx *= 0.7
            else:
                self.y = ny
        else:
            self.x = nx
            self.y = ny
        return True

    def draw(self, surf, cam_x, cam_y):
        surf.fill(self.color, (int(self.x - cam_x), int(self.y - cam_y), self.w, self.h))


class Shockwave:
    """Thin, clean 1-2px expanding ring shockwave."""

    __slots__ = ("x", "y", "radius", "max_radius", "speed", "color")

    def __init__(self, x, y, max_radius=32.0, speed=230.0, color=(255, 240, 190)):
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
        width = 2 if t > 0.55 else 1
        pygame.draw.circle(surf, self.color, (int(self.x - cam_x), int(self.y - cam_y)), int(self.radius), width)


class LightningArc:
    """Crisp Tesla / Rail beam visual."""

    __slots__ = ("points", "life", "max_life", "color")

    def __init__(self, x1, y1, x2, y2, color=(165, 130, 255), life=0.12, jitter=4.5):
        self.life = life
        self.max_life = life
        self.color = color
        dist = max(1.0, math.hypot(x2 - x1, y2 - y1))
        steps = max(3, min(12, int(dist // 14)))
        pts = [(x1, y1)]
        for i in range(1, steps):
            f = i / steps
            pts.append((x1 + (x2 - x1) * f + random.uniform(-jitter, jitter), y1 + (y2 - y1) * f + random.uniform(-jitter, jitter)))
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
    """Independent non-mutating dash silhouette trail."""

    __slots__ = ("x", "y", "surf", "life", "max_life")

    def __init__(self, x, y, sprite_surf, tint=(0, 240, 255), life=0.14):
        self.x = x
        self.y = y
        self.life = life
        self.max_life = life
        mask = pygame.mask.from_surface(sprite_surf)
        self.surf = mask.to_surface(setcolor=(*tint, 110), unsetcolor=(0, 0, 0, 0))

    def update(self, dt):
        self.life -= dt
        return self.life > 0

    def draw(self, surf, cam_x, cam_y):
        surf.blit(self.surf, (int(self.x - cam_x), int(self.y - cam_y)))


class FloatingText:
    """High-clarity floating status popup rendered on the crisp UI pass."""

    __slots__ = ("x", "y", "vy", "text", "color", "life", "max_life")

    def __init__(self, x, y, text, color=(255, 240, 120), life=0.55):
        self.x = x + random.uniform(-6, 6)
        self.y = y - 6
        self.vy = -24.0
        self.text = text
        self.color = color
        self.life = life
        self.max_life = life

    def update(self, dt):
        self.life -= dt
        self.y += self.vy * dt
        self.vy *= 0.92
        return self.life > 0


class VFXManager:
    """High-clarity, low-clutter VFX manager so fighters and bullets stay 100% readable."""

    FIRE_COLORS = [
        (255, 250, 210),
        (255, 215, 75),
        (255, 130, 28),
        (205, 48, 25),
    ]
    SMOKE_COLORS = [
        (135, 142, 156),
        (85, 90, 104),
        (50, 54, 66),
    ]

    def __init__(self, settings):
        self.settings = settings
        self.sparks = []
        self.particles = []
        self.casings = []
        self.wood_splinters = []
        self.shockwaves = []
        self.arcs = []
        self.ghosts = []
        self.texts = []
        self.lights = LightCache()
        self.frame_lights = []
        self.shake_trauma = 0.0
        self.hitstop = 0.0

    def clear(self):
        self.sparks.clear()
        self.particles.clear()
        self.casings.clear()
        self.wood_splinters.clear()
        self.shockwaves.clear()
        self.arcs.clear()
        self.ghosts.clear()
        self.texts.clear()
        self.frame_lights.clear()
        self.shake_trauma = 0.0
        self.hitstop = 0.0

    def add_shake(self, amount):
        if self.settings.screen_shake:
            self.shake_trauma = min(6.0, max(self.shake_trauma, amount * 0.55))

    def add_light(self, sx, sy, radius, color):
        if len(self.frame_lights) < 48:
            self.frame_lights.append((int(sx), int(sy), int(radius * 0.65), color))

    def add_text(self, x, y, text, color=(255, 235, 110), life=0.6):
        if len(self.texts) < 22:
            self.texts.append(FloatingText(x, y, text, color, life))

    def emit_sparks(self, x, y, count, base_angle=0.0, spread=math.pi, speed_range=(80, 185), color=(255, 235, 150), scale=1.35, gravity=0.0):
        mult = 0.6 if self.settings.particles_high else 0.35
        n = max(1, min(6, int(round(count * mult))))
        for _ in range(n):
            if len(self.sparks) > 90:
                break
            ang = base_angle + random.uniform(-spread, spread)
            spd = random.uniform(speed_range[0], speed_range[1])
            self.sparks.append(Spark(x, y, ang, spd, color=color, scale=scale, gravity=gravity))

    def emit_explosion(self, x, y, radius=32.0, color=(255, 150, 45)):
        self.add_shake(5.5)
        self.shockwaves.append(Shockwave(x, y, max_radius=radius * 1.1, speed=250.0, color=(255, 240, 185)))
        self.emit_sparks(x, y, 8, 0, math.pi, (95, 220), (255, 230, 120), scale=1.7, gravity=180.0)
        n = 8 if self.settings.particles_high else 4
        for _ in range(n):
            if len(self.particles) > 110:
                break
            ang = random.uniform(0, math.tau)
            spd = random.uniform(28, 115)
            self.particles.append(
                PixelParticle(
                    x,
                    y,
                    math.cos(ang) * spd,
                    math.sin(ang) * spd - 14.0,
                    random.uniform(0.16, 0.32),
                    random.uniform(1.8, 3.2),
                    self.FIRE_COLORS,
                    gravity=-20.0,
                    drag=3.5,
                )
            )

    def emit_muzzle(self, x, y, angle, color=(255, 230, 130), casing=True, facing=1):
        self.emit_sparks(x, y, 2, angle, 0.32, (75, 145), color, scale=1.2)
        if casing and len(self.casings) < 48:
            self.casings.append(
                ShellCasing(x - facing * 3, y - 2, -facing * random.uniform(35, 75), random.uniform(-115, -65))
            )

    def emit_jetpack(self, x, y):
        if len(self.particles) < 110 and random.random() < 0.65:
            self.particles.append(
                PixelParticle(
                    x + random.uniform(-1.2, 1.2),
                    y + 1,
                    random.uniform(-14, 14),
                    random.uniform(55, 105),
                    random.uniform(0.10, 0.18),
                    random.uniform(1.4, 2.3),
                    self.FIRE_COLORS,
                    drag=2.5,
                )
            )

    def emit_blood_or_hit(self, x, y, color=(255, 75, 90), count=3):
        """Crisp minimal hit feedback that NEVER blocks visibility of the player or enemy!"""
        self.emit_sparks(x, y, 2, 0, math.pi, (60, 135), color, scale=1.2, gravity=220.0)

    def emit_wood_splinters(self, x, y, count=8, direction=0.0, spread=math.pi, speed_range=(55, 175), life_range=(0.35, 0.85)):
        palette = ((172, 119, 69), (202, 151, 91), (130, 85, 51), (224, 180, 116))
        scale = 1.0 if self.settings.particles_high else 0.58
        amount = max(1, min(20, int(round(count * scale))))
        for _ in range(amount):
            if len(self.wood_splinters) >= 64:
                break
            angle = direction + random.uniform(-spread, spread)
            speed = random.uniform(*speed_range)
            self.wood_splinters.append(WoodSplinter(
                x + random.uniform(-2.5, 2.5),
                y + random.uniform(-2.5, 2.5),
                math.cos(angle) * speed,
                math.sin(angle) * speed - random.uniform(12.0, 55.0),
                random.uniform(0.0, math.tau),
                random.uniform(-12.0, 12.0),
                random.uniform(3.0, 7.0),
                random.uniform(2.0, 4.0),
                random.choice(palette),
                random.uniform(*life_range),
            ))

    def update(self, dt, solid_check=None):
        if self.hitstop > 0:
            self.hitstop = max(0.0, self.hitstop - dt)
        if self.shake_trauma > 0:
            self.shake_trauma = max(0.0, self.shake_trauma - 24.0 * dt)

        self.sparks = [s for s in self.sparks if s.update(dt, solid_check)]
        self.particles = [p for p in self.particles if p.update(dt, solid_check)]
        self.casings = [c for c in self.casings if c.update(dt, solid_check)]
        self.wood_splinters = [p for p in self.wood_splinters if p.update(dt, solid_check)]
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
        """Draw ghosts, casings, and particles BEHIND fighters so fighters stay crystal clear!"""
        for g in self.ghosts:
            g.draw(surf, cam_x, cam_y)
        for c in self.casings:
            c.draw(surf, cam_x, cam_y)
        for p in self.particles:
            p.draw(surf, cam_x, cam_y)

    def draw_front(self, surf, cam_x, cam_y):
        """Draw thin shockwave rings, lightning arcs, needle sparks, and subtle accent lights."""
        for w in self.shockwaves:
            w.draw(surf, cam_x, cam_y)
        for a in self.arcs:
            a.draw(surf, cam_x, cam_y)
        for s in self.sparks:
            s.draw(surf, cam_x, cam_y)
        for splinter in self.wood_splinters:
            splinter.draw(surf, cam_x, cam_y)

        for lx, ly, rad, col in self.frame_lights:
            if -40 <= lx <= surf.get_width() + 40 and -40 <= ly <= surf.get_height() + 40:
                lsurf = self.lights.get(rad, col)
                surf.blit(lsurf, (lx - lsurf.get_width() // 2, ly - lsurf.get_height() // 2), special_flags=pygame.BLEND_RGB_ADD)
        self.frame_lights.clear()
