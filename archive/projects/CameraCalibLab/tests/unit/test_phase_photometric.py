from __future__ import annotations

import numpy as np

from camera_calib_lab.detection.phase.photometric import (
    CandidateImagingModel,
    FringePatchConfig,
    encode_candidate_frames,
    estimate_fringe_xy_center,
    estimate_photometric_candidate_center,
    render_fringe_xy_patch,
)


def test_defocus_photometric_candidate_refines_fringe_center() -> None:
    config = FringePatchConfig(patch_size_px=72, pitch_px=18.0, phase_steps=4)
    truth = np.asarray([41.35, 31.70], dtype=np.float64)
    initial = truth + np.asarray([-0.8, 0.6], dtype=np.float64)
    observed_model = CandidateImagingModel(
        name="elliptic:3.5",
        defocus_radius_px=3.5,
        defocus_ellipticity=0.62,
        defocus_angle_deg=28.0,
        gamma=2.2,
        exposure=0.9,
    )
    frames = encode_candidate_frames(render_fringe_xy_patch(truth, config), observed_model)

    direct = estimate_fringe_xy_center(frames, initial, config.pitch_px, config.phase_steps)
    refined = estimate_photometric_candidate_center(
        frames,
        initial,
        config,
        [
            CandidateImagingModel(name="simple:0"),
            observed_model,
        ],
    )

    assert direct is not None
    assert refined is not None
    assert refined.candidate_name == "elliptic:3.5"
    assert np.linalg.norm(np.asarray(refined.center) - truth) < np.linalg.norm(direct - truth)
    assert np.linalg.norm(np.asarray(refined.center) - truth) < 0.003
