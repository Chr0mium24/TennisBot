from __future__ import annotations

_LOADED = False


def load_builtin_plugins() -> None:
    global _LOADED
    if _LOADED:
        return

    import camera_calib_lab.targets.checkerboard  # noqa: F401
    import camera_calib_lab.targets.charuco  # noqa: F401
    import camera_calib_lab.targets.circle_grid  # noqa: F401
    import camera_calib_lab.targets.phase.schema  # noqa: F401

    import camera_calib_lab.detection.checkerboard  # noqa: F401
    import camera_calib_lab.detection.charuco  # noqa: F401
    import camera_calib_lab.detection.circle_grid  # noqa: F401
    import camera_calib_lab.detection.phase.decode  # noqa: F401

    import camera_calib_lab.solvers.mono.opencv_intrinsics  # noqa: F401
    import camera_calib_lab.solvers.stereo.opencv_extrinsics  # noqa: F401

    import camera_calib_lab.comparison.metrics  # noqa: F401
    import camera_calib_lab.simulation.synthetic_session  # noqa: F401

    import camera_calib_lab.methods.mono.checkerboard_opencv  # noqa: F401
    import camera_calib_lab.methods.mono.charuco_opencv  # noqa: F401
    import camera_calib_lab.methods.mono.circle_grid_opencv  # noqa: F401
    import camera_calib_lab.methods.mono.phase_reprojection  # noqa: F401
    import camera_calib_lab.methods.stereo.checkerboard_opencv  # noqa: F401
    import camera_calib_lab.methods.stereo.charuco_opencv  # noqa: F401
    import camera_calib_lab.methods.stereo.phase_reprojection  # noqa: F401

    _LOADED = True
