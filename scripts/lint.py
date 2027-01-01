"""Lint Docker Compose YAML files for consistent string quoting.

Usage (from the repo root): python scripts/lint.py [stack ...]
Requires: python-yaml

Checks:
    String values must use double quotes.
    Single-quoted and unquoted strings are reported.

Exit code is 1 if any problems are found.
"""

import argparse
import sys
from pathlib import Path

import output
import yaml

ROOT = Path(__file__).resolve().parent.parent
STACKS_DIR = ROOT / "stacks"

COMPOSE_NAMES = (
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
)


def find_compose(directory):
    """Find the first recognised Compose file in a directory."""
    for name in COMPOSE_NAMES:
        path = directory / name
        if path.is_file():
            return path
    return None


def is_yaml_string(value):
    """Return whether a plain YAML scalar would resolve as a string."""
    tag = yaml.resolver.Resolver.resolve(
        yaml.resolver.Resolver,
        yaml.ScalarNode,
        value,
        (True, False),
    )
    return tag == "tag:yaml.org,2002:str"


def should_be_quoted(value, context):
    """Determine whether a Compose string should use double quotes."""
    if context in ("command", "test", "mac_address"):
        return True

    return (
        context in ("environment", "volumes", "ports")
        or "$" in value
        or value.startswith(("tcp://", "udp://"))
        or not is_yaml_string(value)
    )


def check_node(node, errors, context=None):
    """Recursively check Compose values for consistent quoting."""
    if isinstance(node, yaml.ScalarNode):
        if node.tag != "tag:yaml.org,2002:str":
            return

        expected_quotes = should_be_quoted(node.value, context)

        if node.style == "'":
            reason = "Use double quotes instead of single quotes"
        elif node.style == '"' and not expected_quotes:
            reason = "Unnecessary quotes; use an unquoted value"
        elif node.style is None and expected_quotes:
            reason = "String value should be quoted"
        else:
            return

        line = node.start_mark.line + 1
        column = node.start_mark.column + 1
        errors.append((line, column, node.value, reason))

    elif isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            child_context = context

            if isinstance(key, yaml.ScalarNode):
                if key.value in ("environment", "volumes", "ports", "command", "test"):
                    child_context = key.value
                elif key.value == "mac_address":
                    child_context = "mac_address"

            check_node(value, errors, child_context)

    elif isinstance(node, yaml.SequenceNode):
        for item in node.value:
            check_node(item, errors, context)


def check_file(path):
    """Return a list of quoting violations in one Compose file."""
    try:
        node = yaml.compose(path.read_text())
    except (yaml.YAMLError, OSError) as error:
        return None, str(error)

    errors = []
    if node is not None:
        check_node(node, errors)

        # Remove duplicate diagnostics caused by YAML aliases.
    unique_errors = {}
    for error in errors:
        line, column, _, _ = error
        unique_errors[(line, column)] = error

    return list(unique_errors.values()), None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("stacks", nargs="*", help="only these stacks (default: all)")
    args = parser.parse_args(argv)

    if not STACKS_DIR.is_dir():
        sys.exit(f"not a directory: {STACKS_DIR}")

    stacks = sorted(path for path in STACKS_DIR.iterdir() if path.is_dir())

    if args.stacks:
        wanted = set(args.stacks)
        missing = wanted - {path.name for path in stacks}
        if missing:
            sys.exit(f"unknown stack(s): {', '.join(sorted(missing))}")
        stacks = [path for path in stacks if path.name in wanted]

    total = 0

    for directory in stacks:
        compose = find_compose(directory)
        if compose is None:
            continue

        output.header(directory.name)
        errors, parse_error = check_file(compose)

        if parse_error:
            output.error(f"could not parse {compose.name}: {parse_error}")
            total += 1
            continue

        for line, column, value, reason in errors:
            output.error(f"{directory.name}/{compose.name}:{line}:{column}")
            output.item(value)
            output.item(reason)
            total += 1

        if not errors:
            output.ok()

    output.summary(total)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
