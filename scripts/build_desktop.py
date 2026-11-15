#!/usr/bin/env python3
"""Package the self-contained Pager workspace and desktop launchers."""

from __future__ import annotations

import base64
import gzip
import hashlib
import html
import io
import json
import os
import plistlib
import re
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.2.0"
PUBLIC_URL = "https://prod-pager.vercel.app/"
TARGETS = (
    ("windows", "amd64", "Pager-Windows-x64.zip"),
    ("darwin", "arm64", "Pager-macOS-AppleSilicon.zip"),
    ("darwin", "amd64", "Pager-macOS-Intel.zip"),
    ("linux", "amd64", "Pager-Linux-x64.tar.gz"),
)


def portable_workspace(site: Path) -> bytes:
    page = (site / "workspace.html").read_text()
    css = (site / "styles.css").read_text()
    script = (site / "app.js").read_text()
    data = {
        "incidents": json.loads((site / "data/incidents.json").read_text()),
        "decision": json.loads((site / "data/decision.json").read_text()),
    }
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
    script = script.replace("</script", "<\\/script")
    page, styles = re.subn(
        r'<link\b[^>]*href=["\'](?:\./)?styles\.css["\'][^>]*>',
        lambda _: f"<style>{css}</style>",
        page,
    )
    page, scripts = re.subn(
        r'<script\b[^>]*src=["\'](?:\./)?app\.js["\'][^>]*>\s*</script>',
        lambda _: "<!--PAGER_INLINE_APP-->",
        page,
    )
    if (styles, scripts) != (1, 1):
        raise ValueError("workspace must include one stylesheet and one application script")
    icon = base64.b64encode((site / "favicon.svg").read_bytes()).decode()
    page = re.sub(
        r'(<link\b[^>]*href=["\'])(?:\./)?favicon\.svg(["\'])',
        lambda match: f"{match[1]}data:image/svg+xml;base64,{icon}{match[2]}",
        page,
    )

    def link(match: re.Match[str]) -> str:
        value = html.unescape(match[1])
        if value.startswith(("#", "https://", "http://", "mailto:", "data:")):
            return match[0]
        path = value.removeprefix("./").removeprefix("../")
        if path == "workspace.html":
            return 'href="#app"'
        return f'href="{html.escape(PUBLIC_URL + path, quote=True)}"'

    page = re.sub(r'href="([^"]+)"', link, page)
    if "<!--PAGER_INLINE_APP-->" not in page or 'id="incident-list"' not in page:
        raise ValueError("portable workspace payload is incomplete")
    page = page.replace("<!--PAGER_INLINE_APP-->", "")
    page = page.replace("</body>", f"<script>window.PAGER_BUNDLE={payload};\n{script}</script></body>", 1)
    return page.encode()


def write_zip(path: Path, files: dict[str, tuple[bytes, int]]) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, (data, mode) in sorted(files.items()):
            entry = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (0o100000 | mode) << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def package_desktop(site: Path) -> list[dict[str, str | int]]:
    downloads = site / "downloads"
    downloads.mkdir(exist_ok=True)
    payload = portable_workspace(site)
    portable = downloads / "Pager-Workspace.html"
    portable.write_bytes(payload)
    go = os.environ.get("GO") or shutil.which("go")
    if not go:
        raise RuntimeError("the Go compiler is required to build desktop downloads")
    tool_version = subprocess.run([go, "version"], check=True, capture_output=True, text=True).stdout
    if not tool_version.startswith("go version go"):
        raise RuntimeError("GO must point to the Go compiler")
    asset = ROOT / "desktop/assets/Workspace.html"
    original = asset.read_bytes()
    build_root = ROOT / "dist/desktop"
    build_root.mkdir(parents=True, exist_ok=True)
    try:
        asset.write_bytes(payload)
        for goos, arch, name in TARGETS:
            executable = build_root / f"Pager-{goos}-{arch}{'.exe' if goos == 'windows' else ''}"
            env = {
                **os.environ,
                "GOOS": goos,
                "GOARCH": arch,
                "CGO_ENABLED": "0",
                "GOMAXPROCS": "4",
                "GOCACHE": os.environ.get("GOCACHE", str(ROOT / "dist/go-cache")),
            }
            flags = "-s -w" + (" -H=windowsgui" if goos == "windows" else "")
            subprocess.run(
                [
                    go,
                    "build",
                    "-p=4",
                    "-trimpath",
                    "-buildvcs=false",
                    "-ldflags",
                    flags,
                    "-o",
                    str(executable),
                    ".",
                ],
                cwd=ROOT / "desktop",
                env=env,
                check=True,
            )
            binary = executable.read_bytes()
            if goos == "darwin":
                info = plistlib.dumps(
                    {
                        "CFBundleName": "Pager",
                        "CFBundleDisplayName": "Pager",
                        "CFBundleIdentifier": "app.pager.workspace",
                        "CFBundleExecutable": "Pager",
                        "CFBundlePackageType": "APPL",
                        "CFBundleShortVersionString": VERSION,
                        "CFBundleVersion": VERSION,
                        "LSMinimumSystemVersion": "12.0",
                        "NSHighResolutionCapable": True,
                    }
                )
                write_zip(
                    downloads / name,
                    {
                        "Pager.app/Contents/Info.plist": (info, 0o644),
                        "Pager.app/Contents/MacOS/Pager": (binary, 0o755),
                        "LICENSE": ((ROOT / "LICENSE").read_bytes(), 0o644),
                        "GO-LICENSE.txt": ((ROOT / "desktop/GO-LICENSE.txt").read_bytes(), 0o644),
                    },
                )
            elif goos == "windows":
                write_zip(
                    downloads / name,
                    {
                        "Pager.exe": (binary, 0o755),
                        "LICENSE": ((ROOT / "LICENSE").read_bytes(), 0o644),
                        "GO-LICENSE.txt": ((ROOT / "desktop/GO-LICENSE.txt").read_bytes(), 0o644),
                    },
                )
            else:
                with (
                    (downloads / name).open("wb") as target,
                    gzip.GzipFile(
                        fileobj=target,
                        mode="wb",
                        filename="",
                        mtime=0,
                    ) as compressed,
                    tarfile.open(fileobj=compressed, mode="w") as archive,
                ):
                    for filename, data, mode in (
                        ("Pager", binary, 0o755),
                        ("LICENSE", (ROOT / "LICENSE").read_bytes(), 0o644),
                        ("GO-LICENSE.txt", (ROOT / "desktop/GO-LICENSE.txt").read_bytes(), 0o644),
                    ):
                        entry = tarfile.TarInfo(filename)
                        entry.size, entry.mode, entry.mtime = len(data), mode, 0
                        archive.addfile(entry, io.BytesIO(data))
    finally:
        asset.write_bytes(original)
    names = ["Pager-Workspace.html", *(target[2] for target in TARGETS)]
    packages = [
        {
            "file": name,
            "bytes": (downloads / name).stat().st_size,
            "sha256": hashlib.sha256((downloads / name).read_bytes()).hexdigest(),
        }
        for name in names
    ]
    (downloads / "releases.json").write_text(json.dumps({"version": VERSION, "packages": packages}, indent=2))
    (downloads / "SHA256SUMS.txt").write_text("".join(f"{p['sha256']}  {p['file']}\n" for p in packages))
    return packages
