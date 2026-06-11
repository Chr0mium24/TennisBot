from __future__ import annotations

from pathlib import Path
from typing import Any

from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.io.yaml_io import read_yaml, write_yaml
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.simulators import simulator_registry


PIPELINE = "simulation"


def run_simulation_session(config_path: Path, output_dir: Path) -> dict[str, Any]:
    raw_config = read_yaml(config_path)
    simulation_config = simulation_session_config(raw_config)
    load_builtin_plugins()
    simulator = simulator_registry.get(str(simulation_config.get("simulator", "synthetic.session")))
    result = simulator.simulate(simulation_config)
    status = str(result.get("status", "blocked"))

    output_dir.mkdir(parents=True, exist_ok=True)
    config_output = output_dir / "config.yaml"
    observations_output = output_dir / "observations.json"
    ground_truth_output = output_dir / "ground_truth.json"
    manifest_output = output_dir / "manifest.json"
    summary_output = output_dir / "summary.md"

    write_yaml(config_output, raw_config)
    write_json(observations_output, dict(result.get("observations", {})))
    write_json(ground_truth_output, dict(result.get("ground_truth", {})))
    manifest = {
        "schema_version": 1,
        "status": status,
        "simulator": simulator.id,
        "source_config": str(config_path),
        "output_dir": str(output_dir),
        "topology": simulation_config.get("topology"),
        "target_type": simulation_config.get("target_type"),
        "artifacts": {
            "config": str(config_output),
            "observations": str(observations_output),
            "ground_truth": str(ground_truth_output),
            "summary": str(summary_output),
        },
        "simulation_config": simulation_config,
    }
    write_json(manifest_output, manifest)
    summary_output.write_text(simulation_session_summary(manifest), encoding="utf-8")
    return manifest


def simulation_session_config(raw_config: dict[str, Any]) -> dict[str, Any]:
    dataset = raw_config.get("dataset", raw_config)
    if not isinstance(dataset, dict):
        raise ValueError("simulation session config must be a mapping or contain a dataset mapping")
    image_size = dataset.get("image_size", raw_config.get("image_size", (640, 480)))
    if not isinstance(image_size, (list, tuple)) or len(image_size) != 2:
        raise ValueError("simulation image_size must be a two-item sequence")
    topology = str(dataset.get("topology", raw_config.get("topology", "mono")))
    target_type = normalize_target_type(str(dataset.get("target_type", dataset.get("target", raw_config.get("target_type", "checkerboard")))))
    view_count = int(dataset.get("view_count", raw_config.get("view_count", 8)))
    config = {
        "simulator": str(dataset.get("simulator", raw_config.get("simulator", "synthetic.session"))),
        "topology": topology,
        "target_type": target_type,
        "image_size": [int(image_size[0]), int(image_size[1])],
        "seed": int(dataset.get("seed", raw_config.get("seed", 20260611))),
        "noise_px": float(dataset.get("noise_px", raw_config.get("noise_px", noise_px_from_level(str(raw_config.get("noise_level", "low")))))),
    }
    if topology == "stereo":
        config["pair_count"] = int(dataset.get("pair_count", raw_config.get("pair_count", view_count)))
        config["baseline_m"] = float(dataset.get("baseline_m", raw_config.get("baseline_m", 0.08)))
    else:
        config["view_count"] = view_count
    return config


def normalize_target_type(value: str) -> str:
    aliases = {
        "checkerboard.board": "checkerboard",
        "charuco.board": "charuco",
        "circle_grid.board": "circle_grid",
        "phase.screen": "phase_screen",
    }
    return aliases.get(value, value)


def noise_px_from_level(level: str) -> float:
    return {
        "none": 0.0,
        "low": 0.05,
        "medium": 0.15,
        "high": 0.35,
    }.get(level, 0.05)


def simulation_session_summary(manifest: dict[str, Any]) -> str:
    return "\n".join(
        [
            "# Simulation Session",
            "",
            f"- status: {manifest['status']}",
            f"- simulator: {manifest['simulator']}",
            f"- topology: {manifest['topology']}",
            f"- target_type: {manifest['target_type']}",
            f"- observations: {manifest['artifacts']['observations']}",
            f"- ground_truth: {manifest['artifacts']['ground_truth']}",
            "",
        ]
    )
