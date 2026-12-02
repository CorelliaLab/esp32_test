"""Single source of truth for the board: parts, values, footprints, nets,
schematic placement and PCB placement. gen_sch.py and gen_pcb.py both read it."""

PROJECT = "esp32_min"
TITLE = "ESP32 Minimal Board"
REV = "A"
DATE = "2026-12-02"

# Footprint shorthands
R0603 = "Resistor_SMD:R_0603_1608Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"

# Each part: ref -> dict(sym=(lib, name), value, fp, mpn, sch=(x, y, rot), pcb=(x, y, rot, side), nets={pin: net})
# Net names prefixed with nothing; power nets: GND, +3V3, VBUS.
# A pin mapped to None gets a no-connect flag.
PARTS = {
    # ---------------- USB-C input -----------------
    "J1": dict(sym=("Connector", "USB_C_Receptacle_USB2.0_16P"), value="USB-C", mpn="GCT USB4105-GF-A",
               fp="Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal",
               desc="USB 2.0 Type-C receptacle, 16P",
               nets={"A4": "VBUS", "A1": "GND", "S1": "GND", "A5": "CC1", "B5": "CC2",
                     "A7": "USB_DN", "B7": "USB_DN", "A6": "USB_DP", "B6": "USB_DP",
                     "A8": None, "B8": None}),
    "R1": dict(sym=("Device", "R"), value="5.1k", fp=R0603, mpn="0603 1% 5.1k", desc="CC1 pull-down (UFP)",
               nets={"1": "CC1", "2": "GND"}),
    "R2": dict(sym=("Device", "R"), value="5.1k", fp=R0603, mpn="0603 1% 5.1k", desc="CC2 pull-down (UFP)",
               nets={"1": "CC2", "2": "GND"}),
    # ---------------- 3.3 V regulator -------------
    "U2": dict(sym=("Regulator_Linear", "AMS1117-3.3"), value="AMS1117-3.3", mpn="AMS1117-3.3",
               fp="Package_TO_SOT_SMD:SOT-223-3_TabPin2", desc="1 A LDO, 5 V to 3.3 V",
               nets={"3": "VBUS", "1": "GND", "2": "+3V3"}),
    "C1": dict(sym=("Device", "C"), value="10uF", fp=C0805, mpn="0805 X5R 16V 10uF", desc="LDO input",
               nets={"1": "VBUS", "2": "GND"}),
    "C2": dict(sym=("Device", "C"), value="22uF", fp=C0805, mpn="0805 X5R 10V 22uF", desc="LDO output",
               nets={"1": "+3V3", "2": "GND"}),
    "R7": dict(sym=("Device", "R"), value="1k", fp=R0603, mpn="0603 1% 1k", desc="Power LED resistor",
               nets={"1": "+3V3", "2": "LED_A"}),
    "D1": dict(sym=("Device", "LED"), value="GREEN", fp="LED_SMD:LED_0603_1608Metric", mpn="0603 green LED",
               desc="Power indicator", nets={"2": "LED_A", "1": "GND"}),
    # ---------------- ESP32 module ----------------
    "U1": dict(sym=("RF_Module", "ESP32-WROOM-32E"), value="ESP32-WROOM-32E", mpn="ESP32-WROOM-32E-N4",
               fp="RF_Module:ESP32-WROOM-32E", desc="Wi-Fi/BT module, 4 MB flash",
               nets={"2": "+3V3", "1": "GND", "3": "EN", "4": "IO36", "5": "IO39",
                     "25": "IO0", "35": "U0TXD", "24": "IO2", "34": "U0RXD", "26": "IO4", "29": "IO5",
                     "14": None, "16": "IO13", "13": "IO14", "23": None, "27": "IO16", "28": "IO17",
                     "30": "IO18", "31": "IO19", "33": "IO21", "36": "IO22", "37": "IO23", "10": "IO25",
                     "11": "IO26", "12": "IO27", "8": "IO32", "9": "IO33", "6": "IO34", "7": "IO35"}),
    "C3": dict(sym=("Device", "C"), value="22uF", fp=C0805, mpn="0805 X5R 10V 22uF", desc="Module bulk",
               nets={"1": "+3V3", "2": "GND"}),
    "C4": dict(sym=("Device", "C"), value="100nF", fp=C0603, mpn="0603 X7R 16V 100nF", desc="Module decoupling",
               nets={"1": "+3V3", "2": "GND"}),
    # ---------------- Reset / boot ----------------
    "R3": dict(sym=("Device", "R"), value="10k", fp=R0603, mpn="0603 1% 10k", desc="EN pull-up (RC delay)",
               nets={"1": "+3V3", "2": "EN"}),
    "C5": dict(sym=("Device", "C"), value="1uF", fp=C0603, mpn="0603 X7R 16V 1uF", desc="EN delay cap",
               nets={"1": "EN", "2": "GND"}),
    "SW1": dict(sym=("Switch", "SW_Push"), value="EN", fp="Button_Switch_SMD:SW_SPST_TL3342",
                mpn="E-Switch TL3342F160QG", desc="Reset button", nets={"1": "EN", "2": "GND"}),
    "R4": dict(sym=("Device", "R"), value="10k", fp=R0603, mpn="0603 1% 10k", desc="IO0 pull-up",
               nets={"1": "+3V3", "2": "IO0"}),
    "SW2": dict(sym=("Switch", "SW_Push"), value="BOOT", fp="Button_Switch_SMD:SW_SPST_TL3342",
                mpn="E-Switch TL3342F160QG", desc="Boot (download) button", nets={"1": "IO0", "2": "GND"}),
    # ---------------- USB-UART --------------------
    "U3": dict(sym=("esp32_min", "CH340C"), value="CH340C", mpn="WCH CH340C",
               fp="Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", desc="USB-UART bridge, internal oscillator",
               nets={"16": "+3V3", "4": "+3V3", "1": "GND", "15": "GND", "5": "USB_DP", "6": "USB_DN",
                     "2": "U0RXD", "3": "U0TXD", "9": None, "10": None, "11": None, "12": None,
                     "13": "DTR", "14": "RTS"}),
    "C6": dict(sym=("Device", "C"), value="100nF", fp=C0603, mpn="0603 X7R 16V 100nF", desc="CH340C decoupling",
               nets={"1": "+3V3", "2": "GND"}),
    "Q1": dict(sym=("esp32_min", "MMBT3904"), value="MMBT3904", fp="Package_TO_SOT_SMD:SOT-23",
               mpn="MMBT3904", desc="Auto-reset (EN)", nets={"1": "Q1_B", "2": "RTS", "3": "EN"}),
    "Q2": dict(sym=("esp32_min", "MMBT3904"), value="MMBT3904", fp="Package_TO_SOT_SMD:SOT-23",
               mpn="MMBT3904", desc="Auto-boot (IO0)", nets={"1": "Q2_B", "2": "DTR", "3": "IO0"}),
    "R5": dict(sym=("Device", "R"), value="10k", fp=R0603, mpn="0603 1% 10k", desc="Q1 base",
               nets={"1": "DTR", "2": "Q1_B"}),
    "R6": dict(sym=("Device", "R"), value="10k", fp=R0603, mpn="0603 1% 10k", desc="Q2 base",
               nets={"1": "RTS", "2": "Q2_B"}),
    # ---------------- Headers ---------------------
    "J2": dict(sym=("Connector_Generic", "Conn_01x14"), value="GPIO_L",
               fp="Connector_PinHeader_2.54mm:PinHeader_1x14_P2.54mm_Vertical", mpn="1x14 2.54 mm header",
               desc="Left GPIO header",
               nets={"1": "VBUS", "2": "GND", "3": "+3V3", "4": "EN", "5": "IO36", "6": "IO39", "7": "IO34",
                     "8": "IO35", "9": "IO32", "10": "IO33", "11": "IO25", "12": "IO26", "13": "IO27",
                     "14": "IO14"}),
    "J3": dict(sym=("Connector_Generic", "Conn_01x14"), value="GPIO_R",
               fp="Connector_PinHeader_2.54mm:PinHeader_1x14_P2.54mm_Vertical", mpn="1x14 2.54 mm header",
               desc="Right GPIO header",
               nets={"1": "GND", "2": "IO23", "3": "IO22", "4": "U0TXD", "5": "U0RXD", "6": "IO21", "7": "IO19",
                     "8": "IO18", "9": "IO5", "10": "IO17", "11": "IO16", "12": "IO4", "13": "IO2",
                     "14": "IO13"}),
}

POWER_NETS = {"GND", "+3V3", "VBUS"}

# ---------------- schematic placement (mm, A3 sheet) ----------------
SCH = {
    "J1": (45.72, 66.04, 0),
    "R1": (96.52, 63.5, 0), "R2": (109.22, 63.5, 0),
    "C1": (140.97, 50.8, 0), "U2": (162.56, 43.18, 0), "C2": (182.88, 50.8, 0),
    "R7": (140.97, 88.9, 0), "D1": (140.97, 104.14, 90),
    "U1": (300.99, 86.36, 0),
    "C3": (238.76, 38.1, 0), "C4": (251.46, 38.1, 0),
    "U3": (64.77, 190.5, 0), "C6": (39.37, 157.48, 0),
    "R5": (129.54, 165.1, 90), "Q1": (147.32, 165.1, 0),
    "R6": (129.54, 208.28, 90), "Q2": (147.32, 208.28, 0),
    "R3": (229.87, 187.96, 0), "C5": (242.57, 210.82, 0), "SW1": (257.81, 210.82, 90),
    "R4": (278.13, 187.96, 0), "SW2": (293.37, 210.82, 90),
    "J2": (339.09, 199.39, 0), "J3": (383.54, 199.39, 0),
}

# Pins to connect with a direct wire instead of labels (pairs of (ref, pin)).
DIRECT = [(("R5", "2"), ("Q1", "1")), (("R6", "2"), ("Q2", "1")), (("R7", "2"), ("D1", "2"))]

BLOCKS = [
    ((15.24, 15.24), (203.2, 125.73), "USB-C input & 3.3 V regulator"),
    ((215.9, 15.24), (406.4, 157.48), "ESP32-WROOM-32E module"),
    ((15.24, 135.89), (203.2, 250.19), "USB-UART bridge & auto-program"),
    ((215.9, 165.1), (406.4, 250.19), "Reset, boot & GPIO headers"),
]

NOTES = [
    ((20.32, 116.84), "CC1/CC2 5.1k pull-downs identify the board as a USB-C sink (UFP), 5 V up to 900 mA."),
    ((20.32, 121.92), "AMS1117-3.3: 1 A LDO. Espressif asks for >= 500 mA on 3V3; 10 uF in, 22 uF out."),
    ((220.98, 138.938), "Strapping pins (ESP32 datasheet, sec. 2.4): IO0 pulled up (R4) so it boots from flash;"),
    ((220.98, 143.002), "IO12 (MTDI) left floating -> internal pull-down selects 3.3 V flash. IO2 floats low; IO15"),
    ((220.98, 147.066), "and IO5 left at their internal pull-ups. IO12/IO15 are not brought out to keep boot safe."),
    ((220.98, 151.13), "Decoupling per Espressif HW design guidelines: 22 uF + 100 nF placed at module pin 2."),
    ((20.32, 236.22), "Auto-program (esptool): DTR=1,RTS=0 -> EN low (reset); DTR=0,RTS=1 -> IO0 low (download)."),
    ((20.32, 241.3), "CH340C runs from 3V3 (VCC tied to V3), so UART levels match the ESP32. Internal oscillator."),
    ((220.98, 243.84), "EN: 10k / 1uF RC delay (tau = 10 ms) holds the chip in reset until 3V3 is stable."),
]

# ---------------- PCB placement (mm; board origin top-left at 100,100) ----------------
BOARD_W = 35.56
BOARD_H = 48.26
X0 = 100.0
Y0 = 100.0
XC = X0 + BOARD_W / 2  # 117.78
MOD_Y = Y0 + 6.56      # module origin; antenna overhangs the top edge

HDR_Y = Y0 + 6.5   # pin 1 of both GPIO headers

PCB = {
    "U1": (XC, MOD_Y, 0, "F"),
    "J2": (X0 + 1.905, HDR_Y, 0, "F"),
    "J3": (X0 + BOARD_W - 1.905, HDR_Y, 0, "F"),
    # 22 uF + 100 nF right at module pin 2 (top-left corner)
    "C4": (105.5, 101.6, 0, "F"),
    "C3": (105.6, 103.5, 0, "F"),
    # row under the module: EN RC, LDO out cap, power LED, CH340C decoupling, IO0 pull-up, Q1 base
    "R3": (105.6, 122.0, 0, "F"),
    "C5": (108.8, 122.0, 0, "F"),
    "C2": (112.4, 122.0, 0, "F"),
    "R7": (115.6, 122.0, 0, "F"),
    "D1": (118.8, 122.0, 180, "F"),
    "C6": (122.0, 122.0, 0, "F"),
    "R4": (125.2, 122.0, 0, "F"),
    "R5": (128.4, 122.0, 0, "F"),
    # regulator and USB-UART
    "U2": (109.5, 129.5, 0, "F"),
    "C1": (109.5, 135.0, 0, "F"),
    "U3": (121.0, 129.5, 90, "F"),
    "Q1": (129.2, 125.5, 90, "F"),
    "Q2": (129.2, 131.0, 90, "F"),
    "R6": (129.2, 134.4, 0, "F"),
    # USB-C and CC resistors
    "J1": (XC, Y0 + BOARD_H - 3.675, 0, "F"),
    "R1": (113.3, 137.4, 0, "F"),
    "R2": (122.3, 137.4, 0, "F"),
    # buttons in the bottom corners
    "SW1": (105.9, 144.9, 0, "F"),
    "SW2": (129.66, 144.9, 0, "F"),
}
