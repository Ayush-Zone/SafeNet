#ifndef GSR_H
#define GSR_H

#include <Arduino.h>

// Initialize GSR sensor
void gsrBegin();

// Non-blocking GSR sampling
// Returns true when a new sample is available
bool gsrUpdate();

// Get latest inverted GSR ADC value
uint16_t getGSR();

#endif