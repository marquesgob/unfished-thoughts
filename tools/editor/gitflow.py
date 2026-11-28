"""Review and explicit Git operations for the local editor."""

import hashlib
import os
from pathlib import PurePosixPath
import re
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from tools.build import build, is_private
from tools.content import parse_post, read_posts
from tools.illustrations import FORMATS as ILLUSTRATION_FORMATS

BASE_FILES = {".gitignore", "README.md", "requirements.txt", "Abrir-Unfinished-Thoughts.bat",
              ".github/workflows/pages.yml", "_data/site.json", "_data/categories.json", "_data/translations.json",
              "_data/illustrations.json"}
ALLOWED = re.compile(
    r"(?:content/(?:pt|en)/[a-z0-9-]+\.md|assets/(?:css|js|fonts|audio|images)/(?:[a-zA-Z0-9_.-]+/)*"
    r"[a-zA-Z0-9_.-]+\.(?:css|js|woff2|txt|svg|webp|png|jpe?g|gif|avif|ogg|m4a|mp3|wav|opus|md)|"
    r"tools/(?:editor/)?[a-zA-Z0-9_-]+\.(?:py|html|css|js)|(?:tests|docs)/[a-zA-Z0-9_.-]+\.(?:py|md))"
)


def publishable(path):
    if is_private(path):
        return False
    pieces = PurePosixPath(path).parts
    return (path in BASE_FILES or bool(ALLOWED.fullmatch(path)) or (
        len(pieces) == 4 and pieces[:3] == ("assets", "images", "goby")
        and PurePosixPath(path).suffix.lower() in ILLUSTRATION_FORMATS
        and not re.search(r"[\x00-\x1f\\]", pieces[-1])
    )) and all(
        not item.startswith(".") for item in pieces if path not in BASE_FILES
    )


class Git:
    def __init__(self, library):
        self.library = library
        self.root = library.root
        self.plans = {}

    def run(self, *args, ok=(0,)):
        return self.run_bytes(*args, ok=ok).decode("utf-8", errors="replace")

    def run_bytes(self, *args, ok=(0,)):
        # Inherit Git Credential Manager while preventing console prompts in the web server.
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
            env.pop(key, None)
        pathspec = [] if args[0] == "check-ignore" else ["--literal-pathspecs"]
        try:
            result = subprocess.run(
                ["git", *pathspec, "-c", "core.quotepath=false", *args], cwd=self.root,
                env=env, capture_output=True, timeout=90, check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Git não respondeu. Use o GitHub Desktop para continuar.") from exc
        if result.returncode not in ok:
            # Git errors can include a remote URL with embedded credentials.
            if args[0] == "push":
                reason = (result.stderr + b"\n" + result.stdout).lower()
                if b"non-fast-forward" in reason or b"fetch first" in reason:
                    raise ValueError("O remoto tem alterações novas. Sincronize no GitHub Desktop e revise o envio novamente.")
                raise ValueError("Não foi possível enviar ao GitHub. Confira a conexão e a autenticação no GitHub Desktop e tente novamente.")
            raise ValueError(f"Git não concluiu a operação ({args[0]}). Confira a configuração no GitHub Desktop.")
        return result.stdout

    def audit_privacy(self):
        entries = self.run("ls-files", "-z").split("\0")
        private = [path for path in entries if path and is_private(path)]
        if private:
            raise ValueError("Há arquivos privados ou locais no índice Git. Remova-os do versionamento antes de prosseguir.")
        read_posts(self.root / "content", "published")

    def status(self):
        status = self.run("status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames")
        return {entry[3:]: entry[:2] for entry in status.split("\0") if entry}

    def validate(self):
        self.audit_privacy()
        return self.library.validate()

    def snapshot(self, paths, status):
        result = {}
        for name in paths:
            path = self.library.trusted(self.root / name)
            if name not in status or not publishable(name):
                raise ValueError("A seleção contém um caminho indisponível.")
            fingerprint = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""
            result[name] = (status[name], fingerprint)
        return result

    def remember(self, plan):
        if len(self.plans) >= 12:
            self.plans.pop(next(iter(self.plans)))
        token = uuid4().hex
        self.plans[token] = plan
        return token

    def commit_review(self):
        count = self.validate()
        status = self.status()
        self.unstaged(status)
        eligible = sorted(name for name in status if publishable(name))
        snapshot = self.snapshot(eligible, status)
        token = self.remember(("commit", self.run("rev-parse", "HEAD").strip(), snapshot))
        identities = [re.match(r"^(.*?) <([^<>]+)>", self.run("var", key, ok=(0, 128)))
                      for key in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT")]
        return {"token": token, "count": count,
                "files": [{"path": name, "status": status[name].strip()} for name in eligible],
                "omitted": len(status) - len(eligible),
                "no_reply_email": all(identity and identity[2].lower().endswith("@users.noreply.github.com")
                                      for identity in identities),
                "goby_names": all(identity and identity[1].casefold() == "goby" for identity in identities)}

    @staticmethod
    def unstaged(status):
        if any(code[0] not in {" ", "?"} for code in status.values()):
            raise ValueError("Há alterações já preparadas no Git. Revise-as no GitHub Desktop antes de continuar.")

    def take(self, token, operation):
        item = self.plans.pop(token, None)
        if not item or item[0] != operation:
            raise ValueError("Refaça a revisão para confirmar a operação.")
        return item[1:]

    def commit(self, token, paths, message):
        head, previous = self.take(token, "commit")
        if (not isinstance(paths, list) or not paths or not all(isinstance(path, str) for path in paths)
                or not isinstance(message, str) or not message.strip() or "\0" in message or len(message) > 1000):
            raise ValueError("Selecione arquivos e escreva uma mensagem de commit.")
        status = self.status()
        self.unstaged(status)
        if (self.run("rev-parse", "HEAD").strip() != head
                or not set(paths).issubset(previous)
                or self.snapshot(paths, status) != {path: previous[path] for path in paths}):
            raise ValueError("A seleção mudou desde a revisão.")
        self.validate()
        self.run("add", "-A", "--", *paths)
        try:
            self.audit_privacy()
            staged = self.run("diff", "--cached", "--name-only", "-z", "--no-renames").split("\0")
            if set(filter(None, staged)) != set(paths):
                raise ValueError("Os caminhos preparados divergem da revisão.")
            for name in paths:
                path = self.root / name
                if path.is_file():
                    # Compare Git's filtered content to the actual staged object.
                    filtered = self.run("hash-object", "--path", name, "--", name).strip()
                    if self.run("rev-parse", f":{name}").strip() != filtered:
                        raise ValueError("Um arquivo mudou depois de ser preparado.")
                    if hashlib.sha256(path.read_bytes()).hexdigest() != previous[name][1]:
                        raise ValueError("Um arquivo mudou depois da revisão.")
                elif previous[name][1]:
                    raise ValueError("Um arquivo desapareceu depois da revisão.")
            local = self.library.trusted(self.library.local)
            local.mkdir(exist_ok=True)
            with TemporaryDirectory(dir=local) as snapshot_dir:
                snapshot_root = self.root / snapshot_dir
                self.run("checkout-index", "--all", f"--prefix={snapshot_root.as_posix()}/")
                build(snapshot_root)
            self.run("commit", "-m", message.strip())
        except Exception:
            # Preserve any changes prepared by another Git client while this editor was open.
            if self.run("rev-parse", "HEAD").strip() == head:
                staged = self.run("diff", "--cached", "--name-only", "-z", "--no-renames").split("\0")
                if set(filter(None, staged)).issubset(paths):
                    self.run("restore", "--staged", "--", *paths)
            raise
        return self.run("rev-parse", "--short", "HEAD").strip()

    def outgoing(self):
        self.audit_privacy()
        branch = self.run("symbolic-ref", "--short", "HEAD").strip()
        remote = self.run("config", "--get", f"branch.{branch}.remote").strip()
        target = self.run("config", "--get", f"branch.{branch}.merge").strip()
        if not remote or remote.startswith("-") or not target.startswith("refs/heads/"):
            raise ValueError("Configure a publicação do branch no GitHub Desktop.")
        upstream = self.run("rev-parse", "@{upstream}").strip()
        head = self.run("rev-parse", "HEAD").strip()
        self.run("merge-base", "--is-ancestor", upstream, head)
        span = f"{upstream}..{head}"
        paths = sorted(set(filter(None, self.run("log", "--format=", "--name-only", "--no-renames",
                                               "-m", "-z", span).split("\0"))))
        commits = self.run("log", "--format=%h %s", span).splitlines()
        if any(not publishable(path) for path in paths):
            raise ValueError("Há arquivos fora da estrutura editorial nos commits pendentes. Revise no GitHub Desktop.")
        for commit in self.run("rev-list", span).splitlines():
            tree = self.run("ls-tree", "-r", "--name-only", "-z", commit, "--", "content").split("\0")
            for name in filter(None, tree):
                if not publishable(name):
                    raise ValueError("Há conteúdo fora da estrutura editorial nos commits pendentes.")
                source = self.run("show", f"{commit}:{name}").lstrip("\ufeff").replace("\r\n", "\n")
                parse_post(source, PurePosixPath(name), "published")
        return {"head": head, "upstream": upstream, "remote": remote, "target": target,
                "paths": paths, "commits": commits}

    def push_review(self):
        facts = self.outgoing()
        return {"token": self.remember(("push", facts)), "files": facts["paths"],
                "commits": facts["commits"], "branch": facts["target"].removeprefix("refs/heads/")}

    def push(self, token):
        (review,) = self.take(token, "push")
        if review != self.outgoing() or not review["commits"]:
            raise ValueError("O envio mudou desde a revisão ou não há commits pendentes.")
        self.run("push", "--porcelain", "--no-follow-tags", "--", review["remote"],
                 f'{review["head"]}:{review["target"]}')

