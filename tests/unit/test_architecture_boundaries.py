from __future__ import annotations

import ast
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src" / "camera_calib_lab"
COMMANDS_ROOT = SRC_ROOT / "commands"
METHODS_ROOT = SRC_ROOT / "methods"
SOLVERS_ROOT = SRC_ROOT / "solvers"


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            modules.append(node.module or "")
    return modules


def _function_calls(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                names.append(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                names.append(node.func.attr)
    return names


def test_root_cli_stays_a_thin_command_registry_adapter() -> None:
    cli_path = SRC_ROOT / "cli.py"

    assert set(_imports(cli_path)) <= {
        "__future__",
        "argparse",
        "typing",
        "camera_calib_lab.commands",
    }
    assert "configure_commands" in _function_calls(cli_path)
    assert "add_parser" not in _function_calls(cli_path)


def test_command_modules_only_import_command_infrastructure_or_pipelines() -> None:
    allowed_modules = {"__future__", "argparse", "collections.abc", "json", "pathlib", "typing"}
    disallowed_prefixes = (
        "camera_calib_lab.app",
        "camera_calib_lab.capture",
        "camera_calib_lab.contracts",
        "camera_calib_lab.detection",
        "camera_calib_lab.diagnostics",
        "camera_calib_lab.experiments",
        "camera_calib_lab.io",
        "camera_calib_lab.methods",
        "camera_calib_lab.packaging",
        "camera_calib_lab.registries",
        "camera_calib_lab.reports",
        "camera_calib_lab.simulation",
        "camera_calib_lab.solvers",
        "camera_calib_lab.targets",
    )

    for path in sorted(COMMANDS_ROOT.glob("*.py")):
        if path.name == "__init__.py":
            continue
        for module in _imports(path):
            assert module in allowed_modules or module.startswith("camera_calib_lab.pipelines."), (
                f"{path.relative_to(REPO_ROOT)} imports {module}; command modules should stay thin "
                "and route domain work through pipeline modules"
            )
            assert not module.startswith(disallowed_prefixes), (
                f"{path.relative_to(REPO_ROOT)} bypasses the pipeline layer with {module}"
            )


def test_all_command_modules_are_registered_by_the_command_package() -> None:
    command_modules = {
        path.stem
        for path in COMMANDS_ROOT.glob("*.py")
        if path.name != "__init__.py"
    }
    command_init = COMMANDS_ROOT / "__init__.py"
    imported_command_modules = {
        module.rsplit(".", 1)[-1]
        for module in _imports(command_init)
        if module.startswith("camera_calib_lab.commands.")
    }

    assert command_modules == imported_command_modules

    calls = set(_function_calls(command_init))
    expected_configurators = {f"configure_{module}" for module in command_modules}
    assert expected_configurators <= calls


def test_mono_and_stereo_plugins_live_under_topology_directories() -> None:
    topology_roots = (
        METHODS_ROOT / "mono",
        METHODS_ROOT / "stereo",
        SOLVERS_ROOT / "mono",
        SOLVERS_ROOT / "stereo",
    )
    for root in topology_roots:
        assert root.is_dir(), f"missing topology directory: {root.relative_to(REPO_ROOT)}"

    misplaced_method_files = {
        path.name
        for path in METHODS_ROOT.glob("*.py")
        if path.name not in {"__init__.py", "base.py", "phase_gates.py"}
    }
    misplaced_solver_files = {
        path.name
        for path in SOLVERS_ROOT.glob("*.py")
        if path.name not in {"__init__.py", "base.py"}
    }

    assert misplaced_method_files == set()
    assert misplaced_solver_files == set()


def test_registered_method_and_solver_topologies_match_their_ids() -> None:
    from camera_calib_lab.registries.loader import load_builtin_plugins
    from camera_calib_lab.registries.methods import method_registry
    from camera_calib_lab.registries.solvers import solver_registry

    load_builtin_plugins()

    solvers = list(solver_registry.values())
    methods = list(method_registry.values())
    assert solvers
    assert methods

    for solver in solvers:
        assert solver.topology in {"mono", "stereo"}
        assert solver.id.startswith(f"{solver.topology}.")

    for method in methods:
        assert method.topology in {"mono", "stereo"}
        assert f".{method.topology}." in method.id
        assert method.solver_id.startswith(f"{method.topology}.")
