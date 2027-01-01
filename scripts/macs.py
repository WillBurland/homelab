"""Validate the mac_address scheme in every docker-compose.yml."""

import argparse
import sys
from collections import defaultdict
from pathlib import Path

import output
import yaml

STACK_PREFIXES = {
    "applications": 0x06,
    "authentication": 0x0A,
    "development": 0x0E,
    "logging": 0x12,
    "media": 0x16,
    "networking": 0x1A,
    "system": 0x1E,
}


def format_mac(aa, bb, cc, dd):
    return f"{aa:02X}:{bb:02X}:{cc:02X}:{dd:02X}:00:00"


def check_compose(path):
    errors = []
    addresses = {}
    services = {}

    output.header(path.parent.name)

    try:
        with path.open() as f:
            compose = yaml.safe_load(f)
    except (OSError, yaml.YAMLError) as e:
        output.error(f"Failed to parse YAML: {e}")
        return 1

    if not isinstance(compose, dict):
        return 0

    stack = path.parent.name.lower()
    expected_aa = STACK_PREFIXES.get(stack)

    if expected_aa is None:
        errors.append(f"Unknown stack directory: {stack}")

    for name, service in compose.get("services", {}).items():
        if not isinstance(service, dict):
            continue

        mac = service.get("mac_address")

        if not mac:
            errors.append(f"Missing MAC address: {name}")
            continue

        mac = str(mac).upper()

        if mac in addresses:
            errors.append(
                f"Duplicate MAC: {name}\n"
                f"    Actual:   {mac}\n"
                f"    Conflicts: {addresses[mac]}"
            )
        else:
            addresses[mac] = name

        parts = mac.split(":")

        if len(parts) != 6 or any(
            len(p) != 2 or not all(c in "0123456789ABCDEF" for c in p) for p in parts
        ):
            errors.append(
                f"Invalid MAC format: {name}\n"
                f"    Actual:   {mac}\n"
                f"    Expected: AA:BB:CC:DD:00:00"
            )
            continue

        aa, bb, cc, dd, ee, ff = (int(p, 16) for p in parts)

        if expected_aa is not None and aa != expected_aa:
            errors.append(
                f"Incorrect stack prefix: {name}\n"
                f"    Actual:   {mac}\n"
                f"    Expected: {format_mac(expected_aa, bb, cc, dd)}"
            )

        if aa % 4 != 2:
            errors.append(
                f"Invalid first octet: {name}\n"
                f"    Actual:   {mac}\n"
                f"    Expected: First octet must be 2 mod 4"
            )

        if ee != 0 or ff != 0:
            errors.append(
                f"Invalid trailing octets: {name}\n"
                f"    Actual:   {mac}\n"
                f"    Expected: {format_mac(aa, bb, cc, dd)}"
            )

        services[name] = (aa, bb, cc, dd, mac)

    # Check service IDs.
    service_ids = sorted({v[1] for v in services.values()})
    expected_ids = list(range(1, len(service_ids) + 1))

    if service_ids != expected_ids:
        for actual, expected in zip(service_ids, expected_ids):
            if actual != expected:
                for name, (aa, bb, cc, dd, mac) in services.items():
                    if bb == actual:
                        errors.append(
                            f"Incorrect service ID: {name}\n"
                            f"    Actual:   {mac}\n"
                            f"    Expected: "
                            f"{format_mac(aa, expected, cc, dd)}"
                        )
                break

    # Group components by service ID.
    components = defaultdict(set)
    exporters = defaultdict(set)

    for name, (aa, bb, cc, dd, mac) in services.items():
        components[bb].add(cc)
        exporters[(bb, cc)].add(dd)

    # Check component IDs.
    for bb, values in components.items():
        found = sorted(values)
        expected = list(range(1, len(found) + 1))

        if found != expected:
            for name, (aa, service, cc, dd, mac) in services.items():
                if service != bb:
                    continue

                expected_cc = expected[found.index(cc)] if cc in found else cc

                if cc != expected_cc:
                    errors.append(
                        f"Incorrect component ID: {name}\n"
                        f"    Actual:   {mac}\n"
                        f"    Expected: "
                        f"{format_mac(aa, bb, expected_cc, dd)}"
                    )

    # Check exporter IDs.
    for (bb, cc), values in exporters.items():
        found = sorted(values)
        expected = list(range(len(found)))

        if found != expected:
            for name, (aa, service, component, dd, mac) in services.items():
                if service != bb or component != cc:
                    continue

                expected_dd = expected[found.index(dd)]

                if dd != expected_dd:
                    errors.append(
                        f"Incorrect exporter ID: {name}\n"
                        f"    Actual:   {mac}\n"
                        f"    Expected: "
                        f"{format_mac(aa, bb, cc, expected_dd)}"
                    )

    for error in errors:
        first, *details = error.split("\n")
        output.error(first)
        for detail in details:
            output.item(detail.strip())
    if not errors:
        output.ok(f"ok ({len(services)} MAC addresses)")

    return len(errors)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "root",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="folder to search (default: repo root)",
    )
    root = ap.parse_args(argv).root

    files = sorted(p for p in root.rglob("docker-compose.yml") if p.is_file())

    if not files:
        output.error("No Compose files found.")
        return 1

    total = sum(check_compose(path) for path in files)
    output.summary(total)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
