"""Force-driven audio feedback, independent of the UI and input device."""
from __future__ import annotations

import time
from dataclasses import dataclass

WAVEFORMS = ("sine", "square", "triangle", "sawtooth")
CONDITIONS = (
    "Manual only",
    "Value >= threshold A",
    "Value <= threshold A",
    "Inside A..B",
    "Outside A..B",
    "Value changed",
)
BEHAVIORS = ("One-shot on activation", "Continuous while condition is true")


@dataclass(frozen=True)
class TriggerSettings:
    condition: str
    threshold_a: float
    threshold_b: float
    change_epsilon: float
    cooldown_ms: float

    def validate(self) -> None:
        if self.condition not in CONDITIONS:
            raise ValueError(f"Unknown trigger condition: {self.condition}")
        if self.condition in ("Inside A..B", "Outside A..B"):
            if self.threshold_a >= self.threshold_b:
                raise ValueError("Threshold A must be smaller than threshold B.")
        if self.change_epsilon < 0:
            raise ValueError("Change epsilon must be zero or greater.")
        if self.condition == "Value changed" and self.change_epsilon <= 0:
            raise ValueError("Change epsilon must be greater than zero for Value changed.")
        if self.cooldown_ms < 0:
            raise ValueError("Cooldown must be zero or greater.")


@dataclass(frozen=True)
class ToneSettings:
    waveform: str
    frequency_hz: float
    duration_ms: float
    volume: float
    map_frequency: bool
    input_min: float
    input_max: float
    frequency_min: float
    frequency_max: float

    def validate(self) -> None:
        if self.waveform not in WAVEFORMS:
            raise ValueError(f"Unknown waveform: {self.waveform}")
        if self.frequency_hz <= 0:
            raise ValueError("Frequency must be greater than zero.")
        if self.duration_ms <= 0:
            raise ValueError("Tone duration must be greater than zero.")
        if not 0 <= self.volume <= 1:
            raise ValueError("Volume must be between 0 and 1.")
        if self.map_frequency:
            if self.input_min >= self.input_max:
                raise ValueError("Mapping input minimum must be smaller than maximum.")
            if self.frequency_min <= 0 or self.frequency_max <= 0:
                raise ValueError("Mapped frequencies must be greater than zero.")
            if self.frequency_min >= self.frequency_max:
                raise ValueError("Frequency minimum must be smaller than maximum.")

    def frequency_for(self, value: float) -> float:
        if not self.map_frequency:
            return self.frequency_hz
        ratio = (value - self.input_min) / (self.input_max - self.input_min)
        ratio = min(1.0, max(0.0, ratio))
        return self.frequency_min + ratio * (self.frequency_max - self.frequency_min)


@dataclass(frozen=True)
class TriggerSnapshot:
    value: float
    condition_active: bool
    triggered: bool


class TriggerController:
    """Edge detector shared by manual values and future component outputs."""

    def __init__(self, settings: TriggerSettings) -> None:
        settings.validate()
        self.settings = settings
        self.previous_value: float | None = None
        self.previous_condition = False
        self.last_trigger_at: float | None = None

    def reset(self) -> None:
        self.previous_value = None
        self.previous_condition = False
        self.last_trigger_at = None

    def _condition(self, value: float) -> bool:
        condition = self.settings.condition
        if condition == "Manual only":
            return False
        if condition == "Value >= threshold A":
            return value >= self.settings.threshold_a
        if condition == "Value <= threshold A":
            return value <= self.settings.threshold_a
        if condition == "Inside A..B":
            return self.settings.threshold_a <= value <= self.settings.threshold_b
        if condition == "Outside A..B":
            return value < self.settings.threshold_a or value > self.settings.threshold_b
        if condition == "Value changed":
            return (
                self.previous_value is not None
                and abs(value - self.previous_value) >= self.settings.change_epsilon
            )
        return False

    def update(self, value: float, now: float | None = None) -> TriggerSnapshot:
        if now is None:
            now = time.monotonic()
        active = self._condition(value)
        is_change_event = self.settings.condition == "Value changed"
        activated = active if is_change_event else active and not self.previous_condition
        cooldown_ok = (
            self.last_trigger_at is None
            or (now - self.last_trigger_at) * 1000.0 >= self.settings.cooldown_ms
        )
        triggered = activated and cooldown_ok
        if triggered:
            self.last_trigger_at = now
        self.previous_value = value
        self.previous_condition = False if is_change_event else active
        return TriggerSnapshot(value, active, triggered)


@dataclass(frozen=True)
class SpeakerSettings:
    trigger: TriggerSettings
    tone: ToneSettings
    behavior: str = BEHAVIORS[1]
    output: str = "tone"
    path: str = ""

    def validate(self):
        self.trigger.validate()
        self.tone.validate()
        if self.output not in ("file", "tone") or self.behavior not in BEHAVIORS:
            raise ValueError("Invalid speaker mode.")
        if self.behavior == BEHAVIORS[1]:
            if self.output == "file" or self.trigger.condition == "Value changed":
                raise ValueError("Files and change events require one-shot playback.")


@dataclass(frozen=True)
class SpeakerSnapshot:
    value: float
    condition_active: bool
    playing: bool
    frequency: float
    volume: float
    transition: str | None


class SpeakerController:
    """One controller owns one output. Inject an engine for offline tests."""

    def __init__(self, settings: SpeakerSettings, engine=None):
        settings.validate()
        if engine is None:
            from .audioEngine import AudioEngine
            engine = AudioEngine()
        self.engine = engine
        self.settings = settings
        self.trigger = TriggerController(settings.trigger)
        self.continuous = False
        self.enabled = True
        self.playing = False

    def configure(self, settings: SpeakerSettings):
        settings.validate()
        old = self.settings
        if (settings.output, settings.behavior) != (old.output, old.behavior):
            self.mute()
        if settings.trigger != old.trigger:
            self.trigger = TriggerController(settings.trigger)
        self.settings = settings

    def play_once(self, value):
        cfg = self.settings
        tone = cfg.tone
        self.continuous = False
        if cfg.output == "file":
            self.engine.play_file(cfg.path, tone.volume)
        else:
            self.engine.start_tone(tone.frequency_for(value), tone.volume,
                                   tone.waveform, tone.duration_ms / 1000)

    def update(self, value: float, now=None, *, ready=True) -> SpeakerSnapshot:
        cfg = self.settings
        tone = cfg.tone
        frequency = tone.frequency_for(value)
        event = self.trigger.update(value, now) if ready and self.enabled else None
        active = event is not None and event.condition_active
        transition = None
        if cfg.behavior == BEHAVIORS[1] and active:
            self.engine.update_continuous_tone(frequency, tone.volume, tone.waveform)
            self.continuous = True
        elif self.continuous:
            self.engine.stop_tone()
            self.continuous = False
        elif event and event.triggered and cfg.behavior == BEHAVIORS[0]:
            self.play_once(value)
            transition = "PLAY"
        playing = self.engine.is_active()
        if not transition and playing != self.playing:
            transition = "START" if playing else "STOP"
        self.playing = playing
        return SpeakerSnapshot(value, active, playing, frequency, tone.volume, transition)

    def mute(self):
        self.engine.stop_all()
        self.continuous = self.playing = False
        self.trigger.reset()

    def disable(self):
        self.enabled = False
        self.mute()

    def close(self):
        self.engine.close()
