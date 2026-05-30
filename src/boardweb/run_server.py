from __future__ import annotations

import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

try:
    from boardweb.app import app, main
except ModuleNotFoundError:
    from app import app, main

__all__ = ["app", "main"]


if __name__ == "__main__":
    main()
