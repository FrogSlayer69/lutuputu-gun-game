"""Gameplay entities:
- 100% solid, never-vanishing Agent avatar with smooth 6-frame run, idle breathe, athletic jump, Jetpack flight, & 4-frame crawl!
- Exact flush ground alignment (`y + h - spr.height + 1`).
- High-visibility outlined projectiles & fairer, fun enemy tuning.
"""
import math
import random
import pygame
from src.config import (
    MAX_HALF_HEARTS,
    SHIELD_MAX_DURABILITY,
    JETPACK_MAX_FUEL,
    WEAPONS,
    WEAPON_ORDER,
    POWERS,
    POWER_BY_ID,
    PLAYER_CHARACTERS,
)
from src.vfx import GhostTrail, Shockwave, PixelParticle
from src.vehicles import draw_sprite_stack_vehicle


def _surface_mask(cache, surface):
    key = id(surface)
    mask = cache.get(key)
    if mask is None:
        mask = pygame.mask.from_surface(surface)
        cache[key] = mask
    return mask


def _masks_overlap(parts_a, parts_b):
    for mask_a, rect_a in parts_a:
        for mask_b, rect_b in parts_b:
            if not rect_a.colliderect(rect_b):
                continue
            offset = (rect_b.x - rect_a.x, rect_b.y - rect_a.y)
            if mask_a.overlap(mask_b, offset) is not None:
                return True
    return False


class Projectile:
    """High-contrast outlined projectile so bullets, rockets, plasma, and flames are super clear."""

    def __init__(
        self,
        proj_id,
        owner_id,
        team,
        room_id,
        x,
        y,
        vx,
        vy,
        damage,
        kind="bullet",
        color=(255, 235, 130),
        bounces=0,
        pierce=False,
        homing=False,
        life=1.8,
    ):
        self.id = proj_id
        self.owner_id = owner_id
        self.team = team
        self.room_id = room_id
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.damage = damage
        self.kind = kind
        self.color = color
        self.bounces = bounces
        self.pierce = pierce
        self.homing = homing
        self.life = life
        self.max_life = life
        self.portal_cooldown = 0.0
        self.last_tick = 3
        self.alive = True
        self.hit_ids = set()

        if kind == "flame":
            self.life = random.uniform(0.28, 0.44)
            self.max_life = self.life
        elif kind == "rocket":
            self.life = 2.4
            self.max_life = 2.4
        elif kind == "seeker":
            self.life = 2.6
            self.max_life = 2.6
            self.homing = True
            self.locked_target_id = None
            self.homing_cone = math.radians(34.0)
            self.turn_rate = 2.7
        elif kind in ("plasma", "bomb_arc", "grenade", "fireworks", "pass_bomb", "jet_bomb"):
            self.bounces = max(self.bounces, 2)
            self.life = 2.1 if kind == "plasma" else (2.4 if kind == "grenade" else 2.0)
            self.max_life = self.life
            if kind in ("grenade", "pass_bomb"):
                self.fuse = self.life
        elif kind == "missile":
            self.homing = True
            self.life = 2.2
            self.max_life = 2.2
        elif kind == "net":
            self.life = 4.0
            self.max_life = 4.0

    def update(self, dt, room, targets, vfx):
        if not self.alive:
            return False
        self.life -= dt
        if self.kind == "pass_bomb":
            self.fuse = max(0.0, self.life)
        if self.life <= 0:
            if self.kind in ("rocket", "plasma", "missile", "seeker", "bomb_arc", "grenade", "pass_bomb", "jet_bomb", "fireworks"):
                self.alive = False
                return "explode"
            self.alive = False
            return False

        if self.kind == "rocket":
            spd = math.hypot(self.vx, self.vy)
            if 1.0 < spd < 360.0:
                scale = (spd + 190.0 * dt) / spd
                self.vx *= scale
                self.vy *= scale
            if random.random() < 0.45 and len(vfx.particles) < 110:
                vfx.particles.append(
                    PixelParticle(self.x, self.y, random.uniform(-10, 10), random.uniform(-14, 8), 0.20, 2.0, vfx.SMOKE_COLORS, drag=2.8)
                )
        elif self.kind in ("missile", "seeker") and self.homing:
            best = None
            best_d = 240.0 if self.kind == "seeker" else 210.0
            for t in targets:
                if not t.alive or getattr(t, "camo_timer", 0.0) > 0:
                    continue
                d = math.hypot(t.cx - self.x, t.cy - self.y)
                desired = math.atan2(t.cy - self.y, t.cx - self.x)
                cur = math.atan2(self.vy, self.vx)
                diff = (desired - cur + math.pi) % math.tau - math.pi
                if self.kind == "seeker" and abs(diff) > self.homing_cone:
                    continue
                if d < best_d and (self.locked_target_id is None or self.locked_target_id == getattr(t, "slot_id", getattr(t, "id", None))):
                    best_d = d
                    best = t
            if best is not None:
                desired = math.atan2(best.cy - self.y, best.cx - self.x)
                cur = math.atan2(self.vy, self.vx)
                diff = (desired - cur + math.pi) % math.tau - math.pi
                turn_rate = self.turn_rate if self.kind == "seeker" else 6.5
                cur += max(-turn_rate * dt, min(turn_rate * dt, diff))
                spd = max(185.0, math.hypot(self.vx, self.vy))
                self.vx = math.cos(cur) * spd
                self.vy = math.sin(cur) * spd
                if self.kind == "seeker" and self.locked_target_id is None:
                    self.locked_target_id = getattr(best, "slot_id", getattr(best, "id", None))
        elif self.kind == "plasma":
            self.vy += 320.0 * dt
        elif self.kind in ("bomb_arc", "grenade", "fireworks", "pass_bomb", "jet_bomb"):
            self.vy += (400.0 if self.kind == "grenade" else 360.0) * dt
        elif self.kind == "net":
            self.vy += 520.0 * dt
            self.vx *= max(0.35, 1.0 - 0.65 * dt)
        elif self.kind == "flame":
            self.vy -= 34.0 * dt
            self.vx *= max(0.0, 1.0 - 1.6 * dt)

        nx = self.x + self.vx * dt
        ny = self.y + self.vy * dt

        if nx < 0 or ny < 0 or nx >= room.pixel_w or ny >= room.pixel_h:
            self.alive = False
            return False
        if room.is_solid_px(nx, ny):
            if self.kind in ("rocket", "missile", "seeker", "bomb_arc", "grenade", "pass_bomb", "jet_bomb", "fireworks"):
                self.x, self.y = nx, ny
                self.alive = False
                return "explode"
            if self.bounces > 0 or self.kind in ("flame", "net"):
                if self.kind != "flame":
                    self.bounces -= 1
                    vfx.emit_sparks(self.x, self.y, 2, math.atan2(-self.vy, -self.vx), 0.6, (70, 150), (255, 225, 95))
                if room.is_solid_px(nx, self.y):
                    self.vx = -self.vx * (0.55 if self.kind == "flame" else 0.88)
                else:
                    self.x = nx
                if room.is_solid_px(self.x, ny):
                    self.vy = -self.vy * (0.45 if self.kind == "flame" else 0.82)
                else:
                    self.y = ny
                if self.kind == "net":
                    self.vx *= 0.35
                    self.vy *= 0.25
                    if math.hypot(self.vx, self.vy) < 14:
                        self.vx = self.vy = 0.0
                if self.kind == "flame" and abs(self.vx) < 12 and abs(self.vy) < 12:
                    self.alive = False
                    return False
                return True
            else:
                vfx.emit_sparks(self.x, self.y, 2, math.atan2(-self.vy, -self.vx), 0.75, (65, 140), self.color)
                self.alive = False
                return False

        self.x = nx
        self.y = ny
        return True

    def hits_target_pixels(self, target, assets, cam_x=0.0, cam_y=0.0):
        """Test the visible projectile footprint against the target's sprite mask."""
        if self.kind in ("plasma", "tesla", "flame", "fireworks", "net", "grenade", "bomb_arc", "pass_bomb", "jet_bomb") or self.team == "enemy":
            radius = 3 if self.kind in ("plasma", "tesla", "flame") else 2
            for oy in range(-radius, radius + 1):
                for ox in range(-radius, radius + 1):
                    if ox * ox + oy * oy <= radius * radius and target.hit_test_point(self.x + ox, self.y + oy, assets, cam_x, cam_y):
                        return True
            return False

        speed = math.hypot(self.vx, self.vy)
        if speed <= 0.001:
            return target.hit_test_point(self.x, self.y, assets, cam_x, cam_y)
        ux, uy = self.vx / speed, self.vy / speed
        # Match the short trail/body painted by the bullet and rocket draw routines.
        length = 6 if self.kind in ("rocket", "missile") else 5
        for back in range(length + 1):
            cx, cy = self.x - ux * back, self.y - uy * back
            for side in (-1, 0, 1):
                px = cx - uy * side
                py = cy + ux * side
                if target.hit_test_point(px, py, assets, cam_x, cam_y):
                    return True
        return False

    def draw(self, surf, cam_x, cam_y, vfx):
        sx = int(self.x - cam_x)
        sy = int(self.y - cam_y)
        if self.kind == "flame":
            t = 1.0 - max(0.0, self.life / self.max_life)
            cols = vfx.FIRE_COLORS
            col = cols[min(len(cols) - 1, int(t * (len(cols) - 1)))]
            r = max(2, int(3.5 * (1.0 - t * 0.4)))
            pygame.draw.circle(surf, col, (sx, sy), r)
        elif self.kind in ("rocket", "missile", "seeker"):
            ang = math.atan2(self.vy, self.vx)
            tx = int(sx - math.cos(ang) * 6)
            ty = int(sy - math.sin(ang) * 6)
            pygame.draw.line(surf, (12, 16, 24), (tx, ty), (sx, sy), 5)
            pygame.draw.line(surf, (235, 240, 250), (tx, ty), (sx, sy), 3)
            pygame.draw.circle(surf, self.color, (sx, sy), 2)
            pygame.draw.circle(surf, (255, 220, 90), (tx, ty), 2)
        elif self.kind == "plasma":
            pygame.draw.circle(surf, (10, 14, 22), (sx, sy), 4)
            pygame.draw.circle(surf, self.color, (sx, sy), 3)
            pygame.draw.circle(surf, (245, 255, 248), (sx, sy), 1)
        elif self.kind == "tesla":
            pygame.draw.circle(surf, (10, 14, 22), (sx, sy), 4)
            pygame.draw.circle(surf, (195, 155, 255), (sx, sy), 3)
            pygame.draw.circle(surf, (255, 255, 255), (sx, sy), 1)
        elif self.kind in ("bomb_arc", "grenade", "pass_bomb", "jet_bomb"):
            pygame.draw.circle(surf, (25, 20, 28), (sx, sy), 5 if self.kind == "bomb_arc" else 4)
            pygame.draw.circle(surf, self.color, (sx, sy), 3)
            pygame.draw.rect(surf, (255, 245, 180), (sx - 1, sy - 5, 3, 2))
        elif self.kind == "net":
            pygame.draw.circle(surf, (18, 24, 28), (sx, sy), 6, 2)
            pygame.draw.circle(surf, self.color, (sx, sy), 5, 1)
            pygame.draw.line(surf, self.color, (sx - 4, sy - 4), (sx + 4, sy + 4), 1)
            pygame.draw.line(surf, self.color, (sx + 4, sy - 4), (sx - 4, sy + 4), 1)
        elif self.kind == "fireworks":
            pygame.draw.circle(surf, (25, 16, 32), (sx, sy), 4)
            pygame.draw.circle(surf, self.color, (sx, sy), 3)
            surf.set_at((sx, sy), (255, 255, 245))
        elif self.team == "enemy":
            # High-contrast Contra enemy bullet orb so player can dodge cleanly!
            pygame.draw.circle(surf, (12, 10, 18), (sx, sy), 3)
            pygame.draw.circle(surf, self.color, (sx, sy), 2)
            surf.set_at((sx, sy), (255, 245, 220))
        else:
            ang = math.atan2(self.vy, self.vx)
            x2 = int(sx - math.cos(ang) * 5)
            y2 = int(sy - math.sin(ang) * 5)
            pygame.draw.line(surf, (10, 12, 20), (x2, y2), (sx, sy), 4)
            pygame.draw.line(surf, self.color, (x2, y2), (sx, sy), 2)
            surf.set_at((sx, sy), (255, 255, 255))


class Agent:
    """Playable or AI/Remote Spy-Commando Agent (100% opaque, flush to ground, fluid animations)."""

    STAND_W = 11
    STAND_H = 21
    CRAWL_W = 16
    CRAWL_H = 10

    def __init__(self, slot_id, name, color, x, y, room_id=0, lives=5, is_bot=False, is_remote=False, char_idx=None):
        self.slot_id = slot_id
        self.name = name
        if char_idx is None:
            matched = next((c["id"] for c in PLAYER_CHARACTERS if c["color"] == tuple(color)), slot_id % len(PLAYER_CHARACTERS))
            char_idx = matched
        self.char_idx = int(char_idx) % len(PLAYER_CHARACTERS)
        self.color = PLAYER_CHARACTERS[self.char_idx]["color"] if color is None else color
        self.room_id = room_id
        self.x = float(x)
        self.y = float(y)
        self.vx = 0.0
        self.vy = 0.0
        self.facing = 1
        self.aim_angle = 0.0

        self.max_hp = MAX_HALF_HEARTS
        self.hp = MAX_HALF_HEARTS
        self.lives = lives
        self.max_lives = lives
        self.alive = True
        self.respawn_timer = 0.0
        self.invuln_timer = 1.2
        self.heart_flash_timer = 0.0
        self.hit_flash_timer = 0.0
        self.burn_timer = 0.0
        self.burn_tick = 0.0
        self.burn_attacker = None
        self.trapped_timer = 0.0
        self.grenades = 2
        self.mine_charges = 2
        self.melee_timer = 0.0
        self.chat_text = ""
        self.chat_timer = 0.0
        self.hidden_box_id = None
        self.climbing = False
        self.portal_cooldown = 0.0

        self.on_ground = False
        self.crawling = False
        self.crawl_hold_time = 0.0
        self.coyote_timer = 0.0
        self.jump_buffer_timer = 0.0
        self.air_jumps_left = 1
        self.drop_thru_timer = 0.0
        self.door_grace = 0.0
        self.anim_timer = 0.0
        self.run_intent = False
        self.idle_timer = 0.0
        self.gun_kick = 0.0

        self.shield_up = False
        self.shield_durability = SHIELD_MAX_DURABILITY
        self.shield_broken_timer = 0.0

        self.jetpack_fuel = JETPACK_MAX_FUEL
        self.jetpack_active = False
        self.jetpack_visual_hold = 0.0
        self.jetpack_idle_timer = 0.0
        self.jetpack_overboost = 0.0

        self.weapons = {"pistol": -1, "carbine": 120}
        self.current_weapon = "carbine"
        self.shoot_cooldown = 0.0

        self.unlocked_powers = ["double_jump", "phase_dash"]
        self.active_power_idx = 0
        self.power_cooldowns = {p["id"]: 0.0 for p in POWERS}
        self.power_timers = {p["id"]: 0.0 for p in POWERS}
        self.dash_vx = 0.0
        self.dash_vy = 0.0
        self.leech_hits = 0
        self.cosmetics = {}
        self.umbrella_kind = ""
        self.umbrella_durability = 0.0
        self._umbrella_cache = {}
        self.drone_active = False
        self.drone_x = self.x
        self.drone_y = self.y - 20
        self.drone_hp = 0
        self.drone_max_hp = 5
        self.drone_vx = 0.0
        self.drone_vy = 0.0
        self.drone_roll = 0.0
        self.drone_rebuild_timer = 0.0
        self.drone_controller_slot = slot_id
        self.drone_hijack_timer = 0.0
        self.drone_fire_cooldown = 0.0

        # Mini Militia Score & Combat Stats
        self.keycards = 0
        self.kills = 0
        self.deaths = 0
        self.assists = 0
        self.streak = 0
        self.score = 0

        self.is_bot = is_bot
        self.is_remote = is_remote
        self.bot_think_timer = 0.0
        self.bot_fire_burst = 0.0
        self.bot_aim_offset = 0.0
        self.bot_strafe = 1
        self.bot_fly_timer = 0.0
        self.bot_fly_cooldown = random.uniform(0.8, 2.4)
        self._hit_mask_cache = {}

    def set_character(self, char_idx):
        self.char_idx = int(char_idx) % len(PLAYER_CHARACTERS)
        self.color = PLAYER_CHARACTERS[self.char_idx]["color"]

    def apply_mode_loadout(self, game_mode):
        if game_mode == "sniper":
            self.weapons = {"pistol": -1, "railgun": 40, "tesla": 80}
            self.current_weapon = "railgun"
            self.give_power("double_jump")
            self.give_power("phase_dash")
        elif game_mode == "heavy":
            self.weapons = {"pistol": -1, "rpg": 24, "flamethrower": 300, "minigun": 320, "plasma": 45}
            self.current_weapon = "rpg"
            self.give_power("overcharge")
            self.give_power("micro_missiles")
        elif game_mode == "spy":
            self.weapons = {"pistol": -1, "shotgun": 30}
            self.current_weapon = "pistol"
            self.shield_durability = SHIELD_MAX_DURABILITY
            self.give_power("stealth_camo")
            self.give_power("chrono_slow")
            self.give_power("emp_blast")
        elif game_mode == "drones":
            self.give_power("remote_drone")
            self.power_timers["remote_drone"] = 999.0
            self.drone_active = True
            self.drone_max_hp = 6
            self.drone_hp = self.drone_max_hp
            self.drone_x, self.drone_y = self.cx, self.cy - 30.0
            self.drone_vx = self.drone_vy = self.drone_roll = 0.0
            self.drone_rebuild_timer = 0.0
            self.drone_controller_slot = self.slot_id
        else:
            if "carbine" not in self.weapons or self.weapons.get("carbine", 0) < 80:
                self.weapons["carbine"] = 140
            if self.current_weapon not in self.weapons:
                self.current_weapon = "carbine"

    @property
    def w(self):
        return self.CRAWL_W if self.crawling else self.STAND_W

    @property
    def h(self):
        return self.CRAWL_H if self.crawling else self.STAND_H

    @property
    def cx(self):
        return self.x + self.w * 0.5

    @property
    def cy(self):
        return self.y + self.h * 0.5

    @property
    def rect(self):
        return pygame.Rect(int(self.x), int(self.y), self.w, self.h)

    @property
    def current_power_id(self):
        if not self.unlocked_powers:
            return "double_jump"
        self.active_power_idx %= len(self.unlocked_powers)
        return self.unlocked_powers[self.active_power_idx]

    @property
    def camo_timer(self):
        return max(self.power_timers.get("stealth_camo", 0.0), self.power_timers.get("invisibility", 0.0))

    def has_power(self, pid):
        return pid in self.unlocked_powers

    def power_active(self, pid):
        return self.power_timers.get(pid, 0.0) > 0.0

    def unlock_all_powers(self):
        for p in POWERS:
            if p["id"] not in self.unlocked_powers:
                self.unlocked_powers.append(p["id"])

    def give_power(self, pid):
        if pid not in self.unlocked_powers:
            self.unlocked_powers.append(pid)
        self.active_power_idx = self.unlocked_powers.index(pid)
        self.power_cooldowns[pid] = 0.0

    def give_weapon(self, wid):
        spec = WEAPONS[wid]
        if wid == "portal":
            self.weapons[wid] = 3
        elif wid == "seeker":
            self.weapons[wid] = 1
        elif spec["ammo"] == -1:
            self.weapons[wid] = -1
        else:
            self.weapons[wid] = min(spec["ammo"] * 2, self.weapons.get(wid, 0) + spec["ammo"])
        self.current_weapon = wid

    def cycle_weapon(self, step=1):
        owned = [w for w in WEAPON_ORDER if w in self.weapons and (self.weapons[w] == -1 or self.weapons[w] > 0)]
        if not owned:
            self.current_weapon = "pistol"
            return
        if self.current_weapon not in owned:
            self.current_weapon = owned[0]
            return
        self.current_weapon = owned[(owned.index(self.current_weapon) + step) % len(owned)]

    def cycle_power(self, step=1):
        if self.unlocked_powers:
            self.active_power_idx = (self.active_power_idx + step) % len(self.unlocked_powers)

    def can_stand_up(self, room):
        if not self.crawling:
            return True
        new_y = self.y + self.CRAWL_H - self.STAND_H
        new_x = self.cx - self.STAND_W * 0.5
        return not room.rect_collides_solid(pygame.Rect(int(new_x), int(new_y), self.STAND_W, self.STAND_H))

    def set_crawl(self, want_crawl, room):
        if want_crawl and not self.crawling:
            old_bottom = self.y + self.STAND_H
            old_cx = self.cx
            self.crawling = True
            self.y = old_bottom - self.CRAWL_H
            self.x = old_cx - self.CRAWL_W * 0.5
            if room.rect_collides_solid(self.rect):
                for dx in (-3, 3, -5, 5):
                    if not room.rect_collides_solid(pygame.Rect(int(self.x + dx), int(self.y), self.w, self.h)):
                        self.x += dx
                        break
            if self.shield_up:
                self.shield_up = False
        elif not want_crawl and self.crawling and self.can_stand_up(room):
            old_bottom = self.y + self.CRAWL_H
            old_cx = self.cx
            self.crawling = False
            self.y = old_bottom - self.STAND_H
            self.x = old_cx - self.STAND_W * 0.5

    def toggle_shield(self, audio, vfx):
        if self.shield_broken_timer > 0:
            vfx.add_text(self.cx, self.y - 10, "SHIELD REPAIRING", (255, 95, 110))
            return
        if self.crawling:
            return
        self.shield_up = not self.shield_up
        audio.play("shield_block", 0.65)

    def heal_half_hearts(self, amount, vfx, audio=None):
        if not self.alive or self.hp >= self.max_hp:
            return False
        old = self.hp
        self.hp = min(self.max_hp, self.hp + int(amount))
        gained = self.hp - old
        if gained > 0:
            self.heart_flash_timer = 0.22
            hearts_str = f"+{gained * 0.5:.1f}".replace(".0", "") + " HP"
            vfx.add_text(self.cx, self.y - 10, hearts_str, (95, 255, 145))
            if audio:
                audio.play("heal")
            return True
        return False

    def take_damage(self, half_hearts, source_x, world, attacker_slot=None, ignore_shield=False, is_emp=False, shield_contact=False):
        if not self.alive or self.invuln_timer > 0 or self.door_grace > 0 or self.power_active("phase_dash"):
            return False

        from_front = (source_x - self.cx) * self.facing >= -4.0
        if shield_contact and self.umbrella_durability > 0 and not ignore_shield:
            self.umbrella_durability = max(0.0, self.umbrella_durability - max(8.0, half_hearts * 7.0))
            world.audio.play("shield_block")
            world.vfx.emit_sparks(self.cx + math.cos(self.aim_angle) * 16, self.cy + math.sin(self.aim_angle) * 16, 3, self.aim_angle + math.pi, 0.6, (90, 180), (150, 235, 255))
            if self.umbrella_durability <= 0:
                self.umbrella_kind = ""
                world.vfx.add_text(self.cx, self.y - 10, "UMBRELLA BROKE", (150, 225, 255))
            return False
        if (shield_contact or (self.shield_up and self.shield_durability > 0 and from_front)) and not ignore_shield:
            drain = half_hearts * (15.0 if is_emp else 7.0)
            self.shield_durability = max(0.0, self.shield_durability - drain)
            world.audio.play("shield_block")
            world.vfx.emit_sparks(self.cx + self.facing * 8, self.cy, 4, 0.0 if self.facing > 0 else math.pi, 0.7, (90, 190), (95, 205, 255))
            self.vx -= self.facing * 36.0
            if self.shield_durability <= 0:
                self.shield_up = False
                self.shield_broken_timer = 7.0
                world.vfx.hitstop = max(world.vfx.hitstop, 0.030)
                world.audio.play("shield_break")
                world.vfx.add_text(self.cx, self.y - 12, "SHIELD BROKEN!", (95, 205, 255))
            else:
                world.vfx.add_text(self.cx, self.y - 10, "BLOCK", (115, 215, 255), life=0.35)
            return False

        dmg = max(1, int(half_hearts))
        self.hp = max(0, self.hp - dmg)
        self.hit_flash_timer = 0.09
        self.heart_flash_timer = 0.25
        self.invuln_timer = 0.22
        world.audio.play("hurt")
        world.vfx.emit_blood_or_hit(self.cx, self.cy, self.color)
        world.vfx.add_shake(2.2)

        # Mini Militia combat hit scoring (+15 pts per landed hit!)
        if attacker_slot is not None and attacker_slot != self.slot_id:
            att = world.get_agent(attacker_slot)
            if att:
                att.score += dmg * 10

        if self.hp <= 0:
            self.die(world, attacker_slot)
        return True

    def die(self, world, attacker_slot=None):
        if not self.alive:
            return
        self.alive = False
        self.deaths += 1
        self.streak = 0
        if not getattr(world, "unlimited_lives", False):
            self.lives = max(0, self.lives - 1)
        self.shield_up = False
        self.burn_timer = 0.0
        if self.hidden_box_id is not None:
            world.expose_hidden_agent(self)
        world.audio.play("death")
        world.vfx.emit_explosion(self.cx, self.cy, radius=22.0, color=self.color)
        if attacker_slot is not None and attacker_slot != self.slot_id:
            killer = world.get_agent(attacker_slot)
            if killer:
                killer.kills += 1
                killer.streak += 1
                bonus = 100 + (50 if killer.streak >= 2 else 0)
                killer.score += bonus
                if killer.has_power("vampire"):
                    killer.heal_half_hearts(2, world.vfx, world.audio)
                streak_tag = f" [x{killer.streak} STREAK +{bonus}]" if killer.streak >= 2 else f" (+{bonus})"
                world.add_killfeed(f"{killer.name} KO'd {self.name}{streak_tag}")
        else:
            lv_txt = "INF" if getattr(world, "unlimited_lives", False) else f"{self.lives} LIVES"
            world.add_killfeed(f"{self.name} DOWN ({lv_txt} LEFT)")

        if not self.is_remote and world.mode == "multiplayer":
            world.net_events_out.append({
                "t": "ko",
                "victim": self.slot_id,
                "killer": attacker_slot if attacker_slot is not None else -1,
                "lives": self.lives,
            })

        can_respawn = getattr(world, "unlimited_lives", False) or self.lives > 0
        self.respawn_timer = 3.0 if can_respawn else -1.0
        world.drop_cosmetics(self)

    def respawn(self, x, y, room_id, game_mode="dm"):
        self.x = float(x)
        self.y = float(y)
        self.room_id = room_id
        self.vx = 0.0
        self.vy = 0.0
        self.hp = self.max_hp
        self.alive = True
        self.crawling = False
        self.shield_up = False
        self.shield_durability = SHIELD_MAX_DURABILITY
        self.shield_broken_timer = 0.0
        self.jetpack_fuel = JETPACK_MAX_FUEL
        self.invuln_timer = 2.0
        self.burn_timer = 0.0
        self.apply_mode_loadout(game_mode)

    def activate_power(self, world, power_id=None):
        pid = power_id or self.current_power_id
        if pid not in self.unlocked_powers:
            return False
        if self.power_cooldowns.get(pid, 0.0) > 0.0:
            return False
        if power_id is not None:
            self.active_power_idx = self.unlocked_powers.index(pid)
        spec = POWER_BY_ID[pid]
        self.power_cooldowns[pid] = spec["cooldown"]
        self.power_timers[pid] = spec["duration"]

        if pid == "phase_dash":
            ang = self.aim_angle
            if abs(math.cos(ang)) < 0.1 and abs(math.sin(ang)) < 0.1:
                ang = 0.0 if self.facing > 0 else math.pi
            self.dash_vx = math.cos(ang) * 350.0
            self.dash_vy = math.sin(ang) * 255.0
            if self.crawling:
                self.dash_vy = 0.0
                self.dash_vx = self.facing * 330.0
            world.audio.play("dash")
            world.vfx.emit_sparks(self.cx, self.cy, 6, ang + math.pi, 0.5, (90, 190), spec["color"])
        elif pid == "emp_blast":
            world.trigger_emp(self)
        elif pid == "micro_missiles":
            world.fire_micro_missiles(self)
        elif pid == "remote_drone":
            self.drone_active = True
            self.drone_x, self.drone_y = self.cx, self.cy - 28
            self.drone_hp = self.drone_max_hp = 5
            self.drone_vx = self.drone_vy = self.drone_roll = 0.0
            self.drone_rebuild_timer = 0.0
            self.drone_controller_slot = self.slot_id
            self.drone_hijack_timer = 0.0
            world.audio.play("powerup")
            world.vfx.add_text(self.cx, self.y - 12, "DRONE LINKED", spec["color"])
        else:
            world.audio.play("powerup")
            world.vfx.shockwaves.append(Shockwave(self.cx, self.cy, max_radius=28.0, speed=190.0, color=spec["color"]))
            world.vfx.add_text(self.cx, self.y - 12, f"{spec['short']}!", spec["color"])
        return True

    def _body_sprite(self, assets):
        return self._body_sprite_info(assets)[0]

    def _body_sprite_info(self, assets):
        pack = assets.get_agent_frames(self.char_idx)
        side_key = "r" if self.facing >= 0 else "l"
        bank = pack[("flash_" + side_key) if self.hit_flash_timer > 0 else side_key]
        if self.climbing:
            idx = int(self.anim_timer * 5.0) % len(bank["climb"])
            return bank["climb"][idx], "climb", idx
        if self.crawling:
            idx = int(self.anim_timer * 8) % len(bank["crawl"]) if abs(self.vx) > 6 else 0
            return bank["crawl"][idx], "crawl", idx
        if not self.on_ground:
            if self.jetpack_active or self.jetpack_visual_hold > 0:
                idx = int(self.idle_timer * 16) % len(bank["fly"])
                return bank["fly"][idx], "fly", idx
            if self.vy < 15.0:
                return bank["jump_up"][0], "jump_up", 0
            return bank["jump_fall"][0], "jump_fall", 0
        if self.run_intent and abs(self.vx) > 8.0:
            idx = int(self.anim_timer * 11) % len(bank["run"])
            return bank["run"][idx], "run", idx
        idx = int(self.idle_timer * 2.4) % len(bank["idle"])
        return bank["idle"][idx], "idle", idx

    def hit_parts(self, assets, cam_x=0.0, cam_y=0.0):
        if self.hidden_box_id is not None:
            return []
        spr = self._body_sprite(assets)
        x = int(math.floor(self.cx - cam_x - spr.get_width() * 0.5))
        y = int(math.floor(self.y + self.h - cam_y - spr.get_height() + 1))
        parts = [(_surface_mask(self._hit_mask_cache, spr), pygame.Rect(x, y, *spr.get_size()))]
        if self.shield_up and self.shield_durability > 0:
            frac = self.shield_durability / SHIELD_MAX_DURABILITY
            stage = "ok" if frac > 0.66 else ("cracked" if frac > 0.33 else "critical")
            shield = assets.shields[stage if self.facing >= 0 else stage + "_l"]
            sx = int(round(self.cx - cam_x + self.facing * 8 - shield.get_width() * 0.5))
            sy = int(round(self.y + self.h - cam_y - shield.get_height() + 1))
            parts.append((_surface_mask(self._hit_mask_cache, shield), pygame.Rect(sx, sy, *shield.get_size())))
        if self.umbrella_kind and self.umbrella_durability > 0:
            shield = self._umbrella_sprite()
            sx, sy = int(round(self.cx - cam_x - 16)), int(round(self.cy - cam_y - 16))
            parts.append((_surface_mask(self._hit_mask_cache, shield), pygame.Rect(sx, sy, 32, 32)))
        return parts

    def _umbrella_sprite(self):
        """Aim-oriented umbrella art; its exact alpha mask is also used for hit blocking."""
        bucket = int(round((self.aim_angle % math.tau) * 16 / math.tau)) % 16
        cached = self._umbrella_cache.get((self.umbrella_kind, bucket))
        if cached is not None:
            return cached
        surf = pygame.Surface((32, 32), pygame.SRCALPHA)
        angle = bucket * math.tau / 16
        ux, uy = math.cos(angle), math.sin(angle)
        px, py = -uy, ux
        ox, oy = 16.0, 16.0
        cx, cy = ox + ux * 12, oy + uy * 12
        left = (int(cx + px * 9), int(cy + py * 9))
        right = (int(cx - px * 9), int(cy - py * 9))
        tip = (int(cx + ux * 4), int(cy + uy * 4))
        back = (int(cx - ux * 5), int(cy - uy * 5))
        col = (215, 245, 255) if self.umbrella_kind == "steel" else (105, 215, 255)
        pygame.draw.polygon(surf, (18, 28, 44), [left, tip, right, back])
        pygame.draw.polygon(surf, col, [left, tip, right, back], 2)
        pygame.draw.line(surf, (230, 240, 255), (16, 16), (int(cx), int(cy)), 2)
        pygame.draw.circle(surf, (255, 255, 240), tip, 1)
        self._umbrella_cache[(self.umbrella_kind, bucket)] = surf
        return surf

    def hit_test_point(self, x, y, assets, cam_x=0.0, cam_y=0.0):
        px, py = int(x - cam_x), int(y - cam_y)
        for mask, rect in self.hit_parts(assets, cam_x, cam_y):
            ox, oy = px - rect.x, py - rect.y
            if 0 <= ox < rect.w and 0 <= oy < rect.h and mask.get_at((ox, oy)):
                return True
        return False

    def shield_blocks_point(self, x, y, assets, cam_x=0.0, cam_y=0.0):
        parts = self.hit_parts(assets, cam_x, cam_y)
        if len(parts) < 2:
            return False
        px, py = int(x - cam_x), int(y - cam_y)
        for mask, rect in reversed(parts[1:]):
            ox, oy = px - rect.x, py - rect.y
            if 0 <= ox < rect.w and 0 <= oy < rect.h and mask.get_at((ox, oy)):
                return True
        return False

    def collision_region_at(self, x, y, assets, cam_x=0.0, cam_y=0.0):
        if self.shield_blocks_point(x, y, assets, cam_x, cam_y):
            return "shield"
        return self.body_region_at(x, y, assets, cam_x, cam_y) if self.hit_test_point(x, y, assets, cam_x, cam_y) else None

    def body_region_at(self, x, y, assets, cam_x=0.0, cam_y=0.0):
        """Classify a sprite-masked hit as a head, torso, or limb hit."""
        spr = self._body_sprite(assets)
        left = int(math.floor(self.cx - cam_x - spr.get_width() * 0.5))
        top = int(math.floor(self.y + self.h - cam_y - spr.get_height() + 1))
        ry = (y - cam_y - top) / max(1, spr.get_height())
        rx = (x - cam_x - left) / max(1, spr.get_width())
        if ry < 0.27:
            return "head"
        if ry >= 0.76 or rx < 0.20 or rx > 0.80:
            return "limb"
        return "torso"

    def hit_overlaps(self, other, assets, cam_x=0.0, cam_y=0.0):
        return _masks_overlap(self.hit_parts(assets, cam_x, cam_y), other.hit_parts(assets, cam_x, cam_y))

    def fire_weapon(self, world, aim_override=None):
        if self.shoot_cooldown > 0 or not self.alive:
            return
        wid = "pistol" if self.shield_up else self.current_weapon
        if wid not in self.weapons or (self.weapons[wid] != -1 and self.weapons[wid] <= 0):
            self.current_weapon = "pistol"
            wid = "pistol"

        spec = WEAPONS[wid]
        cd = spec["cooldown"] * (0.78 if self.power_active("overcharge") else 1.0)
        if self.is_bot:
            cd *= 1.38  # Fairer fire cadence for bots!
        self.shoot_cooldown = cd

        if self.drone_active and self.power_active("remote_drone"):
            world.fire_drone(self, self.aim_angle if aim_override is None else aim_override, max(1, spec["damage"]))
            return

        if self.weapons[wid] > 0:
            self.weapons[wid] -= 1
            if self.weapons[wid] == 0:
                world.vfx.add_text(self.cx, self.y - 12, f"{spec['short']} EMPTY", (255, 175, 75))
                self.cycle_weapon(-1)

        ang = aim_override if aim_override is not None else self.aim_angle
        if self.crawling:
            if math.cos(ang) >= 0:
                ang = max(-0.26, min(0.16, ang))
            else:
                ang = max(math.pi - 0.16, ang) if ang > 0 else min(-math.pi + 0.26, ang)

        muzzle_dist = 10.0 if not self.crawling else 12.0
        mx = self.cx + math.cos(ang) * muzzle_dist
        my = (self.y + 5.0 if self.crawling else self.cy - 1.0) + math.sin(ang) * (muzzle_dist * 0.65)

        dmg = spec["damage"] * (2 if self.power_active("overcharge") else 1)
        bounces = 3 if self.power_active("ricochet") else (1 if self.has_power("ricochet") else 0)

        extra_angles = [0.0]
        if wid not in ("rpg", "railgun") and self.has_power("spread_bullet"):
            extra_angles = [-0.26, -0.13, 0.0, 0.13, 0.26] if self.power_active("spread_bullet") else [-0.14, 0.0, 0.14]

        if spec["kind"] == "rail":
            world.fire_railgun(self, mx, my, ang, dmg)
            world.audio.play("rail")
        elif spec["kind"] == "laser":
            world.fire_laser(self, mx, my, ang, dmg)
            world.audio.play("laser")
        elif spec["kind"] == "gravity":
            world.apply_gravity_field(self, push=math.sin(ang) > 0.38)
            world.audio.play("emp", 0.25)
        elif spec["kind"] == "portal":
            world.fire_portal(self, mx, my, ang)
            world.audio.play("powerup", 0.55)
        elif spec["kind"] == "melee":
            self.melee_timer = 0.22
            world.swing_katana(self, ang)
            world.audio.play("katana")
        else:
            snd_map = {
                "pistol": "pistol",
                "carbine": "carbine",
                "shotgun": "shotgun",
                "flamethrower": "flame",
                "rpg": "rpg",
                "tesla": "tesla",
                "minigun": "carbine",
                "plasma": "plasma",
                "sniper": "rail",
                "bombing": "rpg",
                "seeker": "rpg",
                "net": "emp",
                "fireworks": "powerup",
            }
            world.audio.play(snd_map.get(wid, "carbine"))
            for fan_off in extra_angles:
                for _ in range(spec["pellets"]):
                    fa = ang + fan_off + random.uniform(-spec["spread"], spec["spread"])
                    spd = spec["speed"] * random.uniform(0.95, 1.05)
                    world.spawn_projectile(
                        owner_id=self.slot_id,
                        team=f"agent_{self.slot_id}" if world.mode == "multiplayer" else "player",
                        room_id=self.room_id,
                        x=mx,
                        y=my,
                        vx=math.cos(fa) * spd,
                        vy=math.sin(fa) * spd,
                        damage=dmg,
                        kind=spec["kind"],
                        color=(255, 165, 50) if self.power_active("overcharge") else spec["color"],
                        bounces=bounces if spec["kind"] in ("bullet", "plasma", "tesla") else 0,
                    )
                    projectile = world.projectiles[-1]
                    if spec["kind"] == "bomb_arc":
                        projectile.vy -= 150.0
                    elif spec["kind"] == "net":
                        projectile.bounces = 1
                    elif spec["kind"] == "seeker":
                        projectile.locked_target_id = world.pick_seeker_target(self, fa)

        self.gun_kick = min(4.0, 1.4 + spec["shake"] * 0.4)
        self.vx -= math.cos(ang) * spec["recoil"] * 0.30
        if not self.on_ground:
            self.vy -= math.sin(ang) * spec["recoil"] * 0.20
        world.vfx.emit_muzzle(mx, my, ang, spec["color"], casing=spec["kind"] == "bullet", facing=self.facing)
        if self.slot_id == world.local_slot:
            world.vfx.add_shake(spec["shake"])

    def update_physics(self, dt, inp, room, world, agent_pack):
        if not self.alive:
            if self.respawn_timer > 0:
                self.respawn_timer -= dt
                if self.respawn_timer <= 0 and (self.lives > 0 or getattr(world, "unlimited_lives", False)):
                    sx, sy, sroom = world.pick_spawn_for(self)
                    self.respawn(sx, sy, sroom, getattr(world, "game_mode", "dm"))
            return

        self.idle_timer += dt
        if self.invuln_timer > 0:
            self.invuln_timer = max(0.0, self.invuln_timer - dt)
        if self.door_grace > 0:
            self.door_grace = max(0.0, self.door_grace - dt)
        if self.hit_flash_timer > 0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.heart_flash_timer > 0:
            self.heart_flash_timer = max(0.0, self.heart_flash_timer - dt)
        if self.shoot_cooldown > 0:
            self.shoot_cooldown = max(0.0, self.shoot_cooldown - dt)
        if self.gun_kick > 0:
            self.gun_kick = max(0.0, self.gun_kick - 30.0 * dt)
        if self.trapped_timer > 0:
            self.trapped_timer = max(0.0, self.trapped_timer - dt)
        if self.melee_timer > 0:
            self.melee_timer = max(0.0, self.melee_timer - dt)
        if self.chat_timer > 0:
            self.chat_timer = max(0.0, self.chat_timer - dt)
        if self.drop_thru_timer > 0:
            self.drop_thru_timer = max(0.0, self.drop_thru_timer - dt)
        if self.jump_buffer_timer > 0:
            self.jump_buffer_timer = max(0.0, self.jump_buffer_timer - dt)
        if self.jetpack_overboost > 0:
            self.jetpack_overboost = max(0.0, self.jetpack_overboost - dt)
        if self.jetpack_visual_hold > 0:
            self.jetpack_visual_hold = max(0.0, self.jetpack_visual_hold - dt)

        hide_exit_handled = False

        if self.burn_timer > 0:
            self.burn_timer -= dt
            self.burn_tick -= dt
            if self.burn_tick <= 0:
                self.burn_tick = 0.60
                self.take_damage(1, self.cx, world, attacker_slot=self.burn_attacker, ignore_shield=True)
                if not self.alive:
                    return

        if self.shield_broken_timer > 0:
            self.shield_broken_timer -= dt
            if self.shield_broken_timer <= 0:
                self.shield_durability = SHIELD_MAX_DURABILITY * 0.55
                world.vfx.add_text(self.cx, self.y - 10, "SHIELD READY", (95, 205, 255))
        elif not self.shield_up and self.shield_durability < SHIELD_MAX_DURABILITY:
            self.shield_durability = min(SHIELD_MAX_DURABILITY, self.shield_durability + 7.0 * dt)

        for pid in self.power_cooldowns:
            if self.power_cooldowns[pid] > 0:
                self.power_cooldowns[pid] = max(0.0, self.power_cooldowns[pid] - dt)
            if self.power_timers[pid] > 0:
                self.power_timers[pid] = max(0.0, self.power_timers[pid] - dt)

        if inp.get("crawl_pressed"):
            self.crawl_hold_time = 0.0
            self.set_crawl(not self.crawling, room)
        elif inp.get("crawl_held"):
            self.crawl_hold_time += dt
            if not self.crawling and self.crawl_hold_time >= 0.16:
                self.set_crawl(True, room)
        elif inp.get("crawl_released"):
            if self.crawl_hold_time >= 0.22 and self.crawling:
                self.set_crawl(False, room)

        if inp.get("shield_pressed"):
            self.toggle_shield(world.audio, world.vfx)
        if inp.get("cycle_power"):
            self.cycle_power(1)
            world.audio.play("menu_move")
        if inp.get("next_gun"):
            self.cycle_weapon(1)
            world.audio.play("menu_move")
        if inp.get("use_power"):
            self.activate_power(world)
        if inp.get("dash_pressed"):
            self.activate_power(world, "phase_dash")
        if inp.get("grenade_pressed"):
            world.throw_grenade(self)
        if inp.get("mine_pressed"):
            world.place_mine(self)
        if self.hidden_box_id is not None:
            # Interact, jump, or movement all give a clear way out on keyboard and touch.
            # Mark the action consumed so the same E press cannot hide the player again
            # later in this update after clearing hidden_box_id.
            wants_cover_exit = any(inp.get(key) for key in (
                "door_pressed", "jump_pressed", "left", "right", "up", "down", "jetpack",
            )) or inp.get("dash_pressed")
            if wants_cover_exit:
                world.leave_hide_box(self)
                hide_exit_handled = True
            if self.hidden_box_id is not None:
                self.vx = self.vy = 0.0
                return

        move_dir = (1 if inp.get("right") else 0) - (1 if inp.get("left") else 0)
        self.run_intent = move_dir != 0
        if move_dir != 0 and not inp.get("mouse_aim_active"):
            self.facing = move_dir

        if inp.get("mouse_aim_active"):
            self.aim_angle = inp["aim_angle"]
            # Hysteresis: the sprite only flips when the cursor is clearly on the other side,
            # so a cursor hovering over the avatar can no longer make it flicker left/right.
            aim_cos = math.cos(self.aim_angle)
            if aim_cos > 0.22:
                self.facing = 1
            elif aim_cos < -0.22:
                self.facing = -1
        else:
            ay = (-1 if inp.get("up") else 0) + (1 if inp.get("down") else 0)
            ax = move_dir if (move_dir != 0 or ay == 0) else 0
            if ax == 0 and ay == 0:
                ax = self.facing
            self.aim_angle = math.atan2(ay, ax)

        room_ropes = getattr(room, "ropes", [])
        rope = min(room_ropes, key=lambda r: abs(float(r["x"]) - self.cx), default=None)
        near_rope = bool(rope and abs(float(rope["x"]) - self.cx) <= 10.0 and float(rope["y1"]) - 10 <= self.cy <= float(rope["y2"]) + 10)
        boost_requested = bool(inp.get("jetpack") and (self.jetpack_fuel > 1.0 or self.jetpack_overboost > 0))
        self.climbing = bool(near_rope and not self.crawling and (inp.get("up") or inp.get("down")) and not boost_requested)

        max_spd = 132.0 if not self.is_bot else 96.0
        if self.crawling:
            max_spd *= 0.56
        elif self.shield_up:
            max_spd *= 0.74
        if self.power_active("double_jump"):
            max_spd *= 1.20
        if self.power_active("chrono_slow"):
            max_spd *= 1.15

        if self.trapped_timer > 0:
            self.vx = 0.0
            self.vy = min(0.0, self.vy)
            self.jetpack_active = False
        elif self.power_active("phase_dash"):
            self.vx = self.dash_vx
            self.vy = self.dash_vy
            if len(world.vfx.ghosts) < 6 and random.random() < 0.55:
                side = "r" if self.facing >= 0 else "l"
                spr = agent_pack[side]["crawl" if self.crawling else "run"][0]
                world.vfx.ghosts.append(GhostTrail(self.x - 2, self.y, spr, tint=(0, 245, 225), life=0.12))
            world.dash_damage_check(self)
        elif self.climbing:
            self.vx = move_dir * 48.0
            self.vy = (1 if inp.get("down") else -1 if inp.get("up") else 0) * 88.0
            self.jetpack_active = False
        else:
            accel = 980.0 if self.on_ground else 680.0
            if move_dir == 0 and self.on_ground:
                accel = 3200.0  # stop almost instantly when you let go, so no sliding-run
            target_vx = move_dir * max_spd
            if self.vx < target_vx:
                self.vx = min(target_vx, self.vx + accel * dt)
            elif self.vx > target_vx:
                self.vx = max(target_vx, self.vx - accel * dt)

            if self.on_ground:
                self.coyote_timer = 0.12
                self.air_jumps_left = 2 if self.power_active("double_jump") else (1 if self.has_power("double_jump") else 0)
            else:
                self.coyote_timer = max(0.0, self.coyote_timer - dt)

            if inp.get("jump_pressed"):
                self.jump_buffer_timer = 0.12

            if inp.get("jump_released") and self.vy < -68.0 and not self.jetpack_active:
                self.vy *= 0.56

            if self.jump_buffer_timer > 0:
                if inp.get("down") and self.on_ground and not self.crawling and inp.get("jump_pressed"):
                    if room.standing_on_oneway_only(self.rect):
                        self.drop_thru_timer = 0.20
                        self.on_ground = False
                        self.y += 2.0
                        self.jump_buffer_timer = 0.0
                    else:
                        self._do_jump(world, False)
                        self.jump_buffer_timer = 0.0
                elif self.coyote_timer > 0:
                    if self.crawling and self.can_stand_up(room):
                        self.set_crawl(False, room)
                    if not self.crawling:
                        self._do_jump(world, False)
                        self.jump_buffer_timer = 0.0
                elif inp.get("jump_pressed") and self.air_jumps_left > 0 and not self.crawling:
                    self.air_jumps_left -= 1
                    self._do_jump(world, True)
                    self.jump_buffer_timer = 0.0

            # Jetpack Thrust (holds steady flight pose for 0.18s while feathering so avatar NEVER flickers!)
            self.jetpack_active = False
            if inp.get("jetpack") and (self.jetpack_fuel > 1.0 or self.jetpack_overboost > 0):
                if self.crawling and self.can_stand_up(room):
                    self.set_crawl(False, room)
                if not self.crawling:
                    self.jetpack_active = True
                    self.jetpack_visual_hold = 0.20
                    self.jetpack_idle_timer = 0.55
                    if self.jetpack_overboost <= 0:
                        self.jetpack_fuel = max(0.0, self.jetpack_fuel - 24.0 * dt)
                    self.vy = max(-166.0, self.vy - 690.0 * dt)
                    jx = self.cx - self.facing * 5
                    jy = self.y + 14
                    world.vfx.emit_jetpack(jx, jy)
                    world.audio.play("jetpack")
            else:
                if self.jetpack_idle_timer > 0:
                    self.jetpack_idle_timer -= dt
                else:
                    regen = 36.0 if self.on_ground else 8.0
                    self.jetpack_fuel = min(JETPACK_MAX_FUEL, self.jetpack_fuel + regen * dt)

            self.vy = min(330.0, self.vy + 540.0 * dt)

        self._move_and_collide(dt, room, world)

        if inp.get("door_pressed") and self.door_grace <= 0 and not hide_exit_handled:
            world.try_use_door_or_terminal(self)

        if inp.get("shoot"):
            self.fire_weapon(world, aim_override=inp.get("bot_fire_angle"))

        if self.climbing:
            self.anim_timer += dt * (5.5 if abs(self.vy) > 4.0 else 1.2)
        elif self.run_intent and self.on_ground and abs(self.vx) > 8.0:
            # Stride speed follows real ground speed; nothing animates while standing still.
            self.anim_timer += dt * (abs(self.vx) / 132.0) * (1.45 if not self.crawling else 0.95)
        elif not self.run_intent or not self.on_ground:
            if not self.crawling:
                self.anim_timer = 0.0

    def _do_jump(self, world, is_double):
        self.vy = -222.0 if not is_double else -208.0
        self.on_ground = False
        self.coyote_timer = 0.0
        if is_double:
            world.audio.play("double_jump")
            world.vfx.shockwaves.append(Shockwave(self.cx, self.y + self.h, max_radius=16.0, speed=150.0, color=(90, 235, 255)))
        else:
            world.audio.play("jump")

    def _move_and_collide(self, dt, room, world):
        self.x += self.vx * dt
        self.x = max(2.0, min(room.pixel_w - self.w - 2.0, self.x))
        r = self.rect
        for tile_rect in room.get_solid_rects_near(r):
            if r.colliderect(tile_rect):
                if self.vx > 0:
                    self.x = float(tile_rect.left - self.w)
                elif self.vx < 0:
                    self.x = float(tile_rect.right)
                self.vx = 0.0
                r = self.rect

        old_bottom = self.y + self.h
        self.y += self.vy * dt
        self.on_ground = False
        r = self.rect
        for tile_rect in room.get_solid_rects_near(r):
            if r.colliderect(tile_rect):
                if self.vy > 0:
                    self.y = float(tile_rect.top - self.h)
                    self.vy = 0.0
                    self.on_ground = True
                elif self.vy < 0:
                    self.y = float(tile_rect.bottom)
                    self.vy = 0.0
                r = self.rect

        if self.vy >= 0 and self.drop_thru_timer <= 0:
            r = self.rect
            for ow_rect in room.get_oneway_rects_near(r):
                if r.colliderect(ow_rect) and old_bottom <= ow_rect.top + 4.5:
                    self.y = float(ow_rect.top - self.h)
                    self.vy = 0.0
                    self.on_ground = True
                    break

        # Ground probe: a body resting on the floor sits less than a pixel above it after each
        # gravity tick, so the integer hitbox misses the tile for several frames and the avatar
        # used to flip idle -> falling -> idle (visible shaking). Look 1px below and stay grounded.
        if not self.on_ground and 0.0 <= self.vy < 60.0:
            probe = self.rect.move(0, 1)
            feet = self.y + self.h
            for tile_rect in room.get_solid_rects_near(probe):
                if probe.colliderect(tile_rect) and tile_rect.top >= feet - 1.5:
                    self.y = float(tile_rect.top - self.h)
                    self.vy = 0.0
                    self.on_ground = True
                    break
            if not self.on_ground and self.drop_thru_timer <= 0:
                for ow_rect in room.get_oneway_rects_near(probe):
                    if probe.colliderect(ow_rect) and feet <= ow_rect.top + 1.5 and ow_rect.top >= feet - 1.5:
                        self.y = float(ow_rect.top - self.h)
                        self.vy = 0.0
                        self.on_ground = True
                        break

        # Rooms can have an open sky edge, but the player must stay inside the playable
        # room. Clamp the body instead of letting jetpack thrust escape the map.
        if self.y < 1.0:
            self.y = 1.0
            if self.vy < 0.0:
                self.vy = 0.0
            self.on_ground = False

        if room.touches_hazard(self.rect):
            self.take_damage(2, self.cx, world, ignore_shield=True)
            if self.alive:
                self.vy = -175.0

        if self.y > room.pixel_h + 32:
            self.take_damage(self.hp, self.cx, world, ignore_shield=True)

    def draw(self, surf, cam_x, cam_y, assets, vfx, is_local=False):
        """100% solid, never-blinking, never-vanishing character draw flush with the ground!"""
        if not self.alive:
            return
        if self.hidden_box_id is not None:
            return

        spr, pose, frame = self._body_sprite_info(assets)
        if self.cosmetics and self.hit_flash_timer <= 0:
            spr = assets.compose_agent_cosmetics(spr, self.char_idx, pose, frame, self.cosmetics, self.facing)

        # Exact flush ground alignment: bottom boot pixel sits directly on `self.y + self.h`.
        # floor() (not round()) keeps the sprite locked to the same pixel grid as the camera,
        # which removes the 1px left/right/up/down shimmer while moving or standing.
        draw_x = int(math.floor(self.cx - cam_x - spr.get_width() * 0.5))
        draw_y = int(math.floor(self.y + self.h - cam_y - spr.get_height() + 1))

        # Only dim remote opponents when THEY use Optical Camo; local player stays 100% solid & clear!
        invis = self.power_active("invisibility")
        if invis:
            cloaked = spr.copy()
            cloaked.set_alpha(65 if is_local else 48)
            surf.blit(cloaked, (draw_x, draw_y))
        elif not is_local and self.power_active("stealth_camo"):
            cloaked = spr.copy()
            cloaked.set_alpha(55)
            surf.blit(cloaked, (draw_x, draw_y))
        else:
            surf.blit(spr, (draw_x, draw_y))

        # Pulsing Force-Field Aura Ring for spawn/hurt invulnerability or Stealth Camo (replaces blinking!)
        if self.invuln_timer > 0 or self.door_grace > 0:
            pulse_col = (0, 235, 255) if int(self.idle_timer * 16) % 2 == 0 else (180, 250, 255)
            pygame.draw.ellipse(surf, pulse_col, (int(self.x - cam_x - 3), int(self.y - cam_y - 2), self.w + 6, self.h + 4), 1)
        elif is_local and self.camo_timer > 0:
            pygame.draw.ellipse(surf, (95, 255, 145), (int(self.x - cam_x - 3), int(self.y - cam_y - 2), self.w + 6, self.h + 4), 1)

        # Draw aimed Weapon
        wid = "pistol" if self.shield_up else self.current_weapon
        gun_rot = assets.get_rotated_gun(wid, self.aim_angle, self.facing)
        reach = 4.5 - self.gun_kick
        gx = int(math.floor(self.cx - cam_x + math.cos(self.aim_angle) * reach - gun_rot.get_width() * 0.5 + 0.5))
        gy = int(math.floor((self.y + 5 if self.crawling else self.cy) - cam_y + math.sin(self.aim_angle) * (reach * 0.7) - gun_rot.get_height() * 0.5 + 0.5))
        if not is_local and self.camo_timer > 0:
            g_cloak = gun_rot.copy()
            g_cloak.set_alpha(45)
            surf.blit(g_cloak, (gx, gy))
        else:
            surf.blit(gun_rot, (gx, gy))

        # Draw Police Riot Shield in front when raised
        if self.shield_up and self.shield_durability > 0:
            frac = self.shield_durability / SHIELD_MAX_DURABILITY
            st = "ok" if frac > 0.66 else ("cracked" if frac > 0.33 else "critical")
            sh_spr = assets.shields[st if self.facing >= 0 else (st + "_l")]
            sh_x = int(round(self.cx - cam_x + self.facing * 8 - sh_spr.get_width() * 0.5))
            sh_y = int(round(self.y + self.h - cam_y - sh_spr.get_height() + 1))
            surf.blit(sh_spr, (sh_x, sh_y))

        if self.umbrella_kind and self.umbrella_durability > 0:
            umbrella = self._umbrella_sprite()
            surf.blit(umbrella, (int(self.cx - cam_x - 16), int(self.cy - cam_y - 16)))

        if self.melee_timer > 0:
            ang = self.aim_angle
            arc = (0.22 - self.melee_timer) / 0.22
            ang += (arc - 0.5) * 0.9
            x1 = self.cx + math.cos(ang) * 12 - cam_x
            y1 = self.cy + math.sin(ang) * 12 - cam_y
            x2 = self.cx + math.cos(ang) * 30 - cam_x
            y2 = self.cy + math.sin(ang) * 30 - cam_y
            pygame.draw.line(surf, (30, 16, 30), (int(x1), int(y1)), (int(x2), int(y2)), 5)
            pygame.draw.line(surf, (255, 120, 190), (int(x1), int(y1)), (int(x2), int(y2)), 3)

        # Overhead distinct Username + Heart Bar (shown for all opponents & teammates!)
        if not is_local and self.camo_timer <= 0:
            nx = int(self.cx - cam_x)
            ny = int(self.y - cam_y - 12)
            assets.draw_text(surf, self.name, nx, ny, self.color, size="sm", center=True)
            bw = 20
            bx = nx - bw // 2
            by = ny + 5
            pygame.draw.rect(surf, (12, 14, 22), (bx - 1, by - 1, bw + 2, 4))
            pygame.draw.rect(surf, (245, 52, 74), (bx, by, int(bw * max(0.0, self.hp / self.max_hp)), 2))
        if self.chat_timer > 0 and self.chat_text:
            assets.draw_text(surf, self.chat_text, int(self.cx - cam_x), int(self.y - cam_y - 20), (255, 240, 150), size="sm", center=True)
        if self.drone_active and self.power_active("remote_drone"):
            dx, dy = int(self.drone_x - cam_x), int(self.drone_y - cam_y)
            owner_x, owner_y = int(self.cx - cam_x), int(self.cy - cam_y - 4)
            pygame.draw.line(surf, (17, 29, 42), (owner_x, owner_y), (dx, dy), 2)
            pygame.draw.line(surf, (78, 168, 194), (owner_x, owner_y), (dx, dy), 1)
            draw_sprite_stack_vehicle(
                surf, "drone", (dx, dy), roll=self.drone_roll,
                facing=self.facing, phase=self.idle_timer,
                tint=(93, 173, 203) if self.drone_controller_slot == self.slot_id else (198, 142, 241),
            )
            frac = max(0.0, min(1.0, self.drone_hp / max(1, self.drone_max_hp)))
            pygame.draw.arc(surf, (18, 26, 38), (dx - 15, dy - 12, 30, 22), -math.pi * 0.85, math.pi * 0.85, 2)
            pygame.draw.arc(surf, (86, 230, 255), (dx - 15, dy - 12, 30, 22), -math.pi * 0.85, -math.pi * 0.85 + frac * math.pi * 1.7, 2)


class Enemy:
    """Singleplayer Mission Impossible 3 x Contra Enemy (flush ground alignment & fairer dodgeable shots!)."""

    SPECS = {
        "guard": {"hp": 4, "speed": 50.0, "w": 11, "h": 21, "score": 100, "cd": 1.45, "dmg": 2},
        "shield_guard": {"hp": 8, "speed": 38.0, "w": 12, "h": 21, "score": 180, "cd": 1.55, "dmg": 2},
        "sniper": {"hp": 4, "speed": 32.0, "w": 11, "h": 21, "score": 160, "cd": 2.15, "dmg": 3},
        "rpg_heavy": {"hp": 9, "speed": 34.0, "w": 12, "h": 21, "score": 240, "cd": 2.45, "dmg": 5},
        "drone": {"hp": 4, "speed": 64.0, "w": 14, "h": 11, "score": 130, "cd": 1.60, "dmg": 2},
        "turret": {"hp": 7, "speed": 0.0, "w": 14, "h": 13, "score": 175, "cd": 1.25, "dmg": 2},
        "boss": {"hp": 78, "speed": 48.0, "w": 30, "h": 36, "score": 1500, "cd": 0.92, "dmg": 3},
    }

    def __init__(self, eid, kind, x, y, room_id=0):
        self.id = eid
        self.kind = kind
        spec = self.SPECS.get(kind, self.SPECS["guard"])
        self.room_id = room_id
        self.x = float(x)
        self.y = float(y)
        self.vx = 0.0
        self.vy = 0.0
        self.w = spec["w"]
        self.h = spec["h"]
        self.max_hp = spec["hp"]
        self.hp = spec["hp"]
        self.speed = spec["speed"]
        self.score_val = spec["score"]
        self.base_cd = spec["cd"]
        self.dmg = spec["dmg"]
        self.facing = -1
        self.aim_angle = math.pi
        self.alive = True
        self.shoot_timer = random.uniform(0.6, 1.5)
        self.patrol_dir = random.choice([-1, 1])
        self.patrol_timer = random.uniform(1.2, 2.6)
        self.hit_flash = 0.0
        self.stun_timer = 0.0
        self.burn_timer = 0.0
        self.burn_tick = 0.0
        self.shield_hp = 18 if kind == "shield_guard" else 0
        self.anim = random.uniform(0, 5)
        self.boss_phase = 0
        self._hit_mask_cache = {}

    @property
    def cx(self):
        return self.x + self.w * 0.5

    @property
    def cy(self):
        return self.y + self.h * 0.5

    @property
    def rect(self):
        return pygame.Rect(int(self.x), int(self.y), self.w, self.h)

    def take_damage(self, dmg, source_x, world, attacker_agent=None, ignore_shield=False, shield_contact=False):
        if not self.alive:
            return False
        if self.shield_hp > 0 and not ignore_shield and (shield_contact or (source_x - self.cx) * self.facing > -2):
            self.shield_hp = max(0, self.shield_hp - dmg * 2)
            world.audio.play("shield_block", 0.75)
            world.vfx.emit_sparks(self.cx + self.facing * 7, self.cy, 3, 0 if self.facing > 0 else math.pi, 0.7, (80, 160), (110, 210, 255))
            if self.shield_hp == 0:
                world.audio.play("shield_break", 0.8)
                world.vfx.add_text(self.cx, self.y - 8, "SHIELD BROKE", (110, 215, 255))
            return False

        self.hp -= dmg
        self.hit_flash = 0.09
        world.audio.play("hit", 0.75)
        world.vfx.emit_blood_or_hit(self.cx, self.cy, (255, 80, 90))

        if attacker_agent and attacker_agent.power_active("vampire"):
            attacker_agent.leech_hits += 1
            if attacker_agent.leech_hits >= 2:
                attacker_agent.leech_hits = 0
                attacker_agent.heal_half_hearts(1, world.vfx, world.audio)

        if self.hp <= 0:
            self.alive = False
            if self.kind in ("boss", "rpg_heavy"):
                world.vfx.hitstop = max(world.vfx.hitstop, 0.032)
            world.vfx.emit_explosion(self.cx, self.cy, radius=34.0 if self.kind == "boss" else 17.0)
            world.audio.play("explosion" if self.kind in ("boss", "drone", "turret", "rpg_heavy") else "death", 0.8)
            if attacker_agent:
                attacker_agent.kills += 1
                attacker_agent.score += self.score_val
                if attacker_agent.has_power("vampire"):
                    attacker_agent.heal_half_hearts(1, world.vfx, world.audio)
            world.maybe_spawn_drop(self.cx, self.cy, self.room_id, guaranteed=self.kind in ("rpg_heavy", "boss"))
        return True

    def update(self, dt, room, target, world):
        if not self.alive:
            return
        self.anim += dt
        if self.hit_flash > 0:
            self.hit_flash = max(0.0, self.hit_flash - dt)
        if self.stun_timer > 0:
            self.stun_timer -= dt
            return

        if self.burn_timer > 0:
            self.burn_timer -= dt
            self.burn_tick -= dt
            if self.burn_tick <= 0:
                self.burn_tick = 0.50
                self.take_damage(1, self.cx, world, ignore_shield=True)
                if not self.alive:
                    return

        can_see = (
            target is not None
            and target.alive
            and target.room_id == self.room_id
            and target.camo_timer <= 0
            and math.hypot(target.cx - self.cx, target.cy - self.cy) < (295.0 if self.kind == "boss" else 220.0)
        )
        if can_see and self.kind != "drone" and not room.has_line_of_sight(self.cx, self.cy - 2, target.cx, target.cy - 2):
            can_see = False

        if self.kind == "turret":
            if room.emp_disabled_timer > 0:
                return
            if can_see:
                self.aim_angle = math.atan2(target.cy - self.cy, target.cx - self.cx)
                self.shoot_timer -= dt
                if self.shoot_timer <= 0:
                    self.shoot_timer = self.base_cd
                    world.spawn_projectile(
                        -1, "enemy", self.room_id, self.cx + math.cos(self.aim_angle) * 8, self.cy + math.sin(self.aim_angle) * 8,
                        math.cos(self.aim_angle) * 175.0, math.sin(self.aim_angle) * 175.0, self.dmg, "bullet", (255, 88, 100)
                    )
                    world.audio.play("pistol", 0.5)
            return

        if self.kind == "drone":
            if can_see:
                dx = target.cx - self.cx
                dy = (target.y - 36.0) - self.cy
                dist = max(1.0, math.hypot(dx, dy))
                self.vx = (dx / dist) * self.speed
                self.vy = (dy / dist) * self.speed
                self.facing = 1 if dx >= 0 else -1
                self.shoot_timer -= dt
                if self.shoot_timer <= 0:
                    self.shoot_timer = self.base_cd
                    ang = math.atan2(target.cy - self.cy, target.cx - self.cx)
                    world.spawn_projectile(-1, "enemy", self.room_id, self.cx, self.cy + 4, math.cos(ang) * 165.0, math.sin(ang) * 165.0, self.dmg, "bullet", (255, 95, 110))
                    world.audio.play("pistol", 0.45)
            else:
                self.patrol_timer -= dt
                if self.patrol_timer <= 0:
                    self.patrol_timer = 1.8
                    self.patrol_dir *= -1
                self.vx = self.patrol_dir * self.speed * 0.6
                self.vy = math.sin(self.anim * 3.0) * 20.0
            nx, ny = self.x + self.vx * dt, self.y + self.vy * dt
            if not room.rect_collides_solid(pygame.Rect(int(nx), int(self.y), self.w, self.h)):
                self.x = nx
            else:
                self.patrol_dir *= -1
            if not room.rect_collides_solid(pygame.Rect(int(self.x), int(ny), self.w, self.h)):
                self.y = ny
            return

        if can_see:
            dx = target.cx - self.cx
            self.facing = 1 if dx >= 0 else -1
            self.aim_angle = math.atan2(target.cy - self.cy, target.cx - self.cx)
            if abs(dx) > (95.0 if self.kind != "shield_guard" else 55.0):
                self.vx = self.facing * self.speed
            elif abs(dx) < 38.0 and self.kind == "sniper":
                self.vx = -self.facing * self.speed
            else:
                self.vx = 0.0
            self.shoot_timer -= dt
            if self.shoot_timer <= 0:
                self.shoot_timer = self.base_cd
                self._fire_at(target, world)
        else:
            self.patrol_timer -= dt
            if self.patrol_timer <= 0:
                self.patrol_timer = random.uniform(1.4, 2.8)
                self.patrol_dir *= -1
            self.facing = self.patrol_dir
            self.vx = self.patrol_dir * self.speed * 0.6

        ahead_x = self.cx + self.facing * 10
        foot_y = self.y + self.h + 4
        if not room.is_solid_px(ahead_x, foot_y) and not room.is_oneway_px(ahead_x, foot_y) and not can_see:
            self.patrol_dir *= -1
            self.vx = 0.0

        self.vy = min(300.0, self.vy + 520.0 * dt)
        self.x = max(2.0, min(room.pixel_w - self.w - 2.0, self.x + self.vx * dt))
        r = self.rect
        for tr in room.get_solid_rects_near(r):
            if r.colliderect(tr):
                self.x = float(tr.left - self.w) if self.vx > 0 else float(tr.right)
                self.vx = 0.0
                self.patrol_dir *= -1
                r = self.rect

        old_b = self.y + self.h
        self.y += self.vy * dt
        r = self.rect
        for tr in room.get_solid_rects_near(r):
            if r.colliderect(tr):
                self.y = float(tr.top - self.h) if self.vy > 0 else float(tr.bottom)
                self.vy = 0.0
                r = self.rect
        if self.vy >= 0:
            r = self.rect
            for ow in room.get_oneway_rects_near(r):
                if r.colliderect(ow) and old_b <= ow.top + 4.5:
                    self.y = float(ow.top - self.h)
                    self.vy = 0.0
                    break

    def _fire_at(self, target, world):
        ang = math.atan2(target.cy - self.cy, target.cx - self.cx)
        mx = self.cx + self.facing * 8
        my = self.cy - 2
        if self.kind == "rpg_heavy":
            world.spawn_projectile(-1, "enemy", self.room_id, mx, my, math.cos(ang) * 145.0, math.sin(ang) * 145.0, self.dmg, "rocket", (255, 95, 55))
            world.audio.play("rpg", 0.6)
        elif self.kind == "sniper":
            world.spawn_projectile(-1, "enemy", self.room_id, mx, my, math.cos(ang) * 265.0, math.sin(ang) * 265.0, self.dmg, "bullet", (135, 255, 110))
            world.audio.play("rail", 0.45)
        elif self.kind == "boss":
            self.boss_phase = (self.boss_phase + 1) % 3
            if self.boss_phase == 0:
                for off in (-0.34, -0.17, 0.0, 0.17, 0.34):
                    fa = ang + off
                    world.spawn_projectile(-1, "enemy", self.room_id, self.cx, self.cy, math.cos(fa) * 175.0, math.sin(fa) * 175.0, 2, "bullet", (255, 80, 105))
                world.audio.play("shotgun", 0.65)
            elif self.boss_phase == 1:
                world.spawn_projectile(-1, "enemy", self.room_id, self.cx, self.cy, math.cos(ang) * 165.0, math.sin(ang) * 165.0, 4, "rocket", (255, 110, 45))
                world.audio.play("rpg", 0.65)
            else:
                world.spawn_projectile(-1, "enemy", self.room_id, self.cx, self.cy, math.cos(ang) * 185.0, math.sin(ang) * 185.0 - 65.0, 3, "plasma", (110, 255, 165))
                world.audio.play("plasma", 0.65)
        else:
            world.spawn_projectile(-1, "enemy", self.room_id, mx, my, math.cos(ang) * 170.0, math.sin(ang) * 170.0, self.dmg, "bullet", (255, 95, 95))
            world.audio.play("pistol", 0.5)

    def _body_sprite(self, assets):
        pack = assets.enemy_sprites.get(self.kind, assets.enemy_sprites["guard"])
        side = "r" if (self.facing >= 0 or self.kind == "turret") else "l"
        bank = pack[("flash_" + side) if self.hit_flash > 0 else side]
        idx = int(self.anim * 8) % len(bank) if (abs(self.vx) > 5 or self.kind in ("drone", "boss")) else 0
        return bank[idx]

    def hit_parts(self, assets, cam_x=0.0, cam_y=0.0):
        spr = self._body_sprite(assets)
        x = int(round(self.cx - cam_x - spr.get_width() * 0.5))
        if self.kind == "turret":
            y = int(round(self.y - cam_y))
        elif self.kind == "drone":
            y = int(round(self.cy - cam_y - spr.get_height() * 0.5))
        else:
            y = int(round(self.y + self.h - cam_y - spr.get_height() + 1))
        parts = [(_surface_mask(self._hit_mask_cache, spr), pygame.Rect(x, y, *spr.get_size()))]
        if self.shield_hp > 0:
            stage = "ok" if self.shield_hp > 10 else "critical"
            shield = assets.shields[stage if self.facing >= 0 else stage + "_l"]
            sx = int(round(self.cx - cam_x + self.facing * 7 - 5))
            sy = int(round(self.y + self.h - cam_y - shield.get_height() + 1))
            parts.append((_surface_mask(self._hit_mask_cache, shield), pygame.Rect(sx, sy, *shield.get_size())))
        return parts

    def hit_test_point(self, x, y, assets, cam_x=0.0, cam_y=0.0):
        px, py = int(x - cam_x), int(y - cam_y)
        for mask, rect in self.hit_parts(assets, cam_x, cam_y):
            ox, oy = px - rect.x, py - rect.y
            if 0 <= ox < rect.w and 0 <= oy < rect.h and mask.get_at((ox, oy)):
                return True
        return False

    def collision_region_at(self, x, y, assets, cam_x=0.0, cam_y=0.0):
        px, py = int(x - cam_x), int(y - cam_y)
        parts = self.hit_parts(assets, cam_x, cam_y)
        for mask, rect in reversed(parts[1:]):
            ox, oy = px - rect.x, py - rect.y
            if 0 <= ox < rect.w and 0 <= oy < rect.h and mask.get_at((ox, oy)):
                return "shield"
        if not parts:
            return None
        mask, rect = parts[0]
        ox, oy = px - rect.x, py - rect.y
        if not (0 <= ox < rect.w and 0 <= oy < rect.h and mask.get_at((ox, oy))):
            return None
        rx = ox / max(1, rect.w)
        ry = oy / max(1, rect.h)
        if ry < 0.27:
            return "head"
        if ry >= 0.76 or rx < 0.20 or rx > 0.80:
            return "limb"
        return "torso"

    def hit_overlaps(self, other, assets, cam_x=0.0, cam_y=0.0):
        return _masks_overlap(self.hit_parts(assets, cam_x, cam_y), other.hit_parts(assets, cam_x, cam_y))

    def draw(self, surf, cam_x, cam_y, assets, vfx):
        if not self.alive:
            return
        spr = self._body_sprite(assets)

        # Exact flush ground alignment for enemies too!
        sx = int(round(self.cx - cam_x - spr.get_width() * 0.5))
        if self.kind == "turret":
            sy = int(round(self.y - cam_y))
        elif self.kind == "drone":
            sy = int(round(self.cy - cam_y - spr.get_height() * 0.5))
        else:
            sy = int(round(self.y + self.h - cam_y - spr.get_height() + 1))
        surf.blit(spr, (sx, sy))

        if self.kind == "turret":
            cx, cy = int(self.cx - cam_x), int(self.cy - cam_y)
            pygame.draw.line(surf, (180, 195, 220), (cx, cy), (int(cx + math.cos(self.aim_angle) * 9), int(cy + math.sin(self.aim_angle) * 9)), 2)

        if self.kind == "sniper" and self.shoot_timer < 0.55 and self.stun_timer <= 0:
            cx, cy = int(self.cx - cam_x), int(self.cy - cam_y - 2)
            pygame.draw.line(surf, (255, 45, 70), (cx, cy), (int(cx + math.cos(self.aim_angle) * 140), int(cy + math.sin(self.aim_angle) * 140)), 1)

        if self.shield_hp > 0:
            st = "ok" if self.shield_hp > 10 else "critical"
            sh = assets.shields[st if self.facing >= 0 else (st + "_l")]
            surf.blit(sh, (int(self.cx - cam_x + self.facing * 7 - 5), int(self.y + self.h - cam_y - sh.get_height() + 1)))

        if self.stun_timer > 0:
            assets.draw_text(surf, "EMP!", int(self.cx - cam_x), int(self.y - cam_y - 9), (95, 255, 200), center=True)

        if self.kind == "boss":
            bw = 38
            bx = int(self.cx - cam_x - bw // 2)
            by = int(self.y - cam_y - 10)
            pygame.draw.rect(surf, (16, 12, 22), (bx - 1, by - 1, bw + 2, 5))
            pygame.draw.rect(surf, (255, 58, 82), (bx, by, int(bw * max(0.0, self.hp / self.max_hp)), 3))
