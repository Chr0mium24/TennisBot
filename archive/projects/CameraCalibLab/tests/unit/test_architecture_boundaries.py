from __future__ import annotations

import ast
import tomllib
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src" / "camera_calib_lab"
APP_ROOT = SRC_ROOT / "app"
COMMANDS_ROOT = SRC_ROOT / "commands"
METHODS_ROOT = SRC_ROOT / "methods"
SOLVERS_ROOT = SRC_ROOT / "solvers"


def _source_files() -> list[Path]:
    return sorted(SRC_ROOT.rglob("*.py"))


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


def test_methods_are_declarative_target_detector_solver_compositions() -> None:
    from camera_calib_lab.registries.detectors import detector_registry
    from camera_calib_lab.registries.loader import load_builtin_plugins
    from camera_calib_lab.registries.methods import method_registry
    from camera_calib_lab.registries.solvers import solver_registry
    from camera_calib_lab.registries.targets import target_registry

    load_builtin_plugins()

    for method in method_registry.values():
        target = target_registry.get(method.target_id)
        detector = detector_registry.get(method.detector_id)
        solver = solver_registry.get(method.solver_id)

        assert target.target_type in detector.target_types, (
            f"{method.id} pairs target {target.id} ({target.target_type}) with "
            f"incompatible detector {detector.id} ({detector.target_types})"
        )
        assert solver.topology == method.topology, (
            f"{method.id} has topology {method.topology} but uses solver "
            f"{solver.id} with topology {solver.topology}"
        )


def test_method_plugins_stay_declarative_and_do_not_import_pipeline_steps() -> None:
    allowed_modules = {
        "__future__",
        "camera_calib_lab.methods.base",
        "camera_calib_lab.registries.methods",
    }
    disallowed_prefixes = (
        "camera_calib_lab.capture",
        "camera_calib_lab.detection",
        "camera_calib_lab.diagnostics",
        "camera_calib_lab.experiments",
        "camera_calib_lab.io",
        "camera_calib_lab.pipelines",
        "camera_calib_lab.reports",
        "camera_calib_lab.simulation",
        "camera_calib_lab.solvers",
        "camera_calib_lab.targets",
    )

    for root in (METHODS_ROOT / "mono", METHODS_ROOT / "stereo"):
        for path in sorted(root.glob("*.py")):
            if path.name == "__init__.py":
                continue
            for module in _imports(path):
                assert module in allowed_modules, (
                    f"{path.relative_to(REPO_ROOT)} imports {module}; method plugins should "
                    "declare target/detector/solver ids rather than execute pipeline steps"
                )
                assert not module.startswith(disallowed_prefixes), (
                    f"{path.relative_to(REPO_ROOT)} bypasses method composition with {module}"
                )


def test_solver_implementations_do_not_depend_on_image_capture_or_detection_layers() -> None:
    disallowed_prefixes = (
        "camera_calib_lab.app",
        "camera_calib_lab.capture",
        "camera_calib_lab.detection",
        "camera_calib_lab.experiments",
        "camera_calib_lab.io.image_io",
        "camera_calib_lab.methods",
        "camera_calib_lab.pipelines",
        "camera_calib_lab.reports",
        "camera_calib_lab.simulation",
        "camera_calib_lab.targets",
    )

    for root in (SOLVERS_ROOT / "mono", SOLVERS_ROOT / "stereo"):
        for path in sorted(root.glob("*.py")):
            if path.name == "__init__.py":
                continue
            for module in _imports(path):
                assert not module.startswith(disallowed_prefixes), (
                    f"{path.relative_to(REPO_ROOT)} imports {module}; solvers should consume "
                    "ObservationSet contracts instead of image/capture/detection layers"
                )


def test_gui_layer_stays_a_capture_and_review_surface() -> None:
    expected_app_modules = {
        "__init__.py",
        "display_windows.py",
        "keyboard.py",
        "overlay.py",
        "passive_capture_app.py",
        "phase_capture_app.py",
        "review_app.py",
    }
    assert {path.name for path in APP_ROOT.glob("*.py")} == expected_app_modules

    disallowed_prefixes = (
        "camera_calib_lab.comparison",
        "camera_calib_lab.diagnostics",
        "camera_calib_lab.experiments",
        "camera_calib_lab.methods",
        "camera_calib_lab.packaging",
        "camera_calib_lab.pipelines",
        "camera_calib_lab.solvers",
    )
    disallowed_modules = {"fastapi", "flask", "starlette"}

    for path in sorted(APP_ROOT.glob("*.py")):
        for module in _imports(path):
            assert module not in disallowed_modules, (
                f"{path.relative_to(REPO_ROOT)} imports {module}; the local GUI should not "
                "depend on a browser/server capture route"
            )
            assert not module.startswith(disallowed_prefixes), (
                f"{path.relative_to(REPO_ROOT)} imports {module}; GUI modules should write "
                "capture/review artifacts and leave calibration to CLI or experiment pipelines"
            )


def test_runtime_source_does_not_import_legacy_reference_code() -> None:
    disallowed_prefixes = (
        "legacy",
        "project_context",
        "tennisbotcv",
        "board_frontend_public",
        "board_frontend_src",
        "board_static",
    )

    for path in _source_files():
        for module in _imports(path):
            assert not module.startswith(disallowed_prefixes), (
                f"{path.relative_to(REPO_ROOT)} imports {module}; legacy code should remain "
                "algorithm reference material, not a runtime dependency"
            )


def test_python_package_discovery_is_limited_to_new_src_tree() -> None:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert pyproject["project"]["name"] == "camera-calib-lab"
    assert pyproject["tool"]["setuptools"]["package-dir"] == {"": "src"}
    assert pyproject["tool"]["setuptools"]["packages"]["find"]["where"] == ["src"]
    assert pyproject["tool"]["pytest"]["ini_options"]["pythonpath"] == ["src"]
