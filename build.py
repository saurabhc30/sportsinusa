#!/usr/bin/env python3
"""SportsIn USA build script.
Run:  python build.py
Scans articles/*.html (files starting with _ are ignored), then
  1. injects the shared header/footer into every page,
  2. regenerates home pages (12 posts per page, newest first),
  3. regenerates category pages,
  4. fills each article's meta line + right sidebar (related/latest posts).
"""
import re, html, math, datetime as dt
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).parent.resolve()
ART, TPL, ASSETS = ROOT / "articles", ROOT / "templates", ROOT / "assets"
PER_PAGE = 12
SITE = "SportsIn USA"
PLACEHOLDER = "assets/placeholder.svg"
CATEGORIES = ["NFL", "NBA", "MLB", "NHL", "Soccer", "College"]
STATIC = ["about.html", "terms.html", "privacy.html", "contact.html"]

read = lambda p: p.read_text(encoding="utf-8")
slug = lambda s: re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
esc = html.escape
strip = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s)).strip()

def inject(src, tag, content):
    pat = re.compile(r"(<!--%s_START-->).*?(<!--%s_END-->)" % (tag, tag), re.S)
    return pat.sub(lambda m: m.group(1) + "\n" + content + "\n" + m.group(2), src)

def attrs(tag):
    return {k.lower(): html.unescape(a or b) for k, a, b in
            re.findall(r'([\w:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', tag)}

def meta(src, name):
    for tag in re.findall(r"<meta\b[^>]*>", src, re.I):
        a = attrs(tag)
        if name in (a.get("name"), a.get("property")) and a.get("content"):
            return a["content"].strip()
    return ""

def find_thumb(src, f):
    """Hero image first, then og:image, then first <img>. Returns a site-relative path or URL."""
    auto = ASSETS / (f.stem + ".webp")  # convention: assets/<article-file-name>.webp
    if auto.exists(): return quote("assets/" + auto.name)
    imgs = [attrs(t) for t in re.findall(r"<img\b[^>]*>", src, re.I)]
    hero = next((a for a in imgs if "hero" in a.get("class", "").split()), None)
    cands = [hero.get("src") if hero else "", meta(src, "og:image"),
             next((a.get("src") or a.get("data-src") for a in imgs if a.get("src") or a.get("data-src")), "")]
    for c in cands:
        if not c or c.strip().lower().endswith("placeholder.svg"): continue
        c = c.strip()
        if re.match(r"(https?:|data:|//)", c): return c
        path = (ROOT / c.lstrip("/")) if c.startswith("/") else (f.parent / c)
        try:
            rel = path.resolve().relative_to(ROOT)
        except ValueError:
            continue
        if path.exists(): return quote(rel.as_posix())
        print("WARNING: image not found for %s: %s" % (f.name, c))
    return PLACEHOLDER

def parse_date(s, f):
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try: return dt.datetime.strptime(s, fmt)
        except ValueError: pass
    return dt.datetime.fromtimestamp(f.stat().st_mtime)

def url(src, root):
    return src if re.match(r"(https?:|data:|//)", src) else root + src

def load_posts():
    posts = []
    for f in ART.glob("*.html"):
        if f.name.startswith("_"): continue
        s = read(f)
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", s, re.S | re.I)
        t = re.search(r"<title>(.*?)</title>", s, re.S | re.I)
        title = strip(h1.group(1)) if h1 else strip(t.group(1)) if t else f.stem
        img = find_thumb(s, f)
        posts.append(dict(file=f, title=title, url="articles/" + f.name, thumb=img,
                          cat=meta(s, "category") or "News", date=parse_date(meta(s, "date"), f),
                          mtime=f.stat().st_mtime))
    posts.sort(key=lambda p: (p["date"], p["mtime"]), reverse=True)  # newest first
    return posts

def tag(p, root):
    return '<a class="tag" href="%scategory-%s.html">%s</a>' % (root, slug(p["cat"]), esc(p["cat"]))

def card(p, root=""):
    return ('<article class="card"><a href="{u}"><img src="{i}" alt="{t}" loading="lazy" onerror="this.onerror=null;this.src=\'{r}assets/placeholder.svg\'"></a>'
            '<div class="card-body">{tag}<span class="date">{d}</span>'
            '<h2><a href="{u}">{t}</a></h2></div></article>').format(
        u=root + p["url"], i=esc(url(p["thumb"], root)), t=esc(p["title"]), r=root,
        tag=tag(p, root), d=p["date"].strftime("%b %d, %Y"))

def mini(p, root):
    return ('<a class="mini" href="{u}"><img src="{i}" alt="" loading="lazy" onerror="this.onerror=null;this.src=\'{r}assets/placeholder.svg\'"><span>{t}</span></a>').format(
        u=root + p["url"], i=esc(url(p["thumb"], root)), t=esc(p["title"]), r=root)

def sidebar(cur, posts, root):
    others = [p for p in posts if p is not cur]
    related = [p for p in others if p["cat"] == cur["cat"]][:5]
    related += [p for p in others if p not in related][:5 - len(related)]
    cats = {}
    for p in posts: cats[p["cat"]] = cats.get(p["cat"], 0) + 1
    for c in CATEGORIES: cats.setdefault(c, 0)
    w = lambda h, body: '<section class="widget"><h3>%s</h3>%s</section>' % (h, body)
    return "\n".join([
        w("Related posts", "".join(mini(p, root) for p in related) or "<p>No related posts yet.</p>"),
        w("Latest posts", "".join(mini(p, root) for p in others[:5]) or "<p>No posts yet.</p>"),
        w("Categories", '<ul class="cats">%s</ul>' % "".join(
            '<li><a href="%scategory-%s.html">%s</a><span>%d</span></li>' % (root, slug(c), esc(c), n)
            for c, n in sorted(cats.items()))),
        w("About", "<p>%s covers trending news across every major American sport, "
                   "updated daily.</p>" % SITE),
    ])

def pager(n, pages, base):
    name = lambda i: base + (".html" if i == 1 else "-%d.html" % i)
    if pages == 1: return ""
    out = []
    if n > 1: out.append('<a href="%s">Previous</a>' % name(n - 1))
    for i in range(1, pages + 1):
        out.append('<span class="cur">%d</span>' % i if i == n else '<a href="%s">%d</a>' % (name(i), i))
    if n < pages: out.append('<a href="%s">Next</a>' % name(n + 1))
    return '<nav class="pager" aria-label="Pages">%s</nav>' % "".join(out)

def listing(posts, base, heading, home, tpl, header, footer):
    pages = max(1, math.ceil(len(posts) / PER_PAGE))
    for n in range(1, pages + 1):
        chunk = posts[(n - 1) * PER_PAGE: n * PER_PAGE]
        cards = "\n".join(card(p) for p in chunk) or '<p class="empty">No posts in this category yet.</p>'
        title = SITE + " - Trending US Sports News" if home and n == 1 else "%s - Page %d | %s" % (heading, n, SITE) if n > 1 else "%s | %s" % (heading, SITE)
        page = (tpl.replace("{{TITLE}}", esc(title)).replace("{{HEADING}}", esc(heading))
                .replace("{{HEADER}}", header).replace("{{FOOTER}}", footer)
                .replace("{{POSTS}}", cards).replace("{{PAGINATION}}", pager(n, pages, base))
                .replace("{{root}}", ""))
        (ROOT / (base + (".html" if n == 1 else "-%d.html" % n))).write_text(page, encoding="utf-8")

def main():
    hdr, ftr, tpl = read(TPL / "header.html"), read(TPL / "footer.html"), read(TPL / "listing.html")
    posts = load_posts()
    for f in list(ROOT.glob("index-*.html")) + list(ROOT.glob("category-*.html")):
        f.unlink()  # remove stale generated pages
    # home + category listings
    listing(posts, "index", "Latest sports news", True, tpl, hdr, ftr)
    for c in sorted(set(CATEGORIES) | {p["cat"] for p in posts}):
        listing([p for p in posts if p["cat"] == c], "category-" + slug(c), c + " news", False, tpl, hdr, ftr)
    # articles
    for p in posts:
        s = read(p["file"])
        s = inject(s, "HEADER", hdr.replace("{{root}}", "../"))
        s = inject(s, "FOOTER", ftr.replace("{{root}}", "../"))
        s = inject(s, "HERO", '<img class="hero" src="%s" alt="%s">' % (esc(url(p["thumb"], "../")), esc(p["title"])))
        s = inject(s, "META", '%s <time datetime="%s">%s</time>' % (
            tag(p, "../"), p["date"].strftime("%Y-%m-%d"), p["date"].strftime("%B %d, %Y")))
        s = inject(s, "SIDEBAR", sidebar(p, posts, "../"))
        p["file"].write_text(s, encoding="utf-8")
    # static pages
    for name in STATIC:
        f = ROOT / name
        if f.exists():
            s = inject(read(f), "HEADER", hdr.replace("{{root}}", ""))
            f.write_text(inject(s, "FOOTER", ftr.replace("{{root}}", "")), encoding="utf-8")
    print("Built %d article(s), %d home page(s)." % (len(posts), max(1, math.ceil(len(posts) / PER_PAGE))))

if __name__ == "__main__":
    main()