"""
Standalone GUI for validating and controlling electromagnet threshold behavior.

The force input can come from either a manual slider or a real Apparatus server.
Real-hardware mode uses the repository's serial protocol to start force streaming,
read DATA_FORCE packets and send CMD_MAGNET when the controller changes state.
This program does not import PsychoPy.

Run:
python firmware/tests/magnet_gui.py
"""

from __future__ import annotations

import struct
import sys
import time
import tkinter as tk
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

try:
    from serial import Serial
    from serial import SerialException
    from serial.tools import list_ports
except ImportError:  # Simulation mode remains usable without pyserial.
    Serial = None
    SerialException = OSError
    list_ports = None

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from psychopy_apparatus.utils.protocol import (  # noqa: E402
    ADDR_SERVER,
    CMD_FORCE_START,
    CMD_FORCE_STOP,
    DATA_FORCE,
    FLAG_ACK_REQUIRED,
    MSG_ACK,
    MSG_NACK,
    build_message,
    cobs_decode,
    cobs_encode,
    encode_force_start_payload,
    parse_force_data_payload,
    parse_message,
)


CMD_MAGNET = 0x05
MAGNET_CHANNELS = {"right": 0, "left": 1, "both": 2}
FORCE_INPUTS = {"white/right": ("white", 0), "blue/left": ("blue", 1)}


class COBSFrameStream:
    """Split a non-blocking serial byte stream into COBS frames."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        frames: list[bytes] = []
        for byte in data:
            if byte == 0:
                if self._buffer:
                    frames.append(bytes(self._buffer))
                    self._buffer.clear()
            else:
                self._buffer.append(byte)
        return frames


class ApparatusSerialLink:
    """Small transport wrapper using the same protocol as server_control_ui.py."""

    def __init__(self) -> None:
        self.serial = None
        self.decoder = COBSFrameStream()
        self.seq = 1

    @property
    def connected(self) -> bool:
        return self.serial is not None and bool(self.serial.is_open)

    def connect(self, port: str, baudrate: int) -> None:
        if Serial is None:
            raise RuntimeError("pyserial is not installed; install the 'pyserial' package.")
        self.close()
        self.serial = Serial(port, baudrate=baudrate, timeout=0.0)
        # Opening the port can reset the ESP32. Match the other hardware test UIs.
        time.sleep(2.0)
        self.serial.reset_input_buffer()
        self.serial.reset_output_buffer()
        self.decoder = COBSFrameStream()
        self.seq = 1

    def send(self, msg_type: int, payload: bytes) -> int:
        if not self.connected:
            raise RuntimeError("Apparatus is not connected.")
        seq = self.seq
        self.seq += 1
        message = build_message(
            msg_type=msg_type,
            seq=seq,
            payload=payload,
            dst=ADDR_SERVER,
            flags=FLAG_ACK_REQUIRED,
        )
        self.serial.write(cobs_encode(message))
        return seq

    def read_messages(self) -> list[tuple[dict, bytes]]:
        if not self.connected:
            return []
        waiting = self.serial.in_waiting or 1
        data = self.serial.read(waiting)
        messages: list[tuple[dict, bytes]] = []
        for frame in self.decoder.feed(data):
            try:
                decoded = cobs_decode(frame)
                parsed = parse_message(decoded)
            except ValueError:
                continue
            if parsed is not None:
                messages.append(parsed)
        return messages

    def flush(self) -> None:
        if self.connected:
            self.serial.flush()

    def close(self) -> None:
        if self.serial is not None:
            try:
                self.serial.close()
            except Exception:
                pass
        self.serial = None
        self.decoder = COBSFrameStream()


@dataclass(frozen=True)
class MagnetSettings:
    use_lower: bool
    lower_threshold: float
    lower_tolerance: float
    use_upper: bool
    upper_threshold: float
    upper_tolerance: float
    tolerance_ms: float

    def validate(self) -> None:
        if not self.use_lower and not self.use_upper:
            raise ValueError("Enable at least one force boundary.")
        if self.use_lower and self.lower_tolerance < 0:
            raise ValueError("Lower tolerance must be zero or greater.")
        if self.use_upper and self.upper_tolerance < 0:
            raise ValueError("Upper tolerance must be zero or greater.")
        if self.tolerance_ms < 0:
            raise ValueError("tolerance duration must be zero or greater.")
        if (
            self.use_lower
            and self.use_upper
            and self.lower_threshold >= self.upper_threshold
        ):
            raise ValueError("Lower threshold must be smaller than upper threshold.")


@dataclass(frozen=True)
class MagnetSnapshot:
    force: float
    within_range: bool
    magnet_on: bool
    pending_target: bool | None
    pending_remaining_ms: float
    transition: str | None


@dataclass(frozen=True)
class ViewSettings:
    slider_min: float
    slider_max: float
    slider_step: float
    plot_window_s: float

    def validate(self) -> None:
        if self.slider_min >= self.slider_max:
            raise ValueError("Slider minimum must be smaller than slider maximum.")
        if self.slider_step <= 0:
            raise ValueError("Slider step must be greater than zero.")
        if self.plot_window_s <= 0:
            raise ValueError("Plot window must be greater than zero.")


class MagnettoleranceController:
    """Stateful range evaluator with Newton and time tolerance."""

    def __init__(self, settings: MagnetSettings) -> None:
        settings.validate()
        self.settings = settings
        self.magnet_on = False
        self.pending_target: bool | None = None
        self.pending_since: float | None = None

    def reset(self) -> None:
        self.magnet_on = False
        self.pending_target = None
        self.pending_since = None

    def _within_base_range(self, force: float) -> bool:
        if self.settings.use_lower and force < self.settings.lower_threshold:
            return False
        if self.settings.use_upper and force > self.settings.upper_threshold:
            return False
        return True

    def _within_hold_range(self, force: float) -> bool:
        if self.settings.use_lower:
            lower_limit = (
                self.settings.lower_threshold - self.settings.lower_tolerance
            )
            if force < lower_limit:
                return False
        if self.settings.use_upper:
            upper_limit = (
                self.settings.upper_threshold + self.settings.upper_tolerance
            )
            if force > upper_limit:
                return False
        return True

    def update(self, force: float, now: float | None = None) -> MagnetSnapshot:
        if now is None:
            now = time.monotonic()

        within_range = self._within_base_range(force)
        desired_state = (
            self._within_hold_range(force) if self.magnet_on else within_range
        )
        transition = None

        if desired_state == self.magnet_on:
            self.pending_target = None
            self.pending_since = None
        elif self.pending_target != desired_state:
            self.pending_target = desired_state
            self.pending_since = now

        if self.pending_target is not None and self.pending_since is not None:
            elapsed_ms = max(0.0, (now - self.pending_since) * 1000.0)
            if elapsed_ms >= self.settings.tolerance_ms - 1e-9:
                old_state = self.magnet_on
                self.magnet_on = self.pending_target
                self.pending_target = None
                self.pending_since = None
                transition = (
                    f"{'ON' if old_state else 'OFF'} -> "
                    f"{'ON' if self.magnet_on else 'OFF'}"
                )

        remaining_ms = 0.0
        if self.pending_target is not None and self.pending_since is not None:
            elapsed_ms = max(0.0, (now - self.pending_since) * 1000.0)
            remaining_ms = max(0.0, self.settings.tolerance_ms - elapsed_ms)

        return MagnetSnapshot(
            force=force,
            within_range=within_range,
            magnet_on=self.magnet_on,
            pending_target=self.pending_target,
            pending_remaining_ms=remaining_ms,
            transition=transition,
        )


class MagnettoleranceGUI:
    POLL_INTERVAL_MS = 50

    # Plot colors
    COLOR_FORCE = "#1d4ed8"
    COLOR_THRESHOLD = "#d62828"
    COLOR_HOLD = "#f77f00"
    COLOR_ON_BG = "#dcf5e3"
    COLOR_ON = "#38b000"
    COLOR_OFF = "#e76f51"
    COLOR_GRID = "#e5e5e5"
    COLOR_AXIS = "#555555"

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Apparatus Magnet Threshold Test")
        self.root.geometry("1100x1050")

        self.input_mode_var = tk.StringVar(value="simulation")
        self.port_var = tk.StringVar(value="")
        self.baudrate_var = tk.StringVar(value="115200")
        self.force_rate_var = tk.StringVar(value="100")
        self.force_input_var = tk.StringVar(value="white/right")
        self.magnet_channel_var = tk.StringVar(value="right")
        self.connection_var = tk.StringVar(value="Simulation mode")
        self.hardware_force_var = tk.StringVar(value="--")

        self.variable_name_var = tk.StringVar(value="force")
        self.force_var = tk.StringVar(value="0")
        self.use_lower_var = tk.BooleanVar(value=True)
        self.lower_threshold_var = tk.StringVar(value="20")
        self.lower_tolerance_var = tk.StringVar(value="2")
        self.use_upper_var = tk.BooleanVar(value=True)
        self.upper_threshold_var = tk.StringVar(value="30")
        self.upper_tolerance_var = tk.StringVar(value="2")
        self.tolerance_ms_var = tk.StringVar(value="1000")

        self.slider_min_var = tk.StringVar(value="0")
        self.slider_max_var = tk.StringVar(value="50")
        self.slider_step_var = tk.StringVar(value="0.1")
        self.plot_window_var = tk.StringVar(value="10")
        self.slider_var = tk.DoubleVar(value=0.0)

        self.within_range_var = tk.StringVar(value="FALSE")
        self.magnet_state_var = tk.StringVar(value="OFF")
        self.pending_var = tk.StringVar(value="None")
        self.hold_range_var = tk.StringVar(value="--")

        self.controller: MagnettoleranceController | None = None
        self.hardware = ApparatusSerialLink()
        self.pending_commands: dict[int, str] = {}
        self.last_hardware_sample_at: float | None = None
        self.hardware_failsafe_sent = False
        self.view = ViewSettings(0.0, 50.0, 0.1, 10.0)
        self.current_force = 0.0
        self.poll_job: str | None = None
        self._suppress_slider = False
        # (timestamp, force, magnet_on, within_range)
        self.history: deque[tuple[float, float, bool, bool]] = deque()

        self._build_ui()
        self._refresh_ports()
        self._update_input_mode_ui()
        self._apply_inputs(reset_if_changed=True)
        self._schedule_poll()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        source = ttk.LabelFrame(main, text="Force input & apparatus connection", padding=10)
        source.pack(fill="x")

        ttk.Radiobutton(
            source, text="Slider simulation", value="simulation",
            variable=self.input_mode_var, command=self._on_mode_change,
        ).grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(
            source, text="Real apparatus", value="hardware",
            variable=self.input_mode_var, command=self._on_mode_change,
        ).grid(row=0, column=1, sticky="w", padx=(14, 24))

        ttk.Label(source, text="Port").grid(row=0, column=2, sticky="e")
        self.port_box = ttk.Combobox(source, textvariable=self.port_var, width=18)
        self.port_box.grid(row=0, column=3, sticky="ew", padx=(6, 4))
        self.refresh_ports_button = ttk.Button(source, text="Refresh", command=self._refresh_ports)
        self.refresh_ports_button.grid(row=0, column=4, padx=(0, 12))
        ttk.Label(source, text="Baud").grid(row=0, column=5, sticky="e")
        self.baudrate_entry = ttk.Entry(source, textvariable=self.baudrate_var, width=9)
        self.baudrate_entry.grid(row=0, column=6, sticky="w", padx=(6, 12))

        ttk.Label(source, text="Force input").grid(row=1, column=0, sticky="e", pady=(8, 0))
        self.force_input_box = ttk.Combobox(
            source, textvariable=self.force_input_var, state="readonly", width=13,
            values=tuple(FORCE_INPUTS),
        )
        self.force_input_box.grid(row=1, column=1, sticky="w", padx=(6, 24), pady=(8, 0))
        ttk.Label(source, text="Rate (Hz)").grid(row=1, column=2, sticky="e", pady=(8, 0))
        self.force_rate_entry = ttk.Entry(source, textvariable=self.force_rate_var, width=9)
        self.force_rate_entry.grid(row=1, column=3, sticky="w", padx=(6, 4), pady=(8, 0))
        ttk.Label(source, text="Magnet channel").grid(row=1, column=4, sticky="e", pady=(8, 0))
        self.magnet_channel_box = ttk.Combobox(
            source, textvariable=self.magnet_channel_var, state="readonly", width=9,
            values=tuple(MAGNET_CHANNELS),
        )
        self.magnet_channel_box.grid(row=1, column=5, sticky="w", padx=(6, 12), pady=(8, 0))
        self.connect_button = ttk.Button(source, text="Connect", command=self._connect_hardware)
        self.connect_button.grid(row=1, column=6, sticky="ew", pady=(8, 0))
        self.disconnect_button = ttk.Button(source, text="Disconnect", command=self._disconnect_hardware)
        self.disconnect_button.grid(row=1, column=7, sticky="ew", padx=(6, 0), pady=(8, 0))

        ttk.Label(source, text="Status:").grid(row=2, column=0, sticky="e", pady=(8, 0))
        ttk.Label(source, textvariable=self.connection_var).grid(
            row=2, column=1, columnspan=5, sticky="w", padx=(6, 12), pady=(8, 0)
        )
        ttk.Label(source, text="Hardware force:").grid(row=2, column=6, sticky="e", pady=(8, 0))
        ttk.Label(source, textvariable=self.hardware_force_var, width=12).grid(
            row=2, column=7, sticky="w", padx=(6, 0), pady=(8, 0)
        )
        ttk.Label(
            source,
            text="Firmware command semantics: magnet ON = output HIGH, OFF = output LOW.",
            foreground="#555555",
        ).grid(row=3, column=0, columnspan=8, sticky="w", pady=(8, 0))
        source.columnconfigure(3, weight=1)

        self.hardware_config_widgets = [
            self.port_box, self.refresh_ports_button, self.baudrate_entry,
            self.force_input_box, self.force_rate_entry, self.magnet_channel_box,
            self.connect_button, self.disconnect_button,
        ]

        top = ttk.Frame(main)
        top.pack(fill="x", pady=(12, 0))

        settings = ttk.LabelFrame(top, text="Manual inputs", padding=10)
        settings.pack(side="left", fill="both", expand=True)

        rows = [
            ("Force variable name", self.variable_name_var, None),
            ("Current force (N)", self.force_var, None),
            ("Lower threshold (N)", self.lower_threshold_var, self.use_lower_var),
            ("Lower tolerance (N)", self.lower_tolerance_var, None),
            ("Upper threshold (N)", self.upper_threshold_var, self.use_upper_var),
            ("Upper tolerance (N)", self.upper_tolerance_var, None),
            ("tolerance duration (ms)", self.tolerance_ms_var, None),
        ]

        self.force_entry: ttk.Entry | None = None
        for row, (label, variable, enabled_variable) in enumerate(rows):
            if enabled_variable is None:
                ttk.Label(settings, text=label).grid(
                    row=row, column=0, sticky="w", padx=(0, 12), pady=3
                )
            else:
                ttk.Checkbutton(
                    settings,
                    text=f"Use {label.lower()}",
                    variable=enabled_variable,
                    command=self._on_apply,
                ).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=3)
            entry = ttk.Entry(settings, textvariable=variable, width=20)
            entry.grid(row=row, column=1, sticky="ew", pady=3)
            entry.bind("<Return>", self._on_apply)
            if variable is self.force_var:
                self.force_entry = entry

        settings.columnconfigure(1, weight=1)

        button_row = ttk.Frame(settings)
        button_row.grid(row=len(rows), column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(
            button_row, text="Apply / update force", command=self._on_apply
        ).pack(side="left")
        ttk.Button(
            button_row, text="Reset magnet state", command=self._on_reset
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            button_row, text="Clear plot", command=self._on_clear_plot
        ).pack(side="left", padx=(8, 0))

        view = ttk.LabelFrame(top, text="Slider & plot", padding=10)
        view.pack(side="left", fill="both", padx=(12, 0))
        view_rows = [
            ("Slider min (N)", self.slider_min_var),
            ("Slider max (N)", self.slider_max_var),
            ("Slider step (N)", self.slider_step_var),
            ("Plot window (s)", self.plot_window_var),
        ]
        for row, (label, variable) in enumerate(view_rows):
            ttk.Label(view, text=label).grid(
                row=row, column=0, sticky="w", padx=(0, 12), pady=3
            )
            entry = ttk.Entry(view, textvariable=variable, width=10)
            entry.grid(row=row, column=1, sticky="ew", pady=3)
            entry.bind("<Return>", self._on_apply)

        # Force slider
        slider_frame = ttk.LabelFrame(main, text="Current force slider", padding=(10, 4))
        slider_frame.pack(fill="x", pady=(12, 0))
        self.force_slider = tk.Scale(
            slider_frame,
            from_=self.view.slider_min,
            to=self.view.slider_max,
            resolution=self.view.slider_step,
            orient="horizontal",
            variable=self.slider_var,
            command=self._on_slider,
            showvalue=True,
            length=600,
        )
        self.force_slider.pack(fill="x", expand=True)

        # Live status
        status = ttk.LabelFrame(main, text="Live result", padding=10)
        status.pack(fill="x", pady=(12, 0))

        ttk.Label(status, text="withinRange").grid(row=0, column=0, sticky="w")
        self.within_range_label = tk.Label(
            status,
            textvariable=self.within_range_var,
            width=12,
            font=("TkDefaultFont", 14, "bold"),
            relief="groove",
        )
        self.within_range_label.grid(row=0, column=1, sticky="w", padx=(12, 24))

        ttk.Label(status, text="Magnet").grid(row=0, column=2, sticky="w")
        self.magnet_state_label = tk.Label(
            status,
            textvariable=self.magnet_state_var,
            width=12,
            font=("TkDefaultFont", 14, "bold"),
            relief="groove",
        )
        self.magnet_state_label.grid(row=0, column=3, sticky="w", padx=(12, 0))

        ttk.Label(status, text="Pending transition").grid(
            row=1, column=0, sticky="w", pady=(10, 0)
        )
        ttk.Label(status, textvariable=self.pending_var).grid(
            row=1, column=1, columnspan=3, sticky="w", padx=(12, 0), pady=(10, 0)
        )

        ttk.Label(status, text="Magnet hold range").grid(
            row=2, column=0, sticky="w", pady=(6, 0)
        )
        ttk.Label(status, textvariable=self.hold_range_var).grid(
            row=2, column=1, columnspan=3, sticky="w", padx=(12, 0), pady=(6, 0)
        )

        # Plot
        plot_frame = ttk.LabelFrame(main, text="Force over time", padding=6)
        plot_frame.pack(fill="both", expand=True, pady=(12, 0))
        self.plot_canvas = tk.Canvas(
            plot_frame, background="white", height=300, highlightthickness=0
        )
        self.plot_canvas.pack(fill="both", expand=True)

        # Log
        log_frame = ttk.LabelFrame(main, text="State transitions", padding=10)
        log_frame.pack(fill="x", pady=(12, 0))
        self.log_widget = ScrolledText(
            log_frame, wrap="word", height=7, font=("Consolas", 10)
        )
        self.log_widget.pack(fill="both", expand=True)
        self.log_widget.configure(state="disabled")

    # ------------------------------------------------------------ settings
    def _read_settings(self) -> MagnetSettings:
        variable_name = self.variable_name_var.get().strip()
        if not variable_name:
            raise ValueError("Force variable name cannot be empty.")

        use_lower = self.use_lower_var.get()
        use_upper = self.use_upper_var.get()
        lower_threshold = (
            float(self.lower_threshold_var.get().strip()) if use_lower else 0.0
        )
        lower_tolerance = (
            float(self.lower_tolerance_var.get().strip()) if use_lower else 0.0
        )
        upper_threshold = (
            float(self.upper_threshold_var.get().strip()) if use_upper else 0.0
        )
        upper_tolerance = (
            float(self.upper_tolerance_var.get().strip()) if use_upper else 0.0
        )

        settings = MagnetSettings(
            use_lower=use_lower,
            lower_threshold=lower_threshold,
            lower_tolerance=lower_tolerance,
            use_upper=use_upper,
            upper_threshold=upper_threshold,
            upper_tolerance=upper_tolerance,
            tolerance_ms=float(self.tolerance_ms_var.get().strip()),
        )
        settings.validate()
        return settings

    def _read_view_settings(self, force: float) -> ViewSettings:
        slider_min = float(self.slider_min_var.get().strip())
        slider_max = float(self.slider_max_var.get().strip())
        # Expand slider range automatically if a typed force falls outside it.
        if force < slider_min:
            slider_min = force
            self.slider_min_var.set(self._format_number(slider_min))
        if force > slider_max:
            slider_max = force
            self.slider_max_var.set(self._format_number(slider_max))
        view = ViewSettings(
            slider_min=slider_min,
            slider_max=slider_max,
            slider_step=float(self.slider_step_var.get().strip()),
            plot_window_s=float(self.plot_window_var.get().strip()),
        )
        view.validate()
        return view

    def _apply_inputs(self, reset_if_changed: bool) -> None:
        settings = self._read_settings()
        force = float(self.force_var.get().strip())
        view = self._read_view_settings(force)

        settings_changed = self.controller is None or self.controller.settings != settings
        if settings_changed:
            self.controller = MagnettoleranceController(settings)
            if reset_if_changed:
                self._log("Configuration applied; magnet state reset to OFF")
            if self.hardware.connected:
                try:
                    self._send_magnet(False, label="configuration change magnet OFF")
                except (SerialException, OSError, PermissionError, RuntimeError) as exc:
                    self._log(f"Configuration safety command failed: {exc}")

        self.view = view
        self._suppress_slider = True
        try:
            self.force_slider.configure(
                from_=view.slider_min,
                to=view.slider_max,
                resolution=view.slider_step,
            )
            self.slider_var.set(force)
        finally:
            self._suppress_slider = False

        self.current_force = force
        self._update_hold_range(settings)
        self._refresh_state()
        self._draw_plot()

    def _update_hold_range(self, settings: MagnetSettings) -> None:
        lower = "-inf"
        upper = "+inf"
        if settings.use_lower:
            lower = self._format_number(
                settings.lower_threshold - settings.lower_tolerance
            )
        if settings.use_upper:
            upper = self._format_number(
                settings.upper_threshold + settings.upper_tolerance
            )
        self.hold_range_var.set(f"{lower} N to {upper} N")

    # ------------------------------------------------------------ hardware
    def _refresh_ports(self) -> None:
        if list_ports is None:
            self.port_box["values"] = ()
            return
        ports = tuple(port.device for port in list_ports.comports())
        self.port_box["values"] = ports
        if ports and not self.port_var.get().strip():
            self.port_var.set(ports[0])

    def _update_input_mode_ui(self) -> None:
        hardware_mode = self.input_mode_var.get() == "hardware"
        connected = self.hardware.connected

        self.force_slider.configure(state="disabled" if hardware_mode else "normal")
        if self.force_entry is not None:
            self.force_entry.configure(state="disabled" if hardware_mode else "normal")

        if not hardware_mode:
            for widget in self.hardware_config_widgets:
                widget.configure(state="disabled")
            self.connection_var.set("Simulation mode")
            return

        self.port_box.configure(state="disabled" if connected else "normal")
        self.refresh_ports_button.configure(state="disabled" if connected else "normal")
        self.baudrate_entry.configure(state="disabled" if connected else "normal")
        self.force_input_box.configure(state="disabled" if connected else "readonly")
        self.force_rate_entry.configure(state="disabled" if connected else "normal")
        self.magnet_channel_box.configure(state="disabled" if connected else "readonly")
        self.connect_button.configure(state="disabled" if connected else "normal")
        self.disconnect_button.configure(state="normal" if connected else "disabled")
        if not connected:
            self.connection_var.set("Disconnected")

    def _on_mode_change(self) -> None:
        if self.input_mode_var.get() != "hardware" and self.hardware.connected:
            self._disconnect_hardware()
        self._update_input_mode_ui()
        mode = "real apparatus" if self.input_mode_var.get() == "hardware" else "slider simulation"
        self._log(f"Input mode changed to {mode}")

    def _connect_hardware(self) -> None:
        port = self.port_var.get().strip()
        if not port:
            messagebox.showerror("Connection", "Select or enter a serial port.", parent=self.root)
            return
        try:
            baudrate = int(self.baudrate_var.get().strip())
            rate_hz = float(self.force_rate_var.get().strip())
            if baudrate <= 0 or rate_hz <= 0:
                raise ValueError("Baud and force rate must be greater than zero.")
            force_device, _device_id = FORCE_INPUTS[self.force_input_var.get()]
        except (ValueError, KeyError) as exc:
            messagebox.showerror("Connection", f"Invalid hardware setting: {exc}", parent=self.root)
            return

        self.connection_var.set(f"Connecting to {port}...")
        self.root.update_idletasks()
        try:
            self.hardware.connect(port, baudrate)
            self.pending_commands.clear()
            self.last_hardware_sample_at = None
            self.hardware_failsafe_sent = False
            if self.controller is not None:
                self.controller.reset()
            self._send_magnet(False, label="initial magnet OFF")
            payload = encode_force_start_payload(rate_hz, force_device)
            self._send_server_command(CMD_FORCE_START, payload, "force stream start")
            self.hardware.flush()
        except (SerialException, OSError, PermissionError, RuntimeError, ValueError) as exc:
            self.hardware.close()
            self._log(f"Connection failed: {exc}")
            self._update_input_mode_ui()
            self.connection_var.set(f"Connection failed: {exc}")
            return

        self.connection_var.set(f"Connected: {port} @ {baudrate}; waiting for force data")
        self.hardware_force_var.set("--")
        self.magnet_state_var.set("OFF")
        self.magnet_state_label.configure(background="#e76f51")
        self.pending_var.set("None")
        self._log(
            f"Connected to {port}; force={self.force_input_var.get()} at {rate_hz:g} Hz; "
            f"magnet={self.magnet_channel_var.get()}"
        )
        self._update_input_mode_ui()

    def _send_server_command(self, msg_type: int, payload: bytes, label: str) -> None:
        seq = self.hardware.send(msg_type, payload)
        self.pending_commands[seq] = label
        self._log(f"TX {label} (seq={seq}, payload={payload.hex()})")

    def _send_magnet(self, state: bool, label: str | None = None) -> None:
        channel_name = self.magnet_channel_var.get()
        channel = MAGNET_CHANNELS[channel_name]
        payload = struct.pack("<BB", channel, 1 if state else 0)
        self._send_server_command(
            CMD_MAGNET,
            payload,
            label or f"magnet {channel_name} {'ON' if state else 'OFF'}",
        )

    def _disconnect_hardware(self) -> None:
        if self.hardware.connected:
            try:
                # Best effort: leave the firmware in its normal de-energized state.
                self._send_server_command(CMD_FORCE_STOP, b"", "force stream stop")
                self._send_magnet(False, label="disconnect magnet OFF")
                self.hardware.flush()
            except Exception as exc:
                self._log(f"Shutdown command failed: {exc}")
            self.hardware.close()
            self._log("Apparatus disconnected")
        self.pending_commands.clear()
        self.last_hardware_sample_at = None
        self.hardware_failsafe_sent = False
        self.hardware_force_var.set("--")
        self.connection_var.set(
            "Disconnected" if self.input_mode_var.get() == "hardware" else "Simulation mode"
        )
        self._update_input_mode_ui()

    def _poll_hardware(self) -> None:
        if self.input_mode_var.get() != "hardware" or not self.hardware.connected:
            return
        try:
            messages = self.hardware.read_messages()
        except (SerialException, OSError, PermissionError, ValueError) as exc:
            self._log(f"Serial link lost: {exc}")
            self.hardware.close()
            self._update_input_mode_ui()
            self.connection_var.set(f"Link lost: {exc}")
            return

        selected_device_id = FORCE_INPUTS[self.force_input_var.get()][1]
        for header, payload in messages:
            msg_type = int(header["msg_type"])
            seq = int(header["seq"])
            if msg_type == DATA_FORCE:
                try:
                    sample = parse_force_data_payload(payload)
                except ValueError as exc:
                    self._log(f"Invalid DATA_FORCE packet: {exc}")
                    continue
                if int(sample["dynamometer"]) != selected_device_id:
                    continue
                force = float(sample["value"])
                self.current_force = force
                self.force_var.set(self._format_number(force))
                self.hardware_force_var.set(f"{force:.2f} N")
                self.last_hardware_sample_at = time.monotonic()
                self.hardware_failsafe_sent = False
                continue

            label = self.pending_commands.pop(seq, "unknown command")
            if msg_type == MSG_ACK:
                self._log(f"RX ACK for {label} (seq={seq})")
            elif msg_type == MSG_NACK:
                code = payload[0] if payload else "?"
                self._log(f"RX NACK for {label} (seq={seq}, code={code})")

        if self.last_hardware_sample_at is None:
            self.connection_var.set("Connected; waiting for force data")
        elif time.monotonic() - self.last_hardware_sample_at > 2.5:
            self.connection_var.set("Connected, but no force data received for 2.5 s")
            if not self.hardware_failsafe_sent:
                try:
                    self._send_magnet(False, label="force timeout magnet OFF")
                    self.hardware_failsafe_sent = True
                    if self.controller is not None:
                        self.controller.reset()
                    self.magnet_state_var.set("OFF")
                    self.magnet_state_label.configure(background="#e76f51")
                    self.pending_var.set("None")
                    self._log("Force timeout: controller reset and magnet OFF requested")
                except (SerialException, OSError, PermissionError, RuntimeError) as exc:
                    self._log(f"Force-timeout safety command failed: {exc}")
        else:
            self.connection_var.set(
                f"Connected; receiving {self.force_input_var.get()} force"
            )

    # --------------------------------------------------------------- state
    def _refresh_state(self) -> None:
        if self.controller is None:
            return
        now = time.monotonic()
        if self.input_mode_var.get() == "hardware":
            if not self.hardware.connected or self.last_hardware_sample_at is None:
                return
            if now - self.last_hardware_sample_at > 2.5:
                return
        snapshot = self.controller.update(self.current_force, now)
        self._record_history(now, snapshot)
        self._render_snapshot(snapshot)
        if snapshot.transition is not None:
            variable_name = self.variable_name_var.get().strip()
            self._log(
                f"{snapshot.transition} | {variable_name}="
                f"{self._format_number(snapshot.force)} N | "
                f"withinRange={snapshot.within_range}"
            )
            if self.input_mode_var.get() == "hardware" and self.hardware.connected:
                try:
                    self._send_magnet(snapshot.magnet_on)
                except (SerialException, OSError, PermissionError, RuntimeError) as exc:
                    self._log(f"Magnet command failed: {exc}")
                    self.hardware.close()
                    self._update_input_mode_ui()
                    self.connection_var.set(f"Link lost: {exc}")

    def _record_history(self, now: float, snapshot: MagnetSnapshot) -> None:
        self.history.append(
            (now, snapshot.force, snapshot.magnet_on, snapshot.within_range)
        )
        cutoff = now - self.view.plot_window_s - 1.0
        # Keep one point before the window so lines start at the left edge.
        while len(self.history) > 2 and self.history[1][0] < cutoff:
            self.history.popleft()

    def _render_snapshot(self, snapshot: MagnetSnapshot) -> None:
        self.within_range_var.set("TRUE" if snapshot.within_range else "FALSE")
        self.within_range_label.configure(
            background="#b7e4c7" if snapshot.within_range else "#f4b6b6"
        )

        self.magnet_state_var.set("ON" if snapshot.magnet_on else "OFF")
        self.magnet_state_label.configure(
            background="#70d68c" if snapshot.magnet_on else "#e76f51"
        )

        if snapshot.pending_target is None:
            self.pending_var.set("None")
        else:
            target = "ON" if snapshot.pending_target else "OFF"
            self.pending_var.set(
                f"{target} in {snapshot.pending_remaining_ms:.0f} ms"
            )

    # ---------------------------------------------------------------- plot
    def _draw_plot(self) -> None:
        c = self.plot_canvas
        c.delete("all")
        width = c.winfo_width()
        height = c.winfo_height()
        if width < 120 or height < 120 or self.controller is None:
            return

        settings = self.controller.settings
        span = self.view.plot_window_s
        now = time.monotonic()
        t_start = now - span

        strip_h = 16
        left, right, top = 56, 14, 12
        x0, x1 = left, width - right
        y0 = top
        strip_bottom = height - 24
        strip_top = strip_bottom - strip_h
        y1 = strip_top - 10

        ymin, ymax = self.view.slider_min, self.view.slider_max

        def tx(t: float) -> float:
            return x0 + (t - t_start) / span * (x1 - x0)

        def fy(f: float) -> float:
            f = min(max(f, ymin), ymax)
            return y1 - (f - ymin) / (ymax - ymin) * (y1 - y0)

        # Magnet-ON background shading and state strip
        points = list(self.history)
        for i, (t, _force, on, _within) in enumerate(points):
            t_next = points[i + 1][0] if i + 1 < len(points) else now
            a, b = max(t, t_start), min(t_next, now)
            if b <= a:
                continue
            xa, xb = tx(a), tx(b)
            if on:
                c.create_rectangle(xa, y0, xb, y1, fill=self.COLOR_ON_BG, width=0)
            c.create_rectangle(
                xa,
                strip_top,
                xb,
                strip_bottom,
                fill=self.COLOR_ON if on else self.COLOR_OFF,
                width=0,
            )
        c.create_text(
            x0 - 6, (strip_top + strip_bottom) / 2, text="Magnet",
            anchor="e", fill=self.COLOR_AXIS, font=("TkDefaultFont", 8),
        )

        # Grid + y labels
        n_y = 5
        for k in range(n_y + 1):
            val = ymin + (ymax - ymin) * k / n_y
            y = fy(val)
            c.create_line(x0, y, x1, y, fill=self.COLOR_GRID)
            c.create_text(
                x0 - 6, y, text=self._format_number(round(val, 3)),
                anchor="e", fill=self.COLOR_AXIS, font=("TkDefaultFont", 8),
            )
        c.create_text(
            12, (y0 + y1) / 2, text="N", fill=self.COLOR_AXIS,
            font=("TkDefaultFont", 9, "bold"),
        )

        # Grid + x labels (relative seconds, 0 = now)
        step = self._nice_step(span)
        k = 0.0
        while k <= span + 1e-9:
            x = tx(now - k)
            c.create_line(x, y0, x, y1, fill=self.COLOR_GRID)
            c.create_text(
                x, strip_bottom + 4, text=f"-{self._format_number(round(k, 3))} s"
                if k > 0 else "now",
                anchor="n", fill=self.COLOR_AXIS, font=("TkDefaultFont", 8),
            )
            k += step

        # Threshold and hold-limit lines
        def hline(value: float, color: str, dash: tuple[int, ...] | None, label: str) -> None:
            if not (ymin <= value <= ymax):
                return
            y = fy(value)
            c.create_line(x0, y, x1, y, fill=color, width=1.5, dash=dash)
            # Thresholds labelled on the left, hold limits on the right,
            # so close lines don't overlap their labels.
            if dash is None:
                lx, anchor = x0 + 4, "sw"
            else:
                lx, anchor = x1 - 4, "se"
            c.create_text(
                lx, y - 2, text=label, anchor=anchor,
                fill=color, font=("TkDefaultFont", 8),
            )

        if settings.use_lower:
            hline(settings.lower_threshold, self.COLOR_THRESHOLD, None,
                  f"lower {self._format_number(settings.lower_threshold)}")
            if settings.lower_tolerance > 0:
                v = settings.lower_threshold - settings.lower_tolerance
                hline(v, self.COLOR_HOLD, (4, 3), f"lower hold {self._format_number(v)}")
        if settings.use_upper:
            hline(settings.upper_threshold, self.COLOR_THRESHOLD, None,
                  f"upper {self._format_number(settings.upper_threshold)}")
            if settings.upper_tolerance > 0:
                v = settings.upper_threshold + settings.upper_tolerance
                hline(v, self.COLOR_HOLD, (4, 3), f"upper hold {self._format_number(v)}")

        # Force curve (step-wise: the value holds until the next sample)
        coords: list[float] = []
        for i, (t, force, _on, _within) in enumerate(points):
            t_next = points[i + 1][0] if i + 1 < len(points) else now
            a, b = max(t, t_start), min(t_next, now)
            if b < a:
                continue
            y = fy(force)
            coords.extend((tx(a), y, tx(b), y))
        if len(coords) >= 4:
            c.create_line(*coords, fill=self.COLOR_FORCE, width=2)
        if points:
            y_now = fy(self.current_force)
            c.create_oval(x1 - 4, y_now - 4, x1 + 4, y_now + 4,
                          fill=self.COLOR_FORCE, outline="")

        # Plot frame
        c.create_rectangle(x0, y0, x1, y1, outline=self.COLOR_AXIS)

        # Legend
        legend = [
            (self.COLOR_FORCE, None, self.variable_name_var.get().strip() or "force"),
            (self.COLOR_THRESHOLD, None, "threshold"),
            (self.COLOR_HOLD, (4, 3), "hold limit"),
        ]
        lx = x1 - 250
        for color, dash, text in legend:
            c.create_line(lx, y0 + 10, lx + 18, y0 + 10, fill=color, width=2, dash=dash)
            c.create_text(lx + 22, y0 + 10, text=text, anchor="w",
                          fill=self.COLOR_AXIS, font=("TkDefaultFont", 8))
            lx += 85

    @staticmethod
    def _nice_step(span: float) -> float:
        raw = span / 6
        for candidate in (0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600):
            if candidate >= raw:
                return float(candidate)
        return raw

    # ------------------------------------------------------------- events
    def _on_slider(self, value: str) -> None:
        if self._suppress_slider or self.input_mode_var.get() != "simulation":
            return
        force = float(value)
        self.current_force = force
        self.force_var.set(self._format_number(force))
        self._refresh_state()

    def _on_apply(self, event: tk.Event | None = None) -> None:
        del event
        try:
            self._apply_inputs(reset_if_changed=True)
        except ValueError as exc:
            messagebox.showerror("Invalid input", str(exc), parent=self.root)

    def _on_reset(self) -> None:
        if self.controller is None:
            return
        self.controller.reset()
        self._log("Magnet state reset to OFF")
        if self.input_mode_var.get() == "hardware" and self.hardware.connected:
            try:
                self._send_magnet(False, label="manual reset magnet OFF")
            except (SerialException, OSError, PermissionError, RuntimeError) as exc:
                self._log(f"Magnet reset command failed: {exc}")
        self._refresh_state()

    def _on_clear_plot(self) -> None:
        self.history.clear()
        self._refresh_state()
        self._draw_plot()

    def _schedule_poll(self) -> None:
        self.poll_job = self.root.after(self.POLL_INTERVAL_MS, self._poll)

    def _poll(self) -> None:
        self.poll_job = None
        self._poll_hardware()
        self._refresh_state()
        self._draw_plot()
        self._schedule_poll()

    def _log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        self.log_widget.configure(state="normal")
        self.log_widget.insert("end", f"{timestamp}  {message}\n")
        self.log_widget.see("end")
        self.log_widget.configure(state="disabled")

    @staticmethod
    def _format_number(value: float) -> str:
        return f"{value:g}"

    def on_close(self) -> None:
        if self.poll_job is not None:
            self.root.after_cancel(self.poll_job)
            self.poll_job = None
        self._disconnect_hardware()
        self.root.destroy()


def main() -> int:
    root = tk.Tk()
    MagnettoleranceGUI(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
