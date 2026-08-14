from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from camera_calib_lab.contracts.observations import ObservationSet, ObservationView
from camera_calib_lab.contracts.session import CaptureSession, FrameSet
from camera_calib_lab.registries.detectors import register_detector
from camera_calib_lab.targets.circle_grid import DEFAULT_CIRCLE_GRID_PARAMETERS


@dataclass(frozen=True)
class OpenCVCircleGridDetector:
    id: str = "circle_grid.opencv"
    name: str = "OpenCV circle-grid detector"
    target_types: tuple[str, ...] = ("circle_grid",)

    def detect(self, session: CaptureSession) -> ObservationSet:
        if session.target.target_type != "circle_grid":
            raise ValueError(f"{self.id} requires a circle_grid target")
        params = {**DEFAULT_CIRCLE_GRID_PARAMETERS, **session.target.parameters}
        pattern_size = (int(params["cols"]), int(params["rows"]))
        spacing = float(params["spacing_m"])
        asymmetric = bool(params.get("asymmetric", False))
        object_template = circle_grid_object_points(pattern_size, spacing, asymmetric)
        flags = cv2.CALIB_CB_ASYMMETRIC_GRID if asymmetric else cv2.CALIB_CB_SYMMETRIC_GRID
        blob_detector = circle_grid_blob_detector()
        image_size: tuple[int, int] | None = None
        views = []
        for frame_set in session.frames:
            view = detect_frame_set(frame_set, pattern_size, object_template, flags, blob_detector)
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


def circle_grid_object_points(
    pattern_size: tuple[int, int],
    spacing: float,
    asymmetric: bool = False,
) -> np.ndarray:
    cols, rows = pattern_size
    points = np.zeros((cols * rows, 3), dtype=np.float32)
    for row in range(rows):
        for col in range(cols):
            index = row * cols + col
            points[index, 0] = (col + (0.5 if asymmetric and row % 2 else 0.0)) * spacing
            points[index, 1] = row * spacing
    return points


def circle_grid_blob_detector() -> cv2.SimpleBlobDetector:
    params = cv2.SimpleBlobDetector_Params()
    params.filterByColor = True
    params.blobColor = 0
    params.filterByArea = True
    params.minArea = 40.0
    params.maxArea = 100000.0
    params.filterByCircularity = True
    params.minCircularity = 0.65
    params.filterByConvexity = False
    params.filterByInertia = False
    return cv2.SimpleBlobDetector_create(params)


def detect_frame_set(
    frame_set: FrameSet,
    pattern_size: tuple[int, int],
    object_template: np.ndarray,
    flags: int,
    blob_detector: cv2.SimpleBlobDetector,
) -> ObservationView:
    if not frame_set.frame_paths:
        return rejected_view(frame_set, "missing frame path")
    image_path = frame_set.frame_paths[0]
    image = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if image is None:
        return rejected_view(frame_set, f"unreadable image: {image_path}")
    image_size = (int(image.shape[1]), int(image.shape[0]))
    found, centers = cv2.findCirclesGrid(image, pattern_size, flags=flags, blobDetector=blob_detector)
    if not found or centers is None:
        return ObservationView(
            view_id=frame_set.view_id,
            camera_id=frame_set.camera_id,
            frame_paths=frame_set.frame_paths,
            object_points=(),
            image_points=(),
            ids=(),
            accepted=False,
            rejection_reason="circle grid not detected",
            quality={"center_count": 0, "image_size": list(image_size)},
        )
    image_points = centers.reshape(-1, 2)
    return ObservationView(
        view_id=frame_set.view_id,
        camera_id=frame_set.camera_id,
        frame_paths=frame_set.frame_paths,
        object_points=tuple(tuple(float(coord) for coord in row) for row in object_template.tolist()),
        image_points=tuple((float(row[0]), float(row[1])) for row in image_points.tolist()),
        ids=tuple(range(len(image_points))),
        accepted=True,
        quality={"center_count": int(len(image_points)), "image_size": list(image_size)},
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


register_detector(OpenCVCircleGridDetector())
