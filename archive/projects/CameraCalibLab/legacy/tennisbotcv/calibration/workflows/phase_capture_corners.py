from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
from scipy.optimize import least_squares

from tennisbotcv.calibration.workflows.phase_capture_sequence import (
    rectify_frames,
)
from tennisbotcv.calibration.targets.phase_assets import decode_centers


def propose_corners(
    manifest: dict[str, Any],
    frames: list[np.ndarray],
    reference_frames: list[np.ndarray],
    target_corners: np.ndarray,
    min_area_fraction: float,
    max_area_fraction: float,
    refine_corners: bool,
    phase_correction: bool,
    patch_size_px: int,
    refine_stride: int,
    refine_radius_px: float,
) -> dict[str, Any]:
    target = manifest.get("target", {})
    centers = np.asarray(manifest.get("geometry", {}).get("centers_px", []), dtype=np.float64)
    observed = detect_active_quad(frames, min_area_fraction, max_area_fraction, "captured")
    if not observed.get("accepted"):
        return observed
    reference = detect_active_quad(reference_frames, 0.005, 0.995, "asset")
    if not reference.get("accepted"):
        return blocked_proposal(
            "failed to infer exported asset active-region geometry",
            reference=reference,
        )
    homography = cv2.getPerspectiveTransform(
        np.asarray(reference["active_corners_px"], dtype=np.float32),
        np.asarray(observed["active_corners_px"], dtype=np.float32),
    )
    corners = cv2.perspectiveTransform(
        np.asarray(target_corners, dtype=np.float64).reshape(-1, 1, 2),
        homography,
    ).reshape(-1, 2)
    corners = order_corners(corners)
    refinement = {"enabled": False}
    if refine_corners:
        corners, refinement = refine_corners_photometric(
            frames=frames,
            reference_frames=reference_frames,
            target_corners=target_corners,
            initial_corners=corners,
            stride=max(2, int(refine_stride)),
            radius_px=float(refine_radius_px),
        )
    phase_refinement = {"enabled": False}
    if phase_correction:
        corners, phase_refinement = refine_corners_from_phase_decode(
            frames=frames,
            target=target,
            centers=centers,
            target_corners=target_corners,
            initial_corners=corners,
            patch_size_px=int(patch_size_px),
        )
    return {
        "accepted": True,
        "method": proposal_method(refinement, phase_refinement),
        "observed_active_method": observed.get("method"),
        "asset_active_method": reference.get("method"),
        "photometric_refinement": refinement,
        "phase_decode_refinement": phase_refinement,
        "image_size_px": observed.get("image_size_px"),
        "active_area_px": observed.get("area_px"),
        "active_area_fraction": observed.get("area_fraction"),
        "observed_active_corners_px": observed.get("active_corners_px"),
        "asset_active_corners_px": reference.get("active_corners_px"),
        "corners_px": corners.tolist(),
        "image_corners_arg": corners_to_arg(corners),
    }


def blocked_proposal(reason: str, **details: Any) -> dict[str, Any]:
    return {"accepted": False, "reason": reason, **details}


def proposal_method(photometric: dict[str, Any], phase_refinement: dict[str, Any]) -> str:
    method = "asset_active_region_homography"
    if photometric.get("accepted"):
        method += "_photometric_refine"
    if phase_refinement.get("accepted"):
        method += "_phase_decode_refine"
    return method


def detect_active_quad(
    frames: list[np.ndarray],
    min_area_fraction: float,
    max_area_fraction: float,
    label: str,
) -> dict[str, Any]:
    if not frames:
        return blocked_proposal(f"{label}: no frames loaded")
    height, width = frames[0].shape[:2]
    if any(frame.shape[:2] != (height, width) for frame in frames):
        return blocked_proposal(f"{label}: frames do not have consistent dimensions")
    activity = phase_activity_image(frames)
    mask = activity_mask(activity)
    contour = largest_contour(mask)
    if contour is None:
        return blocked_proposal(f"{label}: no active target contour found", activity_shape=list(activity.shape))
    image_area = float(width * height)
    area_px = float(cv2.contourArea(contour))
    area_fraction = area_px / max(image_area, 1.0)
    if area_fraction < min_area_fraction or area_fraction > max_area_fraction:
        return blocked_proposal(
            f"{label}: active target contour area outside limits",
            activity_shape=list(activity.shape),
            area_px=area_px,
            area_fraction=area_fraction,
        )
    active_corners, method = contour_quad(contour)
    active_corners = order_corners(active_corners)
    return {
        "accepted": True,
        "method": method,
        "image_size_px": [int(width), int(height)],
        "area_px": area_px,
        "area_fraction": area_fraction,
        "active_corners_px": active_corners.tolist(),
    }


def phase_activity_image(frames: list[np.ndarray]) -> np.ndarray:
    stack = np.stack([frame.astype(np.float32) for frame in frames], axis=0)
    if len(frames) >= 2:
        activity = np.std(stack, axis=0)
    else:
        activity = cv2.Laplacian(frames[0], cv2.CV_32F, ksize=3)
        activity = np.abs(activity)
    activity = cv2.GaussianBlur(activity, (0, 0), 2.0)
    minimum = float(np.min(activity))
    maximum = float(np.max(activity))
    if maximum <= minimum + 1e-9:
        return np.zeros_like(activity, dtype=np.uint8)
    return np.clip((activity - minimum) * (255.0 / (maximum - minimum)), 0, 255).astype(np.uint8)


def refine_corners_photometric(
    frames: list[np.ndarray],
    reference_frames: list[np.ndarray],
    target_corners: np.ndarray,
    initial_corners: np.ndarray,
    stride: int,
    radius_px: float,
) -> tuple[np.ndarray, dict[str, Any]]:
    if not frames or not reference_frames:
        return initial_corners, {"enabled": True, "accepted": False, "reason": "missing frames"}
    target_height, target_width = reference_frames[0].shape[:2]
    if target_width <= 0 or target_height <= 0:
        return initial_corners, {"enabled": True, "accepted": False, "reason": "invalid reference size"}
    frame_count = min(len(frames), len(reference_frames))
    sample_rows = np.arange(0, target_height, stride, dtype=np.int32)
    sample_cols = np.arange(0, target_width, stride, dtype=np.int32)
    sample_y, sample_x = np.meshgrid(sample_rows, sample_cols, indexing="ij")
    sample_y = sample_y.reshape(-1)
    sample_x = sample_x.reshape(-1)
    reference_samples = [
        reference_frames[index][sample_y, sample_x].astype(np.float64) / 255.0
        for index in range(frame_count)
    ]

    def residuals(delta: np.ndarray) -> np.ndarray:
        corners = initial_corners + delta.reshape(4, 2)
        homography = cv2.getPerspectiveTransform(
            corners.astype(np.float32),
            target_corners.astype(np.float32),
        )
        residual_blocks = []
        for index in range(frame_count):
            warped = cv2.warpPerspective(
                frames[index],
                homography,
                (target_width, target_height),
                flags=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=0,
            )
            observed = warped[sample_y, sample_x].astype(np.float64) / 255.0
            expected = reference_samples[index]
            design = np.column_stack([expected, np.ones_like(expected)])
            alpha, beta = np.linalg.lstsq(design, observed, rcond=None)[0]
            residual_blocks.append(observed - (alpha * expected + beta))
        return np.concatenate(residual_blocks)

    x0 = np.zeros(8, dtype=np.float64)
    before = residuals(x0)
    result = least_squares(
        residuals,
        x0,
        bounds=(-radius_px, radius_px),
        loss="soft_l1",
        f_scale=0.03,
        max_nfev=80,
        x_scale=max(radius_px, 1.0),
    )
    refined = initial_corners + result.x.reshape(4, 2)
    after = residuals(result.x)
    return order_corners(refined), {
        "enabled": True,
        "accepted": bool(result.success),
        "status": int(result.status),
        "message": str(result.message),
        "iterations": int(result.nfev),
        "stride": int(stride),
        "radius_px": float(radius_px),
        "residual_rms_before": rms(before),
        "residual_rms_after": rms(after),
        "corner_delta_rms_px": rms(result.x),
        "corner_delta_max_px": float(np.max(np.abs(result.x))) if result.x.size else 0.0,
    }


def refine_corners_from_phase_decode(
    frames: list[np.ndarray],
    target: dict[str, Any],
    centers: np.ndarray,
    target_corners: np.ndarray,
    initial_corners: np.ndarray,
    patch_size_px: int,
) -> tuple[np.ndarray, dict[str, Any]]:
    if len(centers) < 4:
        return initial_corners, {"enabled": True, "accepted": False, "reason": "not enough target centers"}
    before = decode_report_for_corners(frames, target, centers, target_corners, initial_corners, patch_size_px)
    samples = [
        sample
        for sample in before.get("samples", [])
        if sample.get("estimate_px") is not None
    ]
    if len(samples) < 4:
        return initial_corners, {
            "enabled": True,
            "accepted": False,
            "reason": "not enough decoded centers for homography correction",
            "decode_successes_before": before.get("successes", 0),
            "decode_rms_before": before.get("center_rms_px"),
        }
    estimated = np.asarray([sample["estimate_px"] for sample in samples], dtype=np.float64)
    truth = np.asarray([sample["truth_px"] for sample in samples], dtype=np.float64)
    correction, inliers = cv2.findHomography(estimated, truth, method=0)
    if correction is None:
        return initial_corners, {
            "enabled": True,
            "accepted": False,
            "reason": "failed to estimate decoded-center correction homography",
            "decode_successes_before": before.get("successes", 0),
            "decode_rms_before": before.get("center_rms_px"),
        }
    current = cv2.getPerspectiveTransform(
        initial_corners.astype(np.float32),
        target_corners.astype(np.float32),
    )
    refined_homography = correction @ current
    try:
        inverse = np.linalg.inv(refined_homography)
    except np.linalg.LinAlgError:
        return initial_corners, {
            "enabled": True,
            "accepted": False,
            "reason": "decoded-center correction homography is singular",
            "decode_successes_before": before.get("successes", 0),
            "decode_rms_before": before.get("center_rms_px"),
        }
    refined = cv2.perspectiveTransform(
        np.asarray(target_corners, dtype=np.float64).reshape(-1, 1, 2),
        inverse,
    ).reshape(-1, 2)
    refined = order_corners(refined)
    after = decode_report_for_corners(frames, target, centers, target_corners, refined, patch_size_px)
    return refined, {
        "enabled": True,
        "accepted": True,
        "decoded_points": int(len(samples)),
        "inliers": int(np.count_nonzero(inliers)) if inliers is not None else int(len(samples)),
        "decode_successes_before": before.get("successes", 0),
        "decode_rms_before": before.get("center_rms_px"),
        "decode_p95_before": before.get("center_p95_px"),
        "decode_successes_after": after.get("successes", 0),
        "decode_rms_after": after.get("center_rms_px"),
        "decode_p95_after": after.get("center_p95_px"),
    }


def decode_report_for_corners(
    frames: list[np.ndarray],
    target: dict[str, Any],
    centers: np.ndarray,
    target_corners: np.ndarray,
    corners: np.ndarray,
    patch_size_px: int,
) -> dict[str, Any]:
    rectified = rectify_frames(
        frames=frames,
        source_corners=corners,
        target_corners=target_corners,
        target=target,
    )
    return decode_centers(
        frames=rectified,
        centers=centers,
        target=target,
        patch_size_px=patch_size_px,
    )


def rms(values: np.ndarray) -> float:
    values = np.asarray(values, dtype=np.float64)
    if values.size == 0:
        return float("nan")
    return float(np.sqrt(np.mean(values * values)))


def activity_mask(activity: np.ndarray) -> np.ndarray:
    if activity.size == 0:
        return activity
    _, mask = cv2.threshold(activity, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    kernel_size = max(5, int(round(min(activity.shape[:2]) * 0.025)))
    if kernel_size % 2 == 0:
        kernel_size += 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    return mask


def largest_contour(mask: np.ndarray) -> np.ndarray | None:
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    return max(contours, key=cv2.contourArea)


def contour_quad(contour: np.ndarray) -> tuple[np.ndarray | None, str]:
    perimeter = cv2.arcLength(contour, True)
    for epsilon_fraction in np.linspace(0.01, 0.08, 15):
        approx = cv2.approxPolyDP(contour, epsilon_fraction * perimeter, True)
        if len(approx) == 4:
            return approx.reshape(4, 2).astype(np.float64), f"contour_approx_eps_{epsilon_fraction:.3f}"
    rectangle = cv2.minAreaRect(contour)
    corners = cv2.boxPoints(rectangle)
    return corners.astype(np.float64), "min_area_rect_fallback"


def order_corners(corners: np.ndarray) -> np.ndarray:
    corners = np.asarray(corners, dtype=np.float64).reshape(4, 2)
    sums = corners[:, 0] + corners[:, 1]
    diffs = corners[:, 0] - corners[:, 1]
    ordered = np.zeros((4, 2), dtype=np.float64)
    ordered[0] = corners[int(np.argmin(sums))]
    ordered[2] = corners[int(np.argmax(sums))]
    ordered[1] = corners[int(np.argmax(diffs))]
    ordered[3] = corners[int(np.argmin(diffs))]
    return ordered


def corners_to_arg(corners: np.ndarray) -> str:
    return ";".join(f"{float(x):.3f},{float(y):.3f}" for x, y in corners)


def write_overlay(path: Path, frames: list[np.ndarray], proposal: dict[str, Any]) -> None:
    if not frames:
        return
    base = cv2.cvtColor(frames[0], cv2.COLOR_GRAY2BGR)
    corners = proposal.get("corners_px")
    if corners is not None:
        points = np.round(np.asarray(corners, dtype=np.float64)).astype(np.int32)
        cv2.polylines(base, [points.reshape(-1, 1, 2)], True, (0, 255, 255), 2, cv2.LINE_AA)
        for index, point in enumerate(points):
            cv2.circle(base, tuple(point), 6, (0, 0, 255), 2, cv2.LINE_AA)
            cv2.putText(
                base,
                str(index),
                tuple(point + np.asarray([8, -8])),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 0, 255),
                2,
                cv2.LINE_AA,
            )
    cv2.imwrite(str(path), base)


def write_summary(path: Path, report: dict[str, Any]) -> None:
    proposal = report["proposal"]
    lines = [
        "# Phase Capture Corner Proposal",
        "",
        f"- status: {report['status']}",
        f"- accepted: {report['accepted']}",
        f"- path source: {report['path_source']}",
        f"- method: {proposal.get('method')}",
        f"- active area fraction: {format_optional(proposal.get('active_area_fraction'))}",
        f"- image corners: `{proposal.get('image_corners_arg', '')}`",
        f"- phase decode RMS before: {format_optional(proposal.get('phase_decode_refinement', {}).get('decode_rms_before'))} px",
        f"- phase decode RMS after: {format_optional(proposal.get('phase_decode_refinement', {}).get('decode_rms_after'))} px",
        "",
        "## Corners",
        "",
        "| order | x | y |",
        "|---:|---:|---:|",
    ]
    for index, corner in enumerate(proposal.get("corners_px") or []):
        lines.append(f"| {index} | {float(corner[0]):.3f} | {float(corner[1]):.3f} |")
    if proposal.get("reason"):
        lines.extend(["", "## Failure", "", f"- {proposal['reason']}"])
    if report["warnings"]:
        lines.extend(["", "## Warnings", ""])
        for warning in report["warnings"]:
            lines.append(f"- {warning}")
    lines.append("")
    lines.append(
        "Interpretation: this proposes `image_corners` for manual review. Verify `corner_overlay.png` before using the values in calibration."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: Any) -> str:
    if value is None:
        return "nan"
    return f"{float(value):.6f}"
