"""Discover Goby's original artwork and generate reusable WebP derivatives."""

from hashlib import sha256
from io import BytesIO
import re
import unicodedata

from PIL import Image, ImageOps, __version__ as PILLOW_VERSION

from .content import GOBY_IMAGE_PREFIX, atomic_write, read_json, valid_id, write_json

CATEGORIES = ("Cenários", "Gravuras", "Cotidiano", "Reflexões", "Ciência", "Magia", "Oceano", "Ornamentos")
FORMATS = (".webp", ".png", ".jpg", ".jpeg", ".avif", ".gif")
REFERENCE_FILES = ("reference.webp", "3x4_goby.png", "3x4_goby.jpg", "goby-portrait.webp")
META_LIMITS = {"title": 100, "description": 450, "alt": 250, "alt_en": 250}
VARIANT_LIMITS = {"thumbs": ((320, 240), 84), "display": ((900, 700), 88), "web": ((1800, 1800), 89)}


def illustration_id(stem):
    folded = stem.casefold()
    if valid_id(folded):
        return folded
    ascii_stem = unicodedata.normalize("NFKD", folded).encode("ascii", "ignore").decode()
    label = re.sub(r"[^a-z0-9]+", "-", ascii_stem).strip("-")[:64].rstrip("-") or "goby"
    suffix = sha256(folded.encode()).hexdigest()[:12]
    return f"{label}-{suffix}"


class Illustrations:
    def __init__(self, root):
        self.root = root
        self.folder = root / "assets/images/goby"
        self.cache = root / ".local/goby"
        self.metadata = root / "_data/illustrations.json"
        self.sources = self.discover()

    def checked(self, path):
        if any(part.is_symlink() or part.is_junction() for part in (path, *path.parents)
               if part != self.root and part.is_relative_to(self.root)):
            raise ValueError(f"Não é possível usar ilustrações por meio de vínculos ({path.name}).")
        return path

    def discover(self):
        folder = self.checked(self.folder)
        if not folder.is_dir():
            return {}
        files = {path.name.casefold(): path for path in sorted(folder.iterdir())
                 if not path.name.startswith(".") and not path.is_symlink()
                 and path.suffix.lower() in FORMATS and path.is_file()}
        sources = {}
        for name in REFERENCE_FILES:
            if name in files:
                sources["reference"] = files[name]
                break
        for name, path in sorted(files.items(), key=lambda entry: FORMATS.index(entry[1].suffix.lower())):
            if name in REFERENCE_FILES:
                continue
            key = illustration_id(path.stem)
            sources.setdefault(key, path)
        return sources

    def entries(self):
        path = self.checked(self.metadata)
        descriptions = read_json(path) if path.is_file() else {}
        if not isinstance(descriptions, dict) or any(
            not isinstance(fields, dict) or any(not isinstance(value, str) for value in fields.values())
            for fields in descriptions.values()
        ):
            raise ValueError("Os metadados das ilustrações precisam ser um objeto JSON.")
        return descriptions

    def listing(self):
        descriptions = self.entries()
        records = []
        for key, source in self.sources.items():
            fields = descriptions.get(key, {})
            title = re.sub(r"[-_]+", " ", source.stem).strip().capitalize() or source.stem
            records.append({
                "id": key, "file": source.name, "title": fields.get("title") or title,
                "description": fields.get("description", ""), "alt": fields.get("alt", ""),
                "alt_en": fields.get("alt_en", ""), "category": fields.get("category", ""),
                "image": f"{GOBY_IMAGE_PREFIX}{key}.webp",
                "preview": f"{GOBY_IMAGE_PREFIX}display/{key}.webp",
                "thumbnail": f"{GOBY_IMAGE_PREFIX}thumbs/{key}.webp",
            })
        return {"categories": list(CATEGORIES), "items": sorted(records, key=lambda item: item["title"].casefold())}

    def edit(self, key, values):
        if key not in self.sources or not isinstance(values, dict):
            raise ValueError("Selecione uma ilustração da galeria.")
        fields = {}
        for field, max_length in META_LIMITS.items():
            value = values.get(field, "")
            if not isinstance(value, str) or len(value.strip()) > max_length:
                raise ValueError("Um campo dos metadados ultrapassa o limite.")
            fields[field] = value.strip()
        category = values.get("category", "")
        if category and category not in CATEGORIES:
            raise ValueError("Selecione uma categoria da galeria.")
        fields["category"] = category
        descriptions = self.entries()
        descriptions[key] = {name: value for name, value in fields.items() if value}
        write_json(self.metadata, descriptions)
        return self.listing()

    def variant(self, key, size="web"):
        if key not in self.sources:
            raise ValueError(f"Ilustração ausente: {key}.")
        source = self.checked(self.sources[key])
        stat = source.stat()
        version = sha256(f"{source.name}:{stat.st_size}:{stat.st_mtime_ns}:{PILLOW_VERSION}:1".encode()).hexdigest()[:16]
        dimensions, quality = VARIANT_LIMITS[size]
        target = self.checked(self.cache / f"{key}-{version}-{size}.webp")
        if target.is_file():
            return target
        try:
            with Image.open(source) as image:
                if image.width * image.height > 35_000_000:
                    raise ValueError("Use uma imagem com até 35 megapixels.")
                oriented = ImageOps.exif_transpose(image)
                has_alpha = "A" in oriented.getbands() or "transparency" in oriented.info
                frame = oriented.convert("RGBA" if has_alpha else "RGB")
                frame.thumbnail(dimensions, Image.Resampling.LANCZOS)
                frame.info.clear()
                data = BytesIO()
                frame.save(data, "WEBP", quality=quality, method=5)
        except (OSError, Image.DecompressionBombError) as exc:
            raise ValueError(f"Não foi possível ler a ilustração {source.name}.") from exc
        atomic_write(target, data.getvalue())
        return target

