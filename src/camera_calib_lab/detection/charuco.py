from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from camera_calib_lab.contracts.observations import ObservationSet, ObservationView
from camera_calib_lab.contracts.session import CaptureSession, FrameSet
from camera_calib_lab.registries.detectors import register_detector
from camera_calib_lab.targets.charuco import charuco_board_from_spec


@dataclass(frozen=True)
class OpenCVCharucoDetector:
    id: str = "charuco.opencv"
    name: str = "OpenCV ChArUco detector"
    target_types: tuple[str, ...] = ("charuco",)
    min_corners: int = 6

    def detect(self, session: CaptureSession) -> ObservationSet:
        if session.target.target_type != "charuco":
            raise ValueError(f"{self.id} requires a charuco target")
        board = charuco_board_from_spec(session.target)
        detector = cv2.aruco.CharucoDetector(board)
        image_size: tuple[int, int] | None = None
        views = []
        for frame_set in session.frames:
            view = detect_frame_set(frame_set, board, detector, self.min_corners)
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


def detect_frame_set(
    frame_set: FrameSet,
    board: cv2.aruco.CharucoBoard,
    detector: cv2.aruco.CharucoDetector,
    min_corners: int,
) -> ObservationView:
    if not frame_set.frame_paths:
        return rejected_view(frame_set, "missing frame path")
    image_path = frame_set.frame_paths[0]
    image = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if image is None:
        return rejected_view(frame_set, f"unreadable image: {image_path}")
    image_size = (int(image.shape[1]), int(image.shape[0]))
    corners, ids, _marker_corners, _marker_ids = detector.detectBoard(image)
    count = 0 if ids is None else int(len(ids))
    if ids is None or corners is None or count < min_corners:
        return ObservationView(
            view_id=frame_set.view_id,
            camera_id=frame_set.camera_id,
            frame_paths=frame_set.frame_paths,
            object_points=(),
            image_points=(),
            ids=(),
            accepted=False,
            rejection_reason=f"detected {count} ChArUco corners, need at least {min_corners}",
            quality={"corner_count": count, "image_size": list(image_size)},
        )
    object_points, image_points = board.matchImagePoints(corners, ids)
    object_array = np.asarray(object_points, dtype=np.float64).reshape(-1, 3)
    image_array = np.asarray(image_points, dtype=np.float64).reshape(-1, 2)
    return ObservationView(
        view_id=frame_set.view_id,
        camera_id=frame_set.camera_id,
        frame_paths=frame_set.frame_paths,
        object_points=tuple(tuple(float(coord) for coord in row) for row in object_array.tolist()),
        image_points=tuple((float(row[0]), float(row[1])) for row in image_array.tolist()),
        ids=tuple(int(item) for item in ids.reshape(-1).tolist()),
        accepted=True,
        quality={"corner_count": count, "image_size": list(image_size)},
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


register_detector(OpenCVCharucoDetector())
