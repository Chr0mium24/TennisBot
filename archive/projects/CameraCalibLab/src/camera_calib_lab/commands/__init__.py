from __future__ import annotations

import argparse

from camera_calib_lab.commands.calibrate import configure_calibrate
from camera_calib_lab.commands.capture import configure_capture
from camera_calib_lab.commands.compare import configure_compare
from camera_calib_lab.commands.detect import configure_detect
from camera_calib_lab.commands.experiment import configure_experiment
from camera_calib_lab.commands.hardware import configure_hardware
from camera_calib_lab.commands.inspect import configure_inspect
from camera_calib_lab.commands.package import configure_package
from camera_calib_lab.commands.plugins import configure_plugins
from camera_calib_lab.commands.simulate import configure_simulate
from camera_calib_lab.commands.target import configure_target


def configure_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    configure_plugins(subparsers)
    configure_target(subparsers)
    configure_capture(subparsers)
    configure_detect(subparsers)
    configure_calibrate(subparsers)
    configure_compare(subparsers)
    configure_simulate(subparsers)
    configure_inspect(subparsers)
    configure_hardware(subparsers)
    configure_experiment(subparsers)
    configure_package(subparsers)
