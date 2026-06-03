from __future__ import annotations

from dataclasses import dataclass
import os
import shutil
import socket
import subprocess
from pathlib import Path

try:
    from board.backend.models import (
        BoardDiskStatus,
        BoardHealthResponse,
        ManagedServiceStatus,
        ServiceActionResponse,
        ServiceLogsResponse,
    )
except ModuleNotFoundError:
    from models import (
        BoardDiskStatus,
        BoardHealthResponse,
        ManagedServiceStatus,
        ServiceActionResponse,
        ServiceLogsResponse,
    )


@dataclass(frozen=True)
class ManagedServiceDef:
    id: str
    name: str
    description: str
    unit: str
    can_start: bool = True
    can_stop: bool = True
    can_restart: bool = True


MANAGED_SERVICES: tuple[ManagedServiceDef, ...] = (
    ManagedServiceDef(
        id="board",
        name="板端管理后台",
        description="FastAPI 管理中心和静态页面服务",
        unit="tennisbot-board.service",
        can_start=True,
        can_stop=False,
        can_restart=True,
    ),
    ManagedServiceDef(
        id="tracking",
        name="实时跟踪服务",
        description="独立部署时的双目跟踪 worker",
        unit="tennisbot-tracking.service",
    ),
    ManagedServiceDef(
        id="rosbridge",
        name="ROS bridge",
        description="浏览器到 ROS2 的 websocket bridge",
        unit="rosbridge.service",
    ),
    ManagedServiceDef(
        id="camera-recorder",
        name="相机录制服务",
        description="独立部署时的相机采集和录制服务",
        unit="camera-recorder.service",
    ),
)


class BoardServiceController:
    def __init__(self, services: tuple[ManagedServiceDef, ...] = MANAGED_SERVICES) -> None:
        self._services = {service.id: service for service in services}

    def list_statuses(self) -> list[ManagedServiceStatus]:
        return [self.status(service_id) for service_id in self._services]

    def status(self, service_id: str) -> ManagedServiceStatus:
        service = self._service(service_id)
        base = self._base_status(service)
        systemctl = shutil.which("systemctl")
        if not systemctl:
            return base.model_copy(update={
                "ok": False,
                "message": "systemctl not found on this host",
            })

        result = _run_command([
            systemctl,
            "show",
            service.unit,
            "--no-pager",
            "--property=LoadState,ActiveState,SubState,UnitFileState,MainPID",
        ])
        if result.returncode != 0:
            return base.model_copy(update={
                "ok": False,
                "message": _command_message(result),
            })

        fields = _parse_systemctl_show(result.stdout)
        main_pid = _parse_pid(fields.get("MainPID", "0"))
        return base.model_copy(update={
            "load_state": fields.get("LoadState", "unknown") or "unknown",
            "active_state": fields.get("ActiveState", "unknown") or "unknown",
            "sub_state": fields.get("SubState", "unknown") or "unknown",
            "enabled_state": fields.get("UnitFileState", "unknown") or "unknown",
            "main_pid": main_pid,
            "ok": fields.get("LoadState") != "not-found",
            "message": "" if fields.get("LoadState") != "not-found" else "unit not found",
        })

    def start(self, service_id: str) -> ServiceActionResponse:
        return self._action(service_id, "start")

    def stop(self, service_id: str) -> ServiceActionResponse:
        return self._action(service_id, "stop")

    def restart(self, service_id: str) -> ServiceActionResponse:
        return self._action(service_id, "restart")

    def logs(self, service_id: str, lines: int = 120) -> ServiceLogsResponse:
        service = self._service(service_id)
        lines = min(max(lines, 1), 500)
        journalctl = shutil.which("journalctl")
        if not journalctl:
            return ServiceLogsResponse(
                service_id=service.id,
                unit=service.unit,
                ok=False,
                message="journalctl not found on this host",
            )
        result = _run_command([
            journalctl,
            "-u",
            service.unit,
            "-n",
            str(lines),
            "--no-pager",
            "--output=short-iso",
        ], timeout=6.0)
        return ServiceLogsResponse(
            service_id=service.id,
            unit=service.unit,
            lines=result.stdout.splitlines(),
            ok=result.returncode == 0,
            message="" if result.returncode == 0 else _command_message(result),
        )

    def _action(self, service_id: str, action: str) -> ServiceActionResponse:
        service = self._service(service_id)
        allowed = {
            "start": service.can_start,
            "stop": service.can_stop,
            "restart": service.can_restart,
        }[action]
        if not allowed:
            return ServiceActionResponse(
                ok=False,
                message=f"{service.name} does not allow {action}",
                service=self.status(service_id),
            )

        systemctl = shutil.which("systemctl")
        if not systemctl:
            return ServiceActionResponse(
                ok=False,
                message="systemctl not found on this host",
                service=self.status(service_id),
            )

        result = _run_command([systemctl, action, service.unit], timeout=12.0)
        return ServiceActionResponse(
            ok=result.returncode == 0,
            message="ok" if result.returncode == 0 else _command_message(result),
            service=self.status(service_id),
        )

    def _base_status(self, service: ManagedServiceDef) -> ManagedServiceStatus:
        return ManagedServiceStatus(
            id=service.id,
            name=service.name,
            description=service.description,
            unit=service.unit,
            can_start=service.can_start,
            can_stop=service.can_stop,
            can_restart=service.can_restart,
        )

    def _service(self, service_id: str) -> ManagedServiceDef:
        try:
            return self._services[service_id]
        except KeyError as exc:
            allowed = ", ".join(sorted(self._services))
            raise KeyError(f"Unknown service '{service_id}'. Allowed: {allowed}") from exc


def collect_board_health(disk_path: Path) -> BoardHealthResponse:
    return BoardHealthResponse(
        hostname=socket.gethostname(),
        network_addresses=_network_addresses(),
        disk=_disk_status(disk_path),
        load_average=_load_average(),
        cpu_count=os.cpu_count(),
        temperature_c=_temperature_c(),
    )


def _disk_status(path: Path) -> BoardDiskStatus | None:
    target = path
    while not target.exists() and target != target.parent:
        target = target.parent
    try:
        usage = shutil.disk_usage(target)
    except OSError:
        return None
    used = usage.total - usage.free
    used_percent = round((used / usage.total) * 100, 1) if usage.total else 0.0
    return BoardDiskStatus(
        path=str(target),
        total_bytes=usage.total,
        used_bytes=used,
        free_bytes=usage.free,
        used_percent=used_percent,
    )


def _network_addresses() -> list[str]:
    ip = shutil.which("ip")
    if ip:
        result = _run_command([ip, "-o", "-4", "addr", "show", "scope", "global"], timeout=2.0)
        if result.returncode == 0:
            addresses: list[str] = []
            for line in result.stdout.splitlines():
                parts = line.split()
                if "inet" not in parts:
                    continue
                raw = parts[parts.index("inet") + 1]
                addresses.append(raw.split("/", 1)[0])
            if addresses:
                return sorted(set(addresses))

    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except socket.gaierror:
        return []
    addresses = {item[4][0] for item in infos if not item[4][0].startswith("127.")}
    return sorted(addresses)


def _load_average() -> tuple[float, float, float] | None:
    try:
        one, five, fifteen = os.getloadavg()
    except OSError:
        return None
    return (round(one, 2), round(five, 2), round(fifteen, 2))


def _temperature_c() -> float | None:
    for path in sorted(Path("/sys/class/thermal").glob("thermal_zone*/temp")):
        try:
            raw = path.read_text(encoding="utf-8").strip()
            value = float(raw)
        except (OSError, ValueError):
            continue
        if value > 1000:
            value /= 1000.0
        if -40 <= value <= 140:
            return round(value, 1)
    return None


def _parse_systemctl_show(output: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in output.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        fields[key] = value
    return fields


def _parse_pid(value: str) -> int | None:
    try:
        pid = int(value)
    except ValueError:
        return None
    return pid if pid > 0 else None


def _run_command(args: list[str], timeout: float = 4.0) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            args,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(args=args, returncode=1, stdout="", stderr=str(exc))


def _command_message(result: subprocess.CompletedProcess[str]) -> str:
    output = (result.stderr or result.stdout or f"exit code {result.returncode}").strip()
    return output[-500:]
