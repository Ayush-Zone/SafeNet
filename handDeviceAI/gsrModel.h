#pragma once
#include <Arduino.h>
void gsrModelBegin();
void gsrModelUpdate();
uint16_t gsrGetRaw();
bool gsrPredictionValid();
const char* gsrGetPrediction();
float gsrGetConfidence();
bool gsrBaselineReady();
float gsrGetReferenceMin();
float gsrGetReferenceMax();
float gsrGetBaseline();
