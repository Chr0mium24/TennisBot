"""Calibration core package.

This package is the new home for reusable calibration code. Experiment scripts
should call into this package instead of importing algorithms from each other.
"""

from tennisbotcv.calibration.models import (
    ArtifactStatus,
    CalibrationArtifact,
    CharucoBoardSummary,
    CharucoMonoCalibrationReport,
    CharucoMonoDetectionSummary,
    CharucoMonoSource,
    CharucoStereoDetectionSummary,
    CharucoStereoIntrinsicsSource,
    CharucoStereoMetadata,
    RobustStereoBallMatchPreview,
    RobustStereoBallReport,
    RobustStereoBallScore,
    RobustStereoBallSettings,
    StereoExtrinsicsPayload,
    ValidationGateResult,
)

__all__ = [
    "ArtifactStatus",
    "CalibrationArtifact",
    "CharucoBoardSummary",
    "CharucoMonoCalibrationReport",
    "CharucoMonoDetectionSummary",
    "CharucoMonoSource",
    "CharucoStereoDetectionSummary",
    "CharucoStereoIntrinsicsSource",
    "CharucoStereoMetadata",
    "RobustStereoBallMatchPreview",
    "RobustStereoBallReport",
    "RobustStereoBallScore",
    "RobustStereoBallSettings",
    "StereoExtrinsicsPayload",
    "ValidationGateResult",
]
