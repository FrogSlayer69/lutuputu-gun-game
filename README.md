# LUTUPUTU GUN GAME

**Contra x Mission: Impossible III (2006 Java Game) x Mini Militia** — built in **Pygame (`pygame-ce`)** with **DaFluffyPotato-style pixel effects** and compiled to WebAssembly via **Pygbag** for ultra-low-latency browser & desktop play!

## Key Features

- **Main Menu & Full Remappable Controls**:
  - `Start` -> **Singleplayer**, **Multiplayer**, **Level Editor**
  - `Options` -> Full keybind remapping (`Left`, `Right`, `Up`, `Down`, `Crawl`, `Jump`, `Jetpack`, `Go Thru Door`, `Police Shield`, `Use Power`, `Switch Power`, `Shoot`, `Switch Weapon`), audio sliders, screen shake, and mouse aim toggle.
- **Mission: Impossible III (2006 Java) Tactical Spy Mechanics**:
  - **Prone Crawling**: Slip through tight 1-tile air ducts and crawl cleanly underneath waist-high red security laser beams.
  - **Multi-Room Door Transitions (Singleplayer & Multiplayer)**: Walk up to doors and press `Go Thru Door` (`[E]`) to switch between interconnected rooms, vaults, basements, armories, and rooftops—complete with a live Multi-Room Facility Radar!
  - **Security Terminals & Keycards**: Hack terminals to shut down laser grids and ceiling turrets or unlock restricted doors.
- **Minecraft-Style Half-Hearts & 5 Lives**:
  - 10 Pixel Hearts (`20` Half-Hearts, supporting half-heart precision damage & healing) + **5 Lives** per match.
- **Ballistic Police Riot Shield with Durability**:
  - Raise your `"POLICE"` shield (`[F]`) to deflect frontal gunfire and blasts with ricochet sparks, visible cracking stages, and durability management while firing your tactical sidearm.
- **Limited-Fuel Jetpack**:
  - Thrust and dogfight mid-air Mini-Militia style (`[L-SHIFT]` or `Right-Click`) with dynamic pixel fire exhaust and ground fuel regeneration.
- **9 Weapons (Including Flamethrower, RPG-7 & Heavy Specials)**:
  1. **IMF Sidearm** (Infinite backup ammo, usable with Riot Shield raised)
  2. **Pulse Carbine** (Rapid-fire Contra rifle)
  3. **Breacher 12G Shotgun** (5-pellet close-quarters blast)
  4. **Inferno Flamethrower** (Bouncing fire stream + burn DoT + corridor glow)
  5. **RPG-7 Warhead** (Accelerating high-explosive rocket + massive shockwave)
  6. **Hyper Railgun** (Wall & shield-piercing cyan ion beam)
  7. **Tesla Arc Gun** (Chain-lightning bolts jumping across nearby targets)
  8. **Vulcan Minigun** (High-ROF gatling storm with shell casing fountain)
  9. **Plasma Thumper** (Bouncing volatile plasma grenades)
- **All 10 Tactical & Contra Powers**:
  1. **Aero Double Jump** | 2. **Spread Bullet** | 3. **Phantom Phase Dash** | 4. **Chrono Reflex (Bullet-Time)** | 5. **Ricochet Rounds** | 6. **Vampiric Leech** | 7. **EMP Shockwave** | 8. **Optical Spy Camo** | 9. **2X Overcharge** | 10. **Homing Micro-Missile Swarm**
- **Mini Militia Style Room-Code Multiplayer**:
  - **Create Room** -> Generates a shareable 5-character Room Code (e.g. `SPY42`), choose any multi-room map, optionally add AI Combat Bots, and play low-latency P2P via WebRTC DataChannels (in browser) or UDP (on desktop)!
  - **Join Room** -> Enter the Room Code to join your friend's lobby and battle across interconnected rooms with 5 lives!
- **Interactive Multi-Room Level Editor**:
  - Build up to 5 linked rooms with walls, catwalks, crawl vents, doors, security lasers, guns, powers, enemies, and bosses—with instant **Test Play** and persistent **Save**!

## Running Locally (Desktop Python)

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

## Building for Web (Pygbag WebAssembly)

```bash
.venv\Scripts\python -m pygbag --build main.py
```
The static web bundle is generated inside `build/web/`.
