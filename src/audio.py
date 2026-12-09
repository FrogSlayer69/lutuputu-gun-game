"""Dual-Engine Arcade & Spy Synth Audio:
- Browser (Pygbag WASM): Native JavaScript Web Audio API (`window.LutuAudio`) with automatic user-gesture unlock & zero latency!
- Desktop Python: Fast LUT 44-byte RIFF PCM WAV synthesizer via `pygame.mixer`.
"""
import io
import math
import random
import struct
import pygame
from src.config import IS_WEB


JS_WEBAUDIO_ENGINE = r"""
(function() {
    if (window.LutuAudio) return;
    var AC = window.AudioContext || window.webkitAudioContext;
    var engine = {
        ctx: null,
        sfxGain: null,
        musGain: null,
        noiseBuf: null,
        sfxVol: 0.75,
        musVol: 0.45,
        musicRunning: false,
        musicTimer: null,
        stepIdx: 0,

        init: function() {
            if (this.ctx || !AC) return;
            try {
                this.ctx = new AC();
                this.sfxGain = this.ctx.createGain();
                this.sfxGain.gain.value = this.sfxVol;
                this.sfxGain.connect(this.ctx.destination);

                this.musGain = this.ctx.createGain();
                this.musGain.gain.value = this.musVol * 0.45;
                this.musGain.connect(this.ctx.destination);

                // 1-second white noise buffer for explosions, shotguns, snares, jetpacks & flames
                var sr = this.ctx.sampleRate;
                this.noiseBuf = this.ctx.createBuffer(1, sr, sr);
                var data = this.noiseBuf.getChannelData(0);
                for (var i = 0; i < sr; i++) data[i] = Math.random() * 2 - 1;
            } catch (e) {}
        },

        unlock: function() {
            this.init();
            if (this.ctx && this.ctx.state === "suspended") {
                this.ctx.resume();
            }
            if (!this.musicRunning) {
                this.startMusic();
            }
        },

        setVolumes: function(sfx, mus) {
            this.sfxVol = Math.max(0, Math.min(1, sfx));
            this.musVol = Math.max(0, Math.min(1, mus));
            if (this.sfxGain && this.ctx) {
                this.sfxGain.gain.setTargetAtTime(this.sfxVol, this.ctx.currentTime, 0.02);
            }
            if (this.musGain && this.ctx) {
                this.musGain.gain.setTargetAtTime(this.musVol * 0.45, this.ctx.currentTime, 0.02);
            }
        },

        _tone: function(type, f0, f1, dur, vol, delay) {
            if (!this.ctx || this.sfxVol <= 0.01) return;
            var t0 = this.ctx.currentTime + (delay || 0);
            var osc = this.ctx.createOscillator();
            var g = this.ctx.createGain();
            osc.type = type;
            osc.frequency.setValueAtTime(Math.max(20, f0), t0);
            if (f1 && f1 !== f0) {
                osc.frequency.exponentialRampToValueAtTime(Math.max(20, f1), t0 + dur);
            }
            g.gain.setValueAtTime(Math.max(0.001, vol), t0);
            g.gain.exponentialRampToValueAtTime(0.001, t0 + dur);
            osc.connect(g);
            g.connect(this.sfxGain);
            osc.start(t0);
            osc.stop(t0 + dur + 0.01);
        },

        _noise: function(dur, vol, filterFreq, filterType, delay) {
            if (!this.ctx || !this.noiseBuf || this.sfxVol <= 0.01) return;
            var t0 = this.ctx.currentTime + (delay || 0);
            var src = this.ctx.createBufferSource();
            src.buffer = this.noiseBuf;
            var filt = this.ctx.createBiquadFilter();
            filt.type = filterType || "lowpass";
            filt.frequency.setValueAtTime(filterFreq || 1200, t0);
            var g = this.ctx.createGain();
            g.gain.setValueAtTime(Math.max(0.001, vol), t0);
            g.gain.exponentialRampToValueAtTime(0.001, t0 + dur);
            src.connect(filt);
            filt.connect(g);
            g.connect(this.sfxGain);
            src.start(t0);
            src.stop(t0 + dur + 0.01);
        },

        play: function(name, scale) {
            this.unlock();
            if (!this.ctx || this.sfxVol <= 0.01) return;
            var v = (scale || 1.0) * 0.36;
            switch (name) {
                case "pistol":
                    this._tone("square", 640, 170, 0.075, v);
                    this._noise(0.05, v * 0.5, 1800, "bandpass");
                    break;
                case "carbine":
                    this._tone("sawtooth", 780, 200, 0.065, v * 0.9);
                    this._noise(0.04, v * 0.4, 2200, "bandpass");
                    break;
                case "shotgun":
                    this._tone("square", 280, 58, 0.17, v * 1.25);
                    this._noise(0.16, v * 1.1, 1100, "lowpass");
                    break;
                case "flame":
                    this._noise(0.09, v * 0.55, 700, "bandpass");
                    break;
                case "rpg":
                    this._tone("sawtooth", 230, 82, 0.22, v * 1.1);
                    this._noise(0.20, v * 0.85, 950, "lowpass");
                    break;
                case "rail":
                    this._tone("sawtooth", 1550, 240, 0.21, v * 1.1);
                    this._tone("sine", 2200, 420, 0.18, v * 0.7);
                    break;
                case "tesla":
                    this._tone("square", 1250, 480, 0.13, v * 0.9);
                    this._noise(0.09, v * 0.5, 3200, "highpass");
                    break;
                case "plasma":
                    this._tone("triangle", 580, 220, 0.13, v);
                    break;
                case "explosion":
                    this._tone("sawtooth", 135, 28, 0.42, v * 1.4);
                    this._noise(0.44, v * 1.35, 620, "lowpass");
                    break;
                case "shield_block":
                    this._tone("triangle", 1250, 1820, 0.085, v);
                    break;
                case "shield_break":
                    this._tone("square", 940, 130, 0.25, v * 1.2);
                    this._noise(0.22, v * 0.9, 2400, "bandpass");
                    break;
                case "jetpack":
                    this._noise(0.075, v * 0.5, 480, "lowpass");
                    break;
                case "jump":
                    this._tone("square", 250, 560, 0.095, v * 0.75);
                    break;
                case "double_jump":
                    this._tone("triangle", 380, 890, 0.12, v * 0.85);
                    break;
                case "dash":
                    this._tone("sawtooth", 880, 220, 0.13, v * 0.9);
                    this._noise(0.09, v * 0.45, 2000, "bandpass");
                    break;
                case "emp":
                    this._tone("sawtooth", 1040, 95, 0.30, v * 1.15);
                    break;
                case "powerup":
                    this._tone("square", 440, 587, 0.07, v * 0.85, 0);
                    this._tone("square", 587, 880, 0.11, v * 0.9, 0.07);
                    break;
                case "heal":
                    this._tone("triangle", 523, 659, 0.07, v * 0.85, 0);
                    this._tone("triangle", 659, 1046, 0.11, v * 0.85, 0.07);
                    break;
                case "door":
                    this._tone("triangle", 240, 440, 0.09, v * 0.8, 0);
                    this._tone("sine", 660, 880, 0.08, v * 0.7, 0.08);
                    break;
                case "hack":
                    this._tone("square", 880, 1175, 0.05, v * 0.8, 0);
                    this._tone("square", 1175, 1568, 0.07, v * 0.85, 0.05);
                    break;
                case "hit":
                    this._tone("square", 340, 130, 0.055, v * 0.75);
                    break;
                case "hurt":
                    this._tone("sawtooth", 270, 90, 0.15, v * 1.1);
                    break;
                case "death":
                    this._tone("sawtooth", 340, 55, 0.34, v * 1.25);
                    break;
                case "menu_move":
                    this._tone("square", 620, 760, 0.035, v * 0.55);
                    break;
                case "menu_select":
                    this._tone("square", 520, 1040, 0.085, v * 0.75);
                    break;
                case "win":
                    this._tone("square", 523, 523, 0.09, v * 0.9, 0);
                    this._tone("square", 659, 659, 0.09, v * 0.9, 0.10);
                    this._tone("square", 784, 784, 0.09, v * 0.9, 0.20);
                    this._tone("square", 1046, 1046, 0.22, v, 0.30);
                    break;
                case "countdown_tick":
                    // Warm, comforting marimba/bell chime for last 10..4 seconds
                    this._tone("sine", 587.3, 587.3, 0.22, v * 0.65, 0);
                    this._tone("triangle", 880.0, 880.0, 0.18, v * 0.38, 0.02);
                    break;
                case "countdown_low":
                    // Gentle warm harmonic chime for 3..1 seconds
                    this._tone("sine", 659.3, 659.3, 0.24, v * 0.72, 0);
                    this._tone("triangle", 987.8, 987.8, 0.22, v * 0.48, 0.03);
                    break;
                case "countdown_end":
                    // Soothing resolving major chord chime when match concludes!
                    this._tone("sine", 523.3, 523.3, 0.38, v * 0.75, 0);
                    this._tone("triangle", 659.3, 659.3, 0.36, v * 0.65, 0.06);
                    this._tone("sine", 784.0, 784.0, 0.36, v * 0.65, 0.12);
                    this._tone("triangle", 1046.5, 1046.5, 0.45, v * 0.70, 0.18);
                    break;
                case "host_crown":
                    this._tone("triangle", 523.3, 784.0, 0.10, v * 0.75, 0);
                    this._tone("sine", 784.0, 1046.5, 0.16, v * 0.80, 0.09);
                    break;
            }
        },

        startMusic: function() {
            this.init();
            if (!this.ctx || this.musicRunning) return;
            this.musicRunning = true;
            var bass = [
                98.0, 0, 98.0, 0, 98.0, 116.5, 0, 123.5,
                98.0, 0, 98.0, 0, 87.3, 0, 92.5, 0,
                130.8, 0, 130.8, 0, 130.8, 155.6, 0, 146.8,
                116.5, 0, 110.0, 0, 98.0, 0, 87.3, 92.5
            ];
            var lead = [
                0, 0, 392.0, 0, 466.2, 0, 523.3, 0,
                392.0, 0, 349.2, 370.0, 392.0, 0, 0, 0,
                523.3, 0, 622.3, 0, 587.3, 0, 523.3, 0,
                466.2, 0, 523.3, 0, 440.0, 0, 392.0, 0
            ];
            var self = this;
            this.musicTimer = setInterval(function() {
                if (!self.ctx || self.ctx.state !== "running" || self.musVol <= 0.01) return;
                var idx = self.stepIdx % bass.length;
                self.stepIdx++;
                var t0 = self.ctx.currentTime;
                var bf = bass[idx];
                var lf = lead[idx];
                if (bf > 0) {
                    var bo = self.ctx.createOscillator();
                    var bg = self.ctx.createGain();
                    bo.type = "sawtooth";
                    bo.frequency.setValueAtTime(bf, t0);
                    bg.gain.setValueAtTime(0.18, t0);
                    bg.gain.exponentialRampToValueAtTime(0.01, t0 + 0.13);
                    bo.connect(bg); bg.connect(self.musGain);
                    bo.start(t0); bo.stop(t0 + 0.14);
                }
                if (lf > 0) {
                    var lo = self.ctx.createOscillator();
                    var lg = self.ctx.createGain();
                    lo.type = "square";
                    lo.frequency.setValueAtTime(lf, t0);
                    lg.gain.setValueAtTime(0.09, t0);
                    lg.gain.exponentialRampToValueAtTime(0.008, t0 + 0.13);
                    lo.connect(lg); lg.connect(self.musGain);
                    lo.start(t0); lo.stop(t0 + 0.14);
                }
                if (idx % 4 === 0) {
                    var ko = self.ctx.createOscillator();
                    var kg = self.ctx.createGain();
                    ko.type = "sine";
                    ko.frequency.setValueAtTime(130, t0);
                    ko.frequency.exponentialRampToValueAtTime(38, t0 + 0.08);
                    kg.gain.setValueAtTime(0.24, t0);
                    kg.gain.exponentialRampToValueAtTime(0.01, t0 + 0.085);
                    ko.connect(kg); kg.connect(self.musGain);
                    ko.start(t0); ko.stop(t0 + 0.09);
                }
            }, 155);
        }
    };

    window.LutuAudio = engine;
    ["pointerdown", "mousedown", "keydown", "touchstart"].forEach(function(ev) {
        window.addEventListener(ev, function() { engine.unlock(); }, { passive: true });
    });
})();
"""


def _make_wav_bytes(samples, sample_rate=22050):
    """Pack float samples [-1..1] into a 44-byte RIFF 16-bit mono PCM WAV buffer without importing `wave`."""
    clamped = [max(-32767, min(32767, int(s * 32767))) for s in samples]
    pcm_data = struct.pack(f"<{len(clamped)}h", *clamped)
    data_size = len(pcm_data)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        sample_rate,
        sample_rate * 2,
        2,
        16,
        b"data",
        data_size,
    )
    return io.BytesIO(header + pcm_data)


_SIN_LUT = [math.sin(i * math.tau / 256.0) for i in range(256)]


class SoundManager:
    """Drives WebAudio in Browser (`IS_WEB`) and `pygame.mixer` on Desktop so audio ALWAYS plays cleanly."""

    def __init__(self, settings):
        self.settings = settings
        self.enabled = False
        self.sounds = {}
        self.music_channel = None
        self.music_sound = None
        self.jetpack_cooldown = 0.0
        self.flame_cooldown = 0.0
        self._init_backend()

    def _init_backend(self):
        if IS_WEB:
            try:
                import platform
                platform.window.eval(JS_WEBAUDIO_ENGINE)
                platform.window.LutuAudio.setVolumes(self.settings.sfx_volume, self.settings.music_volume)
                self.enabled = True
            except Exception:
                self.enabled = False
            return

        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
            pygame.mixer.set_num_channels(16)
            self.enabled = True
            self._build_desktop_sounds()
        except Exception:
            self.enabled = False

    def _tone(self, duration, freq_start, freq_end=None, wave_type="square", noise=0.0, vol=0.5, decay=1.8):
        sr = 22050
        n = max(1, int(sr * duration))
        if freq_end is None:
            freq_end = freq_start
        out = [0.0] * n
        phase = 0.0
        inv_sr = 1.0 / sr
        attack_inv = 1.0 / max(1, int(sr * 0.003))
        rng = random.Random(42 + int(freq_start * 10))
        df = freq_end - freq_start
        for i in range(n):
            t = i / n
            att = min(1.0, i * attack_inv)
            env = ((1.0 - t) ** decay) * att
            phase = (phase + (freq_start + df * t) * inv_sr) % 1.0
            if wave_type == "square":
                val = 1.0 if phase < 0.5 else -1.0
            elif wave_type == "saw":
                val = 2.0 * phase - 1.0
            elif wave_type == "tri":
                val = 4.0 * abs(phase - 0.5) - 1.0
            else:
                val = _SIN_LUT[int(phase * 256.0) & 255]
            if noise > 0.0:
                val = val * (1.0 - noise) + (rng.random() * 2.0 - 1.0) * noise
            out[i] = val * env * vol
        return out

    def _register(self, name, samples):
        try:
            self.sounds[name] = pygame.mixer.Sound(file=_make_wav_bytes(samples))
        except Exception:
            pass

    def _build_desktop_sounds(self):
        self._register("pistol", self._tone(0.08, 620, 180, "square", noise=0.25, vol=0.45))
        self._register("carbine", self._tone(0.065, 780, 210, "saw", noise=0.22, vol=0.42))
        self._register("shotgun", self._tone(0.18, 320, 65, "square", noise=0.68, vol=0.62))
        self._register("flame", self._tone(0.09, 240, 110, "saw", noise=0.88, vol=0.28))
        self._register("rpg", self._tone(0.24, 220, 95, "saw", noise=0.55, vol=0.58))
        self._register("rail", self._tone(0.22, 1450, 260, "saw", noise=0.18, vol=0.56))
        self._register("tesla", self._tone(0.14, 1180, 520, "square", noise=0.42, vol=0.48))
        self._register("plasma", self._tone(0.13, 540, 240, "tri", noise=0.15, vol=0.50))
        self._register("explosion", self._tone(0.42, 140, 32, "square", noise=0.78, vol=0.70))
        self._register("shield_block", self._tone(0.09, 1250, 1780, "tri", noise=0.15, vol=0.52))
        self._register("shield_break", self._tone(0.26, 920, 140, "square", noise=0.65, vol=0.65))
        self._register("jetpack", self._tone(0.08, 155, 95, "saw", noise=0.82, vol=0.25))
        self._register("jump", self._tone(0.10, 260, 560, "square", vol=0.35))
        self._register("double_jump", self._tone(0.13, 380, 880, "tri", vol=0.42))
        self._register("dash", self._tone(0.14, 860, 240, "saw", noise=0.35, vol=0.48))
        self._register("emp", self._tone(0.30, 980, 110, "saw", noise=0.30, vol=0.60))
        self._register("powerup", self._tone(0.07, 440, 587, "square", vol=0.4) + self._tone(0.11, 587, 880, "square", vol=0.45))
        self._register("heal", self._tone(0.07, 523, 659, "tri", vol=0.42) + self._tone(0.10, 659, 1046, "tri", vol=0.42))
        self._register("door", self._tone(0.10, 240, 420, "tri", noise=0.22, vol=0.42) + self._tone(0.08, 660, 880, "sine", vol=0.32))
        self._register("hack", self._tone(0.05, 880, 1175, "square", vol=0.38) + self._tone(0.07, 1175, 1568, "square", vol=0.40))
        self._register("hit", self._tone(0.055, 360, 140, "square", noise=0.35, vol=0.38))
        self._register("hurt", self._tone(0.15, 280, 95, "saw", noise=0.40, vol=0.56))
        self._register("death", self._tone(0.34, 340, 58, "saw", noise=0.52, vol=0.64))
        self._register("menu_move", self._tone(0.04, 620, 740, "square", vol=0.28))
        self._register("menu_select", self._tone(0.09, 520, 1040, "square", vol=0.38))
        self._register("win", self._tone(0.10, 523, 523, "square", vol=0.42) + self._tone(0.10, 659, 659, "square", vol=0.42) + self._tone(0.22, 1046, 1046, "square", vol=0.48))
        self._register("countdown_tick", self._tone(0.18, 587, 587, "sine", vol=0.30, decay=2.4) + self._tone(0.14, 880, 880, "tri", vol=0.22, decay=2.6))
        self._register("countdown_low", self._tone(0.20, 659, 659, "sine", vol=0.34, decay=2.2) + self._tone(0.18, 988, 988, "tri", vol=0.26, decay=2.4))
        self._register("countdown_end", self._tone(0.14, 523, 523, "sine", vol=0.35) + self._tone(0.14, 659, 659, "tri", vol=0.34) + self._tone(0.28, 1046, 1046, "sine", vol=0.38, decay=2.0))
        self._register("host_crown", self._tone(0.09, 523, 784, "tri", vol=0.35) + self._tone(0.14, 784, 1046, "sine", vol=0.38))

    def start_music(self):
        if not self.enabled:
            return
        if IS_WEB:
            try:
                import platform
                platform.window.LutuAudio.setVolumes(self.settings.sfx_volume, self.settings.music_volume)
                platform.window.LutuAudio.unlock()
            except Exception:
                pass
            return

    def update_volumes(self):
        if not self.enabled:
            return
        if IS_WEB:
            try:
                import platform
                platform.window.LutuAudio.setVolumes(self.settings.sfx_volume, self.settings.music_volume)
            except Exception:
                pass
        elif self.music_sound:
            try:
                self.music_sound.set_volume(max(0.0, min(1.0, self.settings.music_volume)))
            except Exception:
                pass

    def update(self, dt):
        if self.jetpack_cooldown > 0:
            self.jetpack_cooldown -= dt
        if self.flame_cooldown > 0:
            self.flame_cooldown -= dt

    def play(self, name, vol_scale=1.0):
        if not self.enabled or self.settings.sfx_volume <= 0.01:
            return
        if name == "jetpack":
            if self.jetpack_cooldown > 0:
                return
            self.jetpack_cooldown = 0.075
        elif name == "flame":
            if self.flame_cooldown > 0:
                return
            self.flame_cooldown = 0.065

        if IS_WEB:
            try:
                import platform
                platform.window.LutuAudio.play(name, float(vol_scale))
            except Exception:
                pass
            return

        snd = self.sounds.get(name)
        if snd is None:
            return
        try:
            ch = pygame.mixer.find_channel(True)
            if ch and ch != self.music_channel:
                snd.set_volume(max(0.0, min(1.0, self.settings.sfx_volume * vol_scale)))
                ch.play(snd)
        except Exception:
            pass
