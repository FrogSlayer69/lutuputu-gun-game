"""Multi-room tactical spy & Contra combat world, MI3 doors/lasers/terminals, AI bots, and HUD."""
import math
import random
import pygame
from src.config import (
    INTERNAL_W,
    INTERNAL_H,
    TILE_SIZE,
    PALETTE,
    SHIELD_MAX_DURABILITY,
    JETPACK_MAX_FUEL,
    WEAPONS,
    WEAPON_ORDER,
    POWERS,
    POWER_BY_ID,
    PLAYER_COLORS,
)
from src.entities import Projectile, Agent, Enemy
from src.vfx import LightningArc, Shockwave


class Room:
    """A single room/hall inside a multi-room Mission Impossible 3 style facility or arena."""

    def __init__(self, data):
        self.id = int(data["id"])
        self.name = data.get("name", f"HALL {self.id + 1}")
        self.theme = data.get("theme", "facility")
        self.cols = int(data["cols"])
        self.rows = int(data["rows"])
        self.grid = [list(row) for row in data["grid"]]
        self.pixel_w = self.cols * TILE_SIZE
        self.pixel_h = self.rows * TILE_SIZE

        # Linked doors: {id, x, y, target_room, target_door, label, color, locked}
        self.doors = [dict(d) for d in data.get("doors", [])]
        # Security lasers: {x1, y1, x2, y2, active, blink_period}
        self.lasers = [dict(l) for l in data.get("lasers", [])]
        # Hackable security terminals: {x, y, hacked}
        self.terminals = [dict(t) for t in data.get("terminals", [])]
        # Explosive barrels: {x, y, hp, alive}
        self.barrels = [
            {"x": float(b["x"]), "y": float(b["y"]), "hp": 3, "alive": True}
            for b in data.get("barrels", [])
        ]
        # Spawns & Pickups
        self.spawns = [tuple(s) for s in data.get("spawns", [(32, self.pixel_h - 48)])]
        self.pickups = [dict(p, alive=True, timer=0.0, bob=random.uniform(0, 6.2)) for p in data.get("pickups", [])]
        self.exit_door = dict(data["exit_door"]) if data.get("exit_door") else None

        self.emp_disabled_timer = 0.0
        self.door_flash = {}  # door_id -> flash timer

    def tile_at(self, tx, ty):
        if tx < 0 or ty < 0 or tx >= self.cols or ty >= self.rows:
            return 1
        return self.grid[ty][tx]

    def is_solid_tile(self, t):
        return t in (1, 3, 5)

    def is_solid_px(self, px, py):
        return self.is_solid_tile(self.tile_at(int(px // TILE_SIZE), int(py // TILE_SIZE)))

    def is_oneway_px(self, px, py):
        return self.tile_at(int(px // TILE_SIZE), int(py // TILE_SIZE)) == 2

    def rect_collides_solid(self, rect):
        x0 = max(0, rect.left // TILE_SIZE)
        x1 = min(self.cols - 1, (rect.right - 1) // TILE_SIZE)
        y0 = max(0, rect.top // TILE_SIZE)
        y1 = min(self.rows - 1, (rect.bottom - 1) // TILE_SIZE)
        if rect.left < 0 or rect.right > self.pixel_w or rect.top < 0:
            return True
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                if self.is_solid_tile(self.grid[ty][tx]):
                    return True
        return False

    def get_solid_rects_near(self, rect):
        out = []
        x0 = max(0, (rect.left // TILE_SIZE) - 1)
        x1 = min(self.cols - 1, (rect.right // TILE_SIZE) + 1)
        y0 = max(0, (rect.top // TILE_SIZE) - 1)
        y1 = min(self.rows - 1, (rect.bottom // TILE_SIZE) + 1)
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                if self.is_solid_tile(self.grid[ty][tx]):
                    out.append(pygame.Rect(tx * TILE_SIZE, ty * TILE_SIZE, TILE_SIZE, TILE_SIZE))
        return out

    def get_oneway_rects_near(self, rect):
        out = []
        x0 = max(0, (rect.left // TILE_SIZE) - 1)
        x1 = min(self.cols - 1, (rect.right // TILE_SIZE) + 1)
        y0 = max(0, (rect.top // TILE_SIZE) - 1)
        y1 = min(self.rows - 1, (rect.bottom // TILE_SIZE) + 1)
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                if self.grid[ty][tx] == 2:
                    out.append(pygame.Rect(tx * TILE_SIZE, ty * TILE_SIZE, TILE_SIZE, 5))
        return out

    def standing_on_oneway_only(self, rect):
        foot_y = (rect.bottom + 1) // TILE_SIZE
        if foot_y >= self.rows:
            return False
        x0 = max(0, rect.left // TILE_SIZE)
        x1 = min(self.cols - 1, (rect.right - 1) // TILE_SIZE)
        saw_ow = False
        for tx in range(x0, x1 + 1):
            t = self.grid[foot_y][tx]
            if self.is_solid_tile(t):
                return False
            if t == 2:
                saw_ow = True
        return saw_ow

    def touches_hazard(self, rect):
        x0 = max(0, rect.left // TILE_SIZE)
        x1 = min(self.cols - 1, (rect.right - 1) // TILE_SIZE)
        y0 = max(0, rect.top // TILE_SIZE)
        y1 = min(self.rows - 1, (rect.bottom - 1) // TILE_SIZE)
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                if self.grid[ty][tx] == 4:
                    spike_rect = pygame.Rect(tx * TILE_SIZE + 1, ty * TILE_SIZE + 6, TILE_SIZE - 2, TILE_SIZE - 6)
                    if rect.colliderect(spike_rect):
                        return True
        return False

    def has_line_of_sight(self, x1, y1, x2, y2):
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(2, int(dist // 10))
        for i in range(1, steps):
            f = i / steps
            if self.is_solid_px(x1 + (x2 - x1) * f, y1 + (y2 - y1) * f):
                return False
        return True


class CombatWorld:
    """Simulates multi-room combat, doors, security systems, pickups, enemies, and multiplayer sync."""

    def __init__(self, level_data, mode, settings, assets, audio, vfx, local_slot=0):
        self.level_data = level_data
        self.mode = mode  # "singleplayer", "multiplayer", or "editor_test"
        self.settings = settings
        self.assets = assets
        self.audio = audio
        self.vfx = vfx
        self.local_slot = local_slot

        self.title = level_data.get("name", "FACILITY")
        self.rooms = {int(r["id"]): Room(r) for r in level_data["rooms"]}
        self.agents = {}
        self.enemies = []
        self.projectiles = []
        self.next_proj_id = 1
        self.next_enemy_id = 1

        self.cam_x = 0.0
        self.cam_y = 0.0
        self.room_wipe_timer = 0.0
        self.room_wipe_label = ""
        self.clock_time = 0.0
        self.killfeed = []  # list of (text, timer)

        self.match_over = False
        self.victory = False
        self.winner_name = ""
        self.net_events_out = []  # queued discrete events for multiplayer sync

        # Spawn Singleplayer enemies
        for r_data in level_data["rooms"]:
            rid = int(r_data["id"])
            for e in r_data.get("enemies", []):
                self.enemies.append(Enemy(self.next_enemy_id, e["kind"], e["x"], e["y"], room_id=rid))
                self.next_enemy_id += 1

    def add_agent(self, slot_id, name, color, lives=5, is_bot=False, is_remote=False):
        start_room = int(self.level_data.get("start_room", 0))
        if start_room not in self.rooms:
            start_room = sorted(self.rooms.keys())[0]
        spawns = self.rooms[start_room].spawns
        sx, sy = spawns[slot_id % len(spawns)]
        if self.mode == "multiplayer" and len(self.rooms) > 1 and slot_id > 0:
            # Spread multiplayer fighters across spawns/rooms for clean tactical starts
            rids = sorted(self.rooms.keys())
            s_rid = rids[slot_id % len(rids)]
            sp = self.rooms[s_rid].spawns
            sx, sy = sp[slot_id % len(sp)]
            start_room = s_rid
        ag = Agent(slot_id, name, color, sx, sy, room_id=start_room, lives=lives, is_bot=is_bot, is_remote=is_remote)
        if self.mode == "multiplayer":
            # Give MP agents extra tactical starter powers so 10-power combat pops right away
            ag.give_power("spread_bullet")
            ag.give_power("phase_dash")
            ag.give_power("double_jump")
        self.agents[slot_id] = ag
        if slot_id == self.local_slot:
            self.snap_camera_to(ag)
        return ag

    def get_agent(self, slot_id):
        return self.agents.get(slot_id)

    @property
    def local_agent(self):
        return self.agents.get(self.local_slot)

    def pick_spawn_for(self, agent):
        if self.mode == "multiplayer":
            rids = sorted(self.rooms.keys())
            rid = random.choice(rids)
            sx, sy = random.choice(self.rooms[rid].spawns)
            return sx, sy, rid
        rid = agent.room_id if agent.room_id in self.rooms else sorted(self.rooms.keys())[0]
        sx, sy = self.rooms[rid].spawns[0]
        return sx, sy, rid

    def snap_camera_to(self, agent):
        room = self.rooms[agent.room_id]
        self.cam_x = max(0.0, min(max(0.0, room.pixel_w - INTERNAL_W), agent.cx - INTERNAL_W * 0.5))
        self.cam_y = max(0.0, min(max(0.0, room.pixel_h - INTERNAL_H), agent.cy - INTERNAL_H * 0.5))

    def add_killfeed(self, msg):
        self.killfeed.append([msg, 4.2])
        if len(self.killfeed) > 4:
            self.killfeed.pop(0)

    def spawn_projectile(self, owner_id, team, room_id, x, y, vx, vy, damage, kind="bullet", color=(255, 235, 130), bounces=0, pierce=False, homing=False):
        p = Projectile(
            self.next_proj_id,
            owner_id,
            team,
            room_id,
            x,
            y,
            vx,
            vy,
            damage,
            kind=kind,
            color=color,
            bounces=bounces,
            pierce=pierce,
            homing=homing,
        )
        self.next_proj_id += 1
        self.projectiles.append(p)
        if owner_id == self.local_slot and self.mode == "multiplayer":
            self.net_events_out.append({
                "t": "shot",
                "slot": owner_id,
                "room": room_id,
                "x": round(x, 1),
                "y": round(y, 1),
                "vx": round(vx, 1),
                "vy": round(vy, 1),
                "dmg": damage,
                "kind": kind,
                "col": list(color),
                "b": bounces,
            })
        return p

    def fire_railgun(self, agent, mx, my, angle, damage):
        """Instant hyper-velocity piercing cyan rail beam that penetrates cover & shields!"""
        room = self.rooms[agent.room_id]
        step = 6.0
        max_dist = 420.0
        ex = mx
        ey = my
        wall_hits = 0
        for i in range(1, int(max_dist / step)):
            px = mx + math.cos(angle) * (i * step)
            py = my + math.sin(angle) * (i * step)
            if px < 0 or py < 0 or px >= room.pixel_w or py >= room.pixel_h:
                ex, ey = px, py
                break
            if room.is_solid_px(px, py):
                wall_hits += 1
                if wall_hits > 3:  # Pierces up to 3 tiles of wall!
                    ex, ey = px, py
                    break
            ex, ey = px, py

        if agent.room_id == self.local_agent.room_id:
            self.vfx.arcs.append(LightningArc(mx, my, ex, ey, color=(0, 255, 240), life=0.20, jitter=1.5))
            self.vfx.emit_sparks(ex, ey, 12, angle + math.pi, 0.8, (90, 230), (0, 255, 240))

        # Hit check along line segment
        if self.mode in ("singleplayer", "editor_test"):
            for e in self.enemies:
                if e.alive and e.room_id == agent.room_id:
                    if self._point_line_dist(e.cx, e.cy, mx, my, ex, ey) <= max(e.w, e.h) * 0.65:
                        e.take_damage(damage, mx, self, attacker_agent=agent, ignore_shield=True)
        else:
            for other in self.agents.values():
                if other.slot_id != agent.slot_id and other.alive and other.room_id == agent.room_id:
                    if self._point_line_dist(other.cx, other.cy, mx, my, ex, ey) <= 11.0:
                        # Railgun pierces riot shields for 50% bleed-through even if raised!
                        bleed = max(2, damage // 2) if other.shield_up else damage
                        other.take_damage(bleed, mx, self, attacker_slot=agent.slot_id, ignore_shield=True)

        # Detonate barrels along beam
        for b in room.barrels:
            if b["alive"] and self._point_line_dist(b["x"] + 6, b["y"] + 8, mx, my, ex, ey) <= 10.0:
                self._explode_at(agent.room_id, b["x"] + 6, b["y"] + 8, 44.0, 8, agent.slot_id)
                b["alive"] = False

        if agent.slot_id == self.local_slot and self.mode == "multiplayer":
            self.net_events_out.append({
                "t": "rail",
                "slot": agent.slot_id,
                "room": agent.room_id,
                "mx": round(mx, 1),
                "my": round(my, 1),
                "ang": round(angle, 3),
                "dmg": damage,
            })

    @staticmethod
    def _point_line_dist(px, py, x1, y1, x2, y2):
        dx = x2 - x1
        dy = y2 - y1
        l2 = dx * dx + dy * dy
        if l2 <= 0.01:
            return math.hypot(px - x1, py - y1)
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
        return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

    def trigger_emp(self, agent):
        """EMP Shockwave Power: vaporizes enemy fire, disables lasers/turrets, cracks shields, stuns!"""
        room = self.rooms[agent.room_id]
        room.emp_disabled_timer = 8.0
        radius = 135.0
        self.audio.play("emp")
        if agent.room_id == self.local_agent.room_id:
            self.vfx.shockwaves.append(Shockwave(agent.cx, agent.cy, max_radius=radius, speed=320.0, color=(85, 255, 200)))
            self.vfx.emit_sparks(agent.cx, agent.cy, 20, 0, math.pi, (110, 260), (95, 255, 215))
            self.vfx.add_text(agent.cx, agent.y - 12, "EMP BLAST!", (85, 255, 200))

        # Vaporize hostile projectiles
        for p in self.projectiles:
            if p.alive and p.room_id == agent.room_id and p.owner_id != agent.slot_id:
                if math.hypot(p.x - agent.cx, p.y - agent.cy) <= radius:
                    p.alive = False

        if self.mode in ("singleplayer", "editor_test"):
            for e in self.enemies:
                if e.alive and e.room_id == agent.room_id and math.hypot(e.cx - agent.cx, e.cy - agent.cy) <= radius:
                    e.shield_hp = 0
                    e.stun_timer = 2.4
                    e.take_damage(3, agent.cx, self, attacker_agent=agent, ignore_shield=True)
                    if agent.room_id == self.local_agent.room_id:
                        self.vfx.arcs.append(LightningArc(agent.cx, agent.cy, e.cx, e.cy, color=(95, 255, 210), life=0.22))
        else:
            for other in self.agents.values():
                if other.slot_id != agent.slot_id and other.alive and other.room_id == agent.room_id:
                    if math.hypot(other.cx - agent.cx, other.cy - agent.cy) <= radius:
                        other.take_damage(3, agent.cx, self, attacker_slot=agent.slot_id, is_emp=True)
                        if agent.room_id == self.local_agent.room_id:
                            self.vfx.arcs.append(LightningArc(agent.cx, agent.cy, other.cx, other.cy, color=(95, 255, 210), life=0.22))

    def fire_micro_missiles(self, agent):
        """Homing Swarm Power: launches 5 heat-seeking micro-missiles!"""
        self.audio.play("rpg", 0.75)
        self.vfx.add_text(agent.cx, agent.y - 12, "SWARM LAUNCH!", (255, 105, 225))
        base = agent.aim_angle
        for off in (-0.55, -0.28, 0.0, 0.28, 0.55):
            ang = base + off
            self.spawn_projectile(
                owner_id=agent.slot_id,
                team=f"agent_{agent.slot_id}" if self.mode == "multiplayer" else "player",
                room_id=agent.room_id,
                x=agent.cx,
                y=agent.y + 3,
                vx=math.cos(ang) * 195.0,
                vy=math.sin(ang) * 195.0 - 35.0,
                damage=3,
                kind="missile",
                color=(255, 95, 220),
                homing=True,
            )

    def dash_damage_check(self, agent):
        r = agent.rect.inflate(6, 4)
        if self.mode in ("singleplayer", "editor_test"):
            for e in self.enemies:
                if e.alive and e.room_id == agent.room_id and e.hit_flash <= 0 and r.colliderect(e.rect):
                    e.take_damage(4, agent.cx, self, attacker_agent=agent, ignore_shield=True)
        else:
            for other in self.agents.values():
                if other.slot_id != agent.slot_id and other.alive and other.room_id == agent.room_id:
                    if other.invuln_timer <= 0 and r.colliderect(other.rect):
                        other.take_damage(4, agent.cx, self, attacker_slot=agent.slot_id)

    def try_use_door_or_terminal(self, agent):
        """Mission Impossible 3 signature Door room-switching & Terminal hacking mechanic."""
        room = self.rooms[agent.room_id]

        # 1. Check nearby Security Terminals
        for term in room.terminals:
            if not term.get("hacked") and math.hypot((term["x"] + 7) - agent.cx, (term["y"] + 10) - agent.cy) <= 22.0:
                term["hacked"] = True
                room.emp_disabled_timer = max(room.emp_disabled_timer, 999.0)
                for l in room.lasers:
                    l["active"] = False
                for d in room.doors:
                    d["locked"] = False
                if room.exit_door:
                    room.exit_door["locked"] = False
                agent.score += 150
                self.audio.play("hack")
                self.vfx.add_text(term["x"] + 7, term["y"] - 6, "SECURITY HACKED!", (80, 255, 150))
                self.vfx.shockwaves.append(Shockwave(term["x"] + 7, term["y"] + 8, max_radius=45.0, speed=180.0, color=(80, 255, 150)))
                return True

        # 2. Check Singleplayer Mission Extraction Door
        if room.exit_door and self.mode in ("singleplayer", "editor_test"):
            ed = room.exit_door
            if math.hypot((ed["x"] + 10) - agent.cx, (ed["y"] + 14) - agent.cy) <= 22.0:
                # Check if boss in room is still alive
                boss_alive = any(e.alive and e.kind == "boss" for e in self.enemies)
                if boss_alive:
                    self.vfx.add_text(ed["x"] + 10, ed["y"] - 6, "DEFEAT BOSS FIRST!", (255, 75, 90))
                    return False
                if ed.get("locked"):
                    if agent.keycards > 0:
                        agent.keycards -= 1
                        ed["locked"] = False
                        self.audio.play("hack")
                        self.vfx.add_text(ed["x"] + 10, ed["y"] - 6, "KEYCARD ACCEPTED!", (255, 220, 75))
                    else:
                        self.vfx.add_text(ed["x"] + 10, ed["y"] - 6, "NEED KEYCARD / HACK!", (255, 85, 95))
                        return False
                self.victory = True
                self.match_over = True
                self.audio.play("win")
                return True

        # 3. Check Multi-Room Linked Doors (Works identically in Singleplayer AND Multiplayer!)
        for door in room.doors:
            dx = door["x"] + 10
            dy = door["y"] + 14
            if math.hypot(dx - agent.cx, dy - agent.cy) <= 22.0:
                if door.get("locked"):
                    if agent.keycards > 0:
                        agent.keycards -= 1
                        door["locked"] = False
                        self.audio.play("hack")
                        self.vfx.add_text(dx, door["y"] - 6, "DOOR UNLOCKED!", (255, 215, 75))
                    else:
                        self.vfx.add_text(dx, door["y"] - 6, "LOCKED! NEED KEYCARD", (255, 75, 90))
                        return False

                target_rid = int(door["target_room"])
                target_did = door.get("target_door")
                if target_rid not in self.rooms:
                    return False
                dest_room = self.rooms[target_rid]
                dest_x, dest_y = dest_room.spawns[0]
                for dd in dest_room.doors:
                    if dd["id"] == target_did:
                        dest_x = dd["x"] + 4
                        dest_y = dd["y"] + 28 - agent.h
                        dest_room.door_flash[dd["id"]] = 0.45
                        break

                room.door_flash[door["id"]] = 0.45
                agent.room_id = target_rid
                agent.x = float(dest_x)
                agent.y = float(dest_y)
                agent.vx = 0.0
                agent.vy = 0.0
                agent.door_grace = 0.65
                self.audio.play("door")

                if agent.slot_id == self.local_slot:
                    self.room_wipe_timer = 0.24
                    self.room_wipe_label = dest_room.name
                    self.snap_camera_to(agent)
                    if self.mode == "multiplayer":
                        self.net_events_out.append({
                            "t": "door",
                            "slot": agent.slot_id,
                            "room": target_rid,
                            "x": round(agent.x, 1),
                            "y": round(agent.y, 1),
                        })
                return True
        return False

    def maybe_spawn_drop(self, x, y, room_id, guaranteed=False):
        if not guaranteed and random.random() > 0.44:
            return
        room = self.rooms[room_id]
        roll = random.random()
        if roll < 0.30:
            kind = "medkit"
            sub = ""
        elif roll < 0.48:
            kind = "fuel"
            sub = ""
        elif roll < 0.64:
            kind = "shield_kit"
            sub = ""
        elif roll < 0.83:
            kind = "weapon"
            sub = random.choice(["carbine", "shotgun", "flamethrower", "rpg", "railgun", "tesla", "minigun", "plasma"])
        else:
            kind = "power"
            sub = random.choice(POWERS)["id"]
        room.pickups.append({
            "kind": kind,
            "sub": sub,
            "x": max(18, min(room.pixel_w - 28, int(x))),
            "y": max(18, min(room.pixel_h - 30, int(y - 6))),
            "respawn": False,
            "alive": True,
            "timer": 0.0,
            "bob": random.uniform(0, 6.2),
        })

    def _explode_at(self, room_id, x, y, radius, max_dmg, owner_slot):
        room = self.rooms[room_id]
        if self.local_agent and self.local_agent.room_id == room_id:
            self.vfx.emit_explosion(x, y, radius=radius)
            self.audio.play("explosion")

        attacker_agent = self.get_agent(owner_slot)
        if self.mode in ("singleplayer", "editor_test"):
            for e in self.enemies:
                if e.alive and e.room_id == room_id:
                    d = math.hypot(e.cx - x, e.cy - y)
                    if d <= radius + max(e.w, e.h) * 0.4:
                        falloff = max(0.35, 1.0 - d / (radius * 1.25))
                        e.take_damage(max(1, int(max_dmg * falloff)), x, self, attacker_agent=attacker_agent)
            # Small self-damage caution only if right on top of blast
            la = self.local_agent
            if la and la.alive and la.room_id == room_id:
                d = math.hypot(la.cx - x, la.cy - y)
                if d <= radius * 0.75 and owner_slot != la.slot_id:
                    falloff = max(0.35, 1.0 - d / radius)
                    la.take_damage(max(1, int(max_dmg * falloff)), x, self, attacker_slot=owner_slot)
        else:
            for ag in self.agents.values():
                if ag.alive and ag.room_id == room_id:
                    d = math.hypot(ag.cx - x, ag.cy - y)
                    if d <= radius:
                        if ag.slot_id == owner_slot and d > radius * 0.48:
                            continue
                        scale = 0.4 if ag.slot_id == owner_slot else 1.0
                        falloff = max(0.35, 1.0 - d / (radius * 1.15))
                        ag.take_damage(max(1, int(max_dmg * falloff * scale)), x, self, attacker_slot=owner_slot)

        # Chain-detonate nearby explosive red barrels!
        for b in room.barrels:
            if b["alive"] and math.hypot((b["x"] + 6) - x, (b["y"] + 8) - y) <= radius * 0.9:
                b["alive"] = False
                self._explode_at(room_id, b["x"] + 6, b["y"] + 8, 44.0, 8, owner_slot)

    def _build_bot_input(self, bot, dt):
        """Tactical Mini-Militia + MI3 Bot Brain: jetpacks, shields, crawls, loots, and traverses doors!"""
        inp = {
            "left": False,
            "right": False,
            "up": False,
            "down": False,
            "crawl_pressed": False,
            "crawl_held": False,
            "crawl_released": False,
            "jump_pressed": False,
            "jetpack": False,
            "door_pressed": False,
            "shield_pressed": False,
            "use_power": False,
            "cycle_power": False,
            "next_gun": False,
            "shoot": False,
            "mouse_aim_active": True,
            "aim_angle": 0.0 if bot.facing > 0 else math.pi,
        }
        if not bot.alive:
            return inp

        bot.bot_think_timer -= dt
        if bot.bot_think_timer <= 0:
            bot.bot_think_timer = random.uniform(0.35, 0.75)
            bot.bot_strafe = random.choice([-1, 1])

        room = self.rooms[bot.room_id]

        # Find nearest living enemy player in the SAME room
        same_room_foes = [
            a for a in self.agents.values()
            if a.slot_id != bot.slot_id and a.alive and a.room_id == bot.room_id and a.camo_timer <= 0
        ]

        if same_room_foes:
            target = min(same_room_foes, key=lambda a: math.hypot(a.cx - bot.cx, a.cy - bot.cy))
            dx = target.cx - bot.cx
            dy = target.cy - bot.cy
            dist = math.hypot(dx, dy)
            inp["aim_angle"] = math.atan2(dy, dx)

            if dist > 95.0:
                inp["right"] = dx > 0
                inp["left"] = dx < 0
            elif dist < 48.0:
                inp["right"] = dx < 0
                inp["left"] = dx > 0
            else:
                inp["right"] = bot.bot_strafe > 0
                inp["left"] = bot.bot_strafe < 0

            # Jetpack flight to match opponent altitude!
            if dy < -22.0 and bot.jetpack_fuel > 18.0:
                inp["jetpack"] = True
            elif random.random() < 0.03 and bot.on_ground:
                inp["jump_pressed"] = True

            # Raise Police Shield tactically when low HP & reloading/under fire
            if bot.hp <= 7 and not bot.shield_up and bot.shield_durability > 35 and random.random() < 0.05:
                inp["shield_pressed"] = True
            elif bot.shield_up and (bot.hp > 11 or random.random() < 0.03):
                inp["shield_pressed"] = True

            if room.has_line_of_sight(bot.cx, bot.cy, target.cx, target.cy) and dist < 260.0:
                inp["shoot"] = True
                if random.random() < 0.025:
                    inp["use_power"] = True
        else:
            # No opponents in this room! Grab nearby pickup OR navigate to a Door to chase opponents into another room!
            any_foes = [a for a in self.agents.values() if a.slot_id != bot.slot_id and a.alive]
            active_pickups = [p for p in room.pickups if p["alive"]]
            goal_x, goal_y = None, None
            want_door = False

            if active_pickups and random.random() < 0.45:
                pk = min(active_pickups, key=lambda p: math.hypot(p["x"] - bot.cx, p["y"] - bot.cy))
                goal_x, goal_y = pk["x"], pk["y"]
            elif any_foes and room.doors:
                foe = any_foes[0]
                # Prefer a door leading directly to foe's room, otherwise any door
                matching = [d for d in room.doors if int(d["target_room"]) == foe.room_id]
                chosen = matching[0] if matching else room.doors[int(self.clock_time) % len(room.doors)]
                goal_x, goal_y = chosen["x"] + 10, chosen["y"] + 14
                want_door = True

            if goal_x is not None:
                dx = goal_x - bot.cx
                dy = goal_y - bot.cy
                inp["right"] = dx > 6
                inp["left"] = dx < -6
                inp["aim_angle"] = 0.0 if dx >= 0 else math.pi
                if dy < -18 and bot.jetpack_fuel > 15:
                    inp["jetpack"] = True
                elif abs(dx) > 10 and bot.on_ground and room.is_solid_px(bot.cx + (12 if dx > 0 else -12), bot.y + bot.h - 4):
                    inp["jump_pressed"] = True
                if want_door and math.hypot(dx, dy) <= 18.0:
                    inp["door_pressed"] = True

        # Ensure bot uncrawls if it ended up crawling outside a vent
        if bot.crawling and bot.can_stand_up(room):
            inp["crawl_pressed"] = True
        return inp

    def update(self, dt, local_input):
        self.clock_time += dt
        if self.room_wipe_timer > 0:
            self.room_wipe_timer = max(0.0, self.room_wipe_timer - dt)

        for item in self.killfeed:
            item[1] -= dt
        self.killfeed = [k for k in self.killfeed if k[1] > 0]

        if self.match_over:
            self.vfx.update(dt)
            return

        # Update rooms (EMP timers, pickup respawns, security lasers)
        for rid, room in self.rooms.items():
            if room.emp_disabled_timer > 0 and room.emp_disabled_timer < 900:
                room.emp_disabled_timer = max(0.0, room.emp_disabled_timer - dt)
            for did in list(room.door_flash.keys()):
                room.door_flash[did] -= dt
                if room.door_flash[did] <= 0:
                    del room.door_flash[did]
            for pk in room.pickups:
                pk["bob"] += dt * 3.4
                if not pk["alive"] and pk.get("respawn", self.mode == "multiplayer"):
                    pk["timer"] -= dt
                    if pk["timer"] <= 0:
                        pk["alive"] = True

        # Update Agents (Local, Bots, and Remote)
        for slot_id, ag in list(self.agents.items()):
            room = self.rooms[ag.room_id]
            frames = self.assets.get_agent_frames(ag.color)
            if ag.is_remote:
                # Smooth remote interpolation & timers
                if ag.hit_flash_timer > 0:
                    ag.hit_flash_timer = max(0.0, ag.hit_flash_timer - dt)
                if ag.invuln_timer > 0:
                    ag.invuln_timer = max(0.0, ag.invuln_timer - dt)
                if ag.door_grace > 0:
                    ag.door_grace = max(0.0, ag.door_grace - dt)
                ag.anim_timer += dt
                if ag.jetpack_active and self.local_agent and ag.room_id == self.local_agent.room_id:
                    self.vfx.emit_jetpack(ag.cx - ag.facing * 5, ag.y + 14)
            elif ag.is_bot:
                bot_inp = self._build_bot_input(ag, dt)
                ag.update_physics(dt, bot_inp, room, self, frames)
            else:
                ag.update_physics(dt, local_input, room, self, frames)

            # Security Laser Beam Checks (Crawl underneath horizontal waist-high MI3 lasers!)
            room = self.rooms[ag.room_id]
            if ag.alive and room.emp_disabled_timer <= 0:
                ag_rect = ag.rect
                for l in room.lasers:
                    if not l.get("active", True):
                        continue
                    period = l.get("blink_period", 0.0)
                    if period > 0 and (int(self.clock_time / period) % 2 == 1):
                        continue
                    lx1, ly1, lx2, ly2 = l["x1"], l["y1"], l["x2"], l["y2"]
                    lrect = pygame.Rect(min(lx1, lx2), min(ly1, ly2), max(2, abs(lx2 - lx1)), max(2, abs(ly2 - ly1)))
                    if ag_rect.colliderect(lrect):
                        ag.take_damage(2, (lx1 + lx2) * 0.5, self, ignore_shield=True)

            # Pickup Collection
            if ag.alive and not ag.is_remote:
                ag_rect = ag.rect.inflate(4, 4)
                for pk in room.pickups:
                    if not pk["alive"]:
                        continue
                    prect = pygame.Rect(int(pk["x"]), int(pk["y"]), 14, 12)
                    if ag_rect.colliderect(prect):
                        self._collect_pickup(ag, pk)

        # Chrono Reflex Bullet-Time slow factor per room
        chrono_rooms = {
            ag.room_id for ag in self.agents.values() if ag.alive and ag.power_active("chrono_slow")
        }

        # Update Singleplayer Enemies
        if self.mode in ("singleplayer", "editor_test"):
            la = self.local_agent
            for e in self.enemies:
                if not e.alive:
                    continue
                edt = dt * (0.35 if e.room_id in chrono_rooms else 1.0)
                e.update(edt, self.rooms[e.room_id], la, self)

        # Update Projectiles across all rooms
        surviving = []
        for p in self.projectiles:
            if not p.alive:
                continue
            room = self.rooms[p.room_id]
            pdt = dt * (0.35 if (p.team == "enemy" and p.room_id in chrono_rooms) else 1.0)
            if self.mode in ("singleplayer", "editor_test"):
                targets = [e for e in self.enemies if e.alive and e.room_id == p.room_id] if p.team == "player" else []
            else:
                targets = [a for a in self.agents.values() if a.alive and a.room_id == p.room_id and a.slot_id != p.owner_id]

            res = p.update(pdt, room, targets, self.vfx)
            if res == "explode":
                rad = 42.0 if p.kind == "rocket" else (28.0 if p.kind == "plasma" else 24.0)
                self._explode_at(p.room_id, p.x, p.y, rad, p.damage, p.owner_id)
                continue
            if not res or not p.alive:
                continue

            # Hit Explosive Barrels
            hit_barrel = False
            for b in room.barrels:
                if b["alive"] and pygame.Rect(int(b["x"]), int(b["y"]), 13, 16).collidepoint(int(p.x), int(p.y)):
                    b["hp"] -= p.damage
                    if b["hp"] <= 0 or p.kind in ("rocket", "plasma", "flame"):
                        b["alive"] = False
                        self._explode_at(p.room_id, b["x"] + 6, b["y"] + 8, 44.0, 8, p.owner_id)
                    hit_barrel = True
                    break
            if hit_barrel and not p.pierce:
                if p.kind in ("rocket", "plasma", "missile"):
                    self._explode_at(p.room_id, p.x, p.y, 34.0, p.damage, p.owner_id)
                p.alive = False
                continue

            # Hit Entities
            if self.mode in ("singleplayer", "editor_test"):
                if p.team == "player":
                    shooter = self.get_agent(p.owner_id)
                    for e in self.enemies:
                        if e.alive and e.room_id == p.room_id and e.id not in p.hit_ids and e.rect.inflate(2, 2).collidepoint(int(p.x), int(p.y)):
                            p.hit_ids.add(e.id)
                            if p.kind in ("rocket", "plasma", "missile"):
                                self._explode_at(p.room_id, p.x, p.y, 40.0 if p.kind == "rocket" else 26.0, p.damage, p.owner_id)
                            else:
                                e.take_damage(p.damage, p.x - p.vx * 0.05, self, attacker_agent=shooter)
                                if p.kind == "flame":
                                    e.burn_timer = 2.2
                                elif p.kind == "tesla":
                                    self._chain_tesla_enemies(p.room_id, e, p.damage, shooter)
                            if not p.pierce and p.kind != "flame":
                                p.alive = False
                                break
                else:
                    la = self.local_agent
                    if la and la.alive and la.room_id == p.room_id and la.rect.collidepoint(int(p.x), int(p.y)):
                        if p.kind in ("rocket", "plasma"):
                            self._explode_at(p.room_id, p.x, p.y, 34.0, p.damage, -1)
                        else:
                            la.take_damage(p.damage, p.x - p.vx * 0.05, self)
                        p.alive = False
            else:
                # Multiplayer hit detection
                shooter = self.get_agent(p.owner_id)
                for ag in self.agents.values():
                    if ag.slot_id == p.owner_id or not ag.alive or ag.room_id != p.room_id:
                        continue
                    if ag.rect.inflate(2, 2).collidepoint(int(p.x), int(p.y)):
                        if p.kind in ("rocket", "plasma", "missile"):
                            self._explode_at(p.room_id, p.x, p.y, 40.0 if p.kind == "rocket" else 26.0, p.damage, p.owner_id)
                        else:
                            dealt = ag.take_damage(p.damage, p.x - p.vx * 0.05, self, attacker_slot=p.owner_id)
                            if dealt and p.kind == "flame":
                                ag.burn_timer = 2.0
                                ag.burn_attacker = p.owner_id
                            if dealt and shooter and shooter.power_active("vampire"):
                                shooter.leech_hits += 1
                                if shooter.leech_hits >= 2:
                                    shooter.leech_hits = 0
                                    shooter.heal_half_hearts(1, self.vfx, self.audio)
                            if p.kind == "tesla":
                                self._chain_tesla_agents(p.room_id, ag, p.damage, p.owner_id)
                        if p.kind != "flame":
                            p.alive = False
                            break

            if p.alive:
                surviving.append(p)
        self.projectiles = surviving

        # Smooth DaFluffyPotato camera lerp following local player inside current room
        la = self.local_agent
        if la:
            cur_room = self.rooms[la.room_id]
            look_ahead_x = math.cos(la.aim_angle) * 24.0
            look_ahead_y = math.sin(la.aim_angle) * 14.0
            target_cx = max(0.0, min(max(0.0, cur_room.pixel_w - INTERNAL_W), la.cx + look_ahead_x - INTERNAL_W * 0.5))
            target_cy = max(0.0, min(max(0.0, cur_room.pixel_h - INTERNAL_H), la.cy + look_ahead_y - INTERNAL_H * 0.5))
            self.cam_x += (target_cx - self.cam_x) * min(1.0, 9.5 * dt)
            self.cam_y += (target_cy - self.cam_y) * min(1.0, 9.5 * dt)
            self.vfx.update(dt, solid_check=cur_room.is_solid_px)

            # Check Victory / Game Over conditions
            if self.mode == "singleplayer" and not la.alive and la.lives <= 0:
                self.match_over = True
                self.victory = False
            elif self.mode == "multiplayer" and len(self.agents) >= 2:
                contenders = [a for a in self.agents.values() if a.alive or a.lives > 0]
                if len(contenders) <= 1:
                    self.match_over = True
                    if contenders:
                        self.winner_name = contenders[0].name
                        self.victory = (contenders[0].slot_id == self.local_slot)
                    else:
                        self.winner_name = "DRAW"
                    self.audio.play("win")

    def _chain_tesla_enemies(self, room_id, primary, dmg, shooter):
        chained = 0
        for e in self.enemies:
            if e.alive and e.room_id == room_id and e.id != primary.id:
                if math.hypot(e.cx - primary.cx, e.cy - primary.cy) <= 82.0:
                    e.take_damage(max(1, dmg - 1), primary.cx, self, attacker_agent=shooter, ignore_shield=True)
                    self.vfx.arcs.append(LightningArc(primary.cx, primary.cy, e.cx, e.cy, color=(185, 130, 255), life=0.16))
                    chained += 1
                    if chained >= 3:
                        break

    def _chain_tesla_agents(self, room_id, primary, dmg, owner_slot):
        chained = 0
        for ag in self.agents.values():
            if ag.alive and ag.room_id == room_id and ag.slot_id not in (primary.slot_id, owner_slot):
                if math.hypot(ag.cx - primary.cx, ag.cy - primary.cy) <= 82.0:
                    ag.take_damage(max(1, dmg - 1), primary.cx, self, attacker_slot=owner_slot)
                    if self.local_agent and self.local_agent.room_id == room_id:
                        self.vfx.arcs.append(LightningArc(primary.cx, primary.cy, ag.cx, ag.cy, color=(185, 130, 255), life=0.16))
                    chained += 1
                    if chained >= 2:
                        break

    def _collect_pickup(self, agent, pk):
        kind = pk["kind"]
        sub = pk.get("sub", "")
        if kind == "medkit":
            if agent.hp >= agent.max_hp:
                return
            agent.heal_half_hearts(6, self.vfx, self.audio)
        elif kind == "shield_kit":
            agent.shield_durability = SHIELD_MAX_DURABILITY
            agent.shield_broken_timer = 0.0
            self.audio.play("powerup")
            self.vfx.add_text(agent.cx, agent.y - 8, "SHIELD 100%!", (90, 205, 255))
        elif kind == "fuel":
            agent.jetpack_fuel = JETPACK_MAX_FUEL
            agent.jetpack_overboost = 4.5
            self.audio.play("powerup")
            self.vfx.add_text(agent.cx, agent.y - 8, "JET OVERBOOST!", (255, 165, 45))
        elif kind == "keycard":
            agent.keycards += 1
            self.audio.play("hack")
            self.vfx.add_text(agent.cx, agent.y - 8, "+KEYCARD!", (255, 220, 65))
        elif kind == "weapon":
            wid = sub if sub in WEAPONS else random.choice(WEAPON_ORDER[1:])
            agent.give_weapon(wid)
            self.audio.play("powerup")
            self.vfx.add_text(agent.cx, agent.y - 8, f"+{WEAPONS[wid]['short']}!", WEAPONS[wid]["color"])
        elif kind == "power":
            pid = sub if sub in POWER_BY_ID else random.choice(POWERS)["id"]
            agent.give_power(pid)
            self.audio.play("powerup")
            spec = POWER_BY_ID[pid]
            self.vfx.add_text(agent.cx, agent.y - 8, f"POWER: {spec['short']}!", spec["color"])

        pk["alive"] = False
        pk["timer"] = 9.5

    def draw(self, surf):
        la = self.local_agent
        if not la:
            return
        room = self.rooms[la.room_id]
        cx = int(self.cam_x)
        cy = int(self.cam_y)

        # 1. Atmospheric Parallax Spy Background
        self._draw_background(surf, room, cx, cy)

        # 2. MI3 Doors, Security Terminals, Exit Doors
        self._draw_doors_and_terminals(surf, room, la, cx, cy)

        # 3. Tilemap
        x0 = max(0, cx // TILE_SIZE)
        x1 = min(room.cols - 1, (cx + INTERNAL_W) // TILE_SIZE + 1)
        y0 = max(0, cy // TILE_SIZE)
        y1 = min(room.rows - 1, (cy + INTERNAL_H) // TILE_SIZE + 1)
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                t = room.grid[ty][tx]
                if t in self.assets.tiles:
                    surf.blit(self.assets.tiles[t], (tx * TILE_SIZE - cx, ty * TILE_SIZE - cy))

        # 4. Security Lasers
        if room.emp_disabled_timer <= 0:
            for l in room.lasers:
                if not l.get("active", True):
                    continue
                period = l.get("blink_period", 0.0)
                if period > 0 and (int(self.clock_time / period) % 2 == 1):
                    continue
                x1p, y1p = int(l["x1"] - cx), int(l["y1"] - cy)
                x2p, y2p = int(l["x2"] - cx), int(l["y2"] - cy)
                pygame.draw.line(surf, (255, 32, 68), (x1p, y1p), (x2p, y2p), 3)
                pygame.draw.line(surf, (255, 215, 225), (x1p, y1p), (x2p, y2p), 1)
                self.vfx.add_light((x1p + x2p) // 2, (y1p + y2p) // 2, 20, (255, 35, 70))

        # 5. Explosive Barrels & Pickups
        for b in room.barrels:
            if b["alive"]:
                surf.blit(self.assets.pickups["barrel"], (int(b["x"] - cx), int(b["y"] - cy)))

        for pk in room.pickups:
            if not pk["alive"]:
                continue
            bob_y = int(math.sin(pk["bob"]) * 2.2)
            px = int(pk["x"] - cx)
            py = int(pk["y"] - cy + bob_y)
            spr = self.assets.pickups.get(pk["kind"], self.assets.pickups["weapon"])
            surf.blit(spr, (px, py))
            glow_col = (0, 225, 255)
            if pk["kind"] == "power" and pk.get("sub") in POWER_BY_ID:
                glow_col = POWER_BY_ID[pk["sub"]]["color"]
            elif pk["kind"] == "weapon" and pk.get("sub") in WEAPONS:
                glow_col = WEAPONS[pk["sub"]]["color"]
            elif pk["kind"] == "medkit":
                glow_col = (255, 65, 85)
            elif pk["kind"] == "fuel":
                glow_col = (255, 155, 35)
            self.vfx.add_light(px + 7, py + 6, 16, glow_col)

        # 6. Back VFX (afterimages & shell casings)
        self.vfx.draw_back(surf, cx, cy)

        # 7. Enemies & Agents in current room
        for e in self.enemies:
            if e.alive and e.room_id == la.room_id:
                e.draw(surf, cx, cy, self.assets, self.vfx)

        for ag in self.agents.values():
            if ag.room_id == la.room_id and ag.slot_id != self.local_slot:
                ag.draw(surf, cx, cy, self.assets, self.vfx, is_local=False)
        la.draw(surf, cx, cy, self.assets, self.vfx, is_local=True)

        # 8. Projectiles in current room
        for p in self.projectiles:
            if p.alive and p.room_id == la.room_id:
                p.draw(surf, cx, cy, self.vfx)

        # 9. Front VFX (sparks, fire, shockwaves, additive dynamic lighting, floating damage text)
        self.vfx.draw_front(
            surf,
            cx,
            cy,
            lambda s, txt, x, y, col, center=True: self.assets.draw_text(s, txt, x, y, col, size="sm", center=center),
        )

        # 10. MI3 Sleek Room-Switch Shutter Wipe Effect
        if self.room_wipe_timer > 0:
            frac = self.room_wipe_timer / 0.24
            bar_h = int((INTERNAL_H // 2) * frac)
            if bar_h > 0:
                pygame.draw.rect(surf, (8, 10, 18), (0, 0, INTERNAL_W, bar_h))
                pygame.draw.rect(surf, (8, 10, 18), (0, INTERNAL_H - bar_h, INTERNAL_W, bar_h))
                pygame.draw.line(surf, PALETTE["ui_accent"], (0, bar_h), (INTERNAL_W, bar_h), 2)
                pygame.draw.line(surf, PALETTE["ui_accent"], (0, INTERNAL_H - bar_h), (INTERNAL_W, INTERNAL_H - bar_h), 2)
            self.assets.draw_text(surf, f">> {self.room_wipe_label} <<", INTERNAL_W // 2, INTERNAL_H // 2, PALETTE["ui_accent"], size="md", center=True)

        # 11. Tactical HUD
        self.draw_hud(surf, la, room)

    def _draw_background(self, surf, room, cx, cy):
        if room.theme == "rooftop":
            surf.fill((14, 18, 34))
            # Parallax city skyscraper skyline
            for i in range(14):
                bx = ((i * 58 - int(cx * 0.22)) % (INTERNAL_W + 80)) - 40
                bh = 75 + (i * 37) % 95
                by = INTERNAL_H - bh
                pygame.draw.rect(surf, (22, 29, 52), (bx, by, 42, bh))
                for wy in range(by + 8, INTERNAL_H - 12, 12):
                    for wx in range(bx + 6, bx + 34, 10):
                        if (wx + wy + i) % 3 != 0:
                            surf.fill((255, 215, 110) if (wx + i) % 5 == 0 else (75, 145, 215), (wx, wy, 4, 5))
        elif room.theme == "vault":
            surf.fill((12, 16, 26))
            # Server racks with blinking telemetry LEDs
            for gx in range(-int(cx * 0.45) % 64, INTERNAL_W + 64, 64):
                pygame.draw.rect(surf, (20, 27, 42), (gx, 24, 36, INTERNAL_H - 36))
                pygame.draw.rect(surf, (34, 46, 70), (gx, 24, 36, INTERNAL_H - 36), 1)
                for ly in range(36, INTERNAL_H - 28, 16):
                    on = (int(self.clock_time * 4) + gx + ly) % 3 == 0
                    col = (0, 230, 255) if on else (35, 65, 90)
                    surf.fill(col, (gx + 6, ly, 8, 3))
                    surf.fill((255, 75, 95) if not on else (45, 75, 95), (gx + 20, ly, 6, 3))
        else:
            surf.fill((15, 19, 30))
            # Industrial spy facility pillars & ceiling lights
            for gx in range(-int(cx * 0.4) % 72, INTERNAL_W + 72, 72):
                pygame.draw.rect(surf, (23, 29, 45), (gx, 0, 22, INTERNAL_H))
                pygame.draw.line(surf, (35, 44, 66), (gx + 21, 0), (gx + 21, INTERNAL_H))
                pygame.draw.rect(surf, (175, 225, 255), (gx + 28, 18, 22, 3))

    def _draw_doors_and_terminals(self, surf, room, la, cx, cy):
        door_key = self.settings.key_name("door")

        # Regular Multi-Room Linked Doors
        for d in room.doors:
            dx = int(d["x"] - cx)
            dy = int(d["y"] - cy)
            col = tuple(d.get("color", (0, 225, 255)))
            if d.get("locked"):
                col = (255, 68, 85)
            flashing = room.door_flash.get(d["id"], 0.0) > 0

            # Spy sliding bulkhead doorframe (20x28)
            pygame.draw.rect(surf, (24, 30, 46), (dx, dy, 20, 28), border_radius=2)
            pygame.draw.rect(surf, col, (dx, dy, 20, 28), 2, border_radius=2)
            if flashing:
                pygame.draw.rect(surf, (215, 250, 255), (dx + 3, dy + 3, 14, 23))
            else:
                pygame.draw.rect(surf, (38, 48, 72), (dx + 3, dy + 4, 6, 22))
                pygame.draw.rect(surf, (38, 48, 72), (dx + 11, dy + 4, 6, 22))
                pygame.draw.line(surf, col, (dx + 10, dy + 4), (dx + 10, dy + 25))
            # Top digital indicator bar
            pygame.draw.rect(surf, col, (dx + 5, dy - 4, 10, 3))
            self.vfx.add_light(dx + 10, dy + 12, 22, col)

            if math.hypot((d["x"] + 10) - la.cx, (d["y"] + 14) - la.cy) <= 26.0:
                lbl = f"[{door_key}] {d.get('label', 'ENTER')}"
                if d.get("locked"):
                    lbl = f"[{door_key}] UNLOCK" if la.keycards > 0 else "LOCKED (KEYCARD)"
                self.assets.draw_text(surf, lbl, dx + 10, dy - 11, col, center=True)

        # Singleplayer Mission Extraction Door
        if room.exit_door:
            ed = room.exit_door
            dx = int(ed["x"] - cx)
            dy = int(ed["y"] - cy)
            col = (255, 75, 90) if ed.get("locked") else (75, 255, 145)
            pygame.draw.rect(surf, (20, 42, 34), (dx, dy, 22, 28), border_radius=2)
            pygame.draw.rect(surf, col, (dx, dy, 22, 28), 2, border_radius=2)
            self.assets.draw_text(surf, "EXIT", dx + 11, dy + 14, col, center=True)
            self.vfx.add_light(dx + 11, dy + 14, 26, col)
            if math.hypot((ed["x"] + 11) - la.cx, (ed["y"] + 14) - la.cy) <= 26.0:
                prompt = f"[{door_key}] EXTRACT!" if not ed.get("locked") else f"[{door_key}] KEYCARD EXIT"
                self.assets.draw_text(surf, prompt, dx + 11, dy - 10, col, center=True)

        # Security Hack Terminals
        for term in room.terminals:
            tx = int(term["x"] - cx)
            ty = int(term["y"] - cy)
            hacked = term.get("hacked", False)
            scol = (75, 255, 145) if hacked else (255, 195, 55)
            pygame.draw.rect(surf, (42, 52, 74), (tx, ty + 6, 14, 14))
            pygame.draw.rect(surf, (16, 22, 34), (tx + 1, ty, 12, 9))
            pygame.draw.rect(surf, scol, (tx + 2, ty + 1, 10, 7), 1)
            surf.fill(scol, (tx + 4, ty + 3, 6, 3))
            self.vfx.add_light(tx + 7, ty + 5, 16, scol)
            if not hacked and math.hypot((term["x"] + 7) - la.cx, (term["y"] + 10) - la.cy) <= 24.0:
                self.assets.draw_text(surf, f"[{door_key}] HACK", tx + 7, ty - 8, scol, center=True)

    def draw_hud(self, surf, la, room):
        """Render Minecraft Half-Heart Bar, 5 Lives, Shield Durability, Jetpack Fuel, Gun, 10 Powers, & Room Radar."""
        # Top-Left Backing Panel
        pygame.draw.rect(surf, (12, 15, 26), (4, 4, 156, 38), border_radius=3)
        pygame.draw.rect(surf, PALETTE["ui_border"], (4, 4, 156, 38), 1, border_radius=3)

        # 1. Minecraft-Style 10 Hearts (20 Half-Hearts!) + Lives Badge
        flash = la.heart_flash_timer > 0 and int(la.heart_flash_timer * 24) % 2 == 0
        for i in range(10):
            hx = 8 + i * 10
            hy = 8
            rem = la.hp - i * 2
            if rem >= 2:
                spr = self.assets.hearts["full"]
            elif rem == 1:
                spr = self.assets.hearts["half"]
            else:
                spr = self.assets.hearts["empty"]
            surf.blit(spr, (hx, hy))
            if flash:
                surf.blit(self.assets.hearts["flash"], (hx, hy))

        self.assets.draw_text(surf, f"x{la.lives} LIVES", 112, 8, PALETTE["ui_gold"], size="sm")

        # 2. Police Riot Shield Durability Bar
        sh_x, sh_y, sh_w = 8, 21, 68
        pygame.draw.rect(surf, (24, 32, 48), (sh_x, sh_y, sh_w, 6))
        sh_frac = max(0.0, la.shield_durability / SHIELD_MAX_DURABILITY)
        sh_col = (255, 75, 95) if la.shield_broken_timer > 0 else ((90, 215, 255) if la.shield_up else (55, 145, 215))
        pygame.draw.rect(surf, sh_col, (sh_x, sh_y, int(sh_w * sh_frac), 6))
        pygame.draw.rect(surf, (110, 145, 190), (sh_x, sh_y, sh_w, 6), 1)
        sh_txt = "BRK" if la.shield_broken_timer > 0 else ("SHLD ON" if la.shield_up else "SHLD")
        self.assets.draw_text(surf, sh_txt, sh_x + 2, sh_y - 2, (235, 248, 255), size="sm")

        # 3. Limited-Time Jetpack Fuel Bar
        jp_x, jp_y, jp_w = 82, 21, 72
        pygame.draw.rect(surf, (38, 26, 18), (jp_x, jp_y, jp_w, 6))
        jp_frac = max(0.0, la.jetpack_fuel / JETPACK_MAX_FUEL)
        jp_col = (255, 230, 85) if la.jetpack_overboost > 0 else PALETTE["fuel"]
        pygame.draw.rect(surf, jp_col, (jp_x, jp_y, int(jp_w * jp_frac), 6))
        pygame.draw.rect(surf, (185, 125, 68), (jp_x, jp_y, jp_w, 6), 1)
        self.assets.draw_text(surf, "JET BOOST" if la.jetpack_overboost > 0 else "JET FUEL", jp_x + 2, jp_y - 2, (255, 245, 225), size="sm")

        # Crawl / Keycard micro-indicators
        status_line = f"STANCE: {'CRAWL' if la.crawling else 'STAND'}"
        if la.keycards > 0:
            status_line += f" | KEYCARD x{la.keycards}"
        self.assets.draw_text(surf, status_line, 8, 30, PALETTE["ui_green"] if la.crawling else PALETTE["muted"], size="sm")

        # Bottom-Left Weapon & Active Power Cards
        pygame.draw.rect(surf, (12, 15, 26), (4, INTERNAL_H - 28, 218, 24), border_radius=3)
        pygame.draw.rect(surf, PALETTE["ui_border"], (4, INTERNAL_H - 28, 218, 24), 1, border_radius=3)

        wid = "pistol" if la.shield_up else la.current_weapon
        wspec = WEAPONS[wid]
        ammo = la.weapons.get(wid, -1)
        ammo_txt = "INF" if ammo == -1 else str(ammo)
        gun_spr = self.assets.guns[wid]
        surf.blit(gun_spr, (8, INTERNAL_H - 21))
        self.assets.draw_text(surf, f"{wspec['short']}:{ammo_txt}", 30, INTERNAL_H - 24, wspec["color"], size="sm")
        self.assets.draw_text(surf, f"[{self.settings.key_name('next_gun')}]GUN", 30, INTERNAL_H - 14, PALETTE["muted"], size="sm")

        # Active of 10 Powers
        pid = la.current_power_id
        pspec = POWER_BY_ID[pid]
        cd = la.power_cooldowns.get(pid, 0.0)
        act = la.power_timers.get(pid, 0.0)
        px = 108
        self.assets.draw_text(surf, f"PWR:{pspec['short']}", px, INTERNAL_H - 24, pspec["color"], size="sm")
        if act > 0:
            pstat = f"ACTIVE {act:.1f}s"
            pcol = PALETTE["ui_green"]
        elif cd > 0:
            pstat = f"WAIT {cd:.1f}s"
            pcol = PALETTE["ui_red"]
        else:
            pstat = f"[{self.settings.key_name('power')}]READY [{self.settings.key_name('cycle_power')}]"
            pcol = PALETTE["white"]
        self.assets.draw_text(surf, pstat, px, INTERNAL_H - 14, pcol, size="sm")

        # Top-Right MI3 Multi-Room Facility Radar & Room Name
        rids = sorted(self.rooms.keys())
        radar_w = max(92, len(rids) * 24 + 14)
        rx = INTERNAL_W - radar_w - 4
        pygame.draw.rect(surf, (12, 15, 26), (rx, 4, radar_w, 32), border_radius=3)
        pygame.draw.rect(surf, PALETTE["ui_border"], (rx, 4, radar_w, 32), 1, border_radius=3)
        self.assets.draw_text(surf, room.name[:16], rx + 5, 6, PALETTE["ui_accent"], size="sm")

        for idx, rid in enumerate(rids):
            nx = rx + 8 + idx * 23
            ny = 19
            is_here = (rid == la.room_id)
            pygame.draw.rect(surf, (25, 58, 74) if is_here else (24, 28, 42), (nx, ny, 18, 12), border_radius=2)
            pygame.draw.rect(surf, PALETTE["ui_accent"] if is_here else (75, 88, 118), (nx, ny, 18, 12), 1, border_radius=2)
            # Draw pulsing blips of players in each room!
            occupants = [a for a in self.agents.values() if a.alive and a.room_id == rid and (a.slot_id == self.local_slot or a.camo_timer <= 0)]
            for oi, occ in enumerate(occupants[:4]):
                surf.fill(occ.color, (nx + 3 + oi * 4, ny + 4, 3, 4))

        # Multiplayer Scoreboard strip or Singleplayer Enemies/Score counter
        if self.mode == "multiplayer":
            sy = 40
            for ag in sorted(self.agents.values(), key=lambda a: (-a.lives, -a.kills)):
                col = ag.color if ag.lives > 0 else PALETTE["muted"]
                txt = f"{ag.name[:7]} ♥{ag.hp / 2:.1f} L:{ag.lives} K:{ag.kills}"
                self.assets.draw_text(surf, txt, INTERNAL_W - 6, sy, col, size="sm", right=True)
                sy += 11
        else:
            rem_enemies = sum(1 for e in self.enemies if e.alive)
            self.assets.draw_text(surf, f"SCORE:{la.score}  HOSTILES:{rem_enemies}", INTERNAL_W - 6, 40, PALETTE["ui_gold"], size="sm", right=True)

        # Killfeed notifications
        ky = INTERNAL_H - 42
        for msg, _ in reversed(self.killfeed):
            self.assets.draw_text(surf, msg, INTERNAL_W - 6, ky, PALETTE["ui_gold"], size="sm", right=True)
            ky -= 11

        # Respawn countdown banner
        if not la.alive and la.lives > 0:
            pygame.draw.rect(surf, (12, 14, 24), (INTERNAL_W // 2 - 84, INTERNAL_H // 2 - 18, 168, 34), border_radius=4)
            pygame.draw.rect(surf, PALETTE["ui_red"], (INTERNAL_W // 2 - 84, INTERNAL_H // 2 - 18, 168, 34), 1, border_radius=4)
            self.assets.draw_text(surf, f"RESPAWNING IN {max(0.1, la.respawn_timer):.1f}s", INTERNAL_W // 2, INTERNAL_H // 2 - 5, PALETTE["ui_red"], size="md", center=True)
            self.assets.draw_text(surf, f"{la.lives} LIVES REMAINING", INTERNAL_W // 2, INTERNAL_H // 2 + 8, PALETTE["white"], size="sm", center=True)
