from __future__ import annotations

from camera_calib_lab.registries.base import PluginRegistry
from camera_calib_lab.solvers.base import SolverPlugin

solver_registry: PluginRegistry[SolverPlugin] = PluginRegistry("solver")


def register_solver(plugin: SolverPlugin) -> SolverPlugin:
    return solver_registry.register(plugin)
