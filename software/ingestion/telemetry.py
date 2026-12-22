"""Validate and record one synthetic wearable sample per UDP datagram."""

import json
import logging
import math
import socket
from datetime import datetime, timezone
from pathlib import Path


MAX_PACKET_BYTES = 4096
REQUIRED_FIELDS = {
    "schema_version",
    "device_id",
    "session_id",
    "sequence",
    "device_time_ms",
    "accel_m_s2",
    "gyro_rad_s",
}
LOGGER = logging.getLogger(__name__)


def _validate_packet(packet: object) -> dict:
    if not isinstance(packet, dict):
        raise ValueError("Expected one JSON object")
    if REQUIRED_FIELDS - packet.keys() or packet.keys() - (REQUIRED_FIELDS | {"gsr_raw"}):
        raise ValueError("Packet fields do not match the demo schema")
    if type(packet["schema_version"]) is not int or packet["schema_version"] != 1:
        raise ValueError("Expected demo schema version 1")

    for field in ("device_id", "session_id"):
        value = packet[field]
        if not isinstance(value, str) or not value.strip() or len(value) > 64:
            raise ValueError(f"{field} must be a non-empty string of at most 64 characters")
    for field in ("sequence", "device_time_ms", "gsr_raw"):
        if field in packet and (type(packet[field]) is not int or packet[field] < 0):
            raise ValueError(f"{field} must be a non-negative integer")
    for field in ("accel_m_s2", "gyro_rad_s"):
        values = packet[field]
        if not isinstance(values, list) or len(values) != 3:
            raise ValueError(f"{field} must contain three axes")
        try:
            finite = all(type(value) in (int, float) and math.isfinite(value) for value in values)
        except OverflowError:
            finite = False
        if not finite:
            raise ValueError(f"{field} axes must be finite numbers")
    return packet


def parse_packet(raw: bytes) -> dict:
    if len(raw) > MAX_PACKET_BYTES:
        raise ValueError(f"Packet exceeds {MAX_PACKET_BYTES} bytes")
    return _validate_packet(json.loads(raw.decode("utf-8")))


def receive_packets(listener: socket.socket, output: Path, *, limit: int | None = None) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    received = 0
    with output.open("a", encoding="utf-8", buffering=1) as recording:
        while limit is None or received < limit:
            raw, _ = listener.recvfrom(65535)
            received_at = datetime.now(timezone.utc)
            try:
                packet = parse_packet(raw)
            except ValueError as error:
                LOGGER.warning("Skipped invalid datagram: %s", error)
                continue
            row = {"received_at_utc": received_at.isoformat(), "packet": packet}
            recording.write(json.dumps(row) + "\n")
            received += 1
    return received


def replay_packets(source: Path, destination: tuple[str, int]) -> int:
    sent = 0
    with source.open(encoding="utf-8") as recording, socket.socket(
        socket.AF_INET, socket.SOCK_DGRAM
    ) as sender:
        for line_number, line in enumerate(recording, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                packet = row["packet"] if isinstance(row, dict) and "packet" in row else row
                payload = json.dumps(_validate_packet(packet), separators=(",", ":")).encode("utf-8")
                if len(payload) > MAX_PACKET_BYTES:
                    raise ValueError(f"Packet exceeds {MAX_PACKET_BYTES} bytes")
            except ValueError as error:
                raise ValueError(f"{source}:{line_number}: {error}") from error
            sender.sendto(payload, destination)
            sent += 1
    return sent
