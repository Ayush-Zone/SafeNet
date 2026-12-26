
#define LM35_PIN 32

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  analogSetPinAttenuation(LM35_PIN, ADC_6db);
}

void loop() {
  int mV = analogReadMilliVolts(LM35_PIN);
  float tempC = mV / 10.0;

  Serial.print("Voltage: ");
  Serial.print(mV);
  Serial.print(" mV | Temperature: ");
  Serial.print(tempC, 2);
  Serial.println(" °C");

  delay(1000);
}
