#!/usr/bin/env python3
"""Create a secret-checked shareable campaign archive without altering the source."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import tarfile
from pathlib import Path

from build_site import MAX_ARCHIVE_MEMBER_BYTES, has_secret

KEY_URL = re.compile(rb"(/(?:workspaces/[^/\s?#\"']+/keys|settings/keys)/)([A-Za-z0-9_-]{16,})")
REQUIRED = ("campaign.json", "manifest.json", "scorecard.json", "budget.sqlite")


def no_symlinks(path: Path) -> bool:
    absolute = path.absolute()
    return not any(part.is_symlink() for part in (absolute, *absolute.parents))


def archive(run_root: Path, out: Path, extras: dict[str, Path]) -> int:
    if not no_symlinks(run_root) or not run_root.is_dir():
        raise ValueError("campaign root must be a directory and not a symlink")
    root = run_root.resolve()
    if out.resolve().is_relative_to(root):
        raise ValueError("output must be outside the campaign directory")
    if out.exists() or out.is_symlink():
        raise ValueError("output already exists")
    for name in REQUIRED:
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"missing required regular file: {name}")
    if set(extras) - {"controller.log", "compose.yaml", "analysis.json"}:
        raise ValueError("unsupported controller archive member")
    files: list[tuple[Path, str]] = []
    for directory, dirs, names in os.walk(root, followlinks=False):
        base = Path(directory)
        for name in (*dirs, *names):
            if (base / name).is_symlink():
                raise ValueError("campaign inputs must not contain symlinks")
        for name in names:
            path = base / name
            if not path.is_file():
                raise ValueError("campaign inputs must be regular files")
            if path == root / "budget.sqlite" or path.suffix.lower() in (".json", ".jsonl", ".log"):
                files.append((path, "campaign/" + path.relative_to(root).as_posix()))
    for name, path in extras.items():
        if not no_symlinks(path) or not path.is_file():
            raise ValueError(f"{name} must be a regular file, not a symlink")
        files.append((path, "controller/" + name))
    manifest = []
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
            for path, name in sorted(files, key=lambda item: item[1]):
                if path.stat().st_size > MAX_ARCHIVE_MEMBER_BYTES:
                    raise ValueError(f"archive member exceeds size limit: {name}")
                data = path.read_bytes()
                if len(data) > MAX_ARCHIVE_MEMBER_BYTES:
                    raise ValueError(f"archive member exceeds size limit: {name}")
                if has_secret(data):
                    raise ValueError(f"secret detected in archive member: {name}")
                if path == root / "budget.sqlite":
                    if KEY_URL.search(data):
                        raise ValueError(
                            "budget database contains a key-management URL; cannot safely redact"
                        )
                    clean, count = data, 0
                else:
                    clean, count = KEY_URL.subn(rb"\1[REDACTED]", data)
                if has_secret(clean):
                    raise ValueError(f"secret detected in archive member: {name}")
                item = tarfile.TarInfo(name)
                item.size = len(clean)
                item.mode = 0o644
                tar.addfile(item, io.BytesIO(clean))
                manifest.append(
                    {
                        "path": name,
                        "original_sha256": hashlib.sha256(data).hexdigest(),
                        "archived_sha256": hashlib.sha256(clean).hexdigest(),
                        "redactions": count,
                    }
                )
            index = json.dumps({"members": manifest}, indent=2).encode()
            if len(index) > MAX_ARCHIVE_MEMBER_BYTES or has_secret(index):
                raise ValueError("archive manifest exceeds size limit or contains a secret")
            item = tarfile.TarInfo("archive-manifest.json")
            item.size = len(index)
            item.mode = 0o644
            tar.addfile(item, io.BytesIO(index))
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    out.chmod(0o644)
    return len(manifest)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_root", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--compose", type=Path)
    parser.add_argument("--analysis", type=Path)
    args = parser.parse_args()
    extras = {
        name: value
        for name, value in {
            "controller.log": args.log,
            "compose.yaml": args.compose,
            "analysis.json": args.analysis,
        }.items()
        if value is not None
    }
    print(f"Archived {archive(args.run_root, args.out, extras)} files to {args.out}")


if __name__ == "__main__":
    main()
