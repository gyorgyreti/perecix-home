"""Turns a Markdown report into one self-contained HTML page, e.g. to publish it on claude.ai:

    python -m tools.report_page report.md out/index.html
    python -m tools.report_page report.md out/index.html --search "What the page is…"

The Markdown file stays the source; the page is made from it each time it changes. It understands what the reports
use: headings (# title, ## sections with a link bar, ### and ####), paragraphs, "-" and "1." lists (nested by two
spaces, a wrapped line indented), tables, `code`, **bold**, ~~struck~~ and [links](url). The text before the first
"##" section is the page's cover. No package is needed.
"""

import argparse
import html
import re
from pathlib import Path

ITEM = re.compile(r"\s*([-*]|\d+\.) ")
NUMBERED = re.compile(r"\s*\d+\. ")
BLOCK_START = re.compile(r"(#{1,4} |\||\s*([-*]|\d+\.) )")


def inline(text):
    """One line's inline marks -> HTML (the text escaped first)."""
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"~~([^~]+)~~", r"<s>\1</s>", text)
    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: '<a href="%s">%s</a>' % (m.group(2).replace('"', "%22"), m.group(1)), text)


def _table(rows):
    head, data = rows[0], rows[2:]  # the second row is the |---| separator
    out = ['<div class="scroll"><table class="stack"><thead><tr>', "".join("<th>%s</th>" % inline(c) for c in head),
           "</tr></thead><tbody>"]
    out += ["<tr>%s</tr>" % "".join("<td>%s</td>" % inline(c) for c in row) for row in data]
    out.append("</tbody></table></div>")
    return "".join(out)


def _list(items):
    """[(depth, text, numbered)] -> nested <ol>/<ul>."""
    out, stack = [], []
    for depth, text, numbered in items:
        while len(stack) < depth + 1:
            kind = "ol" if numbered else "ul"
            out.append("<%s>" % kind)
            stack.append(kind)
        while len(stack) > depth + 1:
            out.append("</%s>" % stack.pop())
        if stack[-1] != ("ol" if numbered else "ul"):  # another marker at the same depth: a list of its own
            out.append("</%s>" % stack.pop())
            stack.append("ol" if numbered else "ul")
            out.append("<%s>" % stack[-1])
        out.append("<li>%s</li>" % inline(text))
    while stack:
        out.append("</%s>" % stack.pop())
    return "".join(out)


def convert(markdown):
    """Markdown -> {"title", "cover" (HTML before the first ## section), "body" (HTML), "sections" [(id, text)]}."""
    lines = markdown.splitlines()
    title, cover, body, sections = "", [], [], []
    target = cover
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        heading = re.match(r"(#{1,4}) (.*)", line)
        if heading:
            level, text = len(heading.group(1)), heading.group(2).strip()
            if level == 1 and not title:
                title = text
            else:
                anchor = "s%d" % (len(sections) + 1) if level == 2 else "h%d" % i
                if level == 2:
                    sections.append((anchor, text))
                    target = body
                target.append('<h%d id="%s">%s</h%d>' % (level, anchor, inline(text), level))
            i += 1
            continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([cell.strip() for cell in lines[i].strip().strip("|").split("|")])
                i += 1
            target.append(_table(rows))
            continue
        if ITEM.match(line):
            items = []
            while i < len(lines) and (ITEM.match(lines[i]) or (items and lines[i].startswith("  ") and lines[i].strip())):
                current = lines[i]
                if ITEM.match(current):
                    depth = (len(current) - len(current.lstrip())) // 2
                    items.append([depth, ITEM.sub("", current, count=1), bool(NUMBERED.match(current))])
                else:
                    items[-1][1] += " " + current.strip()
                i += 1
            target.append(_list(items))
            continue
        paragraph = []
        while i < len(lines) and lines[i].strip() and not BLOCK_START.match(lines[i]):
            paragraph.append(lines[i].strip())
            i += 1
        target.append("<p>%s</p>" % inline(" ".join(paragraph)))
    return {"title": title or "Report", "cover": "\n".join(cover), "body": "\n".join(body), "sections": sections}


STYLE = """
/* VOICE: calm planning memo, decisions easy to find
   IDEA: a project document with a deep-sea cover and white pages
   PICTURE: the cover band with the document's own summary
   COLOUR and TYPE: deep sea #0a2540, sky #8fd3ff; Hanken Grotesk
   LAYOUT: cover band, sticky section links, one text column, tables that stack on phones */
:root{color-scheme:light dark;--bg:light-dark(#ffffff,#0b1522);--ink:light-dark(#14202e,#e4ecf5);--muted:light-dark(#4d5b6b,#a9b8c8);--line:light-dark(#d9e1ea,#22324a);--sea:#0a2540;--sky:#8fd3ff;--chip:light-dark(#eef5fb,#13243a)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16.5px/1.6 "Hanken Grotesk",system-ui,sans-serif;overflow-x:clip}
.cover{background:var(--sea);color:#fff;padding:clamp(32px,5vw,72px) max(5vw,16px) clamp(28px,4vw,48px)}
.cover h1{margin:0 0 14px;font-weight:300;font-size:clamp(32px,5vw,52px);line-height:1.05;text-wrap:balance;max-width:22ch}
.cover p,.cover li{max-width:70ch;color:#cfe6f7}.cover a{color:var(--sky)}.cover code{background:#13355c;color:#e8f4fd}
.links{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line);display:flex;gap:6px;overflow-x:auto;padding:10px max(5vw,16px)}
.links a{flex:none;padding:8px 12px;border-radius:18px;background:var(--chip);color:var(--ink);text-decoration:none;font-size:14px}
main{max-width:860px;margin:0 auto;padding:12px max(5vw,16px) 64px}
h2{font-size:30px;font-weight:500;line-height:1.15;margin:44px 0 12px}
h3{font-size:20px;font-weight:600;margin:30px 0 8px}h4{font-size:17px;font-weight:600;margin:22px 0 6px}
p,li{max-width:70ch}li{margin:4px 0}
a{color:light-dark(#0b5bb5,#8fd3ff)}
code{font-size:.9em;background:var(--chip);padding:1px 5px;border-radius:5px;overflow-wrap:anywhere}
.scroll{overflow-x:auto;margin:14px 0}
table{border-collapse:collapse;width:100%;font-size:14.5px}
th,td{text-align:left;vertical-align:top;padding:9px 10px;border-bottom:1px solid var(--line)}
th{font-weight:600;background:var(--chip)}
.note{font-size:14px;color:var(--muted)}
@media(max-width:600px){table{font-size:13px}.stack thead{display:none}.stack tr{display:grid;padding-block:10px}.stack td{display:flow-root;border:0;padding:3px 0;padding-inline-start:8em;text-align:start}.stack td::before{content:attr(data-l);float:inline-start;width:7.5em;margin-inline-start:-8em;white-space:normal;font-weight:600}.stack td:empty{display:none}}
"""
LABEL_CELLS = ("new MutationObserver(()=>{for(const c of document.querySelectorAll('.stack td:not([data-l])')){let i=0,p=c;"
               "while(p=p.previousElementSibling)i+=p.colSpan;c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}})"
               ".observe(document,{childList:true,subtree:true})")


WORDS = {"hu": ("Fejezetek", "Forrás a repóban: %s. Ez az oldal abból készült."),
         "en": ("Sections", "Source in the repository: %s. This page is made from it.")}


def page(markdown, source_name, search=None, lang="hu"):
    """The whole HTML page of a Markdown report."""
    parts = convert(markdown)
    if search is None:  # what the page is, from its cover (plain text, at most 600 characters)
        search = re.sub(r"<[^>]+>", "", parts["cover"]).strip()[:590] or parts["title"]
    links = "".join('<a href="#%s">%s</a>' % (anchor, html.escape(re.sub(r"[`*~]", "", text))) for anchor, text in parts["sections"])
    return """<!DOCTYPE html>
<html lang="%(lang)s"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>%(title)s</title>
<meta name="claude:search" content="%(search)s">
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@300;400;500;600&display=swap" rel="stylesheet">
<style>%(style)s</style><script>%(cells)s</script></head><body>
<header class="cover"><h1>%(title)s</h1>
%(cover)s
</header>
<nav class="links" aria-label="%(sections_label)s">%(links)s</nav>
<main>%(body)s
<p class="note">%(source_note)s</p></main>
</body></html>
""" % {"lang": lang, "sections_label": WORDS[lang][0], "source_note": WORDS[lang][1] % ("<code>%s</code>" % html.escape(source_name)),
       "title": html.escape(parts["title"]), "search": html.escape(search, quote=True), "style": STYLE,
       "cells": LABEL_CELLS, "cover": parts["cover"], "links": links, "body": parts["body"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description="A Markdown report -> one self-contained HTML page.")
    parser.add_argument("source", help="the Markdown file, e.g. report.md")
    parser.add_argument("output", help="the HTML file to write")
    parser.add_argument("--search", help="the page's claude:search description (default: its cover's text)")
    parser.add_argument("--lang", default="hu", choices=sorted(WORDS), help="the page's language (default: hu)")
    args = parser.parse_args(argv)
    source = Path(args.source)
    text = page(source.read_text(encoding="utf-8"), source.as_posix(), args.search, args.lang)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print("%s -> %s (%d bytes)" % (source, out, len(text.encode("utf-8"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
