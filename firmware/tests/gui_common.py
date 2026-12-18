"""Shared state and rendering helpers for the standalone test tools."""
import time
from collections import deque
from dataclasses import dataclass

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


@dataclass(frozen=True)
class ViewSettings:
    slider_min: float
    slider_max: float
    slider_step: float
    plot_window_s: float

    def validate(self) -> None:
        if self.slider_min >= self.slider_max:
            raise ValueError("Slider minimum must be smaller than maximum.")
        if self.slider_step <= 0:
            raise ValueError("Slider step must be greater than zero.")
        if self.plot_window_s <= 0:
            raise ValueError("Plot window must be greater than zero.")


class ForceDataSource:
    def __init__(self):
        self.simulation = {0: 0.0, 1: 0.0}
        self.live = {}
        self.hardware = False
        self.view = ViewSettings(0, 50, 0.1, 10)
        self.audio_history = deque()
        self.on_reset = lambda: None

    def reset(self):
        self.live.clear()
        self.on_reset()

    def publish(self, device, value):
        self.live[device] = (time.monotonic(), value)

    def read(self, device, now):
        if not self.hardware:
            return self.simulation[device]
        sample = self.live.get(device)
        if sample and now - sample[0] <= 2.5:
            return sample[1]
        return None


def append_log(widget, message):
    widget.configure(state="normal")
    widget.insert("end", time.strftime("%H:%M:%S  ") + message + "\n")
    widget.see("end")
    widget.configure(state="disabled")


def draw_audio_strip(canvas, history, start, tx, left, right, y, height, color, interval):
    canvas.create_text(left - 6, y + 7, text="Speaker", anchor="e", fill=color)
    canvas.create_rectangle(left, y, right, y + height, fill="#e2e8f0", width=0)
    for stamp, _, _, active, _ in history:
        if active and stamp >= start:
            canvas.create_rectangle(tx(stamp), y, min(right, tx(stamp + interval)),
                                    y + height, fill="#00897b", width=0)
