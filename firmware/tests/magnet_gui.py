"""
Standalone GUI for validating and controlling electromagnet threshold behavior.

The force input can come from either a manual slider or a real Apparatus server.
Real-hardware mode uses the repository's serial protocol to start force streaming,
read DATA_FORCE packets and send CMD_MAGNET when the controller changes state.
Threshold logic is shared with the PsychoPy Apparatus runtime.

Run:
python firmware/tests/magnet_gui.py
"""

from __future__ import annotations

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
    CMD_MAGNET,
    DATA_FORCE,
    FLAG_ACK_REQUIRED,
    MSG_ACK,
    MSG_NACK,
    build_message,
    cobs_decode,
    cobs_encode,
    encode_force_start_payload,
    encode_magnet_payload,
    parse_force_data_payload,
    parse_message,
)
from psychopy_apparatus.hardware.apparatus import (  # noqa: E402
    MagnetSettings,
    MagnetSnapshot,
    MagnetToleranceController,
)


FORCE_INPUTS = {"white/right": ("white", 0), "blue/left": ("blue", 1)}
FORCE_DEVICE_NAMES = {device_id: name for name, (_device, device_id) in FORCE_INPUTS.items()}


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


class MagnettoleranceGUI:
    POLL_INTERVAL_MS = 50
    DEVICE_TO_MAGNET = {0: "right", 1: "left"}

    # Plot colors
    COLOR_FORCE = "#1d4ed8"
    COLOR_FORCE_BY_DEVICE = {0: "#1d4ed8", 1: "#7c3aed"}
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
        self.root.geometry("1180x850")
        self.root.minsize(860, 620)

        self.input_mode_var = tk.StringVar(value="simulation")
        self.port_var = tk.StringVar(value="")
        self.baudrate_var = tk.StringVar(value="921600")
        self.force_rate_var = tk.StringVar(value="100")
        self.connection_var = tk.StringVar(value="Simulation mode")
        self.hardware_force_vars = {
            device_id: tk.StringVar(value="--") for device_id in FORCE_DEVICE_NAMES
        }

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
        self.slider_vars = {
            device_id: tk.DoubleVar(value=0.0) for device_id in FORCE_DEVICE_NAMES
        }

        self.within_range_vars = {
            device_id: tk.StringVar(value="FALSE") for device_id in FORCE_DEVICE_NAMES
        }
        self.magnet_state_vars = {
            device_id: tk.StringVar(value="OFF") for device_id in FORCE_DEVICE_NAMES
        }
        self.pending_vars = {
            device_id: tk.StringVar(value="None") for device_id in FORCE_DEVICE_NAMES
        }
        self.hold_range_var = tk.StringVar(value="--")

        self.controllers: dict[int, MagnetToleranceController] = {}
        self.hardware = ApparatusSerialLink()
        self.pending_commands: dict[int, str] = {}
        self.hardware_forces: dict[int, float | None] = {
            device_id: None for device_id in FORCE_DEVICE_NAMES
        }
        self.last_hardware_sample_at: dict[int, float | None] = {
            device_id: None for device_id in FORCE_DEVICE_NAMES
        }
        self.hardware_connected_at: float | None = None
        self.hardware_failsafe_sent = {
            device_id: False for device_id in FORCE_DEVICE_NAMES
        }
        self.view = ViewSettings(0.0, 50.0, 0.1, 10.0)
        self.current_forces = {device_id: 0.0 for device_id in FORCE_DEVICE_NAMES}
        self.poll_job: str | None = None
        self._suppress_sliders = False
        # (timestamp, force, magnet_on, within_range)
        self.history: dict[int, deque[tuple[float, float, bool, bool]]] = {
            device_id: deque() for device_id in FORCE_DEVICE_NAMES
        }

        self._build_ui()
        self._refresh_ports()
        self._update_input_mode_ui()
        self._apply_inputs(reset_if_changed=True)
        self._schedule_poll()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        shell = ttk.Frame(self.root)
        shell.pack(fill="both", expand=True)
        page = tk.Canvas(shell, highlightthickness=0)
        scrollbar = ttk.Scrollbar(shell, orient="vertical", command=page.yview)
        page.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        page.pack(side="left", fill="both", expand=True)
        main = ttk.Frame(page, padding=12)
        window_id = page.create_window((0, 0), window=main, anchor="nw")
        main.bind(
            "<Configure>",
            lambda _event: page.configure(scrollregion=page.bbox("all")),
        )
        page.bind(
            "<Configure>",
            lambda event: page.itemconfigure(window_id, width=event.width),
        )
        page.bind_all(
            "<MouseWheel>",
            lambda event: page.yview_scroll(int(-event.delta / 120), "units"),
        )
        self.page_canvas = page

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

        ttk.Label(source, text="Both force inputs stream together").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )
        ttk.Label(source, text="Rate (Hz)").grid(row=1, column=2, sticky="e", pady=(8, 0))
        self.force_rate_entry = ttk.Entry(source, textvariable=self.force_rate_var, width=9)
        self.force_rate_entry.grid(row=1, column=3, sticky="w", padx=(6, 4), pady=(8, 0))
        self.connect_button = ttk.Button(source, text="Connect", command=self._connect_hardware)
        self.connect_button.grid(row=1, column=4, sticky="ew", padx=(12, 0), pady=(8, 0))
        self.disconnect_button = ttk.Button(source, text="Disconnect", command=self._disconnect_hardware)
        self.disconnect_button.grid(row=1, column=5, sticky="ew", padx=(6, 0), pady=(8, 0))

        ttk.Label(source, text="Status:").grid(row=2, column=0, sticky="e", pady=(8, 0))
        ttk.Label(source, textvariable=self.connection_var).grid(
            row=2, column=1, columnspan=5, sticky="w", padx=(6, 12), pady=(8, 0)
        )
        ttk.Label(
            source,
            text="Firmware command semantics: magnet ON = output HIGH, OFF = output LOW.",
            foreground="#555555",
        ).grid(row=3, column=0, columnspan=8, sticky="w", pady=(8, 0))
        source.columnconfigure(3, weight=1)

        self.hardware_config_widgets = [
            self.port_box, self.refresh_ports_button, self.baudrate_entry,
            self.force_rate_entry, self.connect_button, self.disconnect_button,
        ]

        meters = ttk.LabelFrame(main, text="Live dynamometer forces", padding=10)
        meters.pack(fill="x", pady=(12, 0))
        self.force_meters: dict[int, ttk.Progressbar] = {}
        for row, device_id in enumerate(sorted(FORCE_DEVICE_NAMES)):
            name = FORCE_DEVICE_NAMES[device_id]
            ttk.Label(meters, text=name, width=12).grid(row=row, column=0, sticky="w", pady=3)
            meter = ttk.Progressbar(
                meters, orient="horizontal", mode="determinate", maximum=100,
            )
            meter.grid(row=row, column=1, sticky="ew", padx=(8, 10), pady=3)
            ttk.Label(
                meters, textvariable=self.hardware_force_vars[device_id], width=12,
                anchor="e",
            ).grid(row=row, column=2, sticky="e", pady=3)
            self.force_meters[device_id] = meter
        meters.columnconfigure(1, weight=1)

        top = ttk.Frame(main)
        top.pack(fill="x", pady=(12, 0))

        settings = ttk.LabelFrame(top, text="Manual inputs", padding=10)
        settings.pack(side="left", fill="both", expand=True)

        rows = [
            ("Lower threshold (N)", self.lower_threshold_var, self.use_lower_var),
            ("Lower tolerance (N)", self.lower_tolerance_var, None),
            ("Upper threshold (N)", self.upper_threshold_var, self.use_upper_var),
            ("Upper tolerance (N)", self.upper_tolerance_var, None),
            ("tolerance duration (ms)", self.tolerance_ms_var, None),
        ]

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
        slider_frame = ttk.LabelFrame(main, text="Simulation forces", padding=(10, 4))
        slider_frame.pack(fill="x", pady=(12, 0))
        self.force_sliders: dict[int, tk.Scale] = {}
        for row, device_id in enumerate(sorted(FORCE_DEVICE_NAMES)):
            ttk.Label(slider_frame, text=FORCE_DEVICE_NAMES[device_id], width=12).grid(
                row=row, column=0, sticky="w"
            )
            slider = tk.Scale(
                slider_frame, from_=self.view.slider_min, to=self.view.slider_max,
                resolution=self.view.slider_step, orient="horizontal",
                variable=self.slider_vars[device_id],
                command=lambda value, d=device_id: self._on_slider(d, value),
                showvalue=True,
            )
            slider.grid(row=row, column=1, sticky="ew")
            self.force_sliders[device_id] = slider
        slider_frame.columnconfigure(1, weight=1)

        # Live status
        status = ttk.LabelFrame(main, text="Live result", padding=10)
        status.pack(fill="x", pady=(12, 0))

        self.within_range_labels: dict[int, tk.Label] = {}
        self.magnet_state_labels: dict[int, tk.Label] = {}
        for column, device_id in enumerate(sorted(FORCE_DEVICE_NAMES)):
            card = ttk.LabelFrame(status, text=FORCE_DEVICE_NAMES[device_id], padding=8)
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 6, 0))
            ttk.Label(card, text="withinRange").grid(row=0, column=0, sticky="w")
            within_label = tk.Label(
                card, textvariable=self.within_range_vars[device_id], width=10,
                font=("TkDefaultFont", 12, "bold"), relief="groove",
            )
            within_label.grid(row=0, column=1, sticky="w", padx=(8, 18))
            ttk.Label(card, text=f"{self.DEVICE_TO_MAGNET[device_id].title()} magnet").grid(
                row=0, column=2, sticky="w"
            )
            magnet_label = tk.Label(
                card, textvariable=self.magnet_state_vars[device_id], width=10,
                font=("TkDefaultFont", 12, "bold"), relief="groove",
            )
            magnet_label.grid(row=0, column=3, sticky="w", padx=(8, 0))
            ttk.Label(card, text="Pending").grid(row=1, column=0, sticky="w", pady=(8, 0))
            ttk.Label(card, textvariable=self.pending_vars[device_id]).grid(
                row=1, column=1, columnspan=3, sticky="w", padx=(8, 0), pady=(8, 0)
            )
            self.within_range_labels[device_id] = within_label
            self.magnet_state_labels[device_id] = magnet_label
            status.columnconfigure(column, weight=1)
        ttk.Label(status, text="Shared magnet hold range:").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Label(status, textvariable=self.hold_range_var).grid(row=1, column=1, sticky="w", pady=(8, 0))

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

    def _read_view_settings(self, forces: list[float]) -> ViewSettings:
        slider_min = float(self.slider_min_var.get().strip())
        slider_max = float(self.slider_max_var.get().strip())
        # Expand slider range automatically if a typed force falls outside it.
        force_min = min(forces)
        force_max = max(forces)
        if force_min < slider_min:
            slider_min = force_min
            self.slider_min_var.set(self._format_number(slider_min))
        if force_max > slider_max:
            slider_max = force_max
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
        forces = [float(variable.get()) for variable in self.slider_vars.values()]
        view = self._read_view_settings(forces)

        settings_changed = (
            not self.controllers
            or any(controller.settings != settings for controller in self.controllers.values())
        )
        if settings_changed:
            self.controllers = {
                device_id: MagnetToleranceController(settings)
                for device_id in FORCE_DEVICE_NAMES
            }
            if reset_if_changed:
                self._log("Shared configuration applied; both magnet states reset to OFF")
            if self.hardware.connected:
                try:
                    self._send_magnet("both", False, label="configuration change both magnets OFF")
                except (SerialException, OSError, PermissionError, RuntimeError) as exc:
                    self._log(f"Configuration safety command failed: {exc}")

        self.view = view
        for meter in self.force_meters.values():
            meter.configure(maximum=view.slider_max - view.slider_min)
        for device_id, hardware_force in self.hardware_forces.items():
            if hardware_force is not None:
                self._update_force_meter(device_id, hardware_force)
        self._suppress_sliders = True
        try:
            for slider in self.force_sliders.values():
                slider.configure(
                    from_=view.slider_min, to=view.slider_max,
                    resolution=view.slider_step,
                )
        finally:
            self._suppress_sliders = False

        for device_id, force in zip(self.slider_vars, forces):
            if self.input_mode_var.get() == "simulation":
                self.current_forces[device_id] = force
                self.hardware_force_vars[device_id].set(f"{force:.2f} N")
                self._update_force_meter(device_id, force)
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
    def _reset_hardware_samples(self) -> None:
        for device_id in FORCE_DEVICE_NAMES:
            self.hardware_forces[device_id] = None
            self.last_hardware_sample_at[device_id] = None
            self.hardware_force_vars[device_id].set("--")
            if hasattr(self, "force_meters"):
                self.force_meters[device_id]["value"] = 0

    def _update_force_meter(self, device_id: int, force: float) -> None:
        # Progressbar values are relative to the configured plot/slider minimum.
        # The numeric label still shows the real, unclamped force value.
        span = self.view.slider_max - self.view.slider_min
        relative = min(max(force - self.view.slider_min, 0.0), span)
        self.force_meters[device_id].configure(maximum=span, value=relative)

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

        for slider in self.force_sliders.values():
            slider.configure(state="disabled" if hardware_mode else "normal")

        if not hardware_mode:
            for widget in self.hardware_config_widgets:
                widget.configure(state="disabled")
            self.connection_var.set("Simulation mode")
            return

        self.port_box.configure(state="disabled" if connected else "normal")
        self.refresh_ports_button.configure(state="disabled" if connected else "normal")
        self.baudrate_entry.configure(state="disabled" if connected else "normal")
        self.force_rate_entry.configure(state="disabled" if connected else "normal")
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
        if self.input_mode_var.get() == "simulation":
            self._apply_inputs(reset_if_changed=False)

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
        except ValueError as exc:
            messagebox.showerror("Connection", f"Invalid hardware setting: {exc}", parent=self.root)
            return

        self.connection_var.set(f"Connecting to {port}...")
        self.root.update_idletasks()
        try:
            self.hardware.connect(port, baudrate)
            self.hardware_connected_at = time.monotonic()
            self.pending_commands.clear()
            self._reset_hardware_samples()
            self.hardware_failsafe_sent = {
                device_id: False for device_id in FORCE_DEVICE_NAMES
            }
            for controller in self.controllers.values():
                controller.reset()
            self._send_magnet("both", False, label="initial both magnets OFF")
            payload = encode_force_start_payload(rate_hz, "both")
            self._send_server_command(CMD_FORCE_START, payload, "both force streams start")
            self.hardware.flush()
        except (SerialException, OSError, PermissionError, RuntimeError, ValueError) as exc:
            self.hardware.close()
            self.hardware_connected_at = None
            self._log(f"Connection failed: {exc}")
            self._update_input_mode_ui()
            self.connection_var.set(f"Connection failed: {exc}")
            return

        self.connection_var.set(f"Connected: {port} @ {baudrate}; waiting for force data")
        self._reset_hardware_samples()
        for device_id in FORCE_DEVICE_NAMES:
            self.magnet_state_vars[device_id].set("OFF")
            self.magnet_state_labels[device_id].configure(background="#e76f51")
            self.pending_vars[device_id].set("None")
        self._log(
            f"Connected to {port}; force=both at {rate_hz:g} Hz; "
            "white/right -> right magnet; blue/left -> left magnet"
        )
        self._update_input_mode_ui()

    def _send_server_command(self, msg_type: int, payload: bytes, label: str) -> None:
        seq = self.hardware.send(msg_type, payload)
        self.pending_commands[seq] = label
        self._log(f"TX {label} (seq={seq}, payload={payload.hex()})")

    def _send_magnet(
        self, channel_name: str, state: bool, label: str | None = None,
    ) -> None:
        payload = encode_magnet_payload(channel_name, state)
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
                self._send_magnet("both", False, label="disconnect both magnets OFF")
                self.hardware.flush()
            except Exception as exc:
                self._log(f"Shutdown command failed: {exc}")
            self.hardware.close()
            self._log("Apparatus disconnected")
        self.pending_commands.clear()
        self._reset_hardware_samples()
        self.hardware_connected_at = None
        self.hardware_failsafe_sent = {
            device_id: False for device_id in FORCE_DEVICE_NAMES
        }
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
            self.hardware_connected_at = None
            self._update_input_mode_ui()
            self.connection_var.set(f"Link lost: {exc}")
            return

        for header, payload in messages:
            msg_type = int(header["msg_type"])
            seq = int(header["seq"])
            if msg_type == DATA_FORCE:
                try:
                    sample = parse_force_data_payload(payload)
                except ValueError as exc:
                    self._log(f"Invalid DATA_FORCE packet: {exc}")
                    continue
                device_id = int(sample["dynamometer"])
                if device_id not in self.hardware_forces:
                    self._log(f"Ignoring DATA_FORCE from unknown dynamometer {device_id}")
                    continue
                force = float(sample["value"])
                now = time.monotonic()
                self.hardware_forces[device_id] = force
                self.last_hardware_sample_at[device_id] = now
                self.hardware_force_vars[device_id].set(f"{force:.2f} N")
                self._update_force_meter(device_id, force)
                self.current_forces[device_id] = force
                self.hardware_failsafe_sent[device_id] = False
                continue

            label = self.pending_commands.pop(seq, "unknown command")
            if msg_type == MSG_ACK:
                self._log(f"RX ACK for {label} (seq={seq})")
            elif msg_type == MSG_NACK:
                code = payload[0] if payload else "?"
                self._log(f"RX NACK for {label} (seq={seq}, code={code})")

        now = time.monotonic()
        missing = [
            FORCE_DEVICE_NAMES[device_id]
            for device_id, sample_at in self.last_hardware_sample_at.items()
            if sample_at is None or now - sample_at > 2.5
        ]
        if all(sample_at is None for sample_at in self.last_hardware_sample_at.values()):
            self.connection_var.set("Connected; waiting for both force streams")
        elif missing:
            self.connection_var.set(f"Connected; missing/stale: {', '.join(missing)}")
        else:
            self.connection_var.set("Connected; receiving both force streams")

        for device_id, sample_at in self.last_hardware_sample_at.items():
            timed_out = (
                sample_at is not None and now - sample_at > 2.5
            ) or (
                sample_at is None
                and self.hardware_connected_at is not None
                and now - self.hardware_connected_at > 2.5
            )
            if timed_out and not self.hardware_failsafe_sent[device_id]:
                channel_name = self.DEVICE_TO_MAGNET[device_id]
                try:
                    self._send_magnet(
                        channel_name, False,
                        label=f"{channel_name} force timeout magnet OFF",
                    )
                    self.hardware_failsafe_sent[device_id] = True
                    self.controllers[device_id].reset()
                    self.magnet_state_vars[device_id].set("OFF")
                    self.magnet_state_labels[device_id].configure(background="#e76f51")
                    self.pending_vars[device_id].set("None")
                    self._log(
                        f"{FORCE_DEVICE_NAMES[device_id]} timeout: "
                        f"{channel_name} controller reset and magnet OFF requested"
                    )
                except (SerialException, OSError, PermissionError, RuntimeError) as exc:
                    self._log(f"Force-timeout safety command failed: {exc}")

    # --------------------------------------------------------------- state
    def _refresh_state(self) -> None:
        if not self.controllers:
            return
        now = time.monotonic()
        for device_id, controller in self.controllers.items():
            if self.input_mode_var.get() == "hardware":
                sample_at = self.last_hardware_sample_at[device_id]
                if (
                    not self.hardware.connected
                    or sample_at is None
                    or now - sample_at > 2.5
                ):
                    continue
            snapshot = controller.update(self.current_forces[device_id], now)
            self._record_history(device_id, now, snapshot)
            self._render_snapshot(device_id, snapshot)
            if snapshot.transition is None:
                continue
            channel_name = self.DEVICE_TO_MAGNET[device_id]
            self._log(
                f"{channel_name} magnet {snapshot.transition} | "
                f"{FORCE_DEVICE_NAMES[device_id]}="
                f"{self._format_number(snapshot.force)} N | "
                f"withinRange={snapshot.within_range}"
            )
            if self.input_mode_var.get() == "hardware" and self.hardware.connected:
                try:
                    self._send_magnet(channel_name, snapshot.magnet_on)
                except (SerialException, OSError, PermissionError, RuntimeError) as exc:
                    self._log(f"Magnet command failed: {exc}")
                    self.hardware.close()
                    self.hardware_connected_at = None
                    self._update_input_mode_ui()
                    self.connection_var.set(f"Link lost: {exc}")
                    return

    def _record_history(
        self, device_id: int, now: float, snapshot: MagnetSnapshot,
    ) -> None:
        history = self.history[device_id]
        history.append(
            (now, snapshot.force, snapshot.magnet_on, snapshot.within_range)
        )
        cutoff = now - self.view.plot_window_s - 1.0
        # Keep one point before the window so lines start at the left edge.
        while len(history) > 2 and history[1][0] < cutoff:
            history.popleft()

    def _render_snapshot(self, device_id: int, snapshot: MagnetSnapshot) -> None:
        self.within_range_vars[device_id].set(
            "TRUE" if snapshot.within_range else "FALSE"
        )
        self.within_range_labels[device_id].configure(
            background="#b7e4c7" if snapshot.within_range else "#f4b6b6"
        )

        self.magnet_state_vars[device_id].set("ON" if snapshot.magnet_on else "OFF")
        self.magnet_state_labels[device_id].configure(
            background="#70d68c" if snapshot.magnet_on else "#e76f51"
        )

        if snapshot.pending_target is None:
            self.pending_vars[device_id].set("None")
        else:
            target = "ON" if snapshot.pending_target else "OFF"
            self.pending_vars[device_id].set(
                f"{target} in {snapshot.pending_remaining_ms:.0f} ms"
            )

    # ---------------------------------------------------------------- plot
    def _draw_plot(self) -> None:
        c = self.plot_canvas
        c.delete("all")
        width = c.winfo_width()
        height = c.winfo_height()
        if width < 120 or height < 140 or not self.controllers:
            return

        settings = next(iter(self.controllers.values())).settings
        span = self.view.plot_window_s
        now = time.monotonic()
        t_start = now - span

        strip_h = 14
        strip_gap = 2
        left, right, top = 82, 14, 12
        x0, x1 = left, width - right
        y0 = top
        strips_bottom = height - 24
        strips_top = strips_bottom - strip_h * 2 - strip_gap
        y1 = strips_top - 10

        ymin, ymax = self.view.slider_min, self.view.slider_max

        def tx(t: float) -> float:
            return x0 + (t - t_start) / span * (x1 - x0)

        def fy(f: float) -> float:
            f = min(max(f, ymin), ymax)
            return y1 - (f - ymin) / (ymax - ymin) * (y1 - y0)

        # Independent right/left magnet state strips.
        points_by_device = {
            device_id: list(history) for device_id, history in self.history.items()
        }
        for strip_index, device_id in enumerate(sorted(FORCE_DEVICE_NAMES)):
            strip_top = strips_top + strip_index * (strip_h + strip_gap)
            strip_bottom = strip_top + strip_h
            points = points_by_device[device_id]
            for i, (t, _force, on, _within) in enumerate(points):
                t_next = points[i + 1][0] if i + 1 < len(points) else now
                a, b = max(t, t_start), min(t_next, now)
                if b <= a:
                    continue
                c.create_rectangle(
                    tx(a), strip_top, tx(b), strip_bottom,
                    fill=self.COLOR_ON if on else self.COLOR_OFF, width=0,
                )
            c.create_text(
                x0 - 6, (strip_top + strip_bottom) / 2,
                text=f"{self.DEVICE_TO_MAGNET[device_id].title()} magnet",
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
                x, strips_bottom + 4, text=f"-{self._format_number(round(k, 3))} s"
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

        # Two force curves (step-wise: each value holds until its next sample).
        for device_id, points in points_by_device.items():
            color = self.COLOR_FORCE_BY_DEVICE[device_id]
            coords: list[float] = []
            for i, (t, force, _on, _within) in enumerate(points):
                t_next = points[i + 1][0] if i + 1 < len(points) else now
                a, b = max(t, t_start), min(t_next, now)
                if b < a:
                    continue
                y = fy(force)
                coords.extend((tx(a), y, tx(b), y))
            if len(coords) >= 4:
                c.create_line(*coords, fill=color, width=2)
            if points:
                y_now = fy(self.current_forces[device_id])
                c.create_oval(
                    x1 - 4, y_now - 4, x1 + 4, y_now + 4,
                    fill=color, outline="",
                )

        # Plot frame
        c.create_rectangle(x0, y0, x1, y1, outline=self.COLOR_AXIS)

        # Legend
        legend = [
            (self.COLOR_FORCE_BY_DEVICE[0], None, "white/right"),
            (self.COLOR_FORCE_BY_DEVICE[1], None, "blue/left"),
            (self.COLOR_THRESHOLD, None, "threshold"),
            (self.COLOR_HOLD, (4, 3), "hold limit"),
        ]
        lx = max(x0 + 8, x1 - 390)
        for color, dash, text in legend:
            c.create_line(lx, y0 + 10, lx + 18, y0 + 10, fill=color, width=2, dash=dash)
            c.create_text(lx + 22, y0 + 10, text=text, anchor="w",
                          fill=self.COLOR_AXIS, font=("TkDefaultFont", 8))
            lx += 95

    @staticmethod
    def _nice_step(span: float) -> float:
        raw = span / 6
        for candidate in (0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600):
            if candidate >= raw:
                return float(candidate)
        return raw

    # ------------------------------------------------------------- events
    def _on_slider(self, device_id: int, value: str) -> None:
        if self._suppress_sliders or self.input_mode_var.get() != "simulation":
            return
        force = float(value)
        self.current_forces[device_id] = force
        self.hardware_force_vars[device_id].set(f"{force:.2f} N")
        self._update_force_meter(device_id, force)
        self._refresh_state()

    def _on_apply(self, event: tk.Event | None = None) -> None:
        del event
        try:
            self._apply_inputs(reset_if_changed=True)
        except ValueError as exc:
            messagebox.showerror("Invalid input", str(exc), parent=self.root)

    def _on_reset(self) -> None:
        if not self.controllers:
            return
        for controller in self.controllers.values():
            controller.reset()
        self._log("Both magnet states reset to OFF")
        if self.input_mode_var.get() == "hardware" and self.hardware.connected:
            try:
                self._send_magnet("both", False, label="manual reset both magnets OFF")
            except (SerialException, OSError, PermissionError, RuntimeError) as exc:
                self._log(f"Magnet reset command failed: {exc}")
        self._refresh_state()

    def _on_clear_plot(self) -> None:
        for history in self.history.values():
            history.clear()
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
