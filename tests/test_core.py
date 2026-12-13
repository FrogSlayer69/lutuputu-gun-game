"""Regression tests for deterministic core behavior (stdlib unittest)."""
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
from types import SimpleNamespace

from src.timing import consume_fixed_steps
from src.meta import COSMETIC_CATALOG


class CosmeticEconomyTests(unittest.TestCase):
    def test_all_wardrobe_items_are_free(self):
        self.assertEqual(len(COSMETIC_CATALOG), 100)
        self.assertTrue(all(item["price"] == 0 for item in COSMETIC_CATALOG))

    def test_unowned_hats_and_boots_equip_with_zero_credits(self):
        from unittest.mock import patch
        from main import LutuputuGame

        for slot_index, slot, item_id in ((0, "hat", "hat_01"), (2, "boots", "boots_01")):
            with self.subTest(slot=slot):
                profile = {
                    "currency": 0,
                    "owned_cosmetics": ["hat_00", "clothing_00", "boots_00", "glasses_00"],
                    "equipped_cosmetics": {name: f"{name}_00" for name in ("hat", "clothing", "boots", "glasses")},
                }
                game = object.__new__(LutuputuGame)
                game.audio = SimpleNamespace(play=lambda *_args, **_kwargs: None)
                game.settings = SimpleNamespace(profile=profile, save=lambda: None)
                game.profile_slot_idx = slot_index
                game.profile_item_idx = 1
                game._sync_profile = lambda: None
                game.api_last_error = ""

                with patch("main.IS_WEB", False):
                    game._trigger_action("profile_buy_equip")

                self.assertEqual(profile["currency"], 0)
                self.assertIn(item_id, profile["owned_cosmetics"])
                self.assertEqual(profile["equipped_cosmetics"][slot], item_id)


class FixedStepTests(unittest.TestCase):
    def simulate_for(self, render_hz, seconds):
        step = 1 / 60
        accumulator = 0.0
        ticks = 0
        frames = round(render_hz * seconds)
        elapsed = seconds / frames
        for _ in range(frames):
            new_ticks, accumulator = consume_fixed_steps(accumulator, elapsed, step)
            ticks += new_ticks
        return ticks, accumulator

    def test_render_rates_produce_identical_simulation_ticks(self):
        for hz in (20, 30, 60, 75, 120, 144, 240):
            with self.subTest(render_hz=hz):
                ticks, remainder = self.simulate_for(hz, 10.0)
                self.assertEqual(ticks, 600)
                self.assertAlmostEqual(remainder, 0.0, places=8)

    def test_slow_frame_catches_up_without_changing_step_size(self):
        count, remainder = consume_fixed_steps(0.0, 0.5, 1 / 60)
        self.assertEqual(count, 30)
        self.assertAlmostEqual(remainder, 0.0, places=8)

    def test_negative_time_is_ignored(self):
        count, remainder = consume_fixed_steps(0.004, -1.0, 1 / 60)
        self.assertEqual(count, 0)
        self.assertAlmostEqual(remainder, 0.004)


class SpriteMaskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_alpha_mask_ignores_transparent_sprite_corner(self):
        from src.entities import Agent

        sprite = pygame.Surface((11, 21), pygame.SRCALPHA)
        pygame.draw.rect(sprite, (220, 230, 240, 255), (3, 0, 5, 21))
        pygame.draw.rect(sprite, (220, 230, 240, 255), (0, 7, 11, 8))
        side = {"crawl": [sprite], "idle": [sprite], "run": [sprite], "fly": [sprite], "jump_up": [sprite], "jump_fall": [sprite]}

        class FakeAssets:
            shields = {}

            def get_agent_frames(self, _char):
                return {"r": side, "l": side, "flash_r": side, "flash_l": side}

        agent = Agent(0, "TEST", (255, 255, 255), 0, 0)
        assets = FakeAssets()
        self.assertFalse(agent.hit_test_point(0.5, 1.5, assets))
        self.assertTrue(agent.hit_test_point(5.5, 1.5, assets))

    def test_hits_require_opaque_pixels_on_sprite_edge(self):
        from src.entities import Agent

        sprite = pygame.Surface((11, 21), pygame.SRCALPHA)
        pygame.draw.rect(sprite, (220, 230, 240, 255), (3, 0, 5, 21))
        side = {k: [sprite] for k in ("crawl", "idle", "run", "fly", "jump_up", "jump_fall")}

        class FakeAssets:
            shields = {}

            def get_agent_frames(self, _char):
                return {k: side for k in ("r", "l", "flash_r", "flash_l")}

        agent = Agent(0, "EDGE", (255, 255, 255), 100, 100)
        self.assertFalse(agent.hit_test_point(agent.x + 0.5, agent.y + 10, FakeAssets()))
        self.assertTrue(agent.hit_test_point(agent.x + 4.5, agent.y + 10, FakeAssets()))


class MultiTouchTests(unittest.TestCase):
    def test_three_independent_fingers_keep_movement_aim_and_dash(self):
        from src.touch import MobileTouchController
        from src.config import DEFAULT_MOBILE_LAYOUT

        settings = SimpleNamespace(
            touch_mode="on",
            mobile_layout={k: dict(v) for k, v in DEFAULT_MOBILE_LAYOUT.items()},
            mobile_scale=1.0,
            mobile_opacity=0.68,
        )
        controller = MobileTouchController(settings)
        controller.pg_fingers = {
            101: (18.0, 206.0),
            202: (444.0, 204.0),
            303: (202.0, 142.0),
        }
        out = controller.update_gameplay(0, 0, False, None)
        self.assertTrue(out["active"])
        self.assertTrue(out["left"])
        self.assertTrue(out["aim_active"])
        self.assertTrue(out["dash_pressed"])
        self.assertEqual(controller.move_fid, "f_101")
        self.assertEqual(controller.aim_fid, "f_202")


class ProgressionTests(unittest.TestCase):
    def test_catalog_has_one_hundred_items_and_progression_is_bounded(self):
        from src.meta import COSMETIC_CATALOG, apply_match_result, rank_name

        self.assertEqual(len(COSMETIC_CATALOG), 100)
        self.assertEqual(len({item["id"] for item in COSMETIC_CATALOG}), 100)
        profile = {"rating": 3990, "currency": 0, "games_played": 0, "wins": 0}
        reward, delta = apply_match_result(profile, True, 100_000)
        self.assertEqual((reward, delta), (150, 24))
        self.assertEqual(profile["rating"], 4000)
        self.assertEqual(profile["games_played"], 1)
        self.assertEqual(profile["wins"], 1)
        self.assertEqual(rank_name(profile["rating"]), "LEGEND")


class RemoteSmoothingTests(unittest.TestCase):
    def test_remote_motion_extrapolates_during_a_packet_gap(self):
        from types import SimpleNamespace
        from src.net import RoomNetworkManager

        remote = SimpleNamespace(
            is_remote=True, alive=True, x=0.0, y=0.0, vx=120.0, vy=0.0,
            room_id=0, name="REMOTE", slot_id=1, drone_active=False,
            drone_controller_slot=1,
        )
        world = SimpleNamespace(
            net_events_out=[], agents={1: remote}, match_timer=20.0,
            local_agent=None,
        )
        net = RoomNetworkManager()
        net.active = True
        net.remote_targets[1] = (0.0, 0.0)
        net.remote_prediction_age[1] = 0.45
        net.sync_world(0.10, world)
        self.assertGreater(remote.x, 40.0)
        self.assertEqual(net.remote_prediction_age[1], 0.55)


if __name__ == "__main__":
    unittest.main()
