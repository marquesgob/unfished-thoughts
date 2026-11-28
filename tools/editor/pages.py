"""Read the public Pages workflow for the exact Git commit being checked."""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class Pages:
    def repository(self, remote_url):
        match = re.fullmatch(
            r"(?:https://github\.com/|ssh://git@github\.com/|git@github\.com:)"
            r"([a-zA-Z0-9_-]+)/([a-zA-Z0-9_.-]+)", remote_url,
        )
        if not match:
            raise ValueError("Configure um remoto do GitHub para publicar pelo editor.")
        owner, name = match.groups()
        return owner.lower(), name.removesuffix(".git").lower()

    def get(self, repository, path, **query):
        url = "https://api.github.com/repos/" + "/".join(repository) + "/" + path
        if query:
            url += "?" + urlencode(query)
        request = Request(url, headers={"Accept": "application/vnd.github+json",
                                        "User-Agent": "Unfinished-Thoughts-Escrivaninha"})
        try:
            with urlopen(request, timeout=6) as response:
                return json.load(response)
        except HTTPError as exc:
            if exc.code == 404:
                raise ValueError("O GitHub não disponibilizou o workflow. Confira Actions e Pages no repositório.") from exc
            if exc.code in {403, 429}:
                raise ValueError("O GitHub limitou a consulta. Aguarde ou confira o deploy na aba Actions.") from exc
            raise ValueError("O GitHub não respondeu à consulta do deploy. Tente novamente.") from exc
        except (URLError, TimeoutError, ValueError) as exc:
            raise ValueError("Não foi possível consultar o deploy. Verifique a conexão e tente novamente.") from exc

    def check(self, repository, sha):
        data = self.get(repository, "actions/workflows/pages.yml/runs",
                        branch="main", head_sha=sha, per_page=10)
        runs = [run for run in data["workflow_runs"] if run.get("head_sha") == sha
                and run.get("head_branch") == "main" and run.get("event") in {"push", "workflow_dispatch"}]
        if not runs:
            return "sent", "Aguardando o GitHub registrar a execução do workflow."
        run = max(runs, key=lambda item: (item["run_number"], item.get("run_attempt", 1)))
        if run["status"] != "completed":
            return "sent", "O GitHub Actions está preparando ou publicando o site."
        if run["conclusion"] != "success":
            return "deploy_error", "O workflow não concluiu com sucesso. Revise a execução na aba Actions."
        jobs = self.get(repository, f'actions/runs/{int(run["id"])}/jobs', filter="latest")["jobs"]
        if any(job["name"] == "deploy" and job["status"] == "completed" and job["conclusion"] == "success"
               for job in jobs):
            branch = self.get(repository, "git/ref/heads/main")
            if branch["object"]["sha"] != sha:
                return "query_error", "O main remoto já avançou. Use Fetch origin no GitHub Desktop e verifique o deploy novamente."
            return "confirmed", ""
        return "deploy_error", "O workflow terminou sem confirmar o job de deploy. Confira a aba Actions."

