from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote


@dataclass(frozen=True)
class ReviewAppConfig:
    repo_root: Path
    host: str = "127.0.0.1"
    port: int = 4173
    artifact_path: Path | None = None


@dataclass(frozen=True)
class ReviewApp:
    config: ReviewAppConfig

    def manifest(self) -> dict[str, Any]:
        index_path = self.index_path()
        server_script = self.server_script_path()
        return {
            "status": "ready" if index_path.exists() and server_script.exists() else "partial",
            "kind": "review_app",
            "index_path": str(index_path),
            "server_script": str(server_script),
            "url": self.url(),
            "serve_command": self.serve_command(),
            "artifact_path": str(self.config.artifact_path) if self.config.artifact_path else None,
        }

    def index_path(self) -> Path:
        return self.config.repo_root / "frontend" / "review" / "dist" / "index.html"

    def server_script_path(self) -> Path:
        return self.config.repo_root / "frontend" / "review" / "scripts" / "serve.ts"

    def url(self) -> str:
        base = f"http://{self.config.host}:{self.config.port}/frontend/review/dist/index.html"
        if self.config.artifact_path is None:
            return base
        return f"{base}?artifact={quote(str(self.config.artifact_path))}"

    def serve_command(self) -> list[str]:
        return ["bun", "./scripts/serve.ts", "--host", self.config.host, "--port", str(self.config.port)]


def review_app_manifest(
    repo_root: Path,
    artifact_path: Path | None = None,
    host: str = "127.0.0.1",
    port: int = 4173,
) -> dict[str, Any]:
    return ReviewApp(ReviewAppConfig(repo_root=repo_root, host=host, port=port, artifact_path=artifact_path)).manifest()
