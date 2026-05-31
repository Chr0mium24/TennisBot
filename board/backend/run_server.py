from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CORE_SRC = REPO_ROOT / "packages" / "tennisbotcv" / "src"
for path in (REPO_ROOT, CORE_SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

try:
    from board.backend.app import app, main
except ModuleNotFoundError:
    from app import app, main

__all__ = ["app", "main"]


if __name__ == "__main__":
    main()
