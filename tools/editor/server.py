"""Offline loopback server for the Windows writing editor."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import mimetypes
from pathlib import PurePosixPath
from secrets import token_urlsafe
from threading import RLock
from urllib.parse import parse_qs, unquote, urlsplit
import webbrowser

from tools.build import article, is_private
from tools.content import (GOBY_IMAGE_PREFIX, LANGUAGES, ROOT, WORDS, Post, goby_image_id,
                           plain_text, read_json, render_markdown, validate_post)
from tools.illustrations import Illustrations
from .gitflow import Git
from .library import IMAGE_LIMIT, Library
from .online import OnlinePublication

MAX_JSON = 3 * 1024 * 1024
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' https:; "
       "font-src 'self'; frame-src 'self' about:; frame-ancestors 'self'; "
       "object-src 'none'; base-uri 'self'; form-action 'self'")


class EditorServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, root=ROOT):
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.token = token_urlsafe(32)
        self.lock = RLock()
        self.library = Library(root)
        self.git = Git(self.library)
        self.online = OnlinePublication(self.git)
        self.labels = read_json(self.library.root / "_data/translations.json")

    def api(self, route, values):
        lib, git = self.library, self.git
        if route == "/api/list":
            return {**lib.listing(), "labels": self.labels["pt"],
                    "indexable": read_json(lib.root / "_data/site.json")["indexable"]}
        if route == "/api/get":
            return lib.get(values["id"], values["lang"])
        if route == "/api/new":
            return lib.new(values["lang"], values.get("id"), values.get("source"))
        if route == "/api/save":
            return lib.save(values["meta"], values["body"], values["revision"])
        if route == "/api/publish":
            return lib.publish(values["id"], values["lang"], values["revision"])
        if route in {"/api/unpublish", "/api/delete"}:
            identifier, language = values["id"], values["lang"]
            record = lib.get(identifier, language)
            if record["published"] and record["revision"] == values["revision"]:
                self.online.remember_removal(identifier, language)
            return lib.remove(identifier, language, values["revision"], route == "/api/unpublish")
        if route == "/api/sync/status":
            return self.online.status()
        if route == "/api/sync/review":
            return self.online.review(values["id"], values["lang"], values["present"])
        if route == "/api/sync/send":
            return self.online.send(values["token"])
        if route == "/api/sync/check":
            return self.online.check(values["id"], values["lang"])
        if route == "/api/category":
            return lib.add_category(values["id"], values["pt"], values["en"])
        if route == "/api/illustrations":
            return Illustrations(lib.root).listing()
        if route == "/api/illustrations/edit":
            return Illustrations(lib.root).edit(values["id"], values["metadata"])
        if route == "/api/settings":
            lib.set_indexing(values["indexable"])
            return {}
        if route == "/api/preview":
            meta, body = {**values["meta"], "status": "draft"}, values["body"]
            validate_post(meta, body, "draft")
            post = Post(meta, body)
            categories = lib.categories()
            if post.category and post.category not in categories:
                raise ValueError("Escolha um assunto cadastrado.")
            return {"html": article(post, "/", self.labels[post.lang], categories),
                    "words": len(WORDS.findall(plain_text(render_markdown(body))))}
        if route == "/api/validate":
            return {"count": lib.validate()}
        if route == "/api/commit/review":
            return git.commit_review()
        if route == "/api/commit":
            return {"commit": git.commit(values["token"], values["files"], values["message"])}
        if route == "/api/push/review":
            return git.push_review()
        if route == "/api/push":
            git.push(values["token"])
            return {}
        raise ValueError("Operação inexistente.")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def host_valid(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def respond(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def json(self, status, data):
        self.respond(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        if not self.host_valid():
            self.json(403, {"error": "Somente o endereço local do editor é aceito."})
            return
        lang = None
        try:
            route = unquote(urlsplit(self.path).path)
            parts = PurePosixPath(route).parts
            if ("\\" in route or "\0" in route or is_private(route) or any(part.startswith(".") for part in parts)
                    or not route.startswith("/") or route.startswith("//")):
                raise FileNotFoundError
            lib = self.server.library
            root = lib.root
            if len(parts) > 1 and parts[1] in LANGUAGES:
                lang = parts[1]
            if route == "/":
                html = (root / "tools/editor/editor.html").read_bytes().replace(
                    b"__SESSION_TOKEN__", self.server.token.encode())
                self.respond(200, html, "text/html; charset=utf-8")
                return
            if route in {"/editor.css", "/editor.js", "/illustrations.js", "/sync.js"}:
                source = root / "tools/editor" / route[1:]
            elif route.startswith(GOBY_IMAGE_PREFIX):
                name = route.removeprefix(GOBY_IMAGE_PREFIX)
                variant, _, filename = name.rpartition("/")
                key = goby_image_id(GOBY_IMAGE_PREFIX + filename)
                if not key or variant not in {"", "thumbs", "display"}:
                    raise FileNotFoundError
                with self.server.lock:
                    source = Illustrations(root).variant(key, variant or "web")
            elif route.startswith("/assets/images/posts/") and len(parts) == 5:
                source = lib.media / parts[-1]
                if not source.is_file():
                    source = root / route[1:]
            elif route.startswith(("/assets/css/", "/assets/js/", "/assets/fonts/", "/assets/images/", "/assets/audio/")):
                source = root / route[1:]
            elif route in {"/pt", "/en"} or route.startswith(("/pt/", "/en/")):
                source = lib.site / route[1:]
                if source.is_dir():
                    if not route.endswith("/"):
                        self.send_response(308)
                        self.send_header("Location", route + "/")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    source /= "index.html"
            else:
                raise FileNotFoundError
            if not lib.trusted(source).is_file():
                raise FileNotFoundError
            mime = mimetypes.guess_type(source.name)[0] or "application/octet-stream"
            if source.suffix == ".js":
                mime = "text/javascript"
            if mime.startswith("text/"):
                mime += "; charset=utf-8"
            self.respond(200, source.read_bytes(), mime)
        except (OSError, ValueError):
            if lang:
                error_page = self.server.library.site / lang / "404.html"
                if error_page.is_file():
                    base = f'<head><base href="/{lang}/">'.encode()
                    html = error_page.read_bytes().replace(b"<head>", base, 1)
                    self.respond(404, html, "text/html; charset=utf-8")
                    return
            self.json(404, {"error": "Arquivo local não encontrado."})

    def do_POST(self):
        if (not self.host_valid() or self.headers.get("Origin") != self.server.origin
                or not hmac.compare_digest(self.headers.get("X-Editor-Token", ""), self.server.token)):
            self.json(403, {"error": "Reabra o editor neste endereço local."})
            return
        route = urlsplit(self.path)
        upload = route.path == "/api/image"
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= (IMAGE_LIMIT if upload else MAX_JSON):
                raise ValueError("O arquivo ou texto ultrapassa o limite.")
            raw = self.rfile.read(length)
            with self.server.lock:
                if upload:
                    options = parse_qs(route.query)
                    output = self.server.library.upload(
                        raw, options.get("optimize") == ["1"], options.get("preserve") == ["1"])
                else:
                    values = json.loads(raw)
                    if not isinstance(values, dict):
                        raise ValueError("Dados inválidos.")
                    output = self.server.api(route.path, values)
            self.json(200, output)
        except (ValueError, KeyError, TypeError) as exc:
            self.json(400, {"error": str(exc)})
        except OSError:
            self.json(500, {"error": "Falha de leitura ou gravação. Confira se outro programa está usando os arquivos."})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with EditorServer(args.port) as server:
        print(f"Editor local: {server.origin}", flush=True)
        print("Mantenha esta janela aberta. Pressione Ctrl+C para encerrar.")
        if not args.no_browser:
            webbrowser.open(server.origin)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

