# Arquitetura e manutenção

## Estrutura

| Caminho | Função |
| --- | --- |
| `content/pt/` e `content/en/` | Versões públicas em Markdown com cabeçalho JSON |
| `_data/` | Traduções da interface, assuntos bilíngues e configurações |
| `assets/` | Estilos, JavaScript, fontes, imagens e áudio |
| `tools/content.py` | Validação, renderização e leitura do formato de conteúdo |
| `tools/build.py` | Geração das páginas, índices de busca e feeds RSS |
| `tools/editor/` | Servidor loopback, editor web, armazenamento e revisão Git |
| `_site/` | Saída regenerável para o GitHub Pages |
| `.local/` | Rascunhos, uploads privados, originais opcionais e dados temporários |
| `.github/workflows/pages.yml` | Build e deploy em pushes no `main` e execução manual com GitHub Actions |
| `tests/` | Testes de build, conteúdo, privacidade, editor e fluxo de revisão Git |

O Python monta páginas HTML completas. Navegação, artigos, estante temática e fragmentos estão disponíveis com JavaScript desativado. Busca, filtros, detecção inicial de idioma, preferências e seleção aleatória usam JavaScript local. Com JavaScript desativado, **Ao acaso** abre a publicação mais recente como alternativa. Os textos e os índices de cada edição são independentes. O site pode ser servido em uma subpasta e usa caminhos relativos. O RSS usa `SITE_URL` ou o endereço local de teste `http://127.0.0.1:8000`.

## Conteúdo e URLs

Cada arquivo Markdown tem um bloco JSON delimitado por linhas com três hífens. Exemplo mínimo:

```markdown
---
{
  "id": "mapa-de-correntes",
  "lang": "pt",
  "status": "published",
  "date": "2026-10-12",
  "format": "note"
}
---

Uma observação que vale guardar.
```

O exemplo pode ser salvo em `content/pt/mapa-de-correntes.md`. A URL é `/pt/texto/mapa-de-correntes/`. A tradução fica em `content/en/mapa-de-correntes.md`, com `lang: en` no JSON e URL `/en/writing/mapa-de-correntes/`. Caminhos internos no texto, como `[Mapa](/pt/texto/mapa-de-correntes/)`, são interpretados a partir da raiz do projeto. Use `related` com uma lista de identificadores. O artigo mostra somente relações disponíveis no mesmo idioma.

Campos opcionais: `title`, `subtitle`, `category`, `tags`, `keywords`, `format`, `maturity`, `cover`, `cover_alt`, `cover_caption`, `signature`, `updated`, `links_note`, `references`, `history`, `related` e `demo`. Tags, palavras-chave e relações são listas JSON, e `demo` é booleano. Datas seguem `AAAA-MM-DD`. Uma capa local em `/assets/images/posts/` pede `cover_alt`. Assuntos são cadastrados com o mesmo identificador e rótulos distintos em `_data/categories.json`.

O Markdown comporta tabelas, notas de rodapé, listas, links, citações, código, HTML editorial limitado a elementos sanitizados e matemática em `$...$` ou linhas delimitadas por `$$`, renderizada como MathML. Pode-se usar `<figure>`, `<img>` e `<figcaption>` para uma imagem com legenda. Links para artigos indisponíveis são reduzidos ao texto do link no build e registrados no diagnóstico. Outros links locais quebrados causam erro de validação.

## Validação e isolamento

- O build lê apenas versões públicas, rejeita estados de rascunho em `content/` e audita caminhos privados no índice em um checkout com Git disponível. Do diretório de publicações, leva apenas o HTML e os índices gerados. Copia imagens de publicações por referência, além das fontes e dos elementos fixos de identidade.
- A Escrivaninha escuta em `127.0.0.1` com porta variável e valida a origem e o token de sessão das operações. O fluxo editorial local funciona offline. Ao enviar ao GitHub, o editor usa a autenticação configurada no Git. A verificação do deploy consulta a API pública do GitHub e o estado fica em `.local/sync-state.json`.
- O salvamento usa substituição de arquivo e verificação de revisão para evitar que duas abas sobrescrevam silenciosamente o mesmo rascunho. Publicar valida a saída antes de concluir, com restauração dos arquivos alterados se o build falhar.
- O Git integrado valida o estado local e exige confirmação para a seleção de arquivos do commit. A seleção preparada também precisa gerar um build válido. O envio revisa os commits alcançáveis a partir do branch atual e usa o remoto e branch configurados. A autenticação interativa pode ser concluída via GitHub Desktop.
- O workflow roda após push no `main` sem filtros de caminhos e aceita execução manual. O build recria a saída `_site/` e o artefato contém apenas essa saída, de modo que remoções desaparecem no próximo deploy confirmado.

## Dependências e licenças

| Dependência | Uso | Licença |
| --- | --- | --- |
| Python 3.12+ | Build e servidor local | PSF |
| Markdown | Processamento Markdown | BSD-3-Clause |
| nh3 | Sanitização HTML | MIT |
| Pillow | Importação e otimização de imagens | MIT-CMU |
| PyMdown Extensions | Reconhecimento de expressões matemáticas | MIT |
| latex2mathml | Conversão para MathML | MIT |
| PyYAML | Dependência transitiva de PyMdown Extensions | MIT |
| Git | Revisão, commit e envio pelo editor | GPL-2.0 |
| Lora, Caveat e Alegreya Sans | Fontes locais | SIL Open Font License 1.1 |

As versões Python diretas estão em `requirements.txt`. As fontes foram obtidas do Fontsource 5.3.0, com licenças incluídas em `assets/fonts/`. As famílias locais incluem o subconjunto latino usado em PT e EN. Navegadores podem recorrer às fontes de sistema para caracteres fora do subconjunto.

Para repetir o build com uma URL de produção:

```powershell
.venv\Scripts\python.exe -m tools.build --site-url https://exemplo.github.io/unfished-thoughts
```

