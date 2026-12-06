import time
import struct
from threading import Lock
from serial import Serial, SerialException, SerialTimeoutException
from serial.threaded import ReaderThread, Protocol
from psychopy import logging, core
from psychopy.hardware.base import BaseResponseDevice, BaseResponse

from psychopy_apparatus.utils.protocol import (
    cobs_encode, cobs_decode, build_message, parse_message,
    encode_led_payload_auto, encode_led_payload_format_a, encode_led_payload_format_b,
    encode_force_start_payload, parse_force_data_payload, encode_magnet_payload,
    encode_reed_start_payload, parse_reed_data_payload,
    CMD_LED_SET_N, CMD_LED_SHOW, CMD_HOLE_START, CMD_HOLE_STOP, CMD_REED_START, CMD_REED_STOP,
    CMD_FORCE_START, CMD_FORCE_STOP, CMD_MAGNET,
    MSG_ACK, MSG_NACK, DATA_REED, DATA_HALL, DATA_FORCE,
    ADDR_PC, ADDR_CLIENT, ADDR_SERVER,
    ERR_BAD_LEN, ERR_BAD_MSG, ERR_BAD_PAYLOAD
)


class ApparatusResponse(BaseResponse):
    """ 
    Apparatus hardware response object to interface with a apparatus response device.

    Parameters
    ----------
    t : float
        Time at which the response happened
    value : bytes
        Raw response frame from apparatus device
    msg_type : int
        Message type (MSG_ACK, MSG_NACK, DATA_REED, DATA_HALL)
    seq : int
        Sequence number matching the command
    payload : bytes
        Response payload
    """
    fields = ['t', 'value', 'msg_type', 'seq', 'payload']

    # Extended fields for sensor data (populated if applicable, kept dormant for LED-only phase)
    extended_fields = [
        'pluggedIn', 'reactionTime', 'holes', 'whiteForce', 'blueForce',
        'whiteForceRawCounts', 'blueForceRawCounts', 'reed_bits', 'reed_holes'
    ]

    def __init__(self, t, value, msg_type, seq, payload, device=None):
        super().__init__(t=t, value=value, device=device)
        
        self.msg_type = msg_type
        self.seq = seq
        self.payload = payload
        
        # Initialize extended fields as None (dormant for now)
        self.pluggedIn = None
        self.reactionTime = None
        self.holes = None
        self.whiteForce = None
        self.blueForce = None
        self.whiteForceRawCounts = None
        self.blueForceRawCounts = None
        self.reed_bits = None
        self.reed_holes = None
        
        # Parse force data if this is a DATA_FORCE message
        if msg_type == DATA_FORCE:
            try:
                force_data = parse_force_data_payload(payload)
                # Map device ID to force field
                if force_data['dynamometer'] == 0:
                    self.whiteForce = force_data['value']
                    self.whiteForceRawCounts = force_data['adc_raw_counts']
                elif force_data['dynamometer'] == 1:
                    self.blueForce = force_data['value']
                    self.blueForceRawCounts = force_data['adc_raw_counts']
            except Exception as e:
                logging.warning(f"Failed to parse force data: {e}")
        
        # Parse reed data if this is a DATA_REED message
        if msg_type == DATA_REED and len(payload) == 8:
            try:
                reed_data = parse_reed_data_payload(payload)
                self.reed_bits = reed_data['reed_bits']
                self.reed_holes = reed_data['holes']
            except Exception as e:
                logging.warning(f"Failed to parse reed data: {e}")
        
    def is_ack(self) -> bool:
        """Check if this is an ACK response."""
        return self.msg_type == MSG_ACK
    
    def is_nack(self) -> bool:
        """Check if this is a NACK response."""
        return self.msg_type == MSG_NACK
    
    def get_error_code(self) -> int:
        """Get error code from NACK response (0 if not NACK)."""
        if self.is_nack() and len(self.payload) > 0:
            return self.payload[0]
        return 0


class ApparatusProtocol(Protocol):
    """
    Serial protocol handler for COBS-framed binary messages.
    
    Reads COBS-encoded frames delimited by 0x00, decodes them, validates checksums,
    and converts them into ApparatusResponse objects.
    """
    DELIMITER = 0x00

    def __init__(self):
        super().__init__()
        self._buffer = bytearray()
        self._responses = []
        self._clock = core.Clock()
        self._connection_error = None
        self._on_response = None

    def data_received(self, data: bytes):
        """Process incoming serial data byte by byte, looking for 0x00 delimiters."""
        for byte in data:
            if byte == self.DELIMITER:
                if len(self._buffer) > 0:
                    # Frame complete, try to decode and parse
                    self._process_frame(bytes(self._buffer))
                    self._buffer.clear()
            else:
                self._buffer.append(byte)

    def connection_lost(self, exc):
        """Record serial thread failures without re-raising inside the reader thread."""
        self._connection_error = exc
        if exc is not None:
            logging.warning(f"Apparatus: serial connection lost: {exc}")

    def _process_frame(self, frame: bytes):
        """Decode COBS frame and parse message."""
        try:
            # COBS decode
            decoded = cobs_decode(frame)
            
            if len(decoded) < 11:  # Minimum header size
                logging.warning(f"Apparatus: Frame too short ({len(decoded)} bytes)")
                return
            
            # Parse message header and payload
            result = parse_message(decoded)
            if result is None:
                logging.warning(
                    f"Apparatus: Invalid message (length/checksum mismatch, decoded={len(decoded)} bytes)"
                )
                return
            
            header, payload = result
            
            # Create response object
            response = ApparatusResponse(
                t=self._clock.getTime(),
                value=decoded,
                msg_type=header['msg_type'],
                seq=header['seq'],
                payload=payload
            )
            
            self._responses.append(response)
            if self._on_response is not None:
                self._on_response(response)
        except ValueError as e:
            logging.warning(f"Apparatus: Invalid frame ({e})")
        except Exception as e:
            logging.warning(f"Apparatus: Frame processing error: {e}")

    def get_responses(self):
        """Get all responses received so far."""
        return self._responses.copy()
    
    def get_latest_response(self):
        """Get the most recent response or None."""
        if self._responses:
            return self._responses[-1]
        else:
            return None
    
    def get_number_of_responses(self):
        """Get the number of responses received."""
        return len(self._responses)

    def clear_responses(self):
        """Clear all stored responses."""
        self._responses.clear()

    def reset_clock(self):
        """Reset the internal timestamp clock."""
        self._clock.reset()

    def get_clock_time(self):
        """Return the current time on the internal timestamp clock."""
        return self._clock.getTime()


class ApparatusDevice(BaseResponseDevice, aliases=["apparatus"]):
    """
    Apparatus hardware object to interface with a apparatus response device.
    
    Communicates with ESP32-based apparatus using binary protocol with COBS framing.

    Attributes
    ----------
    listeners : list[psychopy.hardware.listeners.BaseListener]
        List of listeners to send responses to
    responses : list[ApparatusResponse]
        List of responses received by this device object
    muteOutsidePsychopy : bool
        If True, then mute any responses gathered when the PsychoPy window is not in focus
    """
    responseClass = ApparatusResponse

    @staticmethod
    def _format_transport_log(event: str, **fields) -> str:
        """Build a human-readable transport log line."""
        event_labels = {
            'tx_send':    'TX',
            'ack':        'ACK',
            'nack':       'NACK',
            'tx_skipped': 'SKIP',
            'tx_error':   'ERR',
            'timeout':    'TIMEOUT',
        }
        label = event_labels.get(event, event.upper())
        parts = ['APP', 'serial', label]
        if 'seq' in fields:
            parts.append(f"#{fields['seq']}")
        if 'cmd' in fields:
            cmd = str(fields['cmd'])
            parts.append(cmd[4:] if cmd.startswith('CMD_') else cmd)
        if 'payload_len' in fields:
            parts.append(f"{fields['payload_len']}B")
        if 'dst' in fields:
            parts.append(str(fields['dst']))
        if 'rtt_ms' in fields:
            parts.append(f"rtt={fields['rtt_ms']}ms")
        skip = {'seq', 'cmd', 'payload_len', 'dst', 'rtt_ms', 'expect_ack'}
        for key, value in fields.items():
            if key not in skip:
                if isinstance(value, bool):
                    value = int(value)
                parts.append(f"{key}={value}")
        return '  '.join(parts)

    def __init__(self, port, baudrate=921600, simulate=False, debug=False, ack_timeout=5.0,
                 startup_delay=4.0, **kwargs):
        """
        Initialize the ApparatusDevice.

        Parameters
        ----------
        port : str
            Serial port to which the apparatus is connected (e.g., 'COM6' on Windows).
        baudrate : int
            Serial communication baud rate (default: 921600).
        simulate : bool
            If True, simulate the device without actual hardware connection.
        debug : bool
            If True, enable debug logging.
        ack_timeout : float
            Timeout in seconds for waiting for ACK/NACK responses (default: 5.0).
        startup_delay : float
            Delay after opening the serial port before sending commands. Gives the
            ESP32 time to reboot after port-open auto-reset and lets us flush any
            boot-time serial garbage before protocol traffic starts.
        """
        super().__init__(**kwargs)
        self._port = port
        self._baudrate = baudrate
        self._simulate = simulate
        self._debug = debug
        self._ack_timeout = ack_timeout
        self._startup_delay = startup_delay

        self._reader_thread = None
        self._protocol = None
        self._seq_counter = 1
        self._pending_ack_info = {}
        self._ack_tracking_lock = Lock()
        
        # Command pacing (seconds) to avoid overrunning the serial link/firmware.
        # Use near-immediate pacing for LED/force/reed to minimize experiment timing skew.
        self._last_send_time = time.perf_counter()
        self._rate_limit_interval = 0.02
        self._rate_limit_led_interval = 0.0
        self._rate_limit_force_interval = 0.0
        self._rate_limit_magnet_interval = 0.0
        self._rate_limit_reed_interval = 0.0

        if not self._simulate:
            self._com = Serial(port, baudrate=baudrate, timeout=None)

            if not self._com.is_open:
                raise RuntimeError(
                    f"Could not open serial port {port} for Apparatus device! "
                    "Try restarting and reconnecting the device."
                )

            # Many ESP32 boards auto-reset when the serial port opens. Wait for the
            # firmware to come back, then drop any boot-time bytes so the binary
            # protocol starts on a clean frame boundary.
            if self._startup_delay > 0:
                time.sleep(self._startup_delay)
            self._com.reset_input_buffer()
            self._com.reset_output_buffer()

            # Start threaded reader only after the port is settled and buffers are clean.
            thread = ReaderThread(self._com, ApparatusProtocol)
            thread.start()
            self._reader_thread, self._protocol = thread.connect()
            self._protocol.clear_responses()
            self._protocol._on_response = self._handle_protocol_response
             
            if self._debug:
                logging.info(f"Apparatus device initialized on {port} at {baudrate} baud")

    def _connection_failed(self) -> bool:
        """Check whether the background serial reader has already failed."""
        return (
            not self._simulate and
            self._protocol is not None and
            getattr(self._protocol, "_connection_error", None) is not None
        )

    def __del__(self):
        """Clean up serial connection on deletion."""
        if not self._simulate and self._reader_thread:
            self._reader_thread.close()

    @property
    def rateLimitInterval(self) -> float:
        """Get the rate limit interval (in seconds) for sending commands."""
        return self._rate_limit_interval
    
    @rateLimitInterval.setter
    def rateLimitInterval(self, value: float):
        """Set the rate limit interval (in seconds) for sending commands."""
        self._rate_limit_interval = value

    def _get_rate_limit_interval_for_command(self, msg_type: int) -> float:
        """Return per-command pacing interval in seconds."""
        if msg_type in (CMD_LED_SET_N, CMD_LED_SHOW):
            return self._rate_limit_led_interval
        if msg_type in (CMD_FORCE_START, CMD_FORCE_STOP):
            return self._rate_limit_force_interval
        if msg_type == CMD_MAGNET:
            return self._rate_limit_magnet_interval
        if msg_type in (CMD_REED_START, CMD_REED_STOP):
            return self._rate_limit_reed_interval
        return self._rate_limit_interval

    def _get_next_seq(self) -> int:
        """Get the next sequence number for a command."""
        seq = self._seq_counter
        self._seq_counter += 1
        if self._seq_counter > 0xFFFFFFFF:  # 32-bit wrap around
            self._seq_counter = 1
        return seq

    @staticmethod
    def _msg_type_name(msg_type: int) -> str:
        """Return a readable protocol command name for logging."""
        msg_names = {
            CMD_LED_SET_N: 'CMD_LED_SET_N',
            CMD_LED_SHOW: 'CMD_LED_SHOW',
            CMD_HOLE_START: 'CMD_HOLE_START',
            CMD_HOLE_STOP: 'CMD_HOLE_STOP',
            CMD_REED_START: 'CMD_REED_START',
            CMD_REED_STOP: 'CMD_REED_STOP',
            CMD_FORCE_START: 'CMD_FORCE_START',
            CMD_FORCE_STOP: 'CMD_FORCE_STOP',
            CMD_MAGNET: 'CMD_MAGNET',
        }
        return msg_names.get(msg_type, f'0x{msg_type:02X}')

    def _handle_protocol_response(self, response: ApparatusResponse):
        """Handle parsed responses as they arrive (reader-thread callback)."""
        if response.msg_type not in (MSG_ACK, MSG_NACK):
            return

        with self._ack_tracking_lock:
            ack_info = self._pending_ack_info.pop(response.seq, None)

        rtt_ms = None
        cmd_name = 'unknown'
        if ack_info is not None:
            sent_time = ack_info['sent_monotonic']
            cmd_name = ack_info['msg_name']
            rtt_ms = (time.perf_counter() - sent_time) * 1000.0

        if response.is_ack():
            if rtt_ms is not None:
                logging.info(self._format_transport_log(
                    'ack', seq=response.seq, cmd=cmd_name, rtt_ms=f"{rtt_ms:.1f}"
                ))
            else:
                logging.info(self._format_transport_log(
                    'ack', seq=response.seq, cmd=cmd_name, rtt_ms='unknown'
                ))
            return

        error_code = response.get_error_code()
        error_names = {
            ERR_BAD_LEN: 'BAD_LEN',
            ERR_BAD_MSG: 'BAD_MSG',
            ERR_BAD_PAYLOAD: 'BAD_PAYLOAD'
        }
        error_name = error_names.get(error_code, f'UNKNOWN({error_code})')
        if rtt_ms is not None:
            logging.warning(self._format_transport_log(
                'nack', seq=response.seq, cmd=cmd_name, error=error_name, rtt_ms=f"{rtt_ms:.1f}"
            ))
        else:
            logging.warning(self._format_transport_log(
                'nack', seq=response.seq, cmd=cmd_name, error=error_name, rtt_ms='unknown'
            ))

    def _send_message(self, msg_type: int, payload: bytes = b'', dst: int = ADDR_CLIENT, expect_ack: bool = True) -> int:
        """
        Send a message to the apparatus device.
        
        Parameters
        ----------
        msg_type : int
            Message type identifier
        payload : bytes
            Message payload
        dst : int
            Destination address (ADDR_CLIENT or ADDR_SERVER)
        expect_ack : bool
            Whether to expect an ACK response
            
        Returns
        -------
        int
            Sequence number of the sent message
        """
        seq = self._get_next_seq()

        if not self._simulate:
            if self._connection_failed():
                logging.warning(self._format_transport_log(
                    'tx_skipped', seq=seq, reason='connection_lost'
                ))
                return seq
            interval = self._get_rate_limit_interval_for_command(msg_type)
            now = time.perf_counter()
            elapsed = now - self._last_send_time
            if elapsed < interval:
                time.sleep(interval - elapsed)
         
        # Build and encode message
        raw_msg = build_message(msg_type, seq, payload, dst=dst)
        encoded = cobs_encode(raw_msg)
         
        if not self._simulate:
            try:
                self._reader_thread.write(encoded)
                self._last_send_time = time.perf_counter()
                if expect_ack:
                    with self._ack_tracking_lock:
                        self._pending_ack_info[seq] = {
                            'sent_monotonic': self._last_send_time,
                            'msg_name': self._msg_type_name(msg_type),
                        }
            except (SerialException, SerialTimeoutException, OSError) as exc:
                if self._protocol is not None:
                    self._protocol._connection_error = exc
                logging.warning(self._format_transport_log(
                    'tx_error', seq=seq, cmd=self._msg_type_name(msg_type), error=exc
                ))
                return seq

        msg_name = self._msg_type_name(msg_type)
        dst_name = 'CLIENT' if dst == ADDR_CLIENT else 'SERVER'
        logging.info(self._format_transport_log(
            'tx_send', seq=seq, cmd=msg_name, dst=dst_name,
            payload_len=len(payload), expect_ack=expect_ack
        ))
        
        return seq

    def _wait_for_ack(self, expected_seq: int, timeout: float = None) -> bool:
        """
        Wait for ACK or NACK response matching the expected sequence number.
        
        Parameters
        ----------
        expected_seq : int
            Expected sequence number
        timeout : float, optional
            Timeout in seconds (uses self._ack_timeout if None)
            
        Returns
        -------
        bool
            True if ACK received, False if NACK or timeout
        """
        if self._simulate:
            return True
        
        if timeout is None:
            timeout = self._ack_timeout
        
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            if self._connection_failed():
                logging.warning(self._format_transport_log(
                    'wait_failed', seq=expected_seq, reason='connection_lost'
                ))
                return False
            responses = self._protocol.get_responses()
            
            # Look for response with matching sequence number
            for response in responses:
                if response.seq == expected_seq and response.msg_type in (MSG_ACK, MSG_NACK):
                    # Remove this response from the queue
                    self._protocol._responses.remove(response)
                    
                    if response.is_ack():
                        return True
                    else:
                        return False
            
            time.sleep(0.001)  # Small sleep to avoid busy-waiting
        
        logging.warning(self._format_transport_log(
            'wait_timeout', seq=expected_seq, timeout_s=timeout
        ))
        return False

    # ===== LED Control Methods =====

    def setLedColors(self, holes: list[int], colors, show: bool = True, wait_ack: bool = False) -> bool:
        """
        Set LED colors for specified holes.
        
        Automatically chooses the most efficient payload format:
        - Format A if all holes have the same color (more efficient)
        - Format B if holes have different colors
        
        Parameters
        ----------
        holes : list[int]
            List of hole numbers (0-20)
        colors : tuple or list
            Either a single (r, g, b) tuple OR list of (r, g, b) tuples (one per hole)
        show : bool
            If True, automatically send LED_SHOW command after setting colors
        wait_ack : bool
            If True, wait for ACK before returning
            
        Returns
        -------
        bool
            True if successful (or if wait_ack=False), False if NACK or timeout
        """
        if not holes:
            return True
        
        # Build payload
        payload = encode_led_payload_auto(holes, colors)
        
        # Send command
        seq = self._send_message(CMD_LED_SET_N, payload)
        
        # Wait for ACK if requested
        if wait_ack:
            success = self._wait_for_ack(seq)
            if not success:
                return False
        
        # Send show command if requested
        if show:
            return self.showLeds(wait_ack=wait_ack)
        
        return True

    def showLeds(self, wait_ack: bool = False) -> bool:
        """
        Update LED strip to display the colors set by setLedColors.
        
        Parameters
        ----------
        wait_ack : bool
            If True, wait for ACK before returning
            
        Returns
        -------
        bool
            True if successful (or if wait_ack=False), False if NACK or timeout
        """
        seq = self._send_message(CMD_LED_SHOW, b'')
        
        if wait_ack:
            return self._wait_for_ack(seq)
        
        return True

    def clearLeds(self, wait_ack: bool = False) -> bool:
        """
        Turn off all LEDs (convenience method).
        
        Parameters
        ----------
        wait_ack : bool
            If True, wait for ACK before returning
            
        Returns
        -------
        bool
            True if successful
        """
        # Set all 21 holes to black (0, 0, 0)
        holes = list(range(21))
        return self.setLedColors(holes, (0, 0, 0), show=True, wait_ack=wait_ack)

    # ===== Force Measurement Methods =====

    def startForceMeasurement(self, rate_hz: float, dynamometer: str, wait_ack: bool = False) -> bool:
        """
        Start streaming force measurements from handgrip dynamometer(s).
        
        The server will continuously measure and transmit force data at the specified rate
        until stopForceMeasurement() is called.
        
        Parameters
        ----------
        rate_hz : float
            Sampling rate in Hz (e.g., 100 for 100 Hz)
        dynamometer : str
            Dynamometer selector:
            - 'white': Right/white dynamometer only
            - 'blue': Left/blue dynamometer only
            - 'both': Both dynamometers
        wait_ack : bool
            If True, wait for ACK before returning
            
        Returns
        -------
        bool
            True if successful (or if wait_ack=False), False if NACK or timeout
        """
        payload = encode_force_start_payload(rate_hz, dynamometer)
        seq = self._send_message(CMD_FORCE_START, payload, dst=ADDR_SERVER)
        
        if wait_ack:
            return self._wait_for_ack(seq)
        
        return True

    def stopForceMeasurement(self, wait_ack: bool = False) -> bool:
        """
        Stop streaming force measurements.
        
        The server will stop measuring and send a final ACK.
        
        Parameters
        ----------
        wait_ack : bool
            If True, wait for ACK before returning
            
        Returns
        -------
        bool
            True if successful (or if wait_ack=False), False if NACK or timeout
        """
        seq = self._send_message(CMD_FORCE_STOP, b'', dst=ADDR_SERVER)
        
        if wait_ack:
            return self._wait_for_ack(seq)
        
        return True

    # ===== Magnet Control Methods =====

    def setMagnet(
        self, channel: str, state: bool, wait_ack: bool = False,
    ) -> bool:
        """Set the right, left, or both dynamometer magnets."""
        payload = encode_magnet_payload(channel, state)
        seq = self._send_message(CMD_MAGNET, payload, dst=ADDR_SERVER)

        if wait_ack:
            return self._wait_for_ack(seq)

        return True

    def startReedMeasurement(self, rate_hz: float, wait_ack: bool = False) -> bool:
        """
        Start streaming reed sensor measurements from the client.
        
        The client will sample reed switches at the specified rate and send DATA_REED
        messages only when the state changes (at least one hole plugged/unplugged).
        
        Parameters
        ----------
        rate_hz : float
            Sampling rate in Hz (e.g., 100 for 100 Hz)
        wait_ack : bool
            If True, wait for ACK before returning
            
        Returns
        -------
        bool
            True if successful (or if wait_ack=False), False if NACK or timeout
        """
        payload = encode_reed_start_payload(rate_hz)
        seq = self._send_message(CMD_REED_START, payload, dst=ADDR_CLIENT)
        
        if wait_ack:
            return self._wait_for_ack(seq)
        
        return True

    def stopReedMeasurement(self, wait_ack: bool = False) -> bool:
        """
        Stop streaming reed sensor measurements.
        
        The client will stop monitoring reed switches and send a final ACK.
        
        Parameters
        ----------
        wait_ack : bool
            If True, wait for ACK before returning
            
        Returns
        -------
        bool
            True if successful (or if wait_ack=False), False if NACK or timeout
        """
        seq = self._send_message(CMD_REED_STOP, b'', dst=ADDR_CLIENT)
        
        if wait_ack:
            return self._wait_for_ack(seq)
        
        return True

    # ===== Response Management =====

    def getResponses(self) -> list[ApparatusResponse]:
        """
        Get the list of responses received by the device.

        Returns
        -------
        list[ApparatusResponse]
            List of responses received.
        """
        if self._simulate:
            return []
        else:
            return self._protocol.get_responses()
        
    def getLatestResponse(self) -> ApparatusResponse:
        """
        Get the latest response received by the device or None if there are no responses.

        Returns
        -------
        ApparatusResponse
            The latest response received.
        """
        return self._protocol.get_latest_response()

    def getNumberOfResponses(self) -> int:
        """
        Get the number of responses received by the device.

        Returns
        -------
        int
            Number of responses received.
        """
        if self._simulate:
            return 0
        else:
            return self._protocol.get_number_of_responses()
        
    def clearResponses(self):
        """
        Clear the list of responses received by the device.
        """
        if not self._simulate:
            self._protocol.clear_responses()

    def resetClock(self):
        """
        Reset the internal clock of the device.
        """
        if not self._simulate:
            self._protocol.reset_clock()

    def getClockTime(self) -> float:
        """
        Return the current time on the device's internal timestamp clock.

        This clock is the same one used to timestamp responses (``response.t``),
        so values are directly comparable to ``reedTimes`` / ``forceTimes``.
        """
        if not self._simulate and self._protocol is not None:
            return self._protocol.get_clock_time()
        return 0.0

    def isSameDevice(self, other) -> bool:
        """
        Determine whether this object represents the same physical device as a given other object.

        Parameters
        ----------
        other : ApparatusDevice, dict
            Other device object to compare against, or a dict of params (which must include `port` as key).

        Returns
        -------
        bool
            True if the two objects represent the same physical device
        """
        if isinstance(other, ApparatusDevice):
            return self._port == other._port
        elif isinstance(other, dict):
            return self._port == other.get('port')
        return False
    
    @staticmethod
    def getAvailableDevices():
        return [{
            'deviceName': "Apparatus",
            'deviceClass': "psychopy.hardware.ApparatusDevice",
        }]
