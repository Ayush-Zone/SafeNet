#ifndef HR_H
#define HR_H

#include <Arduino.h>

// Initialize MAX30102
bool hrBegin();

// Non-blocking sensor processing
void hrUpdate();

// Print readings at 1 Hz
void hrPrint();

// Getter functions
int getHR();
int getSpO2();

bool isFingerDetected();
bool isHRValid();
bool isSpO2Valid();

#endif