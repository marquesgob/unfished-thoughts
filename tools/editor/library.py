"""Local editorial storage. Private work and upload originals live under .local."""

from datetime import date
import hashlib
from io import BytesIO
import os
from pathlib import Path
import re
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

from tools.build import build, config_for
from tools.content import (LANGUAGES, ROOT, Post, atomic_write, post_images, read_categories,
                           read_json, read_post, read_posts, valid_id, valid_image, validate_post,
                           write_json, write_post)

IMAGE_LIMIT = 18 * 1024 * 1024
IMAGE_TYPES = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif", "AVIF": "avif"}
Image.MAX_IMAGE_PIXELS = 35_000_000


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


class Library:
    def __init__(self, root=ROOT):
        self.root = Path(root).resolve()
        self.local = self.root / ".local"
        self.drafts = self.local / "drafts"
        self.publications = self.root / "content"
        self.media = self.local / "media"
        self.originals = self.local / "originals"
        self.post_images = self.root / "assets/images/posts"
        self.categories_file = self.root / "_data/categories.json"
        self.private_categories = self.local / "categories.json"
        self.site = self.root / "_site"

    def trusted(self, path):
        if any(part.is_symlink() or part.is_junction() for part in (path, *path.parents)
               if part != self.root and part.is_relative_to(self.root)):
            raise ValueError("Remova o vínculo de pasta ou arquivo antes de gravar.")
        return path

    def path(self, directory, identifier, lang):
        if not valid_id(identifier) or lang not in LANGUAGES:
            raise ValueError("Selecione uma versão válida.")
        return self.trusted(directory / lang / f"{identifier}.md")

    def categories(self):
        public = read_categories(self.root)
        private_file = self.trusted(self.private_categories)
        private = read_json(private_file) if private_file.exists() else {}
        return {**private, **public}

    def listing(self):
        public = read_posts(self.trusted(self.publications), "published")
        drafts = read_posts(self.trusted(self.drafts), "draft")
        published_keys = {(post.id, post.lang) for post in public}
        draft_keys = {(post.id, post.lang) for post in drafts}
        records = {
            (post.id, post.lang): {"id": post.id, "lang": post.lang, "title": post.title,
                                   "date": post.date, "published": (post.id, post.lang) in published_keys,
                                   "draft": (post.id, post.lang) in draft_keys}
            for post in [*public, *drafts]
        }
        return {"posts": sorted(records.values(), key=lambda post: (post["date"], post["id"], post["lang"]),
                                reverse=True),
                "categories": self.categories()}

    def get(self, identifier, lang):
        draft = self.path(self.drafts, identifier, lang)
        public = self.path(self.publications, identifier, lang)
        path = draft if draft.is_file() else public
        if path.is_file():
            post = read_post(path, "draft" if path == draft else "published")
        else:
            post = Post({"id": identifier, "lang": lang, "date": date.today().isoformat()}, "")
        return {"meta": post.meta, "body": post.body,
                "revision": digest(path), "draft": draft.is_file(), "published": public.is_file()}

    def new(self, lang, identifier=None, source=None):
        identifier = identifier or uuid4().hex[:14]
        if self.get(identifier, lang)["revision"]:
            raise ValueError("Já existe uma versão neste idioma.")
        meta = {"id": identifier, "lang": lang, "status": "draft", "date": date.today().isoformat()}
        body = ""
        if source:
            existing = self.get(source, lang)
            if not existing["revision"]:
                raise ValueError("Publicação de origem ausente.")
            meta = {**existing["meta"], **meta}
            meta.pop("updated", None)
            meta.pop("history", None)
            body = existing["body"]
        return self.save(meta, body, "")

    def save(self, meta, body, revision):
        if not isinstance(meta, dict):
            raise ValueError("Metadados inválidos.")
        meta = {**meta, "status": "draft"}
        validate_post(meta, body, "draft")
        if meta.get("category") and meta["category"] not in self.categories():
            raise ValueError("Escolha um assunto cadastrado.")
        identifier, lang = meta["id"], meta["lang"]
        if self.get(identifier, lang)["revision"] != revision:
            raise ValueError("A versão foi alterada em outra janela. Reabra o texto antes de salvar.")
        self.path(self.drafts, identifier, lang)
        write_post(self.drafts, Post(meta, body))
        return self.get(identifier, lang)

    def add_category(self, identifier, pt, en):
        if not valid_id(identifier) or not isinstance(pt, str) or not isinstance(en, str) or not pt.strip() or not en.strip():
            raise ValueError("Informe um identificador em minúsculas e os dois nomes do assunto.")
        if identifier in self.categories():
            raise ValueError("Já existe um assunto com esse identificador.")
        path = self.trusted(self.private_categories)
        data = read_json(path) if path.exists() else {}
        data[identifier] = {"pt": pt.strip(), "en": en.strip()}
        write_json(path, data)
        return self.categories()

    def upload(self, raw, optimize=True, preserve=False):
        if len(raw) > IMAGE_LIMIT:
            raise ValueError("Use uma imagem com até 18 MB.")
        try:
            with Image.open(BytesIO(raw)) as original:
                extension = IMAGE_TYPES.get(original.format)
                if not extension:
                    raise ValueError("Use JPEG, PNG, WebP, GIF ou AVIF.")
                if getattr(original, "is_animated", False):
                    raise ValueError("Selecione uma imagem estática. GIFs animados precisam de tratamento manual.")
                image = ImageOps.exif_transpose(original)
                image = image.convert("RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB")
                image.info.clear()
                if optimize:
                    image.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
                out = BytesIO()
                image.save(out, format="WEBP", method=5, quality=86, lossless=not optimize)
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
            raise ValueError("A imagem é inválida, corrompida ou grande demais.") from exc
        if len(out.getbuffer()) > IMAGE_LIMIT:
            raise ValueError("Use a opção de otimização para reduzir a imagem.")
        identifier = "img-" + uuid4().hex
        if preserve:
            atomic_write(self.trusted(self.originals / f"{identifier}.{extension}"), raw)
        atomic_write(self.trusted(self.media / f"{identifier}.webp"), out.getvalue())
        return {"path": f"/assets/images/posts/{identifier}.webp"}

    def validate(self):
        self.trusted(self.site)
        url = os.environ.get("SITE_URL", "")
        return build(self.root, self.site, url)

    def set_indexing(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Preferência de indexação inválida.")
        path = self.trusted(self.root / "_data/site.json")
        config = config_for(self.root)
        config["indexable"] = enabled
        write_json(path, config)

    def publish(self, identifier, lang, revision):
        current = self.get(identifier, lang)
        if not current["revision"] or current["revision"] != revision:
            raise ValueError("Salve ou reabra a versão antes de publicar.")
        meta = {**current["meta"], "status": "published"}
        public_path = self.path(self.publications, identifier, lang)
        previous = read_post(public_path, "published") if current["published"] else None
        if previous and current["draft"]:
            if not meta.get("updated") or meta["updated"] == previous.updated:
                meta["updated"] = max(date.today().isoformat(), meta.get("date", ""), previous.updated)
        post = Post(meta, current["body"])
        validate_post(post.meta, post.body, "published")
        draft_path = self.path(self.drafts, identifier, lang)
        category = post.category
        public_categories = read_categories(self.root)
        originals = {}

        def remember(path):
            self.trusted(path)
            originals.setdefault(path, path.read_bytes() if path.is_file() else None)

        try:
            if category and category not in public_categories:
                remember(self.categories_file)
                public_categories[category] = self.categories()[category]
                write_json(self.categories_file, public_categories)
            for src in post_images(post):
                if not valid_image(src):
                    continue
                name = src.rsplit("/", 1)[1]
                public = self.trusted(self.post_images / name)
                if not public.exists():
                    private = self.trusted(self.media / name)
                    if not private.is_file():
                        raise ValueError(f"Imagem ausente: {name}.")
                    remember(public)
                    atomic_write(public, private.read_bytes())
            remember(public_path)
            write_post(self.publications, post)
            if previous:
                self.remove_unused_media(post_images(previous), originals)
            self.validate()
        except Exception:
            self.rollback(originals)
            raise
        draft_path.unlink(missing_ok=True)
        return self.get(identifier, lang)

    def remove(self, identifier, lang, revision, keep_draft):
        current = self.get(identifier, lang)
        if not current["revision"] or current["revision"] != revision:
            raise ValueError("A versão mudou. Reabra o texto e tente novamente.")
        draft = self.path(self.drafts, identifier, lang)
        public = self.path(self.publications, identifier, lang)
        paths = {path: path.read_bytes() if path.exists() else None for path in (draft, public)}
        try:
            if keep_draft:
                write_post(self.drafts, Post({**current["meta"], "status": "draft"}, current["body"]))
            else:
                draft.unlink(missing_ok=True)
            if public.exists():
                old = read_post(public, "published")
                public.unlink()
                self.remove_unused_media(post_images(old), paths)
                self.validate()
        except Exception:
            self.rollback(paths)
            raise
        return self.get(identifier, lang) if keep_draft else None

    def remove_unused_media(self, candidates, rollback):
        if not candidates:
            return
        still_used = set().union(*(post_images(post) for post in read_posts(self.publications, "published")))
        for src in candidates - still_used:
            if not valid_image(src):
                continue
            name = src.rsplit("/", 1)[-1]
            if not re.fullmatch(r"img-[0-9a-f]{32}\.webp", name):
                continue
            image = self.trusted(self.post_images / name)
            if image.is_file():
                original = image.read_bytes()
                rollback.setdefault(image, original)
                private = self.trusted(self.media / name)
                if not private.exists():
                    atomic_write(private, original)
                image.unlink()

    @staticmethod
    def rollback(paths):
        for path, content in paths.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write(path, content)

