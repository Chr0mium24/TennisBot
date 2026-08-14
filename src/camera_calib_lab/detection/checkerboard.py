from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from camera_calib_lab.contracts.observations import ObservationSet, ObservationView
from camera_calib_lab.contracts.session import CaptureSession, FrameSet
from camera_calib_lab.registries.detectors import register_detector
from camera_calib_lab.targets.checkerboard import DEFAULT_CHECKERBOARD_PARAMETERS


@dataclass(frozen=True)
class OpenCVCheckerboardDetector:
    id: str = "checkerboard.opencv"
    name: str = "OpenCV checkerboard detector"
    target_types: tuple[str, ...] = ("checkerboard",)

    def detect(self, session: CaptureSession) -> ObservationSet:
        if session.target.target_type != "checkerboard":
            raise ValueError(f"{self.id} requires a checkerboard target")
        params = {**DEFAULT_CHECKERBOARD_PARAMETERS, **session.target.parameters}
        pattern_size = (int(params["cols"]), int(params["rows"]))
        square_length = float(params["square_length_m"])
        object_template = checkerboard_object_points(pattern_size, square_length)
        image_size: tuple[int, int] | None = None
        views = []
        for frame_set in session.frames:
            view = detect_frame_set(frame_set, pattern_size, object_template)
            views.append(view)
            if image_size is None:
                size = view.quality.get("image_size")
                if isinstance(size, (list, tuple)) and len(size) == 2:
                    image_size = (int(size[0]), int(size[1]))
        return ObservationSet(
            observation_id=f"{session.session_id}:{self.id}",
            target_type=session.target.target_type,
            topology=session.topology,
            image_size=image_size or (0, 0),
            views=tuple(views),
            metadata={"detector_id": self.id},
        )


def checkerboard_object_points(pattern_size: tuple[int, int], square_length: float) -> np.ndarray:
    cols, rows = pattern_size
    points = np.zeros((cols * rows, 3), dtype=np.float32)
    for row in range(rows):
        for col in range(cols):
            index = row * cols + col
            points[index, 0] = col * square_length
            points[index, 1] = row * square_length
    return points


def detect_frame_set(
    frame_set: FrameSet,
    pattern_size: tuple[int, int],
    object_template: np.ndarray,
) -> ObservationView:
    if not frame_set.frame_paths:
        return rejected_view(frame_set, "missing frame path")
    image_path = frame_set.frame_paths[0]
    image = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if image is None:
        return rejected_view(frame_set, f"unreadable image: {image_path}")
    image_size = (int(image.shape[1]), int(image.shape[0]))
    found, corners = cv2.findChessboardCorners(image, pattern_size)
    if not found or corners is None:
        return ObservationView(
            view_id=frame_set.view_id,
            camera_id=frame_set.camera_id,
            frame_paths=frame_set.frame_paths,
            object_points=(),
            image_points=(),
            accepted=False,
            rejection_reason="checkerboard not detected",
            quality={"corner_count": 0, "image_size": list(image_size)},
        )
    refined = cv2.cornerSubPix(
        image,
        corners,
        winSize=(5, 5),
        zeroZone=(-1, -1),
        criteria=(cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 1e-3),
    )
    image_points = refined.reshape(-1, 2)
    return ObservationView(
        view_id=frame_set.view_id,
        camera_id=frame_set.camera_id,
        frame_paths=frame_set.frame_paths,
        object_points=tuple(tuple(float(coord) for coord in row) for row in object_template.tolist()),
        image_points=tuple((float(row[0]), float(row[1])) for row in image_points.tolist()),
        ids=tuple(range(len(image_points))),
        accepted=True,
        quality={"corner_count": int(len(image_points)), "image_size": list(image_size)},
    )


def rejected_view(frame_set: FrameSet, reason: str) -> ObservationView:
    return ObservationView(
        view_id=frame_set.view_id,
        camera_id=frame_set.camera_id,
        frame_paths=frame_set.frame_paths,
        object_points=(),
        image_points=(),
        ids=(),
        accepted=False,
        rejection_reason=reason,
    )


register_detector(OpenCVCheckerboardDetector())
