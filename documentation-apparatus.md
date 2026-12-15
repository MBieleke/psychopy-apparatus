---
title: "Apparatus Setup Guide"
date: "2026-12-15"
---

# Apparatus: Technical Documentation

## Table of Contents

- **1. Introduction**
  - 1.1 System Purpose
  - 1.2 Glossary
- **2. Physical Specifications**
  - 2.1 Dimensions & Power
  - 2.2 Component Functions
  - 2.3 Component Checklist
  - 2.4 Technical Specifications
- **3. System & Hardware**
  - 3.1 Architecture
  - 3.2 Component Mapping
- **4. Software Setup**
  - 4.1 Driver Installation
  - 4.2 PsychoPy Setup
  - 4.3 Serial Connection
- **5. Operation Guide**
  - 5.1 Pre-Run Requirements
  - 5.2 Power-Up & Verification

------------------------------------------------------------------------

## 1. Introduction

### 1.1 System Purpose

**What is the Apparatus?**

The Apparatus is a custom-built rotating platform set inside a wooden base, equipped with 20 holes arranged in two evenly spaced concentric circles, an outer circle of 12 holes and an inner circle of 8 holes. Each hole features an integrated LED light ring and a magnetic reed sensor, controlled directly within the PsychoPy framework via a custom plugin. In addition to visual stimuli, the system is designed to deliver real-time auditory feedback through a built-in speaker.

### 1.2 Glossary

**Key Terms:** To ensure clarity throughout this guide, the following terms are used consistently across all sections:

- **ADS1115 Force Converter:** A high-precision analog-to-digital converter chip mounted inside the main wooden base that translates physical grip pressure from the handgrips into digital force values for PsychoPy.

- **Firmware:** The embedded C++/Arduino source code running directly on the Server and Client ESP32 microcontrollers.

- **Handgrip:** The complete handheld force measurement unit, consisting of an internal force sensor encased in an ergonomic 3D-printed handle and a transparent 3D-printed peg adapter.

- **Magnetic Reed Sensor:** A contactless magnetic switch mounted beneath each hole that detects when a participant inserts a magnetic balsa wood peg.

- **Plugin (`psychopy-apparatus`):** The Python software package installed in PsychoPy that communicates with the Server firmware.

- **Server & Client (ESP32 Microcontrollers):** Two identical ESP32 boards running distinct firmware roles. The Server sits inside the stationary main wooden base and communicates via USB with the computer; the Client sits beneath the rotating platform and controls the \*\*LED light rings and magnetic reed sensors.

------------------------------------------------------------------------

## 2. Physical Specifications

### 2.1 Dimensions and Power

The Apparatus is built inside a custom-made main wooden base crafted from light-colored, precision-cut wood (manufactured at the University of Konstanz scientific workshop, Year of Production: `[TBD]`). Its smooth top surface houses a centralized rotating platform containing 20 holes lined with precision-machined POM ring holders, designed to hold removable balsa wood pegs during motor tasks.

#### **Dimensions**

- **Main Wooden Base**: 90 cm × 90 cm × 21 cm
- **Rotating Platform Diameter**: 70 cm
- **Single Hole Diameter**: 5 cm (outer ring boundary) / 2.5 cm (inner hole opening)
- **Balsa Wood Peg**: \~8.0 cm (length) × \~2.0 cm (diameter) *(estimated from hole clearance and assembly proportions)*
- **Speaker Aperture**: 10 cm

#### **Power Supply**

The Apparatus does not contain an internal battery or power supply. The Server and Client microcontrollers, along with the LED light rings, are powered directly with 5 V via the USB connection from the workstation. An optional external 12 V DC power supply is connected when the electromagnets are required by the experimental protocol.

Figure 1: Lateral View

<img src="images/Figure1_lateralView_withTags.png" width="480"/>

### 2.2 Component Functions

#### **Main Wooden Base**

Houses the internal electronics and provides structural support. Because the main wooden base is non-magnetic and electrically non-conductive, it prevents magnetic distortion or false triggers on the magnetic reed sensors embedded beneath each of the 20 holes, while insulating the internal wiring.

#### **Handgrips**

Two custom-integrated handgrips (White for the left hand / Device ID 0, and Blue for the right hand / Device ID 1) measure isometric grip force in real time. Each handgrip is encased in an ergonomic 3D-printed handle and fitted with a transparent 3D-printed peg adapter at the base to hold the balsa wood peg. Analog voltage signals from the handgrips are digitized by the ADS1115 Force Converter, filtered using a median filter to reduce high-frequency noise, and processed by the Server firmware in 0.1 N units (tenths of a Newton).

#### **LED Light Rings**

Twenty individual addressable RGB LED light rings surround the concentric matrix of holes (12 outer holes and 8 inner holes). Each ring is programmed directly from PsychoPy using standard RGB color values (e.g., Green: `0, 255, 0`; Blue: `0, 0, 255`) to deliver visual cues.

#### **Magnetic Reed Sensors**

Twenty individual magnetic reed sensors are mounted directly beneath the POM ring holders (one under each of the 20 holes). When a participant inserts a balsa wood peg into a hole, the peg magnet embedded in the tip triggers the sensor beneath it. This allows the Client firmware to detect peg insertions and removals in real time and report occupied hole positions to PsychoPy.

#### **Speaker**

Mounted flush on the top surface of the main wooden base, the speaker connects to the hardware audio output to deliver sine-wave tones for real-time auditory feedback (for example, emitting a 440 Hz tone when grip force is too low and an 880 Hz tone when force is too high).

#### **Motor & Cooling Fan**

A hybrid stepper motor installed beneath the rotating platform supports automated mechanical rotation between trials. An internal DC brushless cooling fan provides active airflow inside the main wooden base to prevent overheating during prolonged laboratory sessions.

#### **Microcontroller Unit (Server) & ADS1115 Force Converter**

An ESP32 microcontroller (Server) located near the left access panel inside the main wooden base serves as the central processing hub. Working alongside the ADS1115 Force Converter, it manages handgrip force acquisition, wireless communication with the Client, and serial USB data transfer to PsychoPy.

#### **Electromagnets**

Two internal electromagnets are integrated into the ergonomic 3D-printed handle and transparent 3D-printed peg adapter of each handgrip. When energized via PsychoPy, they hold and retain the magnetic balsa wood peg inside the adapter; when de-energized, they release the peg (e.g., if grip force drops below threshold or at the end of a trial).

Figure 2: Handgrips (Single View)

<img src="images/Figure2_singleGrip_withTags.png" width="480"/>

Figure 3: Handgrips (Pair View)

<img src="images/Figure3_Grips_withTags.png" width="480"/>

### 2.3 Component Checklist

Before setting up the software, verify that all external hardware items are present:

- [ ] **1x Main Wooden Base** (with integrated rotating platform)
- [ ] **1x White Handgrip** (Left / Device ID 0) with ergonomic 3D-printed handle and transparent 3D-printed peg adapter
- [ ] **1x Blue Handgrip** (Right / Device ID 1) with ergonomic 3D-printed handle and transparent 3D-printed peg adapter
- [ ] **1x Set of Balsa Wood Pegs** (2 units, each with an embedded peg magnet at one end)
- [ ] **2x Handgrip Connection Cables** (1 cable per handgrip, USB / Vernier Analog Sensor Extension EXT-BTA)
- [ ] **1x Main Serial-to-USB Data Cable** (Micro-USB to USB-A)

#### External Port Connections

- Connect the White Handgrip (Left / ID 0) and Blue Handgrip (Right / ID 1) cables to their designated exterior ports on the main wooden base.
- Connect the Main Serial-to-USB Data Cable from the Server port to an available USB port on the Windows computer.

Figure 4: Rear Connection Ports

<img src="images/Figure4_posteriorView_withTags.png" width="480"/>

### 2.4 Technical Specifications

Figure 5: Rotating Platform Dimensions

<img src="images/Figure5_lateralView_dimensions_withTags.png" width="480"/>

#### 2.4.1 Main Wooden Base

| Specification | Value / Details |
|:---|:---|
| **Manufacturer & Year** | University of Konstanz Scientific Workshop (Year: `[TBD]`) |
| **Total Weight (with handgrips)** | 16.2 kg |
| **Base Weight (without handgrips)** | 15.2 kg |
| **Wood Panel Thickness** | 1 cm |
| **Access Panels** | Small panel (right lateral side); Large panel (left lateral side) |
| **Physical Properties** | Non-magnetic, electrically non-conductive, high rigidity, low-friction surface |

#### 2.4.2 Handgrips

| Specification | Value / Details |
|:---|:---|
| **Manufacturer & Model** | Vernier Hand Dynamometer (Model: HD-BTA) |
| **Quantity** | 2 units (White = Left / ID 0; Blue = Right / ID 1) |
| **Unit Weight** | 0.5 kg per handgrip (1.0 kg total) |
| **Bare Sensor Dimensions** | 17.5 cm (length) × 4.5 cm (width) × 4.5 cm (depth) *(without 3D-printed parts)* |
| **Full Handgrip Dimensions** | 32.5 cm (length) × 10 cm (width) *(with ergonomic 3D-printed handle & transparent 3D-printed peg adapter)* |
| **Length (without transparent adapter)** | 19 cm |
| **Operational Force Range** | 0 – 600 N |
| **Maximum Safe Force** | 850 N (without damage) |
| **Force Resolution** | 0.2159 N (Server firmware processes values in 0.1 N units) |
| **PC Interface & Cables** | USB (1 per handgrip); 276 cm cable length (2 cables with EXT-BTA extension) |
| **Internal Wiring** | 2 wires (to electromagnets); 1 wire (to handgrip); 1 5-wire cable (REF1, AIN1, 5V, GND) |

#### 2.4.3 Handgrip Sub-Components

| Component | Quantity | Material | Dimensions | Manufacturer / Model |
|:---|:---|:---|:---|:---|
| **Ergonomic 3D-Printed Handle** | 2 | PETG / PLA | Length: 19 cm | Custom university 3D print |
| **Transparent 3D-Printed Peg Adapter** | 2 | PETG / PLA | Length: 8.5 cm | Custom university 3D print |
| **Peg Magnets** | 2 | Neodymium (nickel-plated disc) | Ø 10 mm × 5 mm *(embedded flush in balsa wood peg)* | Standard commercial disc magnet |

#### 2.4.4 LED Light Rings

| Specification | Value / Details |
|:---|:---|
| **Manufacturer** | Standard commercial WS2812 strip (unspecified) |
| **Model & Type** | WS2812 Addressable RGB LED Strip |
| **Quantity** | 160 LEDs total (8 LEDs per hole across 20 holes: 12 outer, 8 inner) |
| **Power Requirements** | 5 V (via USB) / 60 mA max per LED |
| **POM ring holder Material** | POM (Polyoxymethylene, precision-machined white POM ring holders) |
| **Diameter #1 from POM ring holder** | 4.5 cm outer width; 2.5 cm inner width (1 cm wall thickness) |
| **Diameter #2 from POM ring holder** | 3.82 cm (calculated from 12 cm perimeter) |
| **Diameter #3 from POM ring holder** | 3 cm outer width; 2 cm inner width |

#### 2.4.5 Speaker

| Specification            | Value / Details                        |
|:-------------------------|:---------------------------------------|
| **Manufacturer & Model** | Visaton FRS 8                          |
| **Quantity & Weight**    | 1 unit / 0.28 kg                       |
| **Dimensions**           | 9.5 cm width                           |
| **Power & Impedance**    | 30 W (Rated) / 50 W (Maximum) at 4 Ohm |

#### 2.4.6 Motor & Cooling Fan

| Component | Manufacturer & Model | Type | Weight | Electrical Specs | Mechanical Specs |
|:---|:---|:---|:---|:---|:---|
| **Drive Motor** (1x) | Nanotec-Munich `ST4118M1804-B` | Hybrid Stepper | 0.24 kg | 2 V / 1.8 A / 1.85 mH | 1.8°/step; 0.28 N·m torque; 300–400 rpm (377.25 nominal); 0.38 cm length |
| **Cooling Fan** (1x) | Minebea Co., Ltd. `BG0903-B047-VTS` | DC Brushless Fan | 0.24 kg | 12 V DC / 2.1 A | Active cooling inside main wooden base |

#### 2.4.7 Server & Electromagnets

| Component | Quantity | Manufacturer & Model | Location / Electrical Specs |
|:---|:---|:---|:---|
| **Microcontroller (Server)** | 1 | BerryBase NMCU - ESP32-WROOM-32E | Left lateral side inside main wooden base (5 V USB powered) |
| **ADS1115 Force Converter** | 1 | Adafruit ADS1115 (16-bit ADC) | Mounted on Server interface shield (`0x48` I2C address) |
| **Electromagnets** | 2 | Standard commercial cylindrical electromagnet | \~2.0–2.2 cm height; 12 V DC (powered via optional external power supply) |

#### 2.4.8 Magnetic Reed Sensors

| Specification | Value / Details |
|:---|:---|
| **Sensor Type** | Normally-open magnetic reed switch (contactless) |
| **Quantity & Placement** | 20 units total (1 mounted beneath each POM ring holder) |
| **Trigger Mechanism** | Activated by the peg magnet embedded in the balsa wood peg |
| **Signal Interface** | Connected via PCF8574 I/O expanders (`0x21`, `0x23`, `0x25`) to the Client |

------------------------------------------------------------------------

## 3. System & Hardware

This section explains how the internal electronics communicate with the computer and maps each physical component to its corresponding microcontroller connection.

### 3.1 Architecture

The Apparatus is controlled directly by the experimental computer over a single USB connection using a two-board microcontroller setup:

- **Microcontrollers (Server & Client)**: Two ESP32 microcontrollers divide the workload. The Server sits in the stationary main wooden base and handles USB communication and handgrip force readings, while the Client sits beneath the rotating platform and controls the LED light rings and magnetic reed sensors.
- **Wireless Internal Link**: The Server and Client communicate wirelessly with each other using the low-latency ESP-NOW (WiFi) protocol, avoiding tangled wires when the rotating platform spins.
- **Computer Integration**: PsychoPy communicates exclusively with the Server over the USB serial connection to record data and send experimental commands.

### 3.2 Component Mapping

*(Note: I2C device addresses such as `0x48` or `0x21` are written in standard 7-bit hexadecimal notation, which is the compact format used by microcontrollers to identify connected sensor chips on a shared data line).*

#### 3.2.1 Client Configuration

The Client microcontroller manages visual feedback (LED light rings) and peg detection beneath the rotating platform.

| ESP32 GPIO | Firmware Identifier | Physical Component / Purpose | Status |
|:---|:---|:---|:---|
| **21** | `I2C_SDA` | Main Client I2C Data Line | **Active** |
| **22** | `I2C_SCL` | Main Client I2C Clock Line | **Active** |
| **2** | `LED_PIN` | Main WS2812 LED light rings Data Output | **Active** |
| **12** | `REED_INT` | Magnetic reed sensor / PCF8574 Expander Interrupt Input (`INPUT_PULLUP`) | **Active** |
| **25, 26, 27** | `GROUP_C, B, A` | Hall Group Select Channels | *Unused in current study* |
| **32, 33, 35** | `GROUP_E, D, F` | Hall Group Select Channels | *Unused in current study* |

Figure 6: Server Hardware Layout (Illustrative Schematic)

<img src="images/Figure6_server_withTags.png" width="480"/>

#### Client I2C Device Addresses

- **`0x21`**, **`0x23`**, **`0x25`**: PCF8574 I/O Expanders 0, 1, and 2 (Active, detect balsa wood peg insertion via magnetic reed sensors across the 20 holes).
- **`0x0C`**: Hall Sensor (*Unused/Inactive in current study, reserved for planned 3D proximity tracking*).
- **`0x20, 0x22, 0x24, 0x26`**: Sub-hole selectors 0 to 3 (*Physically present but software-unused*).

#### 3.2.2 Server Configuration

The **Server** microcontroller acts as the central hub inside the main wooden base, managing handgrip force data, electromagnets, and USB communication.

| ESP32 GPIO | Firmware Identifier | Physical Component / Purpose | Status |
|:---|:---|:---|:---|
| **25** | `FORCE_ADC_SDA_PIN` | ADS1115 Force Converter I2C Data Line | Active |
| **26** | `FORCE_ADC_SCL_PIN` | ADS1115 Force Converter I2C Clock Line | Active |
| **18** | `MAGNET_RIGHT_PIN` | Right Electromagnet Output | Active |
| **19** | `MAGNET_LEFT_PIN` | Left Electromagnet Output | Active |
| **32** | `FORCE_SENSOR_RIGHT_PIN` | Internal ADC Force Right (Internal Backend Only) | *Unused in current study* |
| **33** | `FORCE_SENSOR_LEFT_PIN` | Internal ADC Force Left (Internal Backend Only) | *Unused in current study* |
| **4** | `LIGHT_SENSOR_PIN` | Light Sensor Digital Input | *Unused in current study* |
| **21, 22, 23** | `MOTOR_ENABLE/STEP/DIR` | Stepper Motor Control Pins | *Unused in current study* |

#### Server I2C Device Addresses

- **`0x48`**: ADS1115 Force Converter (16-bit Analog-to-Digital Converter). Amplifies and converts analog handgrip pressure into digital values (0.1 N units) for PsychoPy.

> **Hardware Integrity Note:** Internal electronic connections are verified programmatically via firmware execution and I2C bus addressing (`0x48`, `0x21`). To preserve structural integrity and factory calibration of the handgrips, opening the sealed rotating platform is not required. Components marked as *Unused* remain compiled in the firmware codebase for future experimental paradigms but do not transmit data during current protocols.

------------------------------------------------------------------------

## 4. Software Setup

This section details the step-by-step configuration required to prepare a local Windows computer to recognize, interface with, and control the physical Apparatus.

### 4.1 Driver Installation

The Server communicates with the PC via a Silicon Labs CP210x USB-to-UART Bridge chip. Windows requires this specific driver to map the device to a virtual COM port.

1.  **Download**: Download the official CP210x Universal Windows Driver from Silicon Labs.
2.  **Installation**: Extract the `.zip` folder, right-click on `silabser.inf`, and select **Install**. Follow the desktop prompts.
3.  **Verification**:
    - Connect the **Server** to the PC using the **Main Serial-to-USB Data Cable**.
    - Open Windows **Device Manager** (`devmgmt.msc`).
    - Expand the **Ports (COM & LPT)** section.
    - Verify that **"Silicon Labs CP210x USB to UART Bridge (COMx)"** is listed without warning icons, and note the assigned `COM` port number (e.g., `COM3`).

### 4.2 PsychoPy

Due to a known Plugin Manager issue in recent PsychoPy releases, the plugin cannot be installed directly on the newest PsychoPy version. Users must follow a two-step installation sequence:

**Required Installation Sequence**: Install PsychoPy 2025.1.1 first, install the Apparatus plugin while on this version, and then update PsychoPy to the latest version (2025.2.x).

#### 4.2.1 Installing the Apparatus Plugin

1.  Clone or download the `psychopy-apparatus` repository from GitHub.
2.  Open PsychoPy 2025.1.1 (Builder) and navigate to **Tools \> Plugin/Packages Manager**.
3.  Go to the **Packages** tab, click **Install from file**, change the file type dropdown to "Python projects", and select the **`pyproject.toml`** file inside the repository root.
4.  Once the plugin is installed, upgrade PsychoPy to 2025.2.x.
5.  Open PsychoPy's Device Manager, add a new device named `apparatus`, and enter your assigned serial port (e.g., `COM3` or `COM4`).
6.  In the Builder palette, new components will appear under the Apparatus section:
    - **Active (`beta`)**: `ApparatusForce`, `ApparatusLED`, `ApparatusReed`
    - **Planned (in development)**: `ApparatusMagnet`, `ApparatusMotor`, `ApparatusHall`

### 4.3 Serial Connection

Raw data exchange between Windows and the physical Apparatus is managed by `hardware/apparatusDevice.py`, which wraps the `pySerial` library to build a non-blocking, multi-threaded serial interface.

#### 4.3.1 Port Initialization

1.  **Port Allocation**: Binds to the designated Windows COM port (e.g., `COM3`) at a hardcoded speed of 115200 baud (`baudrate=115200`).
2.  **Hardware Auto-Reset Mitigation**: Enforces a mandatory 4-second startup delay (`startup_delay=4.0`) upon connection so the Server and Client microcontrollers can complete their boot sequence safely without data corruption.
3.  **Buffer Flushing**: Calls `reset_input_buffer()` and `reset_output_buffer()` immediately after the delay to purge electrical noise or boot text.

#### 4.3.2 Background Data Reading

To prevent visual lag or frame drops in PsychoPy, serial monitoring runs on a background `ReaderThread` utilizing an `ApparatusProtocol` class. This routine scans incoming binary traffic byte-by-byte, checks for the `0x00` frame delimiter, and pushes parsed metrics into an asynchronous queue (`_responses`).

#### 4.3.3 Sensor Data Variables

Valid incoming signals are encapsulated into an `ApparatusResponse` object, exposing standardized properties:

- **`whiteForce` / `whiteForceRawCounts`**: Real-time grip force data from the white handgrip (Left / Device ID 0), processed in 0.1 N units.
- **`blueForce` / `blueForceRawCounts`**: Real-time grip force data from the blue handgrip (Right / Device ID 1), processed in 0.1 N units.
- **`reed_bits` / `reed_holes`**: Positional array tracking which of the 20 holes on the rotating platform currently contain a magnetic balsa wood peg.

#### Handgrip Force Sensor Calibration

**Factory Pre-Calibration**: According to the manufacturer (Vernier), the HD-BTA Hand Dynamometers inside the handgrips come pre-calibrated from the factory prior to shipping. Users do not need to perform a manual calibration procedure; the Server firmware directly applies the standard stored calibration constants to convert raw counts from the ADS1115 Force Converter into force values (`0.1 N` units).

------------------------------------------------------------------------

## 5. Operation Guide

### 5.1 Pre-Run Requirements

**Ambient Lighting**: Operate the Apparatus in a brightly lit room to standardize visual color perception across participants and prevent glare on the flush-mounted LED light rings.

### 5.2 Power-Up & Verification

To avoid port synchronization errors or packet drops during initialization, strictly follow this external deployment sequence:

1.  **Peripheral Connection**: Connect both the White (Left) and Blue (Right) handgrips to their respective ports on the **main wooden base** before powering the unit.
2.  **PC Data Link & 5 V Power**: Connect the Main Serial-to-USB Data Cable from the main wooden base to an active USB port on the Windows workstation. This connection powers on the Server, Client, and LED light rings with 5 V.
3.  **Optional 12 V External Power**: If your experimental protocol uses the handgrip electromagnets, connect the external 12 V DC power supply.
4.  **Boot Wait-Time**: Wait a mandatory 4 seconds before opening any software. This allows the Server to stabilize its wireless ESP-NOW link with the Client and clear startup noise.
5.  **Software Execution**: Open PsychoPy and launch your experimental protocol script.

#### Quick Hardware Verification (`test_led.py`)

Before launching PsychoPy, you can verify that the serial connection, wireless ESP-NOW link, and LED light rings are functioning properly using the built-in diagnostic script `test_led.py` included in the repository.

1.  **Install Dependency**: Ensure `pyserial` is installed in your Python environment:

    ``` bash
    pip install pyserial
    ```

2.  **Run Full Automated Test Suite** (replace `COM3` with your assigned Windows port):

    ``` bash
    python test_led.py COM3
    ```

    *This runs 10 automated checks, illuminating single holes, rainbow patterns, and clearing all LEDs.*

3.  **Run Custom Quick Tests**:

    ``` bash
    # Turn on holes 1 and 5 in Red (RGB: 255,0,0)
    python test_led.py COM3 --holes 1,5 --color 255,0,0

    # Clear / turn off all LEDs (indices 0 to 20)
    python test_led.py COM3 --holes 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20 --color 0,0,0
    ```

> **Note on Hole Indexing:** While the physical rotating platform features 20 holes (12 outer, 8 inner), the firmware protocol addresses 21 index positions (`0` through `20`).