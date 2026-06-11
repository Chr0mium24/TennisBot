from __future__ import annotations

CAPTURE_KEY = "space"
CAPTURE_KEY_CODE = 32
QUIT_KEY_CODES = {27, ord("q"), ord("Q")}


def is_capture_key(key_code: int) -> bool:
    return key_code == CAPTURE_KEY_CODE


def is_quit_key(key_code: int) -> bool:
    return key_code in QUIT_KEY_CODES
