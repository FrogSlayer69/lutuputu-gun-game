# Lutuputu Gun Game

Lutuputu is one Pygame (`pygame-ce`) game codebase. [`main.py`](main.py) is the canonical game source for desktop and Pygbag web builds. Cloudflare Worker code in [`cloudflare/worker.mjs`](cloudflare/worker.mjs) provides room coordination and online profile services; it is a backend, not a second game implementation. GitHub Actions builds the web game from `main.py` and publishes it to GitHub Pages.

## Run locally

The game renders without an FPS cap. Gameplay, world effects and menu animation use fixed 60 Hz simulation steps, so device rendering speed does not change movement or cooldown speed.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

For web builds, the repository's GitHub Actions workflow runs:

```bash
python -m pygbag --build --width 960 --height 540 --ume_block 0 --template custom.tmpl --title "Lutuputu Gun Game" main.py
```

## Features

- Nine original weapons remain available, including RPG-7, railgun and plasma launcher. New gravity, portal, katana, sniper, arc-bomb, guided rocket, laser, net and fireworks weapons are additions.
- Grenades, mines, default dash, pickup invisibility, directional umbrella shields, climbable ropes, extra doors, destructible hide boxes, and variable-time health/grenade spawns.
- Multiplayer modes: Deathmatch, Brawl, Sniper, Heavy, Spy, contested team Hack, Doors, Jet Bombing, Jet Fighter, Dismantle Bombs, Pass Bomb and Drone Assault.
- Sprite-mask character hits, fixed-step movement, interpolated remote-player movement, multi-touch mobile controls, player chat and preset stickers.
- Agent HQ offers a 100-item cosmetic catalog, currency, rating/ranks, leaderboards, tournaments, friends, global chat and news. Browser builds use Cloudflare D1; desktop builds keep settings and purchases locally.
- Cloudflare D1 migration: [`cloudflare/migrations/0001_init.sql`](cloudflare/migrations/0001_init.sql). The email-code admin page is served at `/admin`; configure `ADMIN_EMAIL`, `ADMIN_FROM`, `ADMIN_SESSION_SECRET` and `RESEND_API_KEY` as Worker secrets to enable login and email delivery.

## Controls

- `R`: cycle weapon; `1`–`9`: select an owned weapon.
- Right mouse / `X`: dash; `Q`: activate selected power; mouse wheel: cycle powers.
- `T`: chat; `F1`–`F8`: quick stickers; `G`: grenade; `M`: mine.
- `Tab` is unbound. It no longer duplicates power switching.
- Mobile HUD controls can be moved and resized in Options.

## Multiplayer and online services

Browser room codes use Cloudflare Durable Objects over WebSockets. When D1 is bound as `DB`, the Worker stores player profiles, purchases, chat, friends, announcements, tournament entries and admin state. Local play remains available if the online services are unreachable.

The repository includes the D1 schema migration and the Pages workflow. After creating D1, bind it to the Worker as `DB` while preserving the existing `ROOMS` Durable Object binding. Admin email delivery also needs the provider secrets described above.
