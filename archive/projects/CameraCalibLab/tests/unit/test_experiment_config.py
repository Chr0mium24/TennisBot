from __future__ import annotations

import pytest

from camera_calib_lab.experiments.config import experiment_config_from_mapping


def valid_payload() -> dict[str, object]:
    return {
        "id": "config_validation_smoke",
        "title": "Config Validation Smoke",
        "dataset": {"source": "synthetic", "topology": "mono"},
        "methods": ["checkerboard.mono.opencv"],
        "metrics": {"primary": "validation_rms_px"},
        "outputs": {"run_dir": "runs/experiments/config_validation_smoke"},
    }


def test_experiment_config_from_mapping_accepts_valid_payload() -> None:
    config = experiment_config_from_mapping(valid_payload())

    assert config.experiment_id == "config_validation_smoke"
    assert config.title == "Config Validation Smoke"
    assert config.methods == ("checkerboard.mono.opencv",)
    assert config.dataset["source"] == "synthetic"


@pytest.mark.parametrize("field_name", ("id", "title"))
def test_experiment_config_requires_non_empty_string_fields(field_name: str) -> None:
    payload = valid_payload()
    payload[field_name] = ""

    with pytest.raises(ValueError, match=f"non-empty string field: {field_name}"):
        experiment_config_from_mapping(payload)


@pytest.mark.parametrize("methods", ([], "checkerboard.mono.opencv"))
def test_experiment_config_requires_non_empty_methods_list(methods: object) -> None:
    payload = valid_payload()
    payload["methods"] = methods

    with pytest.raises(ValueError, match="non-empty methods list"):
        experiment_config_from_mapping(payload)


def test_experiment_config_requires_method_ids_to_be_strings() -> None:
    payload = valid_payload()
    payload["methods"] = ["checkerboard.mono.opencv", ""]

    with pytest.raises(ValueError, match="methods must be non-empty strings"):
        experiment_config_from_mapping(payload)


@pytest.mark.parametrize("field_name", ("dataset", "metrics", "outputs"))
def test_experiment_config_requires_mapping_fields(field_name: str) -> None:
    payload = valid_payload()
    payload[field_name] = []

    with pytest.raises(ValueError, match=f"field must be a mapping: {field_name}"):
        experiment_config_from_mapping(payload)
