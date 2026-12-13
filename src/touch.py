"""Mobile Phone Auto-Detection, Mini Militia Twin-Stick Multi-Touch HUD, Browser Fullscreen Bridge & Control Editor."""
import json
import math
import pygame
from src.config import (
    INTERNAL_W,
    INTERNAL_H,
    IS_WEB,
    PALETTE,
    DEFAULT_MOBILE_LAYOUT,
)

JS_MOBILE_AND_FS_BRIDGE = r"""
(function() {
    if (window.LutuPlatform && window.LutuPlatform.v === 2) return;

    var plat = {
        v: 2,
        seenTouch: false,
        touches: [],
        pointers: {},
        pointerMode: false,
        fsRects: [],

        detectMobile: function() {
            if (this.seenTouch) return 1;
            try {
                var ua = navigator.userAgent || "";
                if (/Android|iPhone|iPad|iPod|Mobile|IEMobile|Opera Mini/i.test(ua)) return 1;
                if (navigator.maxTouchPoints && navigator.maxTouchPoints > 1) {
                    if (window.matchMedia && window.matchMedia("(pointer: coarse)").matches) return 1;
                    if (Math.min(window.innerWidth, window.innerHeight) <= 860) return 1;
                }
            } catch (e) {}
            return 0;
        },

        isFullscreen: function() {
            return (document.fullscreenElement || document.webkitFullscreenElement) ? 1 : 0;
        },

        toggleFullscreen: function() {
            try {
                var docEl = document.documentElement;
                if (!document.fullscreenElement && !document.webkitFullscreenElement) {
                    var req = docEl.requestFullscreen || docEl.webkitRequestFullscreen || docEl.msRequestFullscreen;
                    if (req) {
                        var p = req.call(docEl);
                        if (p && p.then) {
                            p.then(function() {
                                if (screen.orientation && screen.orientation.lock) {
                                    screen.orientation.lock("landscape").catch(function(){});
                                }
                            }).catch(function(){});
                        }
                    }
                } else {
                    var ex = document.exitFullscreen || document.webkitExitFullscreen || document.msExitFullscreen;
                    if (ex) ex.call(document);
                }
            } catch (e) {}
        },

        setFsRects: function(jsonStr) {
            try { this.fsRects = JSON.parse(jsonStr) || []; } catch (e) { this.fsRects = []; }
        },

        _normPoint: function(clientX, clientY) {
            var c = document.getElementById("canvas");
            var r = c ? c.getBoundingClientRect() : { left: 0, top: 0, width: window.innerWidth, height: window.innerHeight };
            var w = Math.max(1, r.width);
            var h = Math.max(1, r.height);
            return [
                Math.max(0, Math.min(1, (clientX - r.left) / w)),
                Math.max(0, Math.min(1, (clientY - r.top) / h))
            ];
        },

        _checkFsGesture: function(clientX, clientY) {
            if (!this.fsRects || this.fsRects.length === 0) return false;
            var pt = this._normPoint(clientX, clientY);
            for (var i = 0; i < this.fsRects.length; i++) {
                var b = this.fsRects[i];
                if (pt[0] >= b[0] && pt[0] <= b[0] + b[2] && pt[1] >= b[1] && pt[1] <= b[1] + b[3]) {
                    this.toggleFullscreen();
                    return true;
                }
            }
            return false;
        },

        _syncTouches: function(ev) {
            this.seenTouch = true;
            var list = [];
            var tl = ev.touches || [];
            for (var i = 0; i < tl.length; i++) {
                var t = tl[i];
                var pt = this._normPoint(t.clientX, t.clientY);
                list.push([t.identifier, Math.round(pt[0] * 10000) / 10000, Math.round(pt[1] * 10000) / 10000]);
            }
            this.touches = list;
        },

        getTouchesJson: function() {
            if (this.pointerMode) {
                var active = [];
                for (var id in this.pointers) {
                    if (!Object.prototype.hasOwnProperty.call(this.pointers, id)) continue;
                    var p = this.pointers[id];
                    active.push([id, p[0], p[1]]);
                }
                return JSON.stringify(active);
            }
            if (!this.touches || this.touches.length === 0) return "[]";
            return JSON.stringify(this.touches);
        }
    };

    function trackPointer(ev, ending) {
        if (ev.pointerType !== "touch") return;
        plat.pointerMode = true;
        plat.seenTouch = true;
        if (ev.cancelable) ev.preventDefault();
        if (ending) {
            delete plat.pointers[ev.pointerId];
            return;
        }
        var pt = plat._normPoint(ev.clientX, ev.clientY);
        plat.pointers[ev.pointerId] = [Math.round(pt[0] * 10000) / 10000, Math.round(pt[1] * 10000) / 10000];
    }

    window.addEventListener("pointerdown", function(ev) {
        trackPointer(ev, false);
        if (ev.pointerType === "touch") {
            var c = document.getElementById("canvas");
            try { if (c && c.setPointerCapture) c.setPointerCapture(ev.pointerId); } catch(e) {}
            plat._checkFsGesture(ev.clientX, ev.clientY);
        }
    }, { passive: false });
    window.addEventListener("pointermove", function(ev) { trackPointer(ev, false); }, { passive: false });
    window.addEventListener("pointerup", function(ev) { trackPointer(ev, true); }, { passive: false });
    window.addEventListener("pointercancel", function(ev) { trackPointer(ev, true); }, { passive: false });

    window.addEventListener("touchstart", function(ev) {
        plat._syncTouches(ev);
        if (!plat.pointerMode && ev.changedTouches && ev.changedTouches.length > 0) {
            var ct = ev.changedTouches[0];
            plat._checkFsGesture(ct.clientX, ct.clientY);
        }
    }, { passive: true });
    window.addEventListener("touchmove", function(ev) { plat._syncTouches(ev); }, { passive: true });
    window.addEventListener("touchend", function(ev) { plat._syncTouches(ev); }, { passive: true });
    window.addEventListener("touchcancel", function(ev) { plat._syncTouches(ev); }, { passive: true });
    window.addEventListener("mouseup", function(ev) {
        if (!plat.seenTouch && ev.button === 0) {
            plat._checkFsGesture(ev.clientX, ev.clientY);
        }
    }, { passive: true });

    window.LutuPlatform = plat;
})();
"""


class MobileTouchController:
    """Mini Militia Twin-Stick Multi-Touch Controller + Browser Fullscreen Button Helper."""

    BUTTON_COLORS = {
        "jetpack": (255, 158, 42),
        "jump": (68, 228, 255),
        "fire": (255, 74, 92),
        "shield": (82, 185, 255),
        "crawl": (95, 245, 150),
        "door": (255, 215, 68),
        "power": (205, 110, 255),
        "weapon": (255, 200, 95),
        "dash": (0, 255, 210),
        "grenade": (255, 165, 65),
        "mine": (235, 90, 110),
    }

    def __init__(self, settings):
        self.settings = settings
        self._hw_mobile = False
        self._check_timer = 0.0
        self.fs_rects_frame = []

        # Active multi-touch state
        self.prev_fids = set()
        self.move_fid = None
        self.move_origin = (58.0, 206.0)
        self.move_vec = (0.0, 0.0)

        self.aim_fid = None
        self.aim_origin = (418.0, 204.0)
        self.aim_vec = (0.0, 0.0)
        self.aim_angle = 0.0
        self.aim_active = False
        self.aim_firing = False

        self.held_buttons = {}  # btn_key -> set of fids
        self.pause_requested = False

        # Pygame native FINGER fallback dictionary (for desktop touchscreens)
        self.pg_fingers = {}  # finger_id -> (cx, cy)

        if IS_WEB:
            try:
                import platform
                platform.window.eval(JS_MOBILE_AND_FS_BRIDGE)
                self._hw_mobile = bool(platform.window.LutuPlatform.detectMobile())
            except Exception:
                pass

    def begin_frame(self):
        self.fs_rects_frame = []
        self.pause_requested = False

    def flush_fs_rects(self):
        if not IS_WEB:
            return
        try:
            import platform
            norm = [
                [
                    round(r.x / INTERNAL_W, 4),
                    round(r.y / INTERNAL_H, 4),
                    round(r.w / INTERNAL_W, 4),
                    round(r.h / INTERNAL_H, 4),
                ]
                for r in self.fs_rects_frame
            ]
            platform.window.LutuPlatform.setFsRects(json.dumps(norm, separators=(",", ":")))
        except Exception:
            pass

    def register_fs_button(self, rect):
        self.fs_rects_frame.append(pygame.Rect(rect))

    def is_fullscreen(self):
        if IS_WEB:
            try:
                import platform
                return bool(platform.window.LutuPlatform.isFullscreen())
            except Exception:
                return False
        return bool(pygame.display.get_surface().get_flags() & pygame.FULLSCREEN)

    def toggle_fullscreen_desktop(self):
        if not IS_WEB:
            try:
                pygame.display.toggle_fullscreen()
            except Exception:
                pass

    def feed_pygame_finger_event(self, ev, normalized_to_canvas=None):
        if ev.type in (pygame.FINGERDOWN, pygame.FINGERMOTION):
            self._hw_mobile = True
            if normalized_to_canvas:
                self.pg_fingers[ev.finger_id] = normalized_to_canvas((ev.x, ev.y))
            else:
                self.pg_fingers[ev.finger_id] = (ev.x * INTERNAL_W, ev.y * INTERNAL_H)
        elif ev.type == pygame.FINGERUP:
            self.pg_fingers.pop(ev.finger_id, None)

    def is_mobile_active(self):
        mode = self.settings.touch_mode
        if mode == "on":
            return True
        if mode == "off":
            return False
        if IS_WEB:
            try:
                import platform
                self._hw_mobile = bool(platform.window.LutuPlatform.detectMobile())
            except Exception:
                pass
        return self._hw_mobile

    def _poll_points(self, mx, my, mouse_down, normalized_to_canvas=None):
        pts = {}
        if IS_WEB:
            try:
                import platform
                raw = platform.window.LutuPlatform.getTouchesJson()
                if raw and raw != "[]":
                    for fid, nx, ny in json.loads(raw):
                        point = normalized_to_canvas((nx, ny)) if normalized_to_canvas else (float(nx) * INTERNAL_W, float(ny) * INTERNAL_H)
                        pts[f"t_{fid}"] = point
            except Exception:
                pass
        for fid, pos in self.pg_fingers.items():
            pts[f"f_{fid}"] = pos
        # Allow mouse testing when user explicitly sets MOBILE HUD: ON on desktop!
        if not pts and mouse_down and self.settings.touch_mode == "on":
            pts["mouse"] = (float(mx), float(my))
        return pts

    def _scaled_ctrl(self, key):
        spec = self.settings.mobile_layout.get(key, DEFAULT_MOBILE_LAYOUT[key])
        sc = self.settings.mobile_scale
        return float(spec["x"]), float(spec["y"]), max(11.0, float(spec["r"]) * sc)

    def update_gameplay(self, mx, my, mouse_down, world, normalized_to_canvas=None):
        """Process multi-touch fingers and return Mini Militia input overrides dictionary."""
        out = {
            "active": False,
            "left": False,
            "right": False,
            "up": False,
            "down": False,
            "jump_pressed": False,
            "jump_released": False,
            "dash_pressed": False,
            "jetpack": False,
            "shoot": False,
            "crawl_pressed": False,
            "shield_pressed": False,
            "door_pressed": False,
            "door_held": False,
            "use_power": False,
            "cycle_power": False,
            "next_gun": False,
            "grenade_pressed": False,
            "mine_pressed": False,
            "aim_active": False,
            "aim_angle": self.aim_angle,
        }
        if not self.is_mobile_active():
            self.prev_fids.clear()
            self.move_fid = None
            self.aim_fid = None
            self.held_buttons.clear()
            return out

        out["active"] = True
        pts = self._poll_points(mx, my, mouse_down, normalized_to_canvas)
        cur_fids = set(pts.keys())
        new_fids = cur_fids - self.prev_fids
        ended_fids = self.prev_fids - cur_fids

        # Clean up released fingers
        if self.move_fid in ended_fids:
            self.move_fid = None
            self.move_vec = (0.0, 0.0)
        if self.aim_fid in ended_fids:
            self.aim_fid = None
            self.aim_vec = (0.0, 0.0)
            self.aim_firing = False

        if "jump" in self.held_buttons and (self.held_buttons["jump"] & ended_fids):
            out["jump_released"] = True
        for bkey in list(self.held_buttons.keys()):
            self.held_buttons[bkey] -= ended_fids
            if not self.held_buttons[bkey]:
                del self.held_buttons[bkey]

        pause_rect = pygame.Rect(INTERNAL_W - 26, 39, 22, 18)
        fs_rect = pygame.Rect(INTERNAL_W - 51, 39, 22, 18)
        wep_hud_rect = pygame.Rect(4, INTERNAL_H - 28, 106, 24)
        pwr_hud_rect = pygame.Rect(112, INTERNAL_H - 28, 116, 24)

        action_keys = ("jetpack", "jump", "fire", "shield", "crawl", "door", "power", "weapon", "dash", "grenade", "mine")

        # Assign newly pressed fingers!
        for fid in new_fids:
            px, py = pts[fid]
            if pause_rect.collidepoint(px, py):
                self.pause_requested = True
                continue
            if fs_rect.collidepoint(px, py):
                if not IS_WEB:
                    self.toggle_fullscreen_desktop()
                continue
            if wep_hud_rect.collidepoint(px, py):
                out["next_gun"] = True
                continue
            if pwr_hud_rect.collidepoint(px, py):
                out["cycle_power"] = True
                continue

            # Check circular action buttons first (with generous +5px touch halo)
            hit_btn = None
            best_d = 999.0
            for bkey in action_keys:
                bx, by, br = self._scaled_ctrl(bkey)
                d = math.hypot(px - bx, py - by)
                if d <= br + 5.0 and d < best_d:
                    best_d = d
                    hit_btn = bkey
            if hit_btn:
                self.held_buttons.setdefault(hit_btn, set()).add(fid)
                if hit_btn == "jump":
                    out["jump_pressed"] = True
                elif hit_btn == "shield":
                    out["shield_pressed"] = True
                elif hit_btn == "crawl":
                    out["crawl_pressed"] = True
                elif hit_btn == "door":
                    out["door_pressed"] = True
                elif hit_btn == "power":
                    out["use_power"] = True
                elif hit_btn == "weapon":
                    out["next_gun"] = True
                elif hit_btn == "dash":
                    out["dash_pressed"] = True
                elif hit_btn == "grenade":
                    out["grenade_pressed"] = True
                elif hit_btn == "mine":
                    out["mine_pressed"] = True
                continue

            # Check Move Joystick vs Aim/Fire Joystick
            mx0, my0, mr0 = self._scaled_ctrl("move_stick")
            ax0, ay0, ar0 = self._scaled_ctrl("aim_stick")
            if self.move_fid is None and (math.hypot(px - mx0, py - my0) <= mr0 * 1.65 or (px < INTERNAL_W * 0.42 and py > 85)):
                self.move_fid = fid
                self.move_origin = (mx0, my0)
                continue
            if self.aim_fid is None and (math.hypot(px - ax0, py - ay0) <= ar0 * 1.70 or (px >= INTERNAL_W * 0.52 and py > 75)):
                self.aim_fid = fid
                self.aim_origin = (ax0, ay0)
                continue

        # Update Move Stick
        if self.move_fid and self.move_fid in pts:
            px, py = pts[self.move_fid]
            ox, oy = self.move_origin
            _, _, mr = self._scaled_ctrl("move_stick")
            dx, dy = px - ox, py - oy
            dist = math.hypot(dx, dy)
            if dist > mr and dist > 0.001:
                dx, dy = dx / dist * mr, dy / dist * mr
            nx, ny = dx / max(1.0, mr), dy / max(1.0, mr)
            self.move_vec = (nx, ny)
            out["left"] = nx < -0.24
            out["right"] = nx > 0.24
            out["down"] = ny > 0.62
            # Classic Mini Militia upward thumb thrust!
            if ny < -0.58:
                out["jetpack"] = True
        else:
            self.move_vec = (0.0, 0.0)

        # Update Right Twin-Stick (360° Aim + Outer-Ring Auto-Fire!)
        self.aim_firing = False
        if self.aim_fid and self.aim_fid in pts:
            px, py = pts[self.aim_fid]
            ox, oy = self.aim_origin
            _, _, ar = self._scaled_ctrl("aim_stick")
            dx, dy = px - ox, py - oy
            dist = math.hypot(dx, dy)
            mag = min(1.0, dist / max(1.0, ar))
            if dist > ar and dist > 0.001:
                dx, dy = dx / dist * ar, dy / dist * ar
            self.aim_vec = (dx / max(1.0, ar), dy / max(1.0, ar))
            if mag >= 0.16:
                self.aim_angle = math.atan2(dy, dx)
                self.aim_active = True
            out["aim_active"] = True
            out["aim_angle"] = self.aim_angle
            if mag >= 0.54:
                self.aim_firing = True
                out["shoot"] = True
        else:
            self.aim_vec = (0.0, 0.0)

        if "jetpack" in self.held_buttons:
            out["jetpack"] = True
        if "door" in self.held_buttons:
            out["door_held"] = True
        if "fire" in self.held_buttons:
            out["shoot"] = True
            if self.aim_active:
                out["aim_active"] = True
                out["aim_angle"] = self.aim_angle

        self.prev_fids = cur_fids
        return out

    def draw_fullscreen_badge(self, surf, assets, x, y, w=24, h=18, mx=-1, my=-1, label=None):
        r = pygame.Rect(int(x), int(y), int(w), int(h))
        self.register_fs_button(r)
        hov = r.collidepoint(mx, my)
        is_fs = self.is_fullscreen()
        bg = (26, 46, 70) if hov else (14, 19, 32)
        col = PALETTE["ui_green"] if is_fs else (PALETTE["ui_gold"] if hov else PALETTE["ui_accent"])
        pygame.draw.rect(surf, bg, r, border_radius=3)
        pygame.draw.rect(surf, col, r, 1, border_radius=3)
        if label:
            assets.draw_text(surf, label, r.centerx, r.centery, col, size="sm", center=True)
        else:
            # Draw crisp 4-corner pixel fullscreen brackets icon!
            ix, iy, iw, ih = r.x + 5, r.y + 4, r.w - 10, r.h - 8
            for cx, cy, sx, sy in ((ix, iy, 1, 1), (ix + iw, iy, -1, 1), (ix, iy + ih, 1, -1), (ix + iw, iy + ih, -1, -1)):
                pygame.draw.line(surf, col, (cx, cy), (cx + sx * 3, cy), 1)
                pygame.draw.line(surf, col, (cx, cy), (cx, cy + sy * 3), 1)
        return r

    def draw_gameplay_hud(self, surf, assets, world):
        """Render translucent Mini Militia Twin-Stick Controls + Mobile Pause & Fullscreen Buttons."""
        # Always provide a compact Browser Fullscreen icon button top-right below radar!
        mobile = self.is_mobile_active()
        fs_x = INTERNAL_W - (51 if mobile else 26)
        self.draw_fullscreen_badge(surf, assets, fs_x, 39, 22, 16)

        if not mobile:
            return

        # Mobile Pause Button (`||`)
        pr = pygame.Rect(INTERNAL_W - 26, 39, 22, 16)
        pygame.draw.rect(surf, (14, 19, 32), pr, border_radius=3)
        pygame.draw.rect(surf, PALETTE["ui_gold"], pr, 1, border_radius=3)
        pygame.draw.line(surf, PALETTE["ui_gold"], (pr.centerx - 2, pr.y + 4), (pr.centerx - 2, pr.bottom - 4), 2)
        pygame.draw.line(surf, PALETTE["ui_gold"], (pr.centerx + 2, pr.y + 4), (pr.centerx + 2, pr.bottom - 4), 2)

        alpha = int(max(70, min(235, self.settings.mobile_opacity * 255)))
        ov = pygame.Surface((INTERNAL_W, INTERNAL_H), pygame.SRCALPHA)
        la = world.local_agent if world else None
        near_door = world.is_near_interactable(la) if (world and la) else False

        # Draw tactical aim sight line when right twin-stick is engaged!
        if self.aim_fid is not None and la and la.alive:
            sx = int(la.cx - world.cam_x)
            sy = int(la.cy - world.cam_y)
            for step_d in (18, 30, 44, 60):
                px = int(sx + math.cos(self.aim_angle) * step_d)
                py = int(sy + math.sin(self.aim_angle) * step_d)
                dot_c = (255, 85, 95, 200) if self.aim_firing else (0, 235, 255, 175)
                pygame.draw.circle(ov, dot_c, (px, py), 1)

        # 1. Left Move Stick
        mx0, my0, mr0 = self._scaled_ctrl("move_stick")
        pygame.draw.circle(ov, (14, 22, 36, int(alpha * 0.55)), (int(mx0), int(my0)), int(mr0))
        pygame.draw.circle(ov, (0, 228, 255, alpha), (int(mx0), int(my0)), int(mr0), 2)
        kx = int(mx0 + self.move_vec[0] * mr0 * 0.68)
        ky = int(my0 + self.move_vec[1] * mr0 * 0.68)
        pygame.draw.circle(ov, (0, 228, 255, min(255, alpha + 35)), (kx, ky), max(7, int(mr0 * 0.36)))

        # 2. Right Aim & Auto-Fire Stick
        ax0, ay0, ar0 = self._scaled_ctrl("aim_stick")
        aim_col = (255, 74, 92) if self.aim_firing else (255, 208, 64)
        pygame.draw.circle(ov, (26, 18, 28, int(alpha * 0.55)), (int(ax0), int(ay0)), int(ar0))
        pygame.draw.circle(ov, (*aim_col, alpha), (int(ax0), int(ay0)), int(ar0), 2)
        pygame.draw.circle(ov, (*aim_col, int(alpha * 0.45)), (int(ax0), int(ay0)), int(ar0 * 0.54), 1)
        akx = int(ax0 + self.aim_vec[0] * ar0 * 0.72)
        aky = int(ay0 + self.aim_vec[1] * ar0 * 0.72)
        pygame.draw.circle(ov, (*aim_col, min(255, alpha + 35)), (akx, aky), max(7, int(ar0 * 0.34)))

        # 3. Action Buttons
        for bkey, bcol in self.BUTTON_COLORS.items():
            bx, by, br = self._scaled_ctrl(bkey)
            pressed = (bkey in self.held_buttons) or (bkey == "shield" and la and la.shield_up) or (bkey == "crawl" and la and la.crawling)
            glow = (bkey == "door" and near_door)
            use_col = (80, 255, 150) if glow else bcol
            fill_a = min(240, int(alpha * (0.95 if (pressed or glow) else 0.50)))
            pygame.draw.circle(ov, (16, 22, 36, fill_a), (int(bx), int(by)), int(br))
            pygame.draw.circle(ov, (*use_col, min(255, alpha + (45 if (pressed or glow) else 0))), (int(bx), int(by)), int(br), 2 if (pressed or glow) else 1)
            lbl = DEFAULT_MOBILE_LAYOUT[bkey]["label"]
            assets.draw_text(surf, lbl, int(bx), int(by), use_col if (pressed or glow) else (235, 242, 255), size="sm", center=True)

        assets.draw_text(surf, "MOVE", int(mx0), int(my0 - mr0 - 5), (140, 195, 225), size="sm", center=True)
        assets.draw_text(surf, "AIM/FIRE", int(ax0), int(ay0 - ar0 - 5), aim_col, size="sm", center=True)
        surf.blit(ov, (0, 0))


class MobileControlEditor:
    """Interactive Drag-and-Drop Mobile HUD Control Editor in Options!"""

    def __init__(self, settings, assets, audio):
        self.settings = settings
        self.assets = assets
        self.audio = audio
        self.selected_key = "aim_stick"
        self.dragging_key = None
        self.drag_offset = (0.0, 0.0)
        self.toolbar_buttons = []

    def _pointer_pos(self, ev, screen_to_canvas):
        if ev.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
            surface = pygame.display.get_surface()
            sw, sh = surface.get_size() if surface else (INTERNAL_W, INTERNAL_H)
            return screen_to_canvas((ev.x * sw, ev.y * sh))
        if hasattr(ev, "pos"):
            return screen_to_canvas(ev.pos)
        return None

    def handle_event(self, ev, screen_to_canvas):
        is_down = (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1) or (ev.type == pygame.FINGERDOWN)
        is_move = (ev.type == pygame.MOUSEMOTION and pygame.mouse.get_pressed()[0]) or (ev.type == pygame.FINGERMOTION)
        is_up = (ev.type == pygame.MOUSEBUTTONUP and ev.button == 1) or (ev.type == pygame.FINGERUP)

        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.settings.save()
            return "done"

        pt = self._pointer_pos(ev, screen_to_canvas)
        if pt is None:
            return None
        px, py = pt

        if is_down:
            for rect, act in self.toolbar_buttons:
                if rect.collidepoint(px, py):
                    self.audio.play("menu_select")
                    return self._exec_toolbar(act)

            # Hit-test controls (prefer smaller buttons over larger sticks if overlapping)
            sc = self.settings.mobile_scale
            candidates = []
            for key, spec in self.settings.mobile_layout.items():
                r = spec["r"] * sc
                d = math.hypot(px - spec["x"], py - spec["y"])
                if d <= r + 6:
                    candidates.append((r, key, spec))
            if candidates:
                candidates.sort(key=lambda x: x[0])
                _, hit_k, spec = candidates[0]
                self.selected_key = hit_k
                self.dragging_key = hit_k
                self.drag_offset = (spec["x"] - px, spec["y"] - py)
                self.audio.play("menu_move")

        elif is_move and self.dragging_key:
            spec = self.settings.mobile_layout[self.dragging_key]
            r = int(spec["r"] * self.settings.mobile_scale)
            nx = max(r + 4, min(INTERNAL_W - r - 4, int(px + self.drag_offset[0])))
            ny = max(34 + r, min(INTERNAL_H - r - 4, int(py + self.drag_offset[1])))
            spec["x"] = nx
            spec["y"] = ny

        elif is_up and self.dragging_key:
            self.dragging_key = None
            self.settings.save()

        return None

    def _exec_toolbar(self, act):
        spec = self.settings.mobile_layout.get(self.selected_key)
        if act == "size_minus" and spec:
            spec["r"] = max(11, int(spec["r"]) - 2)
            self.settings.save()
        elif act == "size_plus" and spec:
            spec["r"] = min(46, int(spec["r"]) + 2)
            self.settings.save()
        elif act == "scale_cycle":
            nxt = round(self.settings.mobile_scale + 0.15, 2)
            self.settings.mobile_scale = 0.75 if nxt > 1.38 else nxt
            self.settings.save()
        elif act == "alpha_cycle":
            nxt = round(self.settings.mobile_opacity + 0.15, 2)
            self.settings.mobile_opacity = 0.40 if nxt > 0.92 else nxt
            self.settings.save()
        elif act == "reset":
            self.settings.reset_mobile_layout()
        elif act == "done":
            self.settings.save()
            return "done"
        return None

    def draw(self, surf, mx, my):
        surf.fill((10, 14, 24))
        for gx in range(0, INTERNAL_W, 24):
            pygame.draw.line(surf, (18, 26, 42), (gx, 28), (gx, INTERNAL_H))
        for gy in range(28, INTERNAL_H, 24):
            pygame.draw.line(surf, (18, 26, 42), (0, gy), (INTERNAL_W, gy))

        # Top Editor Toolbar
        pygame.draw.rect(surf, (15, 20, 34), (0, 0, INTERNAL_W, 28))
        pygame.draw.line(surf, PALETTE["ui_accent"], (0, 28), (INTERNAL_W, 28), 1)

        self.toolbar_buttons = []
        btns = [
            ("BTN -", "size_minus", 44, PALETTE["ui_accent"]),
            ("BTN +", "size_plus", 44, PALETTE["ui_accent"]),
            (f"SCALE:{int(self.settings.mobile_scale * 100)}%", "scale_cycle", 78, PALETTE["ui_gold"]),
            (f"OPA:{int(self.settings.mobile_opacity * 100)}%", "alpha_cycle", 72, PALETTE["ui_purple"]),
            ("RESET", "reset", 56, PALETTE["ui_red"]),
            ("SAVE & BACK", "done", 92, PALETTE["ui_green"]),
        ]
        bx = 8
        for lbl, act, bw, col in btns:
            r = pygame.Rect(bx, 4, bw, 20)
            hov = r.collidepoint(mx, my)
            pygame.draw.rect(surf, (26, 42, 66) if hov else (18, 24, 40), r, border_radius=3)
            pygame.draw.rect(surf, col if hov else PALETTE["ui_border"], r, 1, border_radius=3)
            self.assets.draw_text(surf, lbl, r.centerx, r.centery, col, size="sm", center=True)
            self.toolbar_buttons.append((r, act))
            bx += bw + 6

        sel_lbl = DEFAULT_MOBILE_LAYOUT.get(self.selected_key, {"label": ""})["label"]
        self.assets.draw_text(
            surf,
            f"DRAG ANY CONTROL TO MOVE  |  SELECTED: {sel_lbl}",
            INTERNAL_W // 2,
            40,
            PALETTE["ui_gold"],
            size="sm",
            center=True,
        )

        # Preview Agent in center of arena
        pack = self.assets.get_agent_frames(self.settings.color_idx)
        spr = pack["r"]["fly"][0]
        surf.blit(spr, (INTERNAL_W // 2 - 9, INTERNAL_H // 2 - 10))

        # Draw all draggable controls
        sc = self.settings.mobile_scale
        alpha = int(self.settings.mobile_opacity * 255)
        ov = pygame.Surface((INTERNAL_W, INTERNAL_H), pygame.SRCALPHA)
        for key, spec in self.settings.mobile_layout.items():
            cx, cy = int(spec["x"]), int(spec["y"])
            cr = max(11, int(spec["r"] * sc))
            is_sel = (key == self.selected_key)
            col = MobileTouchController.BUTTON_COLORS.get(key, (0, 228, 255) if key == "move_stick" else (255, 208, 64))
            pygame.draw.circle(ov, (18, 26, 44, min(240, int(alpha * 0.72))), (cx, cy), cr)
            pygame.draw.circle(ov, (*col, min(255, alpha + 30)), (cx, cy), cr, 2)
            if is_sel:
                pygame.draw.circle(ov, (255, 255, 255, 240), (cx, cy), cr + 3, 1)
            self.assets.draw_text(surf, spec["label"], cx, cy, PALETTE["white"] if is_sel else col, size="sm", center=True)
        surf.blit(ov, (0, 0))
