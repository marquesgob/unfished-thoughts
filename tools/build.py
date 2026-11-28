"""Static, portable GitHub Pages build. Run with python -m tools.build."""

import argparse
from datetime import date, datetime, timezone
from email.utils import format_datetime
from fnmatch import fnmatchcase
from html import escape, unescape
import json
import math
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import subprocess
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET

from PIL import Image

from .content import (ARTICLE_DIRS, Details, GOBY_IMAGE_PREFIX, LANGUAGES, ROOT, WORDS, excerpt,
                      goby_image_id, plain_text, post_images,
                      read_categories, read_json, read_posts, relative_root, render_markdown,
                      sections, valid_id, valid_image)
from .illustrations import Illustrations

TITLE = "Unfinished Thoughts..."
NAV = {
    "home": {"pt": "", "en": ""},
    "bookshelf": {"pt": "estante/", "en": "bookshelf/"},
    "fragments": {"pt": "fragmentos/", "en": "fragments/"},
    "random": {"pt": "acaso/", "en": "serendipity/"},
    "search": {"pt": "busca/", "en": "search/"},
}
MONTHS = {
    "pt": "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split(),
    "en": "January February March April May June July August September October November December".split(),
}
ASSET_FOLDERS = ("css", "js", "fonts", "images/ornaments", "images/tower")
ASSET_TYPES = {"css": {".css"}, "js": {".js"}, "fonts": {".woff2", ".txt"},
               "images/ornaments": {".svg"}, "images/tower": {".webp"}}
LOCAL_COMPONENTS = {
    ".git", ".local", ".venv", "venv", "env", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".tox", ".nox", "htmlcov", ".vscode", ".idea", ".vs",
    ".ds_store", "thumbs.db", "desktop.ini", ".env", ".envrc", ".netrc", ".git-credentials",
    ".npmrc", ".pypirc", ".secrets", "secrets", "secrets.json", "credentials.json", ".coverage",
}
LOCAL_PATTERNS = (
    ".env.*", ".coverage.*", "_site*", ".preview*", "*.py[cod]", "*.pem", "*.key", "*.p12",
    "*.pfx", "*.jks", "*.log", "*.tmp", "*.swp", "*.bak", "*.backup", "*.old", "*~",
    "*.sqlite*", "*.db", "*.db-*", "*.zip", "*.tgz", "*.tar.gz",
)
IMAGE_EXTENSIONS = {".avif", ".gif", ".jpeg", ".jpg", ".png", ".svg", ".webp"}
ARTICLE_TARGET = re.compile(
    r"(?:" + "|".join(f"{lang}/{page}" for lang, page in ARTICLE_DIRS.items())
    + r")/[a-z0-9]+(?:-[a-z0-9]+)*")
ANCHOR = re.compile(r'<a\b([^>]*\bhref="([^"]+)"[^>]*)>(.*?)</a>', re.S)
SECTION_ART = {"the-library": "display", "the-reader": "thumbs", "lost-in-the-depths": "display"}
ICONS = {
    "search": '<circle cx="10.8" cy="10.8" r="5.8"/><path d="m15 15 4 4"/>',
    "theme": '<circle cx="12" cy="12" r="3.8"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M19 5l-1.5 1.5m-11 11L5 19"/>',
    "audio": '<path d="M4 9v6h4l5 4V5L8 9H4Zm12 0a4 4 0 0 1 0 6m2-8a7 7 0 0 1 0 10"/>',
    "arrow": '<path d="M3 12h17m-6-6 6 6-6 6"/>',
    "book": '<path d="M12 6c-2-2-5-2.5-9-2v14c4-.5 7 0 9 2 2-2 5-2.5 9-2V4c-4-.5-7 0-9 2Zm0 0v14"/>',
    "feed": '<path d="M4 5a15 15 0 0 1 15 15M4 11a9 9 0 0 1 9 9"/><circle cx="5" cy="19" r="1"/>',
}


def icon(name):
    return (f'<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" '
            f'fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" '
            f'stroke-linejoin="round">{ICONS[name]}</svg>')


def put(output, name, content):
    path = output / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def tdate(value, language):
    parsed = date.fromisoformat(value)
    month = MONTHS[language][parsed.month - 1]
    if language == "pt":
        return f"{parsed.day} de {month} de {parsed.year}"
    return f"{month} {parsed.day}, {parsed.year}"


def time_tag(value, language):
    return f'<time datetime="{escape(value)}">{tdate(value, language)}</time>'


def nav_route(lang, page):
    return f"{lang}/{NAV[page][lang]}"


def display_title(post, fallback):
    return post.title or fallback


def text_data(post):
    rendered = render_markdown(post.body)
    text = plain_text(rendered)
    if not text:
        text = " ".join(alt for _, alt in Details(rendered).images if alt)
    return text


def cover(post, prefix):
    if not post.cover:
        return ""
    caption = f"<figcaption>{escape(post.cover_caption)}</figcaption>" if post.cover_caption else ""
    classes = ["entry-cover"]
    if post.cover_size or post.cover_align:
        classes += ["editorial-image", f"image-{post.cover_size or 'large'}", f"image-{post.cover_align or 'center'}"]
    loading = ' loading="lazy"' if goby_image_id(post.cover) else ""
    return (f'<figure class="{" ".join(classes)}"><img src="{escape(prefix + post.cover[1:])}" '
            f'alt="{escape(post.cover_alt)}"{loading} decoding="async">{caption}</figure>')


def metadata(post, language, labels, categories):
    values = [time_tag(post.date, language)] if post.date else []
    if post.category:
        values.append(escape(categories[post.category][language]))
    if post.format:
        values.append(escape(labels["formats"][post.format]))
    if post.body:
        minutes = max(1, math.ceil(len(WORDS.findall(text_data(post))) / 220))
        values.append(f'{minutes} {escape(labels["minute"])}')
    return f'<div class="entry-meta">{"".join(f"<span>{value}</span>" for value in values)}</div>'


def article(post, prefix, labels, categories, related=(), has_translation=None):
    legend = f'<p class="demo-label">{escape(labels["demo"])}</p>' if post.demo else ""
    title = f"<h1>{escape(post.title)}</h1>" if post.title else ""
    subtitle = f'<p class="entry-subtitle">{escape(post.subtitle)}</p>' if post.subtitle else ""
    maturity = (f'<span class="maturity">{escape(labels["maturity"][post.maturity])}</span>'
                if post.maturity else "")
    update = (f'<p class="updated">{escape(labels["updated"])} {time_tag(post.updated, post.lang)}</p>'
              if post.updated else "")
    signature = f'<p class="signature">{escape(post.signature)}</p>' if post.signature else ""
    no_translation = (f'<p class="translation-note">{escape(labels["noTranslation"])}</p>'
                      if has_translation is False else "")
    supplements = "".join(
        f'<section class="supplement"><h2>{escape(labels[key])}</h2>'
        f'{render_markdown(source, prefix, key, post.lang)}</section>'
        for key, source in sections(post).items() if key != "text" and source
    )
    connections = ""
    if related:
        connections = (f'<section class="connections"><h2>{escape(labels["related"])}</h2>'
                       f'<ol class="entries">{list_rows(related, prefix, labels)}</ol></section>')
    return f'''<article class="reading">
<header class="entry-heading">{metadata(post, post.lang, labels, categories)}
{title}{subtitle}{maturity}{legend}{update}</header>
{cover(post, prefix)}<div class="prose">{render_markdown(post.body, prefix, lang=post.lang)}{signature}{supplements}</div>
{connections}{no_translation}</article>'''


def list_rows(posts, prefix, labels):
    rows = []
    for post in posts:
        title = display_title(post, excerpt(text_data(post), 110) or labels["emptyExcerpt"])
        label = f'<span class="demo-label">{escape(labels["demo"])}</span>' if post.demo else ""
        rows.append(f'<li><a href="{prefix + post.route}">{escape(title)}{icon("arrow")}</a>'
                    f'<div class="row-meta">{time_tag(post.date, post.lang)}{label}</div></li>')
    return "".join(rows)


def glass(caption, detail, body="", extra=""):
    return (f'<header class="page-heading {extra}"><h1>{escape(caption)}</h1>'
            f'{f"<p>{escape(detail)}</p>" if detail else ""}{body}</header>')


def section_heading(title, artwork):
    heading = glass(title, "")
    return f'<div class="illustrated-heading">{heading}{artwork}</div>' if artwork else heading


def section_asset(key, size):
    return f"{GOBY_IMAGE_PREFIX[1:]}{size}/{key}.webp"


def section_illustration(output, key, prefix, alt, css):
    name = section_asset(key, SECTION_ART[key])
    source = output / name
    if not source.is_file():
        return ""
    with Image.open(source) as image:
        width, height = image.size
    return (f'<figure class="section-art {css}"><img src="{prefix + name}" width="{width}" '
            f'height="{height}" alt="{escape(alt)}" decoding="async"></figure>')


def lost_section(output, labels, prefix, home_url):
    illustration = section_illustration(output, "lost-in-the-depths", prefix, labels["lostArt"], "lost-art")
    return (f'<section class="lost">{glass(labels["notFound"], "")}{illustration}'
            f'<a class="text-link lost-return" href="{home_url}">{labels["notFoundHint"]}{icon("arrow")}</a></section>')


def audio_controls(prefix, labels, lang, audio):
    if not audio:
        return ""
    choices = "".join(f'<option value="{escape(prefix + item["file"])}" '
                      f'data-track="{item["id"]}">{escape(item[lang])}</option>' for item in audio)
    return f'''<details class="utility audio-menu" data-audio>
<summary aria-label="{labels["audio"]}" title="{labels["audio"]}">{icon("audio")}</summary>
<div class="popover">
<label>{labels["track"]}<select data-track>{choices}</select></label>
<label>{labels["volume"]}<input type="range" min="0" max="1" step=".05" data-volume></label>
<button type="button" data-toggle-audio data-play="{labels["play"]}" data-pause="{labels["pause"]}">{labels["play"]}</button>
<p role="status" data-audio-status data-error="{labels["audioError"]}"></p>
<audio preload="none" loop></audio></div></details>'''


def layout(route, lang, page, heading, body, translations, config, site_url="", alternate=""):
    prefix = relative_root(route)
    labels = translations[lang]
    other = "en" if lang == "pt" else "pt"
    switchover = alternate or (nav_route(other, page) if page in NAV else nav_route(other, "home"))
    options = "".join(f'<button type="button" data-theme-choice="{value}" aria-pressed="false">'
                      f'{labels[value]}</button>' for value in ("system", "light", "dark"))
    links = []
    for key in NAV:
        label = labels[key]
        current = ' aria-current="page"' if key == page else ""
        symbol = icon("search") if key == "search" else ""
        css = ' class="nav-search"' if key == "search" else ""
        links.append(f'<a href="{prefix + nav_route(lang, key)}"{current}{css}>{symbol}{label}</a>')
    robots = "" if config["indexable"] and page != "404" else '<meta name="robots" content="noindex, nofollow">'
    seo = ""
    if site_url and page != "404":
        seo = f'<link rel="canonical" href="{escape(site_url + "/" + route)}">'
        if alternate or page in NAV:
            seo += f'<link rel="alternate" hreflang="{LANGUAGES[other]}" href="{escape(site_url + "/" + switchover)}">'
    title = f"{heading} · {TITLE}" if heading else TITLE
    return f'''<!doctype html>
<html lang="{LANGUAGES[lang]}">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title><meta name="description" content="{labels["siteDescription"]}">{robots}{seo}
<link rel="icon" href="{prefix}assets/images/ornaments/compass.svg" type="image/svg+xml">
<link rel="stylesheet" href="{prefix}assets/css/site.css">
<link rel="alternate" type="application/rss+xml" title="{labels["feed"]}" href="{prefix}{lang}/rss.xml">
<script src="{prefix}assets/js/preferences.js"></script>
<script defer src="{prefix}assets/js/site.js"></script>
</head>
<body class="page-{page}">
<a class="skip" href="#main">{labels["skip"]}</a>
<header class="masthead"><div class="masthead-inner">
<a class="brand" href="{prefix}{lang}/"><img src="{prefix}assets/images/ornaments/compass.svg" alt="" width="32" height="32"><span>{TITLE}</span></a>
<nav class="navigation" aria-label="{labels["navigation"]}">{"".join(links)}</nav>
<div class="utilities">
<div class="languages" aria-label="{labels["language"]}" role="group">
<span aria-current="true">{lang.upper()}</span><span class="lang-divider" aria-hidden="true">/</span>
<a href="{prefix + switchover}" hreflang="{LANGUAGES[other]}" lang="{LANGUAGES[other]}" data-language="{other}">{other.upper()}</a>
</div>
<details class="utility theme-menu" data-theme-menu><summary aria-label="{labels["theme"]}" title="{labels["theme"]}">{icon("theme")}</summary><div class="popover">{options}</div></details>
{audio_controls(prefix, labels, lang, config["audio"])}
</div></div></header>
<main id="main" class="main" tabindex="-1">{body}</main>
<footer class="footer"><div class="footer-inner"><a class="footer-brand" href="{prefix}{lang}/"><span aria-hidden="true">✧</span> {TITLE}</a>
<a class="feed" href="{prefix}{lang}/rss.xml">{icon("feed")}{labels["feed"]}</a></div></footer>
</body></html>'''


def home(lang, labels, posts, categories, has_tower):
    prefix = "../"
    if has_tower:
        artwork = f'''<picture><source media="(max-width: 650px)" srcset="{prefix}assets/images/tower/tower-mobile.webp">
<img src="{prefix}assets/images/tower/tower.webp" width="1680" height="560" alt="{labels["tower"]}" fetchpriority="high"></picture>'''
    else:
        artwork = f'<div class="tower-placeholder" role="img" aria-label="{labels["illustration"]}"></div>'
    intro = f'''<section class="tower" aria-labelledby="site-title">{artwork}
<div class="tower-ink"><img src="{prefix}assets/images/ornaments/compass.svg" alt="" width="43" height="43">
<h1 id="site-title">{TITLE}</h1>
<div class="tower-rule" aria-hidden="true">✧</div></div></section>'''
    portrait = f'''<figure class="goby-plate"><img src="{prefix}assets/images/goby/goby-portrait.webp"
alt="{labels["goby"]}" width="360" height="480" decoding="async"><figcaption>{labels["fig"]}</figcaption></figure>'''
    if not posts:
        return f'{intro}<section class="empty-home"><p class="empty">{escape(labels["emptyHome"])}</p>{portrait}</section>'
    latest, *earlier = posts
    title = f"<h3>{escape(latest.title)}</h3>" if latest.title else ""
    subtitle = f'<p class="feature-subtitle">{escape(latest.subtitle)}</p>' if latest.subtitle else ""
    legend = f'<span class="demo-label">{labels["demo"]}</span>' if latest.demo else ""
    earlier_rows = (f'<ol class="entries">{list_rows(earlier[:3], prefix, labels)}</ol>' if earlier
                    else f'<p class="empty-note">{escape(labels["emptyEarlier"])}</p>')
    recent = (f'<aside class="recent"><h2>{labels["recent"]}</h2>{earlier_rows}'
              f'<a class="text-link" href="{prefix + nav_route(lang, "bookshelf")}">'
              f'{labels["archive"]}{icon("arrow")}</a></aside>')
    return f'''{intro}
<div class="home-writing">
<section class="featured"><h2 class="section-label">{icon("book")}{labels["latest"]}</h2>
<div class="featured-paper">
<div class="feature-text">
{metadata(latest, lang, labels, categories)}{legend}{title}{subtitle}
<p class="feature-excerpt">{escape(excerpt(text_data(latest), 235))}</p>
<a class="text-link" href="{prefix + latest.route}">{labels["read"]}{icon("arrow")}</a></div>
{portrait}
</div></section>{recent}</div>'''


def option(value, label):
    return f'<option value="{escape(value)}">{escape(label)}</option>'


def bookshelf(lang, labels, posts, categories, artwork):
    heading = section_heading(labels["bookshelf"], artwork)
    if not posts:
        return f'{heading}<p class="empty">{escape(labels["emptyBookshelf"])}</p>'
    tags = sorted({tag for post in posts for tag in post.tags}, key=str.casefold)
    filters = (
        ("category", [(key, items[lang]) for key, items in categories.items()]
         + [("_", labels["uncategorized"])]),
        ("tag", [(tag, tag) for tag in tags]),
        ("format", list(labels["formats"].items())),
        ("order", [(key, labels[key]) for key in ("topic", "newest", "oldest")]),
    )
    controls = ""
    for key, values in filters:
        options = option("", labels["all"]) if key != "order" else ""
        controls += (f'<label>{labels[key]}<select name="{key}">{options}'
                     f'{"".join(option(value, label) for value, label in values)}</select></label>')
    groups = []
    for key in [*categories, ""]:
        grouped = [post for post in posts if post.category == key]
        if grouped:
            label = categories[key][lang] if key else labels["uncategorized"]
            groups.append(f'<section class="chapter"><h2>{escape(label)}</h2>'
                          f'<ol class="entries">{list_rows(grouped, "../" * 2, labels)}</ol></section>')
    return f'''{heading}
<div class="filters" data-filters hidden>{controls}<button type="button" data-reset>{labels["reset"]}</button></div>
<p data-filter-status role="status" class="filter-status"></p>
<div class="chapters" data-bookshelf data-empty="{labels["noFilter"]}">{"".join(groups)}</div>
<script id="shelf-data" type="application/json">{json_text({
    "categories": [[key, value[lang]] for key, value in categories.items()] + [["_", labels["uncategorized"]]],
    "entries": [index_record(post, lang, labels, categories, False) for post in posts],
})}</script>'''


def index_record(post, lang, labels, categories, for_search=True):
    text = text_data(post)
    data = {
        "title": display_title(post, excerpt(text, 110) or labels["emptyExcerpt"]),
        "date": post.date, "dateLabel": tdate(post.date, lang), "url": "../../" + post.route,
        "category": post.category or "_", "tags": post.tags, "format": post.format,
        "demo": labels["demo"] if post.demo else "",
    }
    if for_search:
        supplemental_text = [plain_text(render_markdown(source)) for key, source in sections(post).items()
                             if key != "text" and source]
        data.update({"description": excerpt(text, 180), "terms": " ".join([
            post.title, post.subtitle, text, *supplemental_text, *post.tags, *post.keywords,
            categories[post.category][lang] if post.category else "",
        ])})
    return data


def fragments(labels, posts, artwork):
    entries = []
    for post in posts:
        if post.format != "fragment":
            continue
        prefix = "../../"
        title = f'<h2><a href="{prefix + post.route}">{escape(post.title)}</a></h2>' if post.title else ""
        demo = f'<span class="demo-label">{labels["demo"]}</span>' if post.demo else ""
        entries.append(f'<article class="fragment">{title}{cover(post, prefix)}<div class="prose">'
                       f'{render_markdown(post.body, prefix, post.id, post.lang)}</div>'
                       f'<footer><a aria-label="{labels["read"]}, {tdate(post.date, post.lang)}" '
                       f'href="{prefix + post.route}">{time_tag(post.date, post.lang)}</a>{demo}</footer></article>')
    notebook = "".join(entries) or f'<p class="notebook-empty">{escape(labels["emptyFragments"])}</p>'
    return f'{section_heading(labels["fragments"], artwork)}<div class="notebook">{notebook}</div>'


def search(labels, posts):
    if not posts:
        return glass(labels["search"], labels["emptySearch"])
    return f'''{glass(labels["search"], "")}
<div class="search-panel" data-search data-index="../search.json" data-empty="{labels["noResults"]}"
data-match="{labels["match"]}" data-matches="{labels["matches"]}" data-start="{labels["searchStart"]}"
data-error="{escape(labels["searchError"])}">
<label for="query">{labels["searchLabel"]}</label>
<div class="search-field">{icon("search")}<input id="query" type="search" placeholder="{labels["searchPlaceholder"]}"></div>
<p class="search-status" role="status" data-search-status>{labels["searchStart"]}</p>
<ol class="entries" data-results></ol></div><noscript><p>{labels["js"]}</p></noscript>'''


def serendipity(labels, posts):
    action = ""
    if posts:
        urls = json_text(["../../" + post.route for post in posts])
        action = (f'<a class="text-link" data-random href="../../{posts[0].route}">{labels["randomButton"]}{icon("arrow")}</a>'
                  f'<script id="random-data" type="application/json">{urls}</script>')
    detail = labels["randomIntro"] if posts else labels["emptyRandom"]
    return f'''<section class="serendipity"><img src="../../assets/images/ornaments/orbits.svg" width="146" height="146" alt="">
{glass(labels["random"], detail)}{action}</section>'''


def rss(lang, labels, posts, site_url):
    rss_root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss_root, "channel")
    for tag, value in {"title": TITLE, "link": f"{site_url}/{lang}/",
                       "description": labels["siteDescription"], "language": LANGUAGES[lang]}.items():
        ET.SubElement(channel, tag).text = value
    for post in posts:
        item = ET.SubElement(channel, "item")
        description = text_data(post)
        if post.demo:
            description = f'{labels["demo"]} · {description}'
        url = f"{site_url}/{post.route}"
        ET.SubElement(item, "title").text = display_title(post, excerpt(description, 100) or labels["emptyExcerpt"])
        ET.SubElement(item, "link").text = url
        ET.SubElement(item, "guid", isPermaLink="true").text = url
        ET.SubElement(item, "description").text = description
        ET.SubElement(item, "pubDate").text = format_datetime(
            datetime.fromisoformat(post.date).replace(tzinfo=timezone.utc), usegmt=True)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss_root, encoding="unicode")


def config_for(root):
    config = read_json(root / "_data/site.json")
    if set(config) != {"indexable", "audio"} or type(config["indexable"]) is not bool or not isinstance(config["audio"], list):
        raise ValueError("Configuração do site inválida.")
    seen = set()
    for item in config["audio"]:
        if not isinstance(item, dict) or set(item) != {"id", "file", "pt", "en"}:
            raise ValueError("Cada áudio precisa de id, file, pt e en.")
        file = item["file"]
        if (not valid_id(item["id"]) or item["id"] in seen
                or not all(isinstance(item[lang], str) and item[lang].strip() for lang in LANGUAGES)
                or not isinstance(file, str) or not file.startswith("assets/audio/")
                or len(PurePosixPath(file).parts) != 3 or not safe_audio(file)):
            raise ValueError("Faixa de áudio inválida.")
        verify_file(root, file)
        seen.add(item["id"])
    return config


def safe_audio(file):
    filename = PurePosixPath(file)
    return valid_id(filename.stem) and filename.suffix.lower() in {".ogg", ".mp3", ".m4a", ".wav", ".opus"}


def verify_file(root, name):
    path = root / name
    if (is_private(name) or not path.is_file() or not path.resolve().is_relative_to(root.resolve())
            or any(part.is_symlink() or part.is_junction() for part in (path, *path.parents)
                   if part != root and part.is_relative_to(root))):
        raise ValueError(f"Arquivo público ausente ou vinculado: {name}.")
    return path


def copy_assets(root, output, images, audio, illustrations):
    for folder in ASSET_FOLDERS:
        source = root / "assets" / folder
        if folder == "images/tower" and not source.exists():
            continue
        for path in source.iterdir():
            if path.is_file() and not path.name.startswith(".") and path.suffix.lower() in ASSET_TYPES[folder]:
                images.add(path.relative_to(root).as_posix())
    images.add("assets/images/goby/goby-portrait.webp")
    images.update(item["file"] for item in audio)
    for name in sorted(images):
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        key = goby_image_id("/" + name)
        source = illustrations.variant(key) if key else verify_file(root, name)
        shutil.copyfile(source, target)
    for key, size in SECTION_ART.items():
        if key in illustrations.sources:
            target = output / section_asset(key, size)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(illustrations.variant(key, size), target)


def remove_unavailable_article_links(output):
    def replace(match):
        _, url, label = match.groups()
        address = urlsplit(unescape(url))
        if address.scheme or address.netloc or not address.path:
            return match[0]
        target = posixpath.normpath(posixpath.join(filename.parent.as_posix(), unquote(address.path)))
        if ARTICLE_TARGET.fullmatch(target) and not (output / target / "index.html").exists():
            print(f"Link para publicação indisponível em {filename.as_posix()}: {target}")
            return label
        return match[0]

    for path in (*output.glob("*/texto/*/index.html"), *output.glob("*/writing/*/index.html"),
                 *output.glob("*/fragmentos/index.html"), *output.glob("*/fragments/index.html")):
        filename = path.relative_to(output)
        original = path.read_text(encoding="utf-8")
        updated = ANCHOR.sub(replace, original)
        if updated != original:
            put(output, filename, updated)


def check_links(output):
    html_files = {path.relative_to(output).as_posix(): Details(path.read_text(encoding="utf-8"))
                  for path in output.rglob("*.html")}
    for filename, document in html_files.items():
        for url in document.links:
            address = urlsplit(url)
            if address.scheme or address.netloc:
                continue
            path = unquote(address.path)
            if path:
                target = posixpath.normpath(posixpath.join(posixpath.dirname(filename), path))
                location = output / target
                if location.is_dir():
                    target = posixpath.join(target, "index.html")
                if target.startswith(("../", "/")) or not (output / target).is_file():
                    raise ValueError(f"Link local inválido em {filename}: {url}")
            else:
                target = filename
            if address.fragment and target in html_files and unquote(address.fragment) not in html_files[target].ids:
                raise ValueError(f"Âncora ausente em {filename}: {url}")


def landing(noindex, lost=""):
    # Root URLs can be auto-selected, but the root 404 can be served at any depth by Pages.
    meta = '<meta name="robots" content="noindex, nofollow">' if noindex or lost else ""
    body = (f'{lost}<p><a href="en/404.html" lang="en">English</a></p>' if lost else
            f'<h1>{TITLE}</h1><p><a href="pt/">Português</a> <span aria-hidden="true">✧</span> '
            f'<a href="en/" lang="en">English</a></p>')
    return f'''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="garden-action" content="{"404" if lost else "home"}">{meta}<title>{TITLE}</title>
<link rel="stylesheet" href="assets/css/site.css"><script defer src="assets/js/landing.js"></script></head>
<body class="landing"><main>{body}</main></body></html>'''


def assemble(root, output, site_url):
    config = config_for(root)
    translations = read_json(root / "_data/translations.json")
    categories = read_categories(root)
    posts = read_posts(root / "content", "published")
    by_id = {(post.lang, post.id): post for post in posts}
    ids = {post.id for post in posts}
    images = set()
    for post in posts:
        if post.category and post.category not in categories:
            raise ValueError(f"Assunto não cadastrado em {post.id}: {post.category}")
        images.update(path.lstrip("/") for path in post_images(post))
        # Save stable references even when their target is currently unpublished.
        if any(related not in ids for related in post.related):
            print(f"Relação sem texto público em {post.id}.")
    for path in images:
        if path.startswith("assets/images/posts/") and not valid_image("/" + path):
            raise ValueError(f"Endereço de imagem inválido: {path}.")
        parts = PurePosixPath(path)
        if (parts.suffix.lower() not in IMAGE_EXTENSIONS or is_private(path)
                or any(part.startswith(".") for part in parts.parts) or "\\" in path):
            raise ValueError(f"Endereço de imagem inválido: {path}.")
    copy_assets(root, output, images, config["audio"], Illustrations(root))
    put(output, ".nojekyll", "")
    put(output, "robots.txt", "User-agent: *\nAllow: /\n")
    put(output, "index.html", landing(not config["indexable"]))
    root404 = landing(True, lost_section(output, translations["pt"], "", "pt/"))
    if site_url:
        # Pages serves this document at the original request URL. Use the configured site base.
        root404 = root404.replace("<head>", f'<head><base href="{escape(site_url)}/">', 1)
    put(output, "404.html", root404)
    for lang in LANGUAGES:
        local = [post for post in posts if post.lang == lang]
        labels = translations[lang]
        pages = {
            "home": home(lang, labels, local, categories,
                         all((output / "assets/images/tower" / f"tower{suffix}.webp").is_file()
                             for suffix in ("", "-mobile"))),
            "bookshelf": bookshelf(lang, labels, local, categories, section_illustration(
                output, "the-library", "../../", labels["libraryArt"], "library-art")),
            "fragments": fragments(labels, local, section_illustration(
                output, "the-reader", "../../", "", "reader-art")),
            "random": serendipity(labels, local),
            "search": search(labels, local),
        }
        for page, body in pages.items():
            route = nav_route(lang, page)
            put(output, route + "index.html",
                layout(route, lang, page, labels[page] if page != "home" else "",
                       body, translations, config, site_url))
        lost = lost_section(output, labels, "../", "./")
        put(output, f"{lang}/404.html", layout(f"{lang}/", lang, "404", labels["notFound"],
                                              lost, translations, config))
        put(output, f"{lang}/search.json", json_text([index_record(post, lang, labels, categories) for post in local]))
        put(output, f"{lang}/rss.xml", rss(lang, labels, local, site_url or "http://127.0.0.1:8000"))
        other = "en" if lang == "pt" else "pt"
        for post in local:
            alternate = by_id.get((other, post.id))
            related = [by_id[(lang, key)] for key in dict.fromkeys(post.related) if (lang, key) in by_id]
            body = (f'<div class="back"><a href="{relative_root(post.route) + nav_route(lang, "bookshelf")}">← {labels["back"]}</a></div>'
                    + article(post, relative_root(post.route), labels, categories, related, bool(alternate)))
            put(output, post.route + "index.html", layout(
                post.route, lang, "post", post.title, body, translations, config, site_url,
                alternate.route if alternate else ""))
    remove_unavailable_article_links(output)
    check_links(output)
    return len(posts)


def is_private(path):
    return any(part in LOCAL_COMPONENTS or any(fnmatchcase(part, pattern) for pattern in LOCAL_PATTERNS)
               for part in PurePosixPath(path.lower()).parts)


def audit_tracked_paths(root):
    if not (root / ".git").exists():
        return
    try:
        result = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True)
    except FileNotFoundError:
        # GitHub Desktop may be installed without Git in PATH.
        return
    except subprocess.CalledProcessError as exc:
        raise ValueError("Não foi possível auditar o índice Git.") from exc
    if any(is_private(os.fsdecode(path)) for path in result.stdout.split(b"\0")):
        raise ValueError("Há arquivos privados ou locais no índice Git. Remova-os do versionamento antes de prosseguir.")


def build(root=ROOT, output=None, site_url=""):
    root = Path(root).resolve()
    audit_tracked_paths(root)
    output = Path(output or (root / "_site")).absolute()
    if output.is_symlink() or output.is_junction():
        raise ValueError("A saída do build deve ser uma pasta sem vínculos.")
    output = output.resolve()
    if output.parent != root or not re.fullmatch(r"(?:_site|\.preview)(?:-[a-z0-9-]+)?", output.name):
        raise ValueError("Use uma pasta de saída própria na raiz: _site… ou .preview…")
    site_url = site_url.rstrip("/")
    if site_url:
        parsed = urlsplit(site_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("SITE_URL deve ser o endereço completo do site, sem parâmetros.")
    staging = output.with_name(output.name + ".tmp")
    previous = output.with_name(output.name + ".previous")
    for path in (staging, previous):
        if path.is_symlink() or path.is_junction():
            raise ValueError("Pasta temporária do build vinculada.")
    if previous.exists() and not output.exists():
        previous.rename(output)
    for path in (staging, previous):
        if path.exists():
            shutil.rmtree(path)
    staging.mkdir()
    try:
        count = assemble(root, staging, site_url)
        if output.exists():
            output.rename(previous)
        try:
            staging.rename(output)
        except OSError:
            if previous.exists():
                previous.rename(output)
            raise
        if previous.exists():
            shutil.rmtree(previous)
        return count
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-url", default=os.environ.get("SITE_URL", ""))
    args = parser.parse_args()
    count = build(site_url=args.site_url)
    print(f"Build concluído: {count} versões públicas em _site.")


if __name__ == "__main__":
    main()

