#include <Arduino.h>
#include <Wire.h>
#include <stdio.h>
#include "imu.h"

static constexpr uint8_t MPU_ADDR = 0x68;
float accelOffsetX = 0, accelOffsetY = 0, accelOffsetZ = 0;
float gyroOffsetX = 0, gyroOffsetY = 0, gyroOffsetZ = 0;

struct IMUData {
    float ax, ay, az, gx, gy, gz, temperature;
};

static bool writeRegister(uint8_t reg, uint8_t value) {
    Wire.beginTransmission(MPU_ADDR);
    Wire.write(reg);
    Wire.write(value);
    return Wire.endTransmission() == 0;
}

static bool readRegisters(uint8_t reg, uint8_t *data, size_t count) {
    Wire.beginTransmission(MPU_ADDR);
    Wire.write(reg);
    if (Wire.endTransmission(false) != 0) return false;
    if (Wire.requestFrom(MPU_ADDR, count) != count) {
        while (Wire.available()) Wire.read();
        return false;
    }
    for (size_t i = 0; i < count; i++) data[i] = Wire.read();
    return true;
}

static int16_t raw16(const uint8_t *p) {
    return (int16_t)(((uint16_t)p[0] << 8) | p[1]);
}

static bool readRawIMU(IMUData &d) {
    uint8_t b[14];
    if (!readRegisters(0x3B, b, sizeof(b))) return false;
    constexpr float as = 9.80665f / 4096.0f;
    constexpr float gs = DEG_TO_RAD / 65.5f;
    d.ax = raw16(b) * as;
    d.ay = raw16(b + 2) * as;
    d.az = raw16(b + 4) * as;
    d.temperature = raw16(b + 6) / 340.0f + 36.53f;
    d.gx = raw16(b + 8) * gs;
    d.gy = raw16(b + 10) * gs;
    d.gz = raw16(b + 12) * gs;
    return true;
}

static void failIMU() {
    Serial.println("Failed to initialize MPU6050!");
    while (true) delay(10);
}

void calibrateMPU6050() {
    const int samples = 500;
    float axSum = 0, aySum = 0, azSum = 0;
    float gxSum = 0, gySum = 0, gzSum = 0;
    Serial.println();
    Serial.println("================================");
    Serial.println("MPU6050 CALIBRATION");
    Serial.println("Keep sensor COMPLETELY STILL");
    Serial.println("================================");
    delay(1000);
    for (int i = 0; i < samples; i++) {
        IMUData d;
        if (!readRawIMU(d)) failIMU();
        axSum += d.ax; aySum += d.ay; azSum += d.az;
        gxSum += d.gx; gySum += d.gy; gzSum += d.gz;
        delay(4);
    }
    accelOffsetX = axSum / samples;
    accelOffsetY = aySum / samples;
    accelOffsetZ = azSum / samples - 9.80665f;
    gyroOffsetX = gxSum / samples;
    gyroOffsetY = gySum / samples;
    gyroOffsetZ = gzSum / samples;
    Serial.println("Calibration complete!");
}

void initIMU() {
    // Preserve the board's default SDA/SCL pins, as in the original sketch.
    Wire.begin();
    Wire.setClock(100000);
    uint8_t id;
    if (!readRegisters(0x75, &id, 1) || (id != 0x68 && id != 0x74)) failIMU();
    Serial.printf("MPU6050 Found! WHO_AM_I: 0x%02X\n", id);
    if (!writeRegister(0x6B, 0x80)) failIMU(); // Reset
    delay(100);
    if (!writeRegister(0x6B, 0x01) || // Wake, PLL clock
        !writeRegister(0x6C, 0x00) || // Enable all axes
        !writeRegister(0x19, 0x00) || // Sample divider
        !writeRegister(0x1C, 0x10) || // +/-8g
        !writeRegister(0x1B, 0x08) || // +/-500 deg/s
        !writeRegister(0x1A, 0x03))   // 44 Hz accel / 42 Hz gyro
        failIMU();
    delay(100);
    calibrateMPU6050();
    Serial.println("IMU ready.");
}

String readIMU() {
    IMUData d;
    if (!readRawIMU(d)) {
        // Preserve CSV field count without inventing sensor readings.
        d = {NAN, NAN, NAN, NAN, NAN, NAN, NAN};
    }
    char buffer[128];
    snprintf(buffer, sizeof(buffer),
             "%lu,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.2f",
             millis(), d.ax - accelOffsetX, d.ay - accelOffsetY,
             d.az - accelOffsetZ, d.gx - gyroOffsetX,
             d.gy - gyroOffsetY, d.gz - gyroOffsetZ, d.temperature);
    return String(buffer);
}
