"""
Build each stack's .env, then check it. Replaces build-env.sh + check-env.py.

Layout (relative to the repo root, i.e. the parent of scripts/):
    .env.global                  shared vars, copied into every stack's .env
    stacks/<name>/.env.stack     per-stack source vars
    stacks/<name>/.env           GENERATED = .env.global + .env.stack
    stacks/<name>/docker-compose.yml

Build: for every stack with a .env.stack, regenerate .env (atomically, and
only rewritten if the content changed).

Check:
  UNDEFINED: used in the compose file but not in the generated .env
             (skipped for vars with a default, e.g. ${X:-foo}, unless -v,
             and for EXTERNAL_VARS injected elsewhere, e.g. Portainer)
  UNUSED:    in the generated .env but never referenced by the compose file
             (skipped for anything defined in .env.global)
  Line numbers for UNUSED point at the source line in .env.stack.

Usage:
    scripts/env.py [stack ...] [-v] [--no-build] [--no-check]

Exit code is 1 if any problems are found.
"""

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

import output

ROOT = Path(__file__).resolve().parent.parent
STACKS_DIR = ROOT / "stacks"
GLOBAL_ENV = ROOT / ".env.global"

COMPOSE_NAMES = (
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
)
ENV_NAME = ".env"
STACK_ENV_NAME = ".env.stack"

# External vars: injected outside the .env files (Portainer), so they are
# never reported as UNDEFINED. Explicit names, so a typo in a secret's
# name still gets caught.
EXTERNAL_VARS = {
    "AUTHENTIK_SECRET_KEY",
    "BAZARR_API_KEY",
    "CLOUDFLARE_TUNNEL_TOKEN",
    "GRAFANA_AUTH_SECRET",
    "JELLYSTAT_SECRET",
    "PERSONAL_DB_NAME",
    "PERSONAL_DB_PASSWORD",
    "PERSONAL_DB_USER",
    "PIHOLE_PASSWORD",
    "QBITTORRENT_API_KEY",
    "RADARR_API_KEY",
    "SONARR_API_KEY",
    "TAILSCALE_AUTHKEY",
    "WATCHTOWER_DISCORD_WEBHOOK",
    "WATCHTOWER_METRICS_TOKEN",
    "ZEROBYTE_SECRET",
}

HEADER = [
    "# --------------------------------------",
    "#          AUTO-GENERATED FILE",
    "# Source: .env.global + .env.stack",
    "# Run scripts/env.py to regenerate",
    "# --------------------------------------",
]

NAME = r"[A-Za-z_][A-Za-z0-9_]*"
BRACED = re.compile(r"\$\{(" + NAME + r")(?:(:?[-?+=])([^}]*))?\}")
ANY_REF = re.compile(r"\$\{(" + NAME + r")|\$(" + NAME + r")")
ENV_LINE = re.compile(r"^\s*(?:export\s+)?(" + NAME + r")\s*=(.*)$")
SKIP_LINE = re.compile(r"^\s*(#|$)")

# ---------------------------------------------------------------- parsing


def strip_comment(line):
    if line.lstrip().startswith("#"):
        return ""
    return re.sub(r"\s#.*$", "", line)


def scan_refs(line):
    """Yield (name, optional) for each variable reference in one line."""
    line = line.replace("$$", "")  # escaped dollar, not a variable
    braced = {m.start(): m for m in BRACED.finditer(line)}
    for m in ANY_REF.finditer(line):
        name = m.group(1) or m.group(2)
        b = braced.get(m.start())
        op = b.group(2) if b else None
        # ":?" / "?" means required; any other operator provides a fallback
        optional = bool(op) and op not in (":?", "?")
        yield name, optional


def scan_compose(path):
    refs = {}  # name -> list of (lineno, optional)
    has_env_file = False
    for i, raw in enumerate(path.read_text().splitlines(), 1):
        line = strip_comment(raw)
        if not line.strip():
            continue
        if re.match(r"\s*-?\s*env_file\s*:", line):
            has_env_file = True
        for name, optional in scan_refs(line):
            refs.setdefault(name, []).append((i, optional))
    return refs, has_env_file


def parse_env(path):
    """Return ({name: lineno}, set of names referenced inside values)."""
    declared, inner_refs = {}, set()
    if not path.is_file():
        return declared, inner_refs
    for i, raw in enumerate(path.read_text().splitlines(), 1):
        m = ENV_LINE.match(raw)
        if not m:
            continue
        name, value = m.group(1), m.group(2)
        declared[name] = i
        if not value.strip().startswith("'"):  # single quotes: no interpolation
            for ref, _ in scan_refs(strip_comment(value)):
                inner_refs.add(ref)
    return declared, inner_refs


def find_compose(d):
    for n in COMPOSE_NAMES:
        if (d / n).is_file():
            return d / n
    return None


def body_lines(path):
    """Non-comment, non-blank lines of a file (empty result is fine)."""
    return [l for l in path.read_text().splitlines() if not SKIP_LINE.match(l)]


# ------------------------------------------------------------------ build


def build_stack(d, global_lines):
    """Regenerate d/.env. Returns 'updated', 'unchanged' or None (no source)."""
    source = d / STACK_ENV_NAME
    if not source.is_file():
        return None

    target = d / ENV_NAME
    content = "\n".join(HEADER + [""] + global_lines + [""] + body_lines(source)) + "\n"

    if target.is_file() and target.read_text() == content:
        return "unchanged"

    # write to a temp file first so a failure never leaves a half-written .env
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".env.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(content)
        os.chmod(tmp, 0o644)
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return "updated"


# ------------------------------------------------------------------ check


def check_stack(d, verbose, global_keys, stack_declared):
    """Return (undefined, unused, optional_only, has_env_file, compose) or None."""
    compose = find_compose(d)
    if compose is None:
        return None

    refs, has_env_file = scan_compose(compose)
    declared, inner = parse_env(d / ENV_NAME)
    defined = set(declared)

    undefined, optional_only = [], []
    for name, uses in sorted(refs.items()):
        if name in defined or name in EXTERNAL_VARS:
            continue
        required = [ln for ln, opt in uses if not opt]
        if required:
            undefined.append((name, required[0]))
        else:
            optional_only.append((name, uses[0][0]))

    used = set(refs) | inner
    unused = []
    for name, ln in declared.items():
        if name in used or name in global_keys:
            continue
        if name in stack_declared:
            origin = f"{STACK_ENV_NAME}:{stack_declared[name]}"
        else:
            origin = f"{ENV_NAME}:{ln}"
        unused.append((name, origin))
    unused.sort()

    return undefined, unused, optional_only, has_env_file, compose


# ------------------------------------------------------------------- main


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("stacks", nargs="*", help="only these stacks (default: all)")
    ap.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="also list vars that rely on a default value",
    )
    ap.add_argument(
        "--no-build", action="store_true", help="skip regenerating .env files"
    )
    ap.add_argument(
        "--no-check", action="store_true", help="skip the unused/undefined check"
    )
    args = ap.parse_args(argv)

    if not STACKS_DIR.is_dir():
        sys.exit(f"not a directory: {STACKS_DIR}")
    if not args.no_build and not GLOBAL_ENV.is_file():
        sys.exit(f"missing {GLOBAL_ENV}")

    global_declared, _ = parse_env(GLOBAL_ENV)
    global_keys = set(global_declared)
    global_lines = body_lines(GLOBAL_ENV) if GLOBAL_ENV.is_file() else []

    stacks = sorted(p for p in STACKS_DIR.iterdir() if p.is_dir())
    if args.stacks:
        wanted = set(args.stacks)
        missing = wanted - {p.name for p in stacks}
        if missing:
            sys.exit(f"unknown stack(s): {', '.join(sorted(missing))}")
        stacks = [p for p in stacks if p.name in wanted]

    total = 0
    for d in stacks:
        if find_compose(d) is None and not (d / STACK_ENV_NAME).is_file():
            continue

        output.header(d.name)

        stack_declared, _ = parse_env(d / STACK_ENV_NAME)

        if not args.no_build:
            status = build_stack(d, global_lines)
            if status is None:
                output.warn(f"no {STACK_ENV_NAME}, {ENV_NAME} left as is")
            else:
                code = output.CYAN if status == "updated" else output.DIM
                output.line(f"{ENV_NAME} {status}", code)
            dupes = sorted(set(stack_declared) & global_keys)
            if dupes:
                output.warn(
                    f"note: {STACK_ENV_NAME} redefines global var(s): {', '.join(dupes)}"
                )

        if not args.no_check:
            result = check_stack(d, args.verbose, global_keys, stack_declared)
            if result is None:
                output.warn("no compose file, nothing to check")
            else:
                undefined, unused, optional_only, has_env_file, compose = result
                total += len(undefined) + len(unused)

                if not (d / ENV_NAME).is_file():
                    output.warn(f"(no {ENV_NAME} found)")
                if has_env_file:
                    output.warn(
                        "note: compose uses env_file, so 'unused' results may be false positives"
                    )
                if undefined:
                    output.error(
                        f"UNDEFINED (used in {compose.name}, missing from {ENV_NAME}):"
                    )
                    for name, ln in undefined:
                        output.item(f"{name:<32} {compose.name}:{ln}")
                if unused:
                    output.warn(
                        "UNUSED (never referenced by compose, remove from its source):"
                    )
                    for name, origin in unused:
                        output.item(f"{name:<32} {origin}")
                if args.verbose and optional_only:
                    output.info("using a default (not declared, not a problem):")
                    for name, ln in optional_only:
                        output.item(f"{name:<32} {compose.name}:{ln}")
                if not (undefined or unused):
                    output.ok()

    if not args.no_check:
        output.summary(total)
        return 1 if total else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
