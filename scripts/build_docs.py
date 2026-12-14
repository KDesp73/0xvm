#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Generate a single-page HTML browser for the docs/ markdown files."""

import html
import re
import sys
from pathlib import Path

DOCS_DIR = Path("docs")

ORDER = [
    "Design-Language",
    "Machine-Contract",
    "Assembly-Language",
    "Lua-Subset",
    "VM-Implementation",
    "Embedding",
    "Compiler-Design",
    "Project-Manifest",
    "Roadmap",
]

TITLES = {
    "Design-Language": "Design Language",
    "Machine-Contract": "Machine Contract",
    "Assembly-Language": "Assembly Language",
    "Lua-Subset": "Lua Subset",
    "VM-Implementation": "VM Implementation",
    "Embedding": "Embedding 0xvm",
    "Compiler-Design": "Compiler Design",
    "Project-Manifest": "Project Manifest",
    "Roadmap": "Roadmap",
}


def slugify(text: str) -> str:
    text = re.sub(r"[`*_$]", "", text)
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return text or "section"


def plain(text: str) -> str:
    text = re.sub(r"[`*_]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def inline(text: str) -> str:
    text = html.escape(text, quote=True)
    code_spans: list[str] = []

    def stash_code(match: re.Match[str]) -> str:
        code_spans.append(f"<code>{match.group(1)}</code>")
        return f"\x00{len(code_spans) - 1}\x00"

    text = re.sub(r"`([^`]+)`", stash_code, text)

    def link(match: re.Match[str]) -> str:
        label, target = match.group(1), match.group(2)
        if target.endswith(".md") and "/" not in target and Path(target).stem in TITLES:
            target = "#doc-" + slugify(Path(target).stem)
        return f'<a href="{target}">{label}</a>'

    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", text)

    def math(match: re.Match[str]) -> str:
        body = re.sub(r"\\text\{([^}]*)\}", r"\1", match.group(1))
        return re.sub(r"\\times", "×", body)

    text = re.sub(r"\$([^$]+)\$", math, text)
    text = re.sub(r" {2,}$", "<br>", text, flags=re.MULTILINE)

    def restore_code(match: re.Match[str]) -> str:
        return code_spans[int(match.group(1))]

    return re.sub(r"\x00(\d+)\x00", restore_code, text)


def split_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", line)]


def render_list(items: list[tuple[int, str, str]]) -> str:
    out: list[str] = []
    stack: list[tuple[int, str]] = []

    for indent, marker, text in items:
        tag = "ul" if marker in ("-", "*") else "ol"

        while stack and indent < stack[-1][0]:
            out.append(f"</{stack.pop()[1]}>")

        if not stack or indent > stack[-1][0]:
            out.append(f"<{tag}>")
            stack.append((indent, tag))
        elif stack[-1][1] != tag:
            out.append(f"</{stack.pop()[1]}>")
            out.append(f"<{tag}>")
            stack.append((indent, tag))

        out.append(f"<li>{inline(text)}</li>")

    while stack:
        out.append(f"</{stack.pop()[1]}>")

    return "\n".join(out)


def render_markdown(md: str, doc_id: str) -> tuple[str, list[tuple[int, str, str]]]:
    lines = md.splitlines()
    out: list[str] = []
    headings: list[tuple[int, str, str]] = []
    para: list[str] = []
    quote: list[str] = []
    table: list[list[str] | list[list[str]]] = []
    list_items: list[tuple[int, str, str]] = []
    fence: list[str] = []
    fence_lang = ""
    in_fence = False

    def flush_para() -> None:
        if para:
            out.append(f"<p>{inline(chr(10).join(para))}</p>")
            para.clear()

    def flush_quote() -> None:
        if quote:
            body = "\n".join(f"<p>{inline(item)}</p>" for item in quote)
            out.append(f"<blockquote>{body}</blockquote>")
            quote.clear()

    def flush_list() -> None:
        if list_items:
            out.append(render_list(list_items))
            list_items.clear()

    def flush_table() -> None:
        if table:
            header, rows = table
            head = "".join(f"<th>{inline(cell)}</th>" for cell in header)
            body = "".join(
                "<tr>" + "".join(f"<td>{inline(cell)}</td>" for cell in row) + "</tr>"
                for row in rows
            )
            out.append(
                '<div class="table-wrap"><table><thead><tr>' + head +
                "</tr></thead><tbody>" + body + "</tbody></table></div>"
            )
            table.clear()

    def flush_all() -> None:
        flush_para()
        flush_quote()
        flush_list()
        flush_table()

    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip()
        stripped = line.strip()

        if line.lstrip().startswith("```"):
            flush_all()
            if not in_fence:
                in_fence = True
                fence_lang = line.strip()[3:].strip()
            else:
                lang = html.escape(slugify(fence_lang) or "text", quote=True)
                body = html.escape("\n".join(fence), quote=True)
                out.append(f'<pre><code data-lang="{lang}">{body}</code></pre>')
                fence = []
                in_fence = False
            i += 1
            continue

        if in_fence:
            fence.append(raw)
            i += 1
            continue

        if not stripped:
            flush_all()
            i += 1
            continue

        if re.fullmatch(r"(?:-{3,}|\*{3,}|_{3,})", stripped):
            flush_all()
            out.append("<hr>")
            i += 1
            continue

        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            flush_all()
            level = len(heading.group(1))
            title = heading.group(2)
            anchor = f"{doc_id}-{slugify(title)}"
            out.append(
                f'<h{level} id="{anchor}" data-doc="{doc_id}">{inline(title)}'
                f'<a class="anchor" href="#{anchor}" aria-label="Link to section">#</a>'
                f"</h{level}>"
            )
            headings.append((level, title, anchor))
            i += 1
            continue

        if stripped.startswith("|") and i + 1 < len(lines) and re.match(
            r"^\s*\|?[\s:|-]+\|?\s*$", lines[i + 1]
        ):
            flush_all()
            header = split_row(stripped)
            i += 2
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i].strip()))
                i += 1
            table = [header, rows]
            flush_table()
            continue

        if stripped.startswith(">"):
            flush_para()
            flush_list()
            flush_table()
            quote.append(stripped.lstrip("> ").strip())
            i += 1
            continue

        item = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", raw)
        if item:
            flush_para()
            flush_quote()
            flush_table()
            while i < len(lines):
                match = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", lines[i])
                if not match:
                    break
                list_items.append((len(match.group(1)), match.group(2), match.group(3)))
                i += 1
            continue

        flush_list()
        flush_quote()
        flush_table()
        para.append(line)
        i += 1

    flush_all()
    return "\n".join(out), headings


CSS = """
    :root {
      color-scheme: dark;
      --p0: #060907;
      --p1: #F2F6F0;
      --p2: #2A352C;
      --p3: #B9E5AD;
      --p4: #FFC040;
      --mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace;
    }

    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; }

    body {
      margin: 0;
      background: var(--p0);
      color: var(--p1);
      font: 12px/16px var(--mono);
    }

    .docs-shell { max-width: 1280px; margin: 0 auto; padding: 16px; }

    .header-strip {
      display: flex;
      justify-content: space-between;
      align-items: center;
      height: 16px;
      padding: 0 8px;
      margin-bottom: 32px;
      background: var(--p1);
      color: var(--p0);
    }

    .header-strip span:last-child { opacity: .72; }

    .docs-hero {
      display: flex;
      justify-content: space-between;
      align-items: end;
      gap: 24px;
      padding-bottom: 24px;
      margin-bottom: 24px;
      border-bottom: 1px solid var(--p2);
    }

    h1 {
      margin: 0 0 8px;
      font-size: 24px;
      line-height: 28px;
      font-weight: 400;
      letter-spacing: -1px;
    }

    h1 span { color: var(--p3); }
    .lede { max-width: 72ch; margin: 0; font-size: 13px; line-height: 20px; opacity: .86; }

    .btn, button, input {
      padding: 4px 8px;
      color: var(--p1);
      background: var(--p2);
      border: 1px solid var(--p2);
      border-radius: 0;
      font: inherit;
    }

    .btn { text-decoration: none; display: inline-block; }
    .btn:hover, button:hover { border-color: var(--p3); }
    .btn:focus-visible, button:focus-visible, input:focus-visible { outline: 1px solid var(--p3); outline-offset: 1px; }

    .docs-layout {
      display: grid;
      grid-template-columns: 232px minmax(0, 1fr);
      gap: 24px;
      align-items: start;
    }

    .docs-sidebar {
      position: sticky;
      top: 8px;
      min-width: 0;
      padding: 8px;
      border: 1px solid var(--p2);
    }

    #doc-search {
      display: block;
      width: 100%;
      margin-bottom: 8px;
      background: var(--p0);
      color: var(--p1);
    }

    #doc-search::placeholder { color: var(--p2); }

    .doc-group { margin-top: 4px; }
    .doc-group[hidden] { display: none; }

    .doc-link {
      display: block;
      padding: 4px 8px;
      color: var(--p1);
      background: var(--p2);
      text-decoration: none;
    }

    .doc-group.active .doc-link { color: var(--p0); background: var(--p3); }
    .doc-link:hover { color: var(--p0); background: var(--p3); }

    .doc-toc {
      margin: 4px 0 8px;
      padding: 0 0 0 8px;
      border-left: 1px solid var(--p2);
    }

    .doc-toc a {
      display: block;
      overflow: hidden;
      padding: 1px 4px;
      color: var(--p1);
      opacity: .65;
      text-decoration: none;
      text-overflow: ellipsis;
      white-space: nowrap;
    }

    .doc-toc a.toc-sub { padding-left: 12px; font-size: 11px; }
    .doc-toc a:hover, .doc-toc a.active { color: var(--p3); opacity: 1; }

    .docs-main { min-width: 0; }

    .doc-page {
      min-width: 0;
      padding: 20px 24px 24px;
      border: 1px solid var(--p2);
    }

    .doc-page[hidden] { display: none; }
    .doc-path { margin-bottom: 16px; color: var(--p3); font-size: 11px; }

    .doc-page h1, .doc-page h2, .doc-page h3, .doc-page h4 {
      font-weight: 400;
      scroll-margin-top: 16px;
    }

    .doc-page h1 { font-size: 20px; line-height: 24px; margin: 0 0 16px; }
    .doc-page h2 { margin: 28px 0 8px; padding-top: 12px; border-top: 1px solid var(--p2); font-size: 16px; line-height: 20px; color: var(--p3); }
    .doc-page h3 { margin: 20px 0 6px; font-size: 13px; line-height: 18px; color: var(--p3); }
    .doc-page h4 { margin: 16px 0 4px; font-size: 12px; line-height: 16px; color: var(--p4); }

    .anchor { margin-left: 8px; color: var(--p3); opacity: 0; text-decoration: none; }
    h1:hover .anchor, h2:hover .anchor, h3:hover .anchor, h4:hover .anchor, .anchor:focus { opacity: 1; }

    .doc-page p { margin: 8px 0; }
    .doc-page ul, .doc-page ol { margin: 8px 0; padding-left: 24px; }
    .doc-page li { margin: 2px 0; }
    .doc-page a { color: var(--p3); }
    .doc-page code { color: var(--p4); }
    .doc-page strong { font-weight: 400; color: var(--p3); }
    .doc-page em { font-style: normal; text-decoration: underline dotted; }

    .doc-page pre {
      margin: 12px 0;
      padding: 12px;
      overflow: auto;
      background: var(--p0);
      border: 1px solid var(--p2);
      color: var(--p1);
    }

    .doc-page pre code { color: var(--p1); }
    .code-key { color: var(--p3); }
    .code-num, .code-str, .code-flag { color: var(--p4); }
    .code-com { color: var(--p1); opacity: .55; }

    .table-wrap { margin: 12px 0; overflow: auto; }
    table { width: 100%; border-collapse: collapse; }
    th, td { padding: 6px 8px; border: 1px solid var(--p2); text-align: left; vertical-align: top; }
    th { color: var(--p0); background: var(--p3); }
    td code { color: var(--p4); }

    blockquote { margin: 12px 0; padding-left: 12px; border-left: 2px solid var(--p3); opacity: .8; }
    blockquote p { margin: 4px 0; }
    hr { margin: 24px 0; border: 0; border-top: 1px solid var(--p2); }

    .doc-pager {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      margin-top: 32px;
      padding-top: 12px;
      border-top: 1px solid var(--p2);
    }

    .doc-pager .btn:only-child { margin-left: auto; }

    footer { padding: 24px 0 40px; font-size: 11px; opacity: .6; }

    @media (max-width: 800px) {
      .docs-layout { grid-template-columns: 1fr; }
      .docs-sidebar { position: static; }
      .doc-page { padding: 16px; }
      .docs-hero { align-items: start; flex-direction: column; }
      .header-strip span:last-child { display: none; }
    }
"""

JS = """
(() => {
  'use strict';

  const pages = Array.from(document.querySelectorAll('.doc-page'));
  const groups = Array.from(document.querySelectorAll('.doc-group'));
  const tocLinks = Array.from(document.querySelectorAll('.doc-toc a'));
  const search = document.getElementById('doc-search');
  const current = document.getElementById('doc-current');

  function findPage(id) {
    const target = document.getElementById(id);
    if (!target) return null;
    if (target.classList.contains('doc-page')) return target;
    return document.getElementById(target.dataset.doc || '');
  }

  function show(id, updateHash = true, scroll = true) {
    const page = findPage(id);
    if (!page) return;

    for (const item of pages) item.hidden = item.id !== page.id;

    for (const group of groups) {
      const active = group.dataset.doc === page.id;
      group.classList.toggle('active', active);
      const toc = group.querySelector('.doc-toc');
      if (toc) toc.hidden = !active;
    }

    if (current) current.textContent = page.dataset.title;
    if (updateHash && location.hash !== '#' + page.id) {
      history.replaceState(null, '', '#' + page.id);
    }
    if (scroll) window.scrollTo(0, 0);
  }

  for (const link of document.querySelectorAll('[data-goto]')) {
    link.addEventListener('click', (event) => {
      event.preventDefault();
      show(link.dataset.goto);
    });
  }

  search.addEventListener('input', () => {
    const query = search.value.trim().toLowerCase();
    for (const group of groups) {
      const page = document.getElementById(group.dataset.doc);
      const haystack = (group.textContent + ' ' + (page ? page.dataset.search : '')).toLowerCase();
      group.hidden = query !== '' && !haystack.includes(query);
    }
  });

  window.addEventListener('hashchange', () => {
    const id = location.hash.slice(1);
    const page = findPage(id);
    if (!page) return;
    show(page.id, false, page.id === id);
  });

  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        for (const link of tocLinks) {
          link.classList.toggle('active', link.hash === '#' + entry.target.id);
        }
      }
    }, { rootMargin: '-16% 0px -76% 0px' });

    for (const heading of document.querySelectorAll('.doc-page h2, .doc-page h3')) {
      observer.observe(heading);
    }
  }

  const initial = location.hash.slice(1);
  const initialPage = findPage(initial) || pages[0];
  show(initialPage.id, false, false);
  const target = document.getElementById(initial);
  if (target && target !== initialPage) {
    requestAnimationFrame(() => target.scrollIntoView());
  }
})();
"""


def doc_paths() -> list[Path]:
    paths = [DOCS_DIR / f"{stem}.md" for stem in ORDER if (DOCS_DIR / f"{stem}.md").exists()]
    seen = {path.name for path in paths}
    for path in sorted(DOCS_DIR.glob("*.md")):
        if path.name not in seen:
            paths.append(path)
    return paths


def build(out_path: Path) -> None:
    nav: list[str] = []
    pages: list[str] = []
    paths = doc_paths()

    for index, path in enumerate(paths):
        stem = path.stem
        doc_id = "doc-" + stem
        title = TITLES.get(stem, plain(stem))
        md = path.read_text(encoding="utf-8")
        body, headings = render_markdown(md, doc_id)

        toc = []
        for level, heading, anchor in headings:
            if level not in (2, 3):
                continue
            sub = " toc-sub" if level == 3 else ""
            toc.append(f'<a class="{sub.strip()}" href="#{anchor}">{html.escape(plain(heading))}</a>')

        nav.append(
            f'<div class="doc-group" data-doc="{doc_id}">'
            f'<a class="doc-link" href="#{doc_id}" data-doc="{doc_id}">{html.escape(title)}</a>'
            f'<nav class="doc-toc" data-doc="{doc_id}" aria-label="{html.escape(title)} sections">'
            + "".join(toc) + "</nav></div>"
        )

        previous = (
            f'<a class="btn" href="#doc-{paths[index - 1].stem}" data-goto="doc-{paths[index - 1].stem}">← Previous</a>'
            if index > 0 else ""
        )
        next_link = (
            f'<a class="btn" href="#doc-{paths[index + 1].stem}" data-goto="doc-{paths[index + 1].stem}">Next →</a>'
            if index + 1 < len(paths) else ""
        )
        search_text = html.escape(re.sub(r"\s+", " ", md).lower(), quote=True)

        pages.append(
            f'<article class="doc-page" id="{doc_id}" data-doc="{doc_id}" data-title="{html.escape(title)}" data-search="{search_text}">'
            f'<div class="doc-path">docs / <span>{html.escape(title)}</span></div>'
            + body
            + '<nav class="doc-pager">' + previous + next_link + "</nav></article>"
        )

    document = (
        "<!doctype html>\n"
        "<!-- SPDX-License-Identifier: MIT -->\n"
        '<html lang="en">\n<head>\n'
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>0xvm // docs</title>\n'
        "  <style>\n" + CSS + "\n  </style>\n"
        "</head>\n<body>\n"
        '  <div class="docs-shell">\n'
        '    <header class="header-strip">\n'
        "      <span>0XVM // DOCS</span>\n"
        "      <span>VMIM V2 · SOURCE OF TRUTH</span>\n"
        "    </header>\n"
        '    <div class="docs-hero">\n'
        "      <div>\n"
        '        <h1>Everything the machine <span>promises.</span></h1>\n'
        '        <p class="lede">The contract, the assembly language, the Lua subset, and the implementation notes — browsable in one place, straight from <code>docs/</code>.</p>\n'
        "      </div>\n"
        '      <a class="btn" href="../index.html">← Showcase</a>\n'
        "    </div>\n"
        '    <div class="docs-layout">\n'
        '      <aside class="docs-sidebar">\n'
        '        <input id="doc-search" type="search" placeholder="search docs" aria-label="Search docs">\n'
        '        <nav aria-label="Documentation">' + "".join(nav) + "</nav>\n"
        "      </aside>\n"
        '      <main class="docs-main">' + "".join(pages) + "</main>\n"
        "    </div>\n"
        "  </div>\n"
        "  <script>\n" + JS + "\n  </script>\n"
        "</body>\n</html>\n"
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(document, encoding="utf-8")


def main(argv: list[str]) -> int:
    if len(argv) > 2:
        print(f"usage: {argv[0]} [OUTPUT]", file=sys.stderr)
        return 2
    out_path = Path(argv[1]) if len(argv) == 2 else Path("build/docs/index.html")
    build(out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
