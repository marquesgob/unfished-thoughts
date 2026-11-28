# Unfinished Thoughts...

Um jardim digital bilíngue na biblioteca subaquática de Goby. O site é gerado em HTML estático para o GitHub Pages. A Escrivaninha é o editor local de publicações.

## Começar no Windows

1. Instale Python 3.12 ou posterior, com acesso ao Python pelo terminal.
2. Abra `Abrir-Unfinished-Thoughts.bat` com um duplo clique. A primeira execução instala as dependências. Depois disso, a escrita, a prévia e o build local funcionam offline.
3. Use **Novo texto** para criar um rascunho. **Publicar localmente** coloca a versão no build local. A janela do editor precisa permanecer aberta enquanto você escreve.

As edições em português e inglês são independentes. Uma publicação pode sair em um idioma antes de ganhar tradução. Os rascunhos da Escrivaninha ficam em uma pasta local ignorada pelo Git.

- [Manual de utilização](docs/manual.md)
- [Arquitetura e manutenção](docs/tecnico.md)
- [Identidade visual e recursos](docs/identidade-visual.md)

## Galeria de ilustrações do Goby

1. Coloque o arquivo original em `assets/images/goby/`. A galeria reconhece PNG, WebP, JPEG, AVIF e GIF. Para facilitar a manutenção, prefira nomes como `mapa-da-torre.png` e mantenha o nome dos arquivos já usados nos textos.
2. Abra **Ilustrações do Goby** na Escrivaninha. Novos arquivos aparecem ao reabrir a galeria. Pesquise pelo nome ou pela descrição, ou filtre por categoria.
3. Selecione a arte e abra **Editar metadados** para salvar nome, descrição, categoria e textos alternativos em `_data/illustrations.json`.
4. Com uma publicação aberta, ajuste texto alternativo, legenda, alinhamento e tamanho. Use **Inserir no texto** ou **Usar como capa**.

A Escrivaninha gera miniaturas e versões WebP localmente, preservando os originais. O build inclui uma única versão de cada arte utilizada nas páginas públicas. O arquivo `reference.webp` é a referência preferida da galeria quando disponível. Na sua ausência, a galeria usa a referência canônica existente `3x4_goby.png`.

## Gerar e testar em um terminal

No Windows, depois da primeira inicialização do editor:

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m tools.build
.venv\Scripts\python.exe -m http.server 8000 --bind 127.0.0.1 --directory _site
```

Abra [o site local](http://127.0.0.1:8000/). Na Escrivaninha, use **Publicar online** ou **Atualizar publicação online** e confira a revisão antes de confirmar. O painel de sincronização distingue arquivo enviado de deploy confirmado.

No GitHub, selecione **Settings → Pages → Source → GitHub Actions**. Depois que [pages.yml](.github/workflows/pages.yml) estiver no `main` remoto, todo push nesse branch dispara um build e deploy. A execução manual continua na aba **Actions**. Envie a primeira atualização do workflow pelo GitHub Desktop se o editor indicar que o deploy automático ainda não está configurado.

Ao excluir ou despublicar um texto público, escolha se a operação fica neste computador ou se deve seguir para a revisão do envio. A remoção do site pode deixar o conteúdo no histórico Git. O [manual](docs/manual.md#publicar-no-github-pages) detalha a recuperação de falhas e o uso do GitHub Desktop.

O site pede aos buscadores que não o indexem por padrão. Um endereço GitHub Pages pode ser visitado por quem o conhecer. Rascunhos e originais privados ficam em `.local/`.
