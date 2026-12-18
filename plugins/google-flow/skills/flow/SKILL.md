---
name: flow
description: >-
  Ferramenta para gerar imagens (Nano Banana) e vídeos (Omni) no Google Flow pelo Chrome da própria pessoa gastando poucos tokens: gera uma a uma ou em lote, monta storyboard para aprovar, junta os vídeos num só e acompanha os gastos e os créditos que sobram em cada conta. Quem decide os prompts, a duração, o estilo e o formato é a pessoa; o Claude só escreve ou sugere prompts quando ela pede. Use sempre que for preciso gerar imagem ou vídeo no Flow, Nano Banana, Omni ou Veo do Flow, fazer vídeo de depoimento, UGC ou comercial com IA, continuar ou estender um vídeo já gerado, montar storyboard, unir vídeos gerados ou saber quanto crédito já foi gasto. Na primeira vez, conecta a conta e pergunta as preferências. Mostra o custo e pede confirmação antes de gastar crédito.
compatibility: Claude Code no computador da pessoa, com Python 3.10+, Playwright e Google Chrome. Não funciona no claude.ai pelo navegador (precisa abrir o Chrome local).
---

# Flow: imagens e vídeos no Google Flow

Robô que controla o Chrome da própria pessoa, já logado na conta Google dela, e faz os cliques do Flow (projeto, formato, modelo, enviar referência, gerar, esperar, baixar). O Claude dá uma ordem curta e recebe o arquivo pronto, em vez de operar a tela passo a passo (muito mais barato em tokens).

**Para que serve:** fazer o trabalho braçal do Flow (gerar, esperar, baixar, organizar, juntar) com poucos tokens e com os gastos sob controle. **Quem decide é a pessoa:** os prompts, quanto tempo cada vídeo tem, o estilo e o formato. Os prompts chegam prontos (ela escreveu, ou criou com o Claude na conversa antes de chamar a skill) e são usados exatamente como estão. Se ela pedir que o Claude escreva, há receitas de imagem e de vídeo em `receitas/`. Como o Flow e o Omni funcionam (referências, limite de fala, logo, marca): `referencias/dicas-flow-omni.md`.

## Primeiro uso (uma vez por computador)

Faça nesta ordem, explicando cada passo em linguagem simples.

**Onde rodar:** os comandos rodam da pasta do projeto (por exemplo `flow-projetos/<nome>`, dentro da pasta em que a pessoa trabalha), chamando o robô pelo caminho completo: `python "<pasta da skill>/scripts/flow.py" …`. Nos exemplos desta skill, `flow.py` é esse caminho. **Nunca grave imagens, vídeos nem `projeto.json` dentro da pasta da skill:** ela é trocada quando o plugin atualiza, e com ela iria o `.flow.json` de cada vídeo, que é o que permite estender depois.

1. **Instalar:** `python -m pip install playwright imageio-ffmpeg` (não precisa baixar navegador: usa o Chrome instalado). O `imageio-ffmpeg` é obrigatório: o robô usa o ffmpeg para estender, conferir (`quadro`) e juntar vídeos. Precisa de Python 3.10+ e do Google Chrome.
   **No Mac e no Linux**, use `python3` no lugar de `python` em todos os comandos e instale com `python3 -m pip install --user playwright imageio-ffmpeg`. Se o sistema recusar ("externally-managed-environment"), crie um ambiente só para o robô: `python3 -m venv ~/.venvs/flow && ~/.venvs/flow/bin/pip install playwright imageio-ffmpeg`, e rode o robô com `~/.venvs/flow/bin/python`.
2. **Conferir:** `python flow.py verificar` diz o que falta (Playwright, Chrome, ffmpeg, conta conectada).
3. **Conectar a conta do Flow:** `python flow.py login` abre uma janela do Chrome (avise que abriu). **A pessoa entra na própria conta Google** nessa janela e deixa ela aberta. O Claude nunca digita senha. O login fica salvo em `~/.config/flow` (ou na pasta de `FLOW_HOME`) e não precisa repetir. Avise antes: os termos do Google costumam proibir automação, com risco de bloqueio da conta; a decisão de usar é da pessoa. Enquanto a janela do robô está aberta, programas do próprio computador conseguem controlá-la: no fim do trabalho, feche com `python flow.py fechar` (o login continua salvo).
4. **Perguntas iniciais:** rode `python flow.py preferencias`. Se disser "Sem preferências salvas", faça as perguntas abaixo (numa tela de perguntas, se der) e salve as respostas.

### Perguntas iniciais

| Pergunta | Opções | Campo |
|---|---|---|
| Sua conta Google é de plano pago (Plus, Pro, Ultra) ou gratuita? | Pago · Gratuito. Decide o 1080p, os clipes acima de 10 s e o Estender (vídeo contínuo sem corte), que só existem no plano pago | `--plano pago` / `gratuito` |
| Formato mais usado? | 9:16 (Reels, TikTok) · 16:9 (YouTube, site) · 1:1 · Depende | `--formato 9:16` / `16:9` / `1:1` / `depende` |
| Em que resolução você quer baixar os vídeos? (Plano gratuito: não pergunte, fica 720p.) | **720p (recomendado)**: o tamanho original do Flow, sem custo extra, ótimo para Reels, TikTok e anúncios · **1080p**: só para quem tem plano pago do Google AI; sem custo em clipes de até 10 s e +1 crédito por segundo acima disso · **Depende do vídeo** | `--download 720p` / `1080p` / `depende` |
| Tem mais de uma conta do Flow e quer que o robô use todas? | Não, só uma (recomendado) · Sim | se sim, siga `referencias/varias-contas.md` |

```bash
python flow.py preferencias --plano gratuito --formato 9:16 --download 720p
```

**Na pergunta das várias contas, avise o risco junto com a pergunta, antes da resposta:** os termos do Google costumam proibir automação e o uso de várias contas para somar créditos, e há risco de bloqueio, inclusive da conta paga. A decisão é da pessoa. Se ela disser sim, repita o aviso antes de conectar cada conta nova.

Para mudar depois: o mesmo comando só com o campo que muda. **Quando uma preferência for "depende", pergunte a cada pedido.**

### Fim da configuração (diga sempre, com as respostas dela)

> Tudo pronto: conta conectada e preferências salvas (plano, formato, resolução, contas).
> Agora é só pedir. Exemplos:
> - "gera esta imagem: [seu prompt]"
> - "gera um vídeo de 10 s com esta imagem: [prompt]"
> - "quero um vídeo de 30 s com estas cenas: [roteiro e prompts]": mostro as opções de divisão e o storyboard antes de gastar.
>
> Os prompts são seus: uso exatamente como você mandar. Antes de qualquer geração mostro o custo e espero o seu ok.

## Antes de cada geração

1. Leia as preferências (`flow.py preferencias`).
2. **Use o prompt da pessoa exatamente como está**, sem reescrever, traduzir ou "melhorar": quem conhece o resultado que quer é ela. Só ajuste os parâmetros do comando (formato, duração, referências). Se notar algo que costuma dar erro (veja `referencias/dicas-flow-omni.md`: texto pedido na imagem, fala longa demais para a duração, marca sem logo anexado), avise em uma linha e pergunte se ela quer mudar. Vários prompts: monte um `lote`, um item por prompt.
3. **Sem prompt:** peça o prompt. Para **imagem**, se ela pedir que o Claude escreva, use a receita do tipo (`receitas/natural.md` para foto de celular, `institucional.md`, `produto.md`) e mostre o prompt antes de gerar. Para **vídeo**, se ela pedir que o Claude escreva, use `receitas/video.md`: tomada contínua por padrão, cortes e troca de ângulo só quando ela pedir, e depoimento com câmera na mão que acompanha a pessoa. Mostre o prompt e diga a câmera em uma linha antes de gerar.
4. **Duração, formato e estilo são dela.** Se ela não disse a duração de um vídeo, pergunte; mostre a tabela de créditos por duração como informação (de 3 a 10 s cada segundo custa 3 créditos; de 11 a 15 s, cada segundo extra custa 6), sem escolher por ela.
5. **Sempre mostre o custo antes de produzir, em toda geração**, mesmo quando for zero. Uma tabela curta: cada item (imagem ou vídeo), duração, resolução, créditos de cada um, o total e o saldo que sobra (`flow.py saldo`). Imagem aparece como "0 créditos". Só gere depois do ok explícito da pessoa; vídeo só com `--confirmo` depois desse ok.
6. **Depois de gerar, diga quanto gastou e quanto sobrou.** O robô anota cada geração (`flow.py gastos` mostra o acumulado por tipo e por conta; `flow.py saldo`, o saldo de agora).
7. **Antes de mostrar um vídeo, confira o clipe inteiro**, também fora do modo projeto: `flow.py quadro <video>.mp4 --inteiro` (0 créditos) monta uma folha com um quadro por segundo. O motivo: o erro costuma estar no meio ou no fim, não no primeiro quadro, e a pessoa confia no que você mostra.
   - Na folha: só as pessoas que a imagem mostra (no depoimento, uma só); cada objeto um só e sempre na mesma mão (um celular só, por exemplo); duas mãos, com cinco dedos cada; o rosto igual ao da imagem; nenhum logo ou placa inventado.
   - Na fala: inteira até a última palavra, na mesma voz do começo ao fim, sem outra pessoa falando.
   - Se você não consegue ouvir o vídeo, diga isso e peça à pessoa para escutar até o fim: a outra voz costuma aparecer na última frase.

## Modo projeto (pedido com várias cenas)

Quando o pedido tem várias cenas ou peças (um comercial, uma leva de criativos, uma sequência de fotos), não gere uma por uma. O roteiro, os prompts, as durações e as transições são da pessoa; o trabalho da skill é organizar, mostrar o custo, gerar e juntar. Siga estas etapas, parando para a aprovação dela onde está marcado. O motivo: imagem não gasta crédito e vídeo gasta, então tudo o que puder ser decidido na imagem é decidido antes de qualquer vídeo.

0. **Duração e divisão (antes do storyboard):** quando a pessoa pede um vídeo de X segundos e ainda não disse como dividir, rode `python flow.py opcoes X` (com `--1080p` se ela baixa em 1080p) e mostre as opções: quantos clipes de quantos segundos, os créditos de cada uma e quais só existem em plano pago (clipes acima de 10 s). Ela escolhe; só depois monte o storyboard. Não há limite de duração total; o recomendado é **até 1 minuto** (avise quando passar disso, sem impedir). **No depoimento com Estender**, a 1ª parte vai até 15 s (plano pago) e cada continuação até 10 s: 20 s pode ser 10 + 10 ou 15 + 5, mas 30 s não pode ser 15 + 15 (o `opcoes` marca o que não serve).
   **Que tipo de vídeo é?** Com mais de um clipe, isso muda o caminho inteiro. Decida aqui (na dúvida, pergunte "um cenário só ou vários?") e leia a parte dele em `receitas/video.md` antes de escrever o `projeto.json`, mesmo que os prompts sejam da pessoa:

   | Vídeo | No `projeto.json` | Imagens | Resultado |
   | --- | --- | --- | --- |
   | **Depoimento ou vídeo contínuo** (um cenário só, uma gravação só), conta com plano pago | `"continuidade": true` | uma só | o Flow **estende** o próprio vídeo: sem corte, mesma voz; não precisa juntar |
   | O mesmo, em conta gratuita (não tem Estender) | `"continuidade": "quadro"` | uma só | o vídeo 2 começa do quadro final do 1; `juntar --depoimento` (corte seco, zoom de 1.2) |
   | **Comercial, UGC ou negócio local com vários ambientes** | sem `continuidade` | uma por cenário | cada cena é um vídeo; `juntar` com as transições |

   **Outro ângulo do mesmo cenário não pede imagem nova:** a cena usa a imagem que já existe (`"imagem": "cena01.jpg"` no `projeto.json`) e o plano vai no prompt do vídeo. Veja `receitas/video.md`.

   O plano está em `flow.py preferencias` (campo `plano`). Se o pedido já disse o plano, o formato ou a resolução, não pergunte de novo. Vazio? Pergunte "sua conta do Flow é de plano pago (Plus, Pro ou Ultra) ou gratuita?" e salve com `flow.py preferencias --plano pago` (ou `gratuito`), para não perguntar de novo.
1. **Imagens de referência (pergunte se ela não mandou):** "Tem uma ou mais imagens de referência (cenário, personagem como pessoa, avatar, mascote ou animação 3D, produto, logo)? Pode enviar." Não suponha que existe personagem: muitos vídeos não têm. Personagem, avatar e pessoa são a mesma coisa aqui. Se ela mandou imagens e quer **o mesmo personagem e o mesmo cenário, sem alteração**, ponha `"sem_alteracao": true` no `projeto.json` (ou só na cena): o robô acrescenta no fim de cada prompt "Use only the attached images as reference: keep the character and the setting exactly as they appear in them…", e o storyboard mostra o prompt já com essa frase. Só se o roteiro tiver um personagem (pessoa, avatar, animal, mascote, desenho) que aparece em mais de uma cena e ela não mandou imagem dele, ofereça: "Quer que eu crie primeiro uma imagem do personagem, para ele ficar igual em todas as cenas?" Com imagem pronta (foto, desenho, logo do mascote), ele entra em `personagens` com `"foto"`. Sem imagem, entra com `"prompt_imagem"` (o da pessoa, ou escrito pelo Claude se ela pedir) e o robô gera uma **imagem de referência** antes das cenas, no estilo do vídeo (foto real, animação 3D, desenho...). O motivo: sem referência definida, a primeira cena inventa a aparência e cada cena copia a anterior, e ela vai mudando aos poucos; com a referência aprovada, todas copiam da mesma fonte. Nas cenas em que o personagem aparece, ponha a imagem dele (`personagem_<nome>.jpg` ou a imagem enviada) em `referencias` e, no vídeo, em `imagens_extra` quando a imagem da cena não o mostrar bem.
2. **Organizar o que a pessoa mandou:** cenas, prompts, durações, imagens de referência e transições vão para o `projeto.json`, sem mudar o conteúdo. Faltou algo (duração de uma cena, qual imagem usar), pergunte.
3. **Storyboard → aprovação (sempre, mesmo que a pessoa não peça):** escreva `<projeto>/projeto.json` (formato em `referencias/storyboard-modelo.md`) e rode `python flow.py storyboard <projeto>/projeto.json --itens imagens --abrir`. Isso cria e abre `storyboard.html` e o `itens_imagens.json` do lote. A página mostra, nesta ordem: quem aparece e onde (personagens, fotos enviadas e fotos do lugar), antes das cenas; a linha do tempo, com os segundos de cada cena, as transições e a duração final; as cenas; os créditos de cada cena e o saldo; e os prompts, fechados, cada um com o botão Copiar. A pergunta da etapa fica sempre à vista, no pé da página. O vídeo contínuo (Estender) aparece como um vídeo só, sem corte: uma imagem, um lugar, um ângulo e a fala de cada parte. Com vários cenários, as cenas seguidas no mesmo lugar formam um momento, e cada cena mostra a imagem, o ângulo, a duração, a fala e o custo. Para isso, ponha `cenario` e `plano` em cada cena e, se a pessoa mandou fotos do lugar só para conferir, `fotos_do_lugar` no projeto. Esses três campos só aparecem na página: não entram em prompt nem mudam o custo. Avise que abriu a página. Mostre também o resumo na conversa e espere o ok. A aprovação e os pedidos de mudança são na conversa: para trocar um prompt, uma duração ou uma transição, altere o `projeto.json` e gere o storyboard de novo.
4. **Imagens em lote:** se há imagem de personagem a gerar, primeiro só ela: `python flow.py storyboard <projeto>/projeto.json --itens personagens` e `python flow.py lote <projeto>/itens_personagens.json`; mostre e espere o ok da aparência. Depois as cenas: `python flow.py lote <projeto>/itens_imagens.json` (pula o que já existe). Com personagem que não foi definido antes, a cena em que ele aparece melhor vem primeiro e serve de referência para as outras.
5. **Aprovação das imagens:** rode o `storyboard` de novo (agora com as imagens aparecendo na página), confira mãos, rosto, objetos e texto e pergunte. Refaça só as reprovadas (apague o arquivo e rode o lote de novo: ele pula as que já existem). **Mudou, mostra de novo e espera outro ok (sempre):** a cada imagem refeita ou mudança pedida (objeto, roupa, fala, prompt, duração), 1) confirme em uma frase o que entendeu, dizendo o que entra, o que sai e o que fica; se o pedido tiver duas leituras ("com o celular também": junto com o objeto ou no lugar dele?), pergunte antes de gerar; 2) rode o `storyboard` de novo, abra a página e a própria imagem nova na tela da pessoa e avise o que abriu; 3) diga o que mudou e peça o ok daquela imagem. Ok dado antes da mudança não vale, e vídeo só sai de imagem que a pessoa viu na versão atual e aprovou. **Já aprovou, gere:** quando a pessoa já escolheu a imagem, já aprovou ou ditou a fala e já viu o custo, isso é o ok; gere na hora, sem pedir outro. Se ela mesma ditou o texto exato da mudança de fala, aplique e siga. Com vários vídeos, "as 5 falas validadas" vale para os 5: ponha todos na fila. Outro ok só quando mudou algo que ela ainda não viu (imagem refeita, fala escrita pelo Claude, custo maior).
6. **Vídeos em lote:** `python flow.py storyboard <projeto>/projeto.json --itens videos` e `python flow.py lote <projeto>/itens_videos.json --confirmo --max <total aprovado>`, com o ok do custo. Para não parar duas vezes, peça numa pergunta só, junto com a aprovação das imagens: "Aprova as imagens e os N créditos dos vídeos?". Se ela já aprovou as duas coisas, gere.
   **Com `"continuidade": true`** (Estender), o lote para depois de cada parte para você conferir: rode `flow.py quadro cena01.mp4 --inteiro` (0 créditos) e olhe a folha. Está bom: abra o vídeo na tela da pessoa, avise e rode o mesmo lote de novo, sem esperar outro ok (ele já vale para o total). Saiu errado: não continue, mostre à pessoa e combine refazer. O último arquivo (`ate_cena02.mp4`) já é o vídeo inteiro.
   **Com `"continuidade": "quadro"`**, o lote para pedindo o quadro final. Confira antes o vídeo 1 inteiro, do mesmo jeito; depois `flow.py quadro cena01.mp4`, escolha o melhor, salve com `--em <segundos>`, abra-o na tela da pessoa e rode o mesmo lote de novo. Depois junte com `--depoimento`.
7. **Juntar:** una os clipes na ordem do roteiro com as transições do storyboard (`flow.py juntar`, veja abaixo). Não gasta crédito. Com Estender, pule esta etapa.
   **Confira o vídeo final antes de entregar:** `flow.py quadro <final>.mp4 --inteiro` (mãos, objetos, rosto, logo e placa em todos os segundos) e a fala completa até a última palavra, na voz da mesma pessoa. Diga à pessoa o que você conferiu e o que só ela pode confirmar ouvindo. Abra o vídeo na tela dela e **avise que abriu**: a janela pode ficar atrás do editor.
   **Vídeo com defeito** (outra voz, pessoa a mais, dois celulares, mão errada, logo inventado): refaça só esse clipe, nunca o projeto inteiro. Antes, diga à pessoa o defeito, quanto custa refazer e o novo total, e espere o ok: é um gasto que ela ainda não aprovou. Para refazer, mova o clipe ruim e o `.flow.json` dele para `descartados/` (sem apagar) e rode o lote de novo com `--max` igual ao custo aprovado do refazer (o lote só cobra o que falta). No vídeo contínuo (Estender) a continuação não se refaz assim: veja "Refazer a continuação" em `receitas/video.md`.
8. **Entrega:** a pasta do projeto com os arquivos numerados, o vídeo final, o `projeto.json` (todos os prompts, para refazer ou ajustar) e o `storyboard.html`.

**Siga o caminho desta skill.** Se tiver uma ideia diferente (outro recurso do Flow, outro método, outra ferramenta), sugira em uma linha, com o custo, e espere o ok antes de usar: quem está testando ou já aprovou um jeito de fazer não quer surpresa no meio.

**Avise sempre que abrir algo na tela da pessoa** (storyboard, imagem, vídeo, a janela do Chrome do robô), dizendo o que abriu, porque a janela pode ficar atrás do editor e ela não ver. Para abrir um arquivo: no Windows `start "" "arquivo"`, no Mac `open "arquivo"`, no Linux `xdg-open "arquivo"`.

Narração em off, legenda e motion design não fazem parte desta skill.

**Cada projeto é isolado.** Use só o que a pessoa mandou para este projeto e os arquivos da pasta dele. Não reaproveite prompts, roteiros, falas, personagens nem imagens de outro projeto, de outra conversa ou de outra pessoa, a não ser que ela peça. Tudo fica no computador dela (a pasta do projeto e `~/.config/flow`, com login, preferências e gastos); o robô só fala com o Google Flow, e a página do storyboard só baixa as fontes de letra do Google Fonts.

## Juntar os vídeos (sem crédito)

Une os clipes num vídeo só, no computador da pessoa (não usa o Flow). Todos ficam no mesmo tamanho (9:16 = 720×1280, 16:9 = 1280×720, 1:1) e mantêm os 24 quadros por segundo do Flow (clipes com ritmos diferentes vão para 30); clipe sem som ganha silêncio.

```bash
python flow.py juntar cena01.mp4 cena02.mp4 cena03.mp4 --saida final.mp4 [--transicao corte] [--musica fundo.mp3] [--volume-musica 0.15] [--formato 9:16]
```
- **Trecho de um clipe:** `cena01.mp4@0-6` usa só do segundo 0 ao 6 (aproveite a parte boa de um clipe em vez de gerar de novo).
- **Transições (clássicas, 0,4 s cada):** `corte` (corte seco, padrão), `suave` (uma cena se dissolve na outra), `esmaecer-preto`, `esmaecer-branco`, `deslizar-esquerda`, `deslizar-direita`, `aproximar` e `afastar`. Uma para todas (`--transicao esmaecer-preto`) ou uma por junção, na ordem: `--transicao corte,deslizar-esquerda,corte,esmaecer-branco` (são N−1 junções para N vídeos). No modo projeto, use as transições do storyboard.
- **Música:** só se a pessoa mandar o arquivo; entra em loop, baixa (15%), por baixo das falas. Lembre que a música precisa ter licença para uso comercial se o vídeo for para cliente ou anúncio.
- Precisa do ffmpeg, instalado no primeiro uso. Se faltar: `python -m pip install imageio-ffmpeg` (não precisa de mais nada).
- Não sobrescreve: se o arquivo final já existe, escolha outro nome.

## Comandos

| Para quê | Comando |
| --- | --- |
| Conferir a instalação | `python flow.py verificar` |
| Conectar a conta | `python flow.py login` |
| Ver o saldo | `python flow.py saldo` |
| Ver ou mudar preferências | `python flow.py preferencias [--formato …] [--download …] [--plano pago]` |
| Imagem (sem crédito) | `python flow.py imagem --prompt-arquivo p.txt --saida img.jpg [--ref outra.jpg] [--formato 9:16]` |
| Vídeo a partir de imagem | `python flow.py video --prompt-arquivo p.txt --imagem img.jpg --saida clipe.mp4 --segundos 8 --confirmo` |
| Vídeo só com texto | o mesmo, sem `--imagem` |
| Vídeo + versão 1080p (só plano pago) | acrescente `--baixar 1080p` |
| 1080p de um vídeo já gerado (só plano pago; acima de 10 s, `--max N`) | `python flow.py ampliar clipe.mp4 --saida clipe_1080p.mp4 --confirmo` (usa a conta do `clipe.mp4.flow.json`; sem ele, passe o link da página do vídeo no Flow) |
| Várias de uma vez | `python flow.py lote itens.json [--confirmo] [--max N]` |
| Juntar depoimento (sem crédito) | `python flow.py juntar cena01.mp4 cena02.mp4 --saida final.mp4 --depoimento [--zoom 1.2]` |
| Continuar um vídeo sem corte (só plano pago; 10 s = 30 créditos) | `python flow.py estender cena01.mp4 --prompt-arquivo p.txt --saida final.mp4 --segundos 10 --confirmo [--max N]` |
| O mesmo, só conferindo (para antes de gerar, 0 créditos) | troque `--confirmo` por `--ensaio` |
| Conferir um vídeo inteiro: um quadro por segundo (sem crédito) | `python flow.py quadro video.mp4 --inteiro` |
| Quadros do fim de um vídeo, para o próximo continuar dele (sem crédito) | `python flow.py quadro cena01.mp4 [--em 9.6]` |
| Storyboard visual + itens do lote (sem crédito) | `python flow.py storyboard projeto.json [--itens imagens\|videos] [--abrir]` |
| Juntar os clipes num vídeo só (sem crédito) | `python flow.py juntar a.mp4 b.mp4 c.mp4 --saida final.mp4 [--transicao corte,suave]` |
| Opções de duração e custo para um vídeo de X s | `python flow.py opcoes 30 [--1080p]` |
| Quanto já gastou (por tipo e por conta) | `python flow.py gastos [--dias 7]` |
| Fechar a janela do robô no fim do trabalho | `python flow.py fechar` |
| O Flow mudou a tela | `python flow.py mapear` |

- Use `--prompt-arquivo` para prompts longos (evita problema de aspas). `--ref` repete: várias imagens entram juntas, na ordem (mesma pessoa, mesmo estilo). Imagem já enviada não sobe de novo (veja "Imagens de referência").
- **O Flow devolve JPEG:** dê nomes `.jpg` às imagens.
- **Formatos:** imagem 16:9, 9:16, 1:1, 4:5, 3:4, 4:3, 2:3, 3:2, 5:4, 21:9, 4:1, 8:1, 1:4 e 1:8. Vídeo só 16:9 e 9:16. Sem `--formato`, vale o das preferências (ou 9:16).
- **Resolução do vídeo:** gerado sempre em **720p**, o tamanho original do Flow e o recomendado. Se a pessoa quiser 1080p, ele é pedido no download (`--baixar 1080p`, só em plano pago).
- `lote`: JSON com uma lista de `{"tipo": "imagem"|"video", "prompt": "...", "saida": "...", "referencias": [...], "imagem": "...", "segundos": 8, "formato": "9:16", "baixar": "1080p", "max": N}`. Caminhos relativos à pasta do JSON. Vídeo que continua outro: `"estender": "cena01.mp4"` no lugar da imagem. Pula o que já existe e para na primeira falha, dizendo o que ficou faltando.
- **`cena01.mp4.flow.json`** (ao lado de cada vídeo) guarda a conta e o endereço do vídeo no Flow. É o que permite estender depois, em outro dia ou outra conversa: não apague nem separe do vídeo.

## Imagens de referência: enviar uma vez e depois marcar com @

Na caixa de comando do Flow, digitar `@` e escolher uma imagem **menciona essa imagem na geração**: ela entra no texto e fica presa ao pedido. Vale para qualquer imagem que já está no projeto, então **não é preciso enviar de novo**.

O robô faz isso sozinho, em imagem e em vídeo:
- Procura cada `--ref` e cada `--imagem` no projeto do Flow e marca com `@`. Só envia a que ainda não está lá.
- Reconhece a imagem pelo conteúdo do arquivo, não pelo nome. Se a pessoa retocar a foto e salvar por cima, ele envia a versão nova.
- Marca na ordem dos comandos. No prompt, "first attached photo" é a primeira `--ref`, "second attached photo" é a segunda.
- Antes de gerar, confere se as imagens marcadas são as do pedido. Se faltar uma ou a ordem estiver trocada, para sem gerar.
- Mostra o resumo: `Imagens de referência: 2 marcadas com @ (0 enviadas agora, 2 já estavam no projeto)`.

Cada conta tem o próprio projeto: ao trocar de conta, a imagem é enviada uma vez na conta nova. Por isso, numa sequência com a mesma pessoa ou o mesmo lugar, repita sempre o mesmo arquivo de referência, sem criar cópias recomprimidas.

## Modelos e créditos (conferidos no Flow em 17/12/2026; o Google muda isso, confira com `saldo` e no menu)

Imagem: Nano Banana 2.1, sem crédito. Vídeo: Omni 1.2 Flash (720p, 1 cópia), de 3 a 15 s por clipe:

| Clipe | Créditos | Conta |
| --- | --- | --- |
| 4 s | 12 | qualquer uma |
| 6 s | 18 | qualquer uma |
| 8 s | 24 | qualquer uma |
| 10 s | 30 | qualquer uma |
| 12 s | 42 | só plano pago |
| 15 s | 60 | só plano pago |

A regra: **3 créditos por segundo até 10 s e 6 por segundo extra de 11 a 15 s**. Toda conta ganha 50 créditos por dia, que não acumulam: na gratuita dá para um vídeo de 10 s, ou dois de 8 s, por dia.

**Download em 1080p (opcional, só nos planos pagos do Google AI):** depois de gerado, o Flow oferece a versão em 1080p **sem custo em clipes de até 10 s** e por +1 crédito por segundo acima de 10 s (um de 15 s = +5). Se houver custo, some na tabela. Passe `--baixar 1080p` no vídeo (ou `"baixar": "1080p"` no item do lote): o robô salva `clipe.mp4` (720p) e `clipe_1080p.mp4`. Em conta gratuita a opção aparece bloqueada: o robô avisa e fica com o 720p. O robô **não** usa a preferência sozinho, para nenhum crédito sair fora da tabela. O Flow leva alguns minutos ampliando. O 4K (50 créditos, só no plano Ultra) o robô não faz.

Clipe com menos de 3 s ou mais de 15 s o Flow não faz: para vídeos maiores, divida com `flow.py opcoes X`. **O Omni 1.1, que custava metade, saiu do Flow em 5/12/2026.**

## Proteções (não tire)

- Vídeo só gera com `--confirmo`, depois de a pessoa aprovar o custo. Mostre antes o total de créditos.
- Confere o saldo e o "A geração vai usar N créditos" do próprio Flow antes de gerar; se divergir do combinado (ou passar do `--max`), para sem gastar.
- Nunca gera com o agente do Flow na caixa de comando: ele pode gerar e gastar por conta própria. No layout novo do Flow (liberado aos poucos desde dez/2026), o robô usa os comandos diretos `/image` e `/video`.
- Nunca clica em "Fazer upgrade", "Adicionar créditos" nem "Refazer extensão" (este gera e cobra na hora, sem mostrar o preço). Ao explorar a tela do Flow fora dos comandos, não clique em botão que você não sabe o que faz: alguns gastam crédito sem confirmar.
- Antes de estender, confere se o vídeo aberto no Flow é o mesmo do arquivo e se ele ainda não foi estendido.
- Nunca digita senha. Se o Flow pedir "Direitos de uso desta imagem" (1ª vez), a pessoa aceita na janela e roda de novo.
- A tela do Flow é aberta sempre em português (`?hl=pt-BR`), qualquer que seja o idioma da conta, porque os botões são achados pelo nome em português. Isso não muda o idioma da fala nos vídeos (isso é o prompt).

## Qualidade: o que faz a diferença

O mesmo prompt gera uma imagem diferente a cada vez; o que se garante é o nível, não a cópia. O nível vem de:
1. **O prompt** (é da pessoa; para foto com cara de celular, a receita `natural`). As notas de `referencias/dicas-flow-omni.md` evitam os erros comuns da ferramenta.
2. **Mesma pessoa em várias imagens:** passe a imagem já aprovada com `--ref` e comece o prompt com "Same woman/man as in the attached photo…".
3. **Conferir antes de virar vídeo:** mãos (dedos, terceira mão), objetos que mudam, texto ou logo na imagem, rosto deformado. Errou: gere de novo (imagem não gasta crédito). Só a imagem aprovada vira vídeo.

## Receitas de prompt (opcionais)

Só quando a pessoa pede que o Claude escreva o prompt (a `video.md` também vale para decidir como dividir um vídeo em clipes):
- `receitas/natural.md`: foto de celular, pessoas reais, UGC, depoimento, antes e depois.
- `receitas/institucional.md`: cena corporativa limpa, editorial.
- `receitas/produto.md`: foto de produto em fundo limpo.
- `receitas/video.md`: prompt de vídeo, com a câmera, os cortes (só quando pedirem), o bloco de vídeo natural de iPhone, o depoimento contínuo (Estender) e o comercial de vários ambientes.

## Várias contas

O normal é uma conta só. Se a pessoa respondeu sim na pergunta inicial, ou pedir depois, leia `referencias/varias-contas.md` (como conectar, ordem de uso e o risco com os termos do Google).

## Quando falhar

O erro diz onde parou. Nada foi gasto se o erro vier antes de "Conta N, X créditos". **Gerou mas não baixou:** rode o mesmo comando de novo; o robô guarda um marcador (`<saida>.gerado.json`) e só baixa, sem gerar nem gastar outra vez. **Duas mídias novas ao mesmo tempo** (outra pessoa ou outro robô gerando no mesmo projeto): o robô não adivinha; mostre as candidatas à pessoa, veja no Flow qual é a deste pedido, escreva o nome no campo `nome` do marcador e rode de novo. Para evitar, use um projeto do Flow só para o robô (o padrão: ele cria o dele). O robô não sobrescreve arquivo que já existe. Tela mudou: `mapear` e corrija **só os nomes de botões** do dicionário `SELETORES` em `scripts/flow.py`; nunca mexa em `PROIBIDOS`, nas conferências de custo nem no `--confirmo`, e mostre a mudança à pessoa antes de usar. Urgente: `referencias/flow-navegador.md` (fazer pelo Chrome com o Claude, mais caro). Vídeo só com texto é um recurso novo: se o robô parar nesses casos, avise a pessoa e ofereça o caminho testado (vídeo a partir de imagem, 720p).

**O Flow recusou** ("talvez viole nossas políticas… não houve cobrança"): o robô para em segundos e mostra o aviso; nada foi gasto. O prompt é da pessoa: mostre o aviso e proponha um caminho antes de mudar. O que costuma travar: foto real com muitas pessoas usada junto com o personagem, e o mesmo personagem em certos ambientes. O que costuma passar: usar a foto real do lugar sozinha como imagem inicial da cena (sem a personagem) e deixar a personagem entrar no vídeo como segunda imagem; num prompt de vídeo em inglês, as mesmas instruções em português (a fala fica igual). Não fique tentando variações às cegas: depois de 2 recusas, pare e pergunte.

**Recusa sem aviso** (o robô para com "A geração não apareceu na grade a tempo"): o Flow às vezes recusa um vídeo sem mostrar aviso nenhum. Não gere de novo direto, porque o crédito pode já ter saído.
1. Antes de qualquer coisa, rode `flow.py saldo` e olhe a grade do projeto no Flow (na janela do robô).
2. O vídeo apareceu: rode o mesmo comando. O robô deixou um marcador (`<saida>.gerado.json`) e agora só procura e baixa, sem gerar.
3. O saldo não baixou e nada apareceu: o Flow recusou sem avisar. Apague o marcador e tente mais uma vez, igual.
4. Falhou de novo do mesmo jeito: não troque a imagem nem a ação. Mostre à pessoa o mesmo prompt com as instruções em português (a fala fica igual) e, com o ok dela, gere com ele. O motivo: o Flow recusa alguns prompts em inglês que passam em português, e trocar a imagem ou a ação muda o que ela aprovou.
5. Falhou ainda: pare e pergunte.

**"Notamos uma atividade incomum"**: é o Google desconfiando de automação, não um problema do pedido. Pare na hora, não rode de novo em seguida e nunca tente contornar o aviso. Explique o risco de bloqueio da conta e ofereça gerar à mão no Flow ou esperar algumas horas.
