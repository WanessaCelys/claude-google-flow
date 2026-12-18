# projeto.json e storyboard (modo projeto)

O storyboard é sempre gerado no modo projeto, mesmo que a pessoa não peça: é onde ela vê o projeto inteiro e o custo antes de qualquer gasto. Ele sai do `projeto.json` pelo comando `flow.py storyboard`, igual para todo mundo, e gasta poucos tokens (o Claude escreve o JSON uma vez; a página é montada pelo robô).

## Formato do projeto.json

```json
{
  "titulo": "Loja X · comercial 30 s",
  "formato": "9:16",
  "estilo": "natural (UGC)", "idioma": "pt-BR", "musica": "sem música", "legendas": "sem legendas", "download": "720p",
  "saldo": 36,
  "fotos_do_lugar": ["ref/salao.jpg"],
  "personagens": [
    {"nome": "Bolinha", "prompt_imagem": "o cachorro mascote, estilo animação 3D (o prompt da pessoa)", "referencias": []},
    {"nome": "Dono da loja", "foto": "ref/dono.jpg"}
  ],
  "cenas": [
    {
      "descricao": "Gancho: o que acontece, em uma frase",
      "cenario": "Fachada da loja",
      "plano": "Plano aberto, câmera na altura dos olhos",
      "segundos": 4,
      "fala": "Frase dita na cena (ou vazio)",
      "transicao": "corte",
      "referencias": ["ref/fachada.png"],
      "prompt_imagem": "prompt da imagem (o da pessoa)",
      "prompt_video": "prompt do vídeo (o da pessoa)",
      "imagens_extra": ["ref_loja.jpg"],
      "baixar": "1080p"
    }
  ]
}
```
- `continuidade` (opcional, no projeto): para **depoimento** e todo vídeo de um cenário só dividido em mais de um clipe. Só a cena 1 tem `prompt_imagem`. Comercial com vários ambientes não usa este campo. Passo a passo em `receitas/video.md`.
  - `true` (Estender, plano pago): cada cena seguinte continua o próprio vídeo no Flow, sem corte, e soma de 3 a 10 s. No `prompt_video` dela vai só `ACTION: ...` e `Dialogue: "..."`; o robô acrescenta o resto e o storyboard mostra o texto final. As saídas são `cena01.mp4`, `ate_cena02.mp4`, `ate_cena03.mp4`; a última é o vídeo inteiro.
  - `"quadro"` (conta gratuita): cada cena seguinte começa do quadro final do vídeo anterior (`cena01_fim.jpg`) e leva junto a imagem base (`cena01.jpg`). O `prompt_video` dela é completo, como o da cena 1. Use `corte` em todas as transições.
  - Nos dois, toda cena com fala ganha o bloco SPEAKER (só a pessoa da imagem fala; quem filma nunca fala). Para mudar esse bloco, escreva o seu "SPEAKER: ..." no `prompt_video`.

  Exemplo (depoimento de 20 s, plano pago):
  ```json
  {"titulo": "Depoimento 20 s", "formato": "9:16", "idioma": "pt-BR", "continuidade": true,
   "cenas": [
     {"descricao": "Conta o problema", "segundos": 10, "fala": "...", "prompt_imagem": "...",
      "prompt_video": "Create a 10-second ... CAMERA: ... ACTION: ... Dialogue: \"...\""},
     {"descricao": "Conta como resolveu", "segundos": 10, "fala": "...",
      "prompt_video": "ACTION: ... Dialogue: \"...\""}]}
  ```
- `sem_alteracao` (opcional, no projeto ou na cena): `true` quando a pessoa quer o mesmo personagem e o mesmo cenário das imagens enviadas, sem mudança. O robô acrescenta no fim do prompt de imagem e de vídeo a frase que pede para usar só as imagens enviadas como referência.
- `personagens` (opcional, só se houver): o que aparece em mais de uma cena e precisa ficar igual (pessoa, animal, mascote, desenho). Com `foto`, usa a imagem enviada; com `prompt_imagem`, gera `personagem_<nome>.jpg` antes das cenas (0 crédito) e aparece no topo do storyboard, em "Quem aparece", para aprovar a aparência. As cenas usam esse arquivo em `referencias`.
- `cenario`, `plano` e `fotos_do_lugar` (opcionais): servem só para a página. Nunca entram em prompt nem no lote, e não mudam o custo.
  - `cenario` (na cena): o lugar, em poucas palavras ("Academia", "Fachada da loja"). Cenas seguidas com o mesmo `cenario` aparecem juntas, num momento só. Sem ele, cada cena é um momento, com a `descricao` como título.
  - `plano` (na cena): o ângulo da câmera, curto ("Plano médio das duas, de perfil"). Sem ele, a página mostra a primeira frase da linha `CAMERA:` do `prompt_video`, se houver.
  - `fotos_do_lugar` (no projeto): fotos do lugar que a pessoa mandou só para conferir. Aparecem no topo, junto com os personagens. A foto que vai para o Flow entra em `referencias` da cena e já aparece no topo.
- As cenas viram `cena01.jpg`/`cena01.mp4`, `cena02…` na ordem. Referências são caminhos dentro da pasta do projeto (fotos reais em `ref/`, imagens de cenas anteriores pelo nome).
- `transicao` é a passagem **para a próxima** cena: `corte`, `suave`, `esmaecer-preto`, `esmaecer-branco`, `deslizar-esquerda`, `deslizar-direita`, `aproximar` ou `afastar`. A última cena não precisa.
- `saldo`: o resultado de `flow.py saldo` (com várias contas, a soma das contas que vão pagar).
- `segundos`: a duração que a pessoa escolheu (de 3 a 15 s; acima de 10 s, só em plano pago). `imagens_extra`: imagens a mais para o vídeo (ex.: o segundo ambiente que o clipe atravessa).
- `baixar: "1080p"` só se a pessoa pediu e tem plano pago (sem custo até 10 s; +1 crédito por segundo acima disso).
- `imagem` (opcional, na cena, no lugar de `prompt_imagem`): uma imagem que já existe na pasta, que o vídeo da cena usa sem gerar outra. É o caso de outro ângulo do mesmo cenário (`"imagem": "cena01.jpg"`, com o plano escrito no `prompt_video`) e da resposta num diálogo entre duas pessoas. Imagem nova só quando muda o cenário ou entra alguém que a imagem não mostra.
- Cena só de imagem: deixe `prompt_video` vazio. Vídeo só com texto: deixe `prompt_imagem` e `imagem` vazios.

## Comandos
- `flow.py storyboard projeto.json --itens personagens` → `itens_personagens.json` (só as imagens dos personagens, para aprovar a aparência primeiro).
- `flow.py storyboard projeto.json --itens imagens --abrir` → `storyboard.html` + `itens_imagens.json` (etapa das imagens).
- Depois das imagens, o mesmo comando mostra as imagens na página para a aprovação.
- `flow.py storyboard projeto.json --itens videos` → `itens_videos.json` (só das imagens aprovadas).
- Com `continuidade`, `flow.py lote itens_videos.json` gera o vídeo 1 e para. Com `true`, para você conferir (`flow.py quadro cena01.mp4 --inteiro` e o som); com `"quadro"`, para você escolher o quadro final (`flow.py quadro cena01.mp4`, depois `--em <segundos>`). Rode o mesmo lote de novo: ele pula o que já existe, e o ok do custo já dado para o total continua valendo.

## Na conversa
Além de abrir a página (e avisar que abriu), mostre um resumo curto: a tabela (cena, duração, transição, créditos), o total, o saldo e a pergunta da etapa ("Posso gerar as N imagens (0 créditos)?" e, com as imagens prontas, "Aprova as N imagens e os X créditos dos vídeos?"). Os prompts completos ficam na página.

## Quando o saldo não cobre tudo
Diga quanto falta e dê as saídas, sem escolher pela pessoa:
- gerar agora todas as imagens (de graça) e só os vídeos que o saldo paga, deixando o resto para quando os créditos renovarem;
- encurtar cenas (cada segundo a menos economiza 3 créditos);
- se a pessoa usa mais de uma conta, mostrar de qual conta sai cada vídeo.
Nunca sugira comprar créditos nem clique em "Adicionar créditos".
