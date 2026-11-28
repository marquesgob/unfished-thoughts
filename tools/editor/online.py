"""Reviewed editorial changes and confirmation of their Pages deployment."""

from io import BytesIO
from pathlib import PurePosixPath
import json
import re

from PIL import Image
import yaml

from tools.content import (LANGUAGES, goby_image_id, parse_post, post_images, read_json,
                           read_post, read_posts, valid_id, write_json)
from tools.illustrations import Illustrations
from .pages import Pages

POST_PATH = re.compile(r"content/(pt|en)/([a-z0-9]+(?:-[a-z0-9]+)*)\.md")
SECRETS = re.compile(
    rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|"
    rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
    rb"(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[A-Za-z0-9_-]{35}|"
    rb"xox[baprs]-[A-Za-z0-9-]{15,}|sk-(?:live-|proj-)?[A-Za-z0-9_-]{24,}|"
    rb"glpat-[A-Za-z0-9_-]{20,})|https?://[^\s/@:]+:[^\s/@]+@|"
    rb"(?im:^[ \t]*(?:password|passwd|senha|api[_-]?key|access[_-]?token|client[_-]?secret)"
    rb"[ \t]*[:=][ \t]*['\"]?[A-Za-z0-9_+./=-]{8,})"
)
RASTER = {".png", ".jpg", ".jpeg", ".avif", ".gif", ".webp"}


class OnlinePublication:
    def __init__(self, git, pages=None):
        self.git = git
        self.library = git.library
        self.pages = pages if pages is not None else Pages()
        self.store = self.library.local / "sync-state.json"

    def records(self):
        store = self.library.trusted(self.store)
        return read_json(store) if store.is_file() else {}

    def update(self, path, state, sha="", message="", repository=None):
        records = self.records()
        records[path] = {"state": state, "sha": sha, "message": message,
                         "repository": list(repository or ()), "title": records.get(path, {}).get("title", "")}
        write_json(self.library.trusted(self.store), records)

    def post_path(self, identifier, language):
        return self.library.path(self.library.publications, identifier, language).relative_to(self.git.root).as_posix()

    def working_changes(self, upstream):
        changes = set(self.git.status())
        if upstream:
            changed = self.git.run("diff", "--name-only", "-z", "--no-renames", upstream, "--")
            changes.update(filter(None, changed.split("\0")))
        return changes

    def status(self):
        posts = read_posts(self.library.publications, "published")
        local = {self.post_path(post.id, post.lang): post for post in posts}
        records = self.records()
        if not (self.git.root / ".git").exists():
            return {}
        upstream = self.git.run("rev-parse", "--verify", "@{upstream}", ok=(0, 128)).strip()
        sent = set(filter(None, self.git.run("ls-tree", "-r", "--name-only", "-z", upstream,
                                           "--", "content").split("\0"))) if upstream else set()
        changes = self.working_changes(upstream)
        catalog = None
        repository = None
        entries = {}
        for path in sorted(local.keys() | sent | records.keys() | changes):
            match = POST_PATH.fullmatch(path)
            if not match:
                continue
            lang, identifier = match.groups()
            present = path in local
            dirty = path in changes
            if present and not dirty and any(name.startswith("assets/") for name in changes):
                catalog = catalog or Illustrations(self.git.root)
                dirty = bool(self.media_paths([local[path]], catalog) & changes)
            record = records.get(path, {})
            if record.get("state") == "push_error" and dirty:
                state = "push_error"
            elif dirty:
                state = "pending"
            elif record.get("sha") == upstream and record.get("state") in {"confirmed", "deploy_error", "query_error"}:
                if repository is None:
                    remote = self.git.run("config", "--get", "branch.main.remote", ok=(0, 1)).strip()
                    try:
                        repository = list(self.destination({"remote": remote, "target": "refs/heads/main"})) if remote else []
                    except ValueError:
                        repository = []
                state = record["state"] if record.get("repository") == repository else "sent"
            elif (path in sent or record.get("sha") and record.get("state") != "push_error"
                  or record.get("state") == "pending" and not present and upstream):
                state = "sent"
            else:
                continue
            entries[f"{lang}/{identifier}"] = {
                "id": identifier, "lang": lang, "present": present, "state": state,
                "title": record.get("title", ""),
                "online_version": path in sent, "message": record.get("message", "") if state == record.get("state") else "",
            }
        return entries

    def remember_removal(self, identifier, language):
        path = self.post_path(identifier, language)
        if not (self.git.root / ".git").exists():
            return
        if self.git.run("ls-files", "--", path).strip():
            records = self.records()
            current = read_post(self.library.trusted(self.git.root / path), "published")
            records.setdefault(path, {"state": "pending"})["title"] = current.title
            write_json(self.library.trusted(self.store), records)

    def read_version(self, ref, name):
        raw = self.git.run("show", f"{ref}:{name}", ok=(0, 128)).lstrip("\ufeff").replace("\r\n", "\n")
        return parse_post(raw, PurePosixPath(name), "published") if raw else None

    def media_paths(self, posts, catalog):
        files = set()
        for post in posts:
            for url in post_images(post):
                key = goby_image_id(url)
                if key:
                    source = catalog.sources.get(key)
                    if source:
                        files.add(source.relative_to(self.git.root).as_posix())
                else:
                    files.add(url.lstrip("/"))
        return files

    def scope(self, name, head):
        source = self.library.trusted(self.git.root / name)
        current = read_post(source, "published") if source.is_file() else None
        previous = self.read_version(head, name)
        paths = {name} | self.media_paths(
            [post for post in (previous, current) if post], Illustrations(self.git.root))
        if current and current.category:
            categories = "_data/categories.json"
            old = json.loads(self.git.run("show", f"{head}:{categories}", ok=(0, 128)).lstrip("\ufeff") or "{}")
            if old.get(current.category) != read_json(self.git.root / categories).get(current.category):
                paths.add(categories)
        return paths

    def destination(self, facts):
        if facts["target"] != "refs/heads/main" or self.git.run("symbolic-ref", "--short", "HEAD").strip() != "main":
            raise ValueError("Use o branch main para publicar no site.")
        destination = self.git.run("remote", "get-url", "--push", facts["remote"]).strip()
        return self.pages.repository(destination)

    def require_workflow(self, head):
        workflow = self.git.run("show", f"{head}:.github/workflows/pages.yml", ok=(0, 128))
        try:
            settings = yaml.load(workflow, Loader=yaml.BaseLoader)
            triggers = settings["on"]["push"]
        except (yaml.YAMLError, KeyError, TypeError):
            triggers = {}
        if not isinstance(triggers, dict) or triggers.get("branches") != ["main"] or set(triggers) != {"branches"}:
            raise ValueError("Envie primeiro a atualização do workflow pelo GitHub Desktop. Ela ativa o deploy automático no main.")

    def audit_file(self, name, data):
        suffix = PurePosixPath(name).suffix.lower()
        if suffix in RASTER:
            with Image.open(BytesIO(data)) as image:
                if image.getexif() or {"exif", "xmp"} & image.info.keys():
                    raise ValueError(f"A imagem tem metadados de origem. Use a versão otimizada do editor ({name}).")
        elif SECRETS.search(data):
            raise ValueError(f"Foi encontrado um possível segredo no arquivo {name}. Revise-o antes de enviar.")

    def audit_ignored(self, paths):
        if paths and self.git.run("check-ignore", "--no-index", "--", *paths, ok=(0, 1)):
            raise ValueError("A seleção inclui um arquivo ignorado. Revise os arquivos no GitHub Desktop.")

    def audit_outgoing(self, facts):
        self.audit_ignored(facts["paths"])
        for sha in self.git.run("rev-list", f'{facts["upstream"]}..{facts["head"]}').splitlines():
            names = self.git.run("diff-tree", "--root", "-m", "--no-commit-id", "-r", "--diff-filter=ACMRT",
                                 "--name-only", "--no-renames", "-z", sha).split("\0")
            for path in set(filter(None, names)):
                self.audit_file(path, self.git.run_bytes("show", f"{sha}:{path}"))

    def review(self, identifier, language, present):
        path = self.post_path(identifier, language)
        if type(present) is not bool or (self.git.root / path).is_file() != present:
            raise ValueError("A situação da publicação mudou. Reabra a versão antes de revisar.")
        before = self.git.outgoing()
        repository = self.destination(before)
        self.require_workflow(before["head"])
        review = self.git.commit_review()
        scope = self.scope(path, before["head"])
        files = [file for file in review["files"] if file["path"] in scope]
        paths = [file["path"] for file in files]
        if not paths and path not in before["paths"]:
            raise ValueError("Não há alterações desta versão para enviar. Use Verificar deploy se ela já estiver no GitHub.")
        self.audit_ignored(paths)
        for name in paths:
            source = self.library.trusted(self.git.root / name)
            if source.is_file():
                self.audit_file(name, source.read_bytes())
        self.audit_outgoing(before)
        plan = self.git.remember(("online", path, present, repository, before, review["token"], paths))
        return {"token": plan, "files": files, "commits": before["commits"], "outgoing": before["paths"],
                "name": "/".join(repository), "no_reply_email": review["no_reply_email"],
                "goby_names": review["goby_names"]}

    def send(self, token):
        path, present, repository, before, commit_token, paths = self.git.take(token, "online")
        if before != self.git.outgoing() or repository != self.destination(before):
            raise ValueError("O branch ou o destino mudou desde a confirmação. Revise o envio novamente.")
        if present != (self.git.root / path).is_file():
            raise ValueError("A versão mudou desde a confirmação. Revise o envio novamente.")
        sha = before["head"]
        try:
            if paths:
                self.audit_ignored(paths)
                for name in paths:
                    source = self.library.trusted(self.git.root / name)
                    if source.is_file():
                        self.audit_file(name, source.read_bytes())
                short = self.git.commit(commit_token, paths, f"{'Publicar' if present else 'Remover'} {path}")
                sha = self.git.run("rev-parse", short).strip()
                parent = self.git.run("rev-parse", f"{sha}^").strip()
                changed = self.git.run("diff-tree", "--no-commit-id", "--name-only", "-r",
                                       "--no-renames", "-z", sha).split("\0")
                if parent != before["head"] or set(filter(None, changed)) != set(paths):
                    raise ValueError("O commit local divergiu da revisão. Confira o histórico antes de enviar.")
            after = self.git.outgoing()
            if (after["head"] != sha or after["upstream"] != before["upstream"]
                    or after["remote"] != before["remote"] or repository != self.destination(after)
                    or set(after["paths"]) != set(before["paths"]) | set(paths)):
                raise ValueError("A seleção de envio mudou. Revise os commits no GitHub Desktop.")
            self.audit_outgoing(after)
            self.git.push(self.git.remember(("push", after)))
        except (ValueError, OSError) as exc:
            self.update(path, "push_error", sha, str(exc), repository)
            raise
        self.update(path, "sent", sha, "Aguardando a conclusão do deploy.", repository)
        return {"sha": sha, "state": "sent"}

    def check(self, identifier, language):
        if language not in LANGUAGES or not valid_id(identifier):
            raise ValueError("Selecione uma versão válida.")
        path = self.post_path(identifier, language)
        entry = self.status().get(f"{language}/{identifier}", {})
        if entry.get("state") not in {"sent", "confirmed", "deploy_error", "query_error"}:
            raise ValueError("Envie as alterações ao GitHub antes de verificar o deploy.")
        facts = self.git.outgoing()
        repository = self.destination(facts)
        sha = facts["upstream"]
        try:
            state, message = self.pages.check(repository, sha)
        except ValueError as exc:
            state, message = "query_error", str(exc)
        self.update(path, state, sha, message, repository)
        return {"state": state, "message": message}

