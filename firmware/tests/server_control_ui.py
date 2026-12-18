"""
Small local UI for the Apparatus server serial protocol.

Features:
- connect/disconnect to the server serial port
- show parsed incoming frames and raw payload hex
- expose the server-local commands currently implemented in firmware:
  - motor start/stop
  - light sensor read
  - force start/stop
  - magnet on/off

Run:
python firmware/tests/server_control_ui.py COM6
"""

from __future__ import annotations

import argparse
import struct
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from serial import Serial
from serial import SerialException

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from psychopy_apparatus.utils.protocol import (  # noqa: E402
    ADDR_SERVER,
    CMD_FORCE_START,
    CMD_FORCE_STOP,
    DATA_FORCE,
    ERR_BAD_LEN,
    ERR_BAD_MSG,
    ERR_BAD_PAYLOAD,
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

from firmware.tests.magnet_gui import MagnettoleranceGUI
from firmware.tests.speaker_gui import SpeakerSettingsPanel
from firmware.tests.gui_common import COBSFrameStream, ForceDataSource

CMD_MOTOR = 0x01
CMD_LIGHT = 0x02
CMD_MAGNET = 0x05

ERROR_LABELS = {
    ERR_BAD_LEN: "ERR_BAD_LEN",
    ERR_BAD_MSG: "ERR_BAD_MSG",
    ERR_BAD_PAYLOAD: "ERR_BAD_PAYLOAD",
}

FORCE_DEVICE_NAMES = {
    0: "white/right",
    1: "blue/left",
}

MAGNET_CHANNELS = {
    "right": 0,
    "left": 1,
    "both": 2,
}




class SharedMagnetLink:
    """Attach the threshold test to the server's existing serial session."""

    def __init__(self, server):
        self.server = server
        self.connected = False

    def connect(self, port, baudrate):
        if self.server.serial is None:
            raise RuntimeError("Connect the server at the top first.")
        self.connected = True

    def send(self, msg_type, payload):
        label = "force_start" if msg_type == CMD_FORCE_START else "magnet_auto"
        seq = self.server.send_server_command(msg_type, payload, label)
        if seq is None:
            raise RuntimeError("Server write failed")
        return seq

    def read_messages(self):
        # ServerControlUI already decoded and dispatched the force samples.
        return ()

    def flush(self):
        self.server.serial.flush()

    def close(self):
        self.connected = False


class MagnetPanel(MagnettoleranceGUI):
    def __init__(self, parent, server, inputs):
        self.inputs = inputs
        super().__init__(parent)
        self.audio_history = inputs.audio_history
        self.audio_interval = inputs.audio_interval
        self.hardware = SharedMagnetLink(server)
        self.port_box.configure(textvariable=server.port_var)
        self.baudrate_entry.configure(textvariable=server.baudrate_var)
        self.port_var = server.port_var
        self.baudrate_var = server.baudrate_var
        self.connect_button.configure(text="Enable magnets")
        self.disconnect_button.configure(text="Disable magnets")
        self._update_input_mode_ui()
        self.force_rate_entry.configure(textvariable=server.force_rate_var)
        self.force_rate_var = server.force_rate_var
        source = self.connect_button.master
        source.configure(text="Force input", padding=6)
        for widget in source.grid_slaves():
            if isinstance(widget, ttk.Radiobutton):
                continue
            widget.grid_remove()
        source.columnconfigure(3, weight=0)
        source.columnconfigure(8, weight=1)
        ttk.Button(source, text="Start force", command=self.start_stream).grid(row=0, column=2)
        ttk.Button(source, text="Stop force", command=server.stop_force).grid(row=0, column=3)
        self.connect_button.grid(row=0, column=4, padx=(16, 3), pady=0)
        self.disconnect_button.grid(row=0, column=5, padx=0, pady=0)
        ttk.Label(source, textvariable=self.connection_var, wraplength=265).grid(row=0, column=8)
        self.magnet_settings.configure(text="Magnet")
        self.magnet_settings.pack_configure(expand=False)
        self.settings_row.pack_configure(before=self.meters_frame, pady=(6, 0))
        self.result_frame.pack_forget()
        self.events_frame.pack_forget()
        self.view_frame.pack_forget()
        self.plot_canvas.configure(height=216)
        for device, slider in self.force_sliders.items():
            label = self.slider_frame.grid_slaves(row=device, column=0)[0]
            label.grid_configure(row=0, column=2 * device)
            slider.grid_configure(row=0, column=2 * device + 1, padx=(0, 12))
            self.slider_frame.columnconfigure(2 * device + 1, weight=1)
        self.plot_frame.configure(text="Force (N)   /   Magnet & speaker activity")
        self.plot_frame.pack_configure(pady=(6, 0))
        self.details = tk.BooleanVar()
        ttk.Checkbutton(source, text="Details", variable=self.details,
                        command=self._toggle_details).grid(row=0, column=9)
        for i, name in FORCE_DEVICE_NAMES.items():
            ttk.Label(self.magnet_settings, text=name).grid(row=6+i, column=0, sticky="w", pady=2)
            ttk.Label(self.magnet_settings, textvariable=self.magnet_state_vars[i],
                      font=("TkDefaultFont", 10, "bold")).grid(row=6+i, column=1, sticky="w")
        self._show_input()
        # Commit numeric edits on leaving the field, never mid-keystroke on hardware.
        for group in (self.settings_row.winfo_children()[0], self.content):
            for widget in group.winfo_children():
                if isinstance(widget, ttk.Entry):
                    widget.bind("<FocusOut>", self._commit_edit)
                elif isinstance(widget, ttk.LabelFrame):
                    for entry in widget.winfo_children():
                        if isinstance(entry, ttk.Entry) and entry.bind("<Return>"):
                            entry.bind("<FocusOut>", self._commit_edit)
    def _toggle_details(self):
        for frame in (self.view_frame, self.result_frame, self.events_frame):
            if self.details.get():
                frame.pack(fill="x", pady=(6, 0))
            else:
                frame.pack_forget()

    def _show_input(self):
        hardware = self.input_mode_var.get() == "hardware"
        self.slider_frame.pack_forget()
        self.meters_frame.pack_forget()
        panel = self.meters_frame if hardware else self.slider_frame
        panel.pack(before=self.plot_frame, fill="x", pady=(6, 0))


    def _commit_edit(self, event):
        try:
            self._apply_inputs(reset_if_changed=True)
        except ValueError as exc:
            self._log(f"Settings unchanged: {exc}")

    def start_stream(self):
        self.input_mode_var.set("hardware")
        self._on_mode_change()
        server = self.hardware.server
        server.force_device_var.set("both")
        server.start_force()

    def _on_mode_change(self):
        super()._on_mode_change()
        self._show_input()
        if self.input_mode_var.get() == "hardware" and not self.hardware.connected:
            self._reset_hardware_samples()
            self.show_disarmed()
        self.inputs.hardware = self.input_mode_var.get() == "hardware"
        self.inputs.reset()
        self._on_clear_plot()

    def show_disarmed(self):
        for device in FORCE_DEVICE_NAMES:
            self.magnet_state_vars[device].set("Disabled")
            self.magnet_state_labels[device].configure(background="#e2e8f0")
            self.within_range_vars[device].set("--")
            self.pending_vars[device].set("None")

    def _disconnect_hardware(self):
        super()._disconnect_hardware()
        self.show_disarmed()

    def _on_clear_plot(self):
        self.inputs.audio_history.clear()
        super()._on_clear_plot()

    def _apply_inputs(self, reset_if_changed):
        super()._apply_inputs(reset_if_changed)
        self.inputs.view = self.view
        if self.input_mode_var.get() == "simulation":
            self.inputs.simulation.update(self.current_forces)

    def _on_slider(self, device_id, value):
        super()._on_slider(device_id, value)
        if self.input_mode_var.get() == "simulation":
            self.inputs.simulation[device_id] = self.current_forces[device_id]

    def monitor_force(self, device, value):
        if self.hardware.connected:
            self.accept_force(device, value, self.inputs.live[device][0])
            return
        # Display live samples even when the magnet controller is disarmed.
        now = time.monotonic()
        self.hardware_force_vars[device].set(f"{value:.2f} N")
        self.connection_var.set("Monitoring force (magnets disabled)")
        self._update_force_meter(device, value)
        history = self.history[device]
        history.append((now, value, False, False))
        while history and history[0][0] < now - self.view.plot_window_s - 1:
            history.popleft()


    def _update_input_mode_ui(self):
        super()._update_input_mode_ui()
        for widget in (self.port_box, self.baudrate_entry, self.refresh_ports_button):
            widget.configure(state="disabled")

    def _send_server_command(self, msg_type, payload, label):
        # The force stream can still be in use by the speaker.
        if msg_type != CMD_FORCE_STOP:
            self.hardware.send(msg_type, payload)
            self._log(label)


class SpeakerPanel(SpeakerSettingsPanel):
    def __init__(self, parent, settings_row, log_widget, inputs):
        self.inputs = inputs
        self.settings_row = settings_row
        self.log_widget = log_widget
        self.source = tk.StringVar(value=FORCE_DEVICE_NAMES[0])
        self.receiving = False
        self.enabled = tk.BooleanVar(value=True)
        self.edit_job = None
        super().__init__(parent)
        self.history = inputs.audio_history
        inputs.on_reset = self.reset_input
        for field in ("condition", "threshold_a", "threshold_b", "change_epsilon",
                      "cooldown", "behavior", "output_mode", "waveform", "frequency",
                      "duration", "volume", "map_frequency", "map_input_min",
                      "map_input_max", "map_frequency_min", "map_frequency_max", "file_path"):
            getattr(self, field + "_var").trace_add("write", self._queue_edit)

    def _queue_edit(self, *_):
        if self.edit_job is not None:
            self.root.after_cancel(self.edit_job)
        self.edit_job = self.root.after(350, self._on_apply)

    def _on_apply(self, event=None):
        if self.edit_job is not None:
            self.root.after_cancel(self.edit_job)
            self.edit_job = None
        if not self._apply_settings(show_error=False):
            self._log("Invalid audio settings. Check the values and playback mode.")

    def _play_now(self):
        if self.edit_job is not None:
            self.root.after_cancel(self.edit_job)
            self.edit_job = None
        super()._play_now()

    def _build_ui(self):
        card = ttk.LabelFrame(self.settings_row, text="Speaker", padding=8)
        card.pack(side="left", fill="both", expand=True, padx=(10, 0))
        bar = ttk.Frame(card)
        bar.pack(fill="x")
        settings = ttk.Frame(card)
        settings.pack(fill="x", pady=4)
        self._build_audio_settings(settings)
        self.condition_box.configure(width=23)
        self.behavior_box.configure(width=23)
        trigger, output_frame = self.condition_box.master, self.waveform_box.master
        for col, frame in enumerate((trigger, output_frame), 1):
            settings.columnconfigure(col, weight=1)
            frame.grid_configure(padx=2)
            frame.configure(padding=5)
        extra = [widget for frame, rows in ((trigger, (2, 3, 4)), (output_frame, (3, 5, 6, 7, 8)))
                 for row in rows for widget in frame.grid_slaves(row=row)]
        expanded = tk.BooleanVar(self.root)
        def show_options(*_):
            for widget in extra:
                if expanded.get():
                    widget.grid()
                else:
                    widget.grid_remove()
        self.options = expanded
        footer = ttk.Frame(card)
        footer.pack(fill="x")
        ttk.Checkbutton(footer, text="More audio settings", variable=expanded,
                        command=show_options).pack(side="left")
        for variable in (self.condition_var, self.behavior_var, self.output_mode_var):
            variable.trace_add("write", lambda *_: (expanded.set(True), show_options()))
        show_options()
        ttk.Checkbutton(bar, text="Auto trigger", variable=self.enabled,
                        command=self.reset_input).pack(side="left")
        for name in FORCE_DEVICE_NAMES.values():
            ttk.Radiobutton(bar, text=name, value=name, variable=self.source,
                            command=self.reset_input).pack(side="left", padx=5)
        for title, action in (("Play now", self._play_now), ("Stop", self.stop)):
            ttk.Button(bar, text=title, command=action).pack(side="left", padx=3)
        self.condition_label = tk.Label(footer, textvariable=self.condition_status_var, width=7)
        self.condition_label.pack(side="left", padx=5)
        self.audio_label = tk.Label(footer, textvariable=self.audio_status_var, width=9)
        self.audio_label.pack(side="left")
        ttk.Label(footer, textvariable=self.current_frequency_var).pack(side="left", padx=6)
        output = self.engine.output_name()
        ttk.Label(footer, text=output, wraplength=215).pack(side="right", padx=4)
        self._update_output_ui()
        self._render_status(False, False, 0)

    def _playback_failed(self):
        self.enabled.set(False)
        super()._playback_failed()

    def stop(self):
        self.enabled.set(False)
        self.reset_input()

    def reset_input(self):
        self.receiving = False
        self.controller.enabled = self.enabled.get()
        self.controller.mute()
        self._render_status(False, False, 0)

    def _input_ready(self, now):
        device = next(i for i, name in FORCE_DEVICE_NAMES.items() if name == self.source.get())
        value = self.inputs.read(device, now)
        if value is None:
            if self.receiving:
                self.reset_input()
            return False
        self.receiving = True
        self.current_value = value
        self.value_var.set(str(value))
        self.view = self.inputs.view
        return self.enabled.get()

    def _draw_plot(self):
        # The shared canvas consumes the same history.
        pass

    def on_close(self):
        if self.edit_job is not None:
            self.root.after_cancel(self.edit_job)
        super().on_close()


class ServerControlUI:
    def __init__(self, root: tk.Tk, initial_port: str, initial_baudrate: int) -> None:
        self.root = root
        self.root.title("Apparatus Server Control")
        self.root.geometry("1200x820")

        self.serial: Serial | None = None
        self.decoder = COBSFrameStream()
        self.seq = 1
        self.pending: dict[int, str] = {}
        self.poll_job: str | None = None

        self.port_var = tk.StringVar(value=initial_port)
        self.baudrate_var = tk.StringVar(value=str(initial_baudrate))
        self.connection_var = tk.StringVar(value="Disconnected")

        self.motor_speed_var = tk.StringVar(value="1000")
        self.force_rate_var = tk.StringVar(value="100")
        self.force_device_var = tk.StringVar(value="both")
        self.force_white_var = tk.StringVar(value="--")
        self.force_blue_var = tk.StringVar(value="--")
        self.light_var = tk.StringVar(value="--")

        self._build_ui()
        self._set_command_widgets_state("disabled")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_ui(self) -> None:
        root = self.root

        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="Port").grid(row=0, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.port_var, width=14).grid(row=0, column=1, padx=(6, 12))
        ttk.Label(top, text="Baud").grid(row=0, column=2, sticky="w")
        ttk.Entry(top, textvariable=self.baudrate_var, width=10).grid(row=0, column=3, padx=(6, 12))
        self.connect_button = ttk.Button(top, text="Connect", command=self.connect)
        self.connect_button.grid(row=0, column=4, padx=(0, 6))
        self.disconnect_button = ttk.Button(top, text="Disconnect", command=self.disconnect)
        self.disconnect_button.grid(row=0, column=5, padx=(0, 12))
        ttk.Label(top, textvariable=self.connection_var).grid(row=0, column=6, sticky="w")

        summary = ttk.LabelFrame(root, text="Live Summary", padding=10)
        summary.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Label(summary, text="white/right").grid(row=0, column=0, sticky="w")
        ttk.Label(summary, textvariable=self.force_white_var, width=18).grid(row=0, column=1, sticky="w", padx=(8, 20))
        ttk.Label(summary, text="blue/left").grid(row=0, column=2, sticky="w")
        ttk.Label(summary, textvariable=self.force_blue_var, width=18).grid(row=0, column=3, sticky="w", padx=(8, 20))
        ttk.Label(summary, text="light").grid(row=0, column=4, sticky="w")
        ttk.Label(summary, textvariable=self.light_var, width=12).grid(row=0, column=5, sticky="w", padx=(8, 0))

        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True)
        root = ttk.Frame(tabs)
        feedback = ttk.Frame(tabs)
        tabs.add(root, text="Server Control")
        tabs.add(feedback, text="Magnet & Speaker")
        self.inputs = ForceDataSource()
        self.inputs.audio_interval = SpeakerSettingsPanel.POLL_MS / 1000
        self.magnet = MagnetPanel(feedback, self, self.inputs)
        self.speaker = SpeakerPanel(feedback, self.magnet.settings_row,
                                    self.magnet.log_widget, self.inputs)

        controls = ttk.Frame(root, padding=(10, 0, 10, 10))
        controls.pack(fill="x")

        self.command_widgets: list[tk.Widget] = []

        motor_frame = ttk.LabelFrame(controls, text="Motor", padding=10)
        motor_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        ttk.Label(motor_frame, text="Speed us").grid(row=0, column=0, sticky="w")
        speed_entry = ttk.Entry(motor_frame, textvariable=self.motor_speed_var, width=10)
        speed_entry.grid(row=0, column=1, sticky="w", padx=(6, 0))
        self.command_widgets.append(speed_entry)
        btn = ttk.Button(motor_frame, text="Start Forward", command=lambda: self.send_motor(1))
        btn.grid(row=1, column=0, pady=(8, 4), sticky="ew", columnspan=2)
        self.command_widgets.append(btn)
        btn = ttk.Button(motor_frame, text="Start Reverse", command=lambda: self.send_motor(0))
        btn.grid(row=2, column=0, pady=4, sticky="ew", columnspan=2)
        self.command_widgets.append(btn)
        btn = ttk.Button(motor_frame, text="Stop", command=self.stop_motor)
        btn.grid(row=3, column=0, pady=4, sticky="ew", columnspan=2)
        self.command_widgets.append(btn)

        light_frame = ttk.LabelFrame(controls, text="Light Sensor", padding=10)
        light_frame.grid(row=0, column=1, sticky="nsew", padx=8)
        btn = ttk.Button(light_frame, text="Read Light", command=self.read_light)
        btn.grid(row=0, column=0, sticky="ew")
        self.command_widgets.append(btn)

        force_frame = ttk.LabelFrame(controls, text="Force Stream", padding=10)
        force_frame.grid(row=0, column=2, sticky="nsew", padx=8)
        ttk.Label(force_frame, text="Rate Hz").grid(row=0, column=0, sticky="w")
        rate_entry = ttk.Entry(force_frame, textvariable=self.force_rate_var, width=8)
        rate_entry.grid(row=0, column=1, sticky="w", padx=(6, 0))
        self.command_widgets.append(rate_entry)
        ttk.Label(force_frame, text="Device").grid(row=1, column=0, sticky="w", pady=(8, 0))
        device_box = ttk.Combobox(force_frame, textvariable=self.force_device_var, width=10, state="readonly")
        device_box["values"] = ("white", "blue", "both")
        device_box.grid(row=1, column=1, sticky="w", padx=(6, 0), pady=(8, 0))
        self.command_widgets.append(device_box)
        btn = ttk.Button(force_frame, text="Start Force", command=self.start_force)
        btn.grid(row=2, column=0, pady=(10, 4), sticky="ew", columnspan=2)
        self.command_widgets.append(btn)
        btn = ttk.Button(force_frame, text="Stop Force", command=self.stop_force)
        btn.grid(row=3, column=0, pady=4, sticky="ew", columnspan=2)
        self.command_widgets.append(btn)

        magnet_frame = ttk.LabelFrame(controls, text="Magnets", padding=10)
        magnet_frame.grid(row=0, column=3, sticky="nsew", padx=(8, 0))
        row = 0
        for label in ("right", "left", "both"):
            btn = ttk.Button(magnet_frame, text=f"{label.title()} ON", command=lambda c=label: self.set_magnet(c, True))
            btn.grid(row=row, column=0, pady=3, sticky="ew")
            self.command_widgets.append(btn)
            btn = ttk.Button(magnet_frame, text=f"{label.title()} OFF", command=lambda c=label: self.set_magnet(c, False))
            btn.grid(row=row, column=1, pady=3, padx=(6, 0), sticky="ew")
            self.command_widgets.append(btn)
            row += 1

        log_frame = ttk.LabelFrame(root, text="Parsed Incoming Frames", padding=10)
        log_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.log_widget = ScrolledText(log_frame, wrap="word", height=30, font=("Consolas", 10))
        self.log_widget.pack(fill="both", expand=True)
        self.log_widget.configure(state="disabled")

        bottom = ttk.Frame(root, padding=(10, 0, 10, 10))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Clear Log", command=self.clear_log).pack(side="left")

    def _set_command_widgets_state(self, state: str) -> None:
        for widget in self.command_widgets:
            try:
                widget.configure(state=state)
            except tk.TclError:
                pass

    def log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        self.log_widget.configure(state="normal")
        self.log_widget.insert("end", f"[{timestamp}] {message}\n")
        self.log_widget.see("end")
        self.log_widget.configure(state="disabled")

    def clear_log(self) -> None:
        self.log_widget.configure(state="normal")
        self.log_widget.delete("1.0", "end")
        self.log_widget.configure(state="disabled")

    def connect(self) -> None:
        if self.serial is not None:
            return
        try:
            baudrate = int(self.baudrate_var.get().strip())
            self.serial = Serial(self.port_var.get().strip(), baudrate=baudrate, timeout=0.0)
            time.sleep(2.0)
            try:
                self.serial.reset_input_buffer()
                self.serial.reset_output_buffer()
            except Exception:
                pass
        except (ValueError, SerialException) as exc:
            self.connection_var.set(f"Connect failed: {exc}")
            return

        self.connection_var.set(f"Connected: {self.port_var.get().strip()}")
        self._set_command_widgets_state("normal")
        self.connect_button.configure(state="disabled")
        self.disconnect_button.configure(state="normal")
        self.log("Connected")
        self.schedule_poll()

    def disconnect(self) -> None:
        self._stop_feedback()
        if self.poll_job is not None:
            self.root.after_cancel(self.poll_job)
            self.poll_job = None
        if self.serial is not None:
            try:
                self.serial.close()
            except Exception:
                pass
        self.serial = None
        self.connection_var.set("Disconnected")
        self._set_command_widgets_state("disabled")
        self.connect_button.configure(state="normal")
        self.disconnect_button.configure(state="disabled")
        self.log("Disconnected")

    def on_close(self) -> None:
        self.disconnect()
        self.speaker.on_close()
        self.magnet.on_close()
        self.root.destroy()

    def schedule_poll(self) -> None:
        self.poll_serial()
        if self.serial is not None:
            self.poll_job = self.root.after(25, self.schedule_poll)

    def poll_serial(self) -> None:
        if self.serial is None:
            return
        try:
            waiting = self.serial.in_waiting or 1
            chunk = self.serial.read(waiting)
        except Exception as exc:
            self.log(f"Serial read failed: {exc}")
            self.disconnect()
            return

        if not chunk:
            return

        for frame in self.decoder.feed(chunk):
            try:
                decoded = cobs_decode(frame)
                parsed = parse_message(decoded)
            except Exception as exc:
                self.log(f"RX invalid cobs={frame.hex()} error={exc}")
                continue

            if parsed is None:
                self.log(f"RX invalid decoded={decoded.hex()}")
                continue

            header, payload = parsed
            self.handle_frame(header, payload)

    def handle_frame(self, header: dict, payload: bytes) -> None:
        msg_type = header["msg_type"]
        seq = header["seq"]
        source = header["src"]
        destination = header["dst"]
        pending_label = self.pending.pop(seq, None) if msg_type in (MSG_ACK, MSG_NACK) else None

        if msg_type == DATA_FORCE:
            sample = parse_force_data_payload(payload)
            device = int(sample["dynamometer"])
            value = float(sample["value"])
            name = FORCE_DEVICE_NAMES.get(device, f"device={device}")
            if self.inputs.hardware and device in FORCE_DEVICE_NAMES:
                self.inputs.publish(device, value)
                self.magnet.monitor_force(device, value)
            if device == 0:
                self.force_white_var.set(f"{value:.2f} N")
            elif device == 1:
                self.force_blue_var.set(f"{value:.2f} N")
            self.log(
                f"DATA_FORCE seq={seq} src={source} dst={destination} "
                f"device={name} value={value:.2f}N time_us={sample['time_us']} raw={payload.hex()}"
            )
            return

        if msg_type == MSG_ACK:
            detail = self.describe_ack(payload, pending_label)
            self.log(f"ACK seq={seq} for={pending_label or 'unknown'} {detail} raw={payload.hex()}")
            return

        if msg_type == MSG_NACK:
            code = payload[0] if payload else None
            code_label = ERROR_LABELS.get(code, f"ERR_{code}")
            self.log(f"NACK seq={seq} for={pending_label or 'unknown'} code={code_label} raw={payload.hex()}")
            return

        self.log(
            f"RX type=0x{msg_type:02X} seq={seq} src={source} dst={destination} "
            f"len={header['payload_len']} raw={payload.hex()}"
        )

    def describe_ack(self, payload: bytes, pending_label: str | None) -> str:
        if pending_label == "light_read" and len(payload) == 1:
            light_state = payload[0]
            self.light_var.set(str(light_state))
            return f"light_state={light_state}"

        if pending_label == "force_start" and len(payload) == 5:
            period_us = struct.unpack("<I", payload[:4])[0]
            device = payload[4]
            return f"period_us={period_us} device={device}"

        if pending_label and pending_label.startswith("magnet_") and len(payload) == 2:
            channel, state = payload
            return f"channel={channel} state={state}"

        return f"payload_len={len(payload)}"

    def send_server_command(self, msg_type: int, payload: bytes, label: str) -> int | None:
        if self.serial is None:
            self.log("Not connected")
            return

        seq = self.seq
        self.seq += 1
        message = build_message(
            msg_type=msg_type,
            seq=seq,
            payload=payload,
            dst=ADDR_SERVER,
            flags=FLAG_ACK_REQUIRED,
        )
        try:
            self.serial.write(cobs_encode(message))
        except Exception as exc:
            self.log(f"TX failed for {label}: {exc}")
            return

        self.pending[seq] = label
        self.log(f"TX seq={seq} {label} payload={payload.hex()}")
        return seq

    def send_motor(self, direction: int) -> None:
        try:
            speed_us = int(self.motor_speed_var.get().strip())
        except ValueError:
            self.log("Invalid motor speed")
            return
        payload = struct.pack("<BBH", 1, direction, speed_us)
        self.send_server_command(CMD_MOTOR, payload, f"motor_start_dir_{direction}")

    def stop_motor(self) -> None:
        payload = struct.pack("<BBH", 0, 0, 0)
        self.send_server_command(CMD_MOTOR, payload, "motor_stop")

    def read_light(self) -> None:
        self.send_server_command(CMD_LIGHT, b"", "light_read")

    def start_force(self) -> None:
        try:
            rate_hz = float(self.force_rate_var.get().strip())
        except ValueError:
            self.log("Invalid force rate")
            return
        try:
            payload = encode_force_start_payload(rate_hz, self.force_device_var.get().strip())
        except Exception as exc:
            self.log(f"Force payload error: {exc}")
            return
        self.send_server_command(CMD_FORCE_START, payload, "force_start")

    def _stop_feedback(self):
        if self.magnet.hardware.connected:
            self.magnet._disconnect_hardware()
        elif self.magnet.input_mode_var.get() == "hardware":
            self.magnet._reset_hardware_samples()
            self.magnet.connection_var.set("Force stopped")
        self.inputs.reset()

    def stop_force(self) -> None:
        self._stop_feedback()
        self.send_server_command(CMD_FORCE_STOP, b"", "force_stop")

    def set_magnet(self, channel_name: str, state: bool) -> None:
        if self.magnet.hardware.connected:
            self.magnet._disconnect_hardware()
        channel = MAGNET_CHANNELS[channel_name]
        payload = struct.pack("<BB", channel, 1 if state else 0)
        self.send_server_command(CMD_MAGNET, payload, f"magnet_{channel_name}_{'on' if state else 'off'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="UI for Apparatus server control.")
    parser.add_argument("port", nargs="?", default="COM3")
    parser.add_argument("--baudrate", type=int, default=921600)
    args = parser.parse_args()

    root = tk.Tk()
    app = ServerControlUI(root, args.port, args.baudrate)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
