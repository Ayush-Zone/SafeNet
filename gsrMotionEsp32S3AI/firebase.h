#ifndef SAFENET_FIREBASE_H
#define SAFENET_FIREBASE_H

void initFirebase();

void sendToFirebase(
    const char* prediction,
    float confidence
);

#endif