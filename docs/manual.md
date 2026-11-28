# Manual da Escrivaninha

## Abrir e escrever

Com Python 3.12 ou posterior instalado, abra `Abrir-Unfinished-Thoughts.bat`. A instalação inicial usa a internet. Nas próximas sessões, mantenha a janela do terminal aberta enquanto usa a aba local do navegador. Para encerrar o editor, pressione Ctrl+C no terminal.

1. Clique em **Novo texto** e escolha português ou inglês.
2. Escreva no campo Markdown. A barra insere a estrutura para links, citações, tabelas, notas de rodapé, equações e outros formatos. A prévia usa as mesmas fontes e estilos do blog.
3. Use **Metadados** para escolher assunto, formato, maturidade, data, tags, capa e textos relacionados. **Criar assunto** pede um nome para cada idioma. A assinatura é opcional e usa apenas o texto inserido nesse campo.
4. O editor salva automaticamente após uma pausa. Use **Salvar rascunho** para gravar imediatamente. Aguarde a indicação de salvamento antes de fechar.
5. Use a aba do outro idioma para escrever uma tradução. As duas versões compartilham um identificador e podem ser publicadas em datas diferentes. Se preferir, deixe o título em branco.

Para inserir uma imagem ou uma capa, escolha o arquivo e informe o texto alternativo. A legenda é opcional. As cópias para a web são WebP e têm os metadados removidos. **Otimizar para a web** limita o maior lado a 1800 px. **Guardar uma cópia original** mantém o arquivo recebido em `.local/originals/`. O editor aceita imagens estáticas JPEG, PNG, WebP, GIF e AVIF até 18 MB. Para um GIF animado, prepare a mídia manualmente e verifique a licença.

Uma entrada com formato **Fragmento** também aparece no caderno Fragmentos. Use **Notas posteriores, referências e histórico editorial** para complementar um texto antigo. A maturidade **Rascunho** descreve o desenvolvimento de uma ideia e pode aparecer em um texto público. O estado **Rascunho privado** descreve onde o texto está salvo.

## Preparar uma publicação

Clique em **Publicar localmente** e confirme a versão atual. O editor valida o site e inclui as imagens utilizadas. Quando você edita um texto público, o salvamento automático cria uma revisão privada. Clique novamente em **Publicar localmente** para substituir a versão pública. **Visualizar site** abre o build local no navegador.

Em **Mais ações**, você pode duplicar um texto, despublicar uma versão mantendo um rascunho, ou excluir a versão com confirmação. Cada ação vale para o idioma selecionado. Se um texto público apontava para uma versão despublicada, o build preserva o texto do link, sem o endereço, até a versão voltar à estante.

## Publicar no GitHub Pages

O repositório deve estar no GitHub e a conta precisa ter permissão para configurar Pages.

1. Na Escrivaninha, use **Validar site** e **Visualizar site**.
2. Em **Git → Revisar commit**, confira os arquivos afetados e selecione os que fazem parte da publicação. Inclua as imagens e a definição de assunto novas, quando aplicável. Informe a mensagem e confirme **Criar commit**.
3. Em **Git → Revisar envio**, confira os commits, os arquivos e o branch de destino. Confirme **Enviar commits**. Se a autenticação local exigir abrir uma sessão interativa, use a alternativa abaixo.
4. No GitHub, faça a configuração inicial em **Settings → Pages → Build and deployment → Source → GitHub Actions**. Na aba **Actions**, abra o workflow **GitHub Pages** e selecione **Run workflow** no branch que recebeu o commit. Repita a execução do workflow para cada atualização que quiser colocar no ar.
5. Abra o endereço exibido na execução concluída e verifique as duas edições. O workflow usa o endereço informado pelo GitHub Pages, inclusive quando o repositório fica em uma subpasta. [Configurar a origem do GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

### Usar GitHub Desktop

Abra o repositório já clonado no GitHub Desktop. Em **Changes**, marque o texto público, as imagens relacionadas e os arquivos de configuração que você pretende enviar. Confira a lista, escreva a mensagem, clique em **Commit** e use **Push origin** quando estiver pronto. Para a primeira publicação, inclua o projeto e o workflow completos. Em seguida, execute o workflow no GitHub.

O editor usa a autenticação configurada no Git, sem gravar credenciais. Antes do primeiro commit público, confira o e-mail atribuído aos commits. Se desejar usar o endereço `noreply` fornecido pelo GitHub, configure-o na conta e no GitHub Desktop ou no Git. Essa mudança afeta commits futuros. [Configurar o e-mail de commit](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address)

## Privacidade e cópias

- `.local/drafts/` contém os textos privados. `.local/media/` guarda as versões web dos uploads, e `.local/originals/` guarda os originais que você optou por preservar. Faça backup dessas pastas localmente, de preferência em armazenamento protegido. Limpe cópias de imagens não usadas apenas quando tiver certeza de que nenhum rascunho precisa delas.
- O conteúdo público é lido de `content/pt/` e `content/en/`. Assim que o conteúdo é enviado a um repositório público, terceiros podem ler o código-fonte e o histórico. Excluir ou despublicar depois não garante a remoção de um commit anterior.
- Os metadados `noindex` iniciais são um pedido aos mecanismos de busca. Qualquer pessoa que tenha o endereço pode abrir o site público. A preferência pode ser alterada em **Configurações** no editor.

## Configurar som ambiente

Coloque um arquivo autorizado em `assets/audio/`. Use um nome simples como `agua-distante.ogg`. No campo `audio` de `_data/site.json`, cadastre o caminho e os rótulos:

```json
{
  "indexable": false,
  "audio": [
    {
      "id": "agua-distante",
      "file": "assets/audio/agua-distante.ogg",
      "pt": "Água distante",
      "en": "Distant water"
    }
  ]
}
```

Preserve o valor atual de `indexable` ao editar. Valide e publique de novo. O controle só aparece com faixas cadastradas. O visitante precisa apertar **Reproduzir** a cada carregamento. Faixa e volume ficam no navegador.

