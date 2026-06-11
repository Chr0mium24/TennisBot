from __future__ import annotations

from pathlib import Path

import pytest

from camera_calib_lab.experiments.config import experiment_config_from_mapping
from camera_calib_lab.io.yaml_io import read_yaml
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry
from camera_calib_lab.registries.metrics import metric_registry


EXPERIMENT_DEFINITIONS = tuple(sorted(Path("experiments/definitions").glob("*.yaml")))


@pytest.mark.parametrize("config_path", EXPERIMENT_DEFINITIONS)
def test_experiment_definition_references_registered_methods_and_metrics(config_path: Path) -> None:
    load_builtin_plugins()
    config = experiment_config_from_mapping(read_yaml(config_path))

    assert config.experiment_id == config_path.stem
    assert config.dataset.get("source")
    topology = config.dataset.get("topology")
    assert topology in {"mono", "stereo"}
    assert config.outputs.get("run_dir") == f"runs/experiments/{config.experiment_id}"

    for method_id in config.methods:
        method = method_registry.get(method_id)
        assert method.topology == topology

    metric_ids = [config.metrics.get("primary"), *config.metrics.get("secondary", ())]
    for metric_id in metric_ids:
        assert isinstance(metric_id, str)
        metric_registry.get(metric_id)
