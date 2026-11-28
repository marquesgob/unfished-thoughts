"""Open content format and shared Markdown rendering for the site and editor."""

from dataclasses import dataclass
from datetime import date
from html import escape, unescape
from html.parser import HTMLParser
import json
from pathlib import Path, PurePosixPath
import re
import tempfile

from latex2mathml.converter import convert
import markdown
import nh3

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = {"pt": "pt-BR", "en": "en"}
ARTICLE_DIRS = {"pt": "texto", "en": "writing"}
FORMATS = ("reflection", "essay", "letter", "fragment", "question", "note", "hypothesis", "journal")
MATURITY = ("sketch", "making", "matured", "revisited")
IDENTIFIER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.ASCII)
IMAGE_NAME = re.compile(r"[a-z0-9][a-z0-9-]*\.(?:webp|png|jpe?g|gif|avif)", re.ASCII)
GOBY_IMAGE_PREFIX = "/assets/images/goby/illustrations/"
IMAGE_SIZES = ("small", "medium", "large")
IMAGE_ALIGNMENTS = ("start", "center", "end")
TEXT_FIELDS = ("title", "subtitle", "category", "format", "maturity", "date", "updated",
               "cover", "cover_alt", "cover_caption", "cover_size", "cover_align",
               "signature", "links_note", "history", "references")
LIST_FIELDS = ("tags", "keywords", "related")
POST_FIELDS = {"id", "lang", "status", "demo", *TEXT_FIELDS, *LIST_FIELDS}

TAGS = set(nh3.ALLOWED_TAGS) | {"figure", "figcaption", "sup", "section", "div", "span", "caption",
                              "col", "colgroup", "details", "summary", "cite", "kbd", "mark"}
ATTRS = {"*": {"class", "id", "lang"},
         "a": {"href", "title", "aria-label"}, "img": {"src", "alt", "title", "loading", "decoding"},
         "th": {"align", "scope", "colspan", "rowspan"}, "td": {"align", "colspan", "rowspan"},
         "ol": {"start"}, "details": {"open"}}
MATH = re.compile(r'<(span|div) class="arithmatex">(.*?)</\1>', re.S)
WORDS = re.compile(r"[^\W_]+(?:[-’'][^\W_]+)*", re.UNICODE)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temporary = Path(tmp.name)
        tmp.write(data)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path, data):
    atomic_write(path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def valid_id(value):
    return isinstance(value, str) and len(value) <= 84 and bool(IDENTIFIER.fullmatch(value))


def valid_image(value):
    prefix = "/assets/images/posts/"
    return value.startswith(prefix) and bool(IMAGE_NAME.fullmatch(value[len(prefix):]))


def goby_image_id(value):
    if value.startswith(GOBY_IMAGE_PREFIX) and value.endswith(".webp"):
        key = value[len(GOBY_IMAGE_PREFIX):-5]
        if valid_id(key):
            return key
    return None


def validate_post(meta, body, expected_status):
    if not isinstance(meta, dict) or set(meta) - POST_FIELDS:
        raise ValueError("Metadados desconhecidos ou inválidos.")
    if not valid_id(meta.get("id")) or meta.get("lang") not in LANGUAGES:
        raise ValueError("Identificador ou idioma inválido.")
    if meta.get("status") != expected_status:
        raise ValueError("Estado incompatível com a pasta da publicação.")
    if not isinstance(body, str):
        raise ValueError("O corpo deve ser texto.")
    for field in TEXT_FIELDS:
        if not isinstance(meta.get(field, ""), str):
            raise ValueError(f"Campo de texto inválido: {field}.")
    for field in LIST_FIELDS:
        values = meta.get(field, [])
        if not isinstance(values, list) or any(not isinstance(value, str) or not value.strip() for value in values):
            raise ValueError(f"Lista inválida: {field}.")
    for field, choices in (("format", FORMATS), ("maturity", MATURITY),
                           ("cover_size", IMAGE_SIZES), ("cover_align", IMAGE_ALIGNMENTS)):
        if meta.get(field) and meta[field] not in choices:
            raise ValueError(f"Valor inválido: {field}.")
    if meta.get("category") and not valid_id(meta["category"]):
        raise ValueError("Identificador de assunto inválido.")
    for field in ("date", "updated"):
        if meta.get(field):
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", meta[field]):
                raise ValueError("Use a data no formato AAAA-MM-DD.")
            date.fromisoformat(meta[field])
    if meta.get("updated") and meta.get("date") and meta["updated"] < meta["date"]:
        raise ValueError("A atualização deve ocorrer na data de publicação ou depois.")
    cover = meta.get("cover", "")
    if cover and (not (valid_image(cover) or goby_image_id(cover)) or not meta.get("cover_alt", "").strip()):
        raise ValueError("Selecione uma capa local com texto alternativo.")
    if any(not valid_id(value) or value == meta["id"] for value in meta.get("related", [])):
        raise ValueError("Use identificadores de outros textos nas relações.")
    if not isinstance(meta.get("demo", False), bool):
        raise ValueError("O indicador de demonstração deve ser booleano.")
    if expected_status == "published" and (not body.strip() or not meta.get("date")):
        raise ValueError("Preencha a data e o texto para publicar.")


@dataclass
class Post:
    meta: dict
    body: str

    def __getattr__(self, key):
        if key in LIST_FIELDS:
            return self.meta.get(key, [])
        if key in POST_FIELDS:
            return self.meta.get(key, "")
        raise AttributeError(key)

    @property
    def route(self):
        return f"{self.lang}/{ARTICLE_DIRS[self.lang]}/{self.id}/"


def read_post(path, status):
    return parse_post(path.read_text(encoding="utf-8-sig"), path, status)


def parse_post(source, path, status):
    pieces = source.split("---\n", 2)
    if len(pieces) != 3 or pieces[0]:
        raise ValueError(f"Cabeçalho inválido: {path.name}")
    meta, body = json.loads(pieces[1]), pieces[2].lstrip("\n")
    validate_post(meta, body, status)
    if path.stem != meta["id"] or path.parent.name != meta["lang"]:
        raise ValueError(f"Arquivo e metadados divergem: {path.name}.")
    return Post(meta, body)


def write_post(directory, post):
    data = f"---\n{json.dumps(post.meta, ensure_ascii=False, indent=2)}\n---\n\n{post.body.rstrip()}\n"
    atomic_write(directory / post.lang / f"{post.id}.md", data.encode())


def read_posts(directory, status):
    if not directory.exists():
        return []
    if directory.is_symlink() or directory.is_junction():
        raise ValueError(f"Pasta de conteúdo vinculada: {directory.name}.")
    posts = []
    for path in sorted(directory.rglob("*")):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"Vínculo na pasta de conteúdo: {path.name}.")
        if path.is_dir() and path.parent == directory and path.name in LANGUAGES:
            continue
        if path.is_file() and path.suffix == ".md" and path.parent.parent == directory:
            posts.append(read_post(path, status))
        else:
            raise ValueError(f"Arquivo inesperado na pasta de conteúdo: {path.name}.")
    return sorted(posts, key=lambda post: (post.date, post.id), reverse=True)


def read_categories(root=ROOT):
    data = read_json(root / "_data/categories.json")
    if not isinstance(data, dict) or any(
        not valid_id(key) or not isinstance(labels, dict) or set(labels) != set(LANGUAGES)
        or any(not isinstance(label, str) or not label.strip() for label in labels.values())
        for key, labels in data.items()
    ):
        raise ValueError("Cada assunto precisa de identificador e dos rótulos em PT e EN.")
    return data


def relative_root(route):
    return "../" * len(PurePosixPath(route).parts)


def rewrite_url(value, prefix):
    if not prefix or not value.startswith("/") or value.startswith("//"):
        return value
    return prefix + value[1:]


def displayed_math(match):
    tag, source = match.groups()
    tex = unescape(source)
    display = "block" if tag == "div" else "inline"
    try:
        math = convert(tex[2:-2], display=display)
    except (ValueError, KeyError, IndexError, RecursionError, StopIteration):
        return f"<code>{escape(tex)}</code>"
    # The converter creates MathML. Re-sanitize it before insertion.
    return nh3.clean(math, tags={"math", "mrow", "mi", "mn", "mo", "mtext", "mfrac", "msqrt",
                                 "mroot", "msub", "msup", "msubsup", "munderover", "munder",
                                 "mover", "mtable", "mtr", "mtd", "mspace", "mstyle",
                                 "menclose", "mpadded", "mphantom", "mmultiscripts", "mprescripts"},
                     attributes={"*": {"xmlns", "display", "stretchy", "mathvariant", "width",
                                        "height", "depth", "lspace", "rspace", "rowalign",
                                        "columnalign", "notation", "accent", "accentunder"}})


def render_markdown(source, prefix="", section="text", lang="pt"):
    footnote = "Voltar à chamada da nota {} no texto" if lang == "pt" else "Jump back to footnote {} in the text"
    html = markdown.markdown(
        source,
        extensions=["extra", "pymdownx.arithmatex"],
        extension_configs={"pymdownx.arithmatex": {"generic": True},
                           "extra": {"footnotes": {"BACKLINK_TITLE": footnote}}},
        output_format="html",
    )

    def filter_attr(tag, attribute, value):
        if attribute in {"src", "href"}:
            return rewrite_url(value, prefix)
        if attribute == "id" and value.startswith(("fn:", "fnref")):
            return f"{section}-{value}"
        return value

    html = re.sub(r'href="#(fn:|fnref)', rf'href="#{section}-\1', html)
    cleaned = nh3.clean(html, tags=TAGS, attributes=ATTRS, attribute_filter=filter_attr,
                        url_schemes={"https", "http", "mailto"}, link_rel=None)
    cleaned = MATH.sub(displayed_math, cleaned)
    cleaned = re.sub(r"<table>", '<div class="table-scroll" tabindex="0"><table>', cleaned)
    return cleaned.replace("</table>", "</table></div>")


class Details(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.text = []
        self.images = []
        self.links = []
        self.ids = set()
        self.feed(html)

    def handle_data(self, data):
        if data.strip():
            self.text.append(data)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        if tag == "img":
            self.images.append((attrs.get("src", ""), attrs.get("alt")))
        if tag in {"a", "link", "script", "source", "img", "audio"}:
            for attr in ("href", "src"):
                if attrs.get(attr):
                    self.links.append(attrs[attr])
            for item in attrs.get("srcset", "").split(","):
                if item.strip():
                    self.links.append(item.strip().split()[0])


def sections(post):
    return {"text": post.body, "later": post.links_note, "history": post.history,
            "references": post.references}


def post_images(post):
    images = {post.cover} if post.cover else set()
    for name, source in sections(post).items():
        for src, alt in Details(render_markdown(source, section=name)).images:
            if not src or not alt or not alt.strip():
                raise ValueError(f"Adicione texto alternativo e endereço a cada imagem ({post.id}).")
            if src.startswith("/assets/images/"):
                images.add(src)
            elif not src.startswith("https://"):
                raise ValueError(f"Use uma imagem local ou um endereço HTTPS ({post.id}).")
    return images


def plain_text(html):
    return " ".join(" ".join(Details(html).text).split())


def excerpt(text, limit=200):
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"

