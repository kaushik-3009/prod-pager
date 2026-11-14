#!/usr/bin/env python3
"""Build a self-contained Pages bundle with local documentation and evidence."""

from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import subprocess
import tarfile
import zipfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "site"
MAX_ARCHIVE_MEMBER_BYTES = 32 * 1024 * 1024
PRESENTATIONS = ("presentation.html", "release-checkpoint.html")
EVIDENCE_NAMES = {
    "vercel-deployment-20261114.json",
    "m5-rollback-20261114.tar.gz",
    "m6-finalization-20261114.tar.gz",
    "mimo20-reference-20261114.tar.gz",
    "decision-study-20261114.tar.gz",
    "decision-compat-20261114.tar.gz",
    "m4-funding-stop-20261111.tar.gz",
    "static-image-security-20261111.tar.gz",
    "m4-aborted-p6-20261111.tar.gz",
    "m4-pilots-20261111.tar.gz",
    "m4-pilots-20261111.summary.json",
    "release-checks-20261111.tar.gz",
    "m1-docker-stats-under-load.txt",
    "m1-k6-20rps-3m.json",
    "m2-detect-n4-35bbfe4.manifest.json",
    "m2-detect-n4-35bbfe4.results.jsonl",
    "m2-detect-n4-35bbfe4.summary.md",
    "m3-cloud-20261110.summary.json",
    "m3-cloud-20261110.tar.gz",
    "m3-cloud-checks.log",
    "m3-cloud-grafana.png",
    "m3-fdlimit-n4-93aaac0.results.jsonl",
    "m3-fdlimit-n4-93aaac0.summary.md",
    "m3-heavy-n4-ebe9017.pgconns.log",
    "m3-heavy-n4-ebe9017.results.jsonl",
    "m3-heavy-n4-ebe9017.summary.md",
    "m3-regress-26x1-e3fc5a0.manifest.json",
    "m3-regress-26x1-e3fc5a0.results.jsonl",
    "m3-regress-26x1-e3fc5a0.summary.md",
}
SECRET_PATTERNS = [
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"),
    re.compile(rb"sk-or-v1-[0-9a-fA-F]{32,}"),
    re.compile(rb"\bsk-[A-Za-z0-9_-]{24,}"),
    re.compile(rb"\bBearer\s+[A-Za-z0-9._~+/=-]{24,}", re.I),
    re.compile(
        rb"(?i)(?:OPENROUTER|ANTHROPIC|API)[_-]?KEY\s*[:=]\s*[\"']?(?!your_|replace_|<|\$|\{)[A-Za-z0-9_-]{20,}"
    ),
]


def tracked_paths() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, stdout=subprocess.PIPE).stdout
    return [ROOT / item.decode() for item in out.split(b"\0") if item]


def is_site_markdown(path: Path) -> bool:
    rel = path.relative_to(ROOT).as_posix()
    return (
        rel == "README.md"
        or rel in {"CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md"}
        or rel.startswith(("docs/", "runbooks/", "evidence/"))
    ) and path.suffix.lower() == ".md"


def markdown_sources() -> list[Path]:
    paths = [ROOT / "README.md"]
    paths.extend(ROOT.glob("CHANGELOG.md"))
    paths.extend(ROOT.glob("CONTRIBUTING.md"))
    paths.extend(ROOT.glob("SECURITY.md"))
    for folder in (ROOT / "docs", ROOT / "runbooks", ROOT / "evidence"):
        if folder.exists():
            paths.extend(folder.rglob("*.md"))
    return sorted({p for p in paths if p.is_file() and is_site_markdown(p)})


def html_target(rel: str) -> str:
    p = PurePosixPath(rel)
    return str(p.with_suffix(".html"))


def check_secrets(paths: list[Path]) -> tuple[bool, int]:
    """Scan bundle inputs and archive members; never print matched content."""
    scanned = 0
    for path in paths:
        if path.suffix.lower() == ".png":
            continue
        if path.name.endswith(".tar.gz"):
            try:
                with tarfile.open(path, "r:gz") as archive:
                    for member in archive.getmembers():
                        if not member.isfile():
                            continue
                        if member.size > MAX_ARCHIVE_MEMBER_BYTES:
                            return False, scanned
                        stream = archive.extractfile(member)
                        if stream and has_secret(stream.read()):
                            return False, scanned + 1
                        scanned += 1
            except (OSError, tarfile.TarError):
                return False, scanned
        else:
            try:
                data = path.read_bytes()
            except OSError:
                return False, scanned
            if has_secret(data):
                return False, scanned + 1
            scanned += 1
    return True, scanned


def has_secret(data: bytes) -> bool:
    values = (os.environ.get(name, "") for name in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY"))
    return any(pattern.search(data) for pattern in SECRET_PATTERNS) or any(
        len(value) >= 16 and value.encode() in data for value in values
    )


def github_slug(text: str) -> str:
    value = re.sub(r"<[^>]*>", "", text).lower()
    value = re.sub(r"[^\w\- ]", "", value, flags=re.UNICODE)
    return re.sub(r"\s+", "-", value.strip())


def rewrite_target(target: str, source_rel: str) -> str:
    target = target.strip().replace("\\", "/")
    parsed = urlsplit(target)
    if parsed.scheme:
        return target if parsed.scheme.lower() in {"http", "https", "mailto", "tel"} else "#"
    if parsed.netloc or target.startswith(("#", "//")):
        return target
    if not parsed.path:
        return target
    base = PurePosixPath(source_rel).parent
    resolved = PurePosixPath(base, unquote(parsed.path))
    parts: list[str] = []
    for part in resolved.parts:
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        parts.append(part)
    dest = PurePosixPath(*parts)
    original = ROOT / str(dest)
    if original.is_dir():
        dest = dest / "index.html"
    elif dest.suffix.lower() == ".md":
        dest = dest.with_suffix(".html")
    new_path = dest.as_posix()
    rel_from_page = Path(source_rel).parent
    try:
        relative = Path(*Path(new_path).parts)
        # Paths in rendered output preserve the repository-root tree.
        new_path = os.path.relpath(relative.as_posix(), rel_from_page.as_posix() or ".")
    except ValueError:
        pass
    if parsed.path.startswith("/"):
        new_path = "/" + dest.as_posix()
    return new_path + (("#" + parsed.fragment) if parsed.fragment else "")


def make_markdown_renderer() -> MarkdownIt:
    renderer = MarkdownIt("commonmark", {"html": False}).enable("table")
    default_link_open = renderer.renderer.rules.get("link_open")
    default_image = renderer.renderer.rules.get("image")
    default_heading_open = renderer.renderer.rules.get("heading_open")

    def link_open(tokens, idx, options, env):
        token = tokens[idx]
        href = token.attrGet("href")
        if href is not None:
            token.attrSet("href", rewrite_target(href, env["source_rel"]))
        if default_link_open:
            return default_link_open(tokens, idx, options, env)
        return renderer.renderer.renderToken(tokens, idx, options, env)

    def image(tokens, idx, options, env):
        token = tokens[idx]
        src = token.attrGet("src")
        if src is not None:
            token.attrSet("src", rewrite_target(src, env["source_rel"]))
        if default_image:
            return default_image(tokens, idx, options, env)
        return renderer.renderer.renderToken(tokens, idx, options, env)

    def heading_open(tokens, idx, options, env):
        token = tokens[idx]
        title = tokens[idx + 1].content if idx + 1 < len(tokens) else ""
        slug = github_slug(re.sub(r"[`*_]", "", title))
        counts = env.setdefault("heading_counts", {})
        count = counts.get(slug, 0)
        counts[slug] = count + 1
        token.attrSet("id", slug if count == 0 else f"{slug}-{count}")
        alias = re.match(r"^(E\d+)\.\s+", title)
        prefix = f'<span id="{alias.group(1).lower()}"></span>' if alias else ""
        if default_heading_open:
            return prefix + default_heading_open(tokens, idx, options, env)
        return prefix + renderer.renderer.renderToken(tokens, idx, options, env)

    renderer.renderer.rules["link_open"] = link_open
    renderer.renderer.rules["image"] = image
    renderer.renderer.rules["heading_open"] = heading_open
    return renderer


MARKDOWN = make_markdown_renderer()


def render_markdown(text: str, source_rel: str) -> str:
    return MARKDOWN.render(text, {"source_rel": source_rel, "heading_counts": {}})


def wrap_document(title: str, content: str, css_href: str, home_href: str, license_href: str) -> str:
    safe_title = html.escape(title)
    safe_css = html.escape(css_href, quote=True)
    safe_icon = html.escape(css_href.replace("docs.css", "favicon.svg"), quote=True)
    safe_home = html.escape(home_href, quote=True)
    safe_license = html.escape(license_href, quote=True)
    root = home_href.rpartition("/")[0] or "."
    safe_root = html.escape(root, quote=True)
    links = [
        ("Product overview", "docs/PRODUCT.html"),
        ("Install and run", "README.html"),
        ("Coding-agent handoff", "docs/INTEGRATIONS.html"),
        ("Deploy the website", "docs/RELEASE.html"),
        ("Product roadmap", "docs/ROADMAP.html"),
    ]
    primary_nav = "".join(f'<a href="{safe_root}/{target}">{label}</a>' for label, target in links)
    records = [
        ("Architecture", "docs/DESIGN.html"),
        ("Release status", "docs/RELEASE_STATUS.html"),
        ("Evidence ledger", "docs/EVIDENCE.html"),
        ("Reference evaluation", "docs/MIMO20_REPORT.html"),
        ("Finalization pilot", "docs/FINALIZATION_REPORT.html"),
    ]
    record_nav = "".join(f'<a href="{safe_root}/{target}">{label}</a>' for label, target in records)
    title_block = (
        '<div class="doc-context"><p class="doc-kicker">Pager documentation</p></div>'
        if content.lstrip().startswith("<h1")
        else (
            '<header class="doc-titlebar"><p class="doc-kicker">Pager documentation</p>'
            f"<h1>{safe_title}</h1></header>"
        )
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#f7f8f2">
  <title>{safe_title} · Pager Docs</title>
  <link rel="icon" type="image/svg+xml" href="{safe_icon}">
  <link rel="stylesheet" href="{safe_css}">
</head>
<body class="document-page">
  <a class="skip-link" href="#document">Skip to document</a>
  <header class="doc-top">
    <a href="{safe_home}" class="doc-brand"><span aria-hidden="true">P</span> pager.</a>
    <span class="doc-section-label">Documentation</span>
    <nav class="doc-nav" aria-label="Main navigation">
      <a href="{safe_home}#workspace">Open workspace</a>
      <a href="{safe_root}/pager-workbench.zip" download>Download</a>
    </nav>
  </header>
  <div class="doc-layout">
    <aside class="doc-sidebar" aria-label="Documentation navigation">
      <p class="doc-nav-label">Get started</p>
      <nav>{primary_nav}</nav>
      <details class="doc-records"><summary>Technical records</summary><nav>{record_nav}</nav></details>
      <a class="doc-workspace-link" href="{safe_home}#workspace">Try the incident workspace</a>
    </aside>
    <main class="doc-main" id="document">
      <details class="doc-mobile-nav">
        <summary>Browse documentation</summary><nav>{primary_nav}{record_nav}</nav>
      </details>
      {title_block}
      <article class="markdown-body">{content}</article>
    </main>
  </div>
  <footer class="doc-bottom">
    <a href="{safe_home}">Pager</a>
    <span>Evidence you can follow. Decisions you control.</span>
    <a href="{safe_license}">MIT License</a>
  </footer>
</body>
</html>"""


class Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.refs: list[str] = []
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = dict(attrs)
        if data.get("id"):
            self.ids.add(data["id"] or "")
        if tag == "a" and data.get("name"):
            self.ids.add(data["name"] or "")
        for key in ("href", "src"):
            val = data.get(key)
            if val:
                self.refs.append(val)


def link_check(root: Path) -> int:
    pages: dict[Path, Links] = {}
    for file in root.rglob("*.html"):
        parser = Links()
        parser.feed(file.read_text(encoding="utf-8"))
        pages[file] = parser
    errors: list[str] = []
    for page, parsed in pages.items():
        for ref in parsed.refs:
            url = urlsplit(html.unescape(ref))
            if url.scheme or url.netloc or ref.startswith("//"):
                continue
            path_text = unquote(url.path)
            target = page if not path_text else (page.parent / path_text).resolve()
            try:
                target.relative_to(root.resolve())
            except ValueError:
                errors.append(f"{page.relative_to(root)}: path escapes bundle ({ref})")
                continue
            if target.is_dir():
                target = target / "index.html"
            if not target.exists():
                errors.append(f"{page.relative_to(root)}: missing {ref}")
                continue
            if url.fragment and target.suffix.lower() in {".html", ".htm"}:
                anchors = pages.get(target)
                if anchors is None:
                    anchors = Links()
                    anchors.feed(target.read_text(encoding="utf-8"))
                    pages[target] = anchors
                if unquote(url.fragment) not in anchors.ids:
                    errors.append(f"{page.relative_to(root)}: missing anchor {ref}")
    if errors:
        for error in errors[:30]:
            print(f"link check: {error}")
        print(f"link check failed: {len(errors)} broken local reference(s)")
        return len(errors)
    print(f"link check: passed ({len(pages)} HTML pages, local files and fragments resolved)")
    return 0


def write_download_bundle(root: Path) -> Path:
    """Write a reproducible archive of the finished site, excluding the archive itself."""
    archive_path = root / "pager-workbench.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(p for p in root.rglob("*") if p.is_file() and p != archive_path):
            info = zipfile.ZipInfo(path.relative_to(root).as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    archive_path.chmod(0o644)
    return archive_path


def source_rewrite_site(html_text: str) -> str:
    replacements = {
        "../docs/M3_REPORT.md": "./docs/M3_REPORT.html",
        (
            "../docs/EVIDENCE.md#e11-live-openrouter-investigations-in-the-cloud-2026-11-10"
        ): "./docs/EVIDENCE.html#e11-live-openrouter-investigations-in-the-cloud-2026-11-10",
        "../docs/EVIDENCE.md": "./docs/EVIDENCE.html",
        "../docs/DESIGN.md": "./docs/DESIGN.html",
        "../docs/RELEASE.md": "./docs/RELEASE.html",
        "../docs/ADR/0015-cloud-provider-validation.md": "./docs/ADR/0015-cloud-provider-validation.html",
        "../docs/presentation.html": "./docs/presentation.html",
        "../docs/release-checkpoint.html": "./docs/release-checkpoint.html",
        "../docs/release-checkpoint.pdf": "./docs/release-checkpoint.pdf",
        "../README.md": "./README.html",
        "../LICENSE": "./LICENSE",
        "../PROVENANCE.html": "./PROVENANCE.html",
    }
    for old, new in replacements.items():
        html_text = html_text.replace(f'href="{old}"', f'href="{new}"')
    html_text = re.sub(r'href="\.\./evidence/([^\"]+)"', r'href="./evidence/\1"', html_text)
    html_text = re.sub(
        r'href="\.\./([^"#]+)\.md(#[^"]*)?"',
        lambda match: f'href="./{match[1]}.html{match[2] or ""}"',
        html_text,
    )
    return html_text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=OUT, help="bundle output directory (default: dist/site)"
    )
    args = parser.parse_args()
    out = args.output.resolve()
    if out == ROOT or ROOT not in out.parents:
        parser.error("output must be a subdirectory of this repository")

    tracked = tracked_paths()
    evidence = sorted(p for p in tracked if p.parent == ROOT / "evidence" and p.name in EVIDENCE_NAMES)
    markdown = markdown_sources()
    required = [
        ROOT / "site/index.html",
        ROOT / "site/styles.css",
        ROOT / "site/favicon.svg",
        ROOT / "deploy/vercel.json",
        ROOT / "site/docs.css",
        ROOT / "site/app.js",
        ROOT / "site/data/incidents.json",
        ROOT / "site/data/evaluation.json",
        ROOT / "site/data/decision.json",
        ROOT / "site/data/reference.json",
        ROOT / "LICENSE",
        *(ROOT / "docs" / name for name in PRESENTATIONS),
        ROOT / "docs/release-checkpoint.pdf",
    ]
    inputs = [p for p in [*required, *markdown, *evidence] if p.is_file()]
    secrets_ok, scanned = check_secrets(inputs)
    if not secrets_ok:
        print("secret scan: FAILED; a credential-like value was found; no match value is printed")
        return 2
    print(
        f"secret scan: passed ({scanned} source/evidence records checked; "
        "credential values are never printed)"
    )

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copy2(ROOT / "site/styles.css", out / "styles.css")
    shutil.copy2(ROOT / "site/favicon.svg", out / "favicon.svg")
    shutil.copy2(ROOT / "deploy/vercel.json", out / "vercel.json")
    shutil.copy2(ROOT / "site/docs.css", out / "docs.css")
    shutil.copy2(ROOT / "site/app.js", out / "app.js")
    (out / "data").mkdir()
    shutil.copy2(ROOT / "site/data/incidents.json", out / "data/incidents.json")
    shutil.copy2(ROOT / "site/data/evaluation.json", out / "data/evaluation.json")
    shutil.copy2(ROOT / "site/data/decision.json", out / "data/decision.json")
    shutil.copy2(ROOT / "site/data/reference.json", out / "data/reference.json")
    index = source_rewrite_site((ROOT / "site/index.html").read_text(encoding="utf-8"))
    (out / "index.html").write_text(index, encoding="utf-8")
    (out / "docs").mkdir(parents=True, exist_ok=True)
    for name in (*PRESENTATIONS, "release-checkpoint.pdf"):
        if name.endswith(".html"):
            presentation = (ROOT / "docs" / name).read_text(encoding="utf-8")
            presentation = presentation.replace(
                "</head>", '<link rel="icon" type="image/svg+xml" href="../favicon.svg">\n</head>'
            )
            (out / "docs" / name).write_text(presentation, encoding="utf-8")
        else:
            shutil.copy2(ROOT / "docs" / name, out / "docs" / name)
    shutil.copy2(ROOT / "LICENSE", out / "LICENSE")
    (out / "evidence").mkdir()
    for path in evidence:
        shutil.copy2(path, out / "evidence" / path.name)

    # Render actual Markdown pages with raw HTML escaped, local links rewritten and headings anchored.
    md_map = {
        path.relative_to(ROOT).as_posix(): html_target(path.relative_to(ROOT).as_posix()) for path in markdown
    }
    for path in markdown:
        rel = path.relative_to(ROOT).as_posix()
        target_rel = md_map[rel]
        target = out / target_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        content = render_markdown(path.read_text(encoding="utf-8"), rel)
        page_dir = target.parent.relative_to(out).as_posix() or "."
        css_href = os.path.relpath("docs.css", page_dir)
        home_href = os.path.relpath("index.html", page_dir)
        license_href = os.path.relpath("LICENSE", page_dir)
        title = path.stem.replace("_", " ").replace("-", " ").title()
        target.write_text(wrap_document(title, content, css_href, home_href, license_href), encoding="utf-8")
    # Presentation keeps its inline styling but evidence links become bundle-relative.
    for name in PRESENTATIONS:
        presentation = out / "docs" / name
        ptxt = re.sub(
            r'href="([^"]+)"',
            lambda match, source=f"docs/{name}": (
                f'href="{html.escape(rewrite_target(html.unescape(match[1]), source), quote=True)}"'
            ),
            presentation.read_text(encoding="utf-8"),
        )
        presentation.write_text(ptxt, encoding="utf-8")
    provenance = "\n".join(
        [
            "<h1>Bundle provenance</h1>",
            "<p>This static release bundle is generated from repository files by "
            "<code>scripts/build_site.py</code>. Incident records are a curated "
            "summary of M3 evidence entry E11 and the committed cloud archive "
            "dated 2026-11-10.</p>",
            "<p>Markdown reports are rendered with raw HTML escaped. Local links "
            "and fragments are checked during the build. Referenced evidence "
            "files are copied only after a credential-pattern scan. No live data "
            "or new model results are generated by this build.</p>",
            "<p>Repository access is private at the time this bundle was prepared. "
            "The code destination requires repository access; included reports "
            "and artifacts are usable from this bundle without it.</p>",
            '<p>Licensed under the MIT License. See <a href="./LICENSE">LICENSE</a>.</p>',
        ]
    )
    (out / "PROVENANCE.html").write_text(
        wrap_document("Bundle provenance", provenance, "./docs.css", "./index.html", "./LICENSE"),
        encoding="utf-8",
    )
    (out / "START-HERE.txt").write_text(
        "PAGER / INCIDENT WORKSPACE\n\n"
        "Extract this archive into a folder. From that folder, run:\n\n"
        "    python3 -m http.server 8088 --bind 127.0.0.1\n\n"
        "Then open http://127.0.0.1:8088 in your browser.\n"
        "The incident explorer loads local JSON, so serve the folder over HTTP\n"
        "instead of opening index.html as a file. No API key or model call is needed.\n\n"
        "Search the inbox, replay evidence, inspect citations and export reports.\n\n"
        "The bundle includes product guides, the presentation and technical records.\n"
        "For a new investigation, follow the CLI setup in README.html.\n",
        encoding="utf-8",
    )
    bundle = write_download_bundle(out)
    print(f"download bundle: wrote {bundle.relative_to(ROOT)} ({bundle.stat().st_size:,} bytes)")
    errors = link_check(out)
    if errors:
        return 3
    print(f"bundle: built {out.relative_to(ROOT)} ({sum(1 for _ in out.rglob('*') if _.is_file())} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
