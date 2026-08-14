#!/usr/bin/env python3

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
from typing import Any

from tennisbotcv.calibration.diagnostics.algorithm_matrix import (
    build_algorithm_matrix,
    load_or_build_scorecard,
    write_summary as write_algorithm_matrix_summary,
)
from tennisbotcv.calibration.diagnostics.readiness import (
    build_readiness_report,
    write_summary as write_readiness_summary,
)
from tennisbotcv.calibration.diagnostics.scorecard import (
    build_scorecard,
    write_summary as write_scorecard_summary,
)
from tennisbotcv.calibration.reports.rms_summary import generate_rms_summary
from tennisbotcv.calibration.reports.robust_stereo_html import generate_robust_stereo_html
from tennisbotcv.calibration.targets.phase_asset_generator import generate_assets
from tennisbotcv.calibration.targets.charuco import CharucoBoardSpec, write_charuco_board_image
from tennisbotcv.calibration.targets.phase_assets import (
    load_manifest,
    validate_assets,
    write_overlay as write_asset_overlay,
    write_summary as write_asset_summary,
)
from tennisbotcv.calibration.targets.phase_schema import ACTIVE_PATTERNS
from tennisbotcv.calibration.workflows.active_phase_capture import (
    DEFAULT_MANIFEST,
    DEFAULT_SESSION_ROOT,
    PhaseSessionPlanConfig,
    build_session_plan,
    resolve_session_dir,
    write_session,
)
from tennisbotcv.calibration.workflows.phase_capture_batch import (
    load_batch,
    validate_batch,
    write_batch_summary,
    write_batch_template,
)
from tennisbotcv.calibration.workflows.stereo_pair_extraction import extract_stereo_pairs
from tennisbotcv.calibration.workflows.phase_capture_batch_builder import (
    build_batches,
    write_summary as write_batch_build_summary,
)
from tennisbotcv.calibration.workflows.charuco_pair_review import run_charuco_pair_review
from tennisbotcv.calibration.workflows.phase_capture_corners import (
    propose_corners,
    write_overlay as write_corner_overlay,
    write_summary as write_corner_summary,
)
from tennisbotcv.calibration.workflows.phase_capture_sequence import (
    load_asset_frames,
    load_capture_frames,
    resolve_capture_paths,
    target_plane_corners,
    validate_capture_sequence,
    write_rectified_overlay,
    write_summary as write_sequence_summary,
)
from tennisbotcv.calibration.workflows.phase_degradation_gate import (
    run_degradation_gate_sweep,
    write_summary as write_degradation_gate_summary,
)
from tennisbotcv.calibration.workflows.phase_package_export import (
    artifact_failures,
    artifact_recommended_actions,
    build_package_report,
    dedupe_strings,
    package_artifact_reference,
    unlink_artifacts,
    write_mono_intrinsics,
    write_opencv_stereo_yaml,
    write_project_stereo_calibration,
    write_summary as write_package_summary,
)
from tennisbotcv.calibration.workflows.phase_package_verify import (
    resolve_package_path,
    verify_package,
    write_summary as write_package_verify_summary,
)
from tennisbotcv.calibration.workflows.phase_route_fixture import (
    prepare_workspace,
    run_fixture,
    write_summary as write_fixture_summary,
)
from tennisbotcv.calibration.workflows.phase_route_handoff import (
    build_handoff_report,
    write_summary as write_handoff_summary,
)
from tennisbotcv.calibration.workflows.phase_route_preflight import (
    build_preflight_report,
    write_summary as write_preflight_summary,
)
from tennisbotcv.calibration.workflows.phase_route_runner import (
    DEFAULT_LEFT_BATCH_MANIFEST,
    DEFAULT_LEFT_ROOT,
    DEFAULT_RIGHT_BATCH_MANIFEST,
    DEFAULT_RIGHT_ROOT,
    DEFAULT_RUNS_ROOT,
    apply_session_dir_defaults,
    effective_left_batch_manifest,
    effective_right_batch_manifest,
    format_command,
    preflight_only_steps,
    route_steps,
    run_handoff,
    run_steps,
    write_summary as write_route_run_summary,
)
from tennisbotcv.calibration.workflows.imaging_chain_sensitivity import run_imaging_chain_sensitivity
from tennisbotcv.calibration.workflows.circle_grid_rehearsal import run_circle_grid_rehearsal
from tennisbotcv.calibration.workflows.charuco_rehearsal import run_charuco_rehearsal
from tennisbotcv.calibration.workflows.board_warp_sensitivity import run_board_warp_sensitivity
from tennisbotcv.calibration.workflows.warped_board_image_rehearsal import run_warped_board_image_rehearsal
from tennisbotcv.calibration.workflows.joint_board_bundle_adjustment import run_joint_board_bundle_adjustment
from tennisbotcv.calibration.workflows.phase_grid_reprojection_rehearsal import run_phase_grid_reprojection
from tennisbotcv.calibration.workflows.phase_fullboard_photometric_rehearsal import (
    run_phase_fullboard_photometric_rehearsal,
)
from tennisbotcv.calibration.workflows.phase_pattern_rehearsal import run_phase_pattern_rehearsal
from tennisbotcv.calibration.workflows.phase_reprojection_validation_sweep import (
    run_phase_reprojection_validation_sweep,
)
from tennisbotcv.calibration.workflows.pose_coverage_sensitivity import run_pose_coverage_sensitivity
from tennisbotcv.calibration.workflows.discocal_integration import run_discocal_integration
from tennisbotcv.calibration.workflows.phase_session_audit import (
    DEFAULT_MANIFEST as DEFAULT_AUDIT_MANIFEST,
    build_audit_report,
    write_summary as write_audit_summary,
)
from tennisbotcv.calibration.workflows.real_mono_calibration import (
    calibrate_real_phase_captures,
    resolve_capture_results,
    write_summary as write_mono_summary,
)
from tennisbotcv.calibration.workflows.real_charuco_mono_calibration import run_mono_charuco_calibration
from tennisbotcv.calibration.workflows.real_charuco_stereo_calibration import run_stereo_charuco_calibration
from tennisbotcv.calibration.workflows.real_charuco_refine import run_real_charuco_refinement
from tennisbotcv.calibration.workflows.robust_stereo_ball_calibration import run_robust_stereo_ball_calibration
from tennisbotcv.calibration.workflows.real_stereo_calibration import (
    calibrate_stereo_phase_captures,
    resolve_paired_results,
    write_summary as write_stereo_summary,
)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.handler(args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Unified calibration CLI for active-phase targets, capture gates, diagnostics, and packaging."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_target_commands(subparsers)
    add_capture_commands(subparsers)
    add_calibrate_commands(subparsers)
    add_route_commands(subparsers)
    add_package_commands(subparsers)
    add_report_commands(subparsers)
    add_experiment_commands(subparsers)
    return parser


def add_target_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    target = subparsers.add_parser("target", help="Target asset commands")
    target_subparsers = target.add_subparsers(dest="target_command", required=True)

    generate = target_subparsers.add_parser("generate-phase", help="Export active phase target frames")
    generate.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_target_assets")
    generate.add_argument("--width", type=int, default=640)
    generate.add_argument("--height", type=int, default=360)
    generate.add_argument("--cols", type=int, default=6)
    generate.add_argument("--rows", type=int, default=4)
    generate.add_argument("--board-spacing", type=float, default=70.0)
    generate.add_argument("--board-margin", type=float, default=58.0)
    generate.add_argument("--active-pattern", choices=ACTIVE_PATTERNS, default="fringe_xy_multifrequency")
    generate.add_argument("--ring-pitch", type=float, default=20.0)
    generate.add_argument("--lowfreq-multiplier", type=float, default=4.0)
    generate.add_argument("--phase-steps", type=int, default=4)
    generate.add_argument("--seed", type=int, default=20260610)
    generate.add_argument("--grid-validation-patch", type=int, default=48)
    generate.add_argument("--screen-ppi", type=float, default=0.0)
    generate.add_argument("--frame-hold-ms", type=int, default=900)
    generate.set_defaults(handler=target_generate_phase)

    validate = target_subparsers.add_parser("validate-phase-assets", help="Validate exported phase target frames")
    validate.add_argument("--manifest", default="runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json")
    validate.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_target_assets_validation")
    validate.add_argument("--patch-size", type=int, default=48)
    validate.add_argument("--max-decode-rms", type=float, default=0.02)
    validate.add_argument("--max-decode-p95", type=float, default=0.03)
    validate.add_argument("--max-clip-fraction", type=float, default=0.005)
    validate.add_argument("--allow-failed-gate", action="store_true")
    validate.set_defaults(handler=target_validate_phase_assets)

    charuco = target_subparsers.add_parser("generate-charuco", help="Generate a printable ChArUco board image")
    charuco.add_argument("--output", required=True)
    charuco.add_argument("--squares-x", type=int, default=7)
    charuco.add_argument("--squares-y", type=int, default=5)
    charuco.add_argument("--square-length", type=float, default=0.04)
    charuco.add_argument("--marker-length", type=float, default=0.03)
    charuco.add_argument("--dictionary", default="DICT_4X4_50")
    charuco.add_argument("--dpi", type=int, default=300)
    charuco.add_argument("--margin-px", type=int, default=60)
    charuco.set_defaults(handler=target_generate_charuco)


def add_capture_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    capture = subparsers.add_parser("capture", help="Active phase capture preparation and gates")
    capture_subparsers = capture.add_subparsers(dest="capture_command", required=True)

    plan = capture_subparsers.add_parser("plan-session", help="Create a phase capture session skeleton")
    plan.add_argument("--session-root", default=DEFAULT_SESSION_ROOT)
    plan.add_argument("--session-name", default="")
    plan.add_argument("--manifest", default=DEFAULT_MANIFEST)
    plan.add_argument("--views", type=int, default=12)
    plan.add_argument("--output", default="")
    plan.add_argument("--allow-existing", action="store_true")
    plan.add_argument("--dry-run", action="store_true")
    plan.set_defaults(handler=capture_plan_session)

    audit = capture_subparsers.add_parser("audit-session", help="Audit a left/right capture session")
    audit.add_argument("--session-dir", required=True)
    audit.add_argument("--manifest", default=DEFAULT_AUDIT_MANIFEST)
    audit.add_argument("--output", default="")
    audit.add_argument("--view-glob", default="view*")
    audit.add_argument("--min-views", type=int, default=6)
    audit.add_argument("--min-pairs", type=int, default=6)
    audit.add_argument("--min-frame-dynamic-range", type=float, default=16.0)
    audit.add_argument("--max-sequence-mean-residual", type=float, default=6.0)
    audit.add_argument("--min-sequence-mean-correlation", type=float, default=0.75)
    audit.add_argument("--allow-failed-gate", action="store_true")
    audit.set_defaults(handler=capture_audit_session)

    corners = capture_subparsers.add_parser("propose-corners", help="Propose image corners for a captured view")
    add_manifest_output_args(corners, "phase_capture_corner_proposal")
    add_frame_source_args(corners)
    corners.add_argument("--min-area-fraction", type=float, default=0.02)
    corners.add_argument("--max-area-fraction", type=float, default=0.98)
    corners.add_argument("--no-refine-corners", action="store_true")
    corners.add_argument("--no-phase-correction", action="store_true")
    corners.add_argument("--patch-size", type=int, default=48)
    corners.add_argument("--refine-stride", type=int, default=8)
    corners.add_argument("--refine-radius", type=float, default=24.0)
    corners.add_argument("--allow-failed-gate", action="store_true")
    corners.set_defaults(handler=capture_propose_corners)

    sequence = capture_subparsers.add_parser("validate-sequence", help="Validate one captured phase sequence")
    add_manifest_output_args(sequence, "phase_capture_sequence_validation")
    add_frame_source_args(sequence)
    sequence.add_argument("--image-corners", default="")
    add_sequence_gate_args(sequence)
    sequence.add_argument("--allow-failed-gate", action="store_true")
    sequence.set_defaults(handler=capture_validate_sequence)

    batch = capture_subparsers.add_parser("validate-batch", help="Validate many captured phase views")
    batch.add_argument("--batch-manifest", default="captures/phase_capture_batch.json")
    batch.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_capture_sequences")
    batch.add_argument("--allow-failed-gate", action="store_true")
    batch.add_argument("--write-template", default="")
    batch.add_argument("--template-views", type=int, default=12)
    batch.add_argument("--template-frames-root", default="captures")
    batch.add_argument("--template-target-manifest", default="runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json")
    batch.set_defaults(handler=capture_validate_batch)

    build = capture_subparsers.add_parser("build-batches", help="Build left/right batch manifests from raw views")
    build.add_argument("--manifest", default="runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json")
    build.add_argument("--left-root", default="captures/left")
    build.add_argument("--right-root", default="captures/right")
    build.add_argument("--view-glob", default="view*")
    build.add_argument("--left-batch-output", default="")
    build.add_argument("--right-batch-output", default="")
    build.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_capture_batch_build")
    build.add_argument("--min-views", type=int, default=6)
    build.add_argument("--min-pairs", type=int, default=6)
    build.add_argument("--min-area-fraction", type=float, default=0.02)
    build.add_argument("--max-area-fraction", type=float, default=0.98)
    build.add_argument("--no-refine-corners", action="store_true")
    build.add_argument("--no-phase-correction", action="store_true")
    build.add_argument("--skip-batch-preview", action="store_true")
    build.add_argument("--patch-size", type=int, default=48)
    build.add_argument("--refine-stride", type=int, default=8)
    build.add_argument("--refine-radius", type=float, default=24.0)
    build.add_argument("--allow-failed-gate", action="store_true")
    build.set_defaults(handler=capture_build_batches)

    extract = capture_subparsers.add_parser("extract-stereo-pairs", help="Extract synchronized stereo frame pairs from videos")
    extract.add_argument("--left-video", required=True)
    extract.add_argument("--right-video", required=True)
    extract.add_argument("--output-dir", required=True)
    extract.add_argument("--every-n", type=int, default=15)
    extract.add_argument("--max-pairs", type=int, default=40)
    extract.add_argument("--prefix", default="pair")
    extract.set_defaults(handler=capture_extract_stereo_pairs)

    review = capture_subparsers.add_parser("review-charuco-pairs", help="Review paired ChArUco images in a browser")
    review.add_argument("--pairs-dir", help="Directory containing left/ and right/ subdirectories")
    review.add_argument("--left-dir")
    review.add_argument("--right-dir")
    review.add_argument("--output-dir")
    review.add_argument("--squares-x", type=int, default=7)
    review.add_argument("--squares-y", type=int, default=5)
    review.add_argument("--square-length", type=float, default=0.04)
    review.add_argument("--marker-length", type=float, default=0.03)
    review.add_argument("--dictionary", default="DICT_4X4_50")
    review.add_argument("--min-corners", type=int, default=16)
    review.add_argument("--min-common", type=int, default=12)
    review.add_argument("--preview-max-width", type=int, default=1800)
    review.add_argument("--export-mode", choices=["copy", "symlink"], default="copy")
    review.add_argument("--host", default="127.0.0.1")
    review.add_argument("--port", type=int, default=8765)
    review.add_argument("--no-browser", action="store_true")
    review.add_argument("--init-only", action="store_true", help="Initialize review outputs and exit without serving.")
    review.set_defaults(handler=capture_review_charuco_pairs)

    preflight = capture_subparsers.add_parser("preflight", help="Preflight paired batch manifests")
    preflight.add_argument("--manifest", default="runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json")
    preflight.add_argument("--left-batch-manifest", default="captures/left/phase_capture_batch.json")
    preflight.add_argument("--right-batch-manifest", default="captures/right/phase_capture_batch.json")
    preflight.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_capture_route_preflight")
    preflight.add_argument("--min-views", type=int, default=6)
    preflight.add_argument("--min-pairs", type=int, default=6)
    preflight.add_argument("--min-corner-area-px", type=float, default=100.0)
    preflight.add_argument("--min-center-span-x", type=float, default=0.12)
    preflight.add_argument("--min-center-span-y", type=float, default=0.10)
    preflight.add_argument("--min-area-range-ratio", type=float, default=1.15)
    preflight.add_argument("--allow-weak-coverage", action="store_true")
    preflight.add_argument("--allow-failed-gate", action="store_true")
    preflight.set_defaults(handler=capture_preflight)

    degradation = capture_subparsers.add_parser(
        "degradation-sweep",
        help="Stress-test phase capture gates on degraded target asset frames",
    )
    degradation.add_argument(
        "--manifest",
        default="runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json",
    )
    degradation.add_argument(
        "--output",
        default="runs/calibration_precision_rehearsal/phase_capture_degradation_gate_sweep",
    )
    add_sequence_gate_args(degradation)
    degradation.add_argument("--allow-failed-gate", action="store_true")
    degradation.set_defaults(handler=capture_degradation_sweep)


def add_calibrate_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    calibrate = subparsers.add_parser("calibrate", help="Calibration solvers")
    calibrate_subparsers = calibrate.add_subparsers(dest="calibrate_command", required=True)

    mono = calibrate_subparsers.add_parser("mono-phase", help="Calibrate mono intrinsics from phase gates")
    mono.add_argument("--manifest", default="runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json")
    mono.add_argument("--capture-root", default="runs/calibration_precision_rehearsal/phase_capture_sequences")
    mono.add_argument("--capture-results", default="")
    mono.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_capture_real_calibration")
    mono.add_argument("--min-views", type=int, default=6)
    mono.add_argument("--validation-views", type=int, default=2)
    mono.add_argument("--cross-validation-folds", type=int, default=3)
    mono.add_argument("--allow-self-test-capture", action="store_true")
    mono.add_argument("--allow-failed-gate", action="store_true")
    mono.set_defaults(handler=calibrate_mono_phase)

    mono_charuco = calibrate_subparsers.add_parser("mono-charuco", help="Calibrate one camera from ChArUco images")
    mono_charuco.add_argument("--image-dir", required=True)
    mono_charuco.add_argument("--output", required=True)
    mono_charuco.add_argument("--camera", default="cam1")
    mono_charuco.add_argument("--ssh-path", default="")
    mono_charuco.add_argument("--selection", default="")
    mono_charuco.add_argument("--squares-x", type=int, default=7)
    mono_charuco.add_argument("--squares-y", type=int, default=5)
    mono_charuco.add_argument("--square-length", type=float, default=0.04)
    mono_charuco.add_argument("--marker-length", type=float, default=0.03)
    mono_charuco.add_argument("--measured-square-length-mm", type=float, default=0.0)
    mono_charuco.add_argument("--dictionary", default="DICT_4X4_50")
    mono_charuco.add_argument("--min-corners", type=int, default=6)
    mono_charuco.add_argument("--min-images", type=int, default=3)
    mono_charuco.add_argument("--detect-width", type=int, default=0)
    mono_charuco.add_argument("--annotate-dir", default="")
    mono_charuco.add_argument("--annotate-width", type=int, default=1280)
    mono_charuco.set_defaults(handler=calibrate_mono_charuco)

    stereo = calibrate_subparsers.add_parser("stereo-phase", help="Calibrate stereo extrinsics from paired phase gates")
    stereo.add_argument("--manifest", default="runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json")
    stereo.add_argument("--left-root", default="runs/calibration_precision_rehearsal/phase_capture_sequences_left")
    stereo.add_argument("--right-root", default="runs/calibration_precision_rehearsal/phase_capture_sequences_right")
    stereo.add_argument("--left-results", default="")
    stereo.add_argument("--right-results", default="")
    stereo.add_argument("--left-mono-calibration", default="")
    stereo.add_argument("--right-mono-calibration", default="")
    stereo.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_capture_stereo_calibration")
    stereo.add_argument("--min-pairs", type=int, default=6)
    stereo.add_argument("--validation-pairs", type=int, default=2)
    stereo.add_argument("--cross-validation-folds", type=int, default=3)
    stereo.add_argument("--allow-self-test-capture", action="store_true")
    stereo.add_argument("--allow-failed-gate", action="store_true")
    stereo.set_defaults(handler=calibrate_stereo_phase)

    stereo_charuco = calibrate_subparsers.add_parser("stereo-charuco", help="Calibrate a stereo rig from paired ChArUco images")
    stereo_charuco.add_argument("--left-dir", required=True)
    stereo_charuco.add_argument("--right-dir", required=True)
    stereo_charuco.add_argument("--output", required=True)
    stereo_charuco.add_argument("--left-intrinsics", default="")
    stereo_charuco.add_argument("--right-intrinsics", default="")
    stereo_charuco.add_argument("--squares-x", type=int, default=7)
    stereo_charuco.add_argument("--squares-y", type=int, default=5)
    stereo_charuco.add_argument("--square-length", type=float, default=0.04)
    stereo_charuco.add_argument("--marker-length", type=float, default=0.03)
    stereo_charuco.add_argument("--dictionary", default="DICT_4X4_50")
    stereo_charuco.add_argument("--min-corners", type=int, default=6)
    stereo_charuco.add_argument("--min-pairs", type=int, default=3)
    stereo_charuco.add_argument("--detect-width", type=int, default=0)
    stereo_charuco.set_defaults(handler=calibrate_stereo_charuco)

    robust_ball = calibrate_subparsers.add_parser(
        "robust-stereo-ball",
        help="Refine stereo extrinsics from tennis-ball correspondences with fixed intrinsics",
    )
    robust_ball.add_argument("--calibration", required=True, help="Seed stereo calibration JSON.")
    robust_ball.add_argument("--output", required=True, help="Output optimization report JSON.")
    robust_ball.add_argument("--output-calibration", default="", help="Optional updated stereo calibration JSON.")
    robust_source = robust_ball.add_mutually_exclusive_group(required=True)
    robust_source.add_argument("--left-label-dir", help="YOLO label directory for cam1/left frames.")
    robust_source.add_argument("--left-video", help="Left video path. Requires --right-video and models.")
    robust_ball.add_argument("--right-label-dir", help="YOLO label directory for cam2/right frames.")
    robust_ball.add_argument("--image-size", default="", help="Image size for YOLO labels, e.g. 3840x2160.")
    robust_ball.add_argument("--label-session", default="", help="Optional session prefix filter for label input.")
    robust_ball.add_argument("--right-video", default="", help="Right video path.")
    robust_ball.add_argument("--left-model", default="", help="YOLO model for left video.")
    robust_ball.add_argument("--right-model", default="", help="YOLO model for right video; defaults to --left-model.")
    robust_ball.add_argument("--confidence", type=float, default=0.25)
    robust_ball.add_argument("--class-id", type=int, default=0)
    robust_ball.add_argument("--imgsz", type=int, default=0)
    robust_ball.add_argument("--device", default="")
    robust_ball.add_argument("--frame-start", type=int, default=0)
    robust_ball.add_argument("--frame-end", type=int, default=0)
    robust_ball.add_argument("--stride", type=int, default=1)
    robust_ball.add_argument("--max-frames", type=int, default=0)
    robust_ball.add_argument("--right-frame-offset", type=int, default=0)
    robust_ball.add_argument("--auto-frame-offset-search-radius", type=int, default=0)
    robust_ball.add_argument("--iterations", type=int, default=2000)
    robust_ball.add_argument("--subset-size", type=int, default=12)
    robust_ball.add_argument("--essential-threshold", type=float, default=0.002)
    robust_ball.add_argument("--inlier-angle-deg", type=float, default=0.15)
    robust_ball.add_argument("--min-inliers", type=int, default=20)
    robust_ball.add_argument("--refine-rounds", type=int, default=2)
    robust_ball.add_argument("--seed", type=int, default=20260606)
    robust_ball.add_argument("--max-pairs", type=int, default=0)
    robust_ball.set_defaults(handler=calibrate_robust_stereo_ball)

    charuco_refine = calibrate_subparsers.add_parser(
        "real-charuco-refine",
        help="Apply saddle photometric refinement to real ChArUco images",
    )
    charuco_refine.add_argument("--image-dir", required=True)
    charuco_refine.add_argument("--output", required=True)
    charuco_refine.add_argument("--squares-x", type=int, default=7)
    charuco_refine.add_argument("--squares-y", type=int, default=5)
    charuco_refine.add_argument("--square-length", type=float, default=0.0587)
    charuco_refine.add_argument("--marker-length", type=float, default=0.044025)
    charuco_refine.add_argument("--dictionary", default="DICT_4X4_50")
    charuco_refine.add_argument("--min-corners", type=int, default=10)
    charuco_refine.add_argument("--min-images", type=int, default=8)
    charuco_refine.add_argument("--detect-width", type=int, default=1920)
    charuco_refine.add_argument("--calibration-model", choices=["standard5", "rational8"], default="standard5")
    charuco_refine.add_argument("--saddle-patch-radius", type=int, default=8)
    charuco_refine.add_argument("--saddle-iterations", type=int, default=15)
    charuco_refine.add_argument("--saddle-rounds", type=int, default=2)
    charuco_refine.add_argument("--max-displacement-px", type=float, default=2.5)
    charuco_refine.add_argument("--no-annotations", action="store_true")
    charuco_refine.set_defaults(handler=calibrate_real_charuco_refine)


def add_route_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    route = subparsers.add_parser("route", help="Calibration route diagnostics and orchestration")
    route_subparsers = route.add_subparsers(dest="route_command", required=True)

    scorecard = route_subparsers.add_parser("scorecard", help="Build route scorecard")
    scorecard.add_argument("--runs-root", default=DEFAULT_RUNS_ROOT)
    scorecard.add_argument("--output", default="runs/calibration_precision_rehearsal/route_scorecard")
    scorecard.add_argument("--required-source-root", action="append", default=[])
    scorecard.set_defaults(handler=route_scorecard)

    matrix = route_subparsers.add_parser("algorithm-matrix", help="Build algorithm matrix from scorecard")
    matrix.add_argument("--runs-root", default=DEFAULT_RUNS_ROOT)
    matrix.add_argument("--scorecard", default="runs/calibration_precision_rehearsal/route_scorecard/scorecard.json")
    matrix.add_argument("--output", default="runs/calibration_precision_rehearsal/algorithm_route_matrix")
    matrix.add_argument("--required-source-root", action="append", default=[])
    matrix.add_argument("--allow-partial-exit", action="store_true")
    matrix.set_defaults(handler=route_algorithm_matrix)

    readiness = route_subparsers.add_parser("readiness", help="Gate route readiness")
    readiness.add_argument("--runs-root", default=DEFAULT_RUNS_ROOT)
    readiness.add_argument("--scorecard", default="runs/calibration_precision_rehearsal/route_scorecard/scorecard.json")
    readiness.add_argument("--output", default="runs/calibration_precision_rehearsal/route_readiness")
    readiness.add_argument("--required-source-root", action="append", default=[])
    readiness.add_argument("--allow-self-test-capture", action="store_true")
    readiness.add_argument("--max-validation-rms", type=float, default=0.005)
    readiness.add_argument("--max-cv-rms", type=float, default=0.005)
    readiness.add_argument("--max-stereo-rms", type=float, default=0.005)
    readiness.add_argument("--allow-blocked-exit", action="store_true")
    readiness.set_defaults(handler=route_readiness)

    run = route_subparsers.add_parser("run", help="Run the real two-camera phase calibration route")
    add_route_run_args(run)
    run.set_defaults(handler=route_run)

    fixture = route_subparsers.add_parser("fixture", help="Run synthetic full-route fixture")
    fixture.add_argument("--manifest", default="runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json")
    fixture.add_argument("--baseline-runs-root", default=DEFAULT_RUNS_ROOT)
    fixture.add_argument("--output", default="")
    fixture.add_argument("--views", type=int, default=8)
    fixture.add_argument("--image-width", type=int, default=960)
    fixture.add_argument("--image-height", type=int, default=540)
    fixture.add_argument("--batch-route", action="store_true")
    fixture.add_argument("--keep-temp", action="store_true")
    fixture.add_argument("--allow-existing-output", action="store_true")
    fixture.set_defaults(handler=route_fixture)

    handoff = route_subparsers.add_parser("handoff", help="Build route handoff report")
    handoff.add_argument("--runs-root", default=DEFAULT_RUNS_ROOT)
    handoff.add_argument("--session-dir", default="")
    handoff.add_argument("--output", default="")
    handoff.add_argument("--allow-blocked-exit", action="store_true")
    handoff.set_defaults(handler=route_handoff)


def add_package_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    package = subparsers.add_parser("package", help="Calibration package export and verification")
    package_subparsers = package.add_subparsers(dest="package_command", required=True)

    export = package_subparsers.add_parser("export", help="Export final calibration package")
    export.add_argument("--runs-root", default=DEFAULT_RUNS_ROOT)
    export.add_argument("--left-mono", default="")
    export.add_argument("--right-mono", default="")
    export.add_argument("--stereo", default="")
    export.add_argument("--readiness", default="")
    export.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_calibration_package")
    export.add_argument("--allow-failed-package", action="store_true")
    export.set_defaults(handler=package_export)

    verify = package_subparsers.add_parser("verify", help="Verify final calibration package")
    verify.add_argument("--package", default="")
    verify.add_argument("--package-dir", default="runs/calibration_precision_rehearsal/phase_calibration_package")
    verify.add_argument("--output", default="")
    verify.add_argument("--allow-failed-package", action="store_true")
    verify.set_defaults(handler=package_verify)


def add_report_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    report = subparsers.add_parser("report", help="Calibration report rendering")
    report_subparsers = report.add_subparsers(dest="report_command", required=True)

    robust = report_subparsers.add_parser("robust-stereo-html", help="Render a robust stereo report as HTML")
    robust.add_argument("--report", required=True)
    robust.add_argument("--output", required=True)
    robust.add_argument("--image-size", default="")
    robust.add_argument("--calibration", default="", help="Optional calibration JSON used to read image_size.")
    robust.set_defaults(handler=report_robust_stereo_html)

    rms = report_subparsers.add_parser("rms-summary", help="Regenerate RMS experiment summary from result JSON files")
    rms.add_argument("--runs-root", default="runs/calibration_precision_rehearsal")
    rms.add_argument("--output", default="experiments/calibration_precision_rehearsal/RMS_EXPERIMENT_SUMMARY.md")
    rms.add_argument("--json-output", default="")
    rms.set_defaults(handler=report_rms_summary)


def add_experiment_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    experiment = subparsers.add_parser("experiment", help="Calibration rehearsal and sensitivity experiments")
    experiment_subparsers = experiment.add_subparsers(dest="experiment_command", required=True)

    imaging = experiment_subparsers.add_parser(
        "imaging-chain-sensitivity",
        help="Stress active phase localization with PSF/ISP mismatch scenarios",
    )
    imaging.add_argument("--output", default="runs/calibration_precision_rehearsal/imaging_chain_sensitivity")
    imaging.add_argument("--patch-size", type=int, default=96)
    imaging.add_argument("--repeats", type=int, default=24)
    imaging.add_argument("--seed", type=int, default=20260610)
    imaging.add_argument("--ring-pitch", type=float, default=20.0)
    imaging.add_argument("--center-jitter", type=float, default=5.0)
    imaging.add_argument("--phase-steps", type=int, default=4)
    imaging.add_argument("--read-noise", type=float, default=0.2)
    imaging.add_argument("--full-well", type=float, default=9000.0)
    imaging.add_argument("--no-shot-noise", action="store_true")
    imaging.add_argument("--bit-depth", type=int, default=10)
    imaging.add_argument("--gamma", type=float, default=2.2)
    imaging.add_argument("--exposure", type=float, default=0.9)
    imaging.add_argument("--black-level", type=float, default=0.0)
    imaging.add_argument("--scenario", default="all")
    imaging.add_argument("--no-images", action="store_true")
    imaging.set_defaults(handler=experiment_imaging_chain_sensitivity)

    charuco = experiment_subparsers.add_parser(
        "charuco-rehearsal",
        help="Render synthetic ChArUco calibration images with distortion, blur, noise, and ISP effects",
    )
    charuco.add_argument("--output", default="runs/calibration_precision_rehearsal/latest")
    charuco.add_argument("--profile", choices=["wide", "tele"], default="wide")
    charuco.add_argument("--width", type=int, default=1280)
    charuco.add_argument("--height", type=int, default=720)
    charuco.add_argument("--num-views", type=int, default=24)
    charuco.add_argument("--seed", type=int, default=20260609)
    charuco.add_argument("--min-corners", type=int, default=18)
    charuco.add_argument("--min-valid-views", type=int, default=8)
    charuco.add_argument("--squares-x", type=int, default=11)
    charuco.add_argument("--squares-y", type=int, default=8)
    charuco.add_argument("--square-length", type=float, default=0.04)
    charuco.add_argument("--marker-length", type=float, default=0.028)
    charuco.add_argument("--texture-square-px", type=int, default=140)
    charuco.add_argument("--dictionary", default="DICT_4X4_100")
    charuco.add_argument("--blur-sigma", type=float, default=0.8)
    charuco.add_argument("--motion-blur", type=int, default=0)
    charuco.add_argument("--read-noise", type=float, default=2.0)
    charuco.add_argument("--full-well", type=float, default=9000.0)
    charuco.add_argument("--no-shot-noise", action="store_true")
    charuco.add_argument("--bit-depth", type=int, default=10)
    charuco.add_argument("--gamma", type=float, default=2.2)
    charuco.add_argument("--exposure", type=float, default=0.82)
    charuco.add_argument("--black-level", type=float, default=0.01)
    charuco.add_argument("--vignetting", type=float, default=0.18)
    charuco.add_argument("--jpeg-quality", type=int, default=0)
    charuco.add_argument("--distortion-scale", type=float, default=1.0)
    charuco.add_argument("--calibration-model", choices=["standard5", "rational8"], default="standard5")
    charuco.add_argument("--no-intrinsic-guess", dest="intrinsic_guess", action="store_false")
    charuco.set_defaults(intrinsic_guess=True)
    charuco.add_argument("--sensitivity", choices=["none", "fast", "full"], default="none")
    charuco.add_argument("--refinement", choices=["none", "saddle", "target"], default="saddle")
    charuco.add_argument("--saddle-patch-radius", type=int, default=8)
    charuco.add_argument("--saddle-iterations", type=int, default=15)
    charuco.add_argument("--saddle-rounds", type=int, default=2)
    charuco.add_argument("--no-images", action="store_true")
    charuco.set_defaults(handler=experiment_charuco_rehearsal)

    board_warp = experiment_subparsers.add_parser(
        "board-warp-sensitivity",
        help="Study non-flat calibration board and print-geometry sensitivity with compensation",
    )
    board_warp.add_argument("--output", default="runs/calibration_precision_rehearsal/board_warp_sensitivity")
    board_warp.add_argument("--profile", choices=["real_cam1", "real_cam2", "wide", "tele"], default="real_cam1")
    board_warp.add_argument("--width", type=int, default=1280)
    board_warp.add_argument("--height", type=int, default=720)
    board_warp.add_argument("--num-views", type=int, default=32)
    board_warp.add_argument("--seed", type=int, default=20260609)
    board_warp.add_argument("--squares-x", type=int, default=7)
    board_warp.add_argument("--squares-y", type=int, default=5)
    board_warp.add_argument("--square-length", type=float, default=0.0587)
    board_warp.add_argument("--marker-length", type=float, default=0.044025)
    board_warp.add_argument("--dictionary", default="DICT_4X4_50")
    board_warp.add_argument("--warp-mm", type=float, default=3.0)
    board_warp.add_argument("--print-xy-sigma-mm", type=float, default=0.25)
    board_warp.add_argument("--noise-px", type=float, default=0.1)
    board_warp.add_argument("--radial-bias-px", type=float, default=0.25)
    board_warp.add_argument("--outlier-views", type=int, default=1)
    board_warp.add_argument("--compensation-rounds", type=int, default=3)
    board_warp.add_argument("--sensitivity", choices=["none", "fast", "full"], default="fast")
    board_warp.set_defaults(handler=experiment_board_warp_sensitivity)

    warped_board = experiment_subparsers.add_parser(
        "warped-board-image",
        help="Render warped ChArUco board images and compare flat vs variable-point compensation",
    )
    warped_board.add_argument("--output", default="runs/calibration_precision_rehearsal/warped_board_image")
    warped_board.add_argument("--profile", choices=["wide", "tele"], default="wide")
    warped_board.add_argument("--width", type=int, default=1280)
    warped_board.add_argument("--height", type=int, default=720)
    warped_board.add_argument("--num-views", type=int, default=24)
    warped_board.add_argument("--min-views", type=int, default=8)
    warped_board.add_argument("--min-corners", type=int, default=8)
    warped_board.add_argument("--seed", type=int, default=20260609)
    warped_board.add_argument("--squares-x", type=int, default=7)
    warped_board.add_argument("--squares-y", type=int, default=5)
    warped_board.add_argument("--square-length", type=float, default=0.0587)
    warped_board.add_argument("--marker-length", type=float, default=0.044025)
    warped_board.add_argument("--texture-square-px", type=int, default=180)
    warped_board.add_argument("--dictionary", default="DICT_4X4_50")
    warped_board.add_argument("--warp-mm", type=float, default=3.0)
    warped_board.add_argument("--mesh-subdiv", type=int, default=5)
    warped_board.add_argument("--blur-sigma", type=float, default=0.7)
    warped_board.add_argument("--motion-blur", type=int, default=0)
    warped_board.add_argument("--read-noise", type=float, default=2.0)
    warped_board.add_argument("--full-well", type=float, default=9000.0)
    warped_board.add_argument("--no-shot-noise", action="store_true")
    warped_board.add_argument("--bit-depth", type=int, default=10)
    warped_board.add_argument("--gamma", type=float, default=2.2)
    warped_board.add_argument("--exposure", type=float, default=0.86)
    warped_board.add_argument("--black-level", type=float, default=0.01)
    warped_board.add_argument("--vignetting", type=float, default=0.16)
    warped_board.add_argument("--jpeg-quality", type=int, default=0)
    warped_board.add_argument("--compensation-rounds", type=int, default=3)
    warped_board.add_argument("--no-images", action="store_true")
    warped_board.set_defaults(handler=experiment_warped_board_image)

    joint_board = experiment_subparsers.add_parser(
        "joint-board-bundle",
        help="Run image-level ChArUco rehearsal with joint camera/pose/board-shape BA",
    )
    joint_board.add_argument("--output", default="runs/calibration_precision_rehearsal/joint_board_bundle")
    joint_board.add_argument("--profile", choices=["wide", "tele"], default="wide")
    joint_board.add_argument("--width", type=int, default=1280)
    joint_board.add_argument("--height", type=int, default=720)
    joint_board.add_argument("--num-views", type=int, default=18)
    joint_board.add_argument("--min-views", type=int, default=8)
    joint_board.add_argument("--min-corners", type=int, default=8)
    joint_board.add_argument("--seed", type=int, default=20260609)
    joint_board.add_argument("--squares-x", type=int, default=7)
    joint_board.add_argument("--squares-y", type=int, default=5)
    joint_board.add_argument("--square-length", type=float, default=0.0587)
    joint_board.add_argument("--marker-length", type=float, default=0.044025)
    joint_board.add_argument("--texture-square-px", type=int, default=180)
    joint_board.add_argument("--dictionary", default="DICT_4X4_50")
    joint_board.add_argument("--warp-mm", type=float, default=3.0)
    joint_board.add_argument("--mesh-subdiv", type=int, default=5)
    joint_board.add_argument("--blur-sigma", type=float, default=0.7)
    joint_board.add_argument("--motion-blur", type=int, default=0)
    joint_board.add_argument("--read-noise", type=float, default=2.0)
    joint_board.add_argument("--full-well", type=float, default=9000.0)
    joint_board.add_argument("--no-shot-noise", action="store_true")
    joint_board.add_argument("--bit-depth", type=int, default=10)
    joint_board.add_argument("--gamma", type=float, default=2.2)
    joint_board.add_argument("--exposure", type=float, default=0.86)
    joint_board.add_argument("--black-level", type=float, default=0.01)
    joint_board.add_argument("--vignetting", type=float, default=0.16)
    joint_board.add_argument("--jpeg-quality", type=int, default=0)
    joint_board.add_argument("--sequential-rounds", type=int, default=3)
    joint_board.add_argument("--joint-iterations", type=int, default=8)
    joint_board.add_argument("--observation-sigma-px", type=float, default=0.18)
    joint_board.add_argument("--huber-delta-px", type=float, default=1.0)
    joint_board.add_argument("--warp-prior-mm", type=float, default=8.0)
    joint_board.add_argument("--max-warp-mm", type=float, default=20.0)
    joint_board.add_argument("--finite-diff-step", type=float, default=1e-4)
    joint_board.add_argument("--damping", type=float, default=1e-3)
    joint_board.add_argument("--init", choices=["flat", "sequential"], default="sequential")
    joint_board.add_argument("--no-images", action="store_true")
    joint_board.set_defaults(handler=experiment_joint_board_bundle)

    circle_grid = experiment_subparsers.add_parser(
        "circle-grid",
        help="Render circle-grid views and compare blob, conic, ellipse, and moment center localization",
    )
    circle_grid.add_argument("--output", default="runs/calibration_precision_rehearsal/circle_grid")
    circle_grid.add_argument("--profile", choices=["wide", "tele"], default="wide")
    circle_grid.add_argument("--width", type=int, default=1280)
    circle_grid.add_argument("--height", type=int, default=720)
    circle_grid.add_argument("--num-views", type=int, default=18)
    circle_grid.add_argument("--min-views", type=int, default=8)
    circle_grid.add_argument("--seed", type=int, default=20260609)
    circle_grid.add_argument("--cols", type=int, default=9)
    circle_grid.add_argument("--rows", type=int, default=6)
    circle_grid.add_argument("--spacing", type=float, default=0.042)
    circle_grid.add_argument("--radius", type=float, default=0.012)
    circle_grid.add_argument("--margin", type=float, default=0.035)
    circle_grid.add_argument("--texture-pitch-px", type=int, default=110)
    circle_grid.add_argument("--print-edge-blur-px", type=float, default=0.6)
    circle_grid.add_argument("--blur-sigma", type=float, default=0.6)
    circle_grid.add_argument("--motion-blur", type=int, default=0)
    circle_grid.add_argument("--read-noise", type=float, default=1.5)
    circle_grid.add_argument("--full-well", type=float, default=9000.0)
    circle_grid.add_argument("--no-shot-noise", action="store_true")
    circle_grid.add_argument("--bit-depth", type=int, default=10)
    circle_grid.add_argument("--gamma", type=float, default=2.2)
    circle_grid.add_argument("--exposure", type=float, default=0.9)
    circle_grid.add_argument("--black-level", type=float, default=0.01)
    circle_grid.add_argument("--vignetting", type=float, default=0.12)
    circle_grid.add_argument("--background-gray", type=int, default=152)
    circle_grid.add_argument("--jpeg-quality", type=int, default=0)
    circle_grid.add_argument("--max-grid-homography-rms", type=float, default=1.2)
    circle_grid.add_argument("--max-grid-homography-max", type=float, default=4.0)
    circle_grid.add_argument("--no-images", action="store_true")
    circle_grid.add_argument("--sensitivity", choices=["none", "fast"], default="none")
    circle_grid.add_argument("--stability-repeats", type=int, default=0)
    circle_grid.add_argument("--stability-progress-every", type=int, default=50)
    circle_grid.set_defaults(handler=experiment_circle_grid)

    phase_pattern = experiment_subparsers.add_parser(
        "phase-pattern",
        help="Compare passive disk and active phase-pattern localization under defocus",
    )
    phase_pattern.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_pattern_smoke")
    phase_pattern.add_argument("--patch-size", type=int, default=96)
    phase_pattern.add_argument("--repeats", type=int, default=40)
    phase_pattern.add_argument("--seed", type=int, default=20260610)
    phase_pattern.add_argument("--disk-radius", type=float, default=15.0)
    phase_pattern.add_argument("--ring-pitch", type=float, default=10.0)
    phase_pattern.add_argument("--lowfreq-multiplier", type=float, default=2.0)
    phase_pattern.add_argument("--edge-width", type=float, default=0.8)
    phase_pattern.add_argument("--center-jitter", type=float, default=5.0)
    phase_pattern.add_argument("--phase-steps", type=int, default=4)
    phase_pattern.add_argument("--defocus-radii", default="0,1,2,4,6")
    phase_pattern.add_argument("--gaussian-sigma", type=float, default=0.2)
    phase_pattern.add_argument("--read-noise", type=float, default=0.8)
    phase_pattern.add_argument("--full-well", type=float, default=9000.0)
    phase_pattern.add_argument("--no-shot-noise", action="store_true")
    phase_pattern.add_argument("--bit-depth", type=int, default=10)
    phase_pattern.add_argument("--gamma", type=float, default=2.2)
    phase_pattern.add_argument("--exposure", type=float, default=0.9)
    phase_pattern.add_argument("--black-level", type=float, default=0.0)
    phase_pattern.add_argument("--no-images", action="store_true")
    phase_pattern.set_defaults(handler=experiment_phase_pattern)

    phase_grid = experiment_subparsers.add_parser(
        "phase-grid-reprojection",
        help="Simulate coarse grid calibration, projected phase ROI refinement, and recalibration",
    )
    phase_grid.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_grid_reprojection")
    phase_grid.add_argument("--profile", choices=["wide", "tele"], default="wide")
    phase_grid.add_argument("--width", type=int, default=960)
    phase_grid.add_argument("--height", type=int, default=540)
    phase_grid.add_argument("--cols", type=int, default=6)
    phase_grid.add_argument("--rows", type=int, default=4)
    phase_grid.add_argument("--spacing", type=float, default=0.052)
    phase_grid.add_argument("--margin", type=float, default=0.04)
    phase_grid.add_argument("--num-views", type=int, default=8)
    phase_grid.add_argument("--seed", type=int, default=20260610)
    phase_grid.add_argument("--coarse-noise", type=float, default=0.08)
    phase_grid.add_argument("--coarse-radial-bias", type=float, default=0.08)
    phase_grid.add_argument("--refine-rounds", type=int, default=1)
    phase_grid.add_argument("--validation-views", type=int, default=0)
    phase_grid.add_argument("--cross-validation-folds", type=int, default=0)
    phase_grid.add_argument("--patch-size", type=int, default=96)
    phase_grid.add_argument("--disk-radius", type=float, default=15.0)
    phase_grid.add_argument("--ring-pitch", type=float, default=10.0)
    phase_grid.add_argument("--lowfreq-multiplier", type=float, default=2.0)
    phase_grid.add_argument("--edge-width", type=float, default=0.8)
    phase_grid.add_argument("--phase-steps", type=int, default=4)
    phase_grid.add_argument("--defocus-radius", type=float, default=2.0)
    phase_grid.add_argument("--gaussian-sigma", type=float, default=0.2)
    phase_grid.add_argument("--read-noise", type=float, default=0.2)
    phase_grid.add_argument("--full-well", type=float, default=9000.0)
    phase_grid.add_argument("--bit-depth", type=int, default=10)
    phase_grid.add_argument("--gamma", type=float, default=2.2)
    phase_grid.add_argument("--exposure", type=float, default=0.9)
    phase_grid.add_argument("--black-level", type=float, default=0.0)
    phase_grid.add_argument("--no-shot-noise", action="store_true")
    phase_grid.add_argument(
        "--observed-imaging-scenario",
        choices=["simple", "elliptic_defocus", "motion_plus_defocus", "gamma_blacklevel_mismatch"],
        default="simple",
    )
    phase_grid.add_argument("--observed-motion-blur", type=float, default=5.0)
    phase_grid.add_argument("--observed-motion-angle", type=float, default=22.0)
    phase_grid.add_argument("--fit-imaging-candidates", default="")
    phase_grid.set_defaults(handler=experiment_phase_grid_reprojection)

    phase_validation = experiment_subparsers.add_parser(
        "phase-reprojection-validation-sweep",
        help="Run multi-seed validation sweep for phase-grid reprojection candidate models",
    )
    phase_validation.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_reprojection_validation_sweep")
    phase_validation.add_argument("--profile", choices=["wide", "tele"], default="wide")
    phase_validation.add_argument("--width", type=int, default=960)
    phase_validation.add_argument("--height", type=int, default=540)
    phase_validation.add_argument("--cols", type=int, default=6)
    phase_validation.add_argument("--rows", type=int, default=4)
    phase_validation.add_argument("--spacing", type=float, default=0.052)
    phase_validation.add_argument("--margin", type=float, default=0.04)
    phase_validation.add_argument("--num-views", type=int, default=6)
    phase_validation.add_argument("--seed", type=int, default=20260610)
    phase_validation.add_argument("--repeats", type=int, default=2)
    phase_validation.add_argument("--seed-step", type=int, default=1009)
    phase_validation.add_argument("--scenarios", default="elliptic_defocus,motion_plus_defocus")
    phase_validation.add_argument("--validation-views", type=int, default=0)
    phase_validation.add_argument("--cross-validation-folds", type=int, default=3)
    phase_validation.add_argument("--coarse-noise", type=float, default=0.08)
    phase_validation.add_argument("--coarse-radial-bias", type=float, default=0.08)
    phase_validation.add_argument("--refine-rounds", type=int, default=1)
    phase_validation.add_argument("--patch-size", type=int, default=96)
    phase_validation.add_argument("--disk-radius", type=float, default=15.0)
    phase_validation.add_argument("--ring-pitch", type=float, default=20.0)
    phase_validation.add_argument("--lowfreq-multiplier", type=float, default=2.0)
    phase_validation.add_argument("--edge-width", type=float, default=0.8)
    phase_validation.add_argument("--phase-steps", type=int, default=4)
    phase_validation.add_argument("--defocus-radius", type=float, default=5.0)
    phase_validation.add_argument("--gaussian-sigma", type=float, default=0.2)
    phase_validation.add_argument("--read-noise", type=float, default=0.2)
    phase_validation.add_argument("--full-well", type=float, default=9000.0)
    phase_validation.add_argument("--bit-depth", type=int, default=10)
    phase_validation.add_argument("--gamma", type=float, default=2.2)
    phase_validation.add_argument("--exposure", type=float, default=0.9)
    phase_validation.add_argument("--black-level", type=float, default=0.0)
    phase_validation.add_argument("--no-shot-noise", action="store_true")
    phase_validation.add_argument("--observed-motion-blur", type=float, default=5.0)
    phase_validation.add_argument("--observed-motion-angle", type=float, default=22.0)
    phase_validation.add_argument("--motion-candidate-blurs", default="")
    phase_validation.add_argument("--motion-candidate-angles", default="")
    phase_validation.add_argument("--max-calib-rms-ratio", type=float, default=0.90)
    phase_validation.add_argument("--max-fx-std-ratio", type=float, default=0.90)
    phase_validation.add_argument("--max-cv-reprojection-ratio", type=float, default=0.90)
    phase_validation.add_argument("--max-cv-solvepnp-failures", type=int, default=0)
    phase_validation.add_argument("--min-expected-candidate-fraction", type=float, default=0.80)
    phase_validation.set_defaults(handler=experiment_phase_reprojection_validation_sweep)

    fullboard = experiment_subparsers.add_parser(
        "phase-fullboard-photometric",
        help="Run full-board phase photometric homography refinement and grid-consistency gating",
    )
    fullboard.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_fullboard_photometric")
    fullboard.add_argument("--width", type=int, default=640)
    fullboard.add_argument("--height", type=int, default=360)
    fullboard.add_argument("--cols", type=int, default=6)
    fullboard.add_argument("--rows", type=int, default=4)
    fullboard.add_argument("--board-spacing", type=float, default=70.0)
    fullboard.add_argument("--board-margin", type=float, default=58.0)
    fullboard.add_argument("--active-pattern", choices=ACTIVE_PATTERNS, default="circular")
    fullboard.add_argument("--ring-pitch", type=float, default=11.0)
    fullboard.add_argument("--lowfreq-multiplier", type=float, default=4.0)
    fullboard.add_argument("--phase-steps", type=int, default=4)
    fullboard.add_argument("--coarse-noise", type=float, default=1.2)
    fullboard.add_argument("--seed", type=int, default=20260610)
    fullboard.add_argument("--residual-stride", type=int, default=3)
    fullboard.add_argument("--residual-mode", choices=["intensity", "phase", "hybrid"], default="intensity")
    fullboard.add_argument("--phase-residual-weight", type=float, default=0.35)
    fullboard.add_argument("--optimization-scales", default="1.0")
    fullboard.add_argument("--fit-defocus-candidates", default="")
    fullboard.add_argument("--fit-imaging-candidates", default="")
    fullboard.add_argument(
        "--observed-imaging-scenario",
        choices=[
            "simple",
            "elliptic_defocus",
            "motion_plus_defocus",
            "isp_sharpen_denoise",
            "low_light_noisy",
            "gamma_blacklevel_mismatch",
            "screen_refraction_weak",
            "screen_refraction_strong",
        ],
        default="simple",
    )
    fullboard.add_argument("--grid-validation-patch", type=int, default=48)
    fullboard.add_argument("--grid-validation-max-image-rms", type=float, default=0.25)
    fullboard.add_argument("--sensitivity", choices=["none", "ring_pitch_fast"], default="none")
    fullboard.add_argument("--sensitivity-ring-pitches", default="11,16,20,28")
    fullboard.add_argument("--defocus-radius", type=float, default=2.0)
    fullboard.add_argument("--gaussian-sigma", type=float, default=0.2)
    fullboard.add_argument("--read-noise", type=float, default=0.2)
    fullboard.add_argument("--full-well", type=float, default=9000.0)
    fullboard.add_argument("--bit-depth", type=int, default=10)
    fullboard.add_argument("--gamma", type=float, default=2.2)
    fullboard.add_argument("--exposure", type=float, default=0.9)
    fullboard.add_argument("--black-level", type=float, default=0.0)
    fullboard.add_argument("--no-shot-noise", action="store_true")
    fullboard.add_argument("--no-images", action="store_true")
    fullboard.set_defaults(handler=experiment_phase_fullboard_photometric)

    pose_coverage = experiment_subparsers.add_parser(
        "pose-coverage-sensitivity",
        help="Compare synthetic calibration pose coverage using RMS, variance, correlations, and condition number",
    )
    pose_coverage.add_argument("--output", default="runs/calibration_precision_rehearsal/pose_coverage_sensitivity")
    pose_coverage.add_argument("--profile", choices=["wide", "tele"], default="wide")
    pose_coverage.add_argument("--width", type=int, default=960)
    pose_coverage.add_argument("--height", type=int, default=540)
    pose_coverage.add_argument("--cols", type=int, default=6)
    pose_coverage.add_argument("--rows", type=int, default=4)
    pose_coverage.add_argument("--spacing", type=float, default=0.052)
    pose_coverage.add_argument("--margin", type=float, default=0.04)
    pose_coverage.add_argument("--num-views", type=int, default=12)
    pose_coverage.add_argument("--seed", type=int, default=20260610)
    pose_coverage.add_argument("--noise-px", type=float, default=0.004)
    pose_coverage.add_argument(
        "--scenario",
        choices=["all", "fronto_parallel", "default_like", "wide_tilt", "edge_coverage", "mixed_depth_tilt"],
        default="all",
    )
    pose_coverage.set_defaults(handler=experiment_pose_coverage_sensitivity)

    discocal = experiment_subparsers.add_parser(
        "discocal-integration",
        help="Run an external DiscoCal mono binary on circle-grid rehearsal images",
    )
    discocal.add_argument("--image-dir", required=True)
    discocal.add_argument("--output", default="runs/calibration_precision_rehearsal/discocal_repro")
    discocal.add_argument("--discocal-root", default="/tmp/discocal")
    discocal.add_argument("--mono-bin", default=None)
    discocal.add_argument("--cols", type=int, default=9)
    discocal.add_argument("--rows", type=int, default=6)
    discocal.add_argument("--spacing", type=float, default=0.042)
    discocal.add_argument("--radius", type=float, default=0.012)
    discocal.add_argument("--n-d", type=int, default=2)
    discocal.add_argument("--asymmetric", action="store_true")
    discocal.add_argument("--detection-mode", default="")
    discocal.add_argument("--visualize", action="store_true")
    discocal.add_argument("--evaluation", action="store_true")
    discocal.add_argument("--save-pose", action="store_true")
    discocal.add_argument("--save-rpe", action="store_true")
    discocal.add_argument("--timeout-sec", type=float, default=900.0)
    discocal.add_argument("--truth-profile", choices=["none", "wide", "tele"], default="none")
    discocal.add_argument("--truth-width", type=int, default=0)
    discocal.add_argument("--truth-height", type=int, default=0)
    discocal.set_defaults(handler=experiment_discocal_integration)


def add_manifest_output_args(parser: argparse.ArgumentParser, default_output_name: str) -> None:
    parser.add_argument("--manifest", default="runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json")
    parser.add_argument("--output", default=f"runs/calibration_precision_rehearsal/{default_output_name}")


def add_frame_source_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--capture-glob", default="")
    parser.add_argument("--frames-dir", default="")


def add_sequence_gate_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--patch-size", type=int, default=48)
    parser.add_argument("--max-decode-rms", type=float, default=0.10)
    parser.add_argument("--max-decode-p95", type=float, default=0.20)
    parser.add_argument("--max-clip-fraction", type=float, default=0.02)
    parser.add_argument("--max-mean-residual-gray", type=float, default=6.0)
    parser.add_argument("--min-phase-contrast-ratio", type=float, default=0.45)
    parser.add_argument("--min-phase-axis-balance", type=float, default=0.92)


def add_route_run_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--runs-root", default=DEFAULT_RUNS_ROOT)
    parser.add_argument("--session-dir", default="")
    parser.add_argument("--manifest", default="runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json")
    parser.add_argument("--left-batch-manifest", default=DEFAULT_LEFT_BATCH_MANIFEST)
    parser.add_argument("--right-batch-manifest", default=DEFAULT_RIGHT_BATCH_MANIFEST)
    parser.add_argument("--build-batches", action="store_true")
    parser.add_argument("--left-root", default=DEFAULT_LEFT_ROOT)
    parser.add_argument("--right-root", default=DEFAULT_RIGHT_ROOT)
    parser.add_argument("--view-glob", default="view*")
    parser.add_argument("--min-views", type=int, default=6)
    parser.add_argument("--validation-views", type=int, default=2)
    parser.add_argument("--mono-cv-folds", type=int, default=3)
    parser.add_argument("--min-pairs", type=int, default=6)
    parser.add_argument("--min-session-frame-dynamic-range", type=float, default=16.0)
    parser.add_argument("--max-session-sequence-mean-residual", type=float, default=6.0)
    parser.add_argument("--min-session-sequence-mean-correlation", type=float, default=0.75)
    parser.add_argument("--min-center-span-x", type=float, default=0.12)
    parser.add_argument("--min-center-span-y", type=float, default=0.10)
    parser.add_argument("--min-area-range-ratio", type=float, default=1.15)
    parser.add_argument("--allow-weak-coverage", action="store_true")
    parser.add_argument("--stereo-validation-pairs", type=int, default=2)
    parser.add_argument("--stereo-cv-folds", type=int, default=3)
    parser.add_argument("--max-validation-rms", type=float, default=0.005)
    parser.add_argument("--max-cv-rms", type=float, default=0.005)
    parser.add_argument("--max-stereo-rms", type=float, default=0.005)
    parser.add_argument("--skip-preflight", action="store_true")
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--allow-blocked-readiness", action="store_true")
    parser.add_argument("--allow-failed-route", action="store_true")
    parser.add_argument("--skip-handoff", action="store_true")
    parser.add_argument("--dry-run", action="store_true")


def target_generate_phase(args: argparse.Namespace) -> int:
    manifest = generate_assets(args)
    print(f"saved={Path(args.output)}")
    print(f"frames={len(manifest['frames'])} status={manifest['status']}")
    return 0


def target_generate_charuco(args: argparse.Namespace) -> int:
    output_path = Path(args.output)
    spec = CharucoBoardSpec(
        squares_x=args.squares_x,
        squares_y=args.squares_y,
        square_length_m=args.square_length,
        marker_length_m=args.marker_length,
        dictionary=args.dictionary,
        dpi=args.dpi,
        margin_px=args.margin_px,
    )
    metadata = write_charuco_board_image(output_path, spec)
    metadata_path = output_path.with_suffix(output_path.suffix + ".json")
    write_json(metadata_path, metadata)
    print(f"saved board={output_path}")
    print(f"metadata={metadata_path}")
    print(f"dictionary={metadata['dictionary']}")
    print(f"grid={metadata['grid'][0]}x{metadata['grid'][1]}")
    print(f"square_length_m={metadata['square_length_m']:.6f}")
    print(f"marker_length_m={metadata['marker_length_m']:.6f}")
    print(f"print_size_mm={metadata['print_size_mm'][0]:.1f}x{metadata['print_size_mm'][1]:.1f}")
    print(f"image_size_px={metadata['image_size_px'][0]}x{metadata['image_size_px'][1]}")
    print(f"dpi={metadata['dpi']}")
    return 0


def target_validate_phase_assets(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest)
    output_dir = ensure_dir(args.output)
    manifest = load_manifest(manifest_path)
    report = validate_assets(
        manifest_path=manifest_path,
        manifest=manifest,
        patch_size_px=args.patch_size,
        max_decode_rms_px=args.max_decode_rms,
        max_decode_p95_px=args.max_decode_p95,
        max_clip_fraction=args.max_clip_fraction,
    )
    write_asset_overlay(output_dir / "overlay.png", report)
    write_json(output_dir / "result.json", report)
    write_asset_summary(output_dir / "summary.md", report)
    print_status(output_dir, report)
    return 0 if report["accepted"] or args.allow_failed_gate else 2


def capture_plan_session(args: argparse.Namespace) -> int:
    session_dir = resolve_session_dir(
        output=args.output,
        session_root=args.session_root,
        session_name=args.session_name,
    )
    if session_dir.exists() and any(session_dir.iterdir()) and not args.allow_existing:
        raise FileExistsError(f"Session directory is not empty: {session_dir}")
    report = build_session_plan(PhaseSessionPlanConfig(manifest=args.manifest, views=args.views), session_dir)
    if not args.dry_run:
        write_session(session_dir, report)
    print(f"session_dir={session_dir}")
    print(f"views={len(report['views'])}")
    print(f"left_root={report['left_root']}")
    print(f"right_root={report['right_root']}")
    print("next_command=" + report["commands"]["preflight"])
    return 0


def capture_audit_session(args: argparse.Namespace) -> int:
    output_dir = Path(args.output) if args.output else Path(args.session_dir) / "runs" / "phase_capture_session_audit"
    output_dir.mkdir(parents=True, exist_ok=True)
    report = build_audit_report(
        session_dir=Path(args.session_dir),
        manifest_path=Path(args.manifest),
        min_views=args.min_views,
        min_pairs=args.min_pairs,
        view_glob=args.view_glob,
        min_frame_dynamic_range=args.min_frame_dynamic_range,
        max_sequence_mean_residual=args.max_sequence_mean_residual,
        min_sequence_mean_correlation=args.min_sequence_mean_correlation,
    )
    write_json(output_dir / "result.json", report)
    write_audit_summary(output_dir / "summary.md", report)
    print(f"saved={output_dir}")
    print(f"status={report['status']} accepted={report['accepted']} paired_ready={report['paired_ready_count']}")
    return 0 if report["accepted"] or args.allow_failed_gate else 2


def capture_propose_corners(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest)
    output_dir = ensure_dir(args.output)
    manifest = load_manifest(manifest_path)
    capture_paths, path_source, warnings = resolve_capture_paths(
        manifest_path=manifest_path,
        manifest=manifest,
        capture_glob=args.capture_glob,
        frames_dir=Path(args.frames_dir) if args.frames_dir else None,
    )
    frames, frame_rows, load_warnings = load_capture_frames(capture_paths)
    warnings.extend(load_warnings)
    asset_frames = load_asset_frames(manifest_path, manifest)
    proposal = propose_corners(
        manifest=manifest,
        frames=frames,
        reference_frames=asset_frames,
        target_corners=target_plane_corners(manifest),
        min_area_fraction=args.min_area_fraction,
        max_area_fraction=args.max_area_fraction,
        refine_corners=not args.no_refine_corners,
        phase_correction=not args.no_phase_correction,
        patch_size_px=args.patch_size,
        refine_stride=args.refine_stride,
        refine_radius_px=args.refine_radius,
    )
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready" if proposal.get("accepted") else "blocked",
        "accepted": bool(proposal.get("accepted")),
        "manifest_path": str(manifest_path),
        "path_source": path_source,
        "frames": frame_rows,
        "proposal": proposal,
        "warnings": warnings,
    }
    write_corner_overlay(output_dir / "corner_overlay.png", frames, proposal)
    write_json(output_dir / "result.json", report)
    write_corner_summary(output_dir / "summary.md", report)
    print_status(output_dir, report)
    if proposal.get("image_corners_arg"):
        print(f"image_corners={proposal['image_corners_arg']}")
    return 0 if report["accepted"] or args.allow_failed_gate else 2


def capture_validate_sequence(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest)
    output_dir = ensure_dir(args.output)
    manifest = load_manifest(manifest_path)
    report, rectified_frames = validate_capture_sequence(
        manifest_path=manifest_path,
        manifest=manifest,
        capture_glob=args.capture_glob,
        frames_dir=Path(args.frames_dir) if args.frames_dir else None,
        image_corners_arg=args.image_corners,
        patch_size_px=args.patch_size,
        max_decode_rms_px=args.max_decode_rms,
        max_decode_p95_px=args.max_decode_p95,
        max_clip_fraction=args.max_clip_fraction,
        max_mean_residual_gray=args.max_mean_residual_gray,
        min_phase_contrast_ratio=args.min_phase_contrast_ratio,
        min_phase_axis_balance=args.min_phase_axis_balance,
    )
    write_rectified_overlay(output_dir / "rectified_overlay.png", rectified_frames, report)
    write_json(output_dir / "result.json", report)
    write_sequence_summary(output_dir / "summary.md", report)
    print_status(output_dir, report)
    return 0 if report["accepted"] or args.allow_failed_gate else 2


def capture_validate_batch(args: argparse.Namespace) -> int:
    if args.write_template:
        template_path = Path(args.write_template)
        write_batch_template(
            path=template_path,
            target_manifest=args.template_target_manifest,
            frames_root=args.template_frames_root,
            view_count=args.template_views,
        )
        print(f"wrote={template_path}")
        return 0
    output_root = ensure_dir(args.output)
    batch_path = Path(args.batch_manifest)
    result = validate_batch(batch_path=batch_path, batch=load_batch(batch_path), output_root=output_root)
    write_json(output_root / "result.json", result)
    write_batch_summary(output_root / "summary.md", result)
    print(f"saved={output_root}")
    print(f"status={result['status']} accepted={result['accepted']} views={len(result['views'])}")
    return 0 if result["accepted"] or args.allow_failed_gate else 2


def capture_build_batches(args: argparse.Namespace) -> int:
    output_dir = ensure_dir(args.output)
    report = build_batches(args, output_dir)
    write_json(output_dir / "result.json", report)
    write_batch_build_summary(output_dir / "summary.md", report)
    print(f"saved={output_dir}")
    print(f"status={report['status']} accepted={report['accepted']} paired_views={report['paired_ready_count']}")
    print(f"left_batch={report['left']['batch_manifest']}")
    print(f"right_batch={report['right']['batch_manifest']}")
    return 0 if report["accepted"] or args.allow_failed_gate else 2


def capture_extract_stereo_pairs(args: argparse.Namespace) -> int:
    report = extract_stereo_pairs(args)
    print(f"done saved_pairs={report['saved_pairs']} scanned_frames={report['scanned_frames']}")
    return 0


def capture_review_charuco_pairs(args: argparse.Namespace) -> int:
    return run_charuco_pair_review(args)


def capture_preflight(args: argparse.Namespace) -> int:
    output_dir = ensure_dir(args.output)
    report = build_preflight_report(
        manifest_path=Path(args.manifest),
        left_batch_path=Path(args.left_batch_manifest),
        right_batch_path=Path(args.right_batch_manifest),
        min_views=args.min_views,
        min_pairs=args.min_pairs,
        min_corner_area_px=args.min_corner_area_px,
        min_center_span_x=args.min_center_span_x,
        min_center_span_y=args.min_center_span_y,
        min_area_range_ratio=args.min_area_range_ratio,
        allow_weak_coverage=args.allow_weak_coverage,
    )
    write_json(output_dir / "result.json", report)
    write_preflight_summary(output_dir / "summary.md", report)
    print(f"saved={output_dir}")
    print(f"status={report['status']} accepted={report['accepted']} failures={len(report['failures'])}")
    return 0 if report["accepted"] or args.allow_failed_gate else 2


def capture_degradation_sweep(args: argparse.Namespace) -> int:
    output_dir = ensure_dir(args.output)
    report = run_degradation_gate_sweep(args, output_dir)
    write_json(output_dir / "result.json", report)
    write_degradation_gate_summary(output_dir / "summary.md", report)
    print_status(output_dir, report)
    return 0 if report["accepted"] or args.allow_failed_gate else 2


def calibrate_mono_phase(args: argparse.Namespace) -> int:
    output_dir = ensure_dir(args.output)
    capture_paths = resolve_capture_results(args.capture_results, Path(args.capture_root))
    report = calibrate_real_phase_captures(
        manifest_path=Path(args.manifest),
        capture_paths=capture_paths,
        min_views=args.min_views,
        validation_views=args.validation_views,
        cross_validation_folds=args.cross_validation_folds,
        allow_self_test_capture=args.allow_self_test_capture,
    )
    write_json(output_dir / "result.json", report)
    write_mono_summary(output_dir / "summary.md", report)
    print_status(output_dir, report)
    return 0 if report["accepted"] or args.allow_failed_gate else 2


def calibrate_mono_charuco(args: argparse.Namespace) -> int:
    return run_mono_charuco_calibration(args)


def calibrate_stereo_phase(args: argparse.Namespace) -> int:
    output_dir = ensure_dir(args.output)
    left_paths, right_paths = resolve_paired_results(
        left_root=Path(args.left_root),
        right_root=Path(args.right_root),
        left_results=args.left_results,
        right_results=args.right_results,
    )
    report = calibrate_stereo_phase_captures(
        manifest_path=Path(args.manifest),
        left_paths=left_paths,
        right_paths=right_paths,
        left_mono_path=Path(args.left_mono_calibration) if args.left_mono_calibration else None,
        right_mono_path=Path(args.right_mono_calibration) if args.right_mono_calibration else None,
        min_pairs=args.min_pairs,
        validation_pairs=args.validation_pairs,
        cross_validation_folds=args.cross_validation_folds,
        allow_self_test_capture=args.allow_self_test_capture,
    )
    write_json(output_dir / "result.json", report)
    write_stereo_summary(output_dir / "summary.md", report)
    print_status(output_dir, report)
    return 0 if report["accepted"] or args.allow_failed_gate else 2


def calibrate_stereo_charuco(args: argparse.Namespace) -> int:
    return run_stereo_charuco_calibration(args)


def calibrate_robust_stereo_ball(args: argparse.Namespace) -> int:
    return run_robust_stereo_ball_calibration(args)


def calibrate_real_charuco_refine(args: argparse.Namespace) -> int:
    return run_real_charuco_refinement(args)


def route_scorecard(args: argparse.Namespace) -> int:
    output_dir = ensure_dir(args.output)
    report = build_scorecard(
        Path(args.runs_root),
        required_source_roots=[Path(value) for value in args.required_source_root],
    )
    write_json(output_dir / "scorecard.json", report)
    write_scorecard_summary(output_dir / "summary.md", report)
    print(f"saved={output_dir}")
    return 0


def route_algorithm_matrix(args: argparse.Namespace) -> int:
    output_dir = ensure_dir(args.output)
    scorecard = load_or_build_scorecard(
        Path(args.scorecard),
        Path(args.runs_root),
        required_source_roots=[Path(value) for value in args.required_source_root],
    )
    report = build_algorithm_matrix(scorecard)
    write_json(output_dir / "matrix.json", report)
    write_algorithm_matrix_summary(output_dir / "summary.md", report)
    print(f"saved={output_dir}")
    print(f"status={report['status']} gaps={len(report['gaps'])}")
    return 0 if report["status"] == "ready" or args.allow_partial_exit else 2


def route_readiness(args: argparse.Namespace) -> int:
    output_dir = ensure_dir(args.output)
    report = build_readiness_report(
        runs_root=Path(args.runs_root),
        scorecard_path=Path(args.scorecard),
        required_source_roots=[Path(value) for value in args.required_source_root],
        allow_self_test_capture=args.allow_self_test_capture,
        max_validation_rms_px=args.max_validation_rms,
        max_cv_rms_px=args.max_cv_rms,
        max_stereo_rms_px=args.max_stereo_rms,
    )
    write_json(output_dir / "readiness.json", report)
    write_readiness_summary(output_dir / "summary.md", report)
    print(f"saved={output_dir}")
    print(f"status={report['status']} blockers={len(report['blockers'])}")
    return 0 if report["status"] == "ready" or args.allow_blocked_exit else 2


def route_run(args: argparse.Namespace) -> int:
    args = apply_session_dir_defaults(args)
    runs_root = Path(args.runs_root)
    output_dir = runs_root / "phase_capture_route_run"
    left_batch_manifest = effective_left_batch_manifest(args)
    right_batch_manifest = effective_right_batch_manifest(args)
    steps = route_steps(args, runs_root, left_batch_manifest, right_batch_manifest)
    if args.preflight_only:
        steps = preflight_only_steps(args, runs_root, left_batch_manifest, right_batch_manifest)
    if args.dry_run:
        for step in steps:
            print(f"{step.name}: {format_command(step.command)}")
        return 0
    output_dir.mkdir(parents=True, exist_ok=True)
    report = run_steps(steps)
    report.update(
        {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "runs_root": str(runs_root),
            "left_batch_manifest": left_batch_manifest,
            "right_batch_manifest": right_batch_manifest,
            "build_batches": bool(args.build_batches),
            "session_dir": args.session_dir,
        }
    )
    write_json(output_dir / "result.json", report)
    write_route_run_summary(output_dir / "summary.md", report)
    if not args.skip_handoff:
        report["handoff"] = run_handoff(args, runs_root)
        write_json(output_dir / "result.json", report)
        write_route_run_summary(output_dir / "summary.md", report)
    print(f"saved={output_dir}")
    print(f"status={report['status']} completed_steps={report['completed_steps']}/{report['planned_steps']}")
    return 0 if report["status"] == "ready" or args.allow_failed_route else 2


def route_fixture(args: argparse.Namespace) -> int:
    output_dir, workspace_dir, cleanup_workspace = prepare_workspace(args)
    report: dict[str, Any] = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "blocked",
        "output_dir": str(output_dir),
        "workspace_dir": str(workspace_dir),
    }
    try:
        report.update(run_fixture(args, output_dir, workspace_dir))
    finally:
        if cleanup_workspace and not args.keep_temp:
            shutil.rmtree(workspace_dir, ignore_errors=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "result.json", report)
    write_fixture_summary(output_dir / "summary.md", report)
    print(f"saved={output_dir}")
    print(f"status={report['status']} readiness={report.get('readiness_status')}")
    return 0 if report["status"] == "ready" else 2


def route_handoff(args: argparse.Namespace) -> int:
    output_dir = Path(args.output) if args.output else Path(args.runs_root) / "phase_capture_route_handoff"
    output_dir.mkdir(parents=True, exist_ok=True)
    report = build_handoff_report(
        runs_root=Path(args.runs_root),
        session_dir=args.session_dir,
    )
    write_json(output_dir / "result.json", report)
    write_handoff_summary(output_dir / "summary.md", report)
    print(f"saved={output_dir}")
    print(f"status={report['status']} next_stage={report['next_stage']}")
    return 0 if report["status"] == "ready" or args.allow_blocked_exit else 2


def package_export(args: argparse.Namespace) -> int:
    output_dir = ensure_dir(args.output)
    report = build_package_report(
        runs_root=Path(args.runs_root),
        left_mono_path=Path(args.left_mono),
        right_mono_path=Path(args.right_mono),
        stereo_path=Path(args.stereo),
        readiness_path=Path(args.readiness),
    )
    package_path = output_dir / "package.json"
    left_intrinsics_path = output_dir / "left_intrinsics.json"
    right_intrinsics_path = output_dir / "right_intrinsics.json"
    project_calibration_path = output_dir / "stereo_calibration.json"
    opencv_yaml_path = output_dir / "opencv_stereo.yml"
    left_intrinsics_validation = {"status": "skipped", "accepted": False, "failures": []}
    right_intrinsics_validation = {"status": "skipped", "accepted": False, "failures": []}
    stereo_artifact_validation = {"status": "skipped", "accepted": False, "failures": []}
    opencv_yaml_validation = {"status": "skipped", "accepted": False, "failures": []}
    left_intrinsics_artifact = None
    right_intrinsics_artifact = None
    project_calibration_artifact = None
    opencv_yaml_artifact = None
    if report["accepted"]:
        left_intrinsics_validation = write_mono_intrinsics(left_intrinsics_path, report, "left")
        right_intrinsics_validation = write_mono_intrinsics(right_intrinsics_path, report, "right")
        stereo_artifact_validation = write_project_stereo_calibration(project_calibration_path, report)
        opencv_yaml_validation = write_opencv_stereo_yaml(opencv_yaml_path, report)
        if (
            left_intrinsics_validation["accepted"]
            and right_intrinsics_validation["accepted"]
            and stereo_artifact_validation["accepted"]
            and opencv_yaml_validation["accepted"]
        ):
            left_intrinsics_artifact = package_artifact_reference(left_intrinsics_path, output_dir)
            right_intrinsics_artifact = package_artifact_reference(right_intrinsics_path, output_dir)
            project_calibration_artifact = package_artifact_reference(project_calibration_path, output_dir)
            opencv_yaml_artifact = package_artifact_reference(opencv_yaml_path, output_dir)
        else:
            artifact_validations = {
                "left_intrinsics": left_intrinsics_validation,
                "right_intrinsics": right_intrinsics_validation,
                "project_stereo_calibration": stereo_artifact_validation,
                "opencv_stereo_yaml": opencv_yaml_validation,
            }
            report["failures"].extend(artifact_failures(artifact_validations))
            report["recommended_actions"] = dedupe_strings(
                list(report.get("recommended_actions", [])) + artifact_recommended_actions(artifact_validations)
            )
            report["status"] = "blocked"
            report["accepted"] = False
            unlink_artifacts(left_intrinsics_path, right_intrinsics_path, project_calibration_path, opencv_yaml_path)
    else:
        unlink_artifacts(left_intrinsics_path, right_intrinsics_path, project_calibration_path, opencv_yaml_path)
    report["artifacts"] = {
        "package_json": package_artifact_reference(package_path, output_dir),
        "left_intrinsics": left_intrinsics_artifact,
        "right_intrinsics": right_intrinsics_artifact,
        "project_stereo_calibration": project_calibration_artifact,
        "opencv_stereo_yaml": opencv_yaml_artifact,
        "left_intrinsics_validation": left_intrinsics_validation,
        "right_intrinsics_validation": right_intrinsics_validation,
        "project_stereo_calibration_validation": stereo_artifact_validation,
        "opencv_stereo_yaml_validation": opencv_yaml_validation,
    }
    write_json(package_path, report)
    write_package_summary(output_dir / "summary.md", report)
    print_status(output_dir, report)
    return 0 if report["accepted"] or args.allow_failed_package else 2


def package_verify(args: argparse.Namespace) -> int:
    package_path = resolve_package_path(args)
    output_dir = Path(args.output) if args.output else package_path.parent / "verification"
    output_dir.mkdir(parents=True, exist_ok=True)
    report = verify_package(package_path)
    write_json(output_dir / "result.json", report)
    write_package_verify_summary(output_dir / "summary.md", report)
    print_status(output_dir, report)
    return 0 if report["accepted"] or args.allow_failed_package else 2


def report_robust_stereo_html(args: argparse.Namespace) -> int:
    return generate_robust_stereo_html(args)


def report_rms_summary(args: argparse.Namespace) -> int:
    return generate_rms_summary(args)


def experiment_imaging_chain_sensitivity(args: argparse.Namespace) -> int:
    return run_imaging_chain_sensitivity(args)


def experiment_charuco_rehearsal(args: argparse.Namespace) -> int:
    return run_charuco_rehearsal(args)


def experiment_board_warp_sensitivity(args: argparse.Namespace) -> int:
    return run_board_warp_sensitivity(args)


def experiment_warped_board_image(args: argparse.Namespace) -> int:
    return run_warped_board_image_rehearsal(args)


def experiment_joint_board_bundle(args: argparse.Namespace) -> int:
    return run_joint_board_bundle_adjustment(args)


def experiment_circle_grid(args: argparse.Namespace) -> int:
    return run_circle_grid_rehearsal(args)


def experiment_phase_pattern(args: argparse.Namespace) -> int:
    return run_phase_pattern_rehearsal(args)


def experiment_phase_grid_reprojection(args: argparse.Namespace) -> int:
    return run_phase_grid_reprojection(args)


def experiment_phase_reprojection_validation_sweep(args: argparse.Namespace) -> int:
    return run_phase_reprojection_validation_sweep(args)


def experiment_phase_fullboard_photometric(args: argparse.Namespace) -> int:
    return run_phase_fullboard_photometric_rehearsal(args)


def experiment_pose_coverage_sensitivity(args: argparse.Namespace) -> int:
    return run_pose_coverage_sensitivity(args)


def experiment_discocal_integration(args: argparse.Namespace) -> int:
    return run_discocal_integration(args)


def ensure_dir(path: str | Path) -> Path:
    output_dir = Path(path)
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def print_status(output_dir: Path, report: dict[str, Any]) -> None:
    print(f"saved={output_dir}")
    print(f"status={report['status']} accepted={report['accepted']}")


if __name__ == "__main__":
    raise SystemExit(main())
