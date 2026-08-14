from __future__ import annotations

from pathlib import Path


def load_simple_yaml(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines()
    root: dict = {}
    stack: list[tuple[int, dict | list, str | None]] = [(-1, root, None)]

    for raw_line in lines:
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = len(line) - len(line.lstrip(" "))
        while stack and indent <= stack[-1][0]:
            stack.pop()

        if stripped.startswith("- "):
            value_str = stripped[2:].strip()
            parsed = _parse_scalar(value_str)
            if len(stack) >= 2 and stack[-1][2] is not None and isinstance(stack[-2][1], dict):
                key = stack[-1][2]
                parent_dict = stack[-2][1]
                if not isinstance(parent_dict.get(key), list):
                    parent_dict[key] = []
                parent_dict[key].append(parsed)
            elif isinstance(stack[-1][1], list):
                stack[-1][1].append(parsed)
            continue

        if ":" not in stripped:
            raise ValueError(f"Invalid line in config: {raw_line}")

        key, raw_value = stripped.split(":", 1)
        key = key.strip()
        raw_value = raw_value.strip()
        parent_obj = stack[-1][1]

        if not raw_value:
            child: dict = {}
            if isinstance(parent_obj, dict):
                parent_obj[key] = child
                stack.append((indent, child, key))
            else:
                parent_obj.append(child)
                stack.append((indent, child, None))
            continue

        parsed_val = _parse_scalar(raw_value)
        if isinstance(parent_obj, list):
            parent_obj.append(parsed_val)
        elif isinstance(parent_obj, dict):
            parent_obj[key] = parsed_val

    return root


def _parse_scalar(raw_value: str):
    lowered = raw_value.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False

    if raw_value.startswith(("'", '"')) and raw_value.endswith(("'", '"')):
        return raw_value[1:-1]

    try:
        return int(raw_value)
    except ValueError:
        pass

    try:
        return float(raw_value)
    except ValueError:
        return raw_value
