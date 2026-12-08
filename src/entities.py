"""Gameplay entities: Agent (Contra x MI3 x Mini Militia), Projectiles, Doors, Lasers, Pickups, Enemies."""
import math
import random
import pygame
from src.config import (
    TILE_SIZE,
    MAX_HALF_HEARTS,
    SHIELD_MAX_DURABILITY,
    JETPACK_MAX_FUEL,
    WEAPONS,
    WEAPON_ORDER,
    POWERS,
    POWER_BY_ID,
)
from src.assets import white_flash_copy
from src.vfx import GhostTrail, LightningArc, Shockwave, PixelParticle


class Projectile:
    """Unified high-speed projectile for bullets, flames, RPG rockets, plasma orbs, tesla bolts, and homing missiles."""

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
        self.team = team  # "player", "enemy", or unique mp slot id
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
        self.alive = True
        self.hit_ids = set()

        if kind == "flame":
            self.life = random.uniform(0.32, 0.52)
            self.max_life = self.life
        elif kind == "rocket":
            self.life = 2.4
            self.max_life = 2.4
        elif kind == "plasma":
            self.bounces = max(self.bounces, 2)
            self.life = 2.1
            self.max_life = 2.1
        elif kind == "missile":
            self.homing = True
            self.life = 2.2
            self.max_life = 2.2

    def update(self, dt, room, targets, vfx):
        if not self.alive:
            return False
        self.life -= dt
        if self.life <= 0:
            if self.kind in ("rocket", "plasma", "missile"):
                self.alive = False
                return "explode"
            self.alive = False
            return False

        if self.kind == "rocket":
            # Accelerate rocket slightly + emit smoke trail
            spd = math.hypot(self.vx, self.vy)
            if 1.0 < spd < 360.0:
                scale = (spd + 190.0 * dt) / spd
                self.vx *= scale
                self.vy *= scale
            if random.random() < 0.85 and len(vfx.particles) < 340:
                vfx.particles.append(
                    PixelParticle(
                        self.x,
                        self.y,
                        random.uniform(-18, 18),
                        random.uniform(-22, 12),
                        0.34,
                        3.2,
                        vfx.SMOKE_COLORS,
                        gravity=-18.0,
                        drag=2.5,
                        glow=False,
                    )
                )
        elif self.kind == "missile" and self.homing:
            # Steer smoothly toward nearest hostile target in the same room
            best = None
            best_d = 210.0
            for t in targets:
                if not t.alive or getattr(t, "camo_timer", 0.0) > 0:
                    continue
                d = math.hypot(t.cx - self.x, t.cy - self.y)
                if d < best_d:
                    best_d = d
                    best = t
            if best is not None:
                desired = math.atan2(best.cy - self.y, best.cx - self.x)
                cur = math.atan2(self.vy, self.vx)
                diff = (desired - cur + math.pi) % math.tau - math.pi
                cur += max(-6.8 * dt, min(6.8 * dt, diff))
                spd = max(185.0, math.hypot(self.vx, self.vy))
                self.vx = math.cos(cur) * spd
                self.vy = math.sin(cur) * spd
            if random.random() < 0.65 and len(vfx.particles) < 340:
                vfx.particles.append(
                    PixelParticle(
                        self.x,
                        self.y,
                        0,
                        0,
                        0.22,
                        2.2,
                        [(255, 130, 230), (120, 75, 140)],
                        drag=3.0,
                    )
                )
        elif self.kind == "plasma":
            self.vy += 320.0 * dt
        elif self.kind == "flame":
            self.vy -= 38.0 * dt  # heat rises slightly
            self.vx *= max(0.0, 1.0 - 1.6 * dt)

        nx = self.x + self.vx * dt
        ny = self.y + self.vy * dt

        if room.is_solid_px(nx, ny):
            if self.kind in ("rocket", "missile"):
                self.x, self.y = nx, ny
                self.alive = False
                return "explode"
            if self.bounces > 0 or self.kind == "flame":
                if self.kind != "flame":
                    self.bounces -= 1
                    vfx.emit_sparks(self.x, self.y, 4, math.atan2(-self.vy, -self.vx), 0.7, (70, 160), (255, 225, 95))
                if room.is_solid_px(nx, self.y):
                    self.vx = -self.vx * (0.55 if self.kind == "flame" else 0.88)
                else:
                    self.x = nx
                if room.is_solid_px(self.x, ny):
                    self.vy = -self.vy * (0.45 if self.kind == "flame" else 0.82)
                else:
                    self.y = ny
                if self.kind == "flame" and abs(self.vx) < 12 and abs(self.vy) < 12:
                    self.alive = False
                    return False
                return True
            else:
                vfx.emit_sparks(self.x, self.y, 5, math.atan2(-self.vy, -self.vx), 0.85, (70, 165), self.color)
                self.alive = False
                return False

        self.x = nx
        self.y = ny
        return True

    def draw(self, surf, cam_x, cam_y, vfx):
        sx = int(self.x - cam_x)
        sy = int(self.y - cam_y)
        if self.kind == "flame":
            t = 1.0 - max(0.0, self.life / self.max_life)
            cols = vfx.FIRE_COLORS
            col = cols[min(len(cols) - 1, int(t * (len(cols) - 1)))]
            r = max(2, int(4.5 * (1.0 - t * 0.45)))
            pygame.draw.circle(surf, col, (sx, sy), r)
            vfx.add_light(sx, sy, r * 4 + 6, (255, 130, 35))
        elif self.kind in ("rocket", "missile"):
            ang = math.atan2(self.vy, self.vx)
            tx = int(sx - math.cos(ang) * 6)
            ty = int(sy - math.sin(ang) * 6)
            pygame.draw.line(surf, (220, 228, 240), (tx, ty), (sx, sy), 3)
            pygame.draw.circle(surf, self.color, (sx, sy), 2)
            pygame.draw.circle(surf, (255, 220, 90), (tx, ty), 2)
            vfx.add_light(sx, sy, 18, self.color)
        elif self.kind == "plasma":
            pygame.draw.circle(surf, self.color, (sx, sy), 3)
            pygame.draw.circle(surf, (245, 255, 248), (sx, sy), 1)
            vfx.add_light(sx, sy, 16, self.color)
        elif self.kind == "tesla":
            pygame.draw.circle(surf, (195, 155, 255), (sx, sy), 3)
            pygame.draw.circle(surf, (255, 255, 255), (sx, sy), 1)
            vfx.add_light(sx, sy, 15, (175, 125, 255))
        else:
            ang = math.atan2(self.vy, self.vx)
            x2 = int(sx - math.cos(ang) * 5)
            y2 = int(sy - math.sin(ang) * 5)
            pygame.draw.line(surf, self.color, (x2, y2), (sx, sy), 2)
            surf.set_at((sx, sy), (255, 255, 255))
            vfx.add_light(sx, sy, 10, self.color)


class Agent:
    """Playable or AI/Remote Spy-Commando Agent with Contra + MI3 + Mini Militia mechanics."""

    STAND_W = 11
    STAND_H = 21
    CRAWL_W = 16
    CRAWL_H = 10

    def __init__(self, slot_id, name, color, x, y, room_id=0, lives=5, is_bot=False, is_remote=False):
        self.slot_id = slot_id
        self.name = name
        self.color = color
        self.room_id = room_id
        self.x = float(x)
        self.y = float(y)
        self.vx = 0.0
        self.vy = 0.0
        self.facing = 1
        self.aim_angle = 0.0

        # Minecraft-style 20 Half-Hearts (= 10 full hearts) & 5 Lives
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

        # Movement & MI3 Crawl + Precision Input Buffering
        self.on_ground = False
        self.crawling = False
        self.crawl_hold_time = 0.0
        self.coyote_timer = 0.0
        self.jump_buffer_timer = 0.0
        self.air_jumps_left = 1
        self.drop_thru_timer = 0.0
        self.door_grace = 0.0
        self.anim_timer = 0.0
        self.gun_kick = 0.0

        # Police Riot Shield with Durability
        self.shield_up = False
        self.shield_durability = SHIELD_MAX_DURABILITY
        self.shield_broken_timer = 0.0

        # Limited-time Jetpack
        self.jetpack_fuel = JETPACK_MAX_FUEL
        self.jetpack_active = False
        self.jetpack_idle_timer = 0.0
        self.jetpack_overboost = 0.0

        # Arsenal (starts with infinite IMF Sidearm + Pulse Carbine)
        self.weapons = {"pistol": -1, "carbine": 100}
        self.current_weapon = "carbine"
        self.shoot_cooldown = 0.0

        # 10 Powers System
        self.unlocked_powers = ["double_jump", "phase_dash"]
        self.active_power_idx = 0
        self.power_cooldowns = {p["id"]: 0.0 for p in POWERS}
        self.power_timers = {p["id"]: 0.0 for p in POWERS}
        self.dash_vx = 0.0
        self.dash_vy = 0.0
        self.leech_hits = 0

        # Spy Inventory & Score
        self.keycards = 0
        self.hack_progress = 0.0
        self.kills = 0
        self.deaths = 0
        self.score = 0

        self.is_bot = is_bot
        self.is_remote = is_remote
        self.bot_think_timer = 0.0
        self.bot_goal_door = None
        self.bot_strafe = 1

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
        return self.power_timers.get("stealth_camo", 0.0)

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
        if spec["ammo"] == -1:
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
        idx = (owned.index(self.current_weapon) + step) % len(owned)
        self.current_weapon = owned[idx]

    def cycle_power(self, step=1):
        if self.unlocked_powers:
            self.active_power_idx = (self.active_power_idx + step) % len(self.unlocked_powers)

    def can_stand_up(self, room):
        """Ensure sufficient ceiling clearance before leaving MI3 crawl stance."""
        if not self.crawling:
            return True
        new_y = self.y + self.CRAWL_H - self.STAND_H
        new_x = self.cx - self.STAND_W * 0.5
        test_rect = pygame.Rect(int(new_x), int(new_y), self.STAND_W, self.STAND_H)
        return not room.rect_collides_solid(test_rect)

    def set_crawl(self, want_crawl, room):
        if want_crawl and not self.crawling:
            old_bottom = self.y + self.STAND_H
            old_cx = self.cx
            self.crawling = True
            self.y = old_bottom - self.CRAWL_H
            self.x = old_cx - self.CRAWL_W * 0.5
            # Adjust slightly if horizontal expansion touches a wall
            if room.rect_collides_solid(self.rect):
                for dx in (-3, 3, -5, 5):
                    test = pygame.Rect(int(self.x + dx), int(self.y), self.w, self.h)
                    if not room.rect_collides_solid(test):
                        self.x += dx
                        break
            if self.shield_up:
                self.shield_up = False
        elif not want_crawl and self.crawling:
            if self.can_stand_up(room):
                old_bottom = self.y + self.CRAWL_H
                old_cx = self.cx
                self.crawling = False
                self.y = old_bottom - self.STAND_H
                self.x = old_cx - self.STAND_W * 0.5

    def toggle_shield(self, audio, vfx):
        if self.shield_broken_timer > 0:
            vfx.add_text(self.cx, self.y - 6, "SHIELD REPAIRING!", (255, 95, 110))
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
            self.heart_flash_timer = 0.25
            hearts_str = f"+{gained * 0.5:.1f}".replace(".0", "") + " HEART"
            vfx.add_text(self.cx, self.y - 8, hearts_str, (95, 255, 145))
            if audio:
                audio.play("heal")
            return True
        return False

    def take_damage(self, half_hearts, source_x, world, attacker_slot=None, ignore_shield=False, is_emp=False):
        if not self.alive or self.invuln_timer > 0 or self.door_grace > 0 or self.power_active("phase_dash"):
            return False

        # Check Police Riot Shield frontal block!
        from_front = (source_x - self.cx) * self.facing >= -4.0
        if self.shield_up and self.shield_durability > 0 and from_front and not ignore_shield:
            drain = half_hearts * (15.0 if is_emp else 7.0)
            self.shield_durability = max(0.0, self.shield_durability - drain)
            world.audio.play("shield_block")
            world.vfx.emit_sparks(
                self.cx + self.facing * 8,
                self.cy,
                8,
                0.0 if self.facing > 0 else math.pi,
                0.85,
                (100, 220),
                (95, 205, 255),
            )
            self.vx -= self.facing * 42.0
            if self.shield_durability <= 0:
                self.shield_up = False
                self.shield_broken_timer = 7.0
                world.vfx.hitstop = max(world.vfx.hitstop, 0.032)
                world.audio.play("shield_break")
                world.vfx.add_text(self.cx, self.y - 10, "SHIELD SHATTERED!", (95, 205, 255))
                world.vfx.emit_sparks(self.cx + self.facing * 8, self.cy, 16, 0, math.pi, (90, 240), (140, 225, 255), gravity=260.0)
            else:
                world.vfx.add_text(self.cx, self.y - 8, "BLOCKED", (115, 215, 255), life=0.42)
            return False

        dmg = max(1, int(half_hearts))
        self.hp = max(0, self.hp - dmg)
        self.hit_flash_timer = 0.14
        self.heart_flash_timer = 0.32
        self.invuln_timer = 0.24
        world.audio.play("hurt")
        world.vfx.emit_blood_or_hit(self.cx, self.cy, self.color, count=7)
        world.vfx.add_shake(3.0)
        disp = f"-{dmg * 0.5:.1f}".replace(".0", "") + " HP"
        world.vfx.add_text(self.cx, self.y - 8, disp, (255, 80, 95), life=0.6)

        if self.hp <= 0:
            self.die(world, attacker_slot)
        return True

    def die(self, world, attacker_slot=None):
        if not self.alive:
            return
        self.alive = False
        self.deaths += 1
        self.lives = max(0, self.lives - 1)
        self.shield_up = False
        self.burn_timer = 0.0
        world.audio.play("death")
        world.vfx.emit_explosion(self.cx, self.cy, radius=26.0, color=self.color)
        if attacker_slot is not None and attacker_slot != self.slot_id:
            killer = world.get_agent(attacker_slot)
            if killer:
                killer.kills += 1
                killer.score += 250
                if killer.has_power("vampire"):
                    killer.heal_half_hearts(2, world.vfx, world.audio)
                world.add_killfeed(f"{killer.name} ELIMINATED {self.name}")
        else:
            world.add_killfeed(f"{self.name} DOWN ({self.lives} LIVES LEFT)")

        if self.lives > 0:
            self.respawn_timer = 1.85
        else:
            self.respawn_timer = -1.0

    def respawn(self, x, y, room_id):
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
        self.invuln_timer = 2.2
        self.burn_timer = 0.0
        if "carbine" not in self.weapons or self.weapons.get("carbine", 0) < 60:
            self.weapons["carbine"] = 90

    def activate_power(self, world):
        pid = self.current_power_id
        if self.power_cooldowns.get(pid, 0.0) > 0.0:
            return False
        spec = POWER_BY_ID[pid]
        self.power_cooldowns[pid] = spec["cooldown"]
        self.power_timers[pid] = spec["duration"]

        if pid == "phase_dash":
            ang = self.aim_angle
            if abs(math.cos(ang)) < 0.1 and abs(math.sin(ang)) < 0.1:
                ang = 0.0 if self.facing > 0 else math.pi
            self.dash_vx = math.cos(ang) * 355.0
            self.dash_vy = math.sin(ang) * 265.0
            if self.crawling:
                self.dash_vy = 0.0
                self.dash_vx = self.facing * 340.0
            world.audio.play("dash")
            world.vfx.emit_sparks(self.cx, self.cy, 12, ang + math.pi, 0.65, (100, 230), spec["color"])
        elif pid == "emp_blast":
            world.trigger_emp(self)
        elif pid == "micro_missiles":
            world.fire_micro_missiles(self)
        else:
            world.audio.play("powerup")
            world.vfx.shockwaves.append(Shockwave(self.cx, self.cy, max_radius=34.0, speed=180.0, color=spec["color"]))
            world.vfx.add_text(self.cx, self.y - 10, f"{spec['short']}!", spec["color"])
        return True

    def fire_weapon(self, world):
        if self.shoot_cooldown > 0 or not self.alive:
            return
        # When Police Riot Shield is raised, fire braced one-handed IMF Sidearm through shield port!
        wid = "pistol" if self.shield_up else self.current_weapon
        if wid not in self.weapons or (self.weapons[wid] != -1 and self.weapons[wid] <= 0):
            self.current_weapon = "pistol"
            wid = "pistol"

        spec = WEAPONS[wid]
        cd = spec["cooldown"]
        if self.power_active("overcharge"):
            cd *= 0.78
        self.shoot_cooldown = cd

        if self.weapons[wid] > 0:
            self.weapons[wid] -= 1
            if self.weapons[wid] == 0:
                world.vfx.add_text(self.cx, self.y - 10, f"{spec['short']} EMPTY!", (255, 175, 75))
                self.cycle_weapon(-1)

        # Compute muzzle position & spread fan
        ang = self.aim_angle
        if self.crawling:
            # Prone crawling keeps low horizontal/shallow firing line
            if math.cos(ang) >= 0:
                ang = max(-0.28, min(0.18, ang))
            else:
                if ang > 0:
                    ang = max(math.pi - 0.18, ang)
                else:
                    ang = min(-math.pi + 0.28, ang)

        muzzle_dist = 10.0 if not self.crawling else 12.0
        mx = self.cx + math.cos(ang) * muzzle_dist
        my = (self.y + 5.0 if self.crawling else self.cy - 1.0) + math.sin(ang) * (muzzle_dist * 0.65)

        dmg = spec["damage"] * (2 if self.power_active("overcharge") else 1)
        bounces = 3 if self.power_active("ricochet") else (1 if self.has_power("ricochet") else 0)

        # Contra Spread-Bullet multiplier
        extra_angles = [0.0]
        if wid not in ("rpg", "railgun") and self.has_power("spread_bullet"):
            if self.power_active("spread_bullet"):
                extra_angles = [-0.28, -0.14, 0.0, 0.14, 0.28]
            else:
                extra_angles = [-0.15, 0.0, 0.15]

        if spec["kind"] == "rail":
            world.fire_railgun(self, mx, my, ang, dmg)
            world.audio.play("rail")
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
            }
            world.audio.play(snd_map.get(wid, "carbine"))
            for fan_off in extra_angles:
                for _ in range(spec["pellets"]):
                    jitter = random.uniform(-spec["spread"], spec["spread"])
                    fa = ang + fan_off + jitter
                    spd = spec["speed"] * random.uniform(0.94, 1.06)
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

        # Recoil, tactile weapon kickback, shell casings, muzzle flash, screen shake
        self.gun_kick = min(4.2, 1.6 + spec["shake"] * 0.45)
        self.vx -= math.cos(ang) * spec["recoil"] * 0.32
        if not self.on_ground:
            self.vy -= math.sin(ang) * spec["recoil"] * 0.22
        world.vfx.emit_muzzle(
            mx,
            my,
            ang,
            spec["color"],
            casing=spec["kind"] == "bullet",
            facing=self.facing,
        )
        world.vfx.add_light(mx - world.cam_x, my - world.cam_y, 20, spec["color"])
        if self.slot_id == world.local_slot:
            world.vfx.add_shake(spec["shake"])

    def update_physics(self, dt, inp, room, world, agent_frames):
        """Update full movement, crawl, jump/double-jump, jetpack, shield, powers, and tile collisions."""
        if not self.alive:
            if self.respawn_timer > 0:
                self.respawn_timer -= dt
                if self.respawn_timer <= 0 and self.lives > 0:
                    sx, sy, sroom = world.pick_spawn_for(self)
                    self.respawn(sx, sy, sroom)
            return

        # Timers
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
        if self.drop_thru_timer > 0:
            self.drop_thru_timer = max(0.0, self.drop_thru_timer - dt)
        if self.jump_buffer_timer > 0:
            self.jump_buffer_timer = max(0.0, self.jump_buffer_timer - dt)
        if self.jetpack_overboost > 0:
            self.jetpack_overboost = max(0.0, self.jetpack_overboost - dt)

        # Flamethrower / hazard burn DoT
        if self.burn_timer > 0:
            self.burn_timer -= dt
            self.burn_tick -= dt
            if random.random() < 0.45 and len(world.vfx.particles) < 340:
                world.vfx.particles.append(
                    PixelParticle(self.cx + random.uniform(-4, 4), self.cy, 0, -35, 0.24, 2.5, world.vfx.FIRE_COLORS, glow=True)
                )
            if self.burn_tick <= 0:
                self.burn_tick = 0.55
                self.take_damage(1, self.cx, world, attacker_slot=self.burn_attacker, ignore_shield=True)
                if not self.alive:
                    return

        # Shield repair & passive regeneration when stowed
        if self.shield_broken_timer > 0:
            self.shield_broken_timer -= dt
            if self.shield_broken_timer <= 0:
                self.shield_durability = SHIELD_MAX_DURABILITY * 0.55
                world.vfx.add_text(self.cx, self.y - 8, "SHIELD READY", (95, 205, 255))
        elif not self.shield_up and self.shield_durability < SHIELD_MAX_DURABILITY:
            self.shield_durability = min(SHIELD_MAX_DURABILITY, self.shield_durability + 6.5 * dt)

        # Powers cooldowns & active durations
        for pid in self.power_cooldowns:
            if self.power_cooldowns[pid] > 0:
                self.power_cooldowns[pid] = max(0.0, self.power_cooldowns[pid] - dt)
            if self.power_timers[pid] > 0:
                self.power_timers[pid] = max(0.0, self.power_timers[pid] - dt)

        # Handle Crawl input (supports both tap-to-toggle AND hold-to-crawl + low vent ceiling safety!)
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

        # Horizontal movement
        move_dir = (1 if inp.get("right") else 0) - (1 if inp.get("left") else 0)
        if move_dir != 0 and not inp.get("mouse_aim_active"):
            self.facing = move_dir

        # Aiming angle (mouse 360 or Contra 8-directional keyboard)
        if inp.get("mouse_aim_active"):
            self.aim_angle = inp["aim_angle"]
            self.facing = 1 if math.cos(self.aim_angle) >= 0 else -1
        else:
            ay = (-1 if inp.get("up") else 0) + (1 if inp.get("down") else 0)
            ax = move_dir
            if ax == 0 and ay == 0:
                ax = self.facing
            self.aim_angle = math.atan2(ay, ax)

        max_spd = 132.0
        if self.crawling:
            max_spd = 72.0
        elif self.shield_up:
            max_spd = 96.0
        if self.power_active("double_jump"):
            max_spd *= 1.22
        if self.power_active("chrono_slow"):
            max_spd *= 1.15

        if self.power_active("phase_dash"):
            self.vx = self.dash_vx
            self.vy = self.dash_vy
            if random.random() < 0.8:
                spr = agent_frames["crawl"][0] if self.crawling else agent_frames["run"][0]
                if self.facing < 0:
                    spr = pygame.transform.flip(spr, True, False)
                world.vfx.ghosts.append(GhostTrail(self.x - 2, self.y - 2, spr, tint=(0, 245, 225), life=0.18))
            # Damage enemies touched during Phase Dash!
            world.dash_damage_check(self)
        else:
            accel = 980.0 if self.on_ground else 680.0
            target_vx = move_dir * max_spd
            if self.vx < target_vx:
                self.vx = min(target_vx, self.vx + accel * dt)
            elif self.vx > target_vx:
                self.vx = max(target_vx, self.vx - accel * dt)

            # Coyote time (120ms), Jump Buffering (120ms) & Variable Jump Height!
            if self.on_ground:
                self.coyote_timer = 0.12
                max_aj = 2 if self.power_active("double_jump") else (1 if self.has_power("double_jump") else 0)
                self.air_jumps_left = max_aj
            else:
                self.coyote_timer = max(0.0, self.coyote_timer - dt)

            if inp.get("jump_pressed"):
                self.jump_buffer_timer = 0.12

            # Variable jump height cut when Jump key is released early while rising
            if inp.get("jump_released") and self.vy < -68.0 and not self.jetpack_active:
                self.vy *= 0.56

            # Execute buffered jump or drop through one-way catwalks (Down + Jump)
            if self.jump_buffer_timer > 0:
                if inp.get("down") and self.on_ground and not self.crawling and inp.get("jump_pressed"):
                    if room.standing_on_oneway_only(self.rect):
                        self.drop_thru_timer = 0.20
                        self.on_ground = False
                        self.y += 2.0
                        self.jump_buffer_timer = 0.0
                    else:
                        self._do_jump(room, world, False)
                        self.jump_buffer_timer = 0.0
                elif self.coyote_timer > 0:
                    if self.crawling and self.can_stand_up(room):
                        self.set_crawl(False, room)
                    if not self.crawling:
                        self._do_jump(room, world, False)
                        self.jump_buffer_timer = 0.0
                elif inp.get("jump_pressed") and self.air_jumps_left > 0 and not self.crawling:
                    self.air_jumps_left -= 1
                    self._do_jump(room, world, True)
                    self.jump_buffer_timer = 0.0

            # Jetpack Thrust (limited fuel!)
            self.jetpack_active = False
            if inp.get("jetpack") and (self.jetpack_fuel > 1.0 or self.jetpack_overboost > 0):
                if self.crawling and self.can_stand_up(room):
                    self.set_crawl(False, room)
                if not self.crawling:
                    self.jetpack_active = True
                    self.jetpack_idle_timer = 0.55
                    if self.jetpack_overboost <= 0:
                        self.jetpack_fuel = max(0.0, self.jetpack_fuel - 24.5 * dt)
                    self.vy = max(-168.0, self.vy - 690.0 * dt)
                    jx = self.cx - self.facing * 5
                    jy = self.y + 14
                    world.vfx.emit_jetpack(jx, jy)
                    world.vfx.add_light(jx - world.cam_x, jy - world.cam_y, 22, (255, 145, 35))
                    world.audio.play("jetpack")
            else:
                if self.jetpack_idle_timer > 0:
                    self.jetpack_idle_timer -= dt
                else:
                    regen = 36.0 if self.on_ground else 7.5
                    self.jetpack_fuel = min(JETPACK_MAX_FUEL, self.jetpack_fuel + regen * dt)

            # Gravity
            self.vy = min(330.0, self.vy + 540.0 * dt)

        if self.power_active("chrono_slow") and random.random() < 0.35:
            spr = agent_frames["run"][int(self.anim_timer * 10) % 4]
            if self.facing < 0:
                spr = pygame.transform.flip(spr, True, False)
            world.vfx.ghosts.append(GhostTrail(self.x - 2, self.y - 2, spr, tint=(190, 95, 255), life=0.16))

        # Tilemap Axis-Separated Collision Resolution
        self._move_and_collide(dt, room, world)

        # Door Interaction / Hacking (MI3 room transition!)
        if inp.get("door_pressed") and self.door_grace <= 0:
            world.try_use_door_or_terminal(self)

        # Shooting
        if inp.get("shoot"):
            self.fire_weapon(world)

        # Animation clock
        if abs(self.vx) > 10.0 or not self.on_ground:
            self.anim_timer += dt * (1.3 if not self.crawling else 0.9)

    def _do_jump(self, room, world, is_double):
        self.vy = -222.0 if not is_double else -208.0
        self.on_ground = False
        self.coyote_timer = 0.0
        if is_double:
            world.audio.play("double_jump")
            world.vfx.shockwaves.append(Shockwave(self.cx, self.y + self.h, max_radius=20.0, speed=145.0, color=(90, 235, 255)))
            world.vfx.emit_sparks(self.cx, self.y + self.h, 6, math.pi * 0.5, 1.1, (50, 120), (130, 240, 255))
        else:
            world.audio.play("jump")

    def _move_and_collide(self, dt, room, world):
        # X movement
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

        # Y movement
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

        # One-way catwalk collision (only when falling from above and not dropping through)
        if self.vy >= 0 and self.drop_thru_timer <= 0:
            r = self.rect
            for ow_rect in room.get_oneway_rects_near(r):
                if r.colliderect(ow_rect) and old_bottom <= ow_rect.top + 4.5:
                    self.y = float(ow_rect.top - self.h)
                    self.vy = 0.0
                    self.on_ground = True
                    break

        # Floor hazard spikes check
        if room.touches_hazard(self.rect):
            self.take_damage(2, self.cx, world, ignore_shield=True)
            if self.alive:
                self.vy = -170.0

        # Fall out of bounds safeguard
        if self.y > room.pixel_h + 32:
            self.take_damage(self.hp, self.cx, world, ignore_shield=True)

    def draw(self, surf, cam_x, cam_y, assets, vfx, is_local=False):
        if not self.alive:
            return
        # Invulnerability blink
        if self.invuln_timer > 0 and int(self.invuln_timer * 20) % 2 == 1:
            return

        frames = assets.get_agent_frames(self.color)
        if self.crawling:
            idx = int(self.anim_timer * 7) % len(frames["crawl"]) if abs(self.vx) > 8 else 0
            spr = frames["crawl"][idx]
            draw_x = int(self.x - cam_x - 3)
            draw_y = int(self.y - cam_y - 2)
        elif not self.on_ground and not self.jetpack_active and not self.shield_up:
            # Classic Contra Somersault Spin Jump!
            idx = int(self.anim_timer * 14) % len(frames["jump"])
            spr = frames["jump"][idx]
            draw_x = int(self.cx - cam_x - spr.get_width() // 2)
            draw_y = int(self.cy - cam_y - spr.get_height() // 2)
        elif abs(self.vx) > 10:
            idx = int(self.anim_timer * 10) % len(frames["run"])
            spr = frames["run"][idx]
            draw_x = int(self.x - cam_x - 2)
            draw_y = int(self.y - cam_y - 3)
        else:
            spr = frames["idle"][0]
            draw_x = int(self.x - cam_x - 2)
            draw_y = int(self.y - cam_y - 3)

        if self.facing < 0:
            spr = pygame.transform.flip(spr, True, False)

        if self.hit_flash_timer > 0:
            spr = assets.get_flash_sprite(spr)
        elif self.camo_timer > 0:
            spr = spr.copy()
            spr.set_alpha(75 if is_local else 34)

        surf.blit(spr, (draw_x, draw_y))

        # Draw aimed Weapon (using cached quantized rotation + smooth recoil kickback!)
        wid = "pistol" if self.shield_up else self.current_weapon
        gun_rot = assets.get_rotated_gun(wid, self.aim_angle, self.facing)
        if self.camo_timer > 0:
            gun_rot = gun_rot.copy()
            gun_rot.set_alpha(75 if is_local else 30)
        reach = 4.5 - self.gun_kick
        gx = int(self.cx - cam_x + math.cos(self.aim_angle) * reach - gun_rot.get_width() // 2)
        gy = int((self.y + 5 if self.crawling else self.cy) - cam_y + math.sin(self.aim_angle) * (reach * 0.7) - gun_rot.get_height() // 2)
        surf.blit(gun_rot, (gx, gy))

        # Draw Police Riot Shield in front of agent when raised
        if self.shield_up and self.shield_durability > 0:
            frac = self.shield_durability / SHIELD_MAX_DURABILITY
            st = "ok" if frac > 0.66 else ("cracked" if frac > 0.33 else "critical")
            sh_spr = assets.shields[st]
            if self.facing < 0:
                sh_spr = pygame.transform.flip(sh_spr, True, False)
            sh_x = int(self.cx - cam_x + self.facing * 8 - sh_spr.get_width() // 2)
            sh_y = int(self.cy - cam_y - sh_spr.get_height() // 2)
            surf.blit(sh_spr, (sh_x, sh_y))
            vfx.add_light(sh_x + 5, sh_y + 11, 16, (70, 175, 255))

        # Overhead Nameplate & Mini Heart/Shield bar for non-local players/bots
        if not is_local and (self.camo_timer <= 0):
            nx = int(self.cx - cam_x)
            ny = int(self.y - cam_y - 11)
            assets.draw_text(surf, self.name, nx, ny, self.color, size="sm", center=True)
            bw = 18
            bx = nx - bw // 2
            by = ny + 5
            pygame.draw.rect(surf, (25, 16, 24), (bx - 1, by - 1, bw + 2, 4))
            hp_w = int(bw * max(0.0, self.hp / self.max_hp))
            pygame.draw.rect(surf, (240, 48, 68), (bx, by, hp_w, 2))


class Enemy:
    """Singleplayer Mission Impossible 3 x Contra Enemy (Guard, Riot Enforcer, Sniper, Drone, Turret, RPG Heavy, Boss)."""

    SPECS = {
        "guard": {"hp": 5, "speed": 58.0, "w": 11, "h": 21, "score": 100, "cd": 1.15, "dmg": 2},
        "shield_guard": {"hp": 9, "speed": 42.0, "w": 12, "h": 21, "score": 180, "cd": 1.25, "dmg": 2},
        "sniper": {"hp": 4, "speed": 35.0, "w": 11, "h": 21, "score": 160, "cd": 1.9, "dmg": 4},
        "rpg_heavy": {"hp": 10, "speed": 36.0, "w": 12, "h": 21, "score": 240, "cd": 2.2, "dmg": 6},
        "drone": {"hp": 4, "speed": 74.0, "w": 14, "h": 11, "score": 130, "cd": 1.35, "dmg": 2},
        "turret": {"hp": 8, "speed": 0.0, "w": 14, "h": 13, "score": 175, "cd": 0.95, "dmg": 2},
        "boss": {"hp": 85, "speed": 52.0, "w": 30, "h": 36, "score": 1500, "cd": 0.72, "dmg": 3},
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
        self.shoot_timer = random.uniform(0.4, 1.2)
        self.patrol_dir = random.choice([-1, 1])
        self.patrol_timer = random.uniform(1.2, 2.6)
        self.hit_flash = 0.0
        self.stun_timer = 0.0
        self.burn_timer = 0.0
        self.burn_tick = 0.0
        self.shield_hp = 22 if kind == "shield_guard" else 0
        self.anim = random.uniform(0, 5)
        self.boss_phase = 0

    @property
    def cx(self):
        return self.x + self.w * 0.5

    @property
    def cy(self):
        return self.y + self.h * 0.5

    @property
    def rect(self):
        return pygame.Rect(int(self.x), int(self.y), self.w, self.h)

    def take_damage(self, dmg, source_x, world, attacker_agent=None, ignore_shield=False):
        if not self.alive:
            return False
        # Enemy riot shield frontal block
        if self.shield_hp > 0 and not ignore_shield and (source_x - self.cx) * self.facing > -2:
            self.shield_hp = max(0, self.shield_hp - dmg * 2)
            world.audio.play("shield_block", 0.75)
            world.vfx.emit_sparks(self.cx + self.facing * 7, self.cy, 5, 0 if self.facing > 0 else math.pi, 0.8, (80, 180), (110, 210, 255))
            if self.shield_hp == 0:
                world.audio.play("shield_break", 0.8)
                world.vfx.add_text(self.cx, self.y - 6, "GUARD SHIELD BROKE!", (110, 215, 255))
            return False

        self.hp -= dmg
        self.hit_flash = 0.11
        world.audio.play("hit", 0.75)
        world.vfx.emit_blood_or_hit(self.cx, self.cy, (255, 80, 90), count=5)

        if attacker_agent and attacker_agent.power_active("vampire"):
            attacker_agent.leech_hits += 1
            if attacker_agent.leech_hits >= 2:
                attacker_agent.leech_hits = 0
                attacker_agent.heal_half_hearts(1, world.vfx, world.audio)

        if self.hp <= 0:
            self.alive = False
            if self.kind in ("boss", "rpg_heavy"):
                world.vfx.hitstop = max(world.vfx.hitstop, 0.036)
            world.vfx.emit_explosion(self.cx, self.cy, radius=38.0 if self.kind == "boss" else 19.0)
            world.audio.play("explosion" if self.kind in ("boss", "drone", "turret", "rpg_heavy") else "death", 0.8)
            if attacker_agent:
                attacker_agent.kills += 1
                attacker_agent.score += self.score_val
                if attacker_agent.has_power("vampire"):
                    attacker_agent.heal_half_hearts(1, world.vfx, world.audio)
            # Chance to drop tactical supplies or Contra weapon/power capsule!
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
            if random.random() < 0.4 and len(world.vfx.particles) < 340:
                world.vfx.particles.append(
                    PixelParticle(self.cx, self.cy, 0, -28, 0.22, 2.4, world.vfx.FIRE_COLORS, glow=True)
                )
            if self.burn_tick <= 0:
                self.burn_tick = 0.48
                self.take_damage(1, self.cx, world, ignore_shield=True)
                if not self.alive:
                    return

        # Check target visibility (stealth camo hides target!)
        can_see = (
            target is not None
            and target.alive
            and target.room_id == self.room_id
            and target.camo_timer <= 0
            and math.hypot(target.cx - self.cx, target.cy - self.cy) < (310.0 if self.kind == "boss" else 235.0)
        )
        if can_see and not room.has_line_of_sight(self.cx, self.cy - 2, target.cx, target.cy - 2):
            if self.kind != "drone":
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
                        owner_id=-1,
                        team="enemy",
                        room_id=self.room_id,
                        x=self.cx + math.cos(self.aim_angle) * 8,
                        y=self.cy + math.sin(self.aim_angle) * 8,
                        vx=math.cos(self.aim_angle) * 215.0,
                        vy=math.sin(self.aim_angle) * 215.0,
                        damage=self.dmg,
                        kind="bullet",
                        color=(255, 78, 92),
                    )
                    world.audio.play("pistol", 0.55)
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
                    world.spawn_projectile(
                        -1, "enemy", self.room_id, self.cx, self.cy + 4, math.cos(ang) * 195.0, math.sin(ang) * 195.0, self.dmg, "bullet", (255, 95, 110)
                    )
                    world.audio.play("pistol", 0.5)
            else:
                self.patrol_timer -= dt
                if self.patrol_timer <= 0:
                    self.patrol_timer = 1.8
                    self.patrol_dir *= -1
                self.vx = self.patrol_dir * self.speed * 0.65
                self.vy = math.sin(self.anim * 3.2) * 22.0

            nx = self.x + self.vx * dt
            ny = self.y + self.vy * dt
            if not room.rect_collides_solid(pygame.Rect(int(nx), int(self.y), self.w, self.h)):
                self.x = nx
            else:
                self.patrol_dir *= -1
            if not room.rect_collides_solid(pygame.Rect(int(self.x), int(ny), self.w, self.h)):
                self.y = ny
            return

        # Grounded Humanoids & Boss Mech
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

        # Prevent walking off ledges while patrolling
        ahead_x = self.cx + self.facing * 10
        foot_y = self.y + self.h + 4
        if not room.is_solid_px(ahead_x, foot_y) and not room.is_oneway_px(ahead_x, foot_y):
            if not can_see:
                self.patrol_dir *= -1
                self.vx = 0.0

        self.vy = min(300.0, self.vy + 520.0 * dt)
        # X collision
        self.x += self.vx * dt
        self.x = max(2.0, min(room.pixel_w - self.w - 2.0, self.x))
        r = self.rect
        for tr in room.get_solid_rects_near(r):
            if r.colliderect(tr):
                if self.vx > 0:
                    self.x = float(tr.left - self.w)
                elif self.vx < 0:
                    self.x = float(tr.right)
                self.vx = 0.0
                self.patrol_dir *= -1
                r = self.rect
        # Y collision
        old_b = self.y + self.h
        self.y += self.vy * dt
        r = self.rect
        for tr in room.get_solid_rects_near(r):
            if r.colliderect(tr):
                if self.vy > 0:
                    self.y = float(tr.top - self.h)
                    self.vy = 0.0
                elif self.vy < 0:
                    self.y = float(tr.bottom)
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
            world.spawn_projectile(-1, "enemy", self.room_id, mx, my, math.cos(ang) * 165.0, math.sin(ang) * 165.0, self.dmg, "rocket", (255, 95, 55))
            world.audio.play("rpg", 0.65)
        elif self.kind == "sniper":
            world.spawn_projectile(-1, "enemy", self.room_id, mx, my, math.cos(ang) * 330.0, math.sin(ang) * 330.0, self.dmg, "bullet", (135, 255, 110))
            world.audio.play("rail", 0.5)
        elif self.kind == "boss":
            self.boss_phase = (self.boss_phase + 1) % 3
            if self.boss_phase == 0:
                # 5-way Contra boss fan spread!
                for off in (-0.34, -0.17, 0.0, 0.17, 0.34):
                    fa = ang + off
                    world.spawn_projectile(-1, "enemy", self.room_id, self.cx, self.cy, math.cos(fa) * 205.0, math.sin(fa) * 205.0, 2, "bullet", (255, 80, 105))
                world.audio.play("shotgun", 0.7)
            elif self.boss_phase == 1:
                world.spawn_projectile(-1, "enemy", self.room_id, self.cx, self.cy, math.cos(ang) * 185.0, math.sin(ang) * 185.0, 5, "rocket", (255, 110, 45))
                world.audio.play("rpg", 0.7)
            else:
                world.spawn_projectile(-1, "enemy", self.room_id, self.cx, self.cy, math.cos(ang) * 210.0, math.sin(ang) * 210.0 - 70.0, 4, "plasma", (110, 255, 165))
                world.audio.play("plasma", 0.7)
        else:
            world.spawn_projectile(-1, "enemy", self.room_id, mx, my, math.cos(ang) * 210.0, math.sin(ang) * 210.0, self.dmg, "bullet", (255, 90, 95))
            world.audio.play("pistol", 0.55)

    def draw(self, surf, cam_x, cam_y, assets, vfx):
        if not self.alive:
            return
        frames = assets.enemy_sprites.get(self.kind, assets.enemy_sprites["guard"])
        idx = int(self.anim * 6) % len(frames) if (abs(self.vx) > 5 or self.kind in ("drone", "boss")) else 0
        spr = frames[idx]
        if self.facing < 0 and self.kind != "turret":
            spr = pygame.transform.flip(spr, True, False)
        if self.hit_flash > 0:
            spr = assets.get_flash_sprite(spr)
        sx = int(self.x - cam_x - 2)
        sy = int(self.y - cam_y - 2)
        surf.blit(spr, (sx, sy))

        # Turret barrel
        if self.kind == "turret":
            cx = int(self.cx - cam_x)
            cy = int(self.cy - cam_y)
            bx = int(cx + math.cos(self.aim_angle) * 9)
            by = int(cy + math.sin(self.aim_angle) * 9)
            pygame.draw.line(surf, (180, 195, 220), (cx, cy), (bx, by), 2)

        # Sniper telegraph laser sight
        if self.kind == "sniper" and self.shoot_timer < 0.55 and self.stun_timer <= 0:
            cx = int(self.cx - cam_x)
            cy = int(self.cy - cam_y - 2)
            lx = int(cx + math.cos(self.aim_angle) * 140)
            ly = int(cy + math.sin(self.aim_angle) * 140)
            pygame.draw.line(surf, (255, 45, 70), (cx, cy), (lx, ly), 1)

        # Riot Shield for shield_guard
        if self.shield_hp > 0:
            st = "ok" if self.shield_hp > 12 else "critical"
            sh = assets.shields[st]
            if self.facing < 0:
                sh = pygame.transform.flip(sh, True, False)
            surf.blit(sh, (int(self.cx - cam_x + self.facing * 7 - 5), int(self.cy - cam_y - 11)))

        # Stun stars
        if self.stun_timer > 0:
            assets.draw_text(surf, "EMP!", int(self.cx - cam_x), int(self.y - cam_y - 8), (95, 255, 200), center=True)

        # Boss HP bar overhead
        if self.kind == "boss":
            bw = 38
            bx = int(self.cx - cam_x - bw // 2)
            by = int(self.y - cam_y - 9)
            pygame.draw.rect(surf, (20, 15, 25), (bx - 1, by - 1, bw + 2, 5))
            pygame.draw.rect(surf, (255, 58, 82), (bx, by, int(bw * max(0.0, self.hp / self.max_hp)), 3))
