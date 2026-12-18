# Receita: prompt de vídeo (Omni)

Use quando a pessoa pedir ao Claude para escrever o prompt do vídeo. Prompt pronto da pessoa é usado como está, inclusive a câmera e os cortes dela.

## Câmera: a regra

1. **O padrão é uma tomada contínua, sem cortes.** Cada clipe tem uma câmera só, do começo ao fim.
2. **Corte, troca de ângulo ou de enquadramento dentro do clipe só quando a pessoa pedir** ("quero cortes", "mais de um ângulo", "mais dinâmico", "com detalhes"). Não acrescente por conta própria. Se achar que ajudaria, sugira em uma linha e espere a resposta.
3. **Mostre a câmera antes de gerar:** junto com o custo, diga em uma linha a câmera de cada vídeo (ex.: "câmera na mão acompanhando, sem cortes"), para a pessoa poder mudar.

## Depoimento: câmera na mão que acompanha

É o padrão para depoimento e para pessoa falando com a câmera, filmada por alguém. A câmera acompanha a pessoa, chega um pouco mais perto e afasta um pouco, com movimentos leves e naturais.

```
CAMERA: One continuous take, no cuts, no angle changes. Handheld iPhone held by someone standing in front of <him/her>. The camera gently follows <him/her>, drifts slightly closer and then slightly back, with small natural reframing and light hand sway. Subtle and natural, never a digital zoom, never shaky. Keep <him/her> framed from the waist up, never a close-up.
```

### Só quem aparece fala

Em todo depoimento, de qualquer nicho e com qualquer pessoa, o prompt leva este bloco, sem trocar nada. No modo projeto com `continuidade` o robô acrescenta sozinho em toda cena com fala:

```
SPEAKER: only the person who appears in the video talks, from the first to the last word. Every word of the dialogue comes from this person's mouth, on screen, with matching lips and one single voice that never changes. Whoever is filming stays completely silent the whole time: never talks, never answers, never asks, never laughs. No other voice.
```

- **Quem filma só entra na linha da câmera** ("held by someone standing in front of him"), que dá a naturalidade da gravação. Não diga que a pessoa conversa com quem filma nem chame de amigo ("chatting with a friend who is filming", "nods to his friend"): para o Omni isso vira um segundo personagem, que às vezes fala uma parte, quase sempre a frase final. O jeito informal vem da descrição da própria pessoa: "relaxed, spontaneous, everyday way of talking, small pauses, a light laugh".
- **Confira ouvindo até o fim:** a última frase é onde a outra voz costuma aparecer.
- Cena com duas pessoas conversando não é depoimento e não usa este bloco: veja "Diálogo entre duas pessoas: um falante por clipe".

Se for selfie (a própria pessoa segura o celular), troque por: "Front-camera selfie held at arm's length by <him/her>, one continuous take, no cuts, light natural arm movement."

### Depoimento com mais de um clipe: o vídeo continua, não recomeça

Um depoimento de 20 s tem que parecer **uma gravação só**: a mesma pessoa, a mesma voz, o mesmo lugar, sem emenda. Por isso ele usa **uma imagem só** e a segunda parte nasce da primeira. Há dois jeitos; o que decide é o plano da conta:

| | Estender (padrão) | Quadro final (reserva) |
| --- | --- | --- |
| Quando | conta com plano pago do Google AI | conta gratuita, ou se o Estender falhar |
| Como fica | um vídeo só, sem corte e sem zoom | dois vídeos, corte seco e zoom de 1.2 no segundo |
| Voz | a mesma: o Flow parte do próprio vídeo | pode mudar, porque o vídeo 2 nasce só de fotos |
| No `projeto.json` | `"continuidade": true` | `"continuidade": "quadro"` |
| Custo | igual ao de um clipe novo (10 s = 30) | igual (10 s = 30) |

**Conta gratuita e 20 s:** dois vídeos de 10 s custam 60, mais que os 50 créditos que a conta ganha por dia (eles não acumulam). Mostre as duas saídas e deixe a pessoa escolher: fazer em dois dias (o vídeo 1 hoje e o 2 amanhã, com os créditos renovados) ou encurtar (ex.: 2 × 8 s = 48).

**Estender, passo a passo:**

1. **Uma imagem base:** a pessoa no cenário, da cintura ou da coxa para cima. É a única que o storyboard gera e que a pessoa aprova.
2. **Vídeo 1** (de 3 a 10 s na conta gratuita, até 15 s na paga) sai da imagem base. A fala termina cerca de 1 segundo antes do fim.
3. **Confira o vídeo 1 inteiro** antes de continuar: `python flow.py quadro cena01.mp4 --inteiro` monta uma folha com um quadro por segundo, e a transcrição (se você tiver como fazer) mostra se a fala saiu inteira. A continuação herda o que estiver errado, e refazer depois custa os dois. O lote para aqui sozinho. Está bom: abra o vídeo 1 na tela da pessoa, avise que abriu e rode o mesmo lote de novo, sem esperar outro ok, porque ela já aprovou a imagem, a fala e o custo. Só pare se achar um erro.
4. **Continuação:** o robô abre o vídeo 1 no Flow, escolhe Estender e soma de 3 a 10 s. O arquivo que volta (`ate_cena02.mp4`) **já é o vídeo inteiro**: não precisa juntar, cortar nem dar zoom. Para continuar mais, acrescente outra cena.
5. **Confira o resultado inteiro** do mesmo jeito, com atenção à passagem e à última frase.

No `prompt_video` da cena 2 em diante escreva **só** `ACTION: ...` e `Dialogue: "..."`. O robô acrescenta o resto: que é o mesmo vídeo sem corte, que só a pessoa fala, que a voz não muda, o idioma e a câmera. Não escreva "Create a 10-second video" nem cite imagem anexada, porque ali não existe imagem: o Flow parte do próprio vídeo. Se a pessoa mandou um prompt completo para a segunda parte, use dele a ação e a fala, sem mudar as palavras, e mostre como ficou no storyboard.

```
ACTION: He keeps talking to the camera in the same relaxed way, the black smartphone still in his left hand. At the end he gives a thumbs up with his right hand, while the phone stays visible in his left hand.
Dialogue: "<a continuação da fala>"
```

- **Refazer a continuação:** o Flow guarda uma continuação por vídeo. Se ela saiu ruim, mostre à pessoa as duas saídas com o custo: gerar tudo de novo (guarde `cena01.mp4` e `ate_cena02.mp4` em `descartados/` e rode o lote; 10 + 10 s = 60), ou refazer só a segunda parte pelo método do quadro final (30, com corte). O botão "Refazer extensão" do Flow repete com o mesmo texto e **cobra na hora, sem confirmar**: o robô não clica nele, e só a pessoa deve usar.
- **Fora do modo projeto:** `python flow.py estender cena01.mp4 --prompt-arquivo p.txt --saida final.mp4 --segundos 10 --confirmo`. Aí o texto vai inteiro no arquivo; comece com "Continue this same video without any cut." e inclua o bloco SPEAKER.

**Quadro final, passo a passo (reserva):**

1. Imagem base, vídeo 1 e conferência do vídeo 1 inteiro iguais aos de cima.
2. `python flow.py quadro cena01.mp4` mostra 12 quadros do último 1,5 s. Escolha um com o **rosto bem visível, olhos abertos, olhando para a câmera**, mãos inteiras, sem borrão e depois do fim da fala. Salve com `--em <segundos>`: vira `cena01_fim.jpg`. Nenhum serve? Avise a pessoa antes de seguir.
3. O vídeo 2 recebe **duas imagens, nesta ordem:** o quadro final do vídeo 1 (de onde ele começa) e a imagem base (para não perder o espaço quando a câmera se mexe). Se o vídeo 1 terminou com o objeto numa mão diferente da imagem base, use no lugar dela um quadro do vídeo 1 com o objeto na mão certa (o vídeo 2 pode copiar a pose).
4. **Juntar:** `python flow.py juntar cena01.mp4 cena02.mp4 --saida final.mp4 --depoimento`. Essa emenda nunca fica 100% contínua, e com o mesmo enquadramento o rosto dá um pulinho; o corte seco com **zoom de 1.2** no vídeo 2 parece corte de propósito. O comando também tira o trecho parado em volta do corte, iguala o volume e mantém os 24 quadros por segundo.

Avise antes do gasto: a voz pode mudar um pouco de um vídeo para o outro, e o final fica 1 ou 2 segundos mais curto que o storyboard, porque o trecho parado em volta do corte sai.

Aqui o `prompt_video` da cena 2 é **completo**, igual ao do vídeo 1 (Create, IMPORTANT, LOOK, CAMERA, ACTION, Dialogue), porque o vídeo 2 nasce do zero; só troque "Use cena01.jpg as the only reference" por "Use the attached images as the only reference". O robô acrescenta as frases de ligação. Num lote escrito à mão, o item do vídeo 2 leva `"imagens": ["cena01_fim.jpg", "cena01.jpg"]` e o prompt termina com:

```
CONTINUITY: this video continues the previous one. Start exactly from the first attached image: same position, pose, hands, framing, camera angle and light. Use the second attached image only as the reference for the whole place and for the look of the person, so the background stays the same when the camera moves. Anything held stays in the same hand as in the first attached image; if the second image shows another pose, follow the first. Same place, no cut.
```

Nos dois jeitos, todo vídeo com fala que tem outro depois termina com o bloco abaixo. No modo projeto com `continuidade` o robô já acrescenta (e não repete se o prompt já tiver "ENDING:"): escreva-o você só num comando avulso (`video` ou `estender` fora do modo projeto).

```
ENDING: the person finishes speaking about one second before the end of the video and stays in the same spot, looking at the camera, eyes open, face fully visible, until the last frame.
```

### Escrever a fala e a ação

- **Fala de gente:** quando a pessoa pedir que o Claude escreva, escreva a fala como alguém contando para um amigo (só no texto da fala; a palavra "amigo" não entra no prompt): frases curtas, "aí", "pra", "tá", o jeito de falar do ofício. Sem linguagem de propaganda e sem inventar promessa ou resultado que o produto não tem. Mostre a fala antes de gerar.
- **O que o produto faz:** escreva só o que a pessoa contou. Faltou informação, pergunte uma vez, junto com a fala. Gente criada por IA não deve ser apresentada como cliente real: diga isso ao entregar.
- **Pessoa real:** não ponha depoimento na boca de uma pessoa real (cliente, funcionário, conhecido, famoso) a partir da foto dela sem a autorização dela. Se mandarem a foto de alguém real para falar no vídeo, pergunte se há autorização antes de gerar. O motivo: o vídeo faz essa pessoa dizer o que ela não disse, com o rosto e a voz dela.
- **Celular na mão** pode ser o aparelho dela na cena ou uma selfie. Se o pedido não deixa claro, diga qual você entendeu ao mostrar a fala. Tela de app: peça no ACTION que fique virada para a pessoa ("the phone screen faces her, the back of the phone faces the camera"), senão o Omni inventa uma tela.
- **Nome do produto:** peça no ACTION que ele seja dito devagar e bem claro.
- **Tamanho da fala:** deixe sempre 1 segundo livre no fim, também no último vídeo, para a última palavra não ser cortada: 8 s ≈ 32 palavras, 10 s ≈ 41, 15 s ≈ 64. Pessoa que fala devagar: menos.
- **Nunca close**, nem na imagem nem no vídeo: da cintura para cima, pelo menos.
- **Objeto na mão:** o mesmo, na mesma mão, do começo ao fim. **Diga qual mão**, a que está na imagem base; "in the same hand" sozinho faz o Omni pôr um objeto em cada mão. Use: "holding one black smartphone in his left hand (the hand on the right side of the picture). The phone stays in that hand for the entire video and never changes hands. There is only one phone in the whole scene. His right hand is always empty." Diga também **com qual mão ele faz o gesto** (joinha, apontar): sempre a que está livre, "while the phone stays visible in his other hand".
- **Marca e placa no cenário:** se a imagem base tem logo ou placa apagados, repita no ACTION que continuam em branco em todos os quadros; senão o Omni inventa o logo e as letras.
- **O que conferir na folha de quadros:** quantos objetos há nas mãos e em qual mão, dedos, logo, placa, rosto. Transcrever a fala mostra se falta alguma palavra, mas não mostra troca de voz: se você não consegue ouvir o vídeo, diga isso e peça à pessoa para escutar até a última frase.
- Outro fundo, outro ângulo entre os vídeos ou close, só se a pessoa pedir.
- **Outro ângulo do mesmo lugar não pede imagem nova.** O Omni entende ângulo e movimento de câmera: escreva o plano no prompt do vídeo ("close-up of her hands", "over-the-shoulder shot", "wide shot", "low angle") e use a mesma imagem (no `projeto.json`, `"imagem": "cena01.jpg"` na cena, sem `prompt_imagem`). Imagem nova só quando muda o cenário ou entra alguém que a imagem não mostra. O motivo: cada imagem nova é uma chance de o rosto, a roupa e o lugar mudarem. Se o Omni errar o ângulo, aí sim gere outra imagem com a base em `--ref`, como se quem filma tivesse andado em arco: "The same scene as in the attached photo, seen from a new camera angle. Imagine the person filming walked in an arc to the left around the man, about 30 degrees, keeping the same distance. The man did not move…"

## Comercial e vídeo com vários ambientes: cada cena é um vídeo

Comercial, UGC de produto e vídeo de negócio local com influenciador mudam de cenário. Aqui **não se usa Estender nem `continuidade`**: o Estender serve para não sair do lugar, e a troca de ambiente é justamente o que dá ritmo. Cada cenário tem a própria imagem aprovada, cada cena tem o próprio vídeo, e o `juntar` une tudo com as transições do storyboard. Duas cenas no mesmo cenário usam a mesma imagem, com outro ângulo no prompt (veja "Outro ângulo do mesmo lugar"). O rosto e a roupa ficam iguais de uma cena para outra porque a mesma imagem de referência entra em todas. (No antes e depois a roupa muda: veja `receitas/natural.md`.)

- **Prompt:** use o modelo "tomada contínua" em cada cena, com a câmera que o lugar pede (na fachada, mais aberta, para o lugar aparecer). Cena com uma pessoa só falando leva o bloco SPEAKER, que aqui você mesmo escreve; com mais gente no quadro, diga quem fala: "only the woman in the red dress talks". O bloco ENDING não entra: a cena pode terminar em movimento.
- **Diálogo entre duas pessoas: um falante por clipe.** Num clipe só uma fala; a outra escuta e reage em silêncio: "Only the trainer talks in this clip. The student only listens and reacts, silent." A resposta é outro clipe, da mesma imagem com outro ângulo, unido com corte seco no `juntar`. O motivo: com as duas falas num clipe, o Omni troca as vozes ou põe a fala de uma na boca da outra.
- **Voz:** cada cena nasce de fotos, então a voz pode mudar. Descreva a voz com as mesmas palavras em todas as cenas, avise a pessoa antes do gasto e confira no final.
- **Negócio de verdade:** pergunte o nome e peça fotos do lugar e o logo. Sem fotos, avise que a fachada e o ambiente serão inventados e não vão parecer com os dela.

Um comercial pode ter, no meio, uma fala longa num lugar só. Ela não vira "um depoimento" dentro do mesmo `projeto.json`, porque `continuidade` vale para o projeto inteiro e mudaria todas as cenas. Escolha um dos dois caminhos:
- divida a fala em clipes de até 10 s (15 s no plano pago) no mesmo cenário, da mesma imagem, com o mesmo bloco SPEAKER e a voz descrita com as mesmas palavras, unidos com corte seco; ou
- faça esse trecho num `projeto.json` próprio, numa subpasta, com `continuidade`, e use o vídeo que sai dele como um dos clipes do `juntar` no fim.

Na dúvida sobre o tipo do vídeo, pergunte: "um cenário só ou vários?"

## Naturalidade: cara de vídeo de iPhone

Entra em todo vídeo com pessoa real (depoimento, UGC, dia a dia), depois do IMPORTANT. É a mesma ideia do bloco de naturalidade da receita `natural`, usada na imagem:

```
LOOK: Unedited vertical iPhone video recorded by an ordinary person, not a professional shoot. Real skin texture with visible pores, natural body hair, natural blinking and small imperfect movements. Ordinary iPhone quality: sharp, everything in focus, mild noise, true-to-life colors, no background blur, no filter, no beauty effect. Natural sound of the place.
```

Nunca escreva "cinematic", "professional", "bokeh", "studio lighting", "8k" nesses vídeos. Peça de marca, produto em estúdio e animação não usam este bloco.

## Modelo: tomada contínua (padrão)

Em inglês, com as falas em português:

```
Create a <N>-second vertical 9:16 realistic UGC <testimonial> video for <produto>.

Use <imagem.jpg> as the only reference for <the man/woman>, the clothes and the place. Keep the face, hair, clothes and place exactly the same.

IMPORTANT: No captions, no subtitles, no text overlays, no added written words, no music. No other brand logos. Spoken dialogue in Brazilian Portuguese, natural and conversational.

LOOK: <o bloco de naturalidade>

CAMERA: <a câmera, uma só para o clipe inteiro>

ACTION: <o que a pessoa faz enquanto fala, em ordem, sem corte>
Dialogue: "<fala inteira>"
```

## Modelo: com cortes (só quando a pessoa pedir)

O Omni faz cortes dentro do clipe: 10 s comportam 2 ou 3 cenas. Use o mesmo começo (Create, Use, IMPORTANT, LOOK) e troque CAMERA e ACTION por cenas com tempo:

```
SCENE 1. 0–3s
<enquadramento e câmera> <lugar> <ação>
Dialogue: "<fala>"

SCENE 2. 3–6s
Hard cut to <outro ângulo ou enquadramento>. <ação ou detalhe>
Dialogue: "<fala>"

SCENE 3. 6–10s
Hard cut to <outro ângulo ou enquadramento>. <ação final>
Dialogue: "<fala final>"
```

- **Opções de câmera:** câmera na mão, selfie, selfie no espelho, por cima do ombro, plano detalhe, close, plano aberto, de baixo para cima, travelling, aproximação lenta.
- **Nem toda cena precisa da pessoa:** o espaço, um detalhe das mãos ou o produto dão ritmo.

## Vale para os dois

- **Uma referência por coisa que precisa ficar igual** (personagem, lugar, produto, logo), chamada pelo nome do arquivo, com "Keep … consistent".
- **Fala:** cerca de 4,6 palavras por segundo, com 1 segundo livre no fim (8 s ≈ 32, 10 s ≈ 41, 15 s ≈ 64).
- **Objetos na mão:** diga o que ela segura e em qual mão, e que não segura mais nada.
- **Mãos:** escreva no ACTION "exactly two hands, five fingers on each hand" e confira na folha de quadros (`quadro --inteiro`): o Omni às vezes põe uma terceira mão ou dedos a mais.
- **Logo em objeto:** anexe o arquivo do logo, diga em qual objeto ele aparece e escreva o texto exato.
- **Cena seguinte de um comercial:** repita as referências e o bloco IMPORTANT, e recomece o tempo em 0. (Depoimento é diferente: veja "o vídeo continua, não recomeça".)
