"""Run the homelab repo scripts from one place.

Usage:
    scripts/homelab.py                  env + lint + macs (quick, offline)
    scripts/homelab.py all              env + lint + macs + updates
    scripts/homelab.py env [args...]    build and check .env files
    scripts/homelab.py lint [root]      lint Docker Compose files
    scripts/homelab.py macs [root]      validate MAC addresses
    scripts/homelab.py updates [-v]     look for new major image versions

Use `scripts/homelab.py <command> --help` for a command's options.
Exit code is 1 if any command that ran reports a failure.
"""

import importlib
import sys

import output

TITLES = {
    "env": "Environment files",
    "lint": "Compose lint",
    "macs": "MAC addresses",
    "updates": "Image updates",
}
GROUPS = {
    "check": ["env", "lint", "macs"],
    "all": ["env", "lint", "macs", "updates"],
}


def run(command, args):
    output.title(TITLES[command])
    # imported on demand, so `env` works without yaml/requests installed
    return importlib.import_module(command).main(args)


def main():
    args = sys.argv[1:]
    command = args.pop(0) if args else "check"

    if command in ("-h", "--help"):
        print(__doc__)
        return 0
    if command in TITLES:
        return run(command, args)
    if command not in GROUPS or args:
        print(__doc__, file=sys.stderr)
        return 2

    results = {name: run(name, []) for name in GROUPS[command]}

    output.header("summary")
    for name, code in results.items():
        show = output.error if code else output.ok
        show(f"{TITLES[name]:<20} {'failed' if code else 'ok'}")
    return 1 if any(results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
