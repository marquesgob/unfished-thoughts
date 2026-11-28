from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from PIL import Image
import yaml

from test_project import fixture
from tools.build import build
from tools.content import ROOT
from tools.editor.gitflow import Git
from tools.editor.library import Library
from tools.editor.online import OnlinePublication
from tools.editor.pages import Pages


def git(path, *args):
    result = subprocess.run(["git", *args], cwd=path, capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(f"Git de teste falhou ({args[0]}): {result.stderr}")
    return result.stdout.strip()


class TestPages(Pages):
    def __init__(self, remote):
        self.remote = remote
        self.state = "sent"

    def repository(self, remote_url):
        if Path(remote_url) != self.remote:
            raise AssertionError("O teste só pode enviar ao repositório temporário.")
        return ("local", "teste")

    def check(self, repository, sha):
        if repository != ("local", "teste") or git(self.remote, "rev-parse", "main") != sha:
            raise AssertionError("A confirmação deve corresponder ao commit realmente enviado no teste.")
        return self.state, ""


class OnlineTest(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.root = root / "work"
        self.root.mkdir()
        self.remote = root / "remote.git"
        fixture(self.root)
        shutil.copy2(ROOT / ".gitignore", self.root / ".gitignore")
        workflow = self.root / ".github/workflows/pages.yml"
        workflow.parent.mkdir(parents=True)
        shutil.copy2(ROOT / ".github/workflows/pages.yml", workflow)
        git(self.root, "init", "-b", "main")
        git(self.root, "init", "--bare", "-b", "main", str(self.remote))
        for repo in (self.root, self.remote):
            hooks = root / "empty-hooks"
            hooks.mkdir(exist_ok=True)
            git(repo, "config", "--local", "core.hooksPath", str(hooks))
            git(repo, "config", "--local", "user.name", "Goby")
            git(repo, "config", "--local", "user.email", "test@users.noreply.github.com")
            git(repo, "config", "--local", "commit.gpgsign", "false")
        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "Test fixture")
        git(self.root, "remote", "add", "origin", str(self.remote))
        git(self.root, "push", "-u", "origin", "main")
        self.lib = Library(self.root)
        self.git = Git(self.lib)
        self.pages = TestPages(self.remote)
        self.online = OnlinePublication(self.git, self.pages)

    def draft(self, body, language="pt", identifier=None, **fields):
        fresh = self.lib.new(language, identifier)
        return self.lib.save({**fresh["meta"], **fields}, body, fresh["revision"])

    def make_public(self, record):
        meta = record["meta"]
        return self.lib.publish(meta["id"], meta["lang"], record["revision"])

    def send(self, record, present=True):
        meta = record["meta"]
        review = self.online.review(meta["id"], meta["lang"], present)
        return self.online.send(review["token"])

    def assert_absent(self, site, identifier, lang="pt"):
        self.assertFalse((site / lang / ("texto" if lang == "pt" else "writing") / identifier).exists())
        for path in site.rglob("*"):
            if path.suffix in {".html", ".xml", ".json"}:
                self.assertNotIn(identifier, path.read_text(encoding="utf-8"), path.name)
        index = json.loads((site / lang / "search.json").read_text(encoding="utf-8"))
        self.assertFalse(any(identifier in row["url"] for row in index))
        rss = ET.parse(site / lang / "rss.xml")
        self.assertFalse(any(identifier in item.text for item in rss.findall(".//item/link")))

    def test_publish_edit_translate_remove_and_rebuild_from_remote(self):
        photo = BytesIO()
        Image.new("RGB", (30, 20), "teal").save(photo, "PNG")
        media = self.lib.upload(photo.getvalue())["path"]
        self.lib.add_category("qa-online", "Marés", "Tides")
        draft = self.draft("CANARIO privado de teste.", title="Publicação teste", category="qa-online",
                           cover=media, cover_alt="Imagem de teste")
        identifier = draft["meta"]["id"]
        key = f"pt/{identifier}"
        self.assertNotIn(key, self.online.status())
        self.assertFalse((self.root / media.lstrip("/")).exists())
        article = self.make_public(draft)
        self.assertEqual(self.online.status()[key]["state"], "pending")
        (self.root / "README.md").write_text("Mudança fora da publicação.", encoding="utf-8")
        review = self.online.review(identifier, "pt", True)
        self.assertEqual({item["path"] for item in review["files"]},
                         {f"content/pt/{identifier}.md", media.lstrip("/"), "_data/categories.json"})
        prior = git(self.remote, "rev-parse", "main")
        result = self.online.send(review["token"])
        self.assertNotEqual(result["sha"], prior)
        self.assertEqual(self.online.status()[key]["state"], "sent")
        self.assertEqual(self.online.check(identifier, "pt")["state"], "sent")
        self.pages.state = "confirmed"
        self.assertEqual(self.online.check(identifier, "pt")["state"], "confirmed")
        self.assertEqual(self.online.status()[key]["state"], "confirmed")
        self.assertIn("README.md", self.git.status())

        edition = self.make_public(self.draft("Test translation.", "en", identifier, title="Translation fixture"))
        self.send(edition)
        self.assertEqual(self.online.status()[f"en/{identifier}"]["state"], "sent")
        changed = self.lib.save(article["meta"], "Uma nova versão.", article["revision"])
        article = self.make_public(changed)
        self.assertEqual(self.online.status()[key]["state"], "pending")
        self.send(article)

        # Keep the other-language draft private after removing its public version.
        self.online.remember_removal(identifier, "en")
        kept = self.lib.remove(identifier, "en", edition["revision"], keep_draft=True)
        self.assertTrue(kept["draft"])
        self.assertFalse(self.online.status()[f"en/{identifier}"]["present"])
        self.send(edition, present=False)

        # A subsequent build of the same checkout must drop old HTML, links and indexes.
        output = self.root.parent / "pages"
        git(self.root, "clone", str(self.remote), str(output))
        build(output)
        self.assertTrue((output / "_site" / media.lstrip("/")).is_file())
        self.assertTrue((output / f"_site/pt/texto/{identifier}/index.html").is_file())
        self.assertFalse((output / f"_site/en/writing/{identifier}/index.html").exists())
        self.online.remember_removal(identifier, "pt")
        self.lib.remove(identifier, "pt", article["revision"], keep_draft=False)
        self.assertEqual(self.online.status()[key]["state"], "pending")
        self.send(article, present=False)
        self.assertEqual(self.online.status()[key]["state"], "sent")
        self.assertEqual(self.online.check(identifier, "pt")["state"], "confirmed")
        self.assertFalse(self.online.status()[key]["present"])

        # This fixture is also referenced from another entry's prose and related list.
        related = self.lib.get("qa-carta", "pt")
        self.online.remember_removal("qa-carta", "pt")
        self.lib.remove("qa-carta", "pt", related["revision"], keep_draft=False)
        self.send(related, present=False)
        git(output, "pull", "--ff-only")
        build(output)
        site = output / "_site"
        self.assert_absent(site, identifier)
        self.assertFalse((site / "pt/texto/qa-carta").exists())
        previous_reader = (site / "pt/texto/qa-reflexao/index.html").read_text(encoding="utf-8")
        self.assertIn("uma carta", previous_reader)
        self.assertNotIn("/pt/texto/qa-carta/", previous_reader)
        self.assertNotIn('href="../../../pt/texto/qa-carta/"', previous_reader)
        self.assertFalse((site / media.lstrip("/")).exists())
        self.assertTrue((self.root / f".local/drafts/en/{identifier}.md").is_file())
        self.assertNotIn(".local", git(self.remote, "ls-tree", "-r", "--name-only", "main"))

    def test_retry_push_reuses_commit_and_requires_review(self):
        article = self.make_public(self.draft("Teste de retry."))
        identifier = article["meta"]["id"]
        plan = self.online.review(identifier, "pt", True)
        with patch.object(self.git, "push", side_effect=ValueError("Falha de rede de teste.")):
            with self.assertRaisesRegex(ValueError, "Falha de rede"):
                self.online.send(plan["token"])
        local = git(self.root, "rev-parse", "HEAD")
        self.assertEqual(self.online.status()[f"pt/{identifier}"]["state"], "push_error")
        retry = self.online.review(identifier, "pt", True)
        self.assertEqual(retry["files"], [])
        self.assertEqual(len(retry["commits"]), 1)
        self.assertEqual(self.online.send(retry["token"])["sha"], local)
        self.assertEqual(git(self.remote, "rev-parse", "main"), local)

    def test_cancellation_and_privacy(self):
        article = self.make_public(self.draft("Exemplo para revisar."))
        identifier = article["meta"]["id"]
        head = git(self.root, "rev-parse", "HEAD")
        review = self.online.review(identifier, "pt", True)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)
        self.assertEqual(git(self.remote, "rev-parse", "main"), head)
        with self.assertRaisesRegex(ValueError, "Refaça"):
            self.online.send("sem-confirmacao")
        ignore = self.root / ".git/info/exclude"
        original = ignore.read_bytes()
        with ignore.open("ab") as file:
            file.write(f"\ncontent/pt/{identifier}.md\n".encode())
        with self.assertRaisesRegex(ValueError, "ignorado"):
            self.online.send(review["token"])
        ignore.write_bytes(original)
        changed = self.lib.save(article["meta"], "Exemplo: " + "ghp_" + "a" * 36, article["revision"])
        self.make_public(changed)
        with self.assertRaisesRegex(ValueError, "possível segredo"):
            self.online.review(identifier, "pt", True)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)
        self.assertEqual(git(self.remote, "rev-parse", "main"), head)

    def test_online_does_not_overwrite_newer_remote_commit(self):
        article = self.make_public(self.draft("Uma versão local."))
        identifier = article["meta"]["id"]
        review = self.online.review(identifier, "pt", True)
        other = self.root.parent / "other"
        git(self.root, "clone", str(self.remote), str(other))
        git(other, "config", "--local", "user.name", "Goby Teste")
        git(other, "config", "--local", "user.email", "test@users.noreply.github.com")
        git(other, "config", "--local", "commit.gpgsign", "false")
        git(other, "config", "--local", "core.hooksPath", str(self.root.parent / "empty-hooks"))
        (other / "README.md").write_text("Outra alteração.", encoding="utf-8")
        git(other, "add", "README.md")
        git(other, "commit", "-m", "Commit concorrente no teste")
        git(other, "push", "origin", "main")
        remote_head = git(other, "rev-parse", "HEAD")
        with self.assertRaisesRegex(ValueError, "remoto tem alterações novas"):
            self.online.send(review["token"])
        self.assertEqual(git(self.remote, "rev-parse", "main"), remote_head)
        self.assertEqual(self.online.status()[f"pt/{identifier}"]["state"], "push_error")


class WorkflowTest(unittest.TestCase):
    def test_automatic_main_and_manual_without_path_filters(self):
        workflow = yaml.load((ROOT / ".github/workflows/pages.yml").read_text(encoding="utf-8"),
                             Loader=yaml.BaseLoader)
        self.assertEqual(workflow["on"]["push"], {"branches": ["main"]})
        self.assertIn("workflow_dispatch", workflow["on"])
        self.assertIn("refs/heads/main", workflow["jobs"]["deploy"]["if"])

    def test_confirmation_requires_successful_deploy_for_exact_commit(self):
        client = Pages()
        sha = "a" * 40
        run = {"id": 4, "head_sha": sha, "head_branch": "main", "event": "push", "run_number": 9,
               "status": "completed", "conclusion": "success"}
        with patch.object(client, "get", return_value={"workflow_runs": [{**run, "head_sha": "b"*40}]}):
            self.assertEqual(client.check(("o", "r"), sha)[0], "sent")
        with patch.object(client, "get", side_effect=[{"workflow_runs": [run]}, {"jobs": []}]):
            self.assertEqual(client.check(("o", "r"), sha)[0], "deploy_error")
        with patch.object(client, "get", side_effect=[
            {"workflow_runs": [run]}, {"jobs": [{"name": "deploy", "status": "completed", "conclusion": "success"}]},
            {"object": {"sha": "b"*40}},
        ]):
            self.assertEqual(client.check(("o", "r"), sha)[0], "query_error")
        with patch.object(client, "get", side_effect=[
            {"workflow_runs": [run]}, {"jobs": [{"name": "deploy", "status": "completed", "conclusion": "success"}]},
            {"object": {"sha": sha}},
        ]):
            self.assertEqual(client.check(("o", "r"), sha)[0], "confirmed")

