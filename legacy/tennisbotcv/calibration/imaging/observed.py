from __future__ import annotations

from dataclasses import dataclass, replace

from tennisbotcv.calibration.imaging.isp import ISPConfig
from tennisbotcv.calibration.imaging.psf import PSFConfig
from tennisbotcv.calibration.targets.phase_render import PhaseCondition


@dataclass(frozen=True)
class ObservedImagingConfig:
    name: str
    psf: PSFConfig
    isp: ISPConfig
    notes: str
    screen_refraction_px: float = 0.0


def make_observed_imaging_config(name: str, condition: PhaseCondition) -> ObservedImagingConfig:
    base_isp = isp_from_phase_condition(condition)
    if name == "simple":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=base_isp,
            notes="Matched observation model: circular defocus plus simple sensor/ISP chain.",
        )
    if name == "elliptic_defocus":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(
                defocus_radius_px=condition.defocus_radius_px,
                defocus_ellipticity=0.62,
                defocus_angle_deg=28.0,
                gaussian_sigma_px=condition.gaussian_sigma_px,
            ),
            isp=base_isp,
            notes="Observation has astigmatic/elliptic defocus while prediction remains circular.",
        )
    if name == "motion_plus_defocus":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(
                defocus_radius_px=condition.defocus_radius_px,
                gaussian_sigma_px=condition.gaussian_sigma_px,
                motion_blur_px=5.0,
                motion_angle_deg=22.0,
            ),
            isp=base_isp,
            notes="Observation includes motion smear that is absent from the prediction PSF.",
        )
    if name == "isp_sharpen_denoise":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=replace(
                base_isp,
                denoise_sigma_px=0.7,
                sharpen_amount=0.7,
                sharpen_sigma_px=1.1,
                row_noise_e=0.8,
                prnu_sigma=0.006,
            ),
            notes="Observation includes denoise, unsharp masking, row noise, and PRNU.",
        )
    if name == "low_light_noisy":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=replace(
                base_isp,
                full_well_e=2500.0,
                read_noise_e=max(condition.read_noise_e, 4.5),
                row_noise_e=1.0,
                dsnu_e=0.8,
            ),
            notes="Observation uses low full-well with stronger read/row/fixed-pattern noise.",
        )
    if name == "gamma_blacklevel_mismatch":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=replace(base_isp, gamma=1.8, black_level=condition.black_level + 0.02),
            notes="Observation gamma and black level differ from the photometric prediction model.",
        )
    if name == "screen_refraction_weak":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=base_isp,
            notes=(
                "Observation includes a weak cover-glass/screen refraction surrogate: "
                "a subpixel non-homographic warp that the prediction model does not explain."
            ),
            screen_refraction_px=0.08,
        )
    if name == "screen_refraction_strong":
        return ObservedImagingConfig(
            name=name,
            psf=PSFConfig(defocus_radius_px=condition.defocus_radius_px, gaussian_sigma_px=condition.gaussian_sigma_px),
            isp=base_isp,
            notes=(
                "Observation includes a strong cover-glass/screen refraction surrogate: "
                "a subpixel non-homographic warp that the prediction model does not explain."
            ),
            screen_refraction_px=0.24,
        )
    raise ValueError(f"Unknown observed imaging scenario: {name}")


def isp_from_phase_condition(condition: PhaseCondition) -> ISPConfig:
    return ISPConfig(
        read_noise_e=condition.read_noise_e,
        full_well_e=condition.full_well_e,
        shot_noise=condition.shot_noise,
        bit_depth=condition.bit_depth,
        gamma=condition.gamma,
        exposure=condition.exposure,
        black_level=condition.black_level,
    )
