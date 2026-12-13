"""Fast integration smoke checks for arena setup, connectivity, and controls."""
import copy
import math
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from src.assets import AssetBank
from src.audio import SoundManager
from src.config import FIXED_DT, MP_GAME_MODES, PLAYER_CHARACTERS, Settings, WEAPONS
from src.entities import Projectile
from src.levels import MULTIPLAYER_MAPS, SINGLEPLAYER_LEVELS
from src.vfx import VFXManager
from src.vehicles import draw_sprite_stack_vehicle
from src.world import CombatWorld


class ArenaSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))
        cls.settings = Settings()
        cls.assets = AssetBank()
        cls.audio = SoundManager(cls.settings)
        cls.vfx = VFXManager(cls.settings)
        cls.surface = pygame.Surface((480, 270))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_every_mode_runs_and_draws_on_every_builtin_map(self):
        zero_input = {
            "left": False, "right": False, "up": False, "down": False,
            "shoot": False, "jetpack": False, "mouse_aim_active": False,
            "aim_angle": 0.0,
        }
        for map_data in MULTIPLAYER_MAPS:
            for mode in MP_GAME_MODES:
                with self.subTest(map=map_data["name"], mode=mode["id"]):
                    world = CombatWorld(
                        copy.deepcopy(map_data), "multiplayer", self.settings,
                        self.assets, self.audio, self.vfx, local_slot=0,
                        game_mode=mode["id"], match_duration=60,
                    )
                    world.add_agent(0, "LOCAL", PLAYER_CHARACTERS[0]["color"], char_idx=0)
                    world.add_agent(1, "REMOTE", PLAYER_CHARACTERS[1]["color"], is_remote=True, char_idx=1)
                    world.update(FIXED_DT, zero_input)
                    world.draw(self.surface)
                    self.assertEqual(len(world.agents), 2)
                    self.assertFalse(world.match_over)

    def test_every_builtin_map_room_is_reachable_by_doors(self):
        for map_data in MULTIPLAYER_MAPS:
            with self.subTest(map=map_data["name"]):
                world = CombatWorld(
                    copy.deepcopy(map_data), "multiplayer", self.settings,
                    self.assets, self.audio, self.vfx, local_slot=0,
                )
                start = int(map_data.get("start_room", 0))
                seen = {start}
                todo = [start]
                while todo:
                    room_id = todo.pop()
                    for door in world.rooms[room_id].doors:
                        target = int(door.get("target_room", -1))
                        if target in world.rooms and target not in seen:
                            seen.add(target)
                            todo.append(target)
                self.assertEqual(seen, set(world.rooms))
                for room in world.rooms.values():
                    self.assertGreater(room.pixel_w, 0)
                    self.assertGreater(room.pixel_h, 0)
                    self.assertTrue(room.grid[0][0])
                    self.assertTrue(room.grid[-1][-1])

    def test_base_weapon_and_ability_switching_preserves_original_guns(self):
        self.assertTrue({"rpg", "railgun", "plasma"}.issubset(WEAPONS))
        world = CombatWorld(
            copy.deepcopy(MULTIPLAYER_MAPS[0]), "multiplayer", self.settings,
            self.assets, self.audio, self.vfx, local_slot=0,
        )
        agent = world.add_agent(0, "LOCAL", PLAYER_CHARACTERS[0]["color"], char_idx=0)
        agent.weapons.update({"rpg": 2, "railgun": 2, "plasma": 2})
        agent.current_weapon = "rpg"
        agent.cycle_weapon(1)
        self.assertIn(agent.current_weapon, agent.weapons)
        agent.unlock_all_powers()
        initial = agent.current_power_id
        agent.cycle_power(1)
        self.assertNotEqual(agent.current_power_id, initial)
        agent.toggle_shield(self.audio, self.vfx)
        self.assertTrue(agent.shield_up)

    def test_jetpack_wins_over_rope_climbing_and_stays_inside_room(self):
        world = CombatWorld(
            copy.deepcopy(MULTIPLAYER_MAPS[0]), "multiplayer", self.settings,
            self.assets, self.audio, self.vfx, local_slot=0,
        )
        agent = world.add_agent(0, "LOCAL", PLAYER_CHARACTERS[0]["color"], char_idx=0)
        room = world.rooms[agent.room_id]
        rope = room.ropes[0]
        agent.x = float(rope["x"] - agent.w * 0.5)
        agent.y = float(rope["y1"] + 24)
        agent.vy = 0.0
        agent.on_ground = False
        agent.update_physics(
            FIXED_DT,
            {"up": True, "jetpack": True},
            room,
            world,
            self.assets.get_agent_frames(agent.char_idx),
        )
        self.assertFalse(agent.climbing)
        self.assertTrue(agent.jetpack_active)
        self.assertLess(agent.vy, 0.0)

        class OpenRoom:
            pixel_w, pixel_h = 400, 250
            @staticmethod
            def get_solid_rects_near(_rect):
                return []
            @staticmethod
            def get_oneway_rects_near(_rect):
                return []
            @staticmethod
            def touches_hazard(_rect):
                return False

        agent.y = 0.1
        agent.vy = -80.0
        agent._move_and_collide(FIXED_DT, OpenRoom(), world)
        self.assertEqual(agent.y, 1.0)
        self.assertEqual(agent.vy, 0.0)

    def test_rope_climbing_uses_an_animated_harness_pose(self):
        world = CombatWorld(
            copy.deepcopy(MULTIPLAYER_MAPS[0]), "multiplayer", self.settings,
            self.assets, self.audio, self.vfx, local_slot=0,
        )
        agent = world.add_agent(0, "LOCAL", PLAYER_CHARACTERS[0]["color"], char_idx=0)
        room = world.rooms[agent.room_id]
        rope = room.ropes[0]
        agent.x = float(rope["x"] - agent.w * 0.5)
        agent.y = float(rope["y1"] + 18)
        agent.vy = 0.0
        agent.on_ground = False
        climb_input = {"up": True, "down": False, "jetpack": False, "mouse_aim_active": False}

        seen_frames = set()
        for _ in range(5):
            agent.update_physics(FIXED_DT, climb_input, room, world, self.assets.get_agent_frames(agent.char_idx))
            sprite, pose, frame = agent._body_sprite_info(self.assets)
            self.assertEqual(pose, "climb")
            seen_frames.add(frame)

        self.assertGreaterEqual(len(seen_frames), 2)
        self.assertEqual(len(self.assets.get_agent_frames(agent.char_idx)["r"]["climb"]), 4)

    def test_map_pickup_chests_rest_on_nearest_platform(self):
        snapped_count = 0
        for map_data in [*MULTIPLAYER_MAPS, *SINGLEPLAYER_LEVELS]:
            world = CombatWorld(
                copy.deepcopy(map_data), "singleplayer", self.settings,
                self.assets, self.audio, VFXManager(self.settings),
            )
            for room in world.rooms.values():
                for pickup in room.pickups:
                    sprite = self.assets.pickups.get(pickup["kind"], self.assets.pickups["weapon"])
                    self.assertIsNotNone(pickup["support_y"])
                    self.assertAlmostEqual(pickup["y"] + sprite.get_height(), pickup["support_y"])
                    snapped_count += 1
        self.assertGreater(snapped_count, 0)

    def test_sprite_stack_vehicles_change_shape_when_banked(self):
        for kind in ("drone", "jet"):
            flat = pygame.Surface((100, 60), pygame.SRCALPHA)
            banked = pygame.Surface((100, 60), pygame.SRCALPHA)
            draw_sprite_stack_vehicle(flat, kind, (50, 30), roll=0.0, phase=0.3)
            draw_sprite_stack_vehicle(banked, kind, (50, 30), roll=0.55, phase=0.3)
            self.assertNotEqual(pygame.image.tobytes(flat, "RGBA"), pygame.image.tobytes(banked, "RGBA"))

    def test_drone_assault_spawns_controllable_rebuilding_sprite_stack_drones(self):
        world = CombatWorld(
            copy.deepcopy(MULTIPLAYER_MAPS[0]), "multiplayer", self.settings,
            self.assets, self.audio, VFXManager(self.settings), local_slot=0,
            game_mode="drones",
        )
        pilot = world.add_agent(0, "PILOT", PLAYER_CHARACTERS[0]["color"], char_idx=0)
        world.add_agent(1, "OPPONENT", PLAYER_CHARACTERS[1]["color"], is_remote=True, char_idx=1)
        self.assertTrue(pilot.drone_active)
        self.assertTrue(pilot.power_active("remote_drone"))
        self.assertEqual(pilot.drone_hp, 6)
        start_x = pilot.drone_x
        control = {"left": False, "right": True, "up": False, "down": False,
                   "shoot": True, "jetpack": False, "mouse_aim_active": False, "aim_angle": 0.0}
        world.update(FIXED_DT, control)
        self.assertGreater(pilot.drone_x, start_x)
        self.assertLess(pilot.drone_roll, 0.0)
        self.assertTrue(world.projectiles)

        self.assertTrue(world._damage_drones_at(pilot.room_id, pilot.drone_x, pilot.drone_y, 1, 6, radius=20.0))
        self.assertFalse(pilot.drone_active)
        self.assertGreater(pilot.drone_rebuild_timer, 0.0)
        neutral = {"left": False, "right": False, "shoot": False, "jetpack": False, "mouse_aim_active": False}
        for _ in range(245):
            world.update(FIXED_DT, neutral)
        self.assertTrue(pilot.drone_active)
        self.assertEqual(pilot.drone_hp, pilot.drone_max_hp)

    def test_jet_fighter_mode_shows_strafe_pass_and_awards_shootdown(self):
        world = CombatWorld(
            copy.deepcopy(MULTIPLAYER_MAPS[0]), "multiplayer", self.settings,
            self.assets, self.audio, VFXManager(self.settings), local_slot=0,
            game_mode="jet_fighter",
        )
        shooter = world.add_agent(0, "PILOT", PLAYER_CHARACTERS[0]["color"], char_idx=0)
        target = world.add_agent(1, "TARGET", PLAYER_CHARACTERS[1]["color"], is_remote=True, char_idx=1)
        world.clock_time = 12.0
        world.next_jet_fighter = 0.0
        world._update_jet_fighter_mode(0.0)
        self.assertIsNotNone(world.jet_warning)
        world.jet_warning["timer"] = 0.01
        world._update_jet_fighter_mode(0.02)
        self.assertIsNotNone(world.jet_fighter_run)
        fighter = world.jet_fighter_run

        for _ in range(12):
            world._update_jet_fighter_mode(0.05)
        self.assertTrue(any(projectile.owner_id == -3 for projectile in world.projectiles))

        fighter["hp"] = 1
        aim_dt = FIXED_DT
        predicted_x = fighter["x"] + fighter["direction"] * fighter["speed"] * aim_dt
        predicted_phase = fighter["phase"] + aim_dt
        predicted_y = fighter["base_y"] + math.sin(predicted_phase * 4.2) * 4.0
        world.projectiles.append(Projectile(
            880, shooter.slot_id, "player", fighter["room"], predicted_x, predicted_y,
            0.0, 0.0, 2, kind="bullet",
        ))
        old_score = shooter.score
        world.update(aim_dt, {"left": False, "right": False, "shoot": False, "jetpack": False, "mouse_aim_active": False})
        self.assertIsNone(world.jet_fighter_run)
        self.assertEqual(shooter.score, old_score + 300)
        self.assertTrue(target.alive)

    def test_hide_box_can_be_exited_by_interact_or_movement(self):
        for exit_input in ({"door_pressed": True}, {"right": True}, {"jump_pressed": True}):
            with self.subTest(exit_input=exit_input):
                world = CombatWorld(
                    copy.deepcopy(MULTIPLAYER_MAPS[0]), "multiplayer", self.settings,
                    self.assets, self.audio, self.vfx, local_slot=0,
                )
                agent = world.add_agent(0, "LOCAL", PLAYER_CHARACTERS[0]["color"], char_idx=0)
                box = world.hide_boxes[0]
                agent.x, agent.y = float(box["x"]), float(box["y"])
                self.assertTrue(world.is_near_interactable(agent))
                self.assertTrue(world.try_use_door_or_terminal(agent))
                self.assertEqual(agent.hidden_box_id, box["id"])
                self.assertTrue(world.is_near_interactable(agent))

                agent.update_physics(
                    FIXED_DT,
                    exit_input,
                    world.rooms[agent.room_id],
                    world,
                    self.assets.get_agent_frames(agent.char_idx),
                )
                self.assertIsNone(agent.hidden_box_id)
                self.assertIsNone(box["occupant"])

    def test_gunfire_breaks_hide_box_with_splinters_and_releases_occupant(self):
        world = CombatWorld(
            copy.deepcopy(MULTIPLAYER_MAPS[0]), "multiplayer", self.settings,
            self.assets, self.audio, VFXManager(self.settings), local_slot=0,
        )
        occupant = world.add_agent(0, "LOCAL", PLAYER_CHARACTERS[0]["color"], char_idx=0)
        world.add_agent(1, "SHOOTER", PLAYER_CHARACTERS[1]["color"], is_remote=True, char_idx=1)
        box = world.hide_boxes[0]
        occupant.x, occupant.y = float(box["x"]), float(box["y"])
        occupant.hidden_box_id = box["id"]
        occupant.invuln_timer = occupant.door_grace = 0.0
        box["occupant"] = occupant.slot_id
        neutral_input = {"left": False, "right": False, "shoot": False, "jetpack": False, "mouse_aim_active": False}

        for shot_id in range(3):
            world.projectiles.append(Projectile(
                900 + shot_id, 1, "player", box["room"], box["x"] + 8, box["y"] + 4,
                0.0, 0.0, 2, kind="bullet",
            ))
            world.update(FIXED_DT, neutral_input)
            if shot_id < 2:
                self.assertTrue(box["alive"])
                self.assertEqual(box["hp"], 2 - shot_id)
                self.assertTrue(box["cracks"])

        self.assertFalse(box["alive"])
        self.assertIsNone(box["occupant"])
        self.assertIsNone(occupant.hidden_box_id)
        self.assertGreater(occupant.vx, 0.0)
        self.assertTrue(occupant.alive)
        self.assertGreater(len(world.vfx.wood_splinters), 0)

    def test_cosmetics_fit_all_character_poses_without_changing_hit_shape(self):
        equipped = {
            "hat": "hat_01",
            "glasses": "glasses_02",
            "clothing": "clothing_03",
            "boots": "boots_04",
        }
        idle_masks = []
        for char_idx in range(len(PLAYER_CHARACTERS)):
            full_pack = self.assets.get_agent_frames(char_idx)
            idle = full_pack["r"]["idle"][0]
            idle_mask = pygame.mask.from_surface(idle).to_surface(
                setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0),
            )
            idle_masks.append(pygame.image.tobytes(idle_mask, "RGBA"))
            for side in ("r", "l"):
                for pose, frames in full_pack[side].items():
                    for frame_idx, sprite in enumerate(frames):
                        with self.subTest(character=char_idx, side=side, pose=pose, frame=frame_idx):
                            dressed = self.assets.compose_agent_cosmetics(
                                sprite, char_idx, pose, frame_idx, equipped,
                                facing=1 if side == "r" else -1,
                            )
                            self.assertEqual(dressed.get_size(), sprite.get_size())
                            self.assertNotEqual(
                                pygame.image.tobytes(dressed, "RGBA"),
                                pygame.image.tobytes(sprite, "RGBA"),
                            )
                            self.assertEqual(
                                pygame.mask.from_surface(dressed).count(),
                                pygame.mask.from_surface(sprite).count(),
                            )
        self.assertEqual(len(set(idle_masks)), len(PLAYER_CHARACTERS))

    def test_sniper_headshot_kills_but_body_hit_does_not(self):
        world = CombatWorld(
            copy.deepcopy(MULTIPLAYER_MAPS[0]), "multiplayer", self.settings,
            self.assets, self.audio, self.vfx, local_slot=0,
        )
        shooter = world.add_agent(0, "SHOOTER", PLAYER_CHARACTERS[0]["color"], char_idx=0)
        target = world.add_agent(1, "TARGET", PLAYER_CHARACTERS[1]["color"], char_idx=1)
        target.invuln_timer = 0
        target.x = shooter.x + 120

        def hit_at(y):
            projectile = Projectile(
                100 + y, shooter.slot_id, "agent_0", target.room_id,
                target.cx, y, 590, 0, WEAPONS["sniper"]["damage"], "bullet",
            )
            return world._apply_projectile_hit(projectile, target, shooter)

        torso_y = target.y + target.h * 0.50
        self.assertEqual(target.body_region_at(target.cx, torso_y, self.assets), "torso")
        self.assertTrue(hit_at(torso_y))
        self.assertEqual(target.hp, target.max_hp - WEAPONS["sniper"]["damage"])

        target.hp = target.max_hp
        target.invuln_timer = 0
        head_y = target.y + 2
        self.assertEqual(target.body_region_at(target.cx, head_y, self.assets), "head")
        self.assertTrue(hit_at(head_y))
        self.assertFalse(target.alive)

    def test_fireworks_take_three_body_hits_to_kill(self):
        world = CombatWorld(
            copy.deepcopy(MULTIPLAYER_MAPS[0]), "multiplayer", self.settings,
            self.assets, self.audio, self.vfx, local_slot=0,
        )
        shooter = world.add_agent(0, "SHOOTER", PLAYER_CHARACTERS[0]["color"], char_idx=0)
        target = world.add_agent(1, "TARGET", PLAYER_CHARACTERS[1]["color"], char_idx=1)
        target.invuln_timer = 0
        target.x = shooter.x + 120
        y = target.y + target.h * 0.50

        for index in range(3):
            target.invuln_timer = 0
            projectile = Projectile(
                index, shooter.slot_id, "agent_0", target.room_id,
                target.cx, y, 320, 0, WEAPONS["fireworks"]["damage"], "fireworks",
            )
            world._apply_projectile_hit(projectile, target, shooter)
            self.assertEqual(target.alive, index < 2)

    def test_seeker_lock_uses_aim_cone_and_turn_rate(self):
        world = CombatWorld(
            copy.deepcopy(MULTIPLAYER_MAPS[0]), "multiplayer", self.settings,
            self.assets, self.audio, self.vfx, local_slot=0,
        )
        shooter = world.add_agent(0, "SHOOTER", PLAYER_CHARACTERS[0]["color"], char_idx=0)
        target = world.add_agent(1, "TARGET", PLAYER_CHARACTERS[1]["color"], char_idx=1)
        shooter.x, shooter.y = 80, 80
        target.x, target.y = shooter.x + 100, shooter.y + 36
        target.invuln_timer = 0
        self.assertEqual(world.pick_seeker_target(shooter, 0.0), target.slot_id)

        target.x, target.y = shooter.x - 100, shooter.y
        self.assertIsNone(world.pick_seeker_target(shooter, 0.0))

        target.x, target.y = 100 + 100 * math.cos(0.5), 100 + 100 * math.sin(0.5)
        seeker = Projectile(
            1, shooter.slot_id, "agent_0", target.room_id,
            100, 100, 200, 0, WEAPONS["seeker"]["damage"], "seeker",
        )
        seeker.locked_target_id = target.slot_id

        class OpenRoom:
            pixel_w, pixel_h = 1000, 500
            @staticmethod
            def is_solid_px(_x, _y):
                return False

        seeker.update(0.05, OpenRoom(), [target], self.vfx)
        self.assertLessEqual(math.atan2(seeker.vy, seeker.vx), 2.7 * 0.05 + 1e-6)
        self.assertGreater(math.atan2(seeker.vy, seeker.vx), 0)

    def test_main_menu_and_all_agent_hq_tabs_draw(self):
        from main import LutuputuGame

        game = LutuputuGame()
        game._draw_main_menu(-1, -1)
        for tab in ("character", "social", "news"):
            game.profile_tab = tab
            game._draw_profile_menu(-1, -1)
            self.assertTrue(game.ui_buttons)


if __name__ == "__main__":
    unittest.main()
