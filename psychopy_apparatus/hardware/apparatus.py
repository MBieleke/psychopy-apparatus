from psychopy.tools.attributetools import AttributeGetSetMixin
from psychopy import logging, core
from psychopy.constants import NOT_STARTED, STARTED, FINISHED
from psychopy.hardware import DeviceManager
from psychopy.colors import Color
from dataclasses import dataclass
import time

from psychopy_apparatus.hardware.apparatusDevice import ApparatusResponse
from psychopy_apparatus.utils.protocol import DATA_FORCE, DATA_REED


@dataclass(frozen=True)
class MagnetSettings:
    """Shared thresholds and tolerances for one magnet controller."""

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
            raise ValueError("Tolerance duration must be zero or greater.")
        if (
            self.use_lower
            and self.use_upper
            and self.lower_threshold >= self.upper_threshold
        ):
            raise ValueError("Lower threshold must be smaller than upper threshold.")


@dataclass(frozen=True)
class MagnetSnapshot:
    """Result of evaluating one force value against a magnet controller."""

    force: float
    within_range: bool
    magnet_on: bool
    pending_target: bool | None
    pending_remaining_ms: float
    transition: str | None


class MagnetToleranceController:
    """Evaluate force thresholds, hysteresis, and transition delay."""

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


def _format_component_log(component: str, action: str, status: str, **fields) -> str:
    """Build a human-readable component log line."""
    parts = ['APP', component.upper(), action, status]
    if 'rate_hz' in fields:
        parts.append(f"rate={fields['rate_hz']}Hz")
    if 'dynamometer' in fields:
        parts.append(f"dyn={fields['dynamometer']}")
    if 'hole_count' in fields:
        parts.append(f"holes={fields['hole_count']}")
    skip = {'rate_hz', 'dynamometer', 'hole_count', 'holes', 'wait_ack'}
    for key, value in fields.items():
        if key not in skip:
            if isinstance(value, bool):
                value = int(value)
            parts.append(f"{key}={value}")
    return '  '.join(parts)


def _parse_holes(holes_spec):
    """
    Convert hole specification to list of hole indices (internal helper).
    
    Automatically handles keywords and explicit values transparently.
    
    Parameters
    ----------
    holes_spec : str, int, or list
        Hole specification:
        - Keyword string: 'all' (0-20), 'inner' (0-7), 'outer' (8-20), 'none'
        - Single integer: 0, 5, etc.
        - List of integers: [0, 1, 2]
        
    Returns
    -------
    list[int]
        List of hole indices
    """
    # Check for common mistake: passing Python's built-in all() function
    if callable(holes_spec):
        raise TypeError(
            "holes_spec appears to be a function (did you forget quotes?). "
            "Use 'all' (string) instead of all (built-in function). "
            "Valid values: 'all', 'inner', 'outer', 'none', integer, or list."
        )
    
    if isinstance(holes_spec, str):
        if holes_spec == 'all':
            return list(range(21))  # Holes 0-20
        elif holes_spec == 'none':
            return []
        elif holes_spec == 'inner':
            return list(range(8))  # Holes 0-7
        elif holes_spec == 'outer':
            return list(range(8, 21))  # Holes 8-20
        else:
            raise ValueError(f"Unknown hole keyword: '{holes_spec}'. Use 'all', 'inner', 'outer', 'none', or explicit hole number(s).")
    elif isinstance(holes_spec, int):
        return [holes_spec]
    else:
        # Assume it's an iterable (list, tuple, etc.)
        try:
            return list(holes_spec)
        except TypeError:
            raise TypeError(
                f"Invalid holes_spec type: {type(holes_spec).__name__}. "
                "Expected: 'all'/'inner'/'outer'/'none' (string), integer, or list of integers."
            )


def _parse_colors(color_spec, holes_spec=None):
    """
    Convert color specification to Color object(s) (internal helper).
    
    Handles single colors (applied to all holes) and multiple colors (one per hole).
    
    Parameters
    ----------
    color_spec : str, list, Color, or list of those
        Color specification:
        - String: 'red', 'blue', etc.
        - List/tuple: [1, 0, 0] or (255, 0, 0) in RGB format
        - Color object: psychopy.colors.Color instance
        - List of above: ['red', [0, 1, 0], Color(...)] for multiple colors
    holes_spec : str, int, or list, optional
        Holes specification (required if color_spec is a list of colors):
        - Keyword: 'all' (0-20), 'inner' (0-7), 'outer' (8-20), 'none'
        - Single hole: 0, 5
        - Multiple holes: [0, 1, 2]
        
    Returns
    -------
    Color or dict
        - Single Color object if color_spec is a single color
        - Dict mapping hole indices to Color objects if color_spec is multiple colors
    """
    # Helper to convert any color spec to Color object
    def _to_color(color_val):
        if isinstance(color_val, Color):
            return color_val
        elif isinstance(color_val, str):
            return Color(color_val, space='rgb')
        elif isinstance(color_val, (list, tuple)):
            # Assume RGB format (0-1 or 0-255)
            return Color(color_val, space='rgb255')
        else:
            raise TypeError(
                f"Invalid color type: {type(color_val).__name__}. "
                "Expected: string ('red'), RGB list/tuple ([1,0,0]), or Color object."
            )
    
    # Check if we have multiple colors (list of lists/tuples or list of strings)
    is_multiple_colors = (
        isinstance(color_spec, (list, tuple)) and
        len(color_spec) > 0 and
        (isinstance(color_spec[0], (list, tuple, str)) or isinstance(color_spec[0], Color))
    )
    
    if is_multiple_colors:
        # Multiple colors per hole - need holes_spec
        if holes_spec is None:
            raise ValueError(
                "holes_spec must be provided when using multiple colors. "
                "Number of colors must match number of holes."
            )
        
        # Parse holes and create mapping
        holes_list = _parse_holes(holes_spec)
        
        if len(holes_list) != len(color_spec):
            raise ValueError(
                f"Number of holes ({len(holes_list)}) does not match number of colors ({len(color_spec)}). "
                "Each hole must have exactly one color."
            )
        
        # Build dict mapping holes to Color objects
        color_dict = {}
        for hole, color_val in zip(holes_list, color_spec):
            color_dict[hole] = _to_color(color_val)
        
        return color_dict
    else:
        # Single color for all holes
        return _to_color(color_spec)


class Apparatus(AttributeGetSetMixin):
    """
    A class representing a Apparatus device.
    """

    def __init__(self, deviceName=None):
        if deviceName == "" or deviceName is None:
            # Try to get the first available apparatus device
            candidates = DeviceManager.getInitialisedDeviceNames('psychopy.hardware.ApparatusDevice')
            if candidates:
                deviceName = candidates[0]
                logging.info(f"No device name provided. Using the first available Apparatus device: '{deviceName}'")
            else:
                raise ValueError("No Apparatus device name provided and no initialized Apparatus devices found in DeviceManager.")
        elif deviceName not in DeviceManager.devices:
            raise ValueError(f"Device '{deviceName}' not found in DeviceManager. Make sure to create it first and assign it in the component.")
        
        self._device = DeviceManager.getDevice(deviceName)
        self.status = NOT_STARTED

        self.times = []
        self.responses = []
        
        # Human-readable force data (for data output)
        self.whiteForceValues = []  # List of white force samples
        self.blueForceValues = []   # List of blue force samples
        self.whiteForceRawCountValues = []  # List of white raw ADC samples
        self.blueForceRawCountValues = []   # List of blue raw ADC samples
        self.whiteForceTimestamps = []  # Timestamps for white force samples
        self.blueForceTimestamps = []   # Timestamps for blue force samples
        self.whiteForceRawCountTimestamps = []  # Timestamps for white raw ADC samples
        self.blueForceRawCountTimestamps = []   # Timestamps for blue raw ADC samples

        self.whiteForce = 0
        self.blueForce = 0
        self.whiteForceRawCounts = None
        self.blueForceRawCounts = None
        self.maxWhiteForce = 0
        self.maxBlueForce = 0
        self.forceRows = []
        self._force_pending_white = None
        self._force_pending_blue = None
        self._force_device_mode = 'both'

        # Force measurement state
        self._force_measuring = False
        self._force_start_response_count = 0

        # Magnet control state. White/right force controls the right magnet;
        # blue/left force controls the left magnet. Both sides share settings.
        self._magnet_controllers = {}
        self._magnet_force_source = None
        self._magnet_force_timeout = 2.5
        self._magnet_last_source_tokens = {0: None, 1: None}
        self._magnet_last_sample_at = {0: None, 1: None}
        self._magnet_failsafe_sent = {0: False, 1: False}
        self._magnet_controlling = False
        self.rightMagnet = False
        self.leftMagnet = False
        self.rightWithinRange = False
        self.leftWithinRange = False
        self.rightMagnetPending = None
        self.leftMagnetPending = None
        self.rightMagnetTransitions = []
        self.leftMagnetTransitions = []
        
        # Reed sensor data (for data output)
        self.reedTimes = []  # List of event timestamps
        self.reedHoles = []  # List of hole numbers (parallel to reedTimes)
        self.reedActions = []  # List of actions: 1=insert, 0=remove (parallel to reedTimes)
        self.reedSummary = []  # Per-hole summary: [{'hole': h, 'insertions': n, 'removals': m, 'duration': s}, ...]
        self.reedCurrentStates = {}  # Live state per monitored hole: {hole: 0/1}
        self.reedActiveHoles = []  # Live list of holes that are currently inserted/closed
        self.reedNewInsertions = []  # Holes that changed to inserted in the latest update
        self.reedNewRemovals = []  # Holes that changed to removed in the latest update
        self.reedLatestEvent = None  # Most recent transition: {'time': t, 'hole': h, 'action': 0/1}
        self.reedMeasurementStart = None  # Absolute time when measurement started (core.getTime())
        self.reedFrameTimes = []  # Per-frame timestamps for reed snapshots
        self.reedFrameStates = []  # Per-frame snapshots of reedCurrentStates
        self.reedFrameActiveHoles = []  # Per-frame snapshots of reedActiveHoles
        
        # Reed measurement state (internal tracking)
        self._reed_measuring = False
        self._reed_monitored_holes = []  # Which holes to monitor
        self._reed_start_response_count = 0
        self._reed_last_states = {}  # Last known state per hole (0 or 1)
        self._reed_last_timestamp = None  # Timestamp of last state change
        self._reed_insertion_counts = {}  # Count of insertions per hole
        self._reed_removal_counts = {}  # Count of removals per hole
        self._reed_active_durations = {}  # Total active time per hole
        self._reed_last_insert_time = {}  # When each hole was last inserted (for duration calc)  # Last update timestamp

    def setLights(self, holes, color, wait_ack: bool = False) -> bool:
        """
        Set color(s) for specified holes.
        
        Parameters
        ----------
        holes : str, int, or list[int]
            Holes to control
        color : Color, str, list, or list of those
            Single color or list of colors (one per hole)
        wait_ack : bool
            If True, wait for device ACK before returning.
        """
        holes_list = _parse_holes(holes)
        if not holes_list:
            return True
        
        parsed_colors = _parse_colors(color, holes)
        
        if isinstance(parsed_colors, dict):
            # Multiple colors
            color_tuples = [tuple(int(parsed_colors[h].rgb255[i].item()) for i in range(3)) for h in holes_list]
        else:
            # Single color
            color_tuples = tuple(int(c.item()) for c in parsed_colors.rgb255)

        success = self._device.setLedColors(holes_list, color_tuples, show=True, wait_ack=wait_ack)
        if success:
            status = 'ack' if wait_ack else 'sent'
            logging.info(_format_component_log(
                'led', 'set', status,
                wait_ack=wait_ack,
                holes=holes_list,
                hole_count=len(holes_list),
            ))
        else:
            logging.error(_format_component_log(
                'led', 'set', 'error',
                wait_ack=wait_ack,
                holes=holes_list,
                hole_count=len(holes_list),
            ))
        return success

    def turnOffLights(self, holes, wait_ack: bool = False) -> bool:
        """
        Turn off the lights for specific holes on the apparatus.
        
        Parameters
        ----------
        holes : str, int, or list[int]
            Holes to turn off:
            - Keyword: 'all' (0-20), 'inner' (0-7), 'outer' (8-20), 'none'
            - Single hole: 0, 5
            - Multiple holes: [0, 1, 2]
        wait_ack : bool
            If True, wait for device ACK before returning.
        """
        holes_list = _parse_holes(holes)
        if not holes_list:
            return True
        success = self._device.setLedColors(holes_list, (0, 0, 0), show=True, wait_ack=wait_ack)
        if success:
            status = 'ack' if wait_ack else 'sent'
            logging.info(_format_component_log(
                'led', 'off', status,
                wait_ack=wait_ack,
                holes=holes_list,
                hole_count=len(holes_list),
            ))
        else:
            logging.error(_format_component_log(
                'led', 'off', 'error',
                wait_ack=wait_ack,
                holes=holes_list,
                hole_count=len(holes_list),
            ))
        return success

    # ===== Magnet control =====

    def setMagnet(
        self, channel: str, state: bool, wait_ack: bool = False,
    ) -> bool:
        """Set a dynamometer magnet through the shared ApparatusDevice."""
        success = self._device.setMagnet(channel, state, wait_ack=wait_ack)
        status = 'ack' if wait_ack and success else 'sent' if success else 'error'
        log = logging.info if success else logging.error
        log(_format_component_log(
            'magnet', 'set', status,
            channel=channel,
            state=state,
            wait_ack=wait_ack,
        ))
        return success

    def startMagnetControl(
        self,
        settings: MagnetSettings,
        forceSource=None,
        forceTimeout: float = 2.5,
        wait_ack: bool = False,
    ) -> bool:
        """Start two-channel threshold control using an existing force source."""
        settings.validate()
        if forceTimeout <= 0:
            raise ValueError("Force timeout must be greater than zero.")
        if (
            forceSource is not None
            and getattr(forceSource, '_force_device_mode', 'both') != 'both'
        ):
            raise ValueError("Magnet control requires a Force source in 'both' mode.")

        self._magnet_force_source = forceSource
        self._magnet_force_timeout = float(forceTimeout)
        self._magnet_controllers = {
            0: MagnetToleranceController(settings),
            1: MagnetToleranceController(settings),
        }
        self._magnet_last_source_tokens = {0: None, 1: None}
        self._magnet_last_sample_at = {0: None, 1: None}
        self._magnet_failsafe_sent = {0: False, 1: False}
        self.rightMagnet = False
        self.leftMagnet = False
        self.rightWithinRange = False
        self.leftWithinRange = False
        self.rightMagnetPending = None
        self.leftMagnetPending = None
        self.rightMagnetTransitions = []
        self.leftMagnetTransitions = []

        success = self.setMagnet('both', False, wait_ack=wait_ack)
        self._magnet_controlling = success
        if success:
            self.status = STARTED
        return success

    def updateMagnetControl(
        self,
        whiteForce=None,
        blueForce=None,
        whiteSampleTime=None,
        blueSampleTime=None,
        now=None,
    ) -> dict[int, MagnetSnapshot]:
        """Update both magnet controllers from a Force source or explicit values."""
        if not self._magnet_controlling:
            return {}
        if now is None:
            now = time.monotonic()

        source = self._magnet_force_source
        if source is not None:
            whiteForce = source.whiteForce
            blueForce = source.blueForce
            whiteSampleTime = (
                source.whiteForceTimestamps[-1]
                if source.whiteForceTimestamps else None
            )
            blueSampleTime = (
                source.blueForceTimestamps[-1]
                if source.blueForceTimestamps else None
            )

        values = {0: whiteForce, 1: blueForce}
        source_tokens = {0: whiteSampleTime, 1: blueSampleTime}
        snapshots = {}

        for device_id, controller in self._magnet_controllers.items():
            token = source_tokens[device_id]
            if token is not None and token != self._magnet_last_source_tokens[device_id]:
                self._magnet_last_source_tokens[device_id] = token
                self._magnet_last_sample_at[device_id] = now
                self._magnet_failsafe_sent[device_id] = False

            sample_at = self._magnet_last_sample_at[device_id]
            channel = 'right' if device_id == 0 else 'left'
            stale = sample_at is None or now - sample_at > self._magnet_force_timeout
            if stale:
                if not self._magnet_failsafe_sent[device_id]:
                    self.setMagnet(channel, False)
                    self._magnet_failsafe_sent[device_id] = True
                controller.reset()
                if device_id == 0:
                    self.rightMagnet = False
                    self.rightWithinRange = False
                    self.rightMagnetPending = None
                else:
                    self.leftMagnet = False
                    self.leftWithinRange = False
                    self.leftMagnetPending = None
                continue

            snapshot = controller.update(float(values[device_id]), now)
            snapshots[device_id] = snapshot
            if device_id == 0:
                self.rightMagnet = snapshot.magnet_on
                self.rightWithinRange = snapshot.within_range
                self.rightMagnetPending = snapshot.pending_target
                transitions = self.rightMagnetTransitions
            else:
                self.leftMagnet = snapshot.magnet_on
                self.leftWithinRange = snapshot.within_range
                self.leftMagnetPending = snapshot.pending_target
                transitions = self.leftMagnetTransitions

            if snapshot.transition is not None:
                self.setMagnet(channel, snapshot.magnet_on)
                transitions.append({
                    'time': now,
                    'force': snapshot.force,
                    'transition': snapshot.transition,
                    'state': snapshot.magnet_on,
                })

        return snapshots

    def stopMagnetControl(self, wait_ack: bool = False) -> bool:
        """Stop threshold control and leave both magnets de-energized."""
        success = self.setMagnet('both', False, wait_ack=wait_ack)
        for controller in self._magnet_controllers.values():
            controller.reset()
        self._magnet_controlling = False
        self.rightMagnet = False
        self.leftMagnet = False
        self.rightMagnetPending = None
        self.leftMagnetPending = None
        self.status = FINISHED
        return success

    # ===== DORMANT: Motor control (not yet ported to new protocol) =====
    
    def moveMotor(self, speed):
        """
        Move the apparatus plate at a specified speed.
        
        NOTE: This method is dormant and not yet ported to the new protocol.

        Parameters
        ----------
        speed : int
            Speed value for the motor.
        """
        raise NotImplementedError("Motor control not yet ported to new protocol")

    def stopMotor(self):
        """
        Stop the apparatus plate motor.
        
        NOTE: This method is dormant and not yet ported to the new protocol.
        """
        raise NotImplementedError("Motor control not yet ported to new protocol")

    def home(self):
        """
        Move the apparatus plate to the home position.
        
        NOTE: This method is dormant and not yet ported to the new protocol.
        """
        raise NotImplementedError("Motor control not yet ported to new protocol")

    def configureHandDynamometer(self, mode, hysteresisTime, blueLowerHysteresis, blueUpperHysteresis, whiteLowerHysteresis, whiteUpperHysteresis):
        """
        Configure the hand dynamometer settings.
        
        NOTE: This method is dormant and not yet ported to the new protocol.

        Parameters
        ----------
        mode : str
            The mode of the hand dynamometer. Options are "disabled", "transmit", "magnets", "transmit+magnets".
        hysteresisTime : float
            Hysteresis time in seconds after which to release the magnets.
        blueLowerHysteresis : list[int]
            Lower hysteresis value for the blue meter.
        blueUpperHysteresis : list[int]
            Upper hysteresis value for the blue meter.
        whiteLowerHysteresis : list[int]
            Lower hysteresis value for the white meter.
        whiteUpperHysteresis : list[int]
            Upper hysteresis value for the white meter.
        """
        raise NotImplementedError("Hand dynamometer configuration not yet ported to new protocol")

    def startForceMeasurement(self, rate: float, dynamometer: str, wait_ack: bool = False) -> bool:
        """
        Start force measurement on the apparatus device.
        
        Begins streaming force data from the specified dynamometer(s) at the given rate.
        Force data will be collected in .times and .responses lists, and current/max force
        values will be updated in real-time.

        Parameters
        ----------
        rate : float
            Sampling rate in Hz (e.g., 100 for 100 Hz sampling).
        dynamometer : str
            Dynamometer selector:
            - 'white': Right/white dynamometer only
            - 'blue': Left/blue dynamometer only
            - 'both': Both dynamometers
        wait_ack : bool
            If True, wait for device ACK before returning.
            
        Returns
        -------
        bool
            True if measurement started successfully, False otherwise.
        """
        # Clear previous data
        self.times.clear()
        self.responses.clear()
        self.whiteForceValues.clear()
        self.blueForceValues.clear()
        self.whiteForceRawCountValues.clear()
        self.blueForceRawCountValues.clear()
        self.whiteForceTimestamps.clear()
        self.blueForceTimestamps.clear()
        self.whiteForceRawCountTimestamps.clear()
        self.blueForceRawCountTimestamps.clear()
        self.whiteForce = 0
        self.blueForce = 0
        self.whiteForceRawCounts = None
        self.blueForceRawCounts = None
        self.maxWhiteForce = 0
        self.maxBlueForce = 0
        self.forceRows.clear()
        self._force_pending_white = None
        self._force_pending_blue = None
        self._force_device_mode = dynamometer

        # Clear device responses to start fresh
        self._device.clearResponses()
        self._force_start_response_count = self._device.getNumberOfResponses()
        
        # Start measurement on device
        success = self._device.startForceMeasurement(rate, dynamometer, wait_ack=wait_ack)
        
        if success:
            self._force_measuring = True
            self.status = STARTED
            status = 'ack' if wait_ack else 'sent'
            logging.info(_format_component_log(
                'force', 'start', status,
                wait_ack=wait_ack,
                rate_hz=rate,
                dynamometer=dynamometer,
            ))
        else:
            logging.error(_format_component_log(
                'force', 'start', 'error',
                wait_ack=wait_ack,
                rate_hz=rate,
                dynamometer=dynamometer,
            ))
            
        return success

    def stopForceMeasurement(self, wait_ack: bool = False) -> bool:
        """
        Stop force measurement on the apparatus device.
        
        Stops the streaming of force data and finalizes the measurement session.
        
        Returns
        -------
        bool
            True if measurement stopped successfully, False otherwise.
        """
        if not self._force_measuring:
            logging.warning(_format_component_log(
                'force', 'stop', 'skipped',
                reason='not_running',
                wait_ack=wait_ack,
            ))
            return True
        
        # Collect any remaining responses before stopping
        self._collectForceResponses()
        self._flush_force_pending_row(allow_partial=True)
        
        # Stop measurement on device
        success = self._device.stopForceMeasurement(wait_ack=wait_ack)
        
        if success:
            self._force_measuring = False
            self.status = FINISHED
            status = 'ack' if wait_ack else 'sent'
            logging.info(_format_component_log(
                'force', 'stop', status,
                wait_ack=wait_ack,
                rows=len(self.forceRows),
            ))
        else:
            logging.error(_format_component_log(
                'force', 'stop', 'error',
                wait_ack=wait_ack,
                rows=len(self.forceRows),
            ))
            
        return success

    def _flush_force_pending_row(self, allow_partial: bool = False):
        """
        Emit the latest white/blue pair as a complete export row.

        If allow_partial is True, a missing side is filled from the latest
        known value so a final sample is not dropped on stop.
        """
        if self._force_pending_white is None and self._force_pending_blue is None:
            return

        white = self._force_pending_white
        blue = self._force_pending_blue

        if white is None and allow_partial:
            white = {
                'time': self.whiteForceTimestamps[-1] if self.whiteForceTimestamps else 0.0,
                'force': self.whiteForce,
                'raw_counts': self.whiteForceRawCounts,
            }
        if blue is None and allow_partial:
            blue = {
                'time': self.blueForceTimestamps[-1] if self.blueForceTimestamps else 0.0,
                'force': self.blueForce,
                'raw_counts': self.blueForceRawCounts,
            }

        if white is None or blue is None:
            return

        self.forceRows.append({
            'time': max(white['time'], blue['time']),
            'white_time': white['time'],
            'blue_time': blue['time'],
            'white_force': white['force'],
            'blue_force': blue['force'],
            'white_force_raw_counts': white['raw_counts'],
            'blue_force_raw_counts': blue['raw_counts'],
        })
        self._force_pending_white = None
        self._force_pending_blue = None

    def _collectForceResponses(self):
        """
        Collect force measurement responses from the device.
        
        This method should be called regularly (e.g., each frame) during measurement
        to retrieve new force data and update current/max force values.
        """
        if not self._force_measuring:
            return
        
        # Get all responses from device
        all_responses = self._device.getResponses()
        
        # Process only new responses (those received after measurement started)
        new_responses = all_responses[self._force_start_response_count:]
        
        for response in new_responses:
            # Only process force data responses
            if response.msg_type == DATA_FORCE:
                # Store response and timestamp
                self.times.append(response.t)
                self.responses.append(response)

                # Extract and store force values
                if response.whiteForce is not None:
                    # In 'both' mode: if white arrives again before blue was seen,
                    # the previous white would be silently overwritten — flush it
                    # as a partial row first so no sample is lost.
                    if self._force_device_mode == 'both' and self._force_pending_white is not None:
                        self._flush_force_pending_row(allow_partial=True)
                    self._force_pending_white = {
                        'time': response.t,
                        'force': response.whiteForce,
                        'raw_counts': response.whiteForceRawCounts,
                    }
                    self.whiteForce = response.whiteForce
                    self.whiteForceValues.append(response.whiteForce)
                    self.whiteForceTimestamps.append(response.t)
                    if response.whiteForce > self.maxWhiteForce:
                        self.maxWhiteForce = response.whiteForce
                if response.whiteForceRawCounts is not None:
                    self.whiteForceRawCounts = response.whiteForceRawCounts
                    self.whiteForceRawCountValues.append(response.whiteForceRawCounts)
                    self.whiteForceRawCountTimestamps.append(response.t)

                if response.blueForce is not None:
                    # Same burst-guard for blue arriving before white.
                    if self._force_device_mode == 'both' and self._force_pending_blue is not None:
                        self._flush_force_pending_row(allow_partial=True)
                    self._force_pending_blue = {
                        'time': response.t,
                        'force': response.blueForce,
                        'raw_counts': response.blueForceRawCounts,
                    }
                    self.blueForce = response.blueForce
                    self.blueForceValues.append(response.blueForce)
                    self.blueForceTimestamps.append(response.t)
                    if response.blueForce > self.maxBlueForce:
                        self.maxBlueForce = response.blueForce
                if response.blueForceRawCounts is not None:
                    self.blueForceRawCounts = response.blueForceRawCounts
                    self.blueForceRawCountValues.append(response.blueForceRawCounts)
                    self.blueForceRawCountTimestamps.append(response.t)

                # Flush strategy depends on device mode:
                # 'both'  — wait until both sides are ready, then emit one paired row.
                # single  — emit one row immediately per sample; the missing side is
                #           filled with the last known value (or zero on first sample).
                if self._force_device_mode == 'both':
                    if self._force_pending_white is not None and self._force_pending_blue is not None:
                        self._flush_force_pending_row()
                else:
                    self._flush_force_pending_row(allow_partial=True)
        
        # Update the response counter
        self._force_start_response_count = len(all_responses)

    def updateForceMeasurement(self):
        """
        Update force measurement data.
        
        Call this method regularly (e.g., each frame) during active measurement
        to collect new force data from the device.
        """
        self._collectForceResponses()

    def startReedMeasurement(self, rate: float, holes, wait_ack: bool = False) -> bool:
        """
        Start reed sensor measurement on the apparatus device.
        
        Begins streaming reed sensor data from the client at the given rate.
        Reed data will be collected only for specified holes, and active durations
        will be tracked automatically.

        Parameters
        ----------
        rate : float
            Sampling rate in Hz (e.g., 100 for 100 Hz sampling).
        holes : str, int, or list[int]
            Holes to monitor:
            - Keyword: 'all' (0-20), 'inner' (0-7), 'outer' (8-20), 'none'
            - Single hole: 0, 5
            - Multiple holes: [0, 1, 2]
        wait_ack : bool
            If True, wait for device ACK before returning.
            
        Returns
        -------
        bool
            True if measurement started successfully, False otherwise.
        """
        # Parse holes specification
        self._reed_monitored_holes = _parse_holes(holes)
        
        # Clear previous data
        self.reedTimes.clear()
        self.reedHoles.clear()
        self.reedActions.clear()
        self.reedSummary.clear()
        self.reedCurrentStates = {hole: 0 for hole in self._reed_monitored_holes}
        self.reedActiveHoles = []
        self.reedNewInsertions = []
        self.reedNewRemovals = []
        self.reedLatestEvent = None
        self.reedFrameTimes = []
        self.reedFrameStates = []
        self.reedFrameActiveHoles = []
        
        # Initialize tracking for each monitored hole
        self._reed_last_states = {hole: 0 for hole in self._reed_monitored_holes}
        self._reed_insertion_counts = {hole: 0 for hole in self._reed_monitored_holes}
        self._reed_removal_counts = {hole: 0 for hole in self._reed_monitored_holes}
        self._reed_active_durations = {hole: 0.0 for hole in self._reed_monitored_holes}
        self._reed_last_insert_time = {hole: None for hole in self._reed_monitored_holes}
        self._reed_last_timestamp = None
        
        # Clear device responses to start fresh
        self._device.clearResponses()
        self._reed_start_response_count = self._device.getNumberOfResponses()
        
        # Start measurement on device
        success = self._device.startReedMeasurement(rate, wait_ack=wait_ack)
        
        if success:
            self._reed_measuring = True
            self.reedMeasurementStart = self._device.getClockTime()
            self.status = STARTED
            status = 'ack' if wait_ack else 'sent'
            logging.info(_format_component_log(
                'reed', 'start', status,
                wait_ack=wait_ack,
                rate_hz=rate,
                holes=self._reed_monitored_holes,
                hole_count=len(self._reed_monitored_holes),
            ))
        else:
            logging.error(_format_component_log(
                'reed', 'start', 'error',
                wait_ack=wait_ack,
                rate_hz=rate,
                holes=self._reed_monitored_holes,
                hole_count=len(self._reed_monitored_holes),
            ))
            
        return success

    def stopReedMeasurement(self, wait_ack: bool = False) -> bool:
        """
        Stop reed sensor measurement on the apparatus device.
        
        Stops the streaming of reed sensor data and finalizes the measurement session.
        
        Returns
        -------
        bool
            True if measurement stopped successfully, False otherwise.
        """
        if not self._reed_measuring:
            logging.warning(_format_component_log(
                'reed', 'stop', 'skipped',
                reason='not_running',
                wait_ack=wait_ack,
            ))
            return True
        
        # Collect any remaining responses before stopping
        self._collectReedResponses()
        
        # Finalize durations for any holes that are still inserted
        final_timestamp = core.getTime()
        for hole in self._reed_monitored_holes:
            if self._reed_last_states[hole] == 1 and self._reed_last_insert_time[hole] is not None:
                # Hole is still inserted, calculate final duration
                duration = final_timestamp - self._reed_last_insert_time[hole]
                self._reed_active_durations[hole] += duration
        
        # Build summary statistics (only for holes with activity)
        self.reedSummary = []
        for hole in sorted(self._reed_monitored_holes):
            if self._reed_insertion_counts[hole] > 0 or self._reed_removal_counts[hole] > 0:
                self.reedSummary.append({
                    'hole': hole,
                    'insertions': self._reed_insertion_counts[hole],
                    'removals': self._reed_removal_counts[hole],
                    'duration': self._reed_active_durations[hole]
                })
        
        # Stop measurement on device
        success = self._device.stopReedMeasurement(wait_ack=wait_ack)
        
        if success:
            self._reed_measuring = False
            self.status = FINISHED
            status = 'ack' if wait_ack else 'sent'
            logging.info(_format_component_log(
                'reed', 'stop', status,
                wait_ack=wait_ack,
                events=len(self.reedTimes),
                active_holes=len(self.reedSummary),
            ))
        else:
            logging.error(_format_component_log(
                'reed', 'stop', 'error',
                wait_ack=wait_ack,
                events=len(self.reedTimes),
                active_holes=len(self.reedSummary),
            ))
            
        return success

    def _collectReedResponses(self):
        """
        Collect reed sensor responses from the device.
        
        This method should be called regularly (e.g., each frame) during measurement
        to retrieve new reed data and update states/durations.
        """
        if not self._reed_measuring:
            return

        # Clear per-frame transition buffers before consuming new data.
        self.reedNewInsertions = []
        self.reedNewRemovals = []
        
        # Get all responses from device
        all_responses = self._device.getResponses()
        
        # Process only new responses (those received after measurement started)
        new_responses = all_responses[self._reed_start_response_count:]
        
        for response in new_responses:
            # Only process reed data responses
            if response.msg_type != DATA_REED:
                continue
            
            reed_holes = None
            if hasattr(response, 'reed_holes') and response.reed_holes is not None:
                reed_holes = response.reed_holes
            elif hasattr(response, 'reed_bits') and response.reed_bits is not None:
                reed_holes = {
                    hole: (int(response.reed_bits) >> hole) & 1
                    for hole in self._reed_monitored_holes
                }

            if reed_holes is not None:
                timestamp = response.t
                
                # Check each monitored hole for state changes
                for hole in self._reed_monitored_holes:
                    new_state = reed_holes.get(hole, 0)
                    old_state = self._reed_last_states[hole]
                    
                    # Detect state change
                    if new_state != old_state:
                        if new_state == 1:
                            # Insertion detected
                            action = 1
                            self._reed_insertion_counts[hole] += 1
                            self._reed_last_insert_time[hole] = timestamp
                            self.reedNewInsertions.append(hole)
                        else:
                            # Removal detected
                            action = 0
                            self._reed_removal_counts[hole] += 1
                            # Calculate duration if we have an insertion time
                            if self._reed_last_insert_time[hole] is not None:
                                duration = timestamp - self._reed_last_insert_time[hole]
                                self._reed_active_durations[hole] += duration
                                self._reed_last_insert_time[hole] = None
                            self.reedNewRemovals.append(hole)
                        
                        # Record event in parallel lists
                        self.reedTimes.append(timestamp)
                        self.reedHoles.append(hole)
                        self.reedActions.append(action)
                        self.reedLatestEvent = {
                            'time': timestamp,
                            'hole': hole,
                            'action': action,
                        }
                        
                        # Update last known state
                        self._reed_last_states[hole] = new_state
                        self.reedCurrentStates[hole] = new_state

                self.reedActiveHoles = [
                    hole for hole in self._reed_monitored_holes
                    if self._reed_last_states.get(hole, 0) == 1
                ]
        
        # Update the response counter
        self._reed_start_response_count = len(all_responses)

        # Snapshot the current state on every poll so the frame-by-frame history
        # can be reconstructed later, even if no transition occurred in this frame.
        snapshot_time = core.getTime()
        self.reedFrameTimes.append(snapshot_time)
        self.reedFrameStates.append(self.reedCurrentStates.copy())
        self.reedFrameActiveHoles.append(list(self.reedActiveHoles))

    def updateReedMeasurement(self):
        """
        Update reed sensor measurement data.
        
        Call this method regularly (e.g., each frame) during active measurement
        to collect new reed sensor data from the device.
        """
        self._collectReedResponses()

    @property
    def reedTimesRelative(self):
        """
        Event timestamps relative to the start of the current measurement.
        
        Returns a list parallel to `reedTimes` and `reedActions` where each
        value is the time (in seconds) between `reedMeasurementStart` and the
        corresponding event.  Returns an empty list if no measurement has been
        started yet.
        """
        if self.reedMeasurementStart is None:
            return []
        return [t - self.reedMeasurementStart for t in self.reedTimes]

    def startMeasurement(self, hole, method, light_feedback):
        """
        Start measurement on the apparatus device.
        
        NOTE: This method is dormant and not yet ported to the new protocol.
        Use startForceMeasurement() for force measurements.

        Parameters
        ----------
        hole : int
            The number of the hole to measure.
        method : str
            The measurement method to use. See the Apparatus manual for details.
        light_feedback : bool
            Whether to enable light feedback.
        """
        raise NotImplementedError("Generic measurement not yet ported to new protocol. Use startForceMeasurement() for force measurements.")

    def stopMeasurement(self):
        """
        Stop measurement on the apparatus device.
        
        NOTE: This method is dormant and not yet ported to the new protocol.
        Use stopForceMeasurement() for force measurements.
        """
        raise NotImplementedError("Generic measurement not yet ported to new protocol. Use stopForceMeasurement() for force measurements.")

    # ===== Response management =====

    def getResponses(self) -> list[ApparatusResponse]:
        """
        Get all responses received by the device.

        Returns
        -------
        list[ApparatusResponse]
            List of all responses received.
        """
        return self._device.getResponses()

    def clearResponses(self):
        """
        Clear all responses received by the device.
        """
        self._device.clearResponses()

    def resetClock(self):
        """
        Reset the device clock.
        """
        self._device.resetClock()

    def getLatestResponse(self) -> ApparatusResponse:
        """
        Get the latest response received by the device or None if there are no responses.

        Returns
        -------
        ApparatusResponse
            The latest response received.
        """
        return self._device.getLatestResponse()

    def getNumberOfResponses(self) -> int:
        """
        Get the number of responses received during measurement.

        Returns
        -------
        int
            Number of responses received.
        """
        return self._device.getNumberOfResponses()
