"""Local progression catalog and rules shared by the menu and multiplayer backend."""
from __future__ import annotations

COSMETIC_SLOTS = ("hat", "clothing", "boots", "glasses")
_PALETTE = (
    (72, 220, 255), (255, 88, 112), (105, 245, 144), (255, 210, 72),
    (202, 122, 255), (255, 145, 66), (120, 180, 255), (255, 130, 198),
    (160, 235, 210), (232, 240, 255),
)
_PREFIXES = {
    "hat": ("Recon Cap", "Stealth Hood", "Pilot Visor", "Crown", "Jungle Leaf"),
    "clothing": ("Field Jacket", "Neon Suit", "Desert Vest", "Arctic Coat", "Spy Tux"),
    "boots": ("Runner Boots", "Heavy Treads", "Sky Boots", "Jungle Shoes", "Chrome Greaves"),
    "glasses": ("Night Specs", "Pixel Shades", "Target Visor", "Round Lenses", "Prism Goggles"),
}

COSMETIC_CATALOG = []
for slot_index, slot in enumerate(COSMETIC_SLOTS):
    for index in range(25):
        style = _PREFIXES[slot][index % len(_PREFIXES[slot])]
        COSMETIC_CATALOG.append({
            "id": f"{slot}_{index:02d}",
            "slot": slot,
            "name": f"{style} {index + 1:02d}",
            "color": _PALETTE[(index + slot_index * 3) % len(_PALETTE)],
            # Apparel is a free wardrobe choice; currency is reserved for other slots.
            "price": 0 if slot == "clothing" or index == 0 else 80 + (index % 5) * 45,
        })
COSMETIC_BY_ID = {item["id"]: item for item in COSMETIC_CATALOG}

RANKS = (
    (0, "ROOKIE"), (900, "SCOUT"), (1100, "VETERAN"),
    (1300, "ELITE"), (1550, "MASTER"), (1850, "LEGEND"),
)

NEWS = (
    "NEW: extra weapons, tactical tools, and arena modes are live.",
    "Tip: press R to switch weapons; use the mouse wheel to cycle powers.",
    "Rooms support room codes, quick play, and cross-device multiplayer.",
)

STICKERS = ("GG", "NICE!", "WATCH OUT", ":) ", "<3", "LOL", "HELP!", "GG WP")


def rank_name(rating):
    rating = max(0, int(rating))
    return next((name for floor, name in reversed(RANKS) if rating >= floor), RANKS[0][1])


def apply_match_result(profile, won, score, ranked=True):
    """Apply a predictable, bounded post-match reward and rating change."""
    profile["games_played"] = int(profile.get("games_played", 0)) + 1
    reward = max(20, min(150, 20 + max(0, int(score)) // 30))
    profile["currency"] = max(0, int(profile.get("currency", 0))) + reward
    if won:
        profile["wins"] = int(profile.get("wins", 0)) + 1
    delta = (24 if won else -14) if ranked else 0
    profile["rating"] = max(0, min(4000, int(profile.get("rating", 1000)) + delta))
    profile["rank"] = rank_name(profile["rating"])
    return reward, delta
