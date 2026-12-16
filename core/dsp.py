from typing import Optional
import numpy as np
import scipy.signal as sig


class FourBandEQ:
    """
    Standalone Stateful 4-Band Parametric Equalizer.
    Splits audio into Bass (<100Hz), Low (100-800Hz), Mid (800-4kHz), and High (>4kHz)
    with click-free per-chunk gain interpolation.
    """

    def __init__(self, sample_rate: int = 44100):
        self.sample_rate = sample_rate
        nyquist = sample_rate / 2.0

        # 4-Band Crossovers (Type-ignored due to Pylance stub limitations)
        self.b_bass, self.a_bass = sig.butter(2, 100 / nyquist, btype='low', output='ba')  # type: ignore
        self.b_low, self.a_low = sig.butter(2, [100 / nyquist, 800 / nyquist], btype='band', output='ba')  # type: ignore
        self.b_mid, self.a_mid = sig.butter(2, [800 / nyquist, 4000 / nyquist], btype='band', output='ba')  # type: ignore
        self.b_high, self.a_high = sig.butter(2, 4000 / nyquist, btype='high', output='ba')  # type: ignore

        self.zi_state = None
        self.n_channels = 1

    def process(self, audio_chunk: np.ndarray, bass_db: float, low_db: float, mid_db: float, high_db: float) -> np.ndarray:
        if audio_chunk is None or len(audio_chunk) == 0:
            return audio_chunk

        is_2d = audio_chunk.ndim > 1
        n_ch = audio_chunk.shape[1] if is_2d else 1

        # Initialize or resize the state tracker to match exact array dimensionality (1D vs 2D)
        if (
            self.zi_state is None
            or self.n_channels != n_ch
            or getattr(self, "_zi_is_2d", None) != is_2d
        ):
            self.n_channels = n_ch
            self._zi_is_2d = is_2d
            zi_bass = np.zeros_like(sig.lfilter_zi(self.b_bass, self.a_bass), dtype=np.float32)
            zi_low = np.zeros_like(sig.lfilter_zi(self.b_low, self.a_low), dtype=np.float32)
            zi_mid = np.zeros_like(sig.lfilter_zi(self.b_mid, self.a_mid), dtype=np.float32)
            zi_high = np.zeros_like(sig.lfilter_zi(self.b_high, self.a_high), dtype=np.float32)

            self.zi_state = {
                'bass': np.tile(zi_bass, (n_ch, 1)).T if is_2d else zi_bass,
                'low': np.tile(zi_low, (n_ch, 1)).T if is_2d else zi_low,
                'mid': np.tile(zi_mid, (n_ch, 1)).T if is_2d else zi_mid,
                'high': np.tile(zi_high, (n_ch, 1)).T if is_2d else zi_high,
            }

        proc_flat = audio_chunk
        zi = self.zi_state

        # Apply stateful band filters
        bass_sig, zi['bass'] = sig.lfilter(self.b_bass, self.a_bass, proc_flat, axis=0, zi=zi['bass'])
        low_sig, zi['low'] = sig.lfilter(self.b_low, self.a_low, proc_flat, axis=0, zi=zi['low'])
        mid_sig, zi['mid'] = sig.lfilter(self.b_mid, self.a_mid, proc_flat, axis=0, zi=zi['mid'])
        high_sig, zi['high'] = sig.lfilter(self.b_high, self.a_high, proc_flat, axis=0, zi=zi['high'])
        self.zi_state = zi

        # Smooth dB gain transitions across chunk boundaries to prevent live playback clicks/glitches
        target_gains = np.array([
            10.0 ** (bass_db / 20.0),
            10.0 ** (low_db / 20.0),
            10.0 ** (mid_db / 20.0),
            10.0 ** (high_db / 20.0),
        ], dtype=np.float32)

        prev_gains = getattr(self, "_prev_gains", target_gains)
        n_samples = len(proc_flat)
        if n_samples > 1 and not np.allclose(prev_gains, target_gains, atol=1e-4):
            ramp = np.linspace(0.0, 1.0, n_samples, dtype=np.float32)
            if is_2d:
                ramp = ramp.reshape(-1, 1)
            g_bass = prev_gains[0] + (target_gains[0] - prev_gains[0]) * ramp
            g_low  = prev_gains[1] + (target_gains[1] - prev_gains[1]) * ramp
            g_mid  = prev_gains[2] + (target_gains[2] - prev_gains[2]) * ramp
            g_high = prev_gains[3] + (target_gains[3] - prev_gains[3]) * ramp
        else:
            g_bass, g_low, g_mid, g_high = target_gains

        self._prev_gains = target_gains
        processed = (bass_sig * g_bass) + (low_sig * g_low) + (mid_sig * g_mid) + (high_sig * g_high)
        return processed


class DelayEffect:
    """Real-time feedback delay / echo buffer."""

    def __init__(self, sample_rate: int = 44100, max_delay_sec: float = 2.0):
        self.sample_rate = sample_rate
        self.max_samples = int(sample_rate * max_delay_sec)
        self.buffer = np.zeros((self.max_samples, 2), dtype=np.float32)
        self.write_pos = 0


class VolumeFader:
    """
    Stateful volume fader that enforces a rigid DAC warmup period (pure silence)
    before calculating continuous, click-free fade curves across live chunks.
    """

    def __init__(self, sample_rate: int = 44100):
        self.sample_rate = sample_rate
        self.current_sample = 0
        self.total_samples = 0
        self.fade_type = 'in'
        self.is_active = False
        self.warmup_samples = 0

    def trigger_fade(self, duration_sec: float, fade_type: str = 'in'):
        self.total_samples = max(1, int(self.sample_rate * duration_sec))
        self.current_sample = 0
        self.fade_type = fade_type
        self.warmup_samples = int(self.sample_rate * 0.15) if fade_type == 'in' else 0
        self.is_active = True

    def process(self, audio_chunk: np.ndarray) -> np.ndarray:
        if not self.is_active or len(audio_chunk) == 0:
            if self.fade_type == 'out' and self.current_sample >= self.total_samples:
                return audio_chunk * 0.0
            return audio_chunk

        chunk_len = len(audio_chunk)
        curve = np.ones(chunk_len, dtype=np.float32)

        idx = 0
        if self.warmup_samples > 0:
            pad = min(chunk_len, self.warmup_samples)
            curve[:pad] = 0.0
            self.warmup_samples -= pad
            idx = pad

        if idx < chunk_len and self.current_sample < self.total_samples:
            rem = chunk_len - idx
            fade_rem = self.total_samples - self.current_sample
            apply_len = min(rem, fade_rem)

            start_r = self.current_sample / self.total_samples
            end_r = (self.current_sample + apply_len) / self.total_samples

            if self.fade_type == 'in':
                curve[idx:idx + apply_len] = np.linspace(start_r, end_r, apply_len, endpoint=False)
            else:
                curve[idx:idx + apply_len] = np.linspace(1.0 - start_r, 1.0 - end_r, apply_len, endpoint=False)

            self.current_sample += apply_len
            idx += apply_len

        if idx < chunk_len and self.fade_type == 'out':
            curve[idx:] = 0.0

        if self.warmup_samples == 0 and self.current_sample >= self.total_samples:
            self.is_active = False

        if audio_chunk.ndim > 1:
            return audio_chunk * curve.reshape(-1, 1)
        return audio_chunk * curve


class VoiceModulatorDSP:
    """
    Crash-safe, zero-allocation real-time Voice & Sound Modifier DSP:
      - Pitch/Formant shift (-12 st Demonic <-> +12 st Chipmunk)
      - Sub-octave harmonic generator (true chest/demon low-end weight)
      - Resonant formant bandpass / nasal character filter
      - Soft tube/growl saturation
    """

    def __init__(self, sample_rate: int = 44100):
        self.sample_rate = sample_rate
        self.buf_len = 4096
        self._ring_buf = np.zeros((self.buf_len * 2, 2), dtype=np.float32)
        self._phase: float = 0.0
        self._sub_phase: float = 0.0
        self._sub_env: float = 0.0
        self._formant_zi: Optional[np.ndarray] = None
        self._last_formant_hz: float = 0.0

        nyq = sample_rate / 2.0
        self._formant_presets: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        for f_hz in (340, 480, 1400, 2400, 3200):
            low_c = max(60.0, f_hz * 0.55) / nyq
            high_c = min(nyq * 0.92, f_hz * 1.65) / nyq
            b_f, a_f = sig.butter(2, [low_c, high_c], btype="band", output="ba")  # type: ignore
            self._formant_presets[f_hz] = (np.asarray(b_f, dtype=np.float32), np.asarray(a_f, dtype=np.float32))


    def process(
        self,
        audio_chunk: np.ndarray,
        semitones: float = 0.0,
        growl_drive: float = 0.0,
        sub_octave: float = 0.0,
        formant_hz: float = 0.0,
    ) -> np.ndarray:
        if audio_chunk is None or len(audio_chunk) == 0:
            return audio_chunk

        semitones = float(np.clip(semitones, -12.0, 12.0))
        growl_drive = float(np.clip(growl_drive, 0.0, 1.0))
        sub_octave = float(np.clip(sub_octave, 0.0, 1.0))
        formant_hz = float(np.clip(formant_hz, 0.0, 6000.0))

        if abs(semitones) < 0.05 and growl_drive <= 0.01 and sub_octave <= 0.01 and formant_hz <= 10.0:
            return audio_chunk

        try:
            is_2d = audio_chunk.ndim > 1
            n_ch = min(2, audio_chunk.shape[1]) if is_2d else 1
            n_frames = len(audio_chunk)
            total_len = self.buf_len * 2

            x = np.nan_to_num(audio_chunk[:, :n_ch] if is_2d else audio_chunk.reshape(-1, 1), nan=0.0, posinf=0.0, neginf=0.0)

            # 1. Pre-allocated rolling history shift (no heap allocations)
            if n_frames >= total_len:
                self._ring_buf[:, :n_ch] = x[-total_len:]
            else:
                self._ring_buf[:-n_frames, :n_ch] = self._ring_buf[n_frames:, :n_ch]
                self._ring_buf[-n_frames:, :n_ch] = x

            # 2. Dual-tap Hann-windowed pitch shifter
            if abs(semitones) >= 0.05:
                pitch_ratio = 2.0 ** (semitones / 12.0)
                phase_step = (1.0 - pitch_ratio) / float(self.buf_len)
                idx = np.arange(n_frames, dtype=np.float32)

                p1 = (self._phase + idx * phase_step) % 1.0
                p2 = (p1 + 0.5) % 1.0
                self._phase = float((self._phase + n_frames * phase_step) % 1.0)

                w1 = 0.5 * (1.0 - np.cos(2.0 * np.pi * p1))
                w2 = 0.5 * (1.0 - np.cos(2.0 * np.pi * p2))

                base_write = float(total_len - n_frames) + idx
                d1 = np.clip(base_write - (p1 * self.buf_len), 0.0, float(total_len - 1))
                d2 = np.clip(base_write - (p2 * self.buf_len), 0.0, float(total_len - 1))

                out = np.zeros((n_frames, n_ch), dtype=np.float32)
                src_x = np.arange(total_len, dtype=np.float32)
                for ch in range(n_ch):
                    s1 = np.interp(d1, src_x, self._ring_buf[:, ch])
                    s2 = np.interp(d2, src_x, self._ring_buf[:, ch])
                    out[:, ch] = (s1 * w1) + (s2 * w2)
            else:
                out = x.copy()

            # 3. Sub-Octave Harmonic Generator (adds deep chest/demonic fundamental)
            if sub_octave > 0.01:
                mono_env = np.abs(x).mean(axis=1)
                # Smooth envelope follower
                alpha = 0.02
                env_curve = np.empty(n_frames, dtype=np.float32)
                cur_e = self._sub_env
                for i in range(n_frames):
                    cur_e += alpha * (float(mono_env[i]) - cur_e)
                    env_curve[i] = cur_e
                self._sub_env = cur_e

                sub_freq = 62.0 if semitones < 0 else 110.0
                t = (self._sub_phase + np.arange(n_frames, dtype=np.float32) * (sub_freq / float(self.sample_rate))) % 1.0
                self._sub_phase = float((self._sub_phase + n_frames * (sub_freq / float(self.sample_rate))) % 1.0)
                sub_wave = (np.sin(2.0 * np.pi * t) * env_curve * (sub_octave * 1.4)).reshape(-1, 1)
                out += sub_wave

            # 4. Resonant Formant Filter (uses pre-computed coefficients - zero C-thread allocation)
            if formant_hz > 100.0 and self._formant_presets:
                nearest_hz = min(self._formant_presets.keys(), key=lambda k: abs(k - formant_hz))
                b_f, a_f = self._formant_presets[nearest_hz]
                if self._formant_zi is None or self._formant_zi.shape[1] != n_ch or self._last_formant_hz != float(nearest_hz):
                    zi_base = np.zeros_like(sig.lfilter_zi(b_f, a_f), dtype=np.float32)
                    self._formant_zi = np.tile(zi_base, (n_ch, 1)).T
                    self._last_formant_hz = float(nearest_hz)
                formant_sig, self._formant_zi = sig.lfilter(b_f, a_f, out, axis=0, zi=self._formant_zi)
                out = (out * 0.55) + (formant_sig * 0.75)

            # 5. Growl / Tube Saturation
            if growl_drive > 0.01:
                drive = 1.0 + (growl_drive * 4.0)
                out = np.tanh(out * drive) / np.tanh(drive)

            out = np.clip(out, -1.0, 1.0).astype(np.float32)
            return out if is_2d else out.reshape(-1)
        except Exception:
            return audio_chunk