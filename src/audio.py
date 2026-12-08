"""Zero-dependency fast LUT arcade & spy synth audio engine (Desktop + Pygbag WASM)."""
import io
import math
import random
import struct
import pygame


def _make_wav_bytes(samples, sample_rate=22050):
    """Pack float samples [-1..1] into a 44-byte RIFF 16-bit mono PCM WAV buffer without importing `wave`."""
    clamped = [max(-32767, min(32767, int(s * 32767))) for s in samples]
    pcm_data = struct.pack(f"<{len(clamped)}h", *clamped)
    data_size = len(pcm_data)
    byte_rate = sample_rate * 2  # mono * 2 bytes
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,           # PCM chunk size
        1,            # AudioFormat = 1 (PCM)
        1,            # NumChannels = 1 (Mono)
        sample_rate,  # SampleRate
        byte_rate,    # ByteRate
        2,            # BlockAlign
        16,           # BitsPerSample
        b"data",
        data_size,
    )
    return io.BytesIO(header + pcm_data)


# Precomputed 256-entry sine LUT for sub-20ms startup synthesis in WebAssembly
_SIN_LUT = [math.sin(i * math.tau / 256.0) for i in range(256)]


class SoundManager:
    """Synthesizes punchy retro Contra + Mission Impossible SFX and looping music with LUT speed."""

    def __init__(self, settings):
        self.settings = settings
        self.enabled = False
        self.sounds = {}
        self.music_channel = None
        self.music_sound = None
        self.jetpack_cooldown = 0.0
        self.flame_cooldown = 0.0
        self._init_mixer()

    def _init_mixer(self):
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
            pygame.mixer.set_num_channels(16)
            self.enabled = True
            self._build_all_sounds()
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
        lut = _SIN_LUT
        df = freq_end - freq_start

        for i in range(n):
            t = i / n
            att = i * attack_inv
            if att > 1.0:
                att = 1.0
            env = ((1.0 - t) ** decay) * att
            freq = freq_start + df * t
            phase = (phase + freq * inv_sr) % 1.0
            if wave_type == "square":
                val = 1.0 if phase < 0.5 else -1.0
            elif wave_type == "saw":
                val = 2.0 * phase - 1.0
            elif wave_type == "tri":
                val = 4.0 * abs(phase - 0.5) - 1.0
            else:
                val = lut[int(phase * 256.0) & 255]
            if noise > 0.0:
                val = val * (1.0 - noise) + (rng.random() * 2.0 - 1.0) * noise
            out[i] = val * env * vol
        return out

    def _register(self, name, samples):
        if not self.enabled:
            return
        try:
            self.sounds[name] = pygame.mixer.Sound(file=_make_wav_bytes(samples))
        except Exception:
            pass

    def _build_music_loop(self):
        """Fast LUT-synthesized 5/4 -> 4/4 spy-action Contra chiptune loop (~9.6s)."""
        sr = 22050
        inv_sr = 1.0 / sr
        step_dur = 0.15
        bass_notes = [
            98.0, 0, 98.0, 0, 98.0, 116.5, 0, 123.5,
            98.0, 0, 98.0, 0, 87.3, 0, 92.5, 0,
            98.0, 0, 98.0, 0, 98.0, 116.5, 0, 123.5,
            130.8, 0, 116.5, 0, 98.0, 0, 87.3, 92.5,
            130.8, 0, 130.8, 0, 130.8, 155.6, 0, 146.8,
            116.5, 0, 116.5, 0, 110.0, 0, 98.0, 0,
            98.0, 0, 116.5, 0, 130.8, 0, 146.8, 155.6,
            146.8, 0, 130.8, 0, 116.5, 0, 92.5, 0,
        ]
        lead_notes = [
            0, 0, 392.0, 0, 466.2, 0, 523.3, 0,
            392.0, 0, 349.2, 370.0, 392.0, 0, 0, 0,
            0, 0, 587.3, 0, 523.3, 0, 466.2, 0,
            392.0, 466.2, 523.3, 0, 392.0, 0, 0, 0,
            523.3, 0, 622.3, 0, 587.3, 0, 523.3, 0,
            466.2, 0, 523.3, 0, 440.0, 0, 392.0, 0,
            392.0, 466.2, 587.3, 0, 622.3, 587.3, 523.3, 466.2,
            587.3, 0, 523.3, 0, 466.2, 392.0, 370.0, 0,
        ]
        step_samples = int(sr * step_dur)
        inv_step = 1.0 / step_samples
        total = step_samples * len(bass_notes)
        track = [0.0] * total
        rng = random.Random(777)
        lut = _SIN_LUT

        b_phase = 0.0
        l_phase = 0.0
        for idx in range(len(bass_notes)):
            bf = bass_notes[idx] * inv_sr
            lf = lead_notes[idx] * inv_sr
            offset = idx * step_samples
            kick = (idx % 4 == 0)
            snare = (idx % 4 == 2)
            hat = (idx % 2 == 1)
            k_phase = 0.0
            for i in range(step_samples):
                t = i * inv_step
                val = 0.0
                if bf > 0.0:
                    b_phase = (b_phase + bf) % 1.0
                    val += (2.0 * b_phase - 1.0) * (1.0 - t * 0.75) * 0.20
                if lf > 0.0:
                    l_phase = (l_phase + lf) % 1.0
                    val += (1.0 if l_phase < 0.5 else -1.0) * (1.0 - t * 0.65) * 0.11
                if kick and t < 0.45:
                    kt = t * 2.222
                    k_phase = (k_phase + (135.0 * (1.0 - kt * 0.72)) * inv_sr) % 1.0
                    val += lut[int(k_phase * 256.0) & 255] * (1.0 - kt) * 0.24
                if snare and t < 0.35:
                    st = 1.0 - t * 2.857
                    val += (rng.random() * 2.0 - 1.0) * (st * st) * 0.14
                if hat and t < 0.15:
                    ht = 1.0 - t * 6.666
                    val += (rng.random() * 2.0 - 1.0) * (ht * ht) * 0.05
                if val > 0.85:
                    val = 0.85
                elif val < -0.85:
                    val = -0.85
                track[offset + i] = val
        return track

    def _build_all_sounds(self):
        self._register("pistol", self._tone(0.08, 620, 180, "square", noise=0.25, vol=0.45, decay=2.0))
        self._register("carbine", self._tone(0.065, 780, 210, "saw", noise=0.22, vol=0.42, decay=2.2))
        self._register("shotgun", self._tone(0.18, 320, 65, "square", noise=0.68, vol=0.62, decay=1.6))
        self._register("flame", self._tone(0.09, 240, 110, "saw", noise=0.88, vol=0.28, decay=1.4))
        self._register("rpg", self._tone(0.24, 220, 95, "saw", noise=0.55, vol=0.58, decay=1.3))
        self._register("rail", self._tone(0.22, 1450, 260, "saw", noise=0.18, vol=0.56, decay=1.4))
        self._register("tesla", self._tone(0.14, 1180, 520, "square", noise=0.42, vol=0.48, decay=1.7))
        self._register("plasma", self._tone(0.13, 540, 240, "tri", noise=0.15, vol=0.50, decay=1.6))
        self._register("explosion", self._tone(0.45, 140, 32, "square", noise=0.78, vol=0.72, decay=1.3))
        self._register("shield_block", self._tone(0.09, 1250, 1780, "tri", noise=0.15, vol=0.52, decay=2.2))
        self._register("shield_break", self._tone(0.28, 920, 140, "square", noise=0.65, vol=0.65, decay=1.4))
        self._register("jetpack", self._tone(0.08, 155, 95, "saw", noise=0.82, vol=0.25, decay=1.3))
        self._register("jump", self._tone(0.10, 260, 560, "square", noise=0.0, vol=0.35, decay=1.8))
        self._register("double_jump", self._tone(0.13, 380, 880, "tri", noise=0.05, vol=0.42, decay=1.6))
        self._register("dash", self._tone(0.14, 860, 240, "saw", noise=0.35, vol=0.48, decay=1.7))
        self._register("emp", self._tone(0.32, 980, 110, "saw", noise=0.30, vol=0.60, decay=1.3))
        self._register(
            "powerup",
            self._tone(0.07, 440, 587, "square", vol=0.4) + self._tone(0.12, 587, 880, "square", vol=0.45),
        )
        self._register(
            "heal",
            self._tone(0.07, 523, 659, "tri", vol=0.42) + self._tone(0.10, 659, 1046, "tri", vol=0.42),
        )
        self._register(
            "door",
            self._tone(0.10, 240, 420, "tri", noise=0.22, vol=0.42)
            + self._tone(0.08, 660, 880, "sine", vol=0.32),
        )
        self._register(
            "hack",
            self._tone(0.05, 880, 1175, "square", vol=0.38)
            + self._tone(0.07, 1175, 1568, "square", vol=0.40),
        )
        self._register("hit", self._tone(0.06, 360, 140, "square", noise=0.35, vol=0.40, decay=2.2))
        self._register("hurt", self._tone(0.16, 280, 95, "saw", noise=0.40, vol=0.58, decay=1.5))
        self._register("death", self._tone(0.36, 340, 58, "saw", noise=0.52, vol=0.65, decay=1.2))
        self._register("menu_move", self._tone(0.04, 620, 740, "square", vol=0.28, decay=2.4))
        self._register("menu_select", self._tone(0.09, 520, 1040, "square", vol=0.38, decay=1.8))
        self._register(
            "win",
            self._tone(0.10, 523, 523, "square", vol=0.42)
            + self._tone(0.10, 659, 659, "square", vol=0.42)
            + self._tone(0.10, 784, 784, "square", vol=0.42)
            + self._tone(0.24, 1046, 1046, "square", vol=0.48),
        )

    def start_music(self):
        if not self.enabled:
            return
        try:
            # Synthesize music lazily on first user gesture so initial WASM boot is near-instant!
            if self.music_sound is None:
                self.music_sound = pygame.mixer.Sound(file=_make_wav_bytes(self._build_music_loop()))
            if self.music_channel is None or not self.music_channel.get_busy():
                self.music_channel = pygame.mixer.Channel(0)
                self.music_sound.set_volume(max(0.0, min(1.0, self.settings.music_volume)))
                self.music_channel.play(self.music_sound, loops=-1)
            else:
                self.music_sound.set_volume(max(0.0, min(1.0, self.settings.music_volume)))
        except Exception:
            pass

    def update_volumes(self):
        if self.enabled and self.music_sound:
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
            self.jetpack_cooldown = 0.065
        elif name == "flame":
            if self.flame_cooldown > 0:
                return
            self.flame_cooldown = 0.055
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
