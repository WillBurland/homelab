"""Report new major image versions for services in a tree of compose files.

Usage (from the repo root): python scripts/updates.py [--verbose]
Requires: python-yaml python-requests
"""

import argparse
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import output
import requests
import yaml

ENV_FILES = (".env.global", ".env", ".env.stack")  # later files win
MONITOR_LABEL = "com.centurylinklabs.watchtower.monitor-only"
DATABASES = {"postgres", "mariadb", "mysql", "mongo", "redis", "valkey"}

# Services whose version is dictated by another service: {follower: app}.
# Their updates are only mentioned alongside an update to that app.
FOLLOWS = {
    "authentik-postgresql": "authentik-server",
    "forgejo-postgres": "forgejo",
    "immich-postgres": "immich-server",
    "immich-redis": "immich-server",
    "jellystat-postgres": "jellystat",
}

VERSION_RE = re.compile(r"^(v?)(\d+(?:\.\d+)*)([-_].+|\.x)?$")
VAR_RE = re.compile(r"\$(?:(\$)|\{(\w+)(?:(:?[-?])([^}]*))?\}|([A-Za-z_]\w*))")


def load_env(root: Path, directory: Path) -> dict:
    """Merge env files from the repo root down to the compose file's folder."""
    parts = directory.relative_to(root).parts
    folders = [root.joinpath(*parts[:i]) for i in range(len(parts) + 1)]
    env = {}
    for folder in folders:
        for name in ENV_FILES:
            file = folder / name
            if not file.is_file():
                continue
            for line in file.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    value = value.split(" #")[0].strip().strip("\"'")
                    env[key.removeprefix("export ").strip()] = value
    return env


def interpolate(text: str, env: dict) -> str:
    def replace(m):
        escaped, braced, op, default, plain = m.groups()
        if escaped:
            return "$"
        name = braced or plain
        value = env.get(name)
        if op in (":-", "-") and (value is None or (op == ":-" and not value)):
            return default
        if value is None:
            raise ValueError(f"undefined variable {name}")
        return value

    return VAR_RE.sub(replace, text)


def parse_image(image: str):
    """Split an image reference into (registry, repository, tag)."""
    image = image.split("@")[0]
    tag = "latest"
    if ":" in image.rsplit("/", 1)[-1]:
        image, tag = image.rsplit(":", 1)
    first, _, rest = image.partition("/")
    if rest and ("." in first or ":" in first or first == "localhost"):
        registry, repo = first, rest
    else:
        registry, repo = "docker.io", image
    if registry == "docker.io" and "/" not in repo:
        repo = f"library/{repo}"
    return registry, repo, tag


def parse_tag(tag: str):
    """Return (style, numbers) for a version-like tag, otherwise None."""
    m = VERSION_RE.match(tag)
    if not m:
        return None
    prefix, version, suffix = m.groups()
    numbers = tuple(int(n) for n in version.split("."))
    suffix = suffix or ""
    suffix = re.sub(r"-ls\d+$", "", suffix)  # linuxserver build number
    suffix = re.sub(r"(alpine)[\d.]+", r"\1", suffix)  # alpine3.20 -> alpine
    calver = numbers[0] >= 2000
    return (prefix, suffix, len(numbers), calver), numbers


def release_line(numbers):
    """The part that counts as 'major': 3, or (2025, 10) for dated versions."""
    return numbers[:2] if numbers[0] >= 2000 else numbers[:1]


def newer_majors(current: str, tags: list) -> dict:
    """Map each newer release line to its highest tag in the same style."""
    style, numbers = parse_tag(current)
    found = {}
    for tag in tags:
        parsed = parse_tag(tag)
        if not parsed or parsed[0] != style:
            continue
        line = release_line(parsed[1])
        if line <= release_line(numbers):
            continue
        if line not in found or parsed[1] > found[line][0]:
            found[line] = (parsed[1], tag)

    # For 13.0 or 2.1.7, a bare 14 or 3 also counts if nothing fuller exists.
    prefix, suffix, parts, calver = style
    if parts > 1 and not calver:
        for tag in tags:
            parsed = parse_tag(tag)
            if not parsed or parsed[0] != (prefix, suffix, 1, False):
                continue
            line = parsed[1]
            if line > release_line(numbers) and line not in found:
                found[line] = (line, tag)
    return {line: tag for line, (_, tag) in sorted(found.items())}


def log(message: str):
    print(message, file=sys.stderr, flush=True)


MANIFEST_TYPES = ", ".join(
    f"application/vnd.{kind}+json"
    for kind in (
        "oci.image.index.v1",
        "oci.image.manifest.v1",
        "docker.distribution.manifest.list.v2",
        "docker.distribution.manifest.v2",
    )
)


class Registry:
    """Minimal anonymous client for one repository (registry v2 API)."""

    def __init__(self, registry: str, repo: str):
        host = "registry-1.docker.io" if registry == "docker.io" else registry
        self.base = f"https://{host}/v2/{repo}/"
        self.repo = repo
        self.session = requests.Session()

    def request(self, method: str, url: str, **kwargs):
        response = self.session.request(method, url, timeout=20, **kwargs)
        if response.status_code != 401:
            return response
        challenge = response.headers.get("WWW-Authenticate", "")
        params = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
        realm = params.pop("realm", None)
        if not realm:
            return response
        params.setdefault("scope", f"repository:{self.repo}:pull")
        auth = self.session.get(realm, params=params, timeout=20)
        auth.raise_for_status()
        body = auth.json()
        token = body.get("token") or body.get("access_token")
        self.session.headers["Authorization"] = f"Bearer {token}"
        return self.session.request(method, url, timeout=20, **kwargs)

    def tag_exists(self, tag: str) -> bool:
        response = self.request(
            "HEAD", f"{self.base}manifests/{tag}", headers={"Accept": MANIFEST_TYPES}
        )
        if response.status_code == 404:
            return False
        response.raise_for_status()
        return True

    def tags(self) -> list:
        url, tags, pages = f"{self.base}tags/list?n=1000", [], 0
        while url:
            response = self.request("GET", url)
            response.raise_for_status()
            tags += response.json().get("tags") or []
            pages += 1
            if pages % 10 == 0:
                log(f"  ... {self.repo}: {len(tags)} tags so far")
            next_url = response.links.get("next", {}).get("url")
            url = requests.compat.urljoin(url, next_url) if next_url else None
        return tags


def find_newer(registry: str, repo: str, tag: str) -> list:
    """Return the newer major tags for one image."""
    client = Registry(registry, repo)
    (prefix, suffix, parts, calver), numbers = parse_tag(tag)
    major = numbers[0]
    # A simple tag such as v4, 16-alpine or 1.x: guess the next names directly.
    if parts == 1 and not calver and tag == f"{prefix}{major}{suffix}":
        found, misses = [], 0
        while misses < 3:  # allow for skipped majors
            major += 1
            candidate = f"{prefix}{major}{suffix}"
            if client.tag_exists(candidate):
                found.append(candidate)
                misses = 0
            else:
                misses += 1
        return found
    return list(newer_majors(tag, client.tags()).values())


def is_monitor_only(service: dict) -> bool:
    labels = service.get("labels") or {}
    if isinstance(labels, list):
        labels = dict(str(l).partition("=")[::2] for l in labels)
    return str(labels.get(MONITOR_LABEL, "")).lower() == "true"


def find_services(root: Path):
    """Yield (file, name, service, env) for every service with an image."""
    for file in sorted(root.rglob("*.y*ml")):
        if file.suffix not in (".yml", ".yaml") or ".git" in file.parts:
            continue
        try:
            data = yaml.safe_load(file.read_text())
        except yaml.YAMLError as e:
            log(f"warning: could not parse {file}: {e}")
            continue
        if not isinstance(data, dict) or not isinstance(data.get("services"), dict):
            continue
        env = load_env(root, file.parent)
        for name, service in data["services"].items():
            if isinstance(service, dict) and service.get("image"):
                yield file.relative_to(root), name, service, env


def fetch_all(keys: set) -> dict:
    """Look up every (registry, repo, tag) in parallel, reporting progress."""
    fetched = {}
    start = time.monotonic()
    log(f"Checking {len(keys)} images...")
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(find_newer, *key): key for key in keys}
        for done, future in enumerate(as_completed(futures), 1):
            registry, repo, tag = key = futures[future]
            try:
                fetched[key] = future.result()
                outcome = "ok"
            except (ValueError, requests.RequestException) as e:
                fetched[key] = e
                outcome = "failed"
            elapsed = time.monotonic() - start
            log(
                f"[{done}/{len(keys)}] {registry}/{repo}:{tag} {outcome} ({elapsed:.0f}s)"
            )
    return fetched


def check(root: Path):
    services, errors, skipped = [], [], []
    for file, name, service, env in find_services(root):
        entry = {"name": name, "file": file, "monitor": is_monitor_only(service)}
        try:
            image = interpolate(str(service["image"]), env)
        except ValueError as e:
            errors.append({**entry, "error": e})
            continue
        registry, repo, tag = parse_image(image)
        if not parse_tag(tag):
            skipped.append({**entry, "image": image})
            continue
        entry.update(key=(registry, repo, tag), tag=tag, repo=repo)
        services.append(entry)

    fetched = fetch_all({s["key"] for s in services})
    checked = []
    for service in services:
        newer = fetched[service["key"]]
        if isinstance(newer, Exception):
            errors.append({**service, "error": newer})
        else:
            checked.append({**service, "newer": newer})
    return checked, skipped, errors


def describe(service: dict, verbose: bool):
    """Return the table cells for one service with an update."""
    newer = service["newer"]
    versions = ", ".join(newer) if verbose else newer[-1]
    notes = []
    if service["repo"].rsplit("/", 1)[-1] in DATABASES:
        notes.append("database")
    if verbose and service["monitor"]:
        notes.append("monitor-only")
    stack = str(service["file"]) if verbose else service["file"].parent.name
    return [service["name"], f"{service['tag']} -> {versions}", stack, ", ".join(notes)]


def print_table(heading: str, services: list, followers: dict, verbose: bool):
    if not services:
        return
    rows = [describe(s, verbose) for s in services]
    widths = [max(len(row[i]) for row in rows) for i in range(4)]
    output.header(f"{heading} ({len(rows)})")
    for service, row in zip(services, rows):
        cells = "   ".join(cell.ljust(width) for cell, width in zip(row, widths))
        output.line(cells.rstrip())
        for f in followers.get(service["name"], []):
            latest = f", latest is {f['newer'][-1]}" if f["newer"] else ""
            output.item(
                output.color(
                    f"check requirements for {f['name']} (on {f['tag']}{latest})",
                    output.YELLOW,
                )
            )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-v", "--verbose", action="store_true")
    verbose = parser.parse_args(argv).verbose
    checked, skipped, errors = check(Path(__file__).resolve().parent.parent)

    names = {s["name"] for s in checked}
    followers, updates, current = {}, [], []
    for s in checked:
        app = FOLLOWS.get(s["name"])
        if app in names:  # if the app can't be checked, report it normally
            followers.setdefault(app, []).append(s)
        elif s["newer"]:
            updates.append(s)
        else:
            current.append(s)

    dated = [s for s in updates if parse_tag(s["tag"])[1][0] >= 2000]
    major = [s for s in updates if s not in dated]
    print_table("Major updates", major, followers, verbose)
    print_table("Newer releases", dated, followers, verbose)
    if not updates:
        print()
        output.ok("No new versions.")
    if errors:
        output.header(f"Could not check ({len(errors)})")
        for s in errors:
            output.error(f"{s['name']} ({s['file']}): {s['error']}")

    followed = [s for group in followers.values() for s in group]
    if not verbose:
        print(
            f"\n{len(current)} up to date, {len(followed)} following their app, "
            f"{len(skipped)} skipped (--verbose to list)"
        )
        return 0
    lists = {
        "Up to date": [f"{s['name']}: {s['tag']}" for s in current],
        "Following their app": [
            f"{s['name']}: {s['tag']} (follows {FOLLOWS[s['name']]})" for s in followed
        ],
        "Skipped": [f"{s['name']}: {s['image']}" for s in skipped],
    }
    for heading, lines in lists.items():
        if lines:
            output.header(f"{heading} ({len(lines)})")
            for text in lines:
                output.line(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
