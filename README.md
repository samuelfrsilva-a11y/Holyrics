# AD Kasper 11

Mesa de projeção para igrejas, versão candidata 11.0.0-rc.1. O operador prepara versículos, hinos e louvores e envia os slides para uma segunda janela no mesmo computador. O painel também pode rodar no GitHub Pages.

## Abrir e projetar

Extraia o ZIP. No Windows x64, abra **Abrir-AD-Kasper.exe** e mantenha a janela do iniciador aberta. O iniciador abre o painel e a saída pelo Google Chrome instalado (detectado pelo Registro do Windows e pelas pastas padrão; sem Chrome, usa o navegador padrão do sistema; o painel e a saída usam o mesmo perfil do Chrome). Dados salvos antes no Edge (edições da Bíblia importadas, preferências, perfis de voz) não migram sozinhos: abra cada edição da Bíblia de novo no Chrome e confira as configurações uma vez e aceita conexões apenas do próprio computador. Na ausência desses navegadores, abre o site pelo navegador padrão. As edições Igreja e Distribuição usam portas locais distintas para manter seus acervos separados.

Para desenvolvimento, execute na raiz e abra o endereço abaixo. Chrome ou Edge oferecem os recursos de projeção mais completos.

```powershell
py -m http.server 8080 --bind 127.0.0.1
```

[http://127.0.0.1:8080](http://127.0.0.1:8080)

1. Conecte o projetor e escolha **Win + P → Estender** antes de abrir o executável. O iniciador posiciona a saída em tela cheia na primeira tela secundária. Com um único monitor, abre a saída em janela para o operador continuar usando o painel.
2. Pelo link do site, com o projetor em **Win + P → Estender**, a saída abre ao entrar, vai para a tela do projetor e mostra o papel de parede. O primeiro clique ou tecla em qualquer lugar do painel a coloca em tela cheia, sem levar o mouse até o projetor. Na primeira vez, o Chrome ou o Edge pede duas autorizações para o endereço do site: **pop-ups** (ícone de pop-up bloqueado na barra de endereço → Sempre permitir) e **gerenciar janelas em todas as telas** (aparece no primeiro clique no painel → Permitir). Sem a segunda, arraste a janela até o projetor e o próximo clique no painel completa a tela cheia. A saída nunca entra em tela cheia sozinha na mesma tela do painel. Se o operador sair da tela cheia, **Ver projeção** a restaura. Se surgir **Aguardando interação**, clique no painel.
   Para abrir já em tela cheia, sem nenhum clique, como no Holyrics, abra `tools/Projecao-automatica-ativar.reg` uma vez no computador da igreja e confirme o aviso do Windows. O arquivo libera somente o endereço do site, no Chrome e no Edge, pelas políticas `PopupsAllowedForUrls`, `WindowManagementAllowedForUrls` e `AutomaticFullscreenAllowedForUrls`. Confira em `chrome://policy` ou `edge://policy`. O navegador passa a exibir “Gerenciado pela sua organização”. O Edge não aplica essas políticas a perfis conectados com uma conta Microsoft pessoal. `tools/Projecao-automatica-desfazer.reg` remove as liberações. Em outro endereço, troque o endereço nos dois arquivos.
3. Em hinos, louvores e versículos, o **primeiro clique seleciona** o item e o prepara, e o **segundo clique projeta**. Na Bíblia, **Shift + clique** estende a seleção a um intervalo. A seleção preparada aparece na **prévia**, nunca na saída: só **Projetar** (ou Enter) a envia. **Anterior** e **Próximo**, assim como as setas, andam a partir do que está no telão e não projetam a seleção preparada.
4. Os botões **Tela preta (B)** e **Voltar à logo (Esc)** ficam sob a prévia. **Tela branca (W)**, **Ocultar prévia** e a escolha do papel de parede ficam em **Mais controles** (os três pontos). Quando a projeção está aberta, ela preserva o último quadro durante uma recarga do painel e devolve o contexto ao operador.

## O painel em três colunas

À esquerda, o menu com as abas (Bíblia, Harpa Cristã, Louvores, Internet, Roteiros, Papel de parede e Configurações), a busca global (**Ctrl + K**), a ajuda (**?**) e o estado do acesso offline. Ao centro, a aba aberta: na **Bíblia**, o campo único de pesquisa rápida, o título do livro e do capítulo (abre o seletor com todos os livros e capítulos, inclusive o Salmo 150 sem passar página por página), a versão, a faixa de capítulos e a lista de versículos. À direita, a **prévia** com o estado real da saída (*projeção fechada*, *em espera*, *ao vivo* ou *coberta*), os controles de projeção, os **Fundos recentes** e o cartão do **Roteiro**.

No campo de pesquisa da Bíblia, escreva uma referência (`gn 1:1`, `jo 3:16-18`) ou uma palavra (`luz`). Uma referência válida com versículo se prepara sozinha. O texto abaixo do campo diz se ela é válida, está fora dos limites ou se a busca é por palavra. **Enter** projeta o que está preparado, uma única vez. **F2** continua abrindo a pesquisa rápida por livro, capítulo e versículo, com a confirmação em dois Enters. Escolher um **fundo recente** apenas o prepara: ele vai ao telão junto com o próximo **Projetar**. O botão do microfone fica no campo de busca da aba aberta e nunca liga a captura sozinho.

A projeção mostra o texto com fonte, cor, alinhamento e sombra definidos em **Configurações**, direto sobre o fundo escolhido, sem faixas nem molduras atrás das letras; o fundo padrão é o **Azul noturno**. Os fundos de imagem **Arco**, **Lago** e **Nuvens** e o tema do arco foram retirados da projeção: quem os tinha salvos volta ao padrão. `dados/fundos.js` continua embutindo a paisagem usada só na decoração do painel (offline e no iniciador do Windows, que só serve arquivos `.js`, `.css` e `.json`). Em **Configurações → Painel**, o **Modo leve** troca o desfoque por superfícies opacas; ele já inicia ligado em computadores com 4 GB de memória ou menos.

## Preparar um culto

**Roteiros** reúne um roteiro geral e os cinco repertórios por departamento. Adicione uma referência com intervalo ou escolha um hino, uma letra online ou um louvor local. Use as setas na linha para reordenar. Cada item guarda o texto dos slides no momento da inclusão. Editar o louvor original mantém a versão já preparada para o culto.

**Exportar roteiros** gera um JSON portátil com todos os grupos. **Importar roteiros** valida o arquivo inteiro e mescla itens pelo identificador e pela origem dentro de cada grupo. Um item existente conserva a versão local. A biblioteca em **Louvores** possui exportação e importação próprias. Mídias, aparência, favoritos e intervalo do automático permanecem no perfil do navegador.

Na **Bíblia**, pressione **F2** ou comece a digitar o livro. As setas alternam entre livro, capítulo e versículo, como no Holyrics: **↑ ou ←** volta ao campo anterior mantendo o que já foi digitado, e **↓ ou →** confirma o campo atual e avança. As setas não alteram os números. Com mais de um livro possível, o destacado é o que Enter ou ↓ escolhem. Continue digitando para trocar. Enter confirma o livro e depois o capítulo. No versículo, o primeiro Enter mostra o texto só para o operador. Confira e pressione Enter novamente para projetar. Esc cancela. Mudar o versículo pede nova conferência. O mesmo vale para uma referência completa digitada em **Ir para referência**, como `1co 13:4-7`. **Comparar** mostra as duas edições na conferência.

Em **Internet**, pesquise pelo título, pelo artista ou por um trecho da letra, como “tu és tudo o que eu mais quero”. Só aparecem louvores e hinos cristãos: o gênero vem do Letras.mus.br, e resultados de outras fontes são aceitos quando o intérprete é gospel ou a letra tem vocabulário cristão. Clipes, karaokês, playbacks e versões instrumentais são descartados. Palavras do título e do artista podem vir fora de ordem. Um resultado encontrado pela letra mostra o verso correspondente. O Letras.mus.br localiza a música pelo trecho e o LRCLIB fornece a letra completa. A lista principal mostra gravações com letra disponível. Expanda **Consultar gravações sem letra confirmada** para pesquisar a letra de outras gravações. Selecione um resultado para conferir a letra completa e depois clique em **Projetar primeira estrofe**. Letras salvas na biblioteca também podem ser encontradas por um trecho mesmo sem conexão. A cobertura de trechos de letras nas pesquisas online depende do catálogo consultado. Na **Harpa Cristã** e em **Louvores**, a busca aceita número, título ou um trecho da letra. Acentos e pontuação são ignorados, e os resultados pelo título aparecem antes dos encontrados pela letra.

**Automático** está disponível para a Harpa e para louvores obtidos pela Internet, inclusive depois de salvá-los ou adicioná-los a um roteiro. Cada slide dura o tempo previsto para cantá-lo, com pausa entre as estrofes. Nos louvores da internet o tempo vem da gravação (letra sincronizada ou duração da faixa do LRCLIB). Na Harpa, que não tem áudio, o tempo é estimado pelas sílabas de cada estrofe. A coluna lateral mostra o tempo de cada slide e o total previsto. **Devagar (80%)**, **Normal (100%)** e **Acelerado (130%)** ajustam o andamento. Use **+ / −** para passos de 10%, de 50% a 200%. **A** pausa e retoma. Projetar uma referência bíblica desliga o automático. O modo de voz (ícone do microfone no cartão do automático) acompanha o canto pelas palavras reconhecidas, usa o mesmo reconhecimento do assistente de voz e continua experimental: depende do navegador, das permissões e do serviço de reconhecimento. Em **Configurações → Assistente de voz** a sensibilidade do acompanhamento vai de 1 a 9 (padrão 6) e pode ser restaurada.

## Assistente de voz

Durante o culto, o dirigente diz “Irmãos, vamos abrir em Lucas doze, versículo seis” e o operador vê Lucas 12:6 pronto para conferir ou já projetado, conforme o destino escolhido. Também funciona para anunciar um hino da Harpa (“Harpa Cristã, trezentos e cinco”) e acompanhar o canto. O botão do microfone, no campo de busca, abre um painel compacto que ocupa o lugar dos cartões de baixo e pode ser recolhido. Nada do painel aparece na tela da igreja.

**Modo de escuta** (começa em **Manual**, com o microfone desligado; o modo Manual nunca pede acesso ao microfone):

| Modo | O que reconhece |
| --- | --- |
| Manual | Nada. A operação tradicional segue como sempre. |
| Inteligente | Referências bíblicas, mudanças de versículo e anúncios da Harpa. Durante o canto, texto muito parecido com o hino projetado não é tratado como comando. |
| Pregação | Referências, “agora o versículo oito”, “voltemos ao anterior”, “vamos ler do dez ao quinze” e, se marcado, **Acompanhar a leitura**. |
| Harpa Cristã | Anúncio do hino, “segunda estrofe”, “repita o coro”, “última estrofe” e, se marcado, **Acompanhar o canto**. |

Escolher um modo não liga o microfone. A escuta só começa em **Ligar escuta**, e o painel avisa antes que o Chrome ou o Edge podem enviar o áudio a um serviço online de reconhecimento de voz. Este programa não grava áudio e não guarda o que foi dito. O histórico mostra só as referências e os hinos da sessão e tem o botão **Limpar**.

**Destino da ação** (volta sempre para **Conferir antes** ao ligar a escuta):

- **Conferir antes.** O painel mostra a proposta com o texto do versículo ou do hino. A saída ao vivo não muda até **Projetar** (ou Enter com a proposta em foco). **Cancelar** ou Esc com o foco na proposta descartam sem mexer nos outros atalhos: o Esc de sempre (papel de parede) continua valendo fora da proposta. A proposta expira em 45 s.
- **Projetar automaticamente** (escolha explícita, só com a escuta ligada). Só vai direto ao telão o comando completo, existente na edição ativa e finalizado. Ficam para conferência: hino identificado só pelo título, “o versículo oito” dito sem palavra de comando (“agora”, “vamos”…), estrofe de um hino que ainda não está no telão e qualquer pedido enquanto há tela preta, branca ou papel de parede ativos. Uma referência só de capítulo (“Lucas capítulo doze”) apenas prepara o capítulo, nunca projeta nem presume o primeiro versículo. Com a projeção fechada, o item é preparado e o painel avisa para abrir a saída; nenhuma janela é aberta a cada fala.

Ações manuais têm prioridade. Esc, trocar de item, trocar de edição, preto, branco, pausar e desligar a escuta cancelam o que estiver pendente, e uma resposta do reconhecedor que chegar depois é descartada.

**O que o assistente entende.** Números por extenso e em algarismos, ordinais (“versículo primeiro”) e livros numerados (“primeira carta aos Coríntios”, “segunda de Pedro”). Diferencia Jó de João, João de 1, 2 e 3 João e livros numerados entre si; “Pedro” ou “Reis” sem o número não identificam o livro. Livros de um capítulo só (Judas, Filemom, Obadias, 2 e 3 João) aceitam “Judas 24” como o versículo 24 do capítulo 1. “Capítulo três **e** versículo dezesseis” traz o versículo, e nomes que o reconhecedor costuma errar (“ebreus”, “efésio”, “filipense”, “coríntio”) também são aceitos. Frases divididas em vários resultados são juntadas, e uma correção dita a tempo (“versículo seis… desculpa, oito”) vale no lugar do número errado. Pedidos negados (“não abram em Lucas 12:6”), referências inexistentes (“João 99:200”), intervalos invertidos e hinos inexistentes não mudam nada; o painel só informa o motivo. Fala solta também vale: “Lucas 5 e 4”, “Lucas cinco, a partir do verso quatro”, “capítulo de número cinco, versículo de número quatro”, “Lucas capítulo cinco, acompanhe comigo o versículo quatro”, hesitações (“é”, “hum”), repetições (“Lucas, Lucas cinco”), “ponto” e “dois pontos”, “versículos quatro e cinco” e erros de transcrição no nome do livro (“lukas”, “mateos”) ou no número (“sinco”, “quato”). “Vinte e quatro” é sempre o capítulo 24 (para 20:4 diga “vinte, versículo quatro”). Nome aproximado, sigla (“Gn”, “1 Co”) ou livro e número no meio de uma conversa, sem pedido, vão para confirmação em vez de projetar sozinhos. Se o versículo vier numa fala separada depois de uma pausa (“João capítulo três… versículo dezesseis”), ele completa o capítulo aberto por até 15 segundos, também com confirmação. A cobertura é medida em `tests/test_nlu_corpus.py`: 4.508 frases geradas nos 66 livros (100% corretas), 290 com erros de transcrição (100%), 48 conversas sem referência (0 falsos positivos), 0,02 ms por frase; é teste de texto, não de áudio real. “O versículo oito” e “o anterior” partem da última seleção confirmada ou escolhida à mão, e valem só enquanto a Bíblia é o item aberto.

**Acompanhar a leitura** compara sequências de palavras ouvidas com o versículo atual e os próximos na edição ativa e avança quando há evidência de continuidade. Só vale com uma leitura bíblica já projetada. Pausa em comentários, divergências, silêncio longo e trechos que existem também em outro capítulo (citação paralela). Nunca avança por tempo. Versículos quase iguais (como João 3:3 e 3:5) não causam saltos, e o que o reconhecedor repete no resultado final de uma frase não conta duas vezes. Se a leitura seguir adiante enquanto o acompanhamento está pausado, um trecho longo e único de um dos próximos oito versículos o reencontra sozinho. **Acompanhar o canto** reaproveita o motor de voz do automático: avança quando o fim da estrofe é cantado, não salta para um refrão repetido, ignora silêncio, instrumental e fala sem correspondência e, depois de pausar, só volta a andar com nova evidência. Ele alinha a letra do slide ao que foi ouvido palavra por palavra: uma palavra engolida ou trocada pelo reconhecedor (inclusive a última do slide) não impede o avanço, e, se a pessoa já cantou bem além do slide da tela, ele procura nos slides seguintes. O avanço por tempo continua sendo outra opção.

**Áudio da mesa.** A Soundvoice MR-122 RUBI chega ao notebook como **uma única mixagem USB**. O painel não oferece escolha entre os cinco microfones (canais 1 e 2 sem fio; 4, 5 e 6 com fio; o canal 3 segue sem identificação), e a posição dos faders MAIN não garante o que chega pela USB. **Testar entrada** mostra os níveis L e R (ou um medidor mono) e avisa **Silêncio**, **Sinal baixo** ou **Saturando**. O aviso de saturação só aparece quando o pico encosta no limite por cerca de 0,6 s seguidos; um estalo isolado da fala não conta. Se ele ficar aceso, baixe o ganho do canal na mesa USB. Nada é gravado nem enviado às caixas nem tocar nas caixas. O reconhecimento de voz do navegador só aceita a entrada padrão do Windows e do navegador: por isso a escolha em **Entrada de áudio** alimenta só o medidor, o painel avisa quando ela difere da padrão e o seletor de canal (esquerdo, direito ou soma) fica desativado. Para ouvir a mesa, defina-a como entrada padrão em *Configurações do Windows → Sistema → Som → Entrada* e confira no ícone do cadeado do navegador (*Microfone*). Se a entrada sumir (cabo USB solto), a escuta para e o painel mostra **Sem conexão**; nada volta sozinho para o microfone do notebook. O Chrome encerra a escuta sozinho depois de alguns segundos sem fala (hino instrumental, oração): isso é normal e ela volta sozinha, sem contar como falha. Só quedas rápidas e repetidas (seis em um minuto, sem a escuta chegar a funcionar por cinco segundos) desligam a escuta; então o painel avisa **Sem conexão** e espera **Tentar novamente**.

**Estados:** Desligado, **Ouvindo**, **Aguardando confirmação**, **Pausado**, **Sem conexão** e Indisponível (permissão negada ou navegador sem reconhecimento de voz). Cada um tem ícone e texto próprios.

### Ensaio de cinco minutos

Faça antes do culto, com a mesa e o projetor ligados. Comece sempre em **Conferir antes**.

1. **Entrada (1 min).** Defina a mesa como entrada padrão no Windows. Abra o painel de voz (botão do microfone, no campo de busca), escolha **Inteligente**, selecione a mesa em **Entrada de áudio** e use **Testar entrada**. Fale em cada microfone, um de cada vez (os outros canais com o fader baixo): o medidor deve ficar em **Sinal bom**, sem **Silêncio** nem **Saturando**. Anote quais canais passam pela USB.
2. **Cada microfone sozinho (1 min).** Com **Ligar escuta**, diga em cada microfone “Lucas doze, versículo seis”. A proposta deve ser Lucas 12:6. Cancele cada proposta.
3. **Voz com teclado e voz com violão (1 min).** Repita a frase com o teclado tocando e depois com o violão. Anote em que volume do instrumento a frase deixa de ser reconhecida. O software não separa instrumentos da voz.
4. **Instrumentos sem voz (30 s).** Toque teclado e violão sem ninguém falar. Nenhuma proposta pode aparecer.
5. **Hino com refrão repetido (1 min 30 s).** Em **Harpa Cristã**, diga “Harpa Cristã, quinze” e confirme. Marque **Acompanhar o canto** e cante a estrofe 1, o coro e o coro de novo: a letra deve avançar para o coro e ficar na estrofe 2 sem saltar.
6. **Projeção automática (30 s).** Só se tudo acima passou, escolha **Projetar automaticamente** e teste “Evangelho de João capítulo três verso dezesseis”. Volte para **Conferir antes** depois do ensaio.

**Voltar ao modo manual.** Escolha **Manual** (a escuta desliga) ou clique em **Desligar escuta**. B, W, Esc, as setas e a busca F2 funcionam em qualquer modo.

**Reverter a atualização preservando o acervo.** Roteiros, louvores, favoritos e a aparência ficam no navegador, no endereço e no perfil de sempre. Antes de atualizar, use **Exportar roteiros** e, em **Louvores**, **Exportar**. Para voltar à versão anterior no GitHub Pages, publique de novo os arquivos da versão anterior no mesmo endereço (inclusive o `sw.js` dela) e reabra o painel depois do culto: o aviso “Atualização pronta” confirma que o navegador baixou e verificou a troca. Não limpe os dados do site. Na instalação local do Windows, troque a pasta do programa e, se o acervo não aparecer, reimporte os arquivos exportados.

**Limitações.** O reconhecimento é o do navegador (Chrome ou Edge) e pode errar com instrumentos ao fundo ou sala com eco; não há porcentagem de confiança porque o navegador não fornece uma medida confiável. A precisão com a mesa da igreja só pode ser medida no ensaio acima. Reduzir ruído e detectar fala foram deixados nos padrões do navegador: nada disso foi avaliado com áudio real e por isso nada foi ativado por conta própria. Sem internet o reconhecimento não funciona; a operação manual e os acervos offline continuam.

## Edições e uso offline

| Edição | Conteúdo inicial | Uso pretendido |
| --- | --- | --- |
| Igreja | Harpa do projeto, conexão às três edições originais e busca online | Atualizar a instalação existente |
| Distribuição | Catálogos vazios, importação local, busca de letras sob demanda e identidade neutra | Pilotos com o acervo autorizado de cada cliente |

Em HTTPS ou localhost, o aplicativo verifica os arquivos da edição antes de disponibilizá-los offline. Abra cada tradução com internet ao menos uma vez ou importe o arquivo. Confira **disponível offline** ao lado da edição. Mídias enviadas como arquivo ficam no navegador. Mídias por URL, consultas online e reconhecimento de voz podem precisar de rede. Para instalar uma atualização, feche as janelas do aplicativo depois do culto e reabra o painel.

**Formato bíblico.** Cada arquivo é uma lista de 66 livros em ordem canônica protestante. Cada livro contém a chave `chapters`, uma lista de capítulos, e cada capítulo é uma lista de textos em ordem de versículo. Escolha em Configurações a sigla correspondente à tradução real. O programa verifica a estrutura. A correspondência editorial é responsabilidade de quem importa. Para a Harpa, veja o exemplo em `dados/harpa-modelo.json`.

**Conteúdo de terceiros.** A edição Igreja preserva o catálogo e as fontes do projeto de origem. A edição Distribuição omite a base de 640 hinos, os downloads automáticos de traduções e o emblema da igreja. Confirme com os titulares as permissões de uso, exibição e redistribuição do material que acompanhar uma oferta comercial. Os testes técnicos cobrem o programa. As avaliações de igrejas e a validação do produto no mercado são etapas posteriores.

- [Permissões da Biblica](https://www.biblica.com/permissions/)
- [Condições da ACF pela Sociedade Bíblica Trinitariana do Brasil](https://biblias.com.br/direitos-autorais)
- [Fonte da Harpa utilizada na versão original](https://github.com/DanielLiberato/Harpa-Crista-JSON-640-Hinos-Completa)
- [Dados bíblicos utilizados na versão original](https://github.com/thiagobodruk/biblia/tree/16ac7ec8831f8d19162bb320740e536c1bc8e21a)

## Atualizar o GitHub Pages

A base desta revisão é o repositório **samuelfrsilva-a11y/Ad-Geral**, commit `f084b09149d1968ff2847a6a40dead1877d00d29`, de 28/11/2026. Copie os arquivos web da edição Igreja para a raiz do projeto, mantendo `index.html`, `sw.js`, `projetor.html` e as pastas `css`, `js` e `dados` na mesma posição. O executável serve apenas à instalação local. Antes de publicar, teste em uma branch. O caminho atual do Pages e o perfil do navegador possibilitam reaproveitar os dados da igreja. A migração lê os departamentos da v9 na primeira abertura e grava o novo formato em uma transação IndexedDB.

Ao alterar qualquer arquivo web, regenere `sw.js`. A validação por hash impede instalar uma versão incompleta durante uma atualização. Para usar o cache verificado, sirva os arquivos como foram gerados.

## Arquitetura e referências de projeto

- `js/projection.js` e `js/projetor.js` pareiam as janelas e sincronizam saída, comandos, modo de tela e navegação. `js/render.js` e `css/stage.css` renderizam o mesmo slide no painel e no projetor.
- `js/library.js` controla a seleção de itens e registra ações da barra lateral. `js/repertoire.js` é responsável pelo modelo portátil, migração e transações. `js/departamentos.js` cuida da interface dos roteiros.
- O assistente de voz separa captura, interpretação, validação e execução. `js/voice-speech.js` é o único serviço de reconhecimento (uma sessão por vez, com limite de reconexões). `js/voice-audio.js` só mede a entrada. `js/voice-nlu.js` transforma texto em intenção, sem tocar na interface, e roda sem microfone. `js/voice-follow.js` acompanha a leitura bíblica. `js/voice.js` junta as frases, valida, executa pelos mesmos caminhos da interface manual (`H.bible.goto`, `H.harpa.lib.select`, `H.rail`) e controla o painel (`css/voice.css`).
- `js/catalog.js` contém validadores de importação. Bíblia, Harpa, louvores, fontes online, automático e papel de parede mantêm módulos próprios. `config.js` define as integrações da edição.
- A separação entre **prévia** e **ao vivo** do Quelea e o modelo de slide de saída do FreeShow orientaram a solução. A implementação deste produto usa o código do AD Kasper e os recursos do navegador. [Quelea, PreviewPanel](https://github.com/quelea-projection/Quelea/blob/4b3b8276f4dae44e5b0d30fceecfcbb646c577b6/Quelea/src/main/java/org/quelea/windows/main/PreviewPanel.java) · [FreeShow, modelo de saída](https://github.com/ChurchApps/FreeShow/blob/main/src/types/Show.ts)

## Testar e gerar versões

O site é estático e funciona sem instalar ferramentas de desenvolvimento. Para executar os testes no Windows, use Python 3.10 ou superior.

```powershell
py -m pip install -r tests/requirements.txt
py -m playwright install chromium
py tools/release.py --check
py -m unittest discover -v -s tests
```

Os testes iniciam um servidor em uma porta livre e usam janelas reais do Chromium. `tests/test_voice.py` troca o reconhecedor do navegador por um duplo que entrega transcrições pelo mesmo serviço da produção e usa os dispositivos de áudio falsos do Chromium para o medidor: é teste de transcrição e de captura simulada, não de acústica da mesa. Cobre também a atualização de uma instalação existente sem perder os dados locais e o conteúdo dos pacotes. As fontes externas de texto são simuladas nos testes de regressão para que a conexão e as mudanças de catálogo não alterem o resultado. Use a variável opcional `CHROMIUM_BINARY` para indicar um Chromium instalado.

Para gerar os dois ZIPs estáticos (`AD-Kasper-11-Igreja.zip` e `AD-Kasper-11-Distribuicao.zip`), execute `py tools/release.py --out dist`. A pasta `Claude.md/` com as instruções de desenvolvimento não faz parte dos pacotes e está no `.gitignore`. Para incluir o iniciador Windows x64, instale Go e execute `py tools/release.py --out dist --windows`. O binário é compilado a partir de `tools/launcher.go` e `tools/desktop_windows.go`. O pacote da igreja inclui o código de manutenção e os testes. O pacote de distribuição leva os arquivos de execução.
