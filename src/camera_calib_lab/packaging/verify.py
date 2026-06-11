from __future__ import annotations


def package_has_required_files(files: set[str], required: set[str]) -> bool:
    return required.issubset(files)
