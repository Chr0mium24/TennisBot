from __future__ import annotations


PHASE_STRICT_CAPTURE_GATE = {
    "id": "phase.strict_capture_gate",
    "max_decode_rms_px": 0.02,
    "max_decode_p95_px": 0.03,
}

PHASE_RELAXED_CAPTURE_GATE = {
    "id": "phase.relaxed_capture_gate",
    "max_decode_rms_px": 1.0,
    "max_decode_p95_px": 3.0,
}
