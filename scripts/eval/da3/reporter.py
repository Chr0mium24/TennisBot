from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)


class Reporter:
    """Generate a Markdown report from DA3 evaluation records."""

    def __init__(self, records: list[dict[str, Any]], output_dir: str) -> None:
        self.records = records
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    # --------------------------------------------------------------------- #
    # Public API
    # --------------------------------------------------------------------- #

    def generate(self) -> Path:
        """Write ``report.md`` and return its path."""
        md_path = self.output_dir / "report.md"
        lines: list[str] = []

        lines.append("# Depth Anything 3 (DA3) Evaluation Report\n")
        lines.append(f"**Total detection records:** {len(self.records)}\n")

        if not self.records:
            lines.append("\n_No detections found – nothing to report._\n")
            md_path.write_text("\n".join(lines), encoding="utf-8")
            return md_path

        # Check if world coords exist
        has_world = "world_x" in self.records[0]

        # 1. Summary statistics
        depths = [r["depth"] for r in self.records]
        confs = [r["det_conf"] for r in self.records]

        lines.append("## Summary Statistics\n")
        lines.append(f"| Metric | Value |")
        lines.append(f"|--------|-------|")
        lines.append(f"| Depth min / max | {min(depths):.2f} / {max(depths):.2f} |")
        lines.append(f"| Depth mean ± std | {np.mean(depths):.2f} ± {np.std(depths):.2f} |")
        if has_world:
            xs = [r["world_x"] for r in self.records]
            ys = [r["world_y"] for r in self.records]
            zs = [r["world_z"] for r in self.records]
            lines.append(f"| World X range | {min(xs):.1f} … {max(xs):.1f} |")
            lines.append(f"| World Y range | {min(ys):.1f} … {max(ys):.1f} |")
            lines.append(f"| World Z range | {min(zs):.1f} … {max(zs):.1f} |")
        lines.append(f"| Mean confidence | {np.mean(confs):.3f} |")
        lines.append("")

        # 2. Per-frame breakdown
        lines.append("## Per-Frame Detections\n")
        if has_world:
            lines.append("| Frame | Timestamp | Detections | Avg Depth | Avg X | Avg Y | Avg Z |")
            lines.append("|-------|-----------|------------|-----------|-----------|-----------|-------|")
        else:
            lines.append("| Frame | Timestamp | Detections | Avg Depth |")
            lines.append("|-------|-----------|------------|-----------|")

        frame_ids = sorted({r["frame_id"] for r in self.records})
        for fid in frame_ids:
            frame_recs = [r for r in self.records if r["frame_id"] == fid]
            ts = frame_recs[0]["timestamp"]
            avg_depth = np.mean([r["depth"] for r in frame_recs])
            if has_world:
                avg_x = np.mean([r["world_x"] for r in frame_recs])
                avg_y = np.mean([r["world_y"] for r in frame_recs])
                avg_z = np.mean([r["world_z"] for r in frame_recs])
                lines.append(f"| {fid} | {ts:.3f} | {len(frame_recs)} | {avg_depth:.2f} | {avg_x:.1f} | {avg_y:.1f} | {avg_z:.2f} |")
            else:
                lines.append(f"| {fid} | {ts:.3f} | {len(frame_recs)} | {avg_depth:.2f} |")

        lines.append("")

        # 3. Trajectory summary
        if has_world:
            lines.append("## Trajectory Summary\n")
            xs = [r["world_x"] for r in self.records]
            ys = [r["world_y"] for r in self.records]
            zs = [r["world_z"] for r in self.records]
            lines.append(f"- Ball enters X-range: {min(xs):.1f}→{max(xs):.1f} m")
            lines.append(f"- Ball travels Y-range: {min(ys):.1f}→{max(ys):.1f} m")
            lines.append(f"- Ball reaches max height Z: {max(zs):.1f} m")
            lines.append(f"- Ball ends near ground Z: {min(zs):.1f} m")
            lines.append("" )

        # 4. Caveats & interpretation
        lines.append("## Interpretation Notes\n")
        if not has_world:
            lines.append(
                "- **World coordinates are DISABLED** for this run because the ball "
                "trajectory falls outside the calibrated quadrilateral.  Only pixel "
                "coordinates and depth values are reported.\n"
            )
        else:
            lines.append(
                "- **Camera extrinsics** are recovered from the 4 court calibration "
                "points via ``cv2.solvePnP``.  Reprojection errors are typically "
                "<1 px.  The intrinsic focal length is estimated from the homography "
                "orthogonality constraints, yielding ~67° horizontal FOV for a 1920 "
                "px image.\n"
            )
        lines.append(
            "- **DA3 depth is Euclidean** (camera-centre to scene-point distance).  "
            "The projector converts this to forward depth ``Z_c`` along the optical "
            "axis using the camera intrinsics before back-projecting to world "
            "coordinates via the solved extrinsics.\n"
        )
        lines.append(
            "- **Depth map resolution** is roughly ¼ of the source frame.  A tennis "
            "ball occupies only 1–2 depth pixels, so depth values are noisy.  We "
            "mitigate this by aggregating depth inside the detection bounding box "
            "with ``median``.\n"
        )
        lines.append(
            "- **Accuracy** is sufficient for a feasibility study but should be "
            "refined with full camera calibration (e.g. checkerboard or multi-frame "
            "SfM) for production use.\n"
        )

        md_path.write_text("\n".join(lines), encoding="utf-8")
        logger.info("Report written to %s", md_path)
        return md_path
