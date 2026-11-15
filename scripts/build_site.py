#!/usr/bin/env python3
"""Build a self-contained Pages bundle with local documentation and evidence."""

from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import tarfile
import zipfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from build_desktop import package_desktop
from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "site"
MAX_ARCHIVE_MEMBER_BYTES = 32 * 1024 * 1024
PRESENTATIONS = ("release-checkpoint.html",)
PUBLIC_DOCS = {
    "docs/GETTING_STARTED.md",
    "docs/PRODUCT.md",
    "docs/INTEGRATIONS.md",
    "docs/ROADMAP.md",
    "docs/ARCHITECTURE.md",
    "docs/BLOG.md",
    "CHANGELOG.md",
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


def is_site_markdown(path: Path) -> bool:
    return path.relative_to(ROOT).as_posix() in PUBLIC_DOCS


def markdown_sources() -> list[Path]:
    return sorted(ROOT / name for name in PUBLIC_DOCS if (ROOT / name).is_file())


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
    if dest.as_posix() == "README.md":
        dest = PurePosixPath("docs/GETTING_STARTED.md")
    if dest.suffix == ".md" and dest.as_posix() not in PUBLIC_DOCS:
        return "https://github.com/kaushik-3009/prod-pager/blob/main/" + dest.as_posix()
    if dest.parts and dest.parts[0] in {"evidence", "runbooks"}:
        return "https://github.com/kaushik-3009/prod-pager/blob/main/" + dest.as_posix()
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
        ("Get started", "docs/GETTING_STARTED.html"),
        ("Coding-agent handoff", "docs/INTEGRATIONS.html"),
        ("Architecture", "docs/ARCHITECTURE.html"),
        ("Product roadmap", "docs/ROADMAP.html"),
    ]
    primary_nav = "".join(f'<a href="{safe_root}/{target}">{label}</a>' for label, target in links)
    records = [("Release notes", "CHANGELOG.html")]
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
    <a href="{safe_home}" class="doc-brand">
      <svg width="28" height="28" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 1v22M1 12h22M4.2 4.2l15.6 15.6M19.8 4.2L4.2 19.8"
      fill="none" stroke="#69983d" stroke-width="2.5"/></svg> pager.</a>
    <span class="doc-section-label">Documentation</span>
    <nav class="doc-nav" aria-label="Main navigation">
      <a href="{safe_root}/workspace.html">Open workspace</a>
      <a href="{safe_root}/downloads/Pager-Workspace.html" download>Download</a>
    </nav>
  </header>
  <div class="doc-layout">
    <aside class="doc-sidebar" aria-label="Documentation navigation">
      <p class="doc-nav-label">Get started</p>
      <nav>{primary_nav}</nav>
      <details class="doc-records"><summary>Resources</summary><nav>{record_nav}</nav></details>
      <a class="doc-workspace-link" href="{safe_root}/workspace.html">Try the incident workspace</a>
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
    def replace(match: re.Match[str]) -> str:
        value = html.unescape(match[1])
        if not value.startswith("../"):
            return match[0]
        source = value[3:]
        path, _, fragment = source.partition("#")
        if path == "README.md":
            target = "./docs/GETTING_STARTED.html"
            fragment = ""
        elif path in PUBLIC_DOCS:
            target = "./" + html_target(path)
        elif path.endswith(".md") or path.startswith("evidence/"):
            target = "https://github.com/kaushik-3009/prod-pager/blob/main/" + source
            fragment = ""
        else:
            target = "./" + path
        return f'href="{html.escape(target + ("#" + fragment if fragment else ""), quote=True)}"'

    return re.sub(r'href="([^\"]+)"', replace, html_text)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=OUT, help="bundle output directory (default: dist/site)"
    )
    args = parser.parse_args()
    out = args.output.resolve()
    if out == ROOT or ROOT not in out.parents:
        parser.error("output must be a subdirectory of this repository")

    evidence: list[Path] = []
    markdown = markdown_sources()
    required = [
        ROOT / "site/index.html",
        ROOT / "site/workspace.html",
        ROOT / "site/styles.css",
        ROOT / "site/favicon.svg",
        ROOT / "deploy/vercel.json",
        *(ROOT / "site/assets").rglob("*.*"),
        ROOT / "site/docs.css",
        ROOT / "site/app.js",
        ROOT / "site/landing.js",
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
    shutil.copy2(ROOT / "site/landing.js", out / "landing.js")
    (out / "data").mkdir()
    shutil.copy2(ROOT / "site/data/incidents.json", out / "data/incidents.json")
    shutil.copy2(ROOT / "site/data/evaluation.json", out / "data/evaluation.json")
    shutil.copy2(ROOT / "site/data/decision.json", out / "data/decision.json")
    shutil.copy2(ROOT / "site/data/reference.json", out / "data/reference.json")
    index = source_rewrite_site((ROOT / "site/index.html").read_text(encoding="utf-8"))
    (out / "index.html").write_text(index, encoding="utf-8")
    workspace = source_rewrite_site((ROOT / "site/workspace.html").read_text())
    (out / "workspace.html").write_text(workspace, encoding="utf-8")
    if (ROOT / "site/assets").exists():
        shutil.copytree(ROOT / "site/assets", out / "assets")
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
    (out / "README.html").write_text(
        '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" '
        'content="0;url=docs/GETTING_STARTED.html"><a href="docs/GETTING_STARTED.html">Get started</a>',
        encoding="utf-8",
    )
    packages = package_desktop(out)
    for package in packages:
        print(f"desktop package: {package['file']} ({package['bytes']:,} bytes)")
    (out / "START-HERE.txt").write_text(
        "PAGER 0.2.0\n\nOpen downloads/Pager-Workspace.html to use Pager.\n"
        "Or choose the desktop package for your operating system in downloads/.\n"
        "Your incident inbox, evidence replay, decision review and exports are ready.\n",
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
