SafeNet handDeviceAI: ESP32-S3 / Seeed Studio XIAO ESP32-S3

Open handDeviceAI.ino in Arduino IDE with all source files in this folder.
Install the esp32 board package by Espressif Systems and select either:
  - ESP32S3 Dev Module (generic ESP32-S3)
  - XIAO_ESP32S3 (Seeed Studio XIAO ESP32-S3)
Select the correct serial port. Enable USB CDC On Boot if using the native USB
port for Serial output and the board menu provides that option.
Serial Monitor: 115200 baud.

Libraries: Chirale_TensorFlowLite, SparkFun MAX3010x Pulse and Proximity Sensor
Library, WiFiManager (tzapu). Wire and WiFi are part of the ESP32 board core.

Sensor signal       ESP32S3 Dev Module     XIAO ESP32S3
GSR analog output   GPIO1                  D0/A0 (GPIO1)
LM35 output         GPIO2                  D1/A1 (GPIO2)
MAX30102 SDA        GPIO8                  D4 (GPIO5)
MAX30102 SCL        GPIO9                  D5 (GPIO6)
Green LED anode     GPIO4                  D3 (GPIO4)
Blue LED anode      GPIO7                  D8 (GPIO7)
All grounds         GND                    GND

Use a separate 220-330 ohm series resistor for each external LED; cathodes
connect to GND. Both LEDs are active HIGH. GPIO7/D8 is reserved for the LED;
do not use the same pin for SPI (including an SD card on XIAO Sense).
Green: ON when WiFi is connected, OFF otherwise (after WiFiManager returns).
Blue: 100 ms per toggle until a valid prediction; 500 ms per toggle while
prediction is valid. Returns to rapid blinking if prediction becomes invalid.
LED updates use millis() and do not add blocking delays. Both LEDs start off
while the blocking WiFiManager setup is running.
GSR is inverted: 4095 - analogRead(GSR_PIN), using ADC_MAX from boardConfig.h.
The inverted reading is used for calibration, normalization, inference and
serial reporting.

Pin choices are in boardConfig.h. SDA and SCL follow the selected Arduino board
variant, not runtime detection. For other S3 boards check the board pinout.
ADC inputs must stay within the board's safe voltage limits; never apply 5 V.
Use the sensor modules' specified supply voltages and 3.3 V-compatible I2C.
For standard LM35 devices requiring a 4 V or higher supply, use a suitable
supply and common ground; the output remains connected to the ADC pin.
Use an electrically safe, isolated/battery-powered setup for skin electrodes.

Unchanged: original INT8 model, 80 KB tensor arena, GSR 5 Hz/50 samples,
30-second baseline, 50% overlap, HR/SpO2 algorithm, WiFiManager and serial
reporting. Firebase is now implemented; see below.
Recalibrate GSR and verify ADC readings/prediction performance on each board.
The source was adapted and the archive checked, but no Arduino ESP32 toolchain
or physical boards were available to compile or run the firmware here.

Firebase RTDB
-------------
Endpoint: https://jcsti-bit-default-rtdb.asia-southeast1.firebasedatabase.app
Device: VG_001; PATCH /devices/VG_001/current.json
Change device ID or optional ID token in firebaseComm.cpp. Use distinct IDs
if deploying multiple physical devices concurrently.
The loop queues a fresh snapshot every 1000 ms. A Core 0 FreeRTOS task handles
NTP, TLS, and HTTP separately from the default Core 1 Arduino loop. Slow or
offline uploads discard superseded snapshots; there is no history queue.
The timestamp records the server write time, not the original sensor sample time.
Null HR, SpO2 and confidence remove the corresponding Firebase fields.
The snapshot also includes gsr_ref_min, gsr_ref_max and gsr_baseline, the
current adaptive reference values in inverted ADC counts (not millivolts).
These are captured on the sensor loop along with the other readings and printed
on Serial. Before baseline calibration completes or after baseline reset,
they are null in the PATCH payload (fields removed in Firebase). After baseline
calibration they are reported even before the first valid model prediction.
No GSR calibration, normalization, inversion or inference logic is changed.
The green LED reports WiFi link status, not Firebase upload success.
The current snapshot may remain on the server while the device is offline;
consumers should check timestamp freshness.
TLS uses the included CA certificates; NTP must succeed before uploads.
Blank auth works only if the database rules allow unauthenticated writes.
For real physiological data use authenticated per-device access rules, a secure
credential provisioning/refresh mechanism, and appropriate privacy controls.
Do not open the database to the public. No additional Arduino libraries needed.
No live database write, Arduino build, timing benchmark or hardware test was
performed. Check available heap during TLS and serial logs on both boards.
