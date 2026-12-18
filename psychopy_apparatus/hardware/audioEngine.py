"""Local audio output, independent of Tk and PsychoPy Builder."""
from __future__ import annotations

import math
import shutil
import subprocess
import threading
import time
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None

try:
    import sounddevice as sd
except (ImportError, OSError):
    sd = None

try:
    import soundfile as sf
except (ImportError, OSError):
    sf = None


class AudioEngine:
    """Real-time tone stream plus file playback using the local audio device."""

    SAMPLE_RATE = 48_000
    AMP_SMOOTH = 0.15

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stream = None
        self._phase = 0.0
        self._target_frequency = 440.0
        self._target_amplitude = 0.0
        self._current_amplitude = 0.0
        self._waveform = "sine"
        self._tone_until: float | None = None
        self._file_until: float | None = None
        self._ffplay_process: subprocess.Popen | None = None

    @property
    def realtime_available(self) -> bool:
        return np is not None and sd is not None

    def output_name(self) -> str:
        try:
            return sd.query_devices(kind="output")["name"] if sd else "Audio unavailable"
        except Exception as exc:
            return f"No output: {exc}"

    def backend_description(self) -> str:
        if self.realtime_available:
            return "sounddevice 48 kHz real-time output"
        return "unavailable: run with the PsychoPy Python environment"

    def _ensure_stream(self) -> None:
        if not self.realtime_available:
            raise RuntimeError(
                "Real-time audio requires numpy and sounddevice. "
                "Run this GUI with the PsychoPy Python environment."
            )
        if self._stream is None:
            self._stream = sd.OutputStream(
                samplerate=self.SAMPLE_RATE,
                channels=1,
                dtype="float32",
                callback=self._audio_callback,
            )
        if not self._stream.active:
            self._stream.start()

    def _audio_callback(self, outdata, frames, _time_info, _status) -> None:
        with self._lock:
            frequency = float(self._target_frequency)
            amplitude = float(self._target_amplitude)
            waveform = self._waveform
            if self._tone_until is not None and time.monotonic() >= self._tone_until:
                amplitude = 0.0
                self._target_amplitude = 0.0
                self._tone_until = None

        # Ramp to silence within one buffer when the force leaves the range.
        if amplitude == 0.0:
            gain = np.linspace(self._current_amplitude, 0.0, frames, dtype=np.float32)
            self._current_amplitude = 0.0
        else:
            self._current_amplitude += self.AMP_SMOOTH * (amplitude - self._current_amplitude)
            gain = self._current_amplitude
        phase = self._phase + (
            2.0 * math.pi * frequency * np.arange(frames, dtype=np.float32)
            / self.SAMPLE_RATE
        )
        if waveform == "square":
            signal = np.where(np.sin(phase) >= 0.0, 1.0, -1.0)
        elif waveform == "triangle":
            signal = (2.0 / math.pi) * np.arcsin(np.sin(phase))
        elif waveform == "sawtooth":
            signal = 2.0 * ((phase / (2.0 * math.pi)) % 1.0) - 1.0
        else:
            signal = np.sin(phase)
        self._phase = float(
            (self._phase + 2.0 * math.pi * frequency * frames / self.SAMPLE_RATE)
            % (2.0 * math.pi)
        )
        outdata[:, 0] = (gain * signal).astype(np.float32)

    def start_tone(
        self,
        frequency_hz: float,
        volume: float,
        waveform: str,
        duration_s: float | None,
    ) -> None:
        self.stop_file()
        self._ensure_stream()
        with self._lock:
            self._target_frequency = frequency_hz
            self._target_amplitude = volume
            self._waveform = waveform
            self._tone_until = (
                None if duration_s is None else time.monotonic() + duration_s
            )

    def update_continuous_tone(
        self, frequency_hz: float, volume: float, waveform: str
    ) -> None:
        if self._stream is None or not self._stream.active or self._tone_until is not None:
            self.start_tone(frequency_hz, volume, waveform, duration_s=None)
            return
        with self._lock:
            self._target_frequency = frequency_hz
            self._target_amplitude = volume
            self._waveform = waveform

    def stop_tone(self) -> None:
        with self._lock:
            self._target_amplitude = 0.0
            self._tone_until = None

    def _close_tone_stream(self) -> None:
        self.stop_tone()
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
            self._current_amplitude = 0.0

    def play_file(self, path: str, volume: float) -> str:
        file_path = Path(path).expanduser()
        if not file_path.is_file():
            raise ValueError(f"Audio file does not exist: {file_path}")
        self._close_tone_stream()
        self.stop_file()

        if sd is not None and sf is not None:
            try:
                data, sample_rate = sf.read(str(file_path), dtype="float32", always_2d=True)
                sd.play(data * volume, sample_rate, blocking=False)
                self._file_until = time.monotonic() + len(data) / float(sample_rate)
                return "sounddevice/soundfile"
            except Exception:
                sd.stop()

        ffplay = shutil.which("ffplay")
        if ffplay is None:
            raise RuntimeError(
                "The file could not be decoded by soundfile and ffplay is unavailable."
            )
        self._ffplay_process = subprocess.Popen(
            [
                ffplay,
                "-nodisp",
                "-autoexit",
                "-loglevel",
                "error",
                "-volume",
                str(round(volume * 100)),
                str(file_path),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self._file_until = None
        return "ffplay"

    def stop_file(self) -> None:
        if sd is not None and self._file_until is not None:
            try:
                sd.stop()
            except Exception:
                pass
        if self._ffplay_process is not None:
            if self._ffplay_process.poll() is None:
                self._ffplay_process.terminate()
            self._ffplay_process = None
        self._file_until = None

    def stop_all(self) -> None:
        self.stop_tone()
        self.stop_file()

    def is_active(self) -> bool:
        with self._lock:
            tone_active = self._target_amplitude > 0.0001
            if self._tone_until is not None and time.monotonic() >= self._tone_until:
                tone_active = False
        if self._ffplay_process is not None:
            if self._ffplay_process.poll() is None:
                return True
            self._ffplay_process = None
        file_active = self._file_until is not None and time.monotonic() < self._file_until
        return tone_active or file_active

    def close(self) -> None:
        self.stop_all()
        self._close_tone_stream()
