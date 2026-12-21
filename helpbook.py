#!/usr/bin/env python3
r"""helpbook: build a Mac help book, and the same pages for the web, from one Markdown file.

    python3 helpbook.py help.json                     # build everything the settings name
    python3 helpbook.py help.json --clear-tips-cache  # then make Tips show the new pages

Uses only the Python standard library (3.9 or later). Building the Mac bundle's
search indexes needs macOS, for Apple's hiutil; elsewhere the bundle is built
without them, and the web pages are the same.

Settings (help.json). Paths are relative to the settings file:

    {
      "source": "My App Help.md",           the Markdown draft (required)
      "title": "My App Help",               the book's title (required)
      "bundle": "MyApp.help",               the Mac help bundle to write; leave out for web only
      "bundle_id": "com.example.MyApp.help",   the bundle's CFBundleIdentifier (required with "bundle");
                                            must match the app's CFBundleHelpBookName
      "app_bundle_id": "com.example.MyApp", the app's identifier, for --clear-tips-cache
      "web": "My App Help Web",             the web pages to write; leave out for no web copy
      "images": "help-images",              pictures; copied into both outputs as images/
      "locale": "en",                       the bundle's .lproj and the pages' lang (default en)
      "css": "help.css"                     a style sheet to use in place of the built-in one
    }

The script deletes and rewrites "bundle" and "web" on every run, so don't edit
them, or keep anything else in them.

How the draft maps to pages:
- Each "# " heading starts a page. "## " and "### " are sections in it.
- The "Page tree:" list in the first HTML comment gives the order and nesting,
  one title per line, indented two spaces per level below the first (which is
  indented two). The first page is the book's front page (index.html), with the
  contents. Without a page tree, the pages are in draft order, all at one level.
  A title may end in "(folder)", which is ignored.
- A page title in double quotes, such as "Getting started", becomes a link to
  that page.
- HTML comments are left out. So are block quotes that start with 📷, which are
  notes about screenshots to take. Other block quotes appear as notes.
- Images: ![Description](images/name.png) shows name.png from the "images"
  folder. Hidden files in that folder, such as .gitkeep, aren't copied.
- Supported Markdown: paragraphs, "- " and "1. " lists (one level of nesting,
  indented 2 to 4 spaces), **bold**, *italic*, `code`, [links](url), and
  ![images](path). Nothing else.

Every page gets a contents sidebar (in windows at least 720 points wide), a
breadcrumb trail, and previous and next links, in light and dark appearance.

In the app (Xcode):
- Add the bundle to the Mac target as a folder reference, so it's copied into
  the app's Resources as is.
- In the app's Info.plist, set CFBundleHelpBookFolder to the bundle's folder
  name (MyApp.help) and CFBundleHelpBookName to its "bundle_id".
- Help > My App Help then calls NSApplication's showHelp:, which opens the book.

Seeing changes: on current macOS, help opens in the Tips app, which keeps its
own copy of each app's help book, keyed on the app's version, not the
bundle's. After rebuilding the app under the same version, Tips keeps showing
the old pages until that copy is cleared. --clear-tips-cache does it: it quits
Tips, stops helpd, and deletes the copies for "app_bundle_id". By hand:

    killall Tips helpd
    find ~/Library/Group\ Containers/group.com.apple.helpviewer.content/Library/Caches \
         ~/Library/Caches/com.apple.helpd/Generated \
         -maxdepth 1 -name 'com.example.MyApp*' -exec rm -rf {} + 2>/dev/null

People who install a new version of the app see the new help without this.

Rebuilding with no page changes keeps the old search indexes (hiutil's output
differs from run to run), so under version control the bundle shows no changes.
"""

import argparse
import glob
import hashlib
import html
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys

# Set from the settings file by load_settings().
SOURCE = IMAGES = BUNDLE = WEB = None
BOOK_TITLE = BUNDLE_ID = APP_BUNDLE_ID = None
LOCALE = "en"

CSS = """
:root { color-scheme: light dark; --text: #222; --muted: #666; --bg: #fff;
  --link: #0a5fc2; --rule: #ddd; --note: #f3f6fa; --side: #f7f7f7; --hover: #e8e8e8; }
@media (prefers-color-scheme: dark) {
  :root { --text: #e6e6e6; --muted: #a0a0a0; --bg: #1e1e1e; --link: #5aa9ff;
    --rule: #444; --note: #2a2d31; --side: #262626; --hover: #353535; }
}
body { font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Helvetica Neue", sans-serif;
  color: var(--text); background: var(--bg); margin: 0; }
.page { max-width: 44em; margin: 0 auto; padding: 0 1.25em; }
nav.side { display: none; }
@media (min-width: 720px) {
  body { display: flex; align-items: flex-start; }
  nav.side { display: block; position: sticky; top: 0; flex: 0 0 15em;
    height: 100vh; overflow-y: auto; box-sizing: border-box;
    padding: 1.2em 0.8em 2em 1em; border-right: 1px solid var(--rule);
    font-size: 13px; background: var(--side); }
  .page { flex: 1 1 auto; min-width: 0; }
  nav.top .to-contents, .contents-main { display: none; }
}
nav.side .book { display: block; font-weight: 600; color: var(--text); margin-bottom: 0.6em; }
nav.side ul { list-style: none; margin: 0; padding: 0; }
nav.side ul ul { padding-left: 0.9em; }
nav.side li { margin: 0; }
nav.side a { display: block; padding: 0.2em 0.5em; border-radius: 5px; color: var(--text); }
nav.side a:hover { background: var(--hover); text-decoration: none; }
nav.side a.current { background: var(--link); color: #fff; }
nav.top { font-size: 12px; color: var(--muted); padding-top: 1em; }
nav.top a { color: var(--muted); }
h1 { font-size: 26px; font-weight: 500; margin: 0.6em 0 0.5em;
  padding-bottom: 0.25em; border-bottom: 1px solid var(--rule); }
h2 { font-size: 18px; font-weight: 600; margin: 1.6em 0 0.4em; }
h3 { font-size: 15px; font-weight: 600; margin: 1.3em 0 0.3em; }
a { color: var(--link); text-decoration: none; }
a:hover { text-decoration: underline; }
code { font: 12.5px ui-monospace, Menlo, monospace; }
li { margin: 0.25em 0; }
li > ul, li > ol { margin: 0.25em 0; }
blockquote { background: var(--note); margin: 1em 0; padding: 0.6em 1em; border-radius: 6px; }
blockquote p { margin: 0.3em 0; }
img { max-width: 100%; height: auto; }
ul.contents { padding-left: 1.2em; }
ul.contents ul { padding-left: 1.2em; }
footer { font-size: 12px; color: var(--muted); border-top: 1px solid var(--rule);
  margin-top: 2.5em; padding-top: 0.8em; padding-bottom: 2em;
  display: flex; justify-content: space-between; }
footer a { color: var(--muted); }
"""


def slugify(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "page"


# ---------- reading the draft ----------

def read_page_tree(text):
    """Return [(title, depth)] from the "Page tree:" list in the first comment."""
    m = re.search(r"<!--(.*?)-->", text, re.S)
    if not m or "Page tree:" not in m.group(1):
        return None
    tree = []
    lines = m.group(1).split("Page tree:", 1)[1].splitlines()
    for line in lines:
        if not line.strip():
            if tree:
                break
            continue
        indent = len(line) - len(line.lstrip(" "))
        title = re.sub(r"\s*\(folder\)\s*$", "", line.strip())
        tree.append((title, indent // 2 - 1))
    return tree


def split_pages(text):
    """Return [(title, body_lines)] for each "# " page, comments removed."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    pages = []
    for line in text.splitlines():
        if line.startswith("# "):
            pages.append((line[2:].strip(), []))
        elif pages:
            pages[-1][1].append(line)
    return pages


# ---------- Markdown to HTML ----------

class Renderer:
    def __init__(self, page_files):
        self.page_files = page_files  # title -> file name

    def inline(self, s, current=None):
        # Pull out code spans, images and links first, so escaping and the
        # other rules leave their contents alone.
        stash = []

        def keep(fragment):
            stash.append(fragment)
            return "\x00%d\x00" % (len(stash) - 1)

        s = re.sub(r"`([^`]+)`", lambda m: keep("<code>%s</code>" % html.escape(m.group(1))), s)
        s = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)",
                   lambda m: keep('<img src="%s" alt="%s">' % (html.escape(m.group(2)), html.escape(m.group(1)))), s)

        def link(m):
            label, url = m.group(1), m.group(2)
            return keep('<a href="%s">%s</a>' % (html.escape(url), self.inline(label, current)))

        s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, s)

        def xref(m):
            title = m.group(1)
            target = self.page_files.get(title)
            if not target or title == current:
                return m.group(0)
            return keep('<a href="%s">%s</a>' % (target, html.escape(title)))

        s = re.sub(r'"([^"\n]+)"', xref, s)
        s = html.escape(s, quote=False)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
        while "\x00" in s:
            s = re.sub(r"\x00(\d+)\x00", lambda m: stash[int(m.group(1))], s)
        return s

    def blocks(self, lines, current):
        """Render a page body. Returns (html, [(level, text, id)])."""
        out, sections, used_ids = [], [], set()
        i, n = 0, len(lines)
        list_re = re.compile(r"^( *)([-*]|\d+\.) +(.*)$")

        while i < n:
            line = lines[i]
            if not line.strip():
                i += 1
                continue

            m = re.match(r"^(#{2,3}) +(.*)$", line)
            if m:
                level, text = len(m.group(1)), m.group(2).strip()
                anchor = slugify(text)
                while anchor in used_ids:
                    anchor += "-x"
                used_ids.add(anchor)
                sections.append((level, text, anchor))
                out.append('<a name="%s"></a><h%d id="%s">%s</h%d>'
                           % (anchor, level, anchor, self.inline(text, current), level))
                i += 1
                continue

            if line.startswith(">"):
                quote = []
                while i < n and lines[i].startswith(">"):
                    quote.append(lines[i][1:].lstrip())
                    i += 1
                if quote and quote[0].startswith("📷"):
                    continue  # screenshot note
                paras = " ".join(q for q in quote if q).strip()
                out.append("<blockquote><p>%s</p></blockquote>" % self.inline(paras, current))
                continue

            if list_re.match(line) and not line.startswith("  "):
                html_list, i = self.list_block(lines, i, current)
                out.append(html_list)
                continue

            para = []
            while i < n and lines[i].strip() and not re.match(r"^(#{2,3} |>)", lines[i]) \
                    and not (list_re.match(lines[i]) and not lines[i].startswith("  ")):
                para.append(lines[i].strip())
                i += 1
            text = " ".join(para)
            if re.fullmatch(r"!\[[^\]]*\]\([^)\s]+\)", text):
                out.append("<p class=\"figure\">%s</p>" % self.inline(text, current))
            else:
                out.append("<p>%s</p>" % self.inline(text, current))
        return "\n".join(out), sections

    def list_block(self, lines, i, current):
        """Render a top-level list, with one level of nested lists."""
        item_re = re.compile(r"^([-*]|\d+\.) +(.*)$")
        sub_re = re.compile(r"^ {2,4}([-*]|\d+\.) +(.*)$")
        first = item_re.match(lines[i])
        tag = "ol" if first.group(1)[0].isdigit() else "ul"
        items = []  # [text, sub_tag, [sub texts]]
        n = len(lines)
        while i < n:
            line = lines[i]
            m = item_re.match(line)
            s = sub_re.match(line)
            if m:
                items.append([m.group(2), None, []])
            elif s and items:
                items[-1][1] = items[-1][1] or ("ol" if s.group(1)[0].isdigit() else "ul")
                items[-1][2].append(s.group(2))
            elif line.startswith("  ") and line.strip() and items:
                # a continuation line of the last item or sub-item
                if items[-1][2]:
                    items[-1][2][-1] += " " + line.strip()
                else:
                    items[-1][0] += " " + line.strip()
            else:
                break
            i += 1
        parts = ["<%s>" % tag]
        for text, sub_tag, subs in items:
            inner = self.inline(text, current)
            if subs:
                inner += "<%s>%s</%s>" % (sub_tag, "".join(
                    "<li>%s</li>" % self.inline(t, current) for t in subs), sub_tag)
            parts.append("<li>%s</li>" % inner)
        parts.append("</%s>" % tag)
        return "".join(parts), i


# ---------- building ----------

def page_html(title, body, nav_html, footer_html, side_html, front=False, description=""):
    head = ['<!DOCTYPE html>', '<html lang="%s">' % LOCALE, "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            '<meta name="robots" content="anchors">']
    if front:
        head.append('<meta name="AppleTitle" content="%s">' % html.escape(BOOK_TITLE))
    if description:
        head.append('<meta name="description" content="%s">' % html.escape(description))
    head += ["<title>%s</title>" % html.escape(title if not front else BOOK_TITLE),
             '<link rel="stylesheet" href="help.css">', "</head>", "<body>"]
    return "\n".join(head + [side_html, '<div class="page">', nav_html, "<main>", body, "</main>",
                             footer_html, "</div>", "</body>", "</html>", ""])


def first_sentence(lines):
    for line in lines:
        t = line.strip()
        if t and not t.startswith(("#", ">", "-", "!", "<")) and not re.match(r"\d+\.", t):
            t = re.sub(r"\*\*|`|\[([^\]]+)\]\([^)]*\)", lambda m: m.group(1) or "", t)
            return re.split(r"(?<=\.)\s", t)[0][:200]
    return ""


def build():
    with open(SOURCE, encoding="utf-8") as f:
        text = f.read()

    pages = split_pages(text)
    bodies = dict(pages)
    tree = read_page_tree(text) or [(t, 0) for t, _ in pages]

    tree_titles = [t for t, _ in tree]
    missing = [t for t in bodies if t not in tree_titles]
    unknown = [t for t in tree_titles if t not in bodies]
    if missing or unknown:
        sys.exit("Page tree and headings don't match.\n  Not in the tree: %s\n  No page: %s"
                 % (missing, unknown))

    files = {}
    for n, (title, _) in enumerate(tree):
        files[title] = "index.html" if n == 0 else slugify(title) + ".html"

    parents, children = {}, {t: [] for t in tree_titles}
    stack = []
    for title, depth in tree:
        stack = stack[:depth]
        if stack:
            parents[title] = stack[-1]
            children[stack[-1]].append(title)
        stack.append(title)

    r = Renderer(files)

    def contents_list(current=None, top_class="contents"):
        def items(titles):
            out = []
            for title in titles:
                mark = ' class="current" aria-current="page"' if title == current else ""
                sub = "<ul>%s</ul>" % items(children[title]) if children[title] else ""
                out.append('<li><a href="%s"%s>%s</a>%s</li>'
                           % (files[title], mark, html.escape(title), sub))
            return "".join(out)
        top = [t for t, depth in tree[1:] if depth == 0]
        return '<ul class="%s">%s</ul>' % (top_class, items(top))

    def sidebar(current):
        book_mark = ' class="book current"' if current == tree[0][0] else ' class="book"'
        return '<nav class="side" aria-label="Contents"><a href="index.html"%s>%s</a>%s</nav>' % (
            book_mark, html.escape(BOOK_TITLE), contents_list(current, top_class="side-list"))

    rendered = {}
    for n, (title, depth) in enumerate(tree):
        body_html, sections = r.blocks(bodies[title], title)
        parts = ['<h1>%s</h1>' % html.escape(title), body_html]
        kids = children[title]
        if kids:
            parts.append("<h2>In this section</h2><ul>%s</ul>" % "".join(
                '<li><a href="%s">%s</a></li>' % (files[k], html.escape(k)) for k in kids))
        if n == 0:
            parts.append('<div class="contents-main"><a name="contents"></a><h2 id="contents">Contents</h2>%s</div>' % contents_list())

        crumbs = ['<a href="index.html">%s</a>' % html.escape(BOOK_TITLE)]
        chain, p = [], parents.get(title)
        while p:
            chain.insert(0, p)
            p = parents.get(p)
        crumbs += ['<a href="%s">%s</a>' % (files[c], html.escape(c)) for c in chain if files[c] != "index.html"]
        to_contents = ' <span class="to-contents">· <a href="index.html#contents">Contents</a></span>'
        nav = '<nav class="top">%s%s</nav>' % (" › ".join(crumbs), to_contents) if n else ""

        prev_link = '<a href="%s">‹ %s</a>' % (files[tree[n - 1][0]], html.escape(tree[n - 1][0])) if n else "<span></span>"
        next_link = ('<a href="%s">%s ›</a>' % (files[tree[n + 1][0]], html.escape(tree[n + 1][0]))
                     if n + 1 < len(tree) else "<span></span>")
        footer = "<footer>%s%s</footer>" % (prev_link, next_link)
        rendered[files[title]] = page_html(title, "\n".join(parts), nav, footer, sidebar(title),
                                           front=(n == 0), description=first_sentence(bodies[title]))
    return rendered


def write_pages(folder, rendered):
    os.makedirs(folder, exist_ok=True)
    for name, content in rendered.items():
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write(content)
    with open(os.path.join(folder, "help.css"), "w", encoding="utf-8") as f:
        f.write(CSS.lstrip())
    # hidden files, such as a .gitkeep that keeps an empty folder in git, stay behind
    if IMAGES and os.path.isdir(IMAGES) and any(not name.startswith(".") for name in os.listdir(IMAGES)):
        shutil.copytree(IMAGES, os.path.join(folder, "images"), ignore=shutil.ignore_patterns(".*"))


def content_version(rendered):
    """A bundle version that changes whenever the pages or the CSS change.

    This doesn't stop Tips from showing a cached copy: Tips keys its cache on
    the app's version, not the help bundle's. See "Seeing changes" above.
    """
    digest = hashlib.sha256(CSS.encode())
    for name in sorted(rendered):
        digest.update(name.encode() + rendered[name].encode())
    return str(int(digest.hexdigest()[:7], 16))


def build_bundle(rendered):
    version = content_version(rendered)
    lproj = os.path.join(BUNDLE, "Contents", "Resources", LOCALE + ".lproj")
    stem = os.path.splitext(os.path.basename(os.path.normpath(BUNDLE)))[0]
    index_names = (stem + ".cshelpindex", stem + ".helpindex")
    # hiutil's output differs from run to run, so when the pages haven't changed keep the old indexes,
    # and a rebuild with nothing new leaves version control with no changes
    old_indexes = {}
    try:
        with open(os.path.join(BUNDLE, "Contents", "Info.plist"), "rb") as f:
            if plistlib.load(f).get("CFBundleVersion") == version:
                for name in index_names:
                    with open(os.path.join(lproj, name), "rb") as f:
                        old_indexes[name] = f.read()
    except (OSError, plistlib.InvalidFileException):
        old_indexes = {}
    shutil.rmtree(BUNDLE, ignore_errors=True)
    write_pages(lproj, rendered)

    info = {
        "CFBundleDevelopmentRegion": LOCALE,
        "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": BOOK_TITLE,
        "CFBundlePackageType": "BNDL",
        "CFBundleShortVersionString": version,
        "CFBundleSignature": "hbwr",
        "CFBundleVersion": version,
        "HPDBookAccessPath": "index.html",
        "HPDBookIndexPath": index_names[1],
        "HPDBookCSIndexPath": index_names[0],
        "HPDBookTitle": BOOK_TITLE,
        "HPDBookType": "3",
    }
    with open(os.path.join(BUNDLE, "Contents", "Info.plist"), "wb") as f:
        plistlib.dump(info, f)
    with open(os.path.join(lproj, "InfoPlist.strings"), "w", encoding="utf-8") as f:
        f.write('"HPDBookTitle" = "%s";\n' % BOOK_TITLE.replace("\\", "\\\\").replace('"', '\\"'))

    # Search indexes: Core Spotlight for current macOS, and the older format too.
    have_hiutil = shutil.which("hiutil") is not None
    for kind, name in zip(("corespotlight", "lsm"), index_names):
        if name in old_indexes:
            with open(os.path.join(lproj, name), "wb") as f:
                f.write(old_indexes[name])
        elif have_hiutil:
            subprocess.run(["hiutil", "-I", kind, "-Caf", os.path.join(lproj, name), lproj], check=True)
        else:
            print("hiutil not found (it comes with macOS): %s has no search index" % name, file=sys.stderr)


def build_web(rendered):
    shutil.rmtree(WEB, ignore_errors=True)
    write_pages(WEB, rendered)


def clear_tips_cache():
    """Make Tips show the help as it is now, not the copy it saved for this version of the app."""
    if not APP_BUNDLE_ID:
        sys.exit('--clear-tips-cache needs "app_bundle_id" in the settings')
    subprocess.run(["killall", "Tips", "helpd"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    home = os.path.expanduser("~")
    for folder in (os.path.join(home, "Library", "Group Containers", "group.com.apple.helpviewer.content",
                                "Library", "Caches"),
                   os.path.join(home, "Library", "Caches", "com.apple.helpd", "Generated")):
        for path in glob.glob(os.path.join(glob.escape(folder), glob.escape(APP_BUNDLE_ID) + "*")):
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path, ignore_errors=True)
            else:
                try:
                    os.remove(path)
                except OSError:
                    pass


def load_settings(path):
    global SOURCE, IMAGES, BUNDLE, WEB, BOOK_TITLE, BUNDLE_ID, APP_BUNDLE_ID, LOCALE, CSS
    with open(path, encoding="utf-8") as f:
        settings = json.load(f)
    known = {"source", "title", "bundle", "bundle_id", "app_bundle_id", "web", "images", "locale", "css"}
    unknown = sorted(set(settings) - known)
    if unknown:
        sys.exit("%s: unknown settings %s" % (path, ", ".join(unknown)))
    base = os.path.dirname(os.path.abspath(path))

    def resolve(key):
        value = settings.get(key)
        return os.path.normpath(os.path.join(base, value)) if value else None

    for key in ("source", "title"):
        if not settings.get(key):
            sys.exit('%s: "%s" is required' % (path, key))
    SOURCE, IMAGES, BUNDLE, WEB = resolve("source"), resolve("images"), resolve("bundle"), resolve("web")
    BOOK_TITLE = settings["title"]
    BUNDLE_ID = settings.get("bundle_id")
    APP_BUNDLE_ID = settings.get("app_bundle_id")
    LOCALE = settings.get("locale", "en")
    if BUNDLE and not BUNDLE_ID:
        sys.exit('%s: "bundle_id" is required with "bundle"' % path)
    if not BUNDLE and not WEB:
        sys.exit('%s: nothing to build; give "bundle", "web", or both' % path)
    # Each run deletes the outputs, so they mustn't hold anything else the build needs.
    inputs = [os.path.abspath(path), SOURCE, IMAGES, resolve("css")]
    for output in (BUNDLE, WEB):
        if not output:
            continue
        out = os.path.realpath(output)
        if out in (os.path.realpath(os.path.expanduser("~")), os.path.realpath(os.sep)) or any(
                p and (os.path.realpath(p) + os.sep).startswith(out + os.sep) for p in inputs):
            sys.exit("%s: refusing to replace %s, which holds the draft, its settings, or its pictures"
                     % (path, output))
    if BUNDLE and WEB and os.path.realpath(BUNDLE) == os.path.realpath(WEB):
        sys.exit('%s: "bundle" and "web" must be different folders' % path)
    if settings.get("css"):
        with open(resolve("css"), encoding="utf-8") as f:
            CSS = f.read()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build a Mac help book and web pages from one Markdown file.")
    parser.add_argument("settings", help="the settings file, such as help.json")
    parser.add_argument("--clear-tips-cache", action="store_true",
                        help="afterwards, clear the copy of the help that Tips saved for this version of the app")
    args = parser.parse_args(argv)
    load_settings(args.settings)

    rendered = build()
    built = []
    if BUNDLE:
        build_bundle(rendered)
        built.append(os.path.relpath(BUNDLE))
    if WEB:
        build_web(rendered)
        built.append(os.path.relpath(WEB))
    print("Built %d page%s into %s" % (len(rendered), "" if len(rendered) == 1 else "s", " and ".join(built)))
    if args.clear_tips_cache:
        clear_tips_cache()


if __name__ == "__main__":
    main()
