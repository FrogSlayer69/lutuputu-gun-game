"""Small procedural sprite-stack vehicles for readable bank and hover animation."""
import math

import pygame


def _shade(color, amount):
    return tuple(max(0, min(255, channel + amount)) for channel in color)


def _poly(surf, center, points, facing, offset, color, outline=(13, 18, 28), origin_x=30):
    cx, cy = center
    ox, oy = offset
    transformed = [
        (int(round(cx + (x - origin_x) * facing + ox)), int(round(cy + y + oy)))
        for x, y in points
    ]
    pygame.draw.polygon(surf, outline, transformed)
    pygame.draw.polygon(surf, color, transformed)


def draw_sprite_stack_vehicle(surf, kind, center, roll=0.0, facing=1, phase=0.0, tint=None):
    """Draw a layered, shaded pixel vehicle whose slices shear as it banks.

    The repeated colored slices create volume; roll offsets them independently so
    aircraft and drones visibly lean instead of looking like flat icons.
    """
    facing = 1 if facing >= 0 else -1
    roll = max(-0.75, min(0.75, float(roll)))
    cx, cy = center
    if kind == "drone":
        depth = 7
        base = tint or (76, 148, 184)
        body = [(4, 9), (12, 5), (25, 6), (30, 9), (25, 12), (12, 13)]
        arms = [
            [(7, 7), (10, 4), (25, 5), (27, 8), (23, 10), (11, 9)],
            [(7, 11), (11, 10), (23, 9), (27, 11), (25, 14), (10, 14)],
        ]
        for layer in range(depth):
            z = layer - (depth - 1) * 0.5
            shade = int(-18 + (layer / max(1, depth - 1)) * 38)
            offset = (math.sin(roll) * z * 1.8, z * 0.68)
            color = _shade(base, shade)
            for arm in arms:
                _poly(surf, center, arm, facing, offset, _shade(color, -8), origin_x=17)
            _poly(surf, center, body, facing, offset, color, origin_x=17)

        # Four rotor pods and pulsing blades remain clear while the body banks.
        rotor_points = ((7, 4), (7, 14), (25, 4), (25, 14))
        rotor_glow = (94, 233, 255)
        for index, (x, y) in enumerate(rotor_points):
            px = int(round(cx + (x - 17) * facing + math.sin(roll) * (y - 9) * 0.65))
            py = int(round(cy + y + math.sin(phase * 18.0 + index) * 0.7))
            pygame.draw.ellipse(surf, (16, 25, 38), (px - 3, py - 2, 7, 5))
            pygame.draw.ellipse(surf, _shade(base, 28), (px - 2, py - 2, 5, 4), 1)
            blade = 3 if int(phase * 28 + index) % 2 else 2
            pygame.draw.line(surf, rotor_glow, (px - blade, py), (px + blade, py), 1)
        body_x = int(cx + 2 * facing)
        body_y = int(cy)
        pygame.draw.rect(surf, (188, 249, 255), (body_x - 2, body_y - 1, 3, 2))
        pygame.draw.line(surf, (23, 35, 50), (int(cx - 12 * facing), body_y + 5), (int(cx + 13 * facing), body_y + 5), 1)
        return

    # Compact interceptor silhouette: swept wings, tail fins and a glazed canopy.
    depth = 9
    base = tint or (159, 181, 207)
    hull = [(1, 10), (8, 8), (21, 8), (27, 4), (34, 3), (31, 8), (44, 8), (55, 10), (44, 12), (31, 12), (34, 17), (27, 16), (21, 12), (8, 12)]
    upper_wing = [(18, 9), (28, 0), (36, 1), (32, 9), (36, 18), (28, 19), (18, 11)]
    tail = [(4, 9), (11, 6), (16, 9), (16, 11), (11, 14), (4, 12)]
    for layer in range(depth):
        z = layer - (depth - 1) * 0.5
        shade = int(-28 + (layer / max(1, depth - 1)) * 48)
        offset = (math.sin(roll) * z * 1.75, z * 0.58)
        color = _shade(base, shade)
        _poly(surf, center, upper_wing, facing, offset, _shade(color, -10))
        _poly(surf, center, tail, facing, offset, _shade(color, -20))
        _poly(surf, center, hull, facing, offset, color)

    exhaust_x = int(cx - 13 * facing)
    exhaust_y = int(cy + math.sin(phase * 10.0) * 1.2)
    flame_len = 4 + int((math.sin(phase * 17.0) + 1.0) * 2.0)
    pygame.draw.line(surf, (255, 92, 42), (exhaust_x, exhaust_y), (exhaust_x - facing * flame_len, exhaust_y), 3)
    pygame.draw.line(surf, (255, 226, 108), (exhaust_x, exhaust_y), (exhaust_x - facing * max(1, flame_len - 2), exhaust_y), 1)
    canopy_x = int(cx + 9 * facing)
    canopy_y = int(cy - 1 - math.sin(roll) * 3)
    pygame.draw.ellipse(surf, (17, 47, 72), (canopy_x - 3, canopy_y - 2, 8, 5))
    pygame.draw.line(surf, (144, 241, 255), (canopy_x, canopy_y - 1), (canopy_x + facing * 3, canopy_y - 1), 1)
    pygame.draw.line(surf, (236, 247, 255), (int(cx - 21 * facing), int(cy + 5)), (int(cx + 20 * facing), int(cy + 5)), 1)
