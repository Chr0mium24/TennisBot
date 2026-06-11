from __future__ import annotations

import argparse
import json

from camera_calib_lab.pipelines.plugin_pipeline import builtin_plugin_registry_manifest


COMMAND_GROUP = "plugins"


def configure_plugins(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    plugins = subparsers.add_parser("plugins", help="Inspect built-in plugin registries.")
    plugin_subparsers = plugins.add_subparsers(dest="plugin_command", required=True)
    list_plugins = plugin_subparsers.add_parser("list", help="List registered built-in plugins.")
    list_plugins.set_defaults(handler=plugins_list)


def plugins_list(_args: argparse.Namespace) -> int:
    payload = builtin_plugin_registry_manifest()
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0
