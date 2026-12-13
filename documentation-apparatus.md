---
title: "Apparatus Setup Guide"
date: "2026-08-02"
---

# Apparatus: Technical Documentation


## Table of Contents

* **1. Introduction**
  * 1.1 System Purpose
* **2. External Physical Specifications**
  * 2.1 Base Dimensions and Materials
  * 2.2 Component Functionality
  * 2.3 Component Checklist
  * 2.4 Technical Specifications
* **3. System & Hardware**
  * 3.1 Architecture
  * 3.2 Component Mapping
* **4. Software Installation & Setup**
  * 4.1 USB-to-Serial Driver Installation
  * 4.2 PsychoPy
  * 4.3 Serial Connection
* **5. First-Time Operation Guide**
  * 5.1 Pre-Run Requirements
  * 5.2 Step-by-Step Sequence & Verification


------------------------------------------------------------------------

## 1. Introduction

### 1.1 System Purpose

**What is the Apparatus?**

The Apparatus is a custom-built rotating pegboard equipped with 20 holes arranged in two evenly spaced concentric circles—an outer circle of 12 holes and an inner circle of 8 holes. Each hole features an integrated LED light ring and a magnetic sensor, controlled directly within the PsychoPy framework via a custom plugin. In addition to dynamic visual stimuli, the system can deliver real-time auditory feedback through a built-in internal speaker.

This versatile experimental setup allows for the continuous manipulation of multiple independent variables. Operating within an open-source programming architecture, the entire ecosystem can be programmed freely to accommodate complex physical and cognitive effort protocols.

------------------------------------------------------------------------

## 2. External Physical Specifications

### 2.1 Base Dimensions and Materials

The Apparatus is constructed within a solid, custom-made wood case designed specifically for desktop laboratory deployment. Its precision-cut clear wood panels provide a stable, rigid enclosure with a smooth top surface that allows the central turntable to spin freely.

**_comment tina_**: *reads like marketing and what is a desktop experiment?. necessary information is light wood and that the platform containing the holes is rotatable, the holes are made out of (i don't kno material) but the are 3D printed, diameter of single holes and peg would be interesting to*

#### **Dimensions**:

90 cm × 90 cm × 21 cm outer enclosure; 70 cm rotating disk diameter; 5 cm outer hole diameter; 10 cm speaker aperture.

#### **Power Supply**:

The apparatus does **not** contain an internal battery or power supply. Primary system logic and LEDs are powered directly with **5 V via the USB connection** from the workstation, while an **optional external 12 V DC power supply** is connected to power the electromagnets when required by the experimental protocol.


**_comment tina_**:*is base logic a standalone term? because we used the terms server and client to distinguish between esps. there are normally the same but due to their functionality, they own different codes which makes them to client and server.*

Figure 1: Lateral View

<img src="images/Figure1_lateralView_withTags.png" width="480"/>

### 2.2 Component Functionality

#### **Main Base**

Houses the internal electronics while providing a non-magnetic, electrically non-conductive structure that prevents interference with internal magnetic sensors.

**_comment Tina:_** *i do not understand this phrase above. can you make the point more clearly, is that important that it is non-magnetic? why is this especially important? i guess it is important because of the magnetic reed sensors in the holes ?*

#### **Handgrip Force Transducers**

Two custom-integrated hand dynamometers (White for the left hand / Device ID 0, and Blue for the right hand / Device ID 1) measure isometric grip force in real time. Each dynamometer is encased in an ergonomic 3D-printed handle and fitted with a transparent 3D-printed adapter at the base to hold the balsa wood peg during motor tasks. Raw voltage signals are filtered using a median filter to reduce high-frequency noise and processed by the firmware in 0.1 N unit (tenths of a Newton).
**_comment Tina:_** *the firmware is a new term. but you mean by this the code run on the server, right? you may find a solution to make clear what you want to address to not confuse the reader, maybe define at the top that the firmware means the code running on the server and client in the apparatus?* 

#### **LED Light Rings**

Twenty individual addressable RGB LED rings surround the concentric matrix of holes (12 outer holes and 8 inner holes). Each ring is programmed directly from PsychoPy using standard RGB color values (e.g., Green: `0, 255, 0`; Blue: `0, 0, 255`) to deliver dynamic visual cues.

#### **Speaker**

Mounted flush on the top surface of the chassis, the speaker generates specific sine-wave tones directly from the hardware layer to provide real-time auditory feedback (for example, emitting a 440 Hz tone when grip force is too low and an 880 Hz tone when force is too high).

**_comment Tina:_** *so far the tone is not generated through the microphone but mustafa and chunpo are working on it. please double check with them whether the hardware itself produces the sine wave tone or whether this is done by the psychopy software to be sure write: teh speaker delivers specific sine-wave tones to provide real-time auditory feedback (...)*

#### **Motor & Cooling Fan**

A hybrid stepper motor installed beneath the central disk controls automated mechanical rotation and orientation adjustments between trials. An internal DC brushless fan motor provides active airflow to prevent overheating during prolonged laboratory sessions.

#### **Microcontroller Unit**

An ESP32 microcontroller located near the left access panel serves as the central processing hub, managing sensor data acquisition, LED control, and serial communication with PsychoPy.
**_comment Tina:_** *specify server, see comment on stringent wording* 

#### **Electromagnets**

Two internal electromagnets are integrated into the assembly to manage physical load constraints and peg retention mechanisms when required by the experimental protocol.

**_comment Tina:_** *again assembly is a new term. do you mean the " ergonomic 3D-printed handle" from the handgrip transducers above maybe?, below you describe it handle and transparent peg adapter*

Figure 2: Input Transducers (Handgrips)

<img src="images/Figure2_singleGrip_withTags.png" width="480"/>

Figure 3: External Force Transducers

<img src="images/Figure3_Grips_withTags.png" width="480"/>

### 2.3 Component Checklist

Before setting up the software, verify that all external hardware items are present:

- [ ] **1x Main Wooden Apparatus Unit**
- [ ] **1x White Handgrip Dynamometer** (Left / Device ID 0) with handle and transparent peg adapter
- [ ] **1x Blue Handgrip Dynamometer** (Right / Device ID 1) with handle and transparent peg adapter
- [ ] **1x Set of Balsa Wood Magnetic Pegs** (2 units, each with an embedded magnet at one end)
- [ ] **2x Handgrip Connection Cables** (USB / Vernier Analog Sensor Extension EXT-BTA)
- [ ] **1x Main Serial-to-USB Data Cable** (Micro-USB to USB-A)

### 2.4 Technical Specifications

Figure 4: Lateral View with Dimensions

<img src="images/Figure4_lateralView_dimensions_withTags.png" width="480"/>

#### 2.4.1 Base

| Specification | Value / Details |
|:---|:---|
| **Total Weight (with grips)** | 16.2 kg |
| **Base Weight (without grips)** | 15.2 kg |
| **Wood Panel Thickness** | 1 cm |
| **Access Panels** | Small panel (right lateral side); Large panel (left lateral side) |
| **Physical Properties** | Non-magnetic, electrically non-conductive, high rigidity, low-friction surface |

#### 2.4.2 Handgrip Dynamometers

| Specification | Value / Details |
|:---|:---|
| **Manufacturer & Model** | Vernier Hand Dynamometer (Model: HD-BTA) |
| **Quantity** | 2 units (White = Left / ID 0; Blue = Right / ID 1) |
| **Unit Weight** | 0.5 kg per handgrip (1.0 kg total) |
| **Sensor Dimensions** | 17.5 cm (length) × 4.5 cm (width) × 4.5 cm (depth) |
| **Operational Force Range** | 0 - 600 N |
| **Maximum Safe Force** | 850 N (without damage) |
| **Force Resolution** | 0.2159 N (Firmware processes values in 0.1 N units) |
| **PC Interface & Cables** | USB (1 per grip); 276 cm cable length (2 cables with EXT-BTA extension) |
| **Internal Wiring** | 2 wires (to magnets); 1 wire (to grip); 1 5-wire cable (REF1, AIN1, 5V, GND) |
| **Assembly Size (with handle and transparent case)** | 32.5 cm (length) × 10 cm (width) |
| **Length (without 3D adapter)** | 19 cm |

#### 2.4.3 Handgrip Sub-Components (3D-Printed Parts & Magnets)

| Component | Quantity | Material | Dimensions | Manufacturer / Model |
| :--- | :--- | :--- | :--- | :--- |
| **White 3D-Printed Handle** | 2 | PETG / PLA | Custom ergonomic fit = 19 cm| Custom university 3D print |
| **Transparent 3D Adapter** | 2 | PETG / PLA | Custom peg-mount fit = 8.5 cm| Custom university 3D print |
| **Grip Magnets** | 2 | Permanent magnet | `[Measure length if needed]` | Standard commercial component (unspecified) |

#### 2.4.4 LED Illumination System

| Specification | Value / Details |
| :--- | :--- |
| **Manufacturer** | Standard commercial WS2812 strip (unspecified) |
| **Model & Type** | WS2812 Addressable RGB LED Strip |
| **Quantity** | 160 LEDs total (8 LEDs per hole across 20 holes: 12 outer, 8 inner) |
| **Power Requirements** | 5 V (via USB) / 60 mA max per LED |
| **Ring Holder Material** | POM (Polyoxymethylene — precision-machined white rings) |
| **Outer Ring Diameter from Holder** | 4.5 cm outer width; 2.5 cm inner width (1 cm wall thickness) |
| **Second Ring Diameter from Holder** | 3.82 cm (calculated from 12 cm perimeter) |
| **Third Ring Dimensions from Holder** | 3 cm outer width; 2 cm inner width |

#### 2.4.5 Speaker

| Specification            | Value / Details                               |
|:-------------------------|:----------------------------------------------|
| **Manufacturer & Model** | Visaton FRS 8                                 |
| **Quantity & Weight**    | 1 unit / 0.28 kg                              |
| **Dimensions**           | 9.5 cm width                                  |
| **Power & Impedance**    | 30 W (Rated) / 50 W (Maximum) at 4 Ohm        |

#### 2.4.6 Motor & Cooling Fan

| Component | Manufacturer & Model | Type | Weight | Electrical Specs | Mechanical Specs |
|:---|:---|:---|:---|:---|:---|
| **Drive Motor** (1x) | Nanotec-Munich `ST4118M1804-B` | Hybrid Stepper | 0.24 kg | 2 V / 1.8 A / 1.85 mH | 1.8°/step; 0.28 N·m torque; 300–400 rpm (377.25 nominal); 0.38 cm length |
| **Cooling Fan** (1x) | Minebea Co., Ltd. `BG0903-B047-VTS` | DC Brushless Fan | 0.24 kg | 12 V DC / 2.1 A | Active enclosure cooling |

#### 2.4.7 Microcontroller & Electromagnets

#### 2.4.7 Microcontroller & Electromagnets

| Component | Quantity | Manufacturer & Model | Location / Electrical Specs |
| :--- | :--- | :--- | :--- |
| **Microcontroller** | 1 (Server) | BerryBase NMCU - ESP32-WROOM-32E | Left lateral side inside enclosure (5 V USB powered) |
| **Electromagnets** | 2 | Standard commercial electromagnets (unspecified) | 12 V DC (powered via optional external power supply) |


------------------------------------------------------------------------

## 3. System & Hardware

This section outlines the internal hardware design, microcontroller roles, and the pinout mapping configuration of the apparatus.

### 3.1 Architecture

The system operates under a streamlined Direct USB Control topology:

- **Microcontrollers**: The apparatus utilizes two ESP32 microcontrollers configured in a Server-Client relationship.
- **Inter-device Communication**: The ESP32 Server and ESP32 Client communicate wirelessly using the **ESP-NOW (WiFi)** protocol.
- **PC Integration**: The ESP32 Server establishes a direct Serial USB connection with the experimental computer. PsychoPy interacts exclusively with the Server via this serial interface to log data and dispatch high-level control commands.

### 3.2 Component Mapping

#### 3.2.1 ESP32 Client Configuration

The Client microcontroller manages visual feedback (LEDs) and primary input sensors beneath the rotating turntable.

| ESP32 GPIO | Firmware Identifier | Physical Component / Purpose | Status |
|:---|:---|:---|:---|
| **21** | `I2C_SDA` | Main Client I2C Data Line | **Active** |
| **22** | `I2C_SCL` | Main Client I2C Clock Line | **Active** |
| **2** | `LED_PIN` | Main WS2812 LED Strip Data Output | **Active** |
| **12** | `REED_INT` | Reed/PCF8574 Expander Interrupt Input (`INPUT_PULLUP`) | **Active** |
| **25, 26, 27** | `GROUP_C, B, A` | Hall Group Select Channels | *Unused in current study* |
| **32, 33, 35** | `GROUP_E, D, F` | Hall Group Select Channels | *Unused in current study* |

#### Client I2C Device Addresses

- **`0x0C`**: Hall Sensor (Active) **_comment Tina_**: *thought that hall sensors are inactive*
- **`0x21`**, **`0x23`**, **`0x25`**: PCF8574 I/O Expanders 0, 1, and 2 (Active — detect magnetic peg insertion across the 20 holes).
- **`0x20, 0x22, 0x24, 0x26`**: Sub-hole selectors 0 to 3 (Physically present but software-unused).

#### 3.2.2 ESP32 Server Configuration

The Server microcontroller acts as the central hub inside the stationary base, managing force transducers, magnetic loads, and PC communication.

| ESP32 GPIO | Firmware Identifier | Physical Component / Purpose | Status |
|:---|:---|:---|:---|
| **25** | `FORCE_ADC_SDA_PIN` | ADS1115 I2C Data Line (Handgrip Force Data) | **Active** |
| **26** | `FORCE_ADC_SCL_PIN` | ADS1115 I2C Clock Line (Handgrip Force Data) | **Active** |
| **18** | `MAGNET_RIGHT_PIN` | Right Electromagnetic Load Output | **Active** |
| **19** | `MAGNET_LEFT_PIN` | Left Electromagnetic Load Output | **Active** |
| **32** | `FORCE_SENSOR_RIGHT_PIN` | Internal ADC Force Right (Internal Backend Only) | *Unused in current study* |
| **33** | `FORCE_SENSOR_LEFT_PIN` | Internal ADC Force Left (Internal Backend Only) | *Unused in current study* |
| **4** | `LIGHT_SENSOR_PIN` | Light Sensor Digital Input | *Unused in current study* |
| **21, 22, 23** | `MOTOR_ENABLE/STEP/DIR` | Stepper Driver Control Pins | *Unused in current study* |

#### Server I2C Device Addresses

- **`0x48`**: ADS1115 Force Analog-to-Digital Converter (ADC). Amplifies and processes analog handgrip pressure into digital values (0.1 N units) for PsychoPy.

> **Safety Note:** The internal electronic components are verified programmatically via firmware execution registry and direct I2C bus addressing (`0x48`, `0x21`). To preserve chassis structural integrity and maintain factory calibration curves of the isometric load cells, internal physical inspection is restricted. Components marked as *Unused* remain compiled in the firmware codebase for future experimental paradigms but do not transmit data during current protocols.

------------------------------------------------------------------------

## 4. Software Installation & Setup

This section details the step-by-step configuration required to prepare a local Windows computer to recognize, interface with, and control the physical apparatus.

### 4.1 USB-to-Serial Driver Installation

The ESP32 Server communicates with the PC via a Silicon Labs CP210x USB-to-UART Bridge chip. Windows requires this specific driver to map the device to a virtual COM port.

1.  **Download**: Download the official CP210x Universal Windows Driver from Silicon Labs.
2.  **Installation**: Extract the `.zip` folder, right-click on `silabser.inf`, and select **Install**. Follow the desktop prompts.
3.  **Verification**:
    - Connect the ESP32 Server to the PC using the USB data cable.
    - Open Windows **Device Manager** (`devmgmt.msc`).
    - Expand the **Ports (COM & LPT)** section.
    - Verify that **"Silicon Labs CP210x USB to UART Bridge (COMx)"** is listed without warning icons, and note the assigned `COM` port number (e.g., `COM3`).

### 4.2 PsychoPy

Due to a known upstream issue in the PsychoPy software framework, strict version control must be enforced to ensure plugin compatibility.

- **The PsychoPy Bug**: PsychoPy releases after version **2025.1.1** contain a critical Plugin Manager bug that prevents the custom apparatus components from loading correctly. **_comment Tina:_** *ask mustafa azizi whether this is still up to date.*
- **Required Version**: The experimental setup must be deployed exclusively on **PsychoPy 2025.1.1**. Do not update the software past this release unless a patch is explicitly pushed to the main repository.

#### 4.2.1 Installing the Apparatus Plugin

1.  Open **PsychoPy 2025.1.1** on Windows.
2.  Navigate to the **Tools** menu and open the **Plugin Manager**.
3.  Search for `psychopy-apparatus` or manually load the local source folder to register `ApparatusForce`, `ApparatusLED`, and `ApparatusReed` into your Builder palette. **_comment Tina:_** *add new component ApparatusMagnet --> ask programmers for name again*

### 4.3 Serial Connection

Raw data exchange between Windows and the physical hardware is managed by `apparatusDevice.py`, which wraps the `pySerial` library to build a non-blocking, multi-threaded serial interface.

#### 4.3.1 Port Initialization

1.  **Port Allocation**: Binds to the designated Windows COM port (e.g., `COM3`) at a hardcoded speed of **115200 baud** (`baudrate=115200`).
2.  **Hardware Auto-Reset Mitigation**: Enforces a mandatory **4-second startup delay** (`startup_delay=4.0`) upon connection so the ESP32 microcontrollers can complete their boot sequence safely without data corruption.
3.  **Buffer Flushing**: Calls `reset_input_buffer()` and `reset_output_buffer()` immediately after the delay to purge electrical noise or boot text.

#### 4.3.2 Multi-Threaded Ingestion Background Process

To prevent visual lag or frame drops in PsychoPy, serial monitoring runs on a background `ReaderThread` utilizing an `ApparatusProtocol` class. This routine scans incoming binary traffic byte-by-byte, checks for the `0x00` frame delimiter, and pushes parsed metrics into an asynchronous queue (`_responses`).

#### 4.3.3 Object-Oriented Event Handling

Valid incoming signals are encapsulated into an `ApparatusResponse` object, exposing standardized properties:

- **`whiteForce` / `whiteForceRawCounts`**: Real-time grip force data from the white dynamometer (Left / Device ID 0), processed in 0.1 N units.
- **`blueForce` / `blueForceRawCounts`**: Real-time grip force data from the blue dynamometer (Right / Device ID 1), processed in 0.1 N units.
- **`reed_bits` / `reed_holes`**: Positional array tracking which of the 20 pegboard holes currently contain a magnetic wooden peg.

#### Force Sensor Calibration

- **Factory Pre-Calibration**: According to the manufacturer (Vernier), the **HD-BTA Hand Dynamometers** come pre-calibrated from the factory prior to shipping. Users do not need to perform a manual calibration procedure; the data-collection firmware directly applies the standard stored calibration constants to convert raw counts into force values (`0.1 N` units).

------------------------------------------------------------------------

## 5. First-Time Operation Guide

### 5.1 Pre-Run Requirements

**Ambient Lighting**: Operate the apparatus in a brightly lit room to standardize visual color perception across participants and prevent glare on the flush-mounted LED rings.

### 5.2 Step-by-Step Power-Up Sequence & Verification

To avoid port synchronization errors or packet drops during initialization, strictly follow this external deployment sequence:

1.  **Peripheral Connection**: Connect both the White (Left) and Blue (Right) Vernier handgrips to their respective ports before powering the unit.
2.  **PC Data Link**: Connect the main Serial-USB data cable from the stationary base to an active USB port on the Windows workstation.
3.  **Hardware Activation**: Toggle the primary power switch on the wooden enclosure.
4.  **Boot Wait-Time**: Wait a mandatory 4 seconds before opening any software. This allows the ESP32 Server to stabilize its wireless ESP-NOW link with the Client and clear startup noise.
5.  **Software Execution**: Open PsychoPy 2025.1.1 and launch your experimental protocol script.

#### Quick Hardware Verification (`test_led.py`)

Before launching PsychoPy, you can verify that the serial connection, wireless ESP-NOW link, and LED rings are functioning properly using the built-in diagnostic script `test_led.py` included in the repository.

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

> **Note on Hole Indexing:** While the physical pegboard features 20 holes (12 outer, 8 inner), the firmware protocol addresses 21 index positions (`0` through `20`).

------------------------------------------------------------------------
