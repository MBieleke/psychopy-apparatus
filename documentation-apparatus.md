---
title: "Apparatus Setup Guide"
date: "2026-08-02"
---

# Apparatus

## Table of Contents

- **1. Introduction and Fundamentals**
  - 1.1 System Purpose and High-Level Description
- **2. External Physical Specifications & Component Inventory**
  - 2.1 Chassis Dimensions and Materials
  - 2.2 Component Functionality Overview
  - 2.3 Peripheral Inventory and Out-of-the-Box Checklist
  - 2.4 Hardware Component Technical Specifications
- **3. System Architecture & Hardware Foundations**
  - 3.1 High-Level Architecture (USB Control)
  - 3.2 Hardware Pinout & Component Mapping
- **4. Software Installation & Environment Setup**
  - 4.1 USB-to-Serial Driver Installation (CP210x)
  - 4.2 PsychoPy Environment & Version Constraints
  - 4.3 Serial Connection Mapping
- **5. First-Time Operation Guide**
  - 5.1 Environmental & Pre-Run Requirements
  - 5.2 Step-by-Step Power-Up Sequence

---
---


## 1. Introduction

### 1.1 System Purpose

**What is the Apparatus?**

The Apparatus is a custom-built rotating pegboard equipped with 20 holes arranged in two evenly spaced concentric circles—an outer circle of 12 holes and an inner circle of 8 holes. Each hole features an integrated LED light ring and a magnetic sensor, controlled directly within the PsychoPy framework via a custom plugin. In addition to dynamic visual stimuli, the system delivers real-time auditory feedback through a built-in internal speaker.

This versatile experimental setup allows for the continuous manipulation of multiple independent variables. Operating within an open-source programming architecture, the entire ecosystem can be programmed freely to accommodate complex physical and cognitive effort protocols.

---
------------------------------------------------------------------------

## 2. External Physical Specifications

### 2.1 Chassis Dimensions and Materials

The Apparatus is constructed within a solid, custom-made wood case designed specifically for desktop laboratory deployment. The panels and outer case are precision-cut from clear wood, creating a stable, non-magnetic, and electrically non-conductive frame with a smooth, low-friction top surface that allows the central disk to spin smoothly.

- **Total Outer Panel Dimensions**: 90 cm × 90 cm × 21 cm
- **Total Weight (with handgrips attached)**: 16.2 kg
- **Base Weight (without handgrips)**: 15.2 kg
- **Wood Panel Thickness**: 1 cm
- **Rotator Spin Disk Diameter**: 70 cm
- **Outer Hole Diameter**: 5 cm
- **Built-In Speaker Diameter**: 9.5 cm
- **Access Doors Location**: Small access panel on the right lateral side; large access panel on the left lateral side
- **Primary Materials**: Natural clear wood face panels integrated with internal mechanical components and flush-mounted electrical sensor housings.
- **Power Supply Architecture**: The rotating turntable electronics (ESP32 Client and 160 WS2812 LEDs) are powered independently by an internal rechargeable power bank mounted beneath the disk to allow free rotation. The stationary base logic (ESP32 Server) receives power via the USB data connection from the PC, while high-power internal components (12 V DC cooling fan and stepper motor) are powered via a wall power adapter.


Figure 1: Full Frontal View

<img src="images/figure%200.png" width="480"/>

Figure 2: Lateral View

<img src="images/Lateral-view%20Panel.png" width="480"/>


### 2.2 Component Functionality

- **Main Base & Wooden Enclosure**: Provides a rigid, non-magnetic, and electrically non-conductive foundation that houses the internal electronics while preventing signal interference with the magnetic sensors.
- **Handgrip Force Transducers**: Two custom-integrated hand dynamometers (White for the left hand / Device ID 0, and Blue for the right hand / Device ID 1) measure isometric grip force in real time. Each dynamometer is encased in a custom 3D-printed handle and fitted with a transparent 3D-printed adapter at the base to hold the balsa wood peg during motor tasks. Raw voltage signals are filtered using a median filter to reduce high-frequency noise and processed by the firmware in **0.1 N units** (tenths of a Newton).
- **LED Light Rings**: Twenty individual addressable RGB LED rings surround the concentric matrix of holes (12 outer holes and 8 inner holes). Each ring is programmed directly from PsychoPy using standard **RGB color values** (e.g., Green: `0, 255, 0`; Blue: `0, 0, 255`) to deliver dynamic visual cues.
- **Speaker**: Mounted flush on the top surface of the chassis, the speaker generates specific sine-wave tones directly from the hardware layer to provide real-time auditory feedback (for example, emitting a **440 Hz tone** when grip force is too low and an **880 Hz tone** when force is too high).
- **Drive Motor & Cooling Fan**: A hybrid stepper motor installed beneath the central disk controls automated mechanical rotation and orientation adjustments between trials. An internal DC brushless fan motor provides active airflow to prevent overheating during prolonged laboratory sessions.
- **Microcontroller Unit**: An ESP32 microcontroller located near the left access panel serves as the central processing hub, managing sensor data acquisition, LED control, and serial communication with PsychoPy.
- **Electromagnets**: Two internal electromagnets are integrated into the assembly to manage physical load constraints and peg retention mechanisms when required by the experimental protocol.

Figure 3: Input Transducers (Handgrips)

<img src="images/Grips.png" width="470"/>

Figure 4: External Force Transducers

<img src="images/Single%20grip.png" width="470"/>



### 2.3 Peripheral Inventory and Checklist

Before setting up the software, ensure all external hardware components are present:

- [ ] **1x Main Wooden Apparatus Unit** (90 cm × 90 cm × 21 cm; 15.2 kg base weight)
- [ ] **1x White Handgrip Dynamometer** (Left / Device ID 0) with custom 3D-printed handle and transparent peg adapter
- [ ] **1x Blue Handgrip Dynamometer** (Right / Device ID 1) with custom 3D-printed handle and transparent peg adapter
- [ ] **1x Set of Balsa Wood Magnetic Pegs** (20 units, featuring an embedded magnet at one end)
- [ ] **2x to 4x Connection Cables** (276 cm length; USB termination / Vernier Analog Sensor Extension EXT-BTA)
- [ ] **1x Main Serial-to-USB Data Cable** (Micro-USB to USB-A) connecting the internal Server to the PC

### 2.4 Hardware Component Technical Specifications

#### 2.4.1 Main Wooden Base & Enclosure

| Specification | Value / Details |
| :--- | :--- |
| **Total Weight (with grips)** | 16.2 kg |
| **Base Weight (without grips)** | 15.2 kg |
| **Wood Panel Thickness** | 1 cm |
| **Access Panels** | Small panel (right lateral side); Large panel (left lateral side) |
| **Physical Properties** | Non-magnetic, electrically non-conductive, high rigidity, low-friction surface |

#### 2.4.2 Handgrip Dynamometers & Assembly

| Specification | Value / Details |
| :--- | :--- |
| **Manufacturer & Model** | Vernier Hand Dynamometer (Model: HD-BTA) |
| **Quantity** | 2 units (White = Left / ID 0; Blue = Right / ID 1) |
| **Unit Weight** | 0.5 kg per handgrip (1.0 kg total) |
| **Sensor Dimensions** | 17.5 cm (length) × 4.5 cm (width) × 4.5 cm (depth) |
| **Operational Force Range** | 0 – 600 N |
| **Maximum Safe Force** | 850 N (without damage) |
| **Force Resolution** | 0.2159 N (Firmware processes values in 0.1 N units) |
| **PC Interface & Cables** | USB (1 per grip); 276 cm cable length (2–4 cables with EXT-BTA extension) |
| **Internal Wiring** | 2 brown wires (to magnets); 1 black wire (to grip); 1 white 5-wire cable (REF1, AIN1, 5V, GND) |
| **Assembly Size (with handle)** | 32.5 cm (length) × 10 cm (width) |
| **Assembly Size (no handle)** | 32 cm (length) × 4.5 cm (width) |
| **Length (no 3D adapter)** | 19 cm |

#### 2.4.3 Handgrip Sub-Components (3D-Printed Parts & Magnets)

| Component | Quantity | Material | Dimensions | Manufacturer / Model |
| :--- | :--- | :--- | :--- | :--- |
| **White 3D-Printed Handle** | 2 | `[TBD]` | `[TBD]` | Custom university print |
| **Transparent 3D Adapter** | 2 | `[TBD]` | `[TBD]` | Custom university print |
| **Grip Magnets** | 2 | `[TBD]` | Length: `[TBD]` | Brand: `[TBD]` / Model: `[TBD]` |

#### 2.4.4 LED Illumination System

| Specification | Value / Details |
| :--- | :--- |
| **Manufacturer** | `[TBD]` |
| **Model & Type** | WS2812 Addressable RGB LED Strip |
| **Quantity** | 160 LEDs total (8 LEDs per hole across 20 holes: 12 outer, 8 inner) |
| **Power Requirements** | 5 V / 60 mA per LED |
| **Ring Housing Material** | `[TBD]` |
| **Outer Ring Dimensions** | 4.5 cm outer width; 2.5 cm inner width (1 cm wall thickness) |
| **Second Ring Diameter** | 3.82 cm (calculated from 12 cm perimeter) |
| **Third Ring Dimensions** | 3 cm outer width; 2 cm inner width |

#### 2.4.5 Acoustic Speaker

| Specification | Value / Details |
| :--- | :--- |
| **Manufacturer & Model** | Visaton FRS 8 |
| **Quantity & Weight** | 1 unit / 0.28 kg |
| **Dimensions** | 9.5 cm width (10 cm exterior grille aperture) |
| **Power & Impedance** | 30 W (Rated) / 50 W (Maximum) at 4 Ohm |

#### 2.4.6 Stepper Drive Motor & Cooling Fan

| Component | Manufacturer & Model | Type | Weight | Electrical Specs | Mechanical Specs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Drive Motor** (1x) | Nanotec-Munich `ST4118M1804-B` | Hybrid Stepper | 0.24 kg | 2 V / 1.8 A / 1.85 mH | 1.8°/step; 0.28 N·m torque; 300–400 rpm (377.25 nominal); 0.38 cm length* |
| **Cooling Fan** (1x) | Minebea Co., Ltd. `BG0903-B047-VTS` | DC Brushless Fan | 0.24 kg | 12 V DC / 2.1 A | Active enclosure cooling |


markdown
#### 2.4.7 Microcontroller & Electromagnets

| Component | Quantity | Manufacturer & Model | Location / Electrical Specs |
| :--- | :--- | :--- | :--- |
| **Microcontroller** | 1 (Server) | BerryBase NMCU - ESP32-WROOM-32E | Left lateral side inside enclosure |
| **Electromagnets** | 2 | Brand: `[TBD]` / Model: `[TBD]` | Voltage: `[TBD]` / Weight: `[TBD]` |

---

## 3. System Architecture & Hardware Foundations

This section outlines the internal hardware design, microcontroller roles, and the pinout mapping configuration of the apparatus.

### 3.1 High-Level Architecture (USB Control)

The system operates under a streamlined Direct USB Control topology:

- **Microcontrollers**: The apparatus utilizes two ESP32 microcontrollers configured in a Server-Client relationship.
- **Inter-device Communication**: The ESP32 Server and ESP32 Client communicate wirelessly using the **ESP-NOW (WiFi)** protocol.
- **PC Integration**: The ESP32 Server establishes a direct Serial USB connection with the experimental computer. PsychoPy interacts exclusively with the Server via this serial interface to log data and dispatch high-level control commands.

### 3.2 Hardware Pinout & Component Mapping

#### 3.2.1 ESP32 Client Configuration

The Client microcontroller manages visual feedback (LEDs) and primary input sensors beneath the rotating turntable.

| ESP32 GPIO | Firmware Identifier | Physical Component / Purpose | Status |
| :--- | :--- | :--- | :--- |
| **21** | `I2C_SDA` | Main Client I2C Data Line | **Active** |
| **22** | `I2C_SCL` | Main Client I2C Clock Line | **Active** |
| **2** | `LED_PIN` | Main WS2812 LED Strip Data Output | **Active** |
| **12** | `REED_INT` | Reed/PCF8574 Expander Interrupt Input (`INPUT_PULLUP`) | **Active** |
| **25, 26, 27** | `GROUP_C, B, A` | Hall Group Select Channels | *Unused in current study* |
| **32, 33, 35** | `GROUP_E, D, F` | Hall Group Select Channels | *Unused in current study* |

##### Client I2C Device Addresses

- **`0x0C`**: Hall Sensor (Active)
- **`0x21`**, **`0x23`**, **`0x25`**: PCF8574 I/O Expanders 0, 1, and 2 (Active — detect magnetic peg insertion across the 20 holes).
- **`0x20, 0x22, 0x24, 0x26`**: Sub-hole selectors 0 to 3 (Physically present but software-unused).

#### 3.2.2 ESP32 Server Configuration

The Server microcontroller acts as the central hub inside the stationary base, managing force transducers, magnetic loads, and PC communication.

| ESP32 GPIO | Firmware Identifier | Physical Component / Purpose | Status |
| :--- | :--- | :--- | :--- |
| **25** | `FORCE_ADC_SDA_PIN` | ADS1115 I2C Data Line (Handgrip Force Data) | **Active** |
| **26** | `FORCE_ADC_SCL_PIN` | ADS1115 I2C Clock Line (Handgrip Force Data) | **Active** |
| **18** | `MAGNET_RIGHT_PIN` | Right Electromagnetic Load Output | **Active** |
| **19** | `MAGNET_LEFT_PIN` | Left Electromagnetic Load Output | **Active** |
| **32** | `FORCE_SENSOR_RIGHT_PIN` | Internal ADC Force Right (Internal Backend Only) | *Unused in current study* |
| **33** | `FORCE_SENSOR_LEFT_PIN` | Internal ADC Force Left (Internal Backend Only) | *Unused in current study* |
| **4** | `LIGHT_SENSOR_PIN` | Light Sensor Digital Input | *Unused in current study* |
| **21, 22, 23** | `MOTOR_ENABLE/STEP/DIR` | Stepper Driver Control Pins | *Unused in current study* |

##### Server I2C Device Addresses

- **`0x48`**: ADS1115 Force Analog-to-Digital Converter (ADC). Amplifies and processes analog handgrip pressure into digital values (0.1 N units) for PsychoPy.

> 🔒 **Architecture Verification & Safety Note:** The internal electronic components are verified programmatically via firmware execution registry and direct I2C bus addressing (`0x48`, `0x21`). To preserve chassis structural integrity and maintain factory calibration curves of the isometric load cells, internal physical inspection is restricted. Components marked as *Unused* remain compiled in the firmware codebase for future experimental paradigms but do not transmit data during current protocols.

---

## 4. Software Installation & Environment Setup

This section details the step-by-step configuration required to prepare a local Windows computer to recognize, interface with, and control the physical apparatus.

### 4.1 USB-to-Serial Driver Installation (CP210x)

The ESP32 Server communicates with the PC via a Silicon Labs CP210x USB-to-UART Bridge chip. Windows requires this specific driver to map the device to a virtual COM port.

1. **Download**: Download the official CP210x Universal Windows Driver from Silicon Labs.
2. **Installation**: Extract the `.zip` folder, right-click on `silabser.inf`, and select **Install**. Follow the desktop prompts.
3. **Verification**:
   - Connect the ESP32 Server to the PC using the USB data cable.
   - Open Windows **Device Manager** (`devmgmt.msc`).
   - Expand the **Ports (COM & LPT)** section.
   - Verify that **"Silicon Labs CP210x USB to UART Bridge (COMx)"** is listed without warning icons, and note the assigned `COM` port number (e.g., `COM3`).

### 4.2 PsychoPy Environment & Version Constraints

Due to a known upstream issue in the PsychoPy software framework, strict version control must be enforced to ensure plugin compatibility.

- **The PsychoPy Bug**: PsychoPy releases after version **2025.1.1** contain a critical Plugin Manager bug that prevents the custom apparatus components from loading correctly.
- **Required Version**: The experimental setup must be deployed exclusively on **PsychoPy 2025.1.1**. Do not update the software past this release unless a patch is explicitly pushed to the main repository.

#### 4.2.1 Installing the Apparatus Plugin

1. Open **PsychoPy 2025.1.1** on Windows.
2. Navigate to the **Tools** menu and open the **Plugin Manager**.
3. Search for `psychopy-apparatus` or manually load the local source folder to register `ApparatusForce`, `ApparatusLED`, and `ApparatusReed` into your Builder palette.

### 4.3 Serial Connection Mapping

Raw data exchange between Windows and the physical hardware is managed by `apparatusDevice.py`, which wraps the `pySerial` library to build a non-blocking, multi-threaded serial interface.

#### 4.3.1 Port Initialization

1. **Port Allocation**: Binds to the designated Windows COM port (e.g., `COM3`) at a hardcoded speed of **115200 baud** (`baudrate=115200`).
2. **Hardware Auto-Reset Mitigation**: Enforces a mandatory **4-second startup delay** (`startup_delay=4.0`) upon connection so the ESP32 microcontrollers can complete their boot sequence safely without data corruption.
3. **Buffer Flushing**: Calls `reset_input_buffer()` and `reset_output_buffer()` immediately after the delay to purge electrical noise or boot text.

#### 4.3.2 Multi-Threaded Ingestion Background Process

To prevent visual lag or frame drops in PsychoPy, serial monitoring runs on a background `ReaderThread` utilizing an `ApparatusProtocol` class. This routine scans incoming binary traffic byte-by-byte, checks for the `0x00` frame delimiter, and pushes parsed metrics into an asynchronous queue (`_responses`).

#### 4.3.3 Object-Oriented Event Handling

Valid incoming signals are encapsulated into an `ApparatusResponse` object, exposing standardized properties:

- **`whiteForce` / `whiteForceRawCounts`**: Real-time grip force data from the white dynamometer (Left / Device ID 0), processed in 0.1 N units.
- **`blueForce` / `blueForceRawCounts`**: Real-time grip force data from the blue dynamometer (Right / Device ID 1), processed in 0.1 N units.
- **`reed_bits` / `reed_holes`**: Positional array tracking which of the 20 pegboard holes currently contain a magnetic wooden peg.

#### Force Sensor Calibration

- **Factory Pre-Calibration**: According to the manufacturer (Vernier), the **HD-BTA Hand Dynamometers** come pre-calibrated from the factory prior to shipping. Users do not need to perform a manual calibration procedure; the data-collection firmware directly applies the standard stored calibration constants to convert raw counts into force values (`0.1 N` units).


---

## 5. First-Time Operation Guide

### 5.1 Environmental & Pre-Run Requirements

- **Ambient Lighting**: Operate the apparatus in a **brightly lit room** to standardize visual color perception across participants and prevent glare on the flush-mounted LED rings.

### 5.2 Step-by-Step Power-Up Sequence

To avoid port synchronization errors or packet drops during initialization, strictly follow this external deployment sequence:

1. **Peripheral Connection**: Connect both the White (Left) and Blue (Right) Vernier handgrips to their respective ports before powering the unit.
2. **PC Data Link**: Connect the main Serial-USB data cable from the stationary base to an active USB port on the Windows workstation.
3. **Hardware Activation**: Toggle the primary power switch on the wooden enclosure.
4. **Boot Wait-Time**: Wait a mandatory **4 seconds** before opening any software. This allows the ESP32 Server to stabilize its wireless ESP-NOW link with the Client and clear startup noise.
5. **Software Execution**: Open **PsychoPy 2025.1.1** and launch your experimental protocol script.

#### Quick Hardware Verification

To verify that the serial connection and force sensors are communicating properly, run the following test snippet in Python:

```python
from psychopy_apparatus import ApparatusDevice

# Replace 'COM3' with your assigned Windows COM port
device = ApparatusDevice(port="COM3") 

# Test reading real-time force values (in 0.1 N units)
print("Left (White) Force:", device.whiteForce)
print("Right (Blue) Force:", device.blueForce)

# [TBD: Insert exact LED control command from apparatus.py once mapped]
```


---