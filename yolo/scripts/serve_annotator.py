#!/usr/bin/env python3
"""Serve the YOLO annotator with reliable local label writes."""

from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path, PurePosixPath
from typing import Iterable

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel


IMAGE_SUFFIXES = {".bmp", ".jpeg", ".jpg", ".png", ".webp"}
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_IMAGES_ROOT = REPO_ROOT / "yolo" / "dataset" / "images"
DEFAULT_LABELS_ROOT = REPO_ROOT / "yolo" / "dataset" / "labels"
DEFAULT_INDEX_FILE = REPO_ROOT / "yolo" / "annotator" / "index.html"


class LabelPayload(BaseModel):
    text: str = ""


def iter_image_paths(root: Path) -> list[str]:
    if not root.exists():
        return []
    images = [
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and not path.is_symlink() and path.suffix.lower() in IMAGE_SUFFIXES
    ]
    return sorted(images)


def safe_relative_path(root: Path, raw_path: str, allowed_suffixes: Iterable[str] | None = None) -> Path:
    if raw_path.startswith(("/", "\\")):
        raise ValueError("path must be relative")

    parts = PurePosixPath(raw_path).parts
    if not parts or any(part in {"", ".", ".."} or "\x00" in part for part in parts):
        raise ValueError("path contains an unsafe segment")

    root = root.resolve()
    candidate = (root / Path(*parts)).resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError("path escapes the root directory")

    suffixes = {suffix.lower() for suffix in allowed_suffixes or ()}
    if suffixes and candidate.suffix.lower() not in suffixes:
        raise ValueError(f"unsupported file suffix: {candidate.suffix}")

    return candidate


def atomic_write_text(path: Path, text: str) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
        fsync_directory(path.parent)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    return len(text.encode("utf-8"))


def fsync_directory(path: Path) -> None:
    open_flags = getattr(os, "O_DIRECTORY", 0) | os.O_RDONLY
    try:
        fd = os.open(path, open_flags)
    except OSError:
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def create_app(
    images_root: Path = DEFAULT_IMAGES_ROOT,
    labels_root: Path = DEFAULT_LABELS_ROOT,
    index_file: Path = DEFAULT_INDEX_FILE,
) -> FastAPI:
    images_root = images_root.resolve()
    labels_root = labels_root.resolve()
    index_file = index_file.resolve()
    app = FastAPI(title="Tennis Ball YOLO Annotator")

    @app.get("/")
    async def index() -> FileResponse:
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="annotator index.html not found")
        return FileResponse(index_file, media_type="text/html")

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {
            "images_root": images_root.as_posix(),
            "labels_root": labels_root.as_posix(),
        }

    @app.get("/api/images")
    async def list_images() -> dict[str, list[dict[str, str]]]:
        return {"images": [{"path": path} for path in iter_image_paths(images_root)]}

    @app.get("/api/images/{image_path:path}")
    async def get_image(image_path: str) -> FileResponse:
        try:
            path = safe_relative_path(images_root, image_path, IMAGE_SUFFIXES)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not path.is_file():
            raise HTTPException(status_code=404, detail="image not found")
        return FileResponse(path)

    @app.get("/api/labels/{label_path:path}")
    async def get_label(label_path: str) -> dict[str, str]:
        try:
            path = safe_relative_path(labels_root, label_path, {".txt"})
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not path.exists():
            return {"path": label_path, "text": ""}
        if not path.is_file():
            raise HTTPException(status_code=404, detail="label path is not a file")
        return {"path": label_path, "text": path.read_text(encoding="utf-8")}

    @app.put("/api/labels/{label_path:path}")
    async def put_label(label_path: str, payload: LabelPayload) -> dict[str, str | int | bool]:
        try:
            path = safe_relative_path(labels_root, label_path, {".txt"})
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        byte_count = atomic_write_text(path, payload.text)
        return {"ok": True, "path": label_path, "bytes": byte_count}

    return app


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Serve the local YOLO annotation backend.")
    parser.add_argument("--images", type=Path, default=DEFAULT_IMAGES_ROOT, help="image root directory")
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS_ROOT, help="label root directory")
    parser.add_argument("--host", default="127.0.0.1", help="server host")
    parser.add_argument("--port", type=int, default=8765, help="server port")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    app = create_app(args.images, args.labels, DEFAULT_INDEX_FILE)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
