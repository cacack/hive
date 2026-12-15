#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Fetch a repository's dependencies as source to read, never to run.

The Inspector and the Judge review code that calls libraries; without the
libraries' source they can only guess at their APIs. Their think jobs hold
the Claude credential, so nothing here builds, installs or executes package
code: it downloads wheels listed in a uv.lock, verifies each against the
lockfile's sha256, and unzips them for reading. Source distributions are
skipped (building one runs its code). Only PyPI's file host is allowed.

The lockfile must come from the default branch, never a pull request's
head. Stdlib only.
"""

import argparse
import hashlib
import io
import json
import pathlib
import shutil
import sys
import tomllib
import urllib.request
import zipfile

ALLOWED_PREFIX = "https://files.pythonhosted.org/"
MAX_TOTAL_BYTES = 200_000_000
# A package may unpack to at most this many times its lockfile size.
UNPACK_RATIO = 20
CHUNK = 1 << 16


def pick_wheel(wheels):
    """A wheel that reads the same everywhere: pure Python first, then a
    CPython x86_64 Linux build. None if neither exists."""
    def name(w):
        return w["url"].rsplit("/", 1)[-1]
    for w in wheels:
        if name(w).endswith("-none-any.whl"):
            return w
    for w in wheels:
        n = name(w)
        if "manylinux" in n and "x86_64" in n and ("cp313" in n or "abi3" in n):
            return w
    return None


def plan(lock_text):
    """(package, version, wheel) to fetch, and (package, reason) skipped."""
    lock = tomllib.loads(lock_text)
    fetch, skipped = [], []
    for pkg in lock.get("package", []):
        name, version = pkg["name"], pkg.get("version", "")
        wheels = pkg.get("wheels", [])
        if not wheels:
            skipped.append((name, "no wheels (the project itself, or sdist only)"))
            continue
        wheel = pick_wheel(wheels)
        if wheel is None:
            skipped.append((name, "no pure-Python or x86_64 Linux wheel"))
            continue
        if not wheel["url"].startswith(ALLOWED_PREFIX):
            skipped.append((name, "wheel is not on PyPI's file host"))
            continue
        if not wheel.get("hash", "").startswith("sha256:"):
            skipped.append((name, "wheel has no sha256 in the lockfile"))
            continue
        fetch.append((name, version, wheel))
    return fetch, skipped


class Mismatch(Exception):
    pass


class TooLarge(Mismatch):
    """A download passed its limit. `read` is how many bytes were read."""

    def __init__(self, message, read):
        super().__init__(message)
        self.read = read


def verify(data, wheel):
    digest = hashlib.sha256(data).hexdigest()
    if f"sha256:{digest}" != wheel["hash"]:
        raise Mismatch("sha256 does not match the lockfile")
    if "size" in wheel and len(data) != wheel["size"]:
        raise Mismatch("size does not match the lockfile")


def safe_extract(data, dest, limit, root):
    """Unzip, refusing absolute paths, parent-directory escapes and more than
    `limit` unpacked bytes, and a `dest` that is not directly under `root`. Every member is checked before anything is
    written, and a failure removes `dest`, so a rejected package leaves
    nothing behind."""
    dest = pathlib.Path(dest).resolve()
    if dest.parent != pathlib.Path(root).resolve():
        raise Mismatch("package folder is outside the output folder")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            members = zf.infolist()
            declared = 0
            for member in members:
                target = (dest / member.filename).resolve()
                if not str(target).startswith(str(dest) + "/") and target != dest:
                    raise Mismatch(f"unsafe path in wheel: {member.filename}")
                declared += member.file_size
            if declared > limit:
                raise Mismatch(f"unpacked size passes the limit of {limit} bytes")
            written = 0
            for member in members:
                target = (dest / member.filename).resolve()
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, open(target, "wb") as dst:
                    # zipfile reads only the header's size; count anyway.
                    while chunk := src.read(CHUNK):
                        written += len(chunk)
                        if written > limit:
                            raise Mismatch(
                                f"unpacked size passes the limit of {limit} bytes")
                        dst.write(chunk)
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise


def download(url, limit):
    """Read at most `limit` bytes; refuse a longer response without reading
    the rest of it."""
    req = urllib.request.Request(url, headers={"User-Agent": "hive-deps"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read(limit + 1)
    if len(data) > limit:
        raise TooLarge(f"download passes the limit of {limit} bytes", len(data))
    return data


def fetch_all(lock_text, out, fetch=download):
    """Fetch, verify and unpack every planned wheel. Returns a manifest."""
    todo, skipped = plan(lock_text)
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    done, failed, total = [], [], 0
    for name, version, wheel in todo:
        try:
            remaining = MAX_TOTAL_BYTES - total
            if remaining <= 0:
                failed.append((name, "total size limit reached"))
                break
            if wheel.get("size", 0) > remaining:
                failed.append((name, "total size limit reached"))
                continue
            limit = min(remaining, wheel.get("size", remaining))
            data = fetch(wheel["url"], limit)
            if len(data) > limit:
                raise TooLarge(f"download passes the limit of {limit} bytes",
                               len(data))
            total += len(data)
            verify(data, wheel)
            unpack_limit = min(UNPACK_RATIO * wheel.get("size", len(data)),
                               MAX_TOTAL_BYTES - total)
            safe_extract(data, out / f"{name}-{version}", unpack_limit, out)
            done.append(f"{name}-{version}")
        except (Mismatch, OSError, zipfile.BadZipFile) as err:
            if isinstance(err, TooLarge):
                total += err.read  # bytes that crossed the network count
            failed.append((name, str(err)))
    return {"unpacked": done, "skipped": [f"{n}: {r}" for n, r in skipped],
            "failed": [f"{n}: {r}" for n, r in failed]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lock", required=True, help="path to a uv.lock")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    manifest = fetch_all(pathlib.Path(args.lock).read_text(), args.out)
    (pathlib.Path(args.out) / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2))
    print(f"unpacked {len(manifest['unpacked'])}, skipped "
          f"{len(manifest['skipped'])}, failed {len(manifest['failed'])}")
    for line in manifest["failed"]:
        print(f"failed: {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
