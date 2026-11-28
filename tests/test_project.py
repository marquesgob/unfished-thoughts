from html import unescape
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave
import xml.etree.ElementTree as ET

from PIL import Image

from tools.build import build, is_private
from tools.content import ROOT, Post, read_json, render_markdown, write_json, write_post
from tools.editor.gitflow import Git, publishable
from tools.editor.library import Library
from tools.illustrations import Illustrations, REFERENCE_FILES


def fixture(root):
    for directory in ("_data", "assets", "tools/editor"):
        shutil.copytree(ROOT / directory, root / directory,
                        ignore=shutil.ignore_patterns("__pycache__"))
    samples = [
        ("pt", "qa-reflexao", "2026-11-16", {"title": "Reflexão de teste", "category": "filosofia",
         "format": "reflection", "updated": "2026-11-17", "history": "Revisão de teste.",
         "links_note": "Nota para verificar o rodapé.", "related": ["qa-carta"]},
         "Leia [uma carta](/pt/texto/qa-carta/) relacionada."),
        ("pt", "qa-carta", "2026-11-15", {"title": "Carta de teste", "format": "letter"}, "Texto auxiliar."),
        ("pt", "qa-fragmento", "2026-11-14", {"format": "fragment", "maturity": "sketch"}, "Uma frase no caderno."),
        ("pt", "qa-formatos", "2026-11-13", {"title": "Formatação de teste", "references": "Fonte de teste."},
         "Uma nota.[^amostra]\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n$x^2$\n\n[^amostra]: Exemplo."),
        ("en", "qa-reflexao", "2026-11-16", {"title": "Reflection fixture", "category": "filosofia",
         "tags": ["attention"], "keywords": ["unfinished"]}, "Sample search text."),
        ("en", "qa-carta", "2026-11-15", {"title": "Letter fixture", "format": "letter"}, "Test letter."),
        ("en", "qa-notebook", "2026-11-14", {"title": "Notebook fixture", "format": "fragment"}, "Test fragment."),
    ]
    for lang, identifier, published, metadata, body in samples:
        write_post(root / "content", Post({
            "id": identifier, "lang": lang, "status": "published", "date": published, **metadata,
        }, body))


class ProjectTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        fixture(self.root)
        self.lib = Library(self.root)

    def html(self, public):
        return (self.root / "_site" / public / "index.html").read_text(encoding="utf-8")

    def test_pages_feeds_and_project_subpath(self):
        base = "https://example.github.io/unfished-thoughts"
        self.assertEqual(build(self.root, site_url=base), 7)
        pt = self.html("pt")
        self.assertIn("Unfinished Thoughts...", pt)
        self.assertIn('content="noindex, nofollow"', pt)
        self.assertIn("../assets/images/tower/tower-mobile.webp", pt)
        self.assertIn("../assets/images/goby/goby-portrait.webp", pt)
        self.assertNotIn("data-audio>", pt)
        en = self.html("en")
        self.assertIn("The Bookshelf", en)
        self.assertIn(base + "/en/", en)
        self.assertTrue((self.root / "_site/.nojekyll").is_file())
        self.assertFalse((self.root / "_site/assets/images/goby/3x4_goby.png").exists())
        self.assertFalse((self.root / "_site/tools").exists())
        feeds = {
            lang: ET.parse(self.root / "_site" / lang / "rss.xml").getroot().find("channel")
            for lang in ("pt", "en")
        }
        self.assertEqual(feeds["pt"].findtext("language"), "pt-BR")
        self.assertEqual(len(feeds["en"].findall("item")), 3)
        self.assertTrue(all(item.findtext("link").startswith(base + "/pt/") for item in feeds["pt"].findall("item")))
        en_index = json.loads((self.root / "_site/en/search.json").read_text(encoding="utf-8"))
        self.assertTrue(all(entry["url"].startswith("../../en/") for entry in en_index))
        self.assertIn("unfinished", en_index[0]["terms"])
        self.assertIn("Philosophy", en_index[0]["terms"])
        self.assertIn("attention", en_index[0]["terms"])

    def test_untitled_translated_and_later_notes(self):
        build(self.root)
        paired = self.html("pt/texto/qa-reflexao")
        self.assertIn('../../../en/writing/qa-reflexao/', paired)
        self.assertIn("Outras divagações", paired)
        self.assertIn("Notas posteriores", paired)
        self.assertIn("Histórico editorial", paired)
        titleless = self.html("pt/texto/qa-fragmento")
        self.assertNotIn("<h1>", titleless)
        self.assertIn("Este texto está disponível em português.", titleless)
        self.assertIn("Rascunho", titleless)
        self.assertIn("Uma frase no caderno.", self.html("pt/fragmentos"))
        markup = self.html("pt/texto/qa-formatos")
        self.assertIn('<div class="table-scroll"', markup)
        self.assertIn("<math", markup)
        self.assertIn('href="#text-fn:amostra"', markup)
        self.assertIn("Referências", markup)

    def test_single_portuguese_entry_and_empty_english_edition(self):
        for path in (self.root / "content").rglob("*.md"):
            path.unlink()
        post = Post({"id": "qa-unica", "lang": "pt", "status": "published", "date": "2026-11-28",
                     "title": "Único texto", "category": "ideias", "format": "letter"}, "Um texto para buscar.")
        write_post(self.root / "content", post)
        self.assertEqual(build(self.root), 1)
        labels = read_json(self.root / "_data/translations.json")
        for route, label in (("en", "emptyHome"), ("en/bookshelf", "emptyBookshelf"),
                             ("en/fragments", "emptyFragments"), ("en/search", "emptySearch"),
                             ("en/serendipity", "emptyRandom")):
            self.assertIn(labels["en"][label], unescape(self.html(route)))
        self.assertIn(labels["pt"]["emptyFragments"], self.html("pt/fragmentos"))
        self.assertIn(labels["pt"]["emptyEarlier"], self.html("pt"))
        self.assertIn("Único texto", self.html("pt/estante"))
        self.assertIn('data-random href="../../pt/texto/qa-unica/"', self.html("pt/acaso"))
        self.assertNotIn("data-random", self.html("en/serendipity"))
        self.assertNotIn("data-filters", self.html("en/bookshelf"))
        self.assertNotIn('type="search"', self.html("en/search"))
        for lang, count in (("pt", 1), ("en", 0)):
            output = self.root / "_site" / lang
            self.assertEqual(len(ET.parse(output / "rss.xml").findall("./channel/item")), count)
            self.assertEqual(len(read_json(output / "search.json")), count)

    def test_private_work_stays_outside_build(self):
        record = self.lib.new("pt")
        self.lib.save(record["meta"], "CANARIO_DE_RASCUNHO", record["revision"])
        self.lib.add_category("reservado", "CANARIO_DE_ASSUNTO", "PRIVATE_CANARY")
        self.assertEqual(self.lib.validate(), 7)
        for path in (self.root / "_site").rglob("*"):
            if path.is_file():
                self.assertNotIn(b"CANARIO", path.read_bytes())
                self.assertNotIn(b"PRIVATE_CANARY", path.read_bytes())
                self.assertNotIn(record["meta"]["id"], str(path))
        self.assertTrue((self.root / ".local/drafts/pt" / f'{record["meta"]["id"]}.md').is_file())
        rogue = Post({**record["meta"], "status": "draft"}, "Rascunho copiado por engano")
        write_post(self.root / "content", rogue)
        with self.assertRaisesRegex(ValueError, "Estado incompatível"):
            self.lib.validate()
        self.assertIn("Carta de teste", self.html("pt"))

    def test_build_rejects_a_reference_to_a_local_non_image(self):
        note = self.root / "assets/images/notes.bak"
        note.write_text("Private audit fixture.", encoding="utf-8")
        write_post(self.root / "content", Post({
            "id": "bad-image", "lang": "pt", "status": "published", "date": "2026-11-28",
        }, "![Anotação](/assets/images/notes.bak)"))
        with self.assertRaisesRegex(ValueError, "Endereço de imagem inválido"):
            build(self.root)
        self.assertFalse((self.root / "_site/assets/images/notes.bak").exists())

    def test_edit_publish_translate_duplicate_unpublish_delete(self):
        record = self.lib.new("pt")
        identifier = record["meta"]["id"]
        self.lib.add_category("astronomia", "Astronomia", "Astronomy")
        meta = {**record["meta"], "category": "astronomia", "maturity": "sketch"}
        drafted = self.lib.save(meta, "Primeiro pensamento.", record["revision"])
        with self.assertRaisesRegex(ValueError, "outra janela"):
            self.lib.save(meta, "Conteúdo obsoleto.", record["revision"])
        published = self.lib.publish(identifier, "pt", drafted["revision"])
        self.assertFalse(published["draft"])
        self.assertIn("Astronomia", self.html(f"pt/texto/{identifier}"))
        translation = self.lib.new("en", identifier)
        self.assertIn("Este texto está disponível", self.html(f"pt/texto/{identifier}"))
        translated = self.lib.save(translation["meta"], "First thought.", translation["revision"])
        self.lib.publish(identifier, "en", translated["revision"])
        self.assertIn(f"../../../en/writing/{identifier}/", self.html(f"pt/texto/{identifier}"))
        duplicate = self.lib.new("pt", source=identifier)
        self.assertNotEqual(duplicate["meta"]["id"], identifier)
        self.assertEqual(duplicate["body"].strip(), "Primeiro pensamento.")
        edited = self.lib.save(published["meta"], "A revisão permanece privada.", published["revision"])
        self.lib.validate()
        self.assertIn("Primeiro pensamento.", self.html(f"pt/texto/{identifier}"))
        draft = self.lib.remove(identifier, "pt", edited["revision"], keep_draft=True)
        self.assertFalse(draft["published"])
        self.assertIn("revisão permanece privada", draft["body"])
        self.assertFalse((self.root / "_site/pt/texto" / identifier).exists())
        self.assertIsNone(self.lib.remove(identifier, "pt", draft["revision"], keep_draft=False))
        self.assertTrue((self.root / "_site/en/writing" / identifier).exists())

    def test_unpublish_with_existing_link_does_not_break_build(self):
        published = self.lib.get("qa-carta", "pt")
        self.lib.remove("qa-carta", "pt", published["revision"], keep_draft=True)
        reader = self.html("pt/texto/qa-reflexao")
        self.assertIn("uma carta", reader)
        self.assertNotIn('href="../../../pt/texto/qa-carta/"', reader)

    def test_upload_metadata_stripped_and_media_only_exported_when_used(self):
        photo = Image.new("RGB", (48, 40), "teal")
        exif = photo.getexif()
        exif[270] = "CANARIO_EXIF"
        jpeg = BytesIO()
        photo.save(jpeg, "JPEG", exif=exif)
        url = self.lib.upload(jpeg.getvalue(), optimize=False, preserve=True)["path"]
        name = Path(url).name
        self.assertEqual(len(list(self.lib.originals.glob("*.jpg"))), 1)
        with Image.open(self.lib.media / name) as optimized:
            self.assertEqual(optimized.size, (48, 40))
            self.assertFalse(optimized.getexif())
        self.assertFalse((self.root / url.lstrip("/")).exists())
        record = self.lib.new("pt")
        meta = {**record["meta"], "cover": url, "cover_alt": "Cor do mar", "cover_caption": "Uma amostra"}
        saved = self.lib.save(meta, f'<figure><img src="{url}" alt="Amostra"><figcaption>Legenda</figcaption></figure>',
                              record["revision"])
        self.lib.validate()
        self.assertFalse((self.root / "_site" / url.lstrip("/")).exists())
        version = self.lib.publish(meta["id"], "pt", saved["revision"])
        path = self.root / "_site" / url.lstrip("/")
        self.assertTrue(path.exists())
        self.assertIn("Legenda", self.html(f'pt/texto/{meta["id"]}'))
        revised_meta = {key: value for key, value in version["meta"].items() if not key.startswith("cover")}
        revised = self.lib.save(revised_meta, "A imagem foi removida nesta revisão.", version["revision"])
        self.lib.publish(meta["id"], "pt", revised["revision"])
        self.assertFalse(path.exists())
        self.assertFalse((self.root / url.lstrip("/")).exists())
        self.assertTrue((self.lib.media / name).exists())

    def test_audio_and_indexing_configuration(self):
        file = self.root / "assets/audio/test.wav"
        with wave.open(str(file), "wb") as wav:
            wav.setparams((1, 1, 8000, 0, "NONE", "not compressed"))
            wav.writeframes(b"\x80" * 800)
        write_json(self.root / "_data/site.json", {
            "indexable": True,
            "audio": [{"id": "ocean", "file": "assets/audio/test.wav", "pt": "Mar", "en": "Sea"}],
        })
        build(self.root)
        home = self.html("en")
        self.assertIn("Ambient audio", home)
        self.assertIn("Sea</option>", home)
        self.assertIn('preload="none" loop', home)
        self.assertNotIn("autoplay", home)
        self.assertNotIn('name="robots"', home)
        self.assertTrue((self.root / "_site/assets/audio/test.wav").exists())

    def test_goby_art_in_both_languages_with_shared_webp(self):
        build(self.root)
        output = self.root / "_site"
        gallery = output / "assets/images/goby/illustrations"
        self.assertEqual({path.relative_to(gallery).as_posix() for path in gallery.rglob("*.webp")},
                         {"display/the-library.webp", "thumbs/the-reader.webp", "display/lost-in-the-depths.webp"})
        for shelf, fragments in (("pt/estante", "pt/fragmentos"), ("en/bookshelf", "en/fragments")):
            self.assertIn("the-library.webp", self.html(shelf))
            self.assertIn("the-reader.webp", self.html(fragments))
        messages = {"pt": "Parece que nos perdemos nas profundezas...",
                    "en": "It seems we've lost our way in the depths..."}
        for lang, message in messages.items():
            missing = (output / lang / "404.html").read_text(encoding="utf-8")
            self.assertIn(message, unescape(missing))
            self.assertIn("lost-in-the-depths.webp", missing)
            self.assertIn('class="text-link lost-return" href="./"', missing)

    def test_new_illustrations_metadata_and_reuse_in_posts(self):
        original = self.root / "assets/images/goby/Océano novo.png"
        self.assertNotIn(original.name, [item["file"] for item in Illustrations(self.root).listing()["items"]])
        photo = Image.new("RGB", (1000, 500), "teal")
        exif = photo.getexif()
        exif[270] = "Original metadata"
        photo.save(original, exif=exif)
        original_bytes = original.read_bytes()
        catalog = Illustrations(self.root)
        item = next(item for item in catalog.listing()["items"] if item["file"] == original.name)
        key = item["id"]
        reference = next(name for name in REFERENCE_FILES if (original.parent / name).is_file())
        self.assertEqual(catalog.sources["reference"].name, reference)
        catalog.edit(key, {"title": "Mapa de Goby", "category": "Oceano", "description": "Ilustração de teste",
                           "alt": "Mapa em azul", "alt_en": "Blue map"})
        updated = next(record for record in Illustrations(self.root).listing()["items"] if record["id"] == key)
        self.assertEqual(updated["title"], "Mapa de Goby")
        self.assertEqual(updated["category"], "Oceano")
        self.assertEqual(updated["alt_en"], "Blue map")
        with Image.open(catalog.variant(key, "thumbs")) as thumb:
            self.assertEqual((thumb.format, thumb.size), ("WEBP", (320, 160)))
            self.assertFalse(thumb.getexif())

        asset = item["image"]
        record = self.lib.new("pt")
        meta = {**record["meta"], "cover": asset, "cover_alt": "Mapa em azul", "cover_caption": "O mapa",
                "cover_size": "small", "cover_align": "end"}
        markdown = f'<figure class="editorial-image image-medium image-start"><img src="{asset}" alt="Mapa"><figcaption>Mapa interno</figcaption></figure>'
        saved = self.lib.save(meta, markdown, record["revision"])
        self.lib.validate()
        path = asset.lstrip("/")
        self.assertFalse((self.root / "_site" / path).exists())
        self.lib.publish(meta["id"], "pt", saved["revision"])
        second = self.lib.new("en")
        other = self.lib.save(second["meta"], markdown, second["revision"])
        self.lib.publish(other["meta"]["id"], "en", other["revision"])
        public = self.html(f'pt/texto/{meta["id"]}')
        self.assertIn('class="entry-cover editorial-image image-small image-end"', public)
        self.assertIn('class="editorial-image image-medium image-start"', public)
        self.assertEqual(public.count(path), 2)
        self.assertEqual(len(list((self.root / "_site").rglob(f"{key}.webp"))), 1)
        self.assertEqual(original.read_bytes(), original_bytes)
        self.assertFalse((self.root / "assets/images/posts" / f"{key}.webp").exists())

    def test_commit_reviews_exact_paths_and_validates_staged_snapshot(self):
        git = Git(self.lib)
        path = self.root / "README.md"
        path.write_text("Public documentation.\n", encoding="utf-8")

        def command(*args, **_kwargs):
            if args[:2] == ("status", "--porcelain=v1"):
                return "?? README.md\0"
            if args[:2] == ("ls-files", "-z"):
                return ""
            if args[:2] == ("diff", "--cached"):
                return "README.md\0"
            if args[0] == "rev-parse":
                return "object\n" if args[-1] == ":README.md" else "abcdef\n"
            if args[0] == "hash-object":
                return "object\n"
            if args[0] == "checkout-index":
                fixture(Path(args[-1].removeprefix("--prefix=")))
            return ""

        with patch.object(git, "run", side_effect=command) as run:
            review = git.commit_review()
            self.assertEqual(review["files"], [{"path": "README.md", "status": "??"}])
            path.write_text("Changed after review.\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "mudou"):
                git.commit(review["token"], ["README.md"], "Editorial change")
            self.assertNotIn("add", [call.args[0] for call in run.call_args_list])
            refreshed = git.commit_review()
            self.assertEqual(git.commit(refreshed["token"], ["README.md"], "Editorial change"), "abcdef")
            sequence = [call.args[0] for call in run.call_args_list]
            self.assertLess(sequence.index("checkout-index"), sequence.index("commit"))
            run.assert_any_call("add", "-A", "--", "README.md")
            self.assertNotIn("push", sequence)


class GuardsTest(unittest.TestCase):
    def test_sanitizer(self):
        html = render_markdown('Olá <script>alert(1)</script><img alt="ok" src="https://example.org/a.webp" onerror="alert(1)">'
                               '\n\n[bad](javascript:alert%281%29)\n\n$$\n2^3\n$$')
        self.assertNotIn("<script", html)
        self.assertNotIn("javascript:", html)
        self.assertNotIn("onerror", html)
        self.assertIn("<math", html)

    def test_git_ignore_and_review_paths_without_git_mutation(self):
        self.assertTrue(is_private(".local/drafts/pt/secret.md"))
        self.assertTrue(is_private("secrets/file.pem"))
        self.assertFalse(publishable(".local/media/image.webp"))
        self.assertFalse(publishable("assets/images/../../.local/private.webp"))
        self.assertTrue(publishable("content/en/sample.md"))
        self.assertTrue(publishable("_data/illustrations.json"))
        self.assertTrue(publishable("assets/images/goby/Océano novo.png"))
        private_paths = ["assets/css/debug.log", ".local/media/a.webp", "assets/credentials.json",
                         "cache/node_modules/test.js", "backup/a.bak", "tools/writer.db",
                         "tests/.pytest_cache/cache.json", "tools/config/.env.local", "tools/.netrc"]
        for path in private_paths:
            self.assertTrue(is_private(path), path)
            self.assertFalse(publishable(path), path)
        if not (ROOT / ".git").exists():
            return
        result = subprocess.run(["git", "check-ignore", "--stdin", "-z"], cwd=ROOT,
                                input="\0".join(private_paths).encode() + b"\0", capture_output=True, check=True)
        self.assertEqual(result.stdout.decode().split("\0")[:-1], private_paths)
        git = Git(Library())
        self.assertFalse(any(is_private(name) for name in git.status()))
        git.audit_privacy()

    def test_git_requires_distinct_single_use_approvals(self):
        git = Git(Library())
        approval = git.remember(("commit", "head", {}))
        with patch.object(git, "run") as run:
            with self.assertRaisesRegex(ValueError, "Refaça"):
                git.push(approval)
            with self.assertRaisesRegex(ValueError, "Refaça"):
                git.commit(approval, [], "")
            run.assert_not_called()

    def test_push_requires_unchanged_review_and_uses_no_force(self):
        git = Git(Library())
        outgoing = {"head": "abcd", "target": "refs/heads/main", "commits": ["abcd Entry"],
                    "remote": "origin", "upstream": "01", "paths": ["content/en/sample.md"]}
        with patch.object(git, "outgoing", return_value=outgoing), patch.object(git, "run") as run:
            review = git.push_review()
            self.assertEqual(review["files"], ["content/en/sample.md"])
            git.push(review["token"])
            run.assert_called_once_with("push", "--porcelain", "--no-follow-tags", "--", "origin", "abcd:refs/heads/main")


if __name__ == "__main__":
    unittest.main()

