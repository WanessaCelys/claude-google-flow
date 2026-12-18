# Google Flow para o Claude Code

Skill (plugin) para o **Claude Code** gerar imagens (**Nano Banana**) e vídeos (**Omni**) no **Google Flow** usando o seu próprio Chrome. Você pede em português, o Claude escreve o prompt, gera e baixa o arquivo, e **sempre mostra o custo em créditos antes de gerar**.

> Projeto independente. Não é do Google nem afiliado ao Google. Google Flow, Nano Banana, Omni e Veo são marcas do Google.

## Exemplo

> *"Gera uma imagem natural, estilo foto de celular, de uma florista de uns 45 anos cortando girassóis. Depois a mesma mulher embrulhando o buquê."*

| Cena 1 | Cena 2 (mesma pessoa, com a cena 1 como referência) |
|---|---|
| <img src="docs/exemplo-cena1.jpg" width="260" alt="Florista cortando girassóis"> | <img src="docs/exemplo-cena2.jpg" width="260" alt="A mesma florista embrulhando o buquê"> |

Duas imagens, 0 créditos. O Claude mostrou o custo antes, gerou, conferiu mãos e rosto e entregou os arquivos.

<details>
<summary><b>In English</b></summary>

A Claude Code plugin that generates images (Nano Banana) and videos (Omni) in Google Flow using your own Chrome, with one command per generation instead of having Claude click through the screen. You decide the prompts, video length, style and format; it uses your prompts as-is, generates one by one or in batches, shows a visual storyboard with the credit cost of each scene, joins clips into one video with ffmpeg, keeps a log of credits spent and remaining per account, and **always shows the cost and waits for your OK before spending anything**. It also makes continuous testimonial videos: on paid plans, Flow's Extend continues the same video with no cut and the same voice; on free accounts, the next clip starts from the last frame of the previous one. Before showing a video, it checks every second of it on a contact sheet (`quadro`). Optional prompt recipes for images (natural phone photo, corporate, product) and for video (camera, testimonial, multi-location ad) when you ask Claude to write one. The skill text is in Portuguese; Claude answers in your language.

Install: `/plugin install google-flow --marketplace WanessaCelys/claude-google-flow`. Requirements: Claude Code, Python 3.10+, Google Chrome, a Google account with Flow access. Independent project, not affiliated with Google.
</details>

## O que ela faz

Uma ferramenta para gerar no Google Flow **gastando poucos tokens e com os gastos sob controle**. Quem decide os prompts, a duração, o estilo e o formato é você; o Claude usa o que você trouxer exatamente como está e só escreve ou sugere quando você pede.

- **Imagens e vídeos no Flow** com um comando por geração, sem o Claude ficar clicando na tela passo a passo, uma a uma ou em lote.
- **Depoimento contínuo:** um vídeo de 20 s ou mais que parece uma gravação só. No plano pago, o robô usa o **Estender** do Flow, que continua o próprio vídeo sem corte e com a mesma voz. Na conta gratuita, o vídeo seguinte começa do quadro final do anterior e os dois são unidos com um corte seco.
- **Conferir o vídeo inteiro (`quadro`):** antes de mostrar um vídeo, o robô monta uma folha com um quadro por segundo para achar mão errada, pessoa a mais, logo inventado ou rosto diferente. Sem crédito.
- **Imagem de referência enviada uma vez só:** nas próximas gerações, o robô marca a imagem com `@` no projeto do Flow, em vez de enviar de novo.
- **Opções de duração:** pediu um vídeo de 30 s? Mostra os jeitos de dividir (ex.: 3 vídeos de 10 s ou 5 de 6 s = 90 créditos; 2 de 15 s = 120) para você escolher.
- **Storyboard visual:** em projetos com várias cenas, abre uma página com quem aparece e onde, uma barra de tempo (segundos de cada cena, transições, duração final), as cenas com imagem, ângulo e fala, os prompts (com botão Copiar) e o custo de cada uma, para você aprovar antes de gastar.
- **Juntar os vídeos:** une as cenas num vídeo só, com corte seco ou transições clássicas (suave, esmaecer para o preto ou o branco, deslizar para a esquerda ou a direita, aproximar, afastar) em cada junção, aproveitando só o trecho bom de um clipe se precisar, e música de fundo opcional. Roda no seu computador, sem crédito.
- **Gastos e créditos:** mostra o custo antes de cada geração, diz quanto sobrou depois e guarda um registro de tudo o que foi gerado (`gastos`), por tipo e por conta.
- **Vídeos em 720p** (o tamanho original do Flow) e, se você quiser, **download em 1080p** (só nos planos pagos do Google AI).
- **Receitas de prompt** (opcionais) para quando você pedir que o Claude escreva: imagem (foto natural de celular, institucional e produto) e vídeo (câmera, depoimento, comercial com vários ambientes).

## Requisitos

- [Claude Code](https://claude.com/claude-code) instalado no computador (não funciona no claude.ai pelo navegador: a skill precisa abrir o Chrome local).
- **Python 3.10+** e **Google Chrome**. O Claude instala o resto no primeiro uso: Playwright (1.45 ou mais novo) e ffmpeg (`imageio-ffmpeg`), que o robô usa para estender, conferir e juntar vídeos.
- Uma conta Google com acesso ao Google Flow. Imagens não gastam crédito; a conta gratuita ganha 50 créditos por dia, que pagam um vídeo de 10 s ou dois de 8 s.

## Instalar

**Jeito mais fácil:** abra o Claude Code e peça:

```
Instala o plugin do GitHub WanessaCelys/claude-google-flow
```

**Ou pelo comando do Claude Code** (um passo, Claude Code 2.1.275 ou mais novo):

```
/plugin install google-flow --marketplace WanessaCelys/claude-google-flow
```

Em versões mais antigas, em dois passos:

```
/plugin marketplace add WanessaCelys/claude-google-flow
/plugin install google-flow@claude-google-flow
```

Depois de instalar, feche e abra o Claude Code de novo.

**Ou manualmente:** baixe este repositório (botão *Code → Download ZIP*) e copie a pasta `plugins/google-flow/skills/flow` para `~/.claude/skills/flow` (no Windows: `C:\Users\<você>\.claude\skills\flow`).

## Primeiro uso

Peça qualquer coisa como *"gera uma imagem no Flow de uma mulher numa cafeteria, estilo foto de celular"*. Na primeira vez o Claude:

1. instala o Playwright e o ffmpeg (`python -m pip install playwright imageio-ffmpeg`);
2. abre uma janela do Chrome para **você** entrar na sua conta Google (o Claude nunca vê nem digita a sua senha);
3. pergunta se a sua conta Google é de plano pago ou gratuita, o formato mais usado, a resolução de download e se você usa mais de uma conta, e guarda as respostas.

**No Mac e no Linux** o comando do Python é `python3`. A instalação fica `python3 -m pip install --user playwright imageio-ffmpeg`. Se o sistema recusar com o erro "externally-managed-environment", crie um ambiente só para o robô:

```
python3 -m venv ~/.venvs/flow
~/.venvs/flow/bin/pip install playwright imageio-ffmpeg
```

e peça ao Claude para rodar o robô com `~/.venvs/flow/bin/python`.

Os comandos rodam da pasta do seu projeto: as imagens e os vídeos ficam lá, nunca dentro da pasta do plugin, que é trocada quando ele atualiza.

Exemplos de pedidos:

- *"Gera 3 imagens naturais de uma barbearia de bairro, 9:16."*
- *"Usa este prompt exatamente como está e gera em 16:9: …"*
- *"Faz um anúncio de 3 cenas para a minha padaria, com uma cliente falando em português."*
- *"Faz um depoimento de 20 s, sem corte, de uma cliente contando como o produto ajudou."*
- *"Baixa em 1080p o vídeo que acabamos de gerar."*
- *"Junta as 3 cenas num vídeo só, com transição suave e esta música."*

## Custos (créditos do Google Flow, conferidos em 17/12/2026)

| O quê | Créditos |
|---|---|
| Imagem (Nano Banana) | 0 |
| Vídeo de 3 a 10 s (Omni 1.2, 720p) | 3 por segundo: 4 s = 12, 8 s = 24, 10 s = 30 |
| Vídeo de 11 a 15 s (só planos pagos) | 6 por segundo extra: 12 s = 42, 15 s = 60 |
| Estender um vídeo, sem corte (só planos pagos) | o mesmo preço de um clipe novo, até 10 s por vez: 10 s = 30 |
| Download em 1080p (opcional, só planos pagos) | 0 até 10 s; +1 por segundo acima disso |

O Google muda esses valores. A skill confere o preço que o próprio Flow mostra antes de cada geração e para, sem gastar, se for diferente do combinado. Toda conta ganha 50 créditos por dia, que não acumulam; os planos pagos têm mais. O Omni 1.1, que custava metade, saiu do Flow em 5/12/2026.

## Segurança e privacidade

- **Tudo roda no seu computador.** O login fica salvo só na sua máquina (`~/.config/flow`). O robô só fala com o próprio Google Flow. A única outra conexão é da página do storyboard, que baixa as fontes de letra do Google Fonts ao abrir no navegador (nada do seu projeto vai junto).
- **O Claude nunca digita senha.** Você entra na sua conta na janela do Chrome que a skill abre.
- **Nenhum crédito é gasto sem o seu ok.** Vídeos só são gerados depois que você aprova o custo, e a skill nunca clica em "Fazer upgrade", "Adicionar créditos" nem "Refazer extensão" (este cobra na hora, sem confirmar).
- **A janela do robô:** enquanto está aberta, o Chrome do robô aceita controle de programas do seu próprio computador (sites não conseguem). Ele só se conecta ao Chrome do perfil dele e recusa qualquer outro. Quando terminar, peça ao Claude para fechar a janela (`flow.py fechar`); o login continua salvo. Não use em computador compartilhado.
- **Arquivos:** o robô só grava dentro da pasta do projeto, não sobrescreve arquivo existente e, se uma geração não baixar, rodar de novo só baixa, sem gastar outra vez.
- **Termos do Google:** os termos costumam proibir automação e o uso de várias contas para somar créditos, com risco de bloqueio da conta. O recomendado é usar uma conta só. Você é responsável pelo uso da sua conta.
- O código é aberto: o robô está em [`plugins/google-flow/skills/flow/scripts/flow.py`](plugins/google-flow/skills/flow/scripts/flow.py) e pode ser lido antes de instalar.

## Atualizar e desinstalar

```
/plugin update google-flow@claude-google-flow
/plugin uninstall google-flow@claude-google-flow
```

Para apagar também o login e as preferências salvas, apague a pasta `~/.config/flow`.

## Problemas comuns

- **"O Flow mudou a tela" / um botão não é encontrado:** primeiro atualize o plugin (veja acima), que pode já ter a correção. Se continuar, peça ao Claude *"o Flow mudou, roda o mapear e corrige"*. Ele só ajusta os nomes dos botões e mostra a mudança antes de usar.
- **Gerou mas não baixou:** peça de novo. O robô só baixa o que já foi gerado, sem cobrar outra vez.
- **Pede para aceitar "Direitos de uso desta imagem":** acontece só na primeira vez. Aceite na janela do Chrome e peça de novo.
- **Não achou o Chrome:** instale o Google Chrome ou defina a variável `FLOW_CHROME` com o caminho dele.

## Licença

[MIT](LICENSE). Use, modifique e compartilhe à vontade.
