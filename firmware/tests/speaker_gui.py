"""Standalone Speaker Component simulator.

This program models how a future PsychoPy Speaker Component can consume a value
published by another component. The value is supplied by a slider here, but the
trigger and mapping logic is deliberately independent of the GUI input source.

Features
--------
- one-shot or condition-gated playback
- WAV/MP3/OGG file playback
- sine, square, triangle and sawtooth generation
- threshold/range/change triggers
- continuous value-to-frequency sonification
- scrolling value, condition and audio-state plot

Recommended launch command (contains sounddevice and soundfile):

    /opt/psychopy/PsychoPy-2026.2.5-Python3.10/.venv/bin/python \
        firmware/tests/speaker_gui.py
"""

from __future__ import annotations

import sys
import time
import tkinter as tk
from collections import deque
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from firmware.tests.gui_common import ViewSettings, append_log
from psychopy_apparatus.hardware.audioEngine import AudioEngine
from psychopy_apparatus.hardware.speaker import (
    BEHAVIORS, CONDITIONS, WAVEFORMS, SpeakerController, SpeakerSettings,
    ToneSettings, TriggerSettings,
)


class SpeakerSettingsPanel:
    POLL_MS = 40
    COLOR_VALUE = "#1d4ed8"
    COLOR_THRESHOLD = "#d62828"
    COLOR_ACTIVE = "#38b000"
    COLOR_INACTIVE = "#e76f51"
    COLOR_AUDIO_BG = "#dcf5e3"
    COLOR_GRID = "#e5e5e5"
    COLOR_AXIS = "#555555"

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        if isinstance(root, tk.Tk):
            self.root.title("Speaker Component Simulator")
            self.root.geometry("1160x1000")

        self.variable_name_var = tk.StringVar(value="force")
        self.value_var = tk.StringVar(value="0")
        self.slider_var = tk.DoubleVar(value=0.0)
        self.slider_min_var = tk.StringVar(value="0")
        self.slider_max_var = tk.StringVar(value="50")
        self.slider_step_var = tk.StringVar(value="0.1")
        self.plot_window_var = tk.StringVar(value="10")

        self.condition_var = tk.StringVar(value="Value >= threshold A")
        self.threshold_a_var = tk.StringVar(value="20")
        self.threshold_b_var = tk.StringVar(value="40")
        self.change_epsilon_var = tk.StringVar(value="0.5")
        self.cooldown_var = tk.StringVar(value="250")
        self.behavior_var = tk.StringVar(value="Continuous while condition is true")

        self.output_mode_var = tk.StringVar(value="tone")
        self.waveform_var = tk.StringVar(value="sine")
        self.frequency_var = tk.StringVar(value="440")
        self.duration_var = tk.StringVar(value="300")
        self.volume_var = tk.StringVar(value="0.3")
        self.map_frequency_var = tk.BooleanVar(value=False)
        self.map_input_min_var = tk.StringVar(value="0")
        self.map_input_max_var = tk.StringVar(value="50")
        self.map_frequency_min_var = tk.StringVar(value="220")
        self.map_frequency_max_var = tk.StringVar(value="880")
        self.file_path_var = tk.StringVar(value="")

        self.condition_status_var = tk.StringVar(value="FALSE")
        self.audio_status_var = tk.StringVar(value="OFF")
        self.current_frequency_var = tk.StringVar(value="--")
        self.backend_var = tk.StringVar(value="")

        self.engine = AudioEngine()
        self.controller = None
        self.view = ViewSettings(0, 50, 0.1, 10)
        self.current_value = 0.0
        self.poll_job: str | None = None
        self._suppress_slider = False
        # timestamp, value, condition active, audio active, frequency
        self.history: deque[tuple[float, float, bool, bool, float]] = deque()

        self._build_ui()
        self.backend_var.set(self.engine.backend_description())
        self._apply_settings(show_error=False)
        self._schedule_poll()
        if isinstance(root, tk.Tk):
            self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---------------------------------------------------------------- UI
    def _build_audio_settings(self, top):
        trigger_frame = ttk.LabelFrame(top, text="Trigger", padding=10)
        trigger_frame.grid(row=0, column=1, sticky="nsew", padx=8)
        ttk.Label(trigger_frame, text="Condition").grid(row=0, column=0, sticky="w", pady=2)
        self.condition_box = ttk.Combobox(
            trigger_frame, textvariable=self.condition_var, values=CONDITIONS,
            state="readonly", width=30,
        )
        self.condition_box.grid(row=0, column=1, sticky="ew", padx=(10, 0), pady=2)
        self.condition_box.bind("<<ComboboxSelected>>", self._on_condition_changed)
        trigger_rows = (
            ("Threshold A", self.threshold_a_var),
            ("Threshold B", self.threshold_b_var),
            ("Change epsilon", self.change_epsilon_var),
            ("Cooldown (ms)", self.cooldown_var),
        )
        for row, (label, variable) in enumerate(trigger_rows, start=1):
            ttk.Label(trigger_frame, text=label).grid(row=row, column=0, sticky="w", pady=2)
            entry = ttk.Entry(trigger_frame, textvariable=variable, width=14)
            entry.grid(row=row, column=1, sticky="ew", padx=(10, 0), pady=2)
            entry.bind("<Return>", self._on_apply)
        ttk.Label(trigger_frame, text="Playback behavior").grid(row=5, column=0, sticky="w", pady=2)
        self.behavior_box = ttk.Combobox(
            trigger_frame, textvariable=self.behavior_var, values=BEHAVIORS,
            state="readonly", width=30,
        )
        self.behavior_box.grid(row=5, column=1, sticky="ew", padx=(10, 0), pady=2)

        output_frame = ttk.LabelFrame(top, text="Audio output", padding=10)
        output_frame.grid(row=0, column=2, sticky="nsew", padx=(8, 0))
        ttk.Radiobutton(
            output_frame, text="Generated tone", value="tone",
            variable=self.output_mode_var, command=self._update_output_ui,
        ).grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(
            output_frame, text="Audio file", value="file",
            variable=self.output_mode_var, command=self._update_output_ui,
        ).grid(row=0, column=1, sticky="w", padx=(10, 0))

        ttk.Label(output_frame, text="Waveform").grid(row=1, column=0, sticky="w", pady=2)
        self.waveform_box = ttk.Combobox(
            output_frame, textvariable=self.waveform_var, values=WAVEFORMS,
            state="readonly", width=12,
        )
        self.waveform_box.grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=2)
        output_rows = (
            ("Frequency (Hz)", self.frequency_var),
            ("Duration (ms)", self.duration_var),
            ("Volume (0..1)", self.volume_var),
        )
        self.tone_entries: list[ttk.Entry] = []
        self.volume_entry: ttk.Entry | None = None
        for row, (label, variable) in enumerate(output_rows, start=2):
            ttk.Label(output_frame, text=label).grid(row=row, column=0, sticky="w", pady=2)
            entry = ttk.Entry(output_frame, textvariable=variable, width=13)
            entry.grid(row=row, column=1, sticky="ew", padx=(10, 0), pady=2)
            entry.bind("<Return>", self._on_apply)
            self.tone_entries.append(entry)
            if variable is self.volume_var:
                self.volume_entry = entry

        self.map_check = ttk.Checkbutton(
            output_frame, text="Map value to frequency", variable=self.map_frequency_var,
            command=self._update_output_ui,
        )
        self.map_check.grid(row=5, column=0, columnspan=2, sticky="w", pady=(4, 2))
        map_rows = (
            ("Input min / max", self.map_input_min_var, self.map_input_max_var),
            ("Freq min / max", self.map_frequency_min_var, self.map_frequency_max_var),
        )
        self.map_entries: list[ttk.Entry] = []
        for row, (label, first, second) in enumerate(map_rows, start=6):
            ttk.Label(output_frame, text=label).grid(row=row, column=0, sticky="w", pady=2)
            pair = ttk.Frame(output_frame)
            pair.grid(row=row, column=1, sticky="ew", padx=(10, 0), pady=2)
            for variable in (first, second):
                entry = ttk.Entry(pair, textvariable=variable, width=7)
                entry.pack(side="left", fill="x", expand=True, padx=(0, 3))
                entry.bind("<Return>", self._on_apply)
                self.map_entries.append(entry)

        ttk.Label(output_frame, text="Audio file").grid(row=8, column=0, sticky="w", pady=(5, 2))
        file_row = ttk.Frame(output_frame)
        file_row.grid(row=8, column=1, sticky="ew", padx=(10, 0), pady=(5, 2))
        self.file_entry = ttk.Entry(file_row, textvariable=self.file_path_var, width=18)
        self.file_entry.pack(side="left", fill="x", expand=True)
        self.browse_button = ttk.Button(file_row, text="...", width=3, command=self._browse_file)
        self.browse_button.pack(side="left", padx=(4, 0))


    # ----------------------------------------------------------- settings
    def _read_settings(self) -> tuple[SpeakerSettings, ViewSettings]:
        trigger = TriggerSettings(
            condition=self.condition_var.get(),
            threshold_a=float(self.threshold_a_var.get()),
            threshold_b=float(self.threshold_b_var.get()),
            change_epsilon=float(self.change_epsilon_var.get()),
            cooldown_ms=float(self.cooldown_var.get()),
        )
        trigger.validate()
        tone = ToneSettings(
            waveform=self.waveform_var.get(),
            frequency_hz=float(self.frequency_var.get()),
            duration_ms=float(self.duration_var.get()),
            volume=float(self.volume_var.get()),
            map_frequency=self.map_frequency_var.get(),
            input_min=float(self.map_input_min_var.get()),
            input_max=float(self.map_input_max_var.get()),
            frequency_min=float(self.map_frequency_min_var.get()),
            frequency_max=float(self.map_frequency_max_var.get()),
        )
        tone.validate()
        view = ViewSettings(
            slider_min=float(self.slider_min_var.get()),
            slider_max=float(self.slider_max_var.get()),
            slider_step=float(self.slider_step_var.get()),
            plot_window_s=float(self.plot_window_var.get()),
        )
        view.validate()
        settings = SpeakerSettings(trigger, tone, self.behavior_var.get(),
                                   self.output_mode_var.get(), self.file_path_var.get().strip())
        settings.validate()
        return settings, view

    def _apply_settings(self, show_error: bool = True) -> bool:
        try:
            settings, view = self._read_settings()
            value = float(self.value_var.get())
        except ValueError as exc:
            if show_error:
                messagebox.showerror("Invalid setting", str(exc), parent=self.root)
            return False

        if self.controller is None:
            self.controller = SpeakerController(settings, self.engine)
        else:
            self.controller.configure(settings)
        self.view = view
        self.current_value = value
        self._sync_view(view, value)
        self._log("Settings applied")
        return True

    def _sync_view(self, view, value):
        self.value_var.set(str(value))

    def _update_output_ui(self) -> None:
        tone_mode = self.output_mode_var.get() == "tone"
        tone_state = "normal" if tone_mode else "disabled"
        self.waveform_box.configure(state="readonly" if tone_mode else "disabled")
        for entry in self.tone_entries:
            entry.configure(state=tone_state)
        if self.volume_entry is not None:
            self.volume_entry.configure(state="normal")
        self.map_check.configure(state=tone_state)
        map_state = "normal" if tone_mode and self.map_frequency_var.get() else "disabled"
        for entry in self.map_entries:
            entry.configure(state=map_state)
        self.file_entry.configure(state="disabled" if tone_mode else "normal")
        self.browse_button.configure(state="disabled" if tone_mode else "normal")
        if not tone_mode and self.behavior_var.get() == "Continuous while condition is true":
            self.behavior_var.set("One-shot on activation")

    # ------------------------------------------------------------- audio
    def _play_now(self):
        if self._apply_settings():
            try:
                self.controller.play_once(self.current_value)
            except Exception as exc:
                messagebox.showerror("Playback failed", str(exc), parent=self.root)

    def _stop_audio(self):
        self.controller.mute()
        self._log("STOP audio")

    # -------------------------------------------------------------- poll
    def _poll(self) -> None:
        self.poll_job = None
        now = time.monotonic()
        ready = self._input_ready(now)
        try:
            snapshot = self.controller.update(self.current_value, now, ready=ready)
        except Exception as exc:
            self._playback_failed()
            self._log(f"Playback failed: {exc}")
            self._schedule_poll()
            return
        if snapshot.transition:
            self._log(f"{snapshot.transition} audio")
        self._render_status(snapshot.condition_active, snapshot.playing, snapshot.frequency)
        self.history.append((now, snapshot.value, snapshot.condition_active,
                             snapshot.playing, snapshot.frequency))
        while self.history and self.history[0][0] < now - self.view.plot_window_s - 1:
            self.history.popleft()
        self._draw_plot()
        self._schedule_poll()

    def _input_ready(self, now: float) -> bool:
        return True

    def _playback_failed(self):
        self.controller.disable()
        self._render_status(False, False, 0)

    def _render_status(self, condition_active: bool, audio_active: bool, frequency: float) -> None:
        self.condition_status_var.set("TRUE" if condition_active else "FALSE")
        self.condition_label.configure(
            background="#b7e4c7" if condition_active else "#f4b6b6"
        )
        self.audio_status_var.set("PLAYING" if audio_active else "OFF")
        self.audio_label.configure(
            background="#70d68c" if audio_active else self.COLOR_INACTIVE
        )
        if self.output_mode_var.get() == "tone":
            self.current_frequency_var.set(f"{frequency:.1f} Hz")
        else:
            self.current_frequency_var.set("file")

    def _schedule_poll(self) -> None:
        self.poll_job = self.root.after(self.POLL_MS, self._poll)

    # -------------------------------------------------------------- plot
    def _on_apply(self, event=None) -> None:
        del event
        self._apply_settings(show_error=True)

    def _on_condition_changed(self, _event=None) -> None:
        if self.condition_var.get() == "Value changed":
            self.behavior_var.set("One-shot on activation")

    def _browse_file(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Select audio file",
            filetypes=(
                ("Audio", "*.wav *.mp3 *.ogg *.flac"),
                ("All files", "*.*"),
            ),
        )
        if path:
            self.file_path_var.set(path)

    def _reset_trigger(self) -> None:
        self.controller.trigger.reset()
        self._log("Trigger state reset")

    def _clear_plot(self) -> None:
        self.history.clear()
        self._draw_plot()

    def _log(self, message: str) -> None:
        append_log(self.log_widget, message)

    def on_close(self) -> None:
        if self.poll_job is not None:
            self.root.after_cancel(self.poll_job)
            self.poll_job = None
        self.controller.close()


class SpeakerSimulatorGUI(SpeakerSettingsPanel):
    def _on_apply(self, event=None):
        if self._apply_settings():
            self.controller.enabled = True

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        top = ttk.Frame(main)
        top.pack(fill="x")

        input_frame = ttk.LabelFrame(top, text="Input variable", padding=10)
        input_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        input_rows = (
            ("Variable name", self.variable_name_var),
            ("Current value", self.value_var),
            ("Slider minimum", self.slider_min_var),
            ("Slider maximum", self.slider_max_var),
            ("Slider step", self.slider_step_var),
            ("Plot window (s)", self.plot_window_var),
        )
        for row, (label, variable) in enumerate(input_rows):
            ttk.Label(input_frame, text=label).grid(row=row, column=0, sticky="w", pady=2)
            entry = ttk.Entry(input_frame, textvariable=variable, width=14)
            entry.grid(row=row, column=1, sticky="ew", padx=(10, 0), pady=2)
            entry.bind("<Return>", self._on_apply)

        self._build_audio_settings(top)
        top.columnconfigure(0, weight=1)
        top.columnconfigure(1, weight=1)
        top.columnconfigure(2, weight=1)

        slider_frame = ttk.LabelFrame(main, text="Simulated component output", padding=(10, 4))
        slider_frame.pack(fill="x", pady=(12, 0))
        self.value_slider = tk.Scale(
            slider_frame, from_=0, to=50, resolution=0.1, orient="horizontal",
            variable=self.slider_var, command=self._on_slider, showvalue=True,
        )
        self.value_slider.pack(fill="x", expand=True)

        controls = ttk.Frame(main)
        controls.pack(fill="x", pady=(10, 0))
        ttk.Button(controls, text="Apply settings", command=self._on_apply).pack(side="left")
        ttk.Button(controls, text="Play now", command=self._play_now).pack(side="left", padx=(8, 0))
        ttk.Button(controls, text="Stop audio", command=self._stop_audio).pack(side="left", padx=(8, 0))
        ttk.Button(controls, text="Reset trigger", command=self._reset_trigger).pack(side="left", padx=(8, 0))
        ttk.Button(controls, text="Clear plot", command=self._clear_plot).pack(side="left", padx=(8, 0))
        ttk.Label(controls, text="Backend:").pack(side="left", padx=(24, 4))
        ttk.Label(controls, textvariable=self.backend_var).pack(side="left")

        status = ttk.LabelFrame(main, text="Live result", padding=10)
        status.pack(fill="x", pady=(10, 0))
        ttk.Label(status, text="Condition").grid(row=0, column=0, sticky="w")
        self.condition_label = tk.Label(
            status, textvariable=self.condition_status_var, width=12,
            font=("TkDefaultFont", 13, "bold"), relief="groove",
        )
        self.condition_label.grid(row=0, column=1, padx=(8, 24))
        ttk.Label(status, text="Audio").grid(row=0, column=2, sticky="w")
        self.audio_label = tk.Label(
            status, textvariable=self.audio_status_var, width=12,
            font=("TkDefaultFont", 13, "bold"), relief="groove",
        )
        self.audio_label.grid(row=0, column=3, padx=(8, 24))
        ttk.Label(status, text="Current frequency").grid(row=0, column=4, sticky="w")
        ttk.Label(status, textvariable=self.current_frequency_var).grid(
            row=0, column=5, padx=(8, 0), sticky="w"
        )

        plot_frame = ttk.LabelFrame(main, text="Variable and audio over time", padding=6)
        plot_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.plot_canvas = tk.Canvas(
            plot_frame, background="white", height=300, highlightthickness=0
        )
        self.plot_canvas.pack(fill="both", expand=True)

        log_frame = ttk.LabelFrame(main, text="Trigger and playback log", padding=8)
        log_frame.pack(fill="x", pady=(10, 0))
        self.log_widget = ScrolledText(log_frame, height=6, wrap="word", font=("Consolas", 9))
        self.log_widget.pack(fill="both", expand=True)
        self.log_widget.configure(state="disabled")
        self._update_output_ui()

    def _sync_view(self, view, value):
        self._suppress_slider = True
        try:
            self.value_slider.configure(
                from_=view.slider_min, to=view.slider_max, resolution=view.slider_step
            )
            self.slider_var.set(value)
        finally:
            self._suppress_slider = False

    def _draw_plot(self) -> None:
        canvas = self.plot_canvas
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 120 or height < 120:
            return
        now = time.monotonic()
        span = self.view.plot_window_s
        start = now - span
        x0, x1, y0 = 58, width - 14, 12
        strip_bottom = height - 24
        strip_top = strip_bottom - 16
        y1 = strip_top - 10
        ymin, ymax = self.view.slider_min, self.view.slider_max

        def tx(timestamp: float) -> float:
            return x0 + (timestamp - start) / span * (x1 - x0)

        def fy(value: float) -> float:
            value = min(ymax, max(ymin, value))
            return y1 - (value - ymin) / (ymax - ymin) * (y1 - y0)

        points = list(self.history)
        for index, (timestamp, _value, _condition, audio, _frequency) in enumerate(points):
            next_time = points[index + 1][0] if index + 1 < len(points) else now
            left, right = max(timestamp, start), min(next_time, now)
            if right <= left:
                continue
            xa, xb = tx(left), tx(right)
            if audio:
                canvas.create_rectangle(xa, y0, xb, y1, fill=self.COLOR_AUDIO_BG, width=0)
            canvas.create_rectangle(
                xa, strip_top, xb, strip_bottom,
                fill=self.COLOR_ACTIVE if audio else self.COLOR_INACTIVE, width=0,
            )
        canvas.create_text(
            x0 - 6, (strip_top + strip_bottom) / 2, text="Audio",
            anchor="e", fill=self.COLOR_AXIS, font=("TkDefaultFont", 8),
        )

        for index in range(6):
            value = ymin + (ymax - ymin) * index / 5
            y = fy(value)
            canvas.create_line(x0, y, x1, y, fill=self.COLOR_GRID)
            canvas.create_text(
                x0 - 6, y, text=f"{value:g}", anchor="e",
                fill=self.COLOR_AXIS, font=("TkDefaultFont", 8),
            )

        condition = self.condition_var.get()
        threshold_values: list[tuple[float, str]] = []
        try:
            a, b = float(self.threshold_a_var.get()), float(self.threshold_b_var.get())
            if condition in ("Value >= threshold A", "Value <= threshold A"):
                threshold_values.append((a, "A"))
            elif condition in ("Inside A..B", "Outside A..B"):
                threshold_values.extend(((a, "A"), (b, "B")))
        except ValueError:
            pass
        for value, label in threshold_values:
            if ymin <= value <= ymax:
                y = fy(value)
                canvas.create_line(x0, y, x1, y, fill=self.COLOR_THRESHOLD, width=1.5)
                canvas.create_text(
                    x1 - 4, y - 2, text=f"{label}={value:g}", anchor="se",
                    fill=self.COLOR_THRESHOLD, font=("TkDefaultFont", 8),
                )

        coordinates: list[float] = []
        for index, (timestamp, value, _condition, _audio, _frequency) in enumerate(points):
            next_time = points[index + 1][0] if index + 1 < len(points) else now
            left, right = max(timestamp, start), min(next_time, now)
            if right >= left:
                coordinates.extend((tx(left), fy(value), tx(right), fy(value)))
        if len(coordinates) >= 4:
            canvas.create_line(*coordinates, fill=self.COLOR_VALUE, width=2)
        canvas.create_rectangle(x0, y0, x1, y1, outline=self.COLOR_AXIS)
        canvas.create_text(
            x0 + 5, y0 + 8,
            text=self.variable_name_var.get().strip() or "value",
            anchor="w", fill=self.COLOR_VALUE, font=("TkDefaultFont", 8, "bold"),
        )
        for index in range(6):
            seconds_ago = span * index / 5
            x = tx(now - seconds_ago)
            canvas.create_line(x, y0, x, y1, fill=self.COLOR_GRID)
            canvas.create_text(
                x, strip_bottom + 4,
                text="now" if index == 0 else f"-{seconds_ago:g}s",
                anchor="n", fill=self.COLOR_AXIS, font=("TkDefaultFont", 8),
            )

    # ------------------------------------------------------------ events
    def _on_slider(self, value: str) -> None:
        if self._suppress_slider:
            return
        self.current_value = float(value)
        self.value_var.set(f"{self.current_value:g}")

    def on_close(self):
        super().on_close()
        self.root.destroy()


def main() -> int:
    root = tk.Tk()
    SpeakerSimulatorGUI(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
