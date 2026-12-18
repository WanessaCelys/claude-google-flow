"""Gera imagens e vídeos no Google Flow (flow.google.com) controlando o Chrome por Playwright, sem o Claude
clicar na tela passo a passo (um comando por geração, bem menos tokens). Serve a qualquer projeto: o pedido
(prompt) e os arquivos vêm de quem chama; este script não conhece roteiro nem estilo.

Rode da pasta do projeto, chamando este arquivo pelo caminho completo (python "<pasta da skill>/scripts/flow.py" ...).
Nunca grave imagens e vídeos dentro da pasta da skill: ela é trocada quando o plugin atualiza.

  python flow.py verificar                          # confere Playwright, Chrome, ffmpeg e o perfil da conta
  python flow.py login [2|3]                        # abre o Chrome da conta; a pessoa entra uma vez e deixa aberto
  python flow.py saldo                              # saldo de cada conta com login
  python flow.py mapear [arquivo]                   # lista os botões da tela (para ajustar SELETORES se o Flow mudar)
  python flow.py preferencias [--plano pago|gratuito] [--formato 9:16] [--download 720p]
  python flow.py imagem --prompt-arquivo p.txt --saida img.jpg [--ref a.jpg --ref b.jpg] [--formato 9:16]
  python flow.py video  --prompt-arquivo p.txt [--imagem img.jpg] --saida clipe.mp4 --segundos 8 --confirmo [--max N]
                        [--formato 9:16] [--baixar 1080p]   # sem --imagem: so texto; gera sempre em 720p
  python flow.py juntar cena01.mp4@0-6 cena02.mp4 --saida final.mp4 [--transicao suave] [--musica m.mp3]   # sem crédito
  python flow.py juntar cena01.mp4 cena02.mp4 --saida final.mp4 --depoimento   # corte seco, vídeo 2 com zoom de 1.2
  python flow.py storyboard projeto.json [--itens imagens|videos] [--abrir]   # página para aprovar + itens do lote
  python flow.py opcoes 30 [--1080p]                 # jeitos de dividir um vídeo de 30 s em clipes, com o custo
  python flow.py gastos [--dias 7]                  # quanto já gastou, por tipo e por conta (registro local)
  python flow.py fechar                             # fecha a janela do robô quando terminar (o login continua salvo)
  python flow.py ampliar <vídeo baixado ou link dele no Flow> --saida clipe_1080p.mp4 --confirmo   # 1080p de um vídeo já gerado
  python flow.py estender cena01.mp4 --prompt-arquivo p.txt --saida ate_cena02.mp4 --segundos 10 --confirmo [--max N]
                        [--link <página do vídeo no Flow>] [--ensaio]   # continua o vídeo sem corte; só planos pagos
  python flow.py quadro cena01.mp4 --inteiro        # um quadro por segundo do vídeo todo, para conferir; sem crédito
  python flow.py quadro cena01.mp4 [--em 9.6]       # quadros do fim do vídeo, para o próximo continuar dele; sem crédito
  python flow.py lote itens.json [--confirmo] [--max N]   # várias gerações; pula as que já existem

Imagem: Nano Banana (sem gasto de crédito). Vídeo: gasta crédito, então exige --confirmo.
Omni 1.2 Flash, de 3 a 15 s: 3 créditos por segundo até 10 s (8 s = 24, 10 s = 30) e 6 por segundo extra de 11 a 15 s
(15 s = 60; só planos pagos). O Omni 1.1 saiu do Flow em 5/12/2026.
Vídeo é gerado sempre em 720p (o tamanho original do Flow). 1080p é opcional, no download (--baixar 1080p; sem custo até 10 s, só planos pagos).
Duração fora da tabela de custos: o script lê o preço que o próprio Flow mostra e só gera se couber no --max.
A pessoa faz o login; o Claude nunca digita senha. Variáveis: FLOW_HOME (pasta de perfis), FLOW_CHROME, FLOW_CONTAS.
"""
import hashlib
import html
import json
import math
import os
import re
from collections import Counter
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.request
from pathlib import Path
from urllib.parse import quote

URL = "https://flow.google.com"


def _pasta_de_perfis():
    """FLOW_HOME, ou ~/.config/flow (login, projeto e preferências)."""
    if os.environ.get("FLOW_HOME"):
        return Path(os.environ["FLOW_HOME"])
    return Path.home() / ".config" / "flow"


CONFIG = _pasta_de_perfis()


def _ordem_das_contas():
    """Ordem em que as contas são usadas: padrão 1, 2, 3. Para usar as contas grátis primeiro, crie
    CONFIG/config.json com {"ordem": [2, 3, 1]}. Uma conta só (o normal) ignora isso."""
    arq = CONFIG / "config.json"
    if arq.exists():
        try:
            return tuple(int(x) for x in json.loads(arq.read_text(encoding="utf-8"))["ordem"])
        except (ValueError, KeyError, TypeError):
            sys.exit(f'{arq} inválido: esperado {{"ordem": [2, 3, 1]}}.')
    return (1, 2, 3)


CONTAS = _ordem_das_contas()
ATUAL = 1


def achar_chrome():
    """Chrome do computador: FLOW_CHROME, caminhos comuns (Windows, macOS) ou o PATH (Linux)."""
    if os.environ.get("FLOW_CHROME"):
        return os.environ["FLOW_CHROME"]
    comuns = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        str(Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for c in comuns:
        if Path(c).exists():
            return c
    for nome in ("google-chrome", "google-chrome-stable", "chromium", "chrome"):
        achado = shutil.which(nome)
        if achado:
            return achado
    sys.exit("Não achei o Chrome. Instale o Google Chrome ou defina FLOW_CHROME com o caminho dele.")


def conta(n):
    """Cada conta tem perfil de Chrome, porta e projeto próprios. A conta 1 mantém os nomes antigos."""
    sufixo = "" if n == 1 else f"-{n}"
    return {"perfil": CONFIG / f"flow-perfil{sufixo}", "porta": 9332 + n,
            "projeto": CONFIG / f"flow-projeto{sufixo}.txt"}


def contas_com_login():
    """Contas com perfil criado (a pasta existe). Isso não prova o login: ele só é conferido ao abrir o Flow.
    FLOW_CONTAS=1 (ou "1,3") limita às contas que a pessoa liberou no dia."""
    import os
    liberadas = [int(x) for x in os.environ.get("FLOW_CONTAS", "").split(",") if x.strip()]
    return [n for n in (liberadas or CONTAS) if conta(n)["perfil"].exists()]
# Omni 1.2 (x1, 720p), conferido no menu do Flow e na ajuda do Google em 17/12/2026. O Omni 1.1 saiu em 5/12/2026.
DURACAO_MIN, DURACAO_GRATIS, DURACAO_MAX = 3, 10, 15   # clipe: até 10 s em qualquer conta, até 15 s nos planos pagos
FORMATOS = {  # o que o Flow oferece desde dez/2026
    "image": ("8:1", "4:1", "21:9", "16:9", "3:2", "4:3", "5:4", "1:1", "4:5", "3:4", "2:3", "9:16", "1:4", "1:8"),
    "video": ("16:9", "9:16"),
}
ESPERA_GERACAO_MS = 8 * 60 * 1000

# Nomes acessíveis dos controles (conferidos no Chrome em 17/12/2026). Se o Google mudar a tela,
# rode `mapear` e corrija só aqui.
SELETORES = {
    "novo_projeto": "Novo projeto",
    "aba_projetos": "Projetos",
    "config": "Gatilho de configurações",
    "gerar": "Iniciar geração",
    "inicio": "Início",
    "adicionar": "Menu para adicionar arquivos",
    "enviar_midia": "Fazer upload de mídia",   # era "Enviar mídia" até nov/2026
    "pesquisar": "Pesquisar recursos",  # busca que abre ao digitar @
    "apagar": "Apagar comando",
    "elementos_add": "Adicionar elementos à caixa de comando",
    "baixar": "Baixar mídia",
    "original": "Tamanho original",
    "avatar": "Detalhes da conta",
    "menu_arquivos": "Menu para adicionar arquivos",
    "aba_video": "Vídeo",
    "aba_imagem": "Imagem",
    "frames": "Frames",
    "elementos": "Elementos",
    "omni": "Omni 1.2 Flash",
    "nano": "Nano Banana 2.1",
    "formato": "9:16",
    "resolucao": "720p",
    "x1": "x1",
    "todas_midias": "Todas as mídias",
    "remover_comando": "Remover comando",
    "adicionar_clipe": "Adicionar clipe",  # o + no fim da linha do tempo, na página do vídeo
    "estender": "Estender",
}
AGENTE = re.compile(r"^Agente( do Flow)?$")  # era "Agente" até nov/2026
COMANDOS_DIRETOS = {"image": "/image", "video": "/video"}  # layout novo: gera direto, sem o agente
# Nunca clicar. "Refazer extensão" gera e cobra na hora, sem mostrar o preço nem pedir confirmação (visto em 17/12/2026).
PROIBIDOS = ("Fazer upgrade", "Adicionar créditos", "Refazer extensão")


# ---------- regras (testadas) ----------

def ler_saldo(texto):
    m = re.search(r"([\d.]+)\s*créditos do Google Flow", texto or "")
    return int(m.group(1).replace(".", "")) if m else None


def custo_video(segundos):
    """3 créditos por segundo até 10 s; de 11 a 15 s, 6 por segundo extra."""
    if not DURACAO_MIN <= segundos <= DURACAO_MAX:
        sys.exit(f"O Omni faz clipes de {DURACAO_MIN} a {DURACAO_MAX} s e o pedido foi de {segundos} s. Nada foi gasto.")
    return 3 * min(segundos, DURACAO_GRATIS) + 6 * max(0, segundos - DURACAO_GRATIS)


def conferir_formato(tipo, formato):
    if formato not in FORMATOS[tipo]:
        nome = "vídeo" if tipo == "video" else "imagem"
        sys.exit(f"O Flow não faz {nome} em {formato}. Formatos: {', '.join(FORMATOS[tipo])}. Nada foi gerado.")


def passo_da_barra(segundos, passo_maximo):
    """A barra de duração começa em 3 s e cada passo soma 1 s. O fim dela depende do plano da conta."""
    limite = DURACAO_MIN + passo_maximo
    if segundos > limite:
        sys.exit(f"Esta conta faz clipes de até {limite} s e o pedido foi de {segundos} s (de 11 a 15 s, só nos planos "
                 "pagos do Google AI). Nada foi gerado: use menos segundos ou outra conta.")
    return segundos - DURACAO_MIN


def ler_custo_menu(texto):
    m = re.search(r"vai usar\s*(\d+)\s*créditos", texto or "")
    return int(m.group(1)) if m else None


def conferir_custo_menu(mostrado, esperado):
    """O Flow tem que mostrar exatamente o custo combinado com a pessoa."""
    if mostrado != esperado:
        sys.exit(f"O Flow mostra {mostrado} créditos, o combinado era {esperado}. Nada foi gerado: confira x1 e a duração.")
    return mostrado


def opcoes_video(segundos, modo="elementos", formato="9:16"):
    """Elementos: a imagem entra como única referência (o prompt diz isso). Frames só se for usar quadro final.
    Resolução sempre 720p (tamanho original); 1080p é pedido no download."""
    SELETORES["formato"] = formato
    SELETORES["resolucao"] = "720p"
    return ["aba_video", modo, "formato", "omni", "resolucao", "duracao_barra", "x1"]


def opcoes_do_menu(opcoes, direto):
    """No modo direto do layout novo o tipo já foi escolhido no comando (/image, /video): o menu não tem as abas."""
    return [o for o in opcoes if not (direto and o in ("aba_video", "aba_imagem", "elementos", "frames"))]


def escolher_conta(saldos, custo):
    """saldos: {conta: créditos ou None}. Primeira conta, na ordem, que paga a cena."""
    for n, saldo in saldos.items():
        if saldo is not None and saldo >= custo:
            return n
    return None


def conferir_gasto(saldo, custo):
    if saldo is None:
        sys.exit("Não consegui ler o saldo do Flow. Nada foi gasto.")
    if saldo < custo:
        sys.exit(f"Saldo {saldo} créditos, a cena custa {custo}. Nada foi gasto: espere os créditos renovarem ou use menos segundos.")
    return saldo - custo


# ---------- navegador ----------

def padrao_perfil(perfil, posix=False):
    """Expressão que acha, na linha de comando de um processo, exatamente este perfil (não o -2, -3...).
    posix=True: a mesma expressão no formato do `pkill -f` (Mac e Linux), que não entende (?:...) nem \\s."""
    if posix:
        return '--user-data-dir="?' + re.sub(r'([.\[\]()*+?{}|^$\\])', r'\\\1', str(perfil)) + '"?([[:space:]]|$)'
    return r'--user-data-dir="?' + re.escape(str(perfil)) + r'"?(?:\s|$)'


def _linhas_de_comando_do_chrome():
    if sys.platform == "win32":
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | ForEach-Object { $_.CommandLine }"],
                           capture_output=True, text=True)
    else:
        r = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True)
    return r.stdout.splitlines()


def _porta_e_do_nosso_chrome(porta, perfil):
    """A porta de controle só é usada se quem está nela é o Chrome do perfil do robô. Outro Chrome aberto com
    depuração (de outro programa ou outro perfil) nunca é controlado."""
    alvo = re.compile(padrao_perfil(perfil))
    return any(f"--remote-debugging-port={porta}" in l and alvo.search(l) for l in _linhas_de_comando_do_chrome())


def _chrome_aberto():
    c = conta(ATUAL)
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{c['porta']}/json/version", timeout=2)
    except OSError:
        return False
    if not _porta_e_do_nosso_chrome(c["porta"], c["perfil"]):
        sys.exit(f"A porta {c['porta']} está em uso por outro programa ou outro Chrome, não pelo Chrome do robô "
                 f"({c['perfil']}). Por segurança o robô não se conecta. Feche esse programa e rode de novo.")
    return True


def _abrir_chrome():
    """Chrome comum, com perfil próprio. O Google não aceita login em navegador lançado pela automação,
    então o script só se conecta a este Chrome depois que a pessoa entrou."""
    if _chrome_aberto():
        return
    c = conta(ATUAL)
    c["perfil"].mkdir(parents=True, exist_ok=True)
    subprocess.Popen([achar_chrome(), f"--remote-debugging-port={c['porta']}", f"--user-data-dir={c['perfil']}",
                      "--no-first-run", URL])
    for _ in range(30):
        if _chrome_aberto():
            return
        time.sleep(1)
    sys.exit("O Chrome do Flow não abriu.")


def _fechar_chrome_da_conta():
    """Fecha só o Chrome desta conta (pelo perfil). O login fica salvo no perfil."""
    if sys.platform != "win32":
        subprocess.run(["pkill", "-f", "--", padrao_perfil(conta(ATUAL)["perfil"], posix=True)], capture_output=True)
        time.sleep(3)
        return
    padrao = padrao_perfil(conta(ATUAL)["perfil"]).replace("'", "''")
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
                    f"Where-Object {{ $_.CommandLine -match '{padrao}' }} | "
                    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
                   capture_output=True)
    time.sleep(3)


def _abrir(p):
    _abrir_chrome()
    url = f"http://127.0.0.1:{conta(ATUAL)['porta']}"
    try:
        navegador = p.chromium.connect_over_cdp(url, timeout=20000)
    except Exception:  # o Chrome da conta às vezes trava e não aceita mais controle: reinicia só ele
        print(f"Conta {ATUAL}: Chrome travado, reiniciando.")
        _fechar_chrome_da_conta()
        _abrir_chrome()
        navegador = p.chromium.connect_over_cdp(url, timeout=60000)
    ctx = navegador.contexts[0]
    pagina = ctx.new_page()
    return pagina, pagina


def _clicar(pg, chave, exato=False):
    nome = SELETORES[chave]
    if any(x in nome for x in PROIBIDOS):
        raise RuntimeError(f"Botão proibido: {nome}")
    for papel in ("radio", "menuitem", "option", "tab", "button"):
        alvo = pg.get_by_role(papel, name=nome, exact=exato)
        if alvo.count():
            alvo.first.click()
            return
    pg.get_by_text(nome, exact=exato).first.click()


def _fechar_novidades(pg):
    """Pop-up "O que há de novo" (visto em 24/11/2026): o conteúdo vem num iframe paginado com uma seta;
    o botão "Começar" só libera na última página. Esc e clique no fundo não fecham."""
    dlg = pg.locator("#changelog-dialog")
    if not dlg.count():
        return
    comecar = dlg.locator("button", has_text="Come")
    for _ in range(15):
        if comecar.is_enabled():
            comecar.click()
            pg.wait_for_timeout(800)
            return
        # a seta "Next" é um <label role=button> dentro do iframe (só a da página visível está clicável)
        setas = pg.frame_locator("#changelog-dialog iframe").locator("[aria-label=Next]")
        for i in range(setas.count()):
            if setas.nth(i).is_visible():
                setas.nth(i).click()
                break
        pg.wait_for_timeout(700)
    print("Aviso: não consegui fechar o pop-up de novidades do Flow; feche à mão e rode de novo.")


def _fechar_paineis(pg):
    """Fecha painéis do Flow (conta, menus, configuração). Esc primeiro; se não fechar, clica no fundo
    ou, no menu de configuração (que não tem fundo), no próprio gatilho."""
    _fechar_novidades(pg)
    for _ in range(4):
        paineis = pg.locator(".cdk-overlay-pane")
        if not any(paineis.nth(i).inner_text().strip() for i in range(paineis.count())):
            return
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(400)
        fundo = pg.locator(".cdk-overlay-backdrop-showing")
        if fundo.count():
            fundo.last.click(force=True)
        elif pg.locator(".cdk-overlay-container .credit-cost-label").count():
            pg.get_by_role("button", name=SELETORES["config"]).first.click(force=True)
        pg.wait_for_timeout(500)


def _agente_ligado(pg):
    agente = pg.get_by_role("button", name=AGENTE)
    return bool(agente.count()) and agente.first.get_attribute("aria-pressed") == "true"


def _desligar_agente(pg):
    """Contas novas do Flow abrem com o modo Agente ligado e o painel do agente aberto à direita: o pedido iria
    para o assistente, não direto para a geração. Desliga o Agente e fecha esse painel (visto em 18/11/2026)."""
    if _agente_ligado(pg):
        pg.get_by_role("button", name=AGENTE).first.click()
        pg.wait_for_timeout(800)
    painel = pg.locator("button[aria-label='Fechar']").filter(has_not_text="left_panel_close")
    if pg.get_by_role("button", name="Iniciar nova sessão").count() and painel.count():
        painel.first.click()
        pg.wait_for_timeout(800)


def _modo_direto(pg, tipo):
    """Layout novo do Flow (liberado aos poucos desde dez/2026): a caixa de comando é do agente e não tem o botão de
    configuração. Digitar "/image" ou "/video" gera direto, sem o agente, e o botão volta. Devolve True nesse layout."""
    remover = pg.get_by_role("button", name=SELETORES["remover_comando"])
    if remover.count():  # sobrou de um pedido anterior
        remover.first.click()
        pg.wait_for_timeout(800)
    config = pg.get_by_role("button", name=SELETORES["config"])
    if config.count():
        return False
    _limpar_caixa(pg)
    pg.keyboard.type("/")
    pg.wait_for_timeout(1200)
    comando = pg.locator(".cdk-overlay-container [role=option]", has_text=COMANDOS_DIRETOS[tipo])
    if comando.count():
        comando.first.click()
        pg.wait_for_timeout(1200)
    if not config.count():
        sys.exit("Não achei o botão de configuração nem o comando direto do Flow: a tela mudou. Rode `mapear`. "
                 "Nada foi gerado.")
    return True


def _conferir_geracao_direta(pg):
    """Última trava antes de gerar: com o agente na caixa de comando, o pedido viraria uma conversa, e ele pode
    gerar (e gastar) por conta própria."""
    if _agente_ligado(pg) or not pg.get_by_role("button", name=SELETORES["config"]).count():
        sys.exit("A caixa de comando está com o agente do Flow, não na geração direta. Nada foi gerado.")


def _pular_tour(pg):
    """Aviso de novidades do Flow ("1 / 5"), que cobre a tela e bloqueia os cliques."""
    tour = pg.locator(".walkthrough-dialog")
    for nome in ("Pular", "Concluir"):
        botao = tour.get_by_role("button", name=nome, exact=True)
        if botao.count():
            botao.first.click()
            pg.wait_for_timeout(800)
            return


def _filtrar_grade(pg, rotulo):
    """Filtro da grade. Desde dez/2026 é só um ícone, com o nome no aria-label; antes era o texto."""
    alvo = pg.get_by_role("button", name=rotulo, exact=True)
    if not alvo.count():
        alvo = pg.get_by_text(rotulo, exact=True)
    if not alvo.count():
        sys.exit(f"Não achei o filtro {rotulo}: o Flow mudou a tela. Rode `mapear`. Nada foi gerado.")
    alvo.first.click()


def _preparar(pg):
    """Tela limpa: sem tour nem painel aberto, sem busca filtrando a grade, vendo todas as mídias, comando vazio,
    modo Agente desligado."""
    _pular_tour(pg)
    _fechar_paineis(pg)
    _desligar_agente(pg)
    limpar = pg.get_by_role("button", name="Limpar entrada da pesquisa")
    if limpar.count() and limpar.first.is_visible():
        limpar.first.click()
        pg.wait_for_timeout(500)
    _filtrar_grade(pg, SELETORES["todas_midias"])
    pg.wait_for_timeout(1000)
    _apagar_comando(pg)


def _ir_ao_projeto(pg, preparar=True):
    arq = conta(ATUAL)["projeto"]
    url = arq.read_text(encoding="utf-8").strip() if arq.exists() else ""
    # ?hl=pt-BR: cada conta pode estar em outro idioma, e os SELETORES são em português
    pg.goto((url or URL).split("?")[0] + "?hl=pt-BR", wait_until="domcontentloaded", timeout=60000)
    # o Flow às vezes nunca fica "networkidle" (visto em 27/10): espera o load e segue
    try:
        pg.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        pg.wait_for_load_state("load")
        pg.wait_for_timeout(5000)
    if not url:
        aba = pg.get_by_role("tab", name=SELETORES["aba_projetos"])  # layout novo: "Novo projeto" fica nesta aba
        if aba.count():
            aba.first.click()
            pg.wait_for_timeout(3000)
        _clicar(pg, "novo_projeto")
        pg.wait_for_url(re.compile(r".*/project/.*"), timeout=60000)
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(pg.url.split("?")[0], encoding="utf-8")
    pg.wait_for_timeout(2000)
    if preparar:
        _preparar(pg)


def _saldo(pg):
    valor = ler_saldo(pg.inner_text("body"))
    if valor is None:
        _clicar(pg, "avatar")
        for _ in range(20):  # o painel da conta abre antes de o saldo carregar (até 10 s)
            pg.wait_for_timeout(500)
            valor = ler_saldo(pg.inner_text("body"))
            if valor is not None:
                break
        _fechar_paineis(pg)
    return valor


_PROPORCAO = re.compile(r"^\d+:\d+")


def _listas_do_menu(pg, de_formato):
    """Listas suspensas do menu de configuração. Desde dez/2026, em imagem são duas: a do formato ("16:9") e a do
    modelo ("Nano Banana 2.1"). Em vídeo, só a do modelo."""
    botoes = pg.locator(".cdk-overlay-container button", has_text="arrow_drop_down")
    todas = [botoes.nth(i) for i in range(botoes.count())]
    return [b for b in todas if bool(_PROPORCAO.match(b.inner_text().strip())) == de_formato]


def _primeira_linha(el):
    """A opção da lista tem a proporção numa linha ("16:9") e o apelido na outra ("Widescreen")."""
    return el.inner_text().strip().splitlines()[0].strip()


def _formato(pg, formato):
    """Imagem: lista suspensa (desde dez/2026). Vídeo: botões. Na lista, confere o que ficou marcado."""
    lista = _listas_do_menu(pg, de_formato=True)
    if not lista:
        _clicar(pg, "formato", exato=True)
        return
    if _primeira_linha(lista[0]) == formato:
        return
    lista[0].click()
    pg.wait_for_timeout(800)
    itens = pg.locator(".cdk-overlay-container [role=menuitemradio]")
    alvo = [itens.nth(i) for i in range(itens.count()) if _primeira_linha(itens.nth(i)) == formato]
    if not alvo:
        sys.exit(f"O Flow não oferece o formato {formato}. Nada foi gerado.")
    alvo[0].click()
    pg.wait_for_timeout(800)
    lista = _listas_do_menu(pg, de_formato=True)
    if not lista or _primeira_linha(lista[0]) != formato:
        sys.exit(f"Não consegui marcar o formato {formato}. Nada foi gerado.")


def _modelo(pg, nome):
    listas = _listas_do_menu(pg, de_formato=False)
    if not listas:
        sys.exit("Não achei a lista de modelos no menu do Flow: a tela mudou. Rode `mapear`. Nada foi gerado.")
    botao = listas[0]
    if nome in botao.inner_text():
        return
    botao.click()
    pg.wait_for_timeout(800)
    pg.locator(".cdk-overlay-container [role=menuitem], .cdk-overlay-container [role=option], .cdk-overlay-container button",
               has_text=nome).last.click()
    pg.wait_for_timeout(800)
    if not any(nome in b.inner_text() for b in _listas_do_menu(pg, de_formato=False)):
        sys.exit(f"O modelo {nome} não ficou marcado no Flow. Nada foi gerado.")


def _duracao_barra(pg, segundos):
    """Barra de duração: Home vai a 3 s e cada seta soma 1 s; confere o valor ao final."""
    barra = pg.locator(".cdk-overlay-container").get_by_role("slider").first
    passo = passo_da_barra(segundos, int(barra.get_attribute("max")))
    barra.focus()
    pg.keyboard.press("Home")
    for _ in range(passo):
        pg.keyboard.press("ArrowRight")
    pg.wait_for_timeout(400)
    if barra.input_value() != str(passo):  # o valor da barra é o passo (0 a 12); o rótulo mostra passo + 3
        sys.exit(f"A barra de duração ficou no passo {barra.input_value()}, o combinado era {segundos} s. Nada foi gerado.")


def _configurar(pg, tipo, opcoes, custo_esperado, segundos=None):
    """Marca cada opção e confere o custo que o próprio Flow mostra antes de fechar o menu."""
    _fechar_paineis(pg)
    direto = _modo_direto(pg, tipo)
    _clicar(pg, "config")
    pg.wait_for_timeout(800)
    for chave in opcoes_do_menu(opcoes, direto):
        if chave in ("omni", "nano"):
            _modelo(pg, SELETORES[chave])
        elif chave == "duracao_barra":
            _duracao_barra(pg, segundos)
        elif chave == "formato":
            _formato(pg, SELETORES["formato"])
        else:
            _clicar(pg, chave, exato=chave in ("x1", "resolucao"))
        pg.wait_for_timeout(400)
    pg.wait_for_timeout(600)
    mostrado = conferir_custo_menu(ler_custo_menu(pg.locator(".cdk-overlay-container").inner_text()), custo_esperado)
    _fechar_paineis(pg)
    return mostrado


def _apagar_comando(pg):
    botao = pg.get_by_role("button", name=SELETORES["apagar"])
    if botao.count() and botao.first.is_visible():
        botao.first.click()
        pg.wait_for_timeout(500)


def nome_no_flow(arquivo):
    """Nome da imagem no projeto do Flow: <nome>_<código do conteúdo>.<ext>. O mesmo arquivo tem sempre o mesmo nome:
    se já foi enviado, basta marcar com @. Se o arquivo mudar, o nome muda, e a imagem antiga não é usada por engano."""
    arquivo = Path(arquivo)
    base = unicodedata.normalize("NFKD", arquivo.stem).encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Za-z0-9-]+", "-", base).strip("-")[:30] or "imagem"
    return f"{base}_{hashlib.sha256(arquivo.read_bytes()).hexdigest()[:10]}{arquivo.suffix.lower()}"


def codigo_da_imagem(nome):
    """O código do conteúdo no fim do nome. É ele que identifica a imagem: a mesma foto salva com outro nome de arquivo
    já está no projeto do mesmo jeito."""
    return Path(nome).stem.rsplit("_", 1)[-1]


def _anexar(pg, arquivos):
    """Prende as imagens ao pedido, na ordem, marcando cada uma com @ na caixa do comando. Só sobe a que ainda não está
    no projeto. Devolve os nomes marcados."""
    _apagar_comando(pg)
    if not arquivos:
        return []
    _limpar_caixa(pg)
    marcadas, enviadas = [], 0
    for arquivo in arquivos:
        nome = nome_no_flow(arquivo)
        if codigo_da_imagem(nome) not in map(codigo_da_imagem, marcadas):
            enviadas += _por_no_pedido(pg, arquivo, nome)
            marcadas.append(nome)
    print(f"Imagens de referência: {len(marcadas)} marcadas com @ ({enviadas} enviadas agora, "
          f"{len(marcadas) - enviadas} já estavam no projeto)")
    return marcadas


def _por_no_pedido(pg, arquivo, nome):
    """Marca a imagem com @; se ela não estiver no projeto, envia antes. Devolve True se precisou enviar."""
    if _marcar(pg, nome):
        return False
    _enviar_arquivo(pg, arquivo, nome)
    if not _marcar(pg, nome, espera=60):
        sys.exit(f"A imagem {nome} foi enviada, mas o Flow não a ofereceu no @. Rode de novo. Nada foi gerado.")
    return True


def _marcar(pg, nome, espera=4):
    """Digita @ no fim da caixa, procura a imagem pelo código do nome e a escolhe: ela entra no texto e presa ao pedido.
    False se ela não está no projeto (em até `espera` segundos)."""
    codigo = codigo_da_imagem(nome)
    _fim_da_caixa(pg)
    mencoes = pg.locator(".ProseMirror .mention-chip")
    antes = mencoes.count()
    pg.keyboard.type("@")
    busca = pg.get_by_label(SELETORES["pesquisar"], exact=True)
    busca.wait_for(timeout=15000)
    busca.press_sequentially(codigo)
    opcao = pg.locator(".cdk-overlay-container [role=option]").filter(has_text=codigo)
    limite = time.time() + espera
    while not opcao.count() and time.time() < limite:
        pg.wait_for_timeout(250)
    if not opcao.count():
        pg.keyboard.press("Escape")  # fecha a busca e tira o @ da caixa
        pg.wait_for_timeout(800)
        return False
    limite = time.time() + 90  # recém-enviada, ela ainda processa (rodinha na miniatura) e o Flow ignora o clique
    while mencoes.count() <= antes:
        if time.time() > limite:
            sys.exit(f"O Flow não marcou a imagem {nome} na caixa do comando. Nada foi gerado.")
        if opcao.count() and not opcao.first.locator("[role=progressbar]").count():
            opcao.first.click()
        pg.wait_for_timeout(1000)
    return True


def _subir_imagem(pg, arquivo, limpar=True):
    """Uma imagem no pedido (para quem monta o comando por fora). Também só envia se ela não estiver no projeto."""
    if limpar:
        _apagar_comando(pg)
        _limpar_caixa(pg)
    return _por_no_pedido(pg, arquivo, nome_no_flow(arquivo))


def _enviar_arquivo(pg, arquivo, nome):
    """Envia o arquivo ao projeto com o nome fixo e espera ele aparecer na lista."""
    pasta_tmp = Path(tempfile.mkdtemp(prefix="flow_"))
    copia = pasta_tmp / nome
    shutil.copy(arquivo, copia)
    try:
        _fechar_paineis(pg)
        pg.get_by_role("button", name=SELETORES["elementos_add"]).first.click(force=True)
        pg.wait_for_timeout(1000)
        with pg.expect_file_chooser() as fc:
            pg.locator(".cdk-overlay-container").get_by_text(SELETORES["enviar_midia"]).first.click()
        fc.value.set_files(str(copia))
        pg.wait_for_timeout(2000)
        if pg.get_by_text("Direitos de uso desta imagem").count():
            sys.exit(f"Conta {ATUAL}: o Flow pede para a pessoa aceitar 'Direitos de uso desta imagem' (só na 1ª vez). "
                     "Peça para ela clicar em Concordo na janela e rode de novo. Nada foi gerado.")
        pg.locator(".cdk-overlay-container").get_by_text(nome, exact=True).first.wait_for(timeout=120000)
        pg.wait_for_timeout(1500)
        _fechar_paineis(pg)
    finally:
        shutil.rmtree(pasta_tmp, ignore_errors=True)


def _montar_pedido(pg, configurar, arquivos):
    """Configura e marca as imagens. O envio às vezes trava a lista do Flow: recarrega e tenta mais uma vez (nada foi
    gerado ainda, e a imagem que já subiu é só marcada). Devolve (custo mostrado, nomes marcados)."""
    from playwright.sync_api import TimeoutError as Travou
    for tentativa in (1, 2):
        try:
            return configurar(), _anexar(pg, arquivos)
        except Travou:
            if tentativa == 2:
                raise
            print("O Flow travou ao montar o pedido; recarregando a página (nada foi gerado).")
            _ir_ao_projeto(pg)


SELECIONAR_TUDO = "ControlOrMeta+A"  # Ctrl+A no Windows e no Linux, Cmd+A no Mac (Playwright 1.45 ou mais novo)


def tecla_fim_do_texto(sistema=None):
    """Leva o cursor ao fim do texto. No Mac o Playwright não tem Cmd+End: lá é Cmd+seta para baixo."""
    return "Meta+ArrowDown" if (sistema or sys.platform) == "darwin" else "Control+End"


def _limpar_caixa(pg):
    """A caixa do comando é um editor ProseMirror (não é a busca do topo)."""
    caixa = pg.locator(".ProseMirror[contenteditable=true]").last
    caixa.click()
    pg.keyboard.press(SELECIONAR_TUDO)
    pg.keyboard.press("Delete")
    return caixa


def _fim_da_caixa(pg):
    """Cursor no fim da caixa do comando, sem clicar (o clique pode cair em cima de uma imagem marcada)."""
    pg.locator(".ProseMirror[contenteditable=true]").last.focus()
    pg.keyboard.press(tecla_fim_do_texto())


JS_PEDIDO = """() => {
    const caixa = [...document.querySelectorAll('.ProseMirror[contenteditable=true]')].pop().cloneNode(true);
    const mencoes = [...caixa.querySelectorAll('.mention-chip')].map(m => { m.remove(); return m.textContent.trim(); });
    return {mencoes, texto: caixa.textContent || ''}; }"""


def conferir_pedido(na_caixa, nomes, pedido):
    """A caixa tem de ter as imagens do pedido, na ordem ("first attached photo" = a 1ª), e o texto depois delas."""
    junta = lambda s: "".join((s or "").split())  # a caixa muda espaços e quebras de linha
    if [codigo_da_imagem(m) for m in na_caixa["mencoes"]] != [codigo_da_imagem(n) for n in nomes]:
        sys.exit(f"As imagens marcadas na caixa ({na_caixa['mencoes']}) não são as do pedido ({list(nomes)}). "
                 "Nada foi gerado.")
    if not junta(na_caixa["texto"]).startswith(junta(pedido)[:40]):
        sys.exit("O texto não entrou na caixa do comando. Nada foi gerado.")


def _escrever_comando(pg, texto, mencoes=()):
    """Escreve o pedido depois das imagens marcadas com @ (`mencoes`). Sem elas, limpa a caixa antes."""
    _fim_da_caixa(pg) if mencoes else _limpar_caixa(pg)
    pg.keyboard.insert_text(texto)
    pg.wait_for_timeout(500)
    conferir_pedido(pg.evaluate(JS_PEDIDO), mencoes, texto)


JS_TILES = """t => [...document.querySelectorAll('flow-grid-tile-container')]
    .filter(c => !!c.querySelector(t === 'video' ? 'flow-video-tile' : 'flow-image-tile'))
    .map(c => {
      const m = c.querySelector('video, source, img');
      return {src: (m && (m.currentSrc || m.src)) || '', nome: c.getAttribute('aria-label') || ''};
    }).filter(x => x.src)"""
# Cada miniatura é um <flow-grid-tile-container aria-label="nome">, com <flow-video-tile> ou <flow-image-tile>.
# O vídeo só vira <video> com o mouse em cima; antes é um <img> com o mesmo link (flow.google.com/asb/...),
# que baixa o mp4 inteiro. Testado em 09/10.
_ULTIMA_MIDIA = {"nome": None}
ENVIADO = re.compile(r"\.(jpe?g|png|webp|mp4|mov)$", re.I)


def baixado_ok(tipo, corpo, content_type):
    """Recusa miniatura ou página no lugar da mídia. Imagem de fundo liso tem ~100 KB; a miniatura, ~40 KB."""
    minimo = 200_000 if tipo == "video" else 70_000
    return (content_type or "").startswith(tipo) and len(corpo) >= minimo


def contar(tiles):
    """Quantas mídias de cada nome já existem (o link muda ao recarregar a página; o nome não)."""
    return Counter(t["nome"] for t in tiles)


def midias_novas(antes, tiles):
    """Todas as mídias que apareceram depois de `antes` (sem contar arquivos enviados), na ordem da grade."""
    agora, vistos, novas = contar(tiles), set(), []
    for t in tiles:
        nome = t["nome"]
        if nome in vistos or ENVIADO.search(nome.strip()):
            continue
        vistos.add(nome)
        if agora[nome] > antes[nome]:
            novas.append(nome)
    return novas


def conferir_marcador(pendente, destino):
    """Marcador com várias candidatas (outra pessoa gerou no mesmo projeto ao mesmo tempo): não adivinha."""
    if pendente and not pendente.get("nome"):
        sys.exit("Esta mídia já foi gerada (crédito usado), mas apareceram outras ao mesmo tempo no projeto: "
                 f"{', '.join(pendente.get('candidatos', []))}. Veja no Flow qual é a deste pedido, escreva o nome no "
                 f"campo \"nome\" de {marcador(destino)} e rode de novo: o robô só baixa, sem gerar outra vez.")
    return pendente


def tempo_esgotado(tipo, destino):
    """Mensagem quando a mídia não aparece a tempo. No vídeo fica um marcador: rodar de novo só procura e baixa."""
    if tipo != "video":
        return ("A geração não apareceu na grade a tempo (falhou ou demorou). Imagem não gasta crédito: veja "
                "\"Quando falhar\" no SKILL.md e rode de novo.")
    return ("A geração não apareceu na grade a tempo: o Flow pode ter recusado sem avisar, ou só demorou. Veja \"Quando "
            "falhar\" no SKILL.md antes de qualquer coisa: rode `flow.py saldo` e olhe a grade do projeto no Flow. "
            "O vídeo apareceu: rode o mesmo comando, que só procura e baixa, sem gerar. Nada apareceu e o saldo não "
            f"baixou: o Flow recusou sem avisar; apague {marcador(destino)} e rode de novo para tentar mais uma vez.")


def retomar_depois_do_tempo(pendente, candidatas, destino):
    """Rodou de novo depois do tempo esgotado. `candidatas`: mídias novas na grade agora, contadas como antes de gerar.
    Uma: é ela, só baixa. Várias: não adivinha (conferir_marcador pede a escolha). Nenhuma: para, sem gerar."""
    if not candidatas:
        sys.exit("Ainda não há mídia nova na grade do Flow e nada foi gerado agora. Rode `flow.py saldo`: se o saldo "
                 "baixou, o vídeo ainda está saindo, espere uns minutos e rode o mesmo comando de novo (só procura e "
                 f"baixa). Se não baixou, o Flow recusou sem avisar: apague {marcador(destino)} e rode de novo para "
                 "tentar mais uma vez (veja \"Quando falhar\" no SKILL.md).")
    novo = {"nome": candidatas[0] if len(candidatas) == 1 else None, "candidatos": candidatas,
            "conta": pendente.get("conta", ATUAL)}
    marcador(destino).write_text(json.dumps(novo, ensure_ascii=False), encoding="utf-8")
    return novo


def escolher_nova(antes, tiles):
    """A mídia gerada agora: a primeira (a grade mostra as mais novas primeiro) de um nome que passou da
    contagem de antes, ignorando arquivo enviado (nome de arquivo, ex. T1_135123.jpg)."""
    agora = contar(tiles)
    for t in tiles:
        if agora[t["nome"]] > antes[t["nome"]] and not ENVIADO.search(t["nome"].strip()):
            return t
    return None


def link_original(link):
    """A miniatura da grade é um WebP pequeno (".../asb/ID=s512-rw"). Trocando o fim por "=s0" vem a imagem
    original (1K, JPEG). Desde dez/2026 a página da mídia não mostra mais a imagem inteira num <img>."""
    return re.sub(r"=[a-z0-9-]+$", "", link) + "=s0"


def _link_da_midia(pg, tipo, nome):
    """Link da mídia da miniatura. No vídeo, o <img> é só a capa: passa o mouse para o <video> aparecer."""
    tile = pg.locator(f'flow-grid-tile-container[aria-label="{nome}"]').first
    if tipo == "video":
        tile.scroll_into_view_if_needed()
        tile.hover()
        pg.wait_for_timeout(2500)
        sel = "video, source"
    else:
        sel = "img"
    return tile.evaluate(f"c => {{ const m = c.querySelector('{sel}'); return m ? (m.currentSrc || m.src) : ''; }}")


def marcador(saida):
    """Arquivo ao lado da saída que diz "já foi gerado (crédito usado), falta baixar"."""
    return Path(f"{saida}.gerado.json")


def ler_marcador(saida):
    m = marcador(saida)
    return json.loads(m.read_text(encoding="utf-8")) if m.exists() else None


def _mostrar_tipo(pg, tipo):
    """Filtra a grade (Imagens / Vídeos) para achar uma mídia mais antiga pelo nome."""
    _filtrar_grade(pg, "Vídeos" if tipo == "video" else "Imagens")
    pg.wait_for_timeout(2500)


# Quadro de falha na grade (ex.: "Falha / Esta geração talvez viole nossas políticas... Não houve cobrança").
JS_FALHAS = r"""() => [...document.querySelectorAll('flow-grid-tile-container, [role=listitem], div')]
    .filter(e => /N[ãa]o houve cobran[çc]a/i.test(e.innerText || '') && !e.querySelector('img, video')
                 && e.children.length < 12 && (e.innerText || '').length < 400)
    .map(e => (e.innerText || '').trim().replace(/\s+/g, ' '))"""


def falha_nova(antes, agora):
    """Texto da falha que apareceu depois de clicar em gerar (None se não houve). Compara quantas vezes
    cada texto aparece, porque falhas antigas no mesmo projeto continuam na grade."""
    novas = Counter(agora) - Counter(antes)
    texto = next(iter(novas), None)
    if texto:  # tira os nomes dos ícones que vêm junto no texto do quadro
        texto = re.sub(r"\b(warning|error|refresh|undo|delete_forever|delete)\b", "", texto)
        texto = re.sub(r"\s+", " ", texto).strip().rstrip(".")
    return texto


ATIVIDADE_INCOMUM = re.compile(r"atividade incomum|unusual activity", re.I)


def mensagem_de_falha(falha):
    """Recusa por conteúdo: mudar o pedido resolve. Aviso de atividade incomum: é o Google desconfiando de
    automação; não insista nem tente contornar (risco de bloqueio da conta)."""
    if ATIVIDADE_INCOMUM.search(falha):
        return (f"O Flow avisou: \"{falha}\" (nada foi cobrado). É o Google desconfiando de automação. Pare de usar "
                "o robô nesta conta por algumas horas, não tente de novo em seguida e não tente contornar o aviso: "
                "insistir aumenta o risco de bloqueio da conta. Se precisar agora, gere à mão no Flow.")
    return (f"O Flow recusou esta geração: \"{falha}\" (nada foi cobrado). Mude o pedido "
            "(texto ou imagens de referência) e rode de novo")


def _falhas(pg):
    try:
        return pg.evaluate(JS_FALHAS)
    except Exception:
        return []


JS_DIFERENCA = r"""async ([a, b]) => {
    const px = async (src) => { const i = new Image(); i.src = src; await i.decode();
        const c = document.createElement('canvas'); c.width = 24; c.height = 24;
        const x = c.getContext('2d'); x.drawImage(i, 0, 0, 24, 24); return x.getImageData(0, 0, 24, 24).data; };
    const [p, q] = [await px(a), await px(b)]; let soma = 0;
    for (let k = 0; k < p.length; k += 4) soma += Math.abs(p[k]-q[k]) + Math.abs(p[k+1]-q[k+1]) + Math.abs(p[k+2]-q[k+2]);
    return soma / (p.length / 4 * 3); }"""
DIFERENCA_MINIMA = 2  # média 0–255 numa miniatura 24x24: abaixo disso é a mesma imagem (só recomprimida); uma edição pequena já dá uns 3,8


def _data_url(corpo, tipo="image/jpeg"):
    import base64
    return f"data:{tipo};base64,{base64.b64encode(corpo).decode()}"


def eh_copia_de_referencia(diferencas):
    """Logo depois de gerar, o Flow às vezes ainda entrega a imagem de referência no lugar da nova
    (visto em 18/11/2026). Se o baixado é praticamente igual a uma referência, não é a imagem gerada."""
    return any(d is not None and d < DIFERENCA_MINIMA for d in diferencas)


def _diferencas(pg, corpo, referencias):
    out = []
    for r in referencias or ():
        try:
            tipo = "image/png" if str(r).lower().endswith(".png") else "image/jpeg"
            out.append(pg.evaluate(JS_DIFERENCA, [_data_url(corpo), _data_url(Path(r).read_bytes(), tipo)]))
        except Exception:
            out.append(None)
    return out


def _enviar_e_baixar(pg, prompt, tipo, destino, conferir_antes=None, referencias=(), mencoes=()):
    """tipo: 'image' ou 'video'. Gera, espera aparecer a mídia gerada na grade e baixa o tamanho original.
    Logo que a mídia aparece, grava o marcador: se o download falhar, rodar de novo só baixa, sem gerar
    (e sem gastar) outra vez. `conferir_antes` roda depois de escrever o pedido e antes de clicar em gerar."""
    pendente = ler_marcador(destino)
    if pendente and pendente.get("esgotado"):  # da vez anterior o vídeo não apareceu a tempo: só procura, nunca gera
        pg.reload()
        pg.wait_for_timeout(8000)
        pendente = retomar_depois_do_tempo(
            pendente, midias_novas(Counter(pendente.get("antes") or {}), pg.evaluate(JS_TILES, tipo)), destino)
    pendente = conferir_marcador(pendente, destino)
    if pendente:
        print(f"Já gerado antes ({pendente['nome']}): só baixando, sem gerar de novo.")
        _mostrar_tipo(pg, tipo)
        antes, nova = Counter(), {"nome": pendente["nome"], "src": ""}
        falhas_antes = None
    else:
        antes = contar(pg.evaluate(JS_TILES, tipo))
        falhas_antes = _falhas(pg)
        _desligar_agente(pg)  # o Agente sempre desligado: com ele ligado o pedido vira conversa e não gera
        _escrever_comando(pg, prompt, mencoes)
        if conferir_antes:
            conferir_antes()
        _conferir_geracao_direta(pg)
        _clicar(pg, "gerar")
        nova = None
    voltas, limite = 0, time.time() + ESPERA_GERACAO_MS / 1000
    while not nova:
        if time.time() > limite:
            if tipo == "video":  # o crédito pode ter sido usado: rodar de novo tem que só procurar e baixar
                marcador(destino).parent.mkdir(parents=True, exist_ok=True)
                marcador(destino).write_text(json.dumps({"nome": None, "esgotado": True, "antes": dict(antes),
                                                         "conta": ATUAL}, ensure_ascii=False), encoding="utf-8")
            sys.exit(tempo_esgotado(tipo, destino))
        pg.wait_for_timeout(5000)
        voltas += 1
        if falhas_antes is not None:
            falha = falha_nova(falhas_antes, _falhas(pg))
            if falha:
                sys.exit(mensagem_de_falha(falha))
        if voltas % 12 == 0:  # a grade nem sempre mostra o vídeo novo sem recarregar
            pg.reload()
            pg.wait_for_timeout(8000)
        nova = escolher_nova(antes, pg.evaluate(JS_TILES, tipo))
    if not pendente:
        pg.wait_for_timeout(5000)  # dá tempo de aparecer outra mídia nova (outra pessoa gerando no mesmo projeto)
        candidatas = midias_novas(antes, pg.evaluate(JS_TILES, tipo))
        if len(candidatas) > 1:
            marcador(destino).parent.mkdir(parents=True, exist_ok=True)
            marcador(destino).write_text(json.dumps({"nome": None, "candidatos": candidatas, "conta": ATUAL},
                                                    ensure_ascii=False), encoding="utf-8")
            conferir_marcador(ler_marcador(destino), destino)
        marcador(destino).parent.mkdir(parents=True, exist_ok=True)
        marcador(destino).write_text(json.dumps({"nome": nova["nome"], "conta": ATUAL}, ensure_ascii=False), encoding="utf-8")
    corpo = b""
    for tentativa in range(24):  # a mídia pode ainda estar processando (até ~3 min)
        pg.wait_for_timeout(5000)
        if tentativa and tentativa % 6 == 0:
            pg.reload()
            pg.wait_for_timeout(8000)
        if not pendente:
            nova = escolher_nova(antes, pg.evaluate(JS_TILES, tipo)) or nova
        link = _link_da_midia(pg, tipo, nova["nome"]) or nova["src"]
        if tipo == "image":
            link = link_original(link)
        resposta = pg.request.get(link)
        corpo = resposta.body() if resposta.ok else b""
        if baixado_ok(tipo, corpo, resposta.headers.get("content-type")):
            if tipo == "image" and eh_copia_de_referencia(_diferencas(pg, corpo, referencias)):
                corpo = b""
                continue  # ainda veio a referência: espera a imagem nova carregar
            break
    else:
        sys.exit(f"A mídia ({nova['nome']}) foi gerada mas não baixou inteira. Rode o mesmo comando de novo: "
                 "o robô só baixa, sem gerar nem gastar outra vez.")
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(corpo)
    marcador(destino).unlink(missing_ok=True)
    _ULTIMA_MIDIA["nome"] = nova["nome"]
    print(f"Baixada: {nova['nome'] or 'sem nome'}")
    return destino


# ---------- registro de gastos (cada geração, com conta, créditos e saldo que sobrou) ----------

def _arq_gastos():
    return CONFIG / "gastos.jsonl"


def registrar_gasto(tipo, conta_n, creditos, arquivo, saldo_depois=None):
    """Anota uma geração: imagem (0), vídeo ou 1080p. Fica no computador da pessoa (CONFIG/gastos.jsonl)."""
    linha = {"quando": time.strftime("%Y-%m-%d %H:%M"), "ts": time.time(), "tipo": tipo, "conta": conta_n,
             "creditos": int(creditos or 0), "arquivo": str(arquivo)}
    if saldo_depois is not None:
        linha["saldo_depois"] = int(saldo_depois)
    _arq_gastos().parent.mkdir(parents=True, exist_ok=True)
    with _arq_gastos().open("a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def resumo_gastos(dias=None):
    """Total gasto, por tipo (quantidade, créditos), por conta e o último saldo conhecido de cada conta."""
    r = {"total": 0, "por_tipo": {}, "por_conta": {}, "ultimo_saldo": {}, "itens": []}
    if not _arq_gastos().exists():
        return r
    limite = time.time() - dias * 86400 if dias else 0
    for linha in _arq_gastos().read_text(encoding="utf-8").splitlines():
        try:
            g = json.loads(linha)
        except ValueError:
            continue
        if g.get("ts", 0) < limite:
            continue
        r["itens"].append(g)
        r["total"] += g["creditos"]
        qtd, cred = r["por_tipo"].get(g["tipo"], (0, 0))
        r["por_tipo"][g["tipo"]] = (qtd + 1, cred + g["creditos"])
        r["por_conta"][g["conta"]] = r["por_conta"].get(g["conta"], 0) + g["creditos"]
        if "saldo_depois" in g:
            r["ultimo_saldo"][g["conta"]] = g["saldo_depois"]
    return r


def mostrar_gastos(dias=None):
    r = resumo_gastos(dias)
    periodo = f"nos últimos {dias} dias" if dias else "desde o começo"
    if not r["itens"]:
        print(f"Nenhuma geração registrada {periodo}.")
        return
    print(f"Gastos {periodo}: {r['total']} créditos")
    nomes = {"imagem": "imagens", "video": "vídeos", "1080p": "downloads em 1080p"}
    for tipo, (qtd, cred) in r["por_tipo"].items():
        print(f"  {qtd} {nomes.get(tipo, tipo)}: {cred} créditos")
    for c, cred in sorted(r["por_conta"].items()):
        saldo = r["ultimo_saldo"].get(c)
        print(f"  conta {c}: gastou {cred}" + (f", sobrou {saldo} na última geração" if saldo is not None else ""))
    print("Saldo de agora: python flow.py saldo")


# ---------- preferências da pessoa (perguntas iniciais) ----------

OPCOES_PREF = {
    # Só o que a ferramenta usa. Estilo, idioma, música e legendas ficam no prompt da pessoa.
    "formato": ("9:16", "16:9", "1:1", "4:3", "3:4", "depende"),
    "download": ("720p", "1080p", "depende"),  # 1080p = versão ampliada do Flow (só planos pagos)
    "plano": ("pago", "gratuito"),  # plano do Google AI: o Estender (vídeo contínuo) só existe no pago
}

# Baixar a versão ampliada em 1080p (menu "Baixar mídia" > "1080p Aprimorada"), só nos planos pagos. Custo em
# 17/12/2026 (ajuda do Google): 0 até 10 s e 1 crédito por segundo acima disso. O 4K fica de fora (50 créditos, Ultra).
ESPERA_1080P_S = 12 * 60  # o Flow processa a ampliação (~1,5 min num vídeo de 15 s, testado em 16/11/2026)


def custo_1080p(segundos):
    return max(0, segundos - DURACAO_GRATIS)


def ler_custo_1080p(texto):
    """Preço no item do menu. Sem falar em crédito, não tem custo; se falar e não der para ler, None (não chuta)."""
    if "crédito" not in (texto or ""):
        return 0
    m = re.search(r"(\d+)\s*crédito", texto)
    return int(m.group(1)) if m else None


def conferir_custo_1080p(mostrado, teto):
    if mostrado is None or mostrado > teto:
        sys.exit(f"O Flow mostra {mostrado} créditos para o 1080p e o combinado foi {teto}. Nada foi gasto no 1080p: "
                 "se a pessoa aprovar, rode `ampliar` com --max N.")
    return mostrado


def saida_1080p(saida):
    s = Path(saida)
    return s.with_name(f"{s.stem}_1080p{s.suffix}")


def achar_1080p_baixado(pasta, desde):
    """O arquivo *_1080p.mp4 que chegou na pasta depois de `desde` (ignora o que ainda está baixando)."""
    novos = [f for f in Path(pasta).glob("*_1080p.mp4") if f.stat().st_mtime >= desde]
    return max(novos, key=lambda f: f.stat().st_mtime) if novos else None


def _arq_pref():
    return CONFIG / "preferencias.json"


def ler_preferencias():
    arq = _arq_pref()
    if not arq.exists():
        return {}
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except ValueError:
        sys.exit(f"{arq} está corrompido: apague e responda as perguntas iniciais de novo.")


def salvar_preferencias(novas):
    for campo, valor in novas.items():
        if campo not in OPCOES_PREF:
            sys.exit(f"Preferência desconhecida: {campo}. Use {', '.join(OPCOES_PREF)}.")
        validos = OPCOES_PREF[campo]
        if validos and valor not in validos:
            sys.exit(f"{campo}={valor} não vale. Opções: {', '.join(validos)}.")
    prefs = {**ler_preferencias(), **novas}
    _arq_pref().parent.mkdir(parents=True, exist_ok=True)
    _arq_pref().write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
    return prefs


def formato_padrao(pedido):
    """O formato pedido; sem pedido, o das preferências; se lá estiver "depende" ou vazio, 9:16."""
    if pedido:
        return pedido
    f = ler_preferencias().get("formato")
    return f if f and f != "depende" else "9:16"


# ---------- comandos ----------

def usar(n):
    global ATUAL
    ATUAL = n


def usar_primeira_conta():
    """A primeira conta liberada (FLOW_CONTAS / ordem), para os comandos que não dependem de saldo."""
    usar((contas_com_login() or [1])[0])


def login(n=1):
    usar(n)
    _abrir_chrome()
    print("Entre na sua conta Google na janela do Chrome que abriu. Deixe a janela aberta.")


def mapear(saida=None):
    """Lista os botões da tela. Não depende de nenhum filtro ou menu: serve justamente para quando o Flow mudou."""
    from playwright.sync_api import sync_playwright
    usar_primeira_conta()
    with sync_playwright() as p:
        ctx, pg = _abrir(p)
        _ir_ao_projeto(pg, preparar=False)
        nomes = pg.evaluate("""() => [...document.querySelectorAll('button,[role=button],[role=menuitem],[role=tab],[role=option]')]
            .map(e => (e.getAttribute('aria-label') || e.innerText || '').trim().replace(/\\s+/g,' '))
            .filter(Boolean)""")
        nomes = sorted(set(nomes))
        texto = "\n".join(nomes)
        print(texto)
        if saida:
            Path(saida).write_text(texto, encoding="utf-8")
        ctx.close()


def _saldo_da_conta(p, n):
    usar(n)
    ctx, pg = _abrir(p)
    _ir_ao_projeto(pg)
    valor = _saldo(pg)
    ctx.close()
    return valor


def saldo():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        for n in contas_com_login():
            print(f"Conta {n}: {_saldo_da_conta(p, n)} créditos")


def _ler_prompt(prompt, arquivo):
    if arquivo:
        return Path(arquivo).read_text(encoding="utf-8").strip()
    if prompt:
        return prompt.strip()
    sys.exit("Faltou o pedido: use --prompt ou --prompt-arquivo.")


def gerar_imagem(prompt, saida, referencias=(), formato="9:16"):
    """Imagem no Nano Banana (sem crédito). `referencias`: imagens que entram junto no comando (mesma pessoa, estilo...)."""
    _nao_sobrescrever(saida)
    conferir_formato("image", formato)
    contas = contas_com_login()
    if contas:  # imagem não gasta crédito: usa a primeira conta liberada (FLOW_CONTAS / ordem)
        usar(contas[0])
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx, pg = _abrir(p)
        _ir_ao_projeto(pg)
        SELETORES["formato"] = formato
        _, mencoes = _montar_pedido(
            pg, lambda: _configurar(pg, "image", ["aba_imagem", "formato", "nano", "x1"], 0), referencias)
        destino = _enviar_e_baixar(pg, prompt, "image", saida, referencias=referencias, mencoes=mencoes)
        registrar_gasto("imagem", ATUAL, 0, destino)
        ctx.close()
    return destino


def gerar_video(prompt, imagens, saida, segundos, confirmo, maximo=None, modo="elementos", formato="9:16",
                baixar=None):
    """Vídeo no Omni, modo Elementos (as imagens entram como referência; sem imagem, só o texto). Gasta crédito: exige `confirmo`.
    Escolhe a primeira conta que paga e confere o custo que o Flow mostra antes de gerar."""
    if not confirmo:
        sys.exit("Gasto não confirmado. Rode de novo com --confirmo depois de a pessoa aprovar o custo.")
    if modo == "frames":
        sys.exit("O modo Frames não está no script: gere pelo Chrome (referencias/flow-navegador.md).")
    _nao_sobrescrever(saida)
    conferir_formato("video", formato)
    custo = custo_video(segundos)
    extra = custo_1080p(segundos) if baixar == "1080p" else 0
    if baixar == "1080p":
        _nao_sobrescrever(saida_1080p(saida))
    para_saldo = custo + extra
    if maximo is not None and para_saldo > maximo:
        sys.exit(f"O clipe custa {para_saldo} ({custo} + {extra} do 1080p), acima do limite combinado ({maximo}). "
                 "Nada foi gasto.")
    pendente = ler_marcador(saida)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        if pendente:  # já gerado antes: só baixa, na mesma conta, sem conferir saldo nem gastar
            usar(pendente.get("conta", 1))
            ctx, pg = _abrir(p)
            _ir_ao_projeto(pg)
            destino = _enviar_e_baixar(pg, prompt, "video", saida)
            _guardar_link(pg, destino, segundos)
            if baixar == "1080p":
                if "/edit/" not in pg.url:
                    _ir_a_midia(pg, nome=_ULTIMA_MIDIA["nome"])
                _baixar_1080p(pg, saida_1080p(saida), extra)
            ctx.close()
            return destino
        saldos = {}
        for n in contas_com_login():
            saldos[n] = _saldo_da_conta(p, n)
            if escolher_conta(saldos, para_saldo):
                break
        n = escolher_conta(saldos, para_saldo)
        if n is None:
            sys.exit(f"Nenhuma conta paga {para_saldo} créditos ({saldos}). Nada foi gasto: espere renovar ou use menos segundos.")
        usar(n)
        ctx, pg = _abrir(p)
        _ir_ao_projeto(pg)
        saldo_atual = _saldo(pg)
        conferir_gasto(saldo_atual, para_saldo)
        mostrado, mencoes = _montar_pedido(
            pg, lambda: _configurar(pg, "video", opcoes_video(segundos, modo, formato), custo, segundos), imagens)
        print(f"Conta {n}, {mostrado} créditos no {SELETORES['omni']} (720p), sobram {saldo_atual - mostrado}")
        destino = _enviar_e_baixar(pg, prompt, "video", saida, mencoes=mencoes,
                                   conferir_antes=lambda: _reconferir_custo(pg, custo))
        registrar_gasto("video", n, mostrado, destino, saldo_depois=saldo_atual - mostrado)
        _guardar_link(pg, destino, segundos)
        if baixar == "1080p":
            if "/edit/" not in pg.url:
                _ir_a_midia(pg, nome=_ULTIMA_MIDIA["nome"])
            _baixar_1080p(pg, saida_1080p(saida), extra)
        ctx.close()
    return destino


def _reconferir_custo(pg, esperado):
    """Lê de novo o "A geração vai usar N créditos" logo antes de gerar (depois de subir as imagens e escrever
    o pedido), para nada ter mudado o custo no caminho."""
    _fechar_paineis(pg)
    _clicar(pg, "config")
    pg.wait_for_timeout(800)
    try:
        conferir_custo_menu(ler_custo_menu(pg.locator(".cdk-overlay-container").inner_text()), esperado)
    finally:
        _fechar_paineis(pg)


def _nao_sobrescrever(saida):
    if Path(saida).exists():
        sys.exit(f"{saida} já existe. Apague ou escolha outro nome; nada foi gerado.")


# ---------- Estender: o próprio Flow continua o vídeo, sem corte (só planos pagos) ----------
# Testado em 17/12/2026: a página do vídeo tem "Adicionar clipe" > "Estender"; cada vez soma de 3 a 10 s, com o mesmo
# preço de um clipe novo. O resultado é o vídeo inteiro (o que já existia + a continuação), na mesma página.

ESTENDER_MAX = 10
SEM_ESTENDER = ("Esta conta não mostra a opção Estender (só existe nos planos pagos do Google AI). Nada foi gasto. No "
                'projeto.json troque para "continuidade": "quadro" e gere o storyboard de novo: o próximo vídeo começa do '
                "quadro final deste.")
JA_ESTENDIDO = ('Este vídeo já foi estendido no Flow: o menu mostra "Refazer extensão" no lugar de "Estender". O robô não '
                'clica nesse botão, porque ele gera e cobra na hora, sem confirmar. Nada foi gasto. Para outra '
                'continuação, veja "Refazer a continuação" em receitas/video.md.')


def aviso_do_menu_estender(texto_do_menu, tem_estender):
    """O que o menu "Adicionar clipe" diz sobre o Estender. None: pode seguir. "Refazer extensão" no menu quer dizer que
    este vídeo já foi estendido, não que a conta é gratuita."""
    if "Refazer extensão" in (texto_do_menu or ""):
        return JA_ESTENDIDO
    if not tem_estender or any(x in (texto_do_menu or "") for x in PROIBIDOS):
        return SEM_ESTENDER
    return None


def ficha(video):
    """Arquivo ao lado do vídeo com a conta e o link da página dele no Flow: é o que permite estender depois."""
    return Path(f"{video}.flow.json")


def salvar_ficha(video, link, segundos):
    ficha(video).write_text(json.dumps({"conta": ATUAL, "link": link.split("?")[0], "segundos": segundos},
                                       ensure_ascii=False), encoding="utf-8")


def ler_ficha(video):
    f = ficha(video)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _guardar_link(pg, destino, segundos):
    """Depois de baixar o vídeo. Se falhar, o vídeo continua valendo: só falta o link para estender."""
    try:
        _ir_a_midia(pg, nome=_ULTIMA_MIDIA["nome"])
        salvar_ficha(destino, pg.url, segundos)
    except Exception:
        ficha(destino).unlink(missing_ok=True)
        print("Aviso: não guardei o link do vídeo no Flow. Para estender, passe --link com o endereço da página dele.")


def ler_duracao(texto):
    """Segundos do vídeo aberto na página (minutos:segundos:quadros, ex. "Duração total: 00:20:00")."""
    m = re.search(r"Duração total:\s*(\d+):(\d\d):(\d\d)", texto or "")
    return int(m.group(1)) * 60 + int(m.group(2)) + int(m.group(3)) / 24 if m else None


def conferir_duracao_no_flow(no_flow, no_arquivo):
    """O vídeo da página tem que ter a duração do arquivo. Maior: já foi estendido, e estender de novo somaria outra parte."""
    if no_flow is None:
        sys.exit("Não consegui ler a duração do vídeo na página do Flow. Nada foi gasto.")
    if no_flow > no_arquivo + 0.6:
        sys.exit(f"No Flow este vídeo já está com {no_flow:.0f} s e o arquivo tem {no_arquivo:.0f} s: ele já foi estendido. "
                 "Nada foi gasto. Para refazer a continuação com outro texto, gere este vídeo de novo e estenda o novo.")
    if no_flow < no_arquivo - 0.6:
        sys.exit(f"O vídeo da página do Flow tem {no_flow:.0f} s e o arquivo tem {no_arquivo:.0f} s: não é o mesmo. Nada foi gasto.")


def _miniatura(ffmpeg, video, segundo):
    return subprocess.run([ffmpeg, "-v", "error", "-ss", f"{segundo:.2f}", "-i", str(video), "-frames:v", "1", "-vf",
                           "scale=90:160", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout


def mesmo_video(ffmpeg, a, b, duracao):
    """Compara três momentos. Os nomes no Flow se repetem: sem isso o robô poderia estender (e cobrar) o vídeo errado."""
    for parte in (0.1, 0.5, 0.9):
        x, y = (_miniatura(ffmpeg, v, duracao * parte) for v in (a, b))
        if not x or len(x) != len(y) or sum(abs(i - j) for i, j in zip(x, y)) / len(x) >= 3:
            return False  # o mesmo vídeo dá ~0; dois vídeos da mesma pessoa no mesmo lugar deram 57
    return True


JS_VIDEO = "() => { const v = document.querySelector('video'); return v ? (v.currentSrc || v.src) : ''; }"


def _baixar_da_pagina(pg):
    link = pg.evaluate(JS_VIDEO)
    r = pg.request.get(link) if link else None
    return r.body() if r and r.ok and baixado_ok("video", r.body(), r.headers.get("content-type")) else b""


def _conferir_video_da_pagina(pg, video, duracao):
    for _ in range(10):
        corpo = _baixar_da_pagina(pg)
        no_flow = ler_duracao(pg.inner_text("body"))
        if corpo and no_flow:
            break
        pg.wait_for_timeout(3000)
    conferir_duracao_no_flow(no_flow, duracao)
    if not corpo:
        sys.exit("Não consegui abrir o vídeo na página do Flow para conferir. Nada foi gasto.")
    with tempfile.TemporaryDirectory() as tmp:
        copia = Path(tmp) / "flow.mp4"
        copia.write_bytes(corpo)
        if not mesmo_video(achar_ffmpeg(), video, copia, duracao):
            sys.exit(f"O vídeo da página do Flow não é o {Path(video).name}. Nada foi gasto: passe --link com o endereço certo.")


def _montar_extensao(pg, prompt, segundos, custo):
    """Abre o Estender, marca a duração, confere o preço que o Flow mostra e escreve o pedido. Não gera."""
    mais = pg.get_by_role("button", name=SELETORES["adicionar_clipe"])
    if not mais.count():
        sys.exit(SEM_ESTENDER)
    mais.first.click()
    pg.wait_for_timeout(1500)
    menu = pg.locator(".cdk-overlay-container")
    opcao = menu.get_by_text(SELETORES["estender"], exact=True)
    aviso = aviso_do_menu_estender(menu.inner_text(), bool(opcao.count()))
    if aviso:
        pg.keyboard.press("Escape")
        sys.exit(aviso)
    opcao.first.click()
    pg.wait_for_timeout(2500)
    config = pg.get_by_role("button", name=SELETORES["config"]).first
    if not config.count():
        sys.exit(SEM_ESTENDER)
    config.click()
    pg.wait_for_timeout(1200)
    menu.get_by_role("slider").first.focus()
    pg.keyboard.press("Home")  # começa em 3 s e cada seta soma 1 s
    for _ in range(segundos - DURACAO_MIN):
        pg.keyboard.press("ArrowRight")
    pg.wait_for_timeout(900)
    conferir_custo_menu(ler_custo_menu(menu.inner_text()), custo)
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(800)
    caixa = pg.get_by_role("textbox").last
    caixa.click()
    pg.keyboard.press(SELECIONAR_TUDO)
    pg.keyboard.insert_text(prompt)
    pg.wait_for_timeout(1200)
    junta = lambda s: "".join((s or "").split())
    if junta(caixa.inner_text()) != junta(prompt):
        sys.exit("O texto não entrou inteiro na caixa do Estender. Nada foi gerado.")
    if not re.search(rf"(?<!\d){segundos}\s?s\b", config.inner_text()):
        sys.exit(f"O Estender não ficou em {segundos} s. Nada foi gerado.")


def _avisos_de_falha(pg):
    return re.findall(r"[^\n]*n[ãa]o houve cobran[çc]a[^\n]*", pg.inner_text("body"), re.I)


def _esperar_extensao(pg, total, falhas_antes, so_baixar):
    """Espera o vídeo da página chegar a `total` segundos. False: não há extensão em andamento (só ao retomar)."""
    inicio, paradas = time.time(), 0
    while time.time() - inicio < ESPERA_GERACAO_MS / 1000:
        pg.wait_for_timeout(5000)
        texto = pg.inner_text("body")
        duracao = ler_duracao(texto)
        if duracao and duracao >= total - 0.6:
            return True
        falha = falha_nova(falhas_antes, _avisos_de_falha(pg))
        if falha:
            sys.exit(mensagem_de_falha(falha))
        if ATIVIDADE_INCOMUM.search(texto):
            sys.exit(mensagem_de_falha("atividade incomum"))
        paradas = 0 if "Estendendo" in texto else paradas + 1
        if so_baixar and paradas >= 8:
            return False
    sys.exit("A continuação não ficou pronta a tempo. Rode o mesmo comando de novo: o robô só confere e baixa, sem gerar outra vez.")


def estender(video, prompt, saida, segundos, confirmo, maximo=None, link=None, ensaio=False):
    """Continua `video` no próprio Flow, sem corte: mesma pessoa, voz e lugar. `saida` é o vídeo inteiro (o anterior +
    a continuação). Gasta crédito: exige `confirmo`. `ensaio`: prepara e confere tudo e para antes de gerar."""
    if not (confirmo or ensaio):
        sys.exit("Gasto não confirmado. Rode de novo com --confirmo depois de a pessoa aprovar o custo.")
    _nao_sobrescrever(saida)
    if not DURACAO_MIN <= segundos <= ESTENDER_MAX:
        sys.exit(f"O Estender soma de {DURACAO_MIN} a {ESTENDER_MAX} s por vez e o pedido foi de {segundos} s. Nada foi gasto.")
    custo = custo_video(segundos)
    if maximo is not None and custo > maximo:
        sys.exit(f"A continuação custa {custo}, acima do limite combinado ({maximo}). Nada foi gasto.")
    video, saida = Path(video), Path(saida)
    if not video.exists():
        sys.exit(f"Não achei {video}.")
    pendente = ler_marcador(saida)
    retomando = bool(pendente)
    dados = pendente or ler_ficha(video)
    link = link or dados.get("link")
    if not str(link or "").startswith("https://flow.google.com/"):
        sys.exit(f"Não sei onde {video.name} está no Flow (falta {ficha(video).name}). Abra o vídeo no Flow, copie o "
                 "endereço da página e passe em --link. Nada foi gasto.")
    contas = contas_com_login()
    n = dados.get("conta") or (contas or [1])[0]
    if n not in contas:
        sys.exit(f"{video.name} foi feito na conta {n}, que não está liberada ou sem login agora. O Estender só funciona "
                 "na mesma conta. Nada foi gasto.")
    ffmpeg = achar_ffmpeg()
    duracao = _info_do_video(ffmpeg, video)[0]
    total = duracao + segundos
    usar(n)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx, pg = _abrir(p)
        if retomando:
            print("Continuação já pedida antes: só conferindo e baixando, sem gerar de novo.")
            _ir_a_midia(pg, url=link)
            falhas = _avisos_de_falha(pg)
        else:
            _ir_ao_projeto(pg)
            saldo_atual = _saldo(pg)
            conferir_gasto(saldo_atual, custo)
            _ir_a_midia(pg, url=link)
            _conferir_video_da_pagina(pg, video, duracao)
            _montar_extensao(pg, prompt, segundos, custo)
            if ensaio:
                print(f"Ensaio: conta {n}, {custo} créditos por {segundos} s, vídeo e texto conferidos. Nada foi gerado.")
                ctx.close()
                return None
            print(f"Conta {n}, {custo} créditos no Estender, sobram {saldo_atual - custo}")
            falhas = _avisos_de_falha(pg)
            saida.parent.mkdir(parents=True, exist_ok=True)
            pendente = {"nome": video.name, "conta": n, "link": link, "saldo_depois": saldo_atual - custo}
            marcador(saida).write_text(json.dumps(pendente, ensure_ascii=False), encoding="utf-8")
            _clicar(pg, "gerar")
        try:
            pronto = _esperar_extensao(pg, total, falhas, so_baixar=retomando)
        except SystemExit as e:
            if "nada foi cobrado" in str(e):
                marcador(saida).unlink(missing_ok=True)
            raise
        if not pronto:
            marcador(saida).unlink(missing_ok=True)
            sys.exit("O Flow não tem nenhuma continuação deste vídeo em andamento: a anterior não foi gerada. Confira o saldo e rode de novo.")
        if not pendente.get("anotado"):
            registrar_gasto("video", n, custo, saida, saldo_depois=pendente.get("saldo_depois"))
            pendente["anotado"] = True
            marcador(saida).write_text(json.dumps(pendente, ensure_ascii=False), encoding="utf-8")
        parcial = saida.with_name(f"{saida.stem}.parcial.mp4")
        for tentativa in range(12):
            pg.wait_for_timeout(5000)
            corpo = _baixar_da_pagina(pg)
            if corpo:
                parcial.write_bytes(corpo)
                if _info_do_video(ffmpeg, parcial)[0] >= total - 0.6:  # o link antigo ainda traz o vídeo curto
                    break
            if tentativa % 4 == 3:
                _ir_a_midia(pg, url=link)
        else:
            parcial.unlink(missing_ok=True)
            sys.exit("A continuação foi gerada mas não baixou. Rode o mesmo comando de novo: o robô só baixa, sem gerar nem gastar outra vez.")
        parcial.replace(saida)
        salvar_ficha(saida, link, round(total))
        marcador(saida).unlink(missing_ok=True)
        ctx.close()
    print(f"Vídeo inteiro ({total:.0f} s, sem corte): {saida}")
    return saida


# ---------- 1080p: menu "Baixar mídia" > "1080p Aprimorada" (só planos pagos) ----------

def _ir_a_midia(pg, url=None, nome=None):
    """Abre a página do vídeo (…/edit/<id>): pelo link, ou clicando na miniatura pelo nome."""
    if url:
        pg.goto(url.split("?")[0] + "?hl=pt-BR")
        pg.wait_for_load_state("load")
    else:
        pg.locator(f'flow-grid-tile-container[aria-label="{nome}"]').first.click()
    pg.wait_for_url(re.compile(r".*/edit/.*"), timeout=60000)
    pg.wait_for_timeout(4000)


def _baixar_1080p(pg, destino, teto):
    """Confere o preço no menu, pede o 1080p e espera o arquivo: pelo evento de download do navegador ou,
    se o Chrome salvar direto, pela pasta Downloads. Conta sem plano pago: avisa e devolve None."""
    baixados = []
    pg.on("download", lambda d: baixados.append(d))
    pg.get_by_role("button", name=SELETORES["baixar"]).first.click()
    pg.wait_for_timeout(1500)
    item = pg.get_by_role("menuitem", name=re.compile(r"^1080p")).first
    if not item.count():
        pg.keyboard.press("Escape")
        sys.exit("O menu de download não tem a opção 1080p. Nada foi gasto.")
    texto = item.inner_text()
    if any(x in texto for x in PROIBIDOS):
        pg.keyboard.press("Escape")
        raise RuntimeError(f"Opção proibida: {texto}")
    if not item.is_enabled():
        pg.keyboard.press("Escape")
        print("O 1080p só existe nos planos pagos do Google AI e esta conta não tem. Fica o vídeo em 720p.")
        return None
    try:
        custo = conferir_custo_1080p(ler_custo_1080p(texto), teto)
    except SystemExit:
        pg.keyboard.press("Escape")
        raise
    pasta = Path.home() / "Downloads"
    inicio = time.time() - 2
    item.click()
    print(f"1080p pedido ({custo} créditos). O Flow está ampliando; pode levar alguns minutos.")
    limite = time.time() + ESPERA_1080P_S
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    while time.time() < limite:
        pg.wait_for_timeout(5000)
        if baixados:
            baixados[0].save_as(str(destino))
            break
        achado = achar_1080p_baixado(pasta, inicio)
        if achado:
            pg.wait_for_timeout(3000)  # termina de gravar
            shutil.move(str(achado), str(destino))
            break
    else:
        sys.exit("O 1080p não chegou a tempo. Os créditos podem ter sido usados: baixe à mão no Flow "
                 "(vídeo > Baixar mídia > 1080p) antes de pedir de novo.")
    if destino.stat().st_size < 500_000:
        sys.exit(f"O arquivo 1080p ficou pequeno demais ({destino.stat().st_size} bytes). Confira no Flow.")
    print(f"1080p salvo em {destino}")
    registrar_gasto("1080p", ATUAL, custo, destino)
    return destino


def ampliar(midia, saida, confirmo, maximo=None):
    """1080p de um vídeo que já está no Flow: o vídeo baixado (com o <video>.flow.json ao lado, que diz a conta e o
    link) ou o link da página dele. Até 10 s não tem custo; acima disso gasta crédito e precisa de `maximo`, o teto
    aprovado pela pessoa. Exige `confirmo`."""
    if not confirmo:
        sys.exit("Gasto não confirmado. Rode de novo com --confirmo depois de a pessoa aprovar o custo.")
    dados = {} if str(midia).startswith("https://") else ler_ficha(midia)
    link = dados.get("link") or str(midia)
    if not link.startswith("https://flow.google.com/"):
        sys.exit("Passe o vídeo baixado (com o <video>.flow.json ao lado) ou o link da página dele no Flow "
                 "(https://flow.google.com/...). Nada foi gasto.")
    _nao_sobrescrever(saida)
    n = dados.get("conta")
    if n is None:
        usar_primeira_conta()
    elif n in contas_com_login():
        usar(n)
    else:
        sys.exit(f"{Path(midia).name} foi feito na conta {n}, que não está liberada ou sem login agora. O 1080p só sai "
                 "na conta em que o vídeo foi gerado. Nada foi gasto.")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx, pg = _abrir(p)
        _ir_ao_projeto(pg)
        conferir_gasto(_saldo(pg), maximo or 0)
        _ir_a_midia(pg, url=link)
        destino = _baixar_1080p(pg, saida, maximo or 0)
        ctx.close()
    if destino is None:
        sys.exit("Nada foi baixado.")
    return destino


# ---------- juntar os vídeos (ffmpeg local, não usa o Flow nem gasta crédito) ----------

TAMANHOS = {"9:16": (720, 1280), "16:9": (1280, 720), "1:1": (720, 720)}
TRANSICAO_S = 0.4
# nome em português -> efeito do ffmpeg (xfade); "corte" é corte seco
TRANSICOES = {
    "corte": None,
    "suave": "fade",
    "esmaecer-preto": "fadeblack",
    "esmaecer-branco": "fadewhite",
    "deslizar-esquerda": "slideleft",
    "deslizar-direita": "slideright",
    "aproximar": "zoomin",
    "afastar": "custom",  # o ffmpeg não tem: a cena A encolhe até o centro e revela a B (EXPR_AFASTAR)
    # nomes antigos (v1.2), aceitos para projetos já salvos
    "deslizar": "slideleft", "zoom": "zoomin", "circulo": "circleopen",
}
_SX = "floor((X-W/2)/max(P,0.001)+W/2)"
_SY = "floor((Y-H/2)/max(P,0.001)+H/2)"
# Sem st()/ld(): o xfade roda em várias partes ao mesmo tempo e essas variáveis se misturam (dava chuvisco).
EXPR_AFASTAR = (f"if(between({_SX},0,W-1)*between({_SY},0,H-1),"
                f"if(eq(PLANE,0),a0({_SX},{_SY}),if(eq(PLANE,1),a1({_SX},{_SY}),a2({_SX},{_SY}))),"
                "if(eq(PLANE,0),b0(X,Y),if(eq(PLANE,1),b1(X,Y),b2(X,Y))))")


def ler_trecho(entrada):
    """"cena01.mp4@0-6" = só do segundo 0 ao 6 (para aproveitar a parte boa de um clipe). Sem @, o vídeo inteiro."""
    m = re.match(r"^(.*)@([\d.]+)-([\d.]+)$", str(entrada))
    if not m:
        return str(entrada), None, None
    inicio, fim = float(m.group(2)), float(m.group(3))
    if fim <= inicio:
        sys.exit(f"Trecho inválido em {entrada}: o fim tem que ser depois do início.")
    return m.group(1), inicio, fim


def lista_de_transicoes(transicao, n):
    """Uma transição para todas as junções ("suave") ou uma por junção (["corte", "deslizar", ...] ou "corte,suave")."""
    if isinstance(transicao, str):
        transicao = transicao.split(",") if "," in transicao else [transicao] * (n - 1)
    transicao = [t.strip() for t in transicao]
    if len(transicao) != n - 1:
        sys.exit(f"São {n} vídeos, então são {n - 1} junções: informe {n - 1} transições (ou uma só para todas).")
    for t in transicao:
        if t not in TRANSICOES:
            validas = [k for k in TRANSICOES if k not in ("deslizar", "zoom", "circulo")]
            sys.exit(f"Transição '{t}' não existe. Use: {', '.join(validas)}.")
    return transicao


def achar_ffmpeg():
    """FLOW_FFMPEG, o ffmpeg do sistema ou o do pacote imageio-ffmpeg (pip install imageio-ffmpeg)."""
    if os.environ.get("FLOW_FFMPEG"):
        return os.environ["FLOW_FFMPEG"]
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit("Falta o ffmpeg: o robô usa para estender, conferir (quadro) e juntar vídeos. Instale com: "
                 "python -m pip install imageio-ffmpeg (no Mac e no Linux, python3). Nada foi gasto.")


def ler_info_ffmpeg(texto):
    """(duração em segundos, tem áudio?) a partir do que o `ffmpeg -i arquivo` escreve."""
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", texto or "")
    if not m:
        sys.exit("Não consegui ler a duração do vídeo.")
    duracao = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return round(duracao, 3), bool(re.search(r"Stream #.*: Audio:", texto))


def ler_fps(texto):
    m = re.search(r"Video:.*?([\d.]+) fps", texto or "")
    return float(m.group(1)) if m else None


def fps_comum(lista):
    """Todos os clipes no mesmo ritmo: mantém (o Flow entrega 24; converter para 30 repete quadros e dá um tranco).
    Ritmos diferentes: 30."""
    return lista[0] if lista and lista[0] and all(f == lista[0] for f in lista) else 30


ZOOM_DEPOIMENTO = 1.2  # vídeo 2, 4, ... um pouco mais perto: o corte seco parece de propósito
JANELA_FALA = 0.04     # segundos


def limites_da_fala(pcm):
    """(início, fim, volume da fala) a partir do som em PCM 16 bits mono 16 kHz; None se não há fala. Fala é o que
    passa de 20% do volume alto do próprio clipe em duas janelas seguidas: respiração e ruído do lugar ficam de fora."""
    import array
    a = array.array("h")
    a.frombytes(pcm[:len(pcm) // 2 * 2])
    n = int(16000 * JANELA_FALA)
    rms = [(sum(x * x for x in a[i:i + n]) / n) ** 0.5 for i in range(0, len(a) - n + 1, n)]
    if not rms:
        return None
    alto = sorted(rms)[int(len(rms) * 0.95) - (1 if len(rms) * 0.95 >= len(rms) else 0)]
    if alto < 100:
        return None
    fala = [i for i in range(len(rms) - 1) if rms[i] >= 0.2 * alto and rms[i + 1] >= 0.2 * alto]
    if not fala:
        return None
    return (round(max(0.0, (fala[0] - 1) * JANELA_FALA), 3), round((fala[-1] + 3) * JANELA_FALA, 3), alto)


def preparar_depoimento(ffmpeg, entradas, infos):
    """Tira o trecho parado em volta dos cortes (depois da última palavra de um clipe e antes da primeira do seguinte)
    e calcula o ganho que iguala o volume da fala. O começo do primeiro e o fim do último clipe ficam inteiros."""
    novas, duracoes, volumes = [], [], []
    for i, (e, (duracao, audio)) in enumerate(zip(entradas, infos)):
        arquivo, inicio, fim = ler_trecho(e)
        inicio = inicio or 0.0
        fim = fim if fim is not None else duracao
        limites = None
        if audio:
            r = subprocess.run([ffmpeg, "-v", "error", "-ss", f"{inicio:g}", "-to", f"{fim:g}", "-i", arquivo, "-vn", "-ac", "1",
                                "-ar", "16000", "-f", "s16le", "-"], capture_output=True)
            limites = limites_da_fala(r.stdout)
        a, b = inicio, fim
        if limites:
            if i > 0:
                a = round(inicio + limites[0], 3)
            if i < len(entradas) - 1:
                b = min(fim, round(inicio + limites[1], 3))
        if (a, b) != (inicio, fim):
            print(f"{Path(arquivo).name}: usando de {a:g} a {b:g} s (sem o trecho parado junto do corte)")
        novas.append(f"{arquivo}@{a:g}-{b:g}")
        duracoes.append(b - a)
        volumes.append(limites[2] if limites else None)
    validos = [v for v in volumes if v]
    alvo = (sum(validos) / len(validos)) if validos else None
    ganhos = [min(2.0, max(0.5, alvo / v)) if v else 1.0 for v in volumes]
    return novas, duracoes, ganhos


def _info_do_video(ffmpeg, arquivo):
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(arquivo)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return ler_info_ffmpeg(r.stderr)


def _fps_do_video(ffmpeg, arquivo):
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(arquivo)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return ler_fps(r.stderr)


def comando_juntar(ffmpeg, entradas, saida, duracoes, com_audio, transicao="corte", musica=None,
                   volume_musica=0.15, formato="9:16", fps=30, zoom=None, ganhos=None):
    """Monta o comando do ffmpeg: todos os clipes no mesmo tamanho e ritmo (`fps`), na ordem, com corte seco
    ou transição suave; clipe sem som ganha silêncio; música opcional em loop, baixa, por baixo das falas.
    `zoom`: aproxima os clipes 2, 4, ... (corte seco de depoimento). `ganhos`: volume de cada clipe."""
    if len(entradas) < 2:
        sys.exit("Para juntar são precisos pelo menos 2 vídeos.")
    transicoes = lista_de_transicoes(transicao, len(entradas))
    if formato not in TAMANHOS:
        sys.exit(f"Formato para juntar: {', '.join(TAMANHOS)}.")
    w, h = TAMANHOS[formato]
    cmd = [ffmpeg, "-hide_banner", "-y"]
    for e in entradas:
        arquivo, inicio, fim = ler_trecho(e)
        if inicio is not None:
            cmd += ["-ss", f"{inicio:g}", "-to", f"{fim:g}"]
        cmd += ["-i", arquivo]
    if musica:
        cmd += ["-stream_loop", "-1", "-i", str(musica)]
    partes = []
    for i, (d, a) in enumerate(zip(duracoes, com_audio)):
        # o zoom corta mais embaixo do que em cima, para o rosto continuar no quadro
        perto = f"scale={round(w * zoom / 2) * 2}:{round(h * zoom / 2) * 2}:flags=lanczos,crop={w}:{h}:(iw-ow)/2:(ih-oh)*0.25," if zoom and i % 2 else ""
        ganho = f"volume={ganhos[i]:.3f},alimiter=limit=0.95:level=false," if ganhos and abs(ganhos[i] - 1) > 0.02 else ""
        partes.append(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                      f"{perto}setsar=1,fps={fps:g},format=yuv420p[v{i}]")
        if a:
            partes.append(f"[{i}:a]{ganho}aresample=48000,aformat=channel_layouts=stereo[a{i}]")
        else:
            partes.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={d:g}[a{i}]")
    n = len(entradas)
    if all(t == "corte" for t in transicoes):
        partes.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a]")
    else:
        v, a, acumulado = "[v0]", "[a0]", float(duracoes[0])
        for i in range(1, n):
            vo = "[v]" if i == n - 1 else f"[x{i}]"
            ao = "[a]" if i == n - 1 else f"[y{i}]"
            efeito = TRANSICOES[transicoes[i - 1]]
            if efeito is None:
                partes.append(f"{v}{a}[v{i}][a{i}]concat=n=2:v=1:a=1[c{i}]{ao}")
                partes.append(f"[c{i}]settb=1/{fps:g}{vo}")  # o concat muda a base de tempo; o xfade exige a mesma dos dois lados
                acumulado += duracoes[i]
            else:
                tipo = f"custom:expr='{EXPR_AFASTAR}'" if efeito == "custom" else efeito
                partes.append(f"{v}[v{i}]xfade=transition={tipo}:duration={TRANSICAO_S}:"
                              f"offset={round(acumulado - TRANSICAO_S, 3):g}{vo}")
                partes.append(f"{a}[a{i}]acrossfade=d={TRANSICAO_S}{ao}")
                acumulado += duracoes[i] - TRANSICAO_S
            v, a = vo, ao
    saida_audio = "[a]"
    if musica:
        partes.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,volume={volume_musica:g}[m]")
        partes.append("[a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[am]")
        saida_audio = "[am]"
    cmd += ["-filter_complex", ";".join(partes), "-map", "[v]", "-map", saida_audio,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-crf", "18", "-preset", "medium", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", str(saida)]
    return cmd


def juntar(entradas, saida, transicao="corte", musica=None, volume_musica=0.15, formato=None,
           depoimento=False, zoom=None):
    """Une os clipes na ordem dada num único vídeo. Roda no computador da pessoa; não gasta crédito.
    `depoimento`: corte seco, vídeos 2, 4, ... com zoom de 1,2, sem o trecho parado junto do corte e com o volume igualado."""
    if zoom is not None and not 1 <= zoom <= 1.5:
        sys.exit("Zoom: de 1 a 1.5 (1.2 é o recomendado).")
    if depoimento:
        zoom = zoom or ZOOM_DEPOIMENTO
    _nao_sobrescrever(saida)
    for e in [ler_trecho(x)[0] for x in entradas] + ([musica] if musica else []):
        if not Path(e).exists():
            sys.exit(f"Não achei {e}.")
    ffmpeg = achar_ffmpeg()
    infos, ritmos, ganhos = [], [], None
    for e in entradas:
        arquivo, inicio, fim = ler_trecho(e)
        duracao, audio = _info_do_video(ffmpeg, arquivo)
        ritmos.append(_fps_do_video(ffmpeg, arquivo))
        if inicio is not None:
            if fim > duracao + 0.05:
                sys.exit(f"{arquivo} tem {duracao:.1f} s; o trecho pedido vai até {fim:g} s.")
            duracao = fim - inicio
        infos.append((duracao, audio))
    if depoimento:
        entradas, duracoes, ganhos = preparar_depoimento(ffmpeg, entradas, infos)
        infos = [(d, a) for d, (_, a) in zip(duracoes, infos)]
    cmd = comando_juntar(ffmpeg, entradas, saida, [d for d, _ in infos], [a for _, a in infos], transicao,
                         musica, volume_musica, formato_padrao(formato), fps_comum(ritmos), zoom, ganhos)
    Path(saida).parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not Path(saida).exists():
        Path(saida).unlink(missing_ok=True)  # não deixa arquivo final quebrado
        ultima = (r.stderr or "erro desconhecido").strip().splitlines()[-1]
        sys.exit(f"O ffmpeg não conseguiu juntar: {ultima}")
    total = sum(d for d, _ in infos) - TRANSICAO_S * sum(1 for t in lista_de_transicoes(transicao, len(entradas)) if t != "corte")
    print(f"Vídeo final: {saida} ({len(entradas)} clipes, {total:.1f} s)")
    return Path(saida)


# ---------- quadro final de um vídeo (para o próximo vídeo continuar dele) ----------

QUADROS_CANDIDATOS = 12  # folha de 4 colunas x 3 linhas


def tempos_dos_candidatos(duracao):
    """12 momentos no último 1,5 s do vídeo, do mais cedo para o mais tarde (o último fica logo antes do fim)."""
    inicio, fim = max(0.0, duracao - 1.5), max(0.0, duracao - 0.08)
    passo = (fim - inicio) / (QUADROS_CANDIDATOS - 1)
    return [round(inicio + passo * i, 2) for i in range(QUADROS_CANDIDATOS)]


def _rodar_ffmpeg(cmd, destino):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not Path(destino).exists():
        sys.exit(f"O ffmpeg não conseguiu tirar o quadro: {(r.stderr or 'erro desconhecido').strip().splitlines()[-1]}")


def conferir_inteiro(video):
    """<video>_inteiro.jpg: um quadro por segundo do vídeo todo, para achar mão, objeto, logo ou rosto errado. 0 créditos."""
    video = Path(video)
    if not video.exists():
        sys.exit(f"Não achei {video}.")
    ffmpeg = achar_ffmpeg()
    n = max(1, math.ceil(_info_do_video(ffmpeg, video)[0] - 0.05))
    destino = video.with_name(f"{video.stem}_inteiro.jpg")
    _rodar_ffmpeg([ffmpeg, "-v", "error", "-y", "-i", str(video), "-vf",
                   f"fps=1:round=up,scale=300:-2,tile=5x{math.ceil(n / 5)}:padding=6", "-frames:v", "1", "-q:v", "3", str(destino)],
                  destino)
    print(f"Vídeo inteiro, um quadro por segundo: {destino}")
    return destino


def quadro(video, em=None, saida=None):
    """Sem `em`: monta <video>_candidatos.jpg com 12 quadros do fim, para escolher o que mostra bem o rosto olhando
    para a câmera. Com `em` (segundos): salva esse quadro em <video>_fim.jpg. Roda no computador, 0 créditos."""
    video = Path(video)
    if not video.exists():
        sys.exit(f"Não achei {video}.")
    ffmpeg = achar_ffmpeg()
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    duracao = ler_info_ffmpeg(r.stderr)[0]
    if em is None:
        destino = video.with_name(f"{video.stem}_candidatos.jpg")
        tempos = tempos_dos_candidatos(duracao)
        with tempfile.TemporaryDirectory() as tmp:
            for i, t in enumerate(tempos):
                q = Path(tmp) / f"q{i:02d}.jpg"
                _rodar_ffmpeg([ffmpeg, "-v", "error", "-y", "-ss", f"{t:g}", "-i", str(video), "-frames:v", "1",
                               "-vf", "scale=400:-2", "-q:v", "3", str(q)], q)
            _rodar_ffmpeg([ffmpeg, "-v", "error", "-y", "-i", str(Path(tmp) / "q%02d.jpg"), "-vf", "tile=4x3:padding=6",
                           "-frames:v", "1", "-q:v", "3", str(destino)], destino)
        print(f"Candidatos: {destino}")
        for linha in range(3):
            print(f"  linha {linha + 1}: " + " | ".join(f"{t:g} s" for t in tempos[linha * 4:linha * 4 + 4]))
        print(f'Escolha um e rode: python flow.py quadro "{video}" --em <segundos>')
        return destino
    if not 0 <= em < duracao:
        sys.exit(f"{video.name} tem {duracao:.1f} s; o quadro pedido é em {em:g} s.")
    destino = Path(saida) if saida else video.with_name(f"{video.stem}_fim.jpg")
    _rodar_ffmpeg([ffmpeg, "-v", "error", "-y", "-ss", f"{em:g}", "-i", str(video), "-frames:v", "1", "-q:v", "1",
                   str(destino)], destino)
    print(f"Quadro final: {destino}")
    print(f"Na hora de juntar, termine este vídeo no mesmo quadro: {video.name}@0-{em:g} (se a fala já acabou antes disso)")
    return destino


# ---------- opções de duração e custo para um vídeo de X segundos (a pessoa escolhe antes do storyboard) ----------

DURACAO_RECOMENDADA = 60  # sem limite; recomendação: vídeo final de até 1 minuto


def opcoes_de_duracao(total):
    """Jeitos de dividir `total` segundos em clipes iguais (ou com 1 s de diferença), com o custo de cada jeito.
    Como o Omni 1.2 faz qualquer duração de 3 a 15 s, sempre fecha o total exato. Até 4 opções com clipes de até
    10 s (qualquer conta), das que têm menos cortes, e 1 com clipes maiores (só plano pago, mais cara)."""
    ops = []
    for n in range(1, total // DURACAO_MIN + 1):
        base, sobra = divmod(total, n)
        clipes = [base + 1] * sobra + [base] * (n - sobra)
        if clipes[0] <= DURACAO_MAX:
            ops.append({"clipes": clipes, "creditos": sum(custo_video(s) for s in clipes)})
    comuns = [o for o in ops if o["clipes"][0] <= DURACAO_GRATIS]
    longas = [o for o in ops if o["clipes"][0] > DURACAO_GRATIS]
    return comuns[:4] + sorted(longas, key=lambda o: o["creditos"])[:1]


def texto_opcoes(total, com_1080p=False):
    if total < DURACAO_MIN:
        return f"O clipe mais curto do Flow tem {DURACAO_MIN} s."
    linhas = [f"Opções para um vídeo de {total} s:"]
    for i, o in enumerate(opcoes_de_duracao(total), 1):
        clipes = o["clipes"]
        partes = " + ".join(f"{q} vídeo{'s' if q > 1 else ''} de {d} s" for d, q in sorted(Counter(clipes).items(), reverse=True))
        extra = f" (+{sum(custo_1080p(s) for s in clipes)} no 1080p)" if com_1080p else ""
        aviso = " · só em plano pago" if clipes[0] > DURACAO_GRATIS else ""
        if any(s > ESTENDER_MAX for s in clipes[1:]):  # no Estender só a 1ª parte passa de 10 s
            aviso += " · não serve para o depoimento com Estender"
        linhas.append(f"  {i}. {partes} = {total} s → {o['creditos']} créditos{extra}{aviso}")
    linhas.append("De 3 a 10 s, cada segundo custa 3 créditos: dividir em mais clipes não economiza, só aumenta os "
                  "cortes (no depoimento com Estender não há corte). "
                  "De 11 a 15 s, cada segundo extra custa 6 e só existe nos planos pagos.")
    if total > DURACAO_GRATIS:
        linhas.append(f"No depoimento com Estender (só plano pago), a 1ª parte vai até {DURACAO_MAX} s e cada continuação "
                      f"até {ESTENDER_MAX} s.")
    if com_1080p:
        linhas.append("O download em 1080p só existe nos planos pagos e não tem custo em clipes de até 10 s.")
    if total > DURACAO_RECOMENDADA:
        linhas.append(f"Não há limite de duração, mas o recomendado é até {DURACAO_RECOMENDADA} s (1 minuto): "
                      "mais longo custa mais e prende menos a atenção.")
    return "\n".join(linhas)


# ---------- storyboard (página visual para aprovar) e itens do lote, a partir de projeto.json ----------

def _nome_cena(n, ext):
    return f"cena{n:02d}.{ext}"


def modo_continuidade(proj):
    """Como um vídeo continua o outro: "estender" (true; o Flow continua o próprio vídeo, sem corte, só planos pagos),
    "quadro" (o seguinte começa do quadro final do anterior) ou None (cenas separadas, o normal de um comercial)."""
    valor = proj.get("continuidade")
    if not valor:
        return None
    if valor not in (True, "estender", "quadro"):
        sys.exit(f'"continuidade": {valor!r} não existe. Use true (Estender), "quadro" ou tire o campo.')
    return "quadro" if valor == "quadro" else "estender"


def _nome_do_video(n, modo):
    """No Estender, cada saída já é o vídeo inteiro até aquela cena."""
    return f"ate_{_nome_cena(n, 'mp4')}" if modo == "estender" and n > 1 else _nome_cena(n, "mp4")


def _conferir_cena_estendida(n, c):
    if not DURACAO_MIN <= int(c.get("segundos", 0)) <= ESTENDER_MAX:
        sys.exit(f"Cena {n}: o Estender soma de {DURACAO_MIN} a {ESTENDER_MAX} s por vez. Divida em mais cenas.")
    if c.get("baixar") == "1080p":
        sys.exit(f"Cena {n}: no vídeo contínuo o 1080p é pedido no fim, do vídeo inteiro (flow.py ampliar). Tire o \"baixar\".")
    if PEDIDO_DE_VIDEO_NOVO.search(c.get("prompt_video") or ""):
        sys.exit(f"Cena {n}: ela continua o vídeo anterior e não recebe imagem. Escreva só \"ACTION: ...\" e \"Dialogue: ...\" "
                 "(o robô acrescenta o resto), sem \"Create a ... video\" nem \"attached image\".")


def resumo_do_projeto(proj):
    """Custos por cena (vídeo + 1080p), total, duração e quanto falta do saldo."""
    cenas, total, duracao = [], 0, 0
    modo = modo_continuidade(proj)
    for n, c in enumerate(proj["cenas"], 1):
        segue = modo if n > 1 else None
        if modo == "estender":
            if segue:
                _conferir_cena_estendida(n, c)
            elif c.get("baixar") == "1080p" and len(proj["cenas"]) > 1:
                sys.exit("Cena 1: no vídeo contínuo o 1080p é pedido no fim, do vídeo inteiro (flow.py ampliar). Tire o \"baixar\".")
            if n < len(proj["cenas"]):
                c = {**c, "transicao": SEM_CORTE}
        if segue:
            c = {**c, "prompt_imagem": ""}
        pronta = "" if segue else str(c.get("imagem") or "")  # imagem que já existe: outro ângulo do mesmo cenário
        if pronta and c.get("prompt_imagem"):
            sys.exit(f'Cena {n}: use "imagem" (uma que já existe, sem gerar outra) ou "prompt_imagem" (gerar uma nova), '
                     "não os dois.")
        seg = int(c.get("segundos", 0))
        cred = 0
        if c.get("prompt_video"):
            if seg:
                try:
                    cred = custo_video(seg)
                except SystemExit as e:
                    sys.exit(f"Cena {n}: {e}")
            if c.get("baixar") == "1080p":
                cred += custo_1080p(seg)
        cenas.append({**c, "n": n, "creditos": cred, "video": _nome_do_video(n, modo), "segue": segue,
                      "imagem_pronta": bool(pronta),
                      "imagem": pronta or {"quadro": f"cena{n - 1:02d}_fim.jpg", "estender": ""}.get(segue, _nome_cena(n, "jpg"))})
        total += cred
        duracao += seg
    saldo = proj.get("saldo")
    falta = max(0, total - saldo) if saldo is not None else None
    return {"cenas": cenas, "total": total, "duracao": duracao, "saldo": saldo, "falta": falta}


def _slug(texto):
    import unicodedata
    t = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_") or "personagem"


SEM_ALTERACAO = ("Use only the attached images as reference: keep the character and the setting exactly as they "
                 "appear in them, with no changes to face, body, clothes, place, colors or logos.")


def sem_alteracao(proj, c):
    """A pessoa quer o mesmo personagem e o mesmo cenário das imagens enviadas, sem mudança: vale para o projeto
    inteiro ("sem_alteracao": true) ou só para a cena (a cena pode desligar com false)."""
    return bool(c.get("sem_alteracao", proj.get("sem_alteracao", False)))


SEM_CORTE = "sem corte (Estender)"
PEDIDO_DE_VIDEO_NOVO = re.compile(r"^\s*Create an?\b|\battached (image|photo)", re.I)
CONTINUA_INICIO = (
    "CONTINUITY: this video continues the previous one. Start exactly from the first attached image: same position, "
    "pose, hands, framing, camera angle and light. Use the second attached image only as the reference for the whole "
    "place and for the look of the person, so the background stays the same when the camera moves. "
    "Anything held stays in the same hand as in the first attached image; if the second image shows another pose, "
    "follow the first. Same place, no cut.")
SO_UM_FALA = (
    "SPEAKER: only the person who appears in the video talks, from the first to the last word. Every word of the dialogue "
    "comes from this person's mouth, on screen, with matching lips and one single voice that never changes. Whoever is "
    "filming stays completely silent the whole time: never talks, never answers, never asks, never laughs. No other voice.")
CONTINUA_FIM = (
    "ENDING: the person finishes speaking about one second before the end of the video and stays in the same spot, "
    "looking at the camera, eyes open, face fully visible, until the last frame.")


MESMA_VOZ = ("Keep exactly the voice this person already has in the video so far: same pitch, timbre, accent, pace and "
             "volume, until the last word.")


def tem_fala(c):
    return bool(c.get("fala")) or "dialogue:" in (c.get("prompt_video") or "").lower()


def prompt_da_extensao(proj, c):
    """O pedido da continuação (Estender): o texto da cena (ACTION + Dialogue) com o que mantém pessoa, voz e lugar
    iguais. Não fala em imagem anexada, porque o Estender parte do próprio vídeo."""
    texto = (c.get("prompt_video") or "").strip()
    if not texto:
        return ""
    fala = tem_fala(c)
    partes = ["Continue this same video without any cut."
              + (" The same person keeps talking straight to the camera." if fala else "")]
    if fala and "SPEAKER:" not in texto:
        partes.append(f"{SO_UM_FALA} {MESMA_VOZ}")
    if "IMPORTANT:" not in texto:
        idioma = str(proj.get("idioma") or "pt-BR")
        lingua = "Brazilian Portuguese" if idioma.lower().startswith(("pt", "port")) else "the same language as in the video so far"
        partes.append("IMPORTANT: " + (f"Spoken dialogue in {lingua}. " if fala else "")
                      + "No captions, no text overlays, no music, no added logos. Same face, clothes, place and light.")
    if "CAMERA:" not in texto:
        partes.append("CAMERA: the same camera as in the video so far, one continuous take, no cuts"
                      + (", handheld and gently following, from the waist up, never a close-up." if fala else "."))
    if c["n"] < len(proj["cenas"]) and fala and "ENDING:" not in texto:
        texto += chr(10) * 2 + CONTINUA_FIM
    return (chr(10) * 2).join(partes + [texto])


def prompt_do_video(proj, c):
    """O prompt do vídeo da cena; com "continuidade", acrescenta as frases que ligam um vídeo ao outro."""
    if c["segue"] == "estender":
        return prompt_da_extensao(proj, c)
    texto = prompt_final(proj, c, "prompt_video")
    if texto and modo_continuidade(proj):
        if tem_fala(c) and "SPEAKER:" not in texto:  # depoimento: quem filma nunca fala
            texto += chr(10) * 2 + SO_UM_FALA
        if c["segue"]:
            texto += chr(10) * 2 + CONTINUA_INICIO
        if c["n"] < len(proj["cenas"]) and tem_fala(c) and "ENDING:" not in texto:
            texto += chr(10) * 2 + CONTINUA_FIM
    return texto


def prompt_final(proj, c, campo):
    """O prompt da pessoa, exatamente como está; com "sem_alteracao", acrescenta no fim a frase que pede para
    usar só as imagens enviadas como referência (se ela já não estiver lá)."""
    texto = (c.get(campo) or "").rstrip()
    if texto and sem_alteracao(proj, c) and SEM_ALTERACAO not in texto:
        texto = texto + chr(10) * 2 + SEM_ALTERACAO
    return texto


CENA_GERADA = re.compile(r"(^|/)cena\d+(_fim)?\.(jpe?g|png|mp4)$", re.I)


def referencias_enviadas(proj):
    """Todas as imagens de referência que a pessoa mandou (cenário, produto, logo...), sem repetir, na ordem em
    que aparecem nas cenas. Fora: as imagens dos personagens (já têm cartão) e as imagens geradas das cenas."""
    dos_personagens = {p["imagem"] for p in personagens_do_projeto(proj)}
    vistas = []
    for c in proj.get("cenas", []):
        for r in list(c.get("referencias", [])) + list(c.get("imagens_extra", [])):
            if r not in vistas and r not in dos_personagens and not CENA_GERADA.search(r):
                vistas.append(r)
    return vistas


def personagens_do_projeto(proj):
    """Personagens (pessoa, animal, mascote, desenho) que aparecem em mais de uma cena. Com "foto" (imagem
    enviada), usa como está; com "prompt_imagem", gera a imagem antes das cenas (personagem_<nome>.jpg), que
    vira a referência delas. Opcional: muitos vídeos não têm personagem."""
    lista = []
    for p in proj.get("personagens", []):
        gerar = not p.get("foto")
        lista.append({**p, "gerar": gerar,
                      "imagem": f"personagem_{_slug(p.get('nome'))}.jpg" if gerar else p["foto"]})
    return lista


def itens_do_projeto(proj, etapa):
    """Itens do lote de uma etapa: "personagens" (só as imagens deles, para aprovar a aparência antes), "imagens"
    (personagens que faltam + cenas, 0 crédito) ou "videos" (só depois das imagens aprovadas)."""
    if etapa not in ("personagens", "imagens", "videos"):
        sys.exit("Etapa: personagens, imagens ou videos.")
    fmt = proj.get("formato", "9:16")
    itens = []
    if etapa in ("personagens", "imagens"):
        for p in personagens_do_projeto(proj):
            if p["gerar"]:
                if not p.get("prompt_imagem"):
                    sys.exit(f"Personagem {p.get('nome')}: falta \"foto\" ou \"prompt_imagem\".")
                itens.append({"tipo": "imagem", "prompt": p["prompt_imagem"], "saida": p["imagem"],
                              "referencias": list(p.get("referencias", [])), "formato": fmt})
    if etapa == "personagens":
        return itens
    cenas = resumo_do_projeto(proj)["cenas"]
    for c in cenas:
        if etapa == "imagens" and c.get("prompt_imagem"):
            itens.append({"tipo": "imagem", "prompt": prompt_final(proj, c, "prompt_imagem"), "saida": c["imagem"],
                          "referencias": list(c.get("referencias", [])), "formato": fmt})
        elif etapa == "videos" and c.get("prompt_video"):
            item = {"tipo": "video", "prompt": prompt_do_video(proj, c), "saida": c["video"], "segundos": int(c["segundos"]),
                    "formato": fmt}
            if c["segue"] == "estender":
                item["estender"] = _nome_do_video(c["n"] - 1, "estender")
            elif c["segue"]:  # o quadro final do vídeo anterior + a imagem base, para não perder o espaço
                item["imagens"] = [c["imagem"], cenas[0]["imagem"], *c.get("imagens_extra", [])]
            elif c.get("prompt_imagem") or c["imagem_pronta"]:
                if c.get("imagens_extra"):  # Omni (Elementos) aceita várias imagens: ex. personagem + outro ambiente
                    item["imagens"] = [c["imagem"], *c["imagens_extra"]]
                else:
                    item["imagem"] = c["imagem"]
            if c.get("baixar") == "1080p":
                item["baixar"] = "1080p"
            if c.get("max") is not None:
                item["max"] = int(c["max"])
            itens.append(item)
    return itens


def _texto_da_imagem(proj, c):
    if c["segue"] == "estender":
        return f"Não gera imagem: o Flow continua o próprio vídeo {c['n'] - 1}, sem corte (Estender)."
    if c["segue"]:
        return f"Não gera imagem: usa o quadro final do vídeo {c['n'] - 1} e a imagem base (cena01.jpg)."
    if c.get("imagem_pronta"):
        return f"Não gera imagem: usa {c['imagem']}, que já existe (mesmo cenário; o ângulo vem do prompt do vídeo)."
    return prompt_final(proj, c, "prompt_imagem")


def pergunta_da_etapa(proj, pasta):
    """A pergunta que a página faz agora. Primeiro a imagem do personagem que falta gerar; sem imagens das cenas,
    se pode gerá-las; com elas, as imagens e o custo dos vídeos numa pergunta só (SKILL.md, modo projeto, etapa 6),
    para a pessoa não parar duas vezes."""
    pasta = Path(pasta)
    r = resumo_do_projeto(proj)
    falta_retrato = [p for p in personagens_do_projeto(proj) if p["gerar"] and not (pasta / p["imagem"]).exists()]
    if falta_retrato:
        nomes = ", ".join(str(p.get("nome")) for p in falta_retrato)
        return f"Posso gerar primeiro a imagem de {nomes} (0 créditos), para você aprovar a aparência antes das cenas?"
    n_img = sum(1 for c in r["cenas"] if not c["segue"] and not c["imagem_pronta"])
    as_imagens = f"as {n_img} imagens" if n_img != 1 else "a imagem"
    if not any((pasta / c["imagem"]).exists() for c in r["cenas"] if c["imagem"]):
        return f"Posso gerar {as_imagens} (0 créditos)?"
    return f"Aprova {as_imagens} e os {r['total']} créditos dos vídeos?" if r["total"] else f"Aprova {as_imagens}?"


def duracao_final(cenas):
    """Segundos do vídeo final: a soma das cenas, menos TRANSICAO_S (0,4 s) por transição que não é corte seco,
    porque ela sobrepõe o fim de uma cena ao começo da seguinte."""
    trans = [c.get("transicao", "corte") for c in cenas[:-1]]
    return sum(int(c.get("segundos", 0)) for c in cenas) - TRANSICAO_S * sum(1 for t in trans if TRANSICOES.get(t))


def texto_da_duracao_final(cenas):
    """A duração final como a página mostra: "23,6 s", "25 s"."""
    final = duracao_final(cenas)
    return (f"{final:.1f}".replace(".", ",").replace(",0", "") if final != int(final) else str(int(final))) + " s"


# ---------- a página do storyboard (sai inteira do projeto.json; nada aqui muda prompt, lote ou custo) ----------

def _esc(t):
    return html.escape(str(t if t is not None else ""))


# ---------- desenhos das transições (dois quadros e o que acontece entre eles) ----------

_Q = '<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="1.5" {k}/>'
_CHEIO, _LINHA = 'fill="currentColor"', 'fill="none" stroke="currentColor" stroke-width="1.6"'


def _q(x, y, w, h, k=_LINHA):
    return _Q.format(x=x, y=y, w=w, h=h, k=k)


_SETA = '<path d="M30 14H17m5-5-5 5 5 5" fill="none" stroke="currentColor" stroke-width="2"/>'
DESENHOS = {
    "corte": _q(3, 4, 17, 20, _CHEIO) + _q(24, 4, 17, 20),
    "suave": _q(4, 4, 22, 20, 'fill="currentColor" opacity=".75"') + _q(18, 4, 22, 20, 'fill="currentColor" opacity=".35"'),
    "esmaecer-preto": _q(2, 6, 11, 16) + _q(16, 4, 12, 20, 'fill="#000"') + _q(31, 6, 11, 16),
    "esmaecer-branco": _q(2, 6, 11, 16, _CHEIO) + _q(16, 4, 12, 20, 'fill="#fff" stroke="currentColor" stroke-width=".8"') + _q(31, 6, 11, 16, _CHEIO),
    "deslizar-esquerda": _q(8, 3, 28, 22) + _SETA,
    "deslizar-direita": f'<g transform="matrix(-1 0 0 1 44 0)">{_q(8, 3, 28, 22) + _SETA}</g>',
    "aproximar": _q(6, 2, 32, 24) + _q(17, 10, 10, 8, _CHEIO)
                 + '<path d="m15 9-5-4m19 4 5-4M15 19l-5 4m19-4 5 4" stroke="currentColor" stroke-width="1.6"/>',
    "afastar": _q(6, 2, 32, 24, 'fill="none" stroke="currentColor" stroke-width="1.2" stroke-dasharray="3 2"')
               + _q(14, 8, 16, 12, _CHEIO),
}
DESENHOS.update({"deslizar": DESENHOS["deslizar-esquerda"], "zoom": DESENHOS["aproximar"],
                 "circulo": _q(6, 2, 32, 24) + '<circle cx="22" cy="14" r="7" fill="currentColor"/>'})

CAMERA_SVG = ('<svg class=cam viewBox="0 0 22 14" aria-hidden="true"><rect x="1" y="1.5" width="13" height="11" rx="2.2" '
              'fill="none" stroke="currentColor" stroke-width="1.7"/><path d="m14 7 7-4.2v8.4z" fill="currentColor"/></svg>')


def _desenho(transicao):
    return f'<svg viewBox="0 0 44 28" aria-hidden="true">{DESENHOS.get(transicao, DESENHOS["corte"])}</svg>'


def _pct(parte, todo):
    return f"{100 * parte / todo:.3f}%" if todo else "0%"


def _plural(n, um, varios):
    return f"{n} {um if n == 1 else varios}"


# ---------- campos só de exibição: cenário, ângulo, falas ----------
# Opcionais e só para a página: nunca entram em prompt nem no lote (itens_do_projeto não os lê).
# - na cena, "cenario": o lugar, curto ("Academia"). Cenas seguidas com o mesmo cenário formam um momento; sem ele,
#   cada cena é um momento, com a "descricao" como título.
# - na cena, "plano": o ângulo, curto ("Plano médio das duas, de perfil"). Sem ele, vale a primeira frase da linha
#   "CAMERA:" do prompt_video, se houver.
# - no projeto, "fotos_do_lugar": fotos que a pessoa mandou e que só aparecem no topo, para conferir.

_CAMERA = re.compile(r"^\s*CAMERA:\s*(.+)$", re.M)
_FALANTE = re.compile(r"^([^\s:.,;!?“”\"]+(?: [^\s:.,;!?“”\"]+){0,2}):\s+(\S.*)$")


def _cenario(c):
    return str(c.get("cenario") or "").strip()


def _plano(c):
    """O ângulo da cena: o campo "plano" ou, sem ele, a primeira frase da linha CAMERA: do prompt do vídeo."""
    if str(c.get("plano") or "").strip():
        return str(c["plano"]).strip(), False
    m = _CAMERA.search(c.get("prompt_video") or "")
    if not m:
        return "", False
    frase = re.match(r"(.+?[.!?])(?:\s|$)", m.group(1).strip())
    return (frase.group(1) if frase else m.group(1)).strip(), True


def _angulo_html(c):
    texto, do_prompt = _plano(c)
    if not texto:
        return ""
    extra = ' do-prompt title="Da linha CAMERA do prompt do vídeo"' if do_prompt else ""
    return f"<p class=angulo{extra}>{CAMERA_SVG}<span>{_esc(texto)}</span></p>"


def _falas_html(fala, nomes):
    """A fala; com várias pessoas ("A aluna: ..." em cada linha), cada uma com o nome em cima."""
    linhas = [x.strip() for x in str(fala or "").splitlines() if x.strip()]
    if not linhas:
        return "<p class=semfala>Sem fala</p>"
    partes = [_FALANTE.match(x) for x in linhas]
    falante = lambda m: bool(m) and (len(linhas) > 1 or m.group(1).split()[0] in ("A", "O", "As", "Os")
                                     or m.group(1) in nomes)
    if all(falante(m) for m in partes):
        return "<div class=dialogo>" + "".join(
            f"<p class=quem>{_esc(m.group(1))}</p><blockquote>“{_esc(m.group(2))}”</blockquote>" for m in partes) + "</div>"
    return "".join(f"<blockquote>“{_esc(x)}”</blockquote>" for x in linhas)


def _lista_cenas(ns):
    """[1] → "na cena 1"; [1, 4] → "nas cenas 1 e 4"; [3..17] → "nas cenas 3 a 17"."""
    if not ns:
        return ""
    if len(ns) == 1:
        return f"na cena {ns[0]}"
    blocos, ini = [], ns[0]
    for a, b in zip(ns, ns[1:] + [None]):
        if b != a + 1:
            blocos += [f"{ini} a {a}"] if a - ini >= 2 else [str(x) for x in range(ini, a + 1)]
            ini = b
    texto = blocos[0] if len(blocos) == 1 else ", ".join(blocos[:-1]) + " e " + blocos[-1]
    return f"nas cenas {texto}"


def _titulo_arquivo(nome):
    t = re.sub(r"[_\-]+", " ", Path(nome).stem).strip()
    return t[:1].upper() + t[1:]


def _momentos(cenas, modo):
    """Cenas seguidas com o mesmo "cenario" formam um momento; sem cenário, a cena é um momento sozinha.
    No modo "quadro" o lugar é o mesmo do começo ao fim: um momento só."""
    grupos = []
    for c in cenas:
        lugar = _cenario(c)
        if grupos and ((modo == "quadro") or (lugar and grupos[-1]["lugar"] == lugar)):
            grupos[-1]["cenas"].append(c)
        else:
            grupos.append({"lugar": lugar, "cenas": [c]})
    return grupos


def html_storyboard(proj, pasta, base=""):
    """Página do storyboard, para a pessoa aprovar antes de gastar. Ordem: título e dados do vídeo; quem aparece e
    onde (personagens, fotos enviadas, fotos do lugar); linha do tempo com a duração final; as cenas; créditos; prompts
    (recolhidos, com botão Copiar); e a pergunta da etapa, sempre à vista no rodapé. As cenas aparecem de dois jeitos:
    - vídeo contínuo ("continuidade": true, o Estender): uma imagem, um vídeo só, sem corte, um lugar e um ângulo;
    - os outros (comercial, diálogo, "quadro"): as cenas em momentos, um por cenário, cada cena com o seu ângulo.
    `base` é o caminho da página até a pasta do projeto (vazio quando a página fica ao lado do projeto.json)."""
    pasta = Path(pasta)
    e = _esc
    r = resumo_do_projeto(proj)
    cenas, modo = r["cenas"], modo_continuidade(proj)
    pergunta = pergunta_da_etapa(proj, pasta)
    final = texto_da_duracao_final(cenas)
    formato = proj.get("formato", "9:16")
    larg, alt = (int(x) for x in formato.split(":"))
    continuo = modo == "estender" and len(cenas) > 1
    grupos = [] if continuo else _momentos(cenas, modo)

    existe = lambda nome: bool(nome) and (pasta / nome).exists()
    url = lambda nome: e(quote((base + nome).replace("\\", "/"), safe="/:._-~"))
    fundo = lambda nome: f"background-image:url('{url(nome)}')"

    def imagem_da(c):
        """O arquivo que representa a cena na linha do tempo (no Estender, a imagem da cena 1 vale para todas)."""
        nome = cenas[0]["imagem"] if c["segue"] == "estender" else c["imagem"]
        return nome if existe(nome) else None

    inicio_de, t = {}, 0
    for c in cenas:
        inicio_de[c["n"]] = t
        t += int(c.get("segundos", 0))

    # ---------- cabeçalho ----------
    fichas = [f'<li><i class=proporcao style="aspect-ratio:{larg}/{alt}"></i>{e(formato)}</li>']
    fichas += [f"<li>{e(proj[k])}</li>" for k in ("estilo", "idioma", "musica", "legendas") if proj.get(k)]
    fichas.append(f"<li>download em {e(proj.get('download', '720p'))}</li>")

    # ---------- quem aparece e onde (antes de tudo o que é cena) ----------
    pers = personagens_do_projeto(proj)
    nomes = {str(p.get("nome")) for p in pers}

    def usos(nome):
        return [c["n"] for c in cenas if nome in list(c.get("referencias", [])) + list(c.get("imagens_extra", []))]

    def figura(nome, titulo, linhas, classe=""):
        img = (f'<a href="{url(nome)}" target="_blank" rel="noopener"><img src="{url(nome)}" alt="{e(titulo)}"></a>'
               if existe(nome) else '<div class="quadro vazio"><p>{}</p></div>'.format(
                   "Imagem ainda não gerada" if classe == "gerar" else "Arquivo não encontrado"))
        texto = "".join(f"<span>{e(x)}</span>" for x in linhas if x)
        return (f'<figure class="{classe}">{img}<figcaption><b>{e(titulo)}</b>{texto}'
                f"<small>{e(nome)}</small></figcaption></figure>")

    figuras = []
    for p in pers:
        onde = _lista_cenas(usos(p["imagem"]))
        origem = "Imagem gerada para o vídeo, 0 créditos" if p["gerar"] else "Foto enviada, usada como está"
        figuras.append(figura(p["imagem"], p.get("nome"), [origem, f"Aparece {onde}" if onde else ""],
                              "gerar" if p["gerar"] else ""))
    base_continua = cenas[0]["imagem"] if continuo and (existe(cenas[0]["imagem"]) or cenas[0].get("prompt_imagem")) else ""
    if base_continua:  # no vídeo contínuo, quem aparece está na imagem da cena 1, que vale para o vídeo inteiro
        figuras.append(figura(base_continua, "Imagem do vídeo", ["Quem aparece, já no lugar",
                                                                 f"Vale para os {r['duracao']} s, sem corte"], "gerar"))
    elif not pers:  # sem "personagens": quem aparece nasce na imagem de uma cena que as outras usam de referência
        origem_cena = next((c for c in cenas if c["imagem"] and not c["segue"] and usos(c["imagem"])), None)
        if origem_cena:
            base_continua = origem_cena["imagem"]
            figuras.append(figura(origem_cena["imagem"], f"Imagem da cena {origem_cena['n']}",
                                  ["Quem aparece: confira primeiro",
                                   "Usada de referência " + _lista_cenas(usos(origem_cena["imagem"]))], "gerar"))
    enviadas = referencias_enviadas(proj)
    for ref in enviadas:
        figuras.append(figura(ref, _titulo_arquivo(ref), ["Foto enviada, usada " + _lista_cenas(usos(ref))]))
    so_ver = proj.get("fotos_do_lugar") or []
    so_ver = [so_ver] if isinstance(so_ver, str) else list(so_ver)
    so_ver = [x for x in dict.fromkeys(so_ver) if x not in enviadas and x not in {p["imagem"] for p in pers}]
    lugar_unico = _cenario(cenas[0]) if cenas and modo and len(so_ver) == 1 else ""
    for foto in so_ver:
        figuras.append(figura(foto, lugar_unico or _titulo_arquivo(foto), ["Foto do lugar que você mandou"]))
    tem_lugar = bool(enviadas or so_ver)
    quem = bool(pers or base_continua)
    titulo_refs = ("Quem aparece e onde" if quem and tem_lugar else "Quem aparece" if quem
                   else "Onde acontece" if so_ver and not enviadas else "Fotos de referência")
    bloco_refs = (f"<section class='parte refs'><header class=lado><h2>{titulo_refs}</h2>"
                  "<p>As cenas saem destas fotos. Confira antes de olhar as cenas.</p></header>"
                  f"<div class=corpo><div class=figuras>{''.join(figuras)}</div></div></section>") if figuras else ""

    # ---------- linha do tempo ----------
    dur, clipes, marcas = r["duracao"], [], []
    ultima = {"pc": -1.0, "cel": -1.0}  # a última marca da régua que ficou à vista, em fração do vídeo

    def esconde(f):
        """Marcas da régua que encostariam na anterior ou no tempo final: somem (no celular, mais delas)."""
        classes = []
        for tela, minimo, fim in (("pc", .035, .07), ("cel", .10, .13)):
            if f - ultima[tela] < minimo or 1 - f < fim:
                classes.append("sem-" + tela)
            else:
                ultima[tela] = f
        return f' class="{" ".join(classes)}"' if classes else ""

    for i, c in enumerate(cenas):
        seg = int(c.get("segundos", 0))
        img = imagem_da(c)
        classes = ["clipe"] + (["segue"] if c["segue"] == "estender" else []) + ([] if img else ["falta"])
        tr = c.get("transicao", "corte") if i < len(cenas) - 1 else None
        marca = f'<i class=emenda title="{e(tr)}">{_desenho(tr)}</i>' if tr and TRANSICOES.get(tr) else ""
        clipes.append(f'<a class="{" ".join(classes)}" href="#cena-{c["n"]}" style="width:{_pct(seg, dur)}" '
                      f'aria-label="Cena {c["n"]}, {seg} segundos"><span class=tira style="{fundo(img) if img else ""}"></span>'
                      f"<b>{c['n']}</b>{marca}</a>")
        ini = inicio_de[c["n"]]
        marcas.append(f'<span{esconde(ini / dur if dur else 0)} style="left:{_pct(ini, dur)}">{ini}</span>')
    sobrepoe = any(TRANSICOES.get(c.get("transicao", "corte")) for c in cenas[:-1])
    nota = (f"<span>cada transição sobrepõe {str(TRANSICAO_S).replace('.', ',')} s</span>" if sobrepoe else
            "<span>um vídeo só, sem corte</span>" if continuo else "")
    capitulos = ""
    if grupos and any(g["lugar"] for g in grupos):  # o nome de cada momento em cima do trecho dele
        caps = []
        for g in grupos:
            parte = sum(int(c.get("segundos", 0)) for c in g["cenas"]) / dur if dur else 0
            nome = e(g["lugar"] or g["cenas"][0].get("descricao"))
            curto = " class=minimo" if parte < .06 else " class=curto" if parte < .2 else ""
            caps.append(f'<span{curto} style="width:{100 * parte:.3f}%" title="{nome}"><span>{nome}</span></span>')
        capitulos = f'<div class=capitulos aria-hidden="true">{"".join(caps)}</div>'
    passo = 1 if dur <= 40 else 5 if dur <= 200 else 10  # um risco por segundo deixaria a régua cheia demais
    lotado = " muitos" if len(cenas) > 10 else ""
    bloco_tempo = f"""<section class="parte tempo" aria-label="Linha do tempo">
<header class=lado><p class=final><b>{e(final)}</b>duração final{nota}</p></header>
<div class=corpo>{capitulos}<div class="clipes{lotado}">{''.join(clipes)}</div>
<div class=regua style="--s:{max(dur, 1) / passo:g}">{''.join(marcas)}<span class=fim>{dur} s</span></div></div></section>"""

    # ---------- cenas ----------
    def usa_html(c):
        usa = [x for x in list(c.get("referencias", [])) + list(c.get("imagens_extra", [])) if existe(x)]
        return ("<p class=usa><span>Feita com</span>" + "".join(
            f'<img src="{url(x)}" alt="{e(x)}" title="{e(x)}">' for x in usa) + "</p>") if usa else ""

    def mesma_html(c):
        """Cena que usa uma imagem que já existe ("imagem" no projeto.json): diz de onde ela vem."""
        if not c.get("imagem_pronta"):
            return ""
        dona = next((x["n"] for x in cenas if x["imagem"] == c["imagem"] and not x.get("imagem_pronta")), None)
        return f"<p class=mesma>{f'Mesma imagem da cena {dona}' if dona else 'Usa a imagem ' + e(c['imagem'])}</p>"

    def dados(c):
        hd = "<span>1080p</span>" if c.get("baixar") == "1080p" else ""
        return (f"<p class=dados><b>Cena {c['n']}</b><span>{c.get('segundos', 0)} s</span>{hd}"
                f"<span>{_plural(c['creditos'], 'crédito', 'créditos')}</span></p>")

    def quadro_da_cena(c):
        if existe(c["imagem"]):
            return (f'<div class=quadro><a href="{url(c["imagem"])}" target="_blank" rel="noopener">'
                    f'<img src="{url(c["imagem"])}" alt="Cena {c["n"]}: {e(c.get("descricao"))}" loading="lazy"></a></div>')
        if c["segue"]:  # "quadro": começa do último quadro do vídeo anterior, que ainda não existe
            ant = cenas[c["n"] - 2]
            eco = f'<span class=eco style="{fundo(ant["imagem"])}"></span>' if existe(ant["imagem"]) else ""
            return (f"<div class='quadro vazio'>{eco}<p>Começa do quadro final do vídeo {c['n'] - 1}, "
                    "capturado depois que ele for gerado</p></div>")
        aviso = "Imagem ainda não gerada" if c.get("prompt_imagem") else "Vídeo feito só com o texto, sem imagem"
        return f"<div class='quadro vazio'><p>{aviso}</p></div>"

    if continuo:  # um vídeo só: uma imagem, um lugar, um ângulo; a fita inteira com as falas embaixo
        colunas = " ".join(f"{max(int(c.get('segundos', 0)), 1)}fr" for c in cenas)
        base_img = cenas[0]["imagem"]
        tem = existe(base_img)
        avisos, ate = [], 0
        for c in cenas[:-1]:
            ate += int(c.get("segundos", 0))
            avisos.append(f'<p class=continua style="left:{_pct(ate, dur)}">O mesmo vídeo continua na cena {c["n"] + 1}, sem corte</p>')
        fita = (f'<div class="fita{"" if tem else " falta"}">{quadro_da_cena(cenas[0])}'
                f'<span class=resto style="{fundo(base_img) if tem else ""}"></span>{"".join(avisos)}</div>')
        textos = "".join(f'<li id="cena-{c["n"]}"><div class=texto>{dados(c)}<h3>{e(c.get("descricao"))}</h3>'
                         f'{_falas_html(c.get("fala"), nomes)}{usa_html(c)}</div></li>' for c in cenas)
        lugar = next((_cenario(c) for c in cenas if _cenario(c)), "") or "O mesmo do começo ao fim"
        angulo = next((_plano(c)[0] for c in cenas if _plano(c)[0]), "") or "O mesmo do começo ao fim"
        bloco_cenas = f"""<section class="parte continuo"><header class=lado><h2>Um vídeo só, sem corte</h2>
<dl class=unico><div><dt>Lugar</dt><dd>{e(lugar)}</dd></div>
<div><dt>Ângulo</dt><dd>{CAMERA_SVG}<span>{e(angulo)}</span></dd></div>
<div><dt>Imagem</dt><dd>Uma só, para os {dur} s</dd></div></dl></header>
<div class=corpo>{fita}<ol class=falas style="--colunas:{colunas}">{textos}</ol></div></section>"""
    else:  # momentos: um por cenário, cada cena com a imagem, o ângulo, a duração, a fala e o custo
        partes, anterior = [], None
        for g in grupos:
            itens = []
            sozinha = len(g["cenas"]) == 1
            dentro = [c.get("transicao") or "corte" for c in g["cenas"][:-1]]
            for c in g["cenas"]:
                tr = c.get("transicao") or "corte"
                # dentro do momento, só a passagem que não é corte seco; a da troca de momento fica na linha entre eles
                passa = (f"<p class=passagem>{_desenho(tr)}<span>{e(tr)}</span></p>"
                         if c is not g["cenas"][-1] and tr != "corte" else "")
                repete = sozinha and not g["lugar"]  # o título do momento já é a descrição
                titulo = "" if repete else f"<h3>{e(c.get('descricao'))}</h3>"
                itens.append(f'<li id="cena-{c["n"]}"><div class=cartao>{quadro_da_cena(c)}<div class=texto>{dados(c)}'
                             f'{_angulo_html(c)}{mesma_html(c)}{titulo}{_falas_html(c.get("fala"), nomes)}{usa_html(c)}</div>'
                             f"{passa}</div></li>")
            ini = inicio_de[g["cenas"][0]["n"]]
            fim = ini + sum(int(c.get("segundos", 0)) for c in g["cenas"])
            ns = [c["n"] for c in g["cenas"]]
            quais = "C" + _lista_cenas(ns)[4 if sozinha else 5:]  # "na cena 1" → "Cena 1"; "nas cenas 1 e 2" → "Cenas 1 e 2"
            if dentro and all(x == "corte" for x in dentro):
                quais += "<span>corte seco entre elas</span>"
            planos = {}
            for c in g["cenas"]:
                p = _plano(c)[0]
                if p:
                    planos[p] = planos.get(p, 0) + 1
            lista = ("<ul class=planos>" + "".join(f"<li>{CAMERA_SVG}<span>{e(p)}</span><small>{_plural(q, 'cena', 'cenas')}</small></li>"
                                                   for p, q in planos.items()) + "</ul>"
                     if len(g["cenas"]) > 2 and len(planos) > 1 else "")
            titulo = g["lugar"] or (g["cenas"][0].get("descricao") if sozinha else "O mesmo lugar do começo ao fim")
            entrada = ""
            if anterior:
                tr = anterior.get("transicao") or "corte"
                entrada = (f'<p class=entrada title="Passagem da cena {anterior["n"]} para a {ns[0]}">'
                           f"{_desenho(tr)}<span>{e(tr)}</span></p>")
            anterior = g["cenas"][-1]
            partes.append(f'<section class="parte momento">{entrada}<header class=lado><h2>{e(titulo)}</h2>'
                          f"<p class=quando><b>{ini}–{fim} s</b>{quais}</p>{lista}</header>"
                          f"<div class=corpo><ol class=\"cenas{' sozinha' if sozinha else ''}\">{''.join(itens)}</ol></div></section>")
        bloco_cenas = f"<div class=momentos>{''.join(partes)}</div>"

    # ---------- créditos ----------
    total, saldo, falta = r["total"], r["saldo"], r["falta"]
    escala = max(total, saldo or 0)
    barras, gasto = [], 0
    for c in cenas:
        if not c["creditos"]:
            continue
        pago = 100 if saldo is None else max(0, min(100, 100 * (saldo - gasto) / c["creditos"]))
        barras.append(f'<li style="width:{_pct(c["creditos"], escala)}"><span><em>Cena </em>{c["n"]}</span><b>{c["creditos"]}</b>'
                      f'<i style="--pago:{pago:.2f}%"></i></li>')
        gasto += c["creditos"]
    if saldo is not None and saldo > total:
        barras.append(f'<li class=sobra style="width:{_pct(saldo - total, escala)}"><span>sobram</span>'
                      f"<b>{saldo - total}</b><i></i></li>")
    ponteiro = saidas = ""
    if falta:
        lado = "esq" if saldo < escala / 2 else "dir"
        ponteiro = f'<p class="ponteiro {lado}" style="--ate:{_pct(saldo, escala)}"><span>seu saldo paga até aqui</span></p>'
        saidas = ("<div class=saidas><h3>Saldo: {0} créditos. Faltam {1}. Dá para:</h3><ul>"
                  "<li>gerar agora todas as imagens (0 créditos) e só os vídeos que o saldo paga</li>"
                  "<li>encurtar cenas</li><li>esperar os créditos renovarem</li></ul></div>").format(saldo, falta)
    muitas = "muitas lotada" if len(barras) > 10 else "muitas" if len(barras) > 6 else ""
    n_img = sum(1 for c in cenas if not c["segue"] and not c.get("imagem_pronta"))
    bloco_creditos = (f"<section class='parte creditos'><header class=lado><h2>Créditos</h2></header><div class=corpo>"
                      f"<ol class='barra {muitas}'>{''.join(barras)}</ol>{ponteiro}"
                      f"<p class=gratis>{_plural(n_img, 'imagem', 'imagens')}: 0 créditos. "
                      f"Vídeos: {_plural(total, 'crédito', 'créditos')}.</p>{saidas}</div></section>")

    # ---------- prompts (recolhidos) ----------
    def prompt(titulo, conteudo):
        return (f"<div class=prompt><div><h3>{titulo}</h3><button type=button class=copiar>Copiar</button></div>"
                f"<pre>{e(conteudo)}</pre></div>") if conteudo else ""

    linhas = [f"<details><summary><b>{e(p.get('nome'))}</b><span>Personagem</span></summary><div class=par>"
              f"{prompt('Prompt da imagem', p.get('prompt_imagem'))}</div><p class=arquivos>{e(p['imagem'])}</p></details>"
              for p in pers if p["gerar"]]
    for c in cenas:
        txt = _texto_da_imagem(proj, c)
        da_imagem = f"<div class=prompt><div><h3>Imagem</h3></div><p>{e(txt)}</p></div>" if c["segue"] else prompt("Prompt da imagem", txt)
        arquivos = [c["imagem"]] if c["imagem"] else []
        if c.get("prompt_video"):
            arquivos.append(c["video"] + " em 720p" + (" + 1080p" if c.get("baixar") == "1080p" else ""))
        if c.get("referencias"):
            arquivos.append("ref. " + ", ".join(c["referencias"]))
        linhas.append(f"<details><summary><b>Cena {c['n']}</b><span>{e(c.get('descricao'))}</span></summary><div class=par>"
                      f"{da_imagem}{prompt('Prompt do vídeo', prompt_do_video(proj, c))}</div>"
                      f"<p class=arquivos>{'<br>'.join(e(a) for a in arquivos)}</p></details>")
    bloco_prompts = (f"<section class='parte prompts'><header class=lado><h2>Prompts enviados ao Flow</h2></header>"
                     f"<div class=corpo>{''.join(linhas)}</div></section>")

    # ---------- a pergunta, sempre à vista ----------
    contas = [("total de créditos", total, "")]
    if saldo is not None:
        contas += [("saldo", saldo, ""), ("faltam", falta, "falta") if falta else ("sobram", saldo - total, "")]
    contas = "".join(f"<div class='{k}'><dt>{n}</dt><dd>{v}</dd></div>" for n, v, k in contas)
    cartao_larg = {"9:16": 280, "1:1": 400, "16:9": 560}.get(formato, 280)
    fita_larg = round(300 * larg / alt)  # a fita do vídeo contínuo tem 300 px de altura: a imagem grande fica no topo
    col_min = {"9:16": 296, "1:1": 350, "16:9": 480}.get(formato, 296)
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Storyboard · {e(proj.get('titulo'))}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..700&family=Great+Vibes&display=swap">
<style>:root{{--prop:{larg}/{alt};--razao:{larg / alt:.5f};--quadro:{fita_larg}px;--cartao:{cartao_larg}px;--col:{col_min}px}}{CSS_STORYBOARD}</style></head>
<body class="f{larg}x{alt}"><header class=tarja>{_assinatura_html(e)}</header>
<main><div class=topo><h1>{e(proj.get('titulo'))}</h1><ul class=fichas>{''.join(fichas)}</ul></div>
{bloco_refs}
{bloco_tempo}
{bloco_cenas}
{bloco_creditos}
{bloco_prompts}</main>
<aside class=pedido aria-label="O que preciso de você agora"><div><div class=pergunta><p>{e(pergunta)}</p><small>Responda na conversa com o Claude.</small></div>
<dl>{contas}</dl></div></aside>
<script>{JS_STORYBOARD}</script></body></html>"""


CSS_STORYBOARD = """
:root{--mesa:#e9eef0;--papel:#fbfcfc;--tinta:#14272f;--nevoa:#4f626b;--risco:#c3ced2;--lapis:#ffd23f;--falta:#8f1d12;
 --gut:64px;--lado:232px;--entre:48px}
*{box-sizing:border-box}html{scroll-behavior:smooth;-webkit-text-size-adjust:100%}
body{margin:0;background:var(--mesa);color:var(--tinta);font:400 16px/1.5 Archivo,system-ui,"Segoe UI",sans-serif}
h1,h2,h3,p,ol,ul,dl,dd,figure,blockquote{margin:0;padding:0}ol,ul{list-style:none}
a{color:inherit}
a:focus-visible,summary:focus-visible,button:focus-visible{outline:3px solid var(--tinta);outline-offset:3px}
main{max-width:1440px;margin:0 auto;padding:32px var(--gut) 72px}

.tarja{background:var(--tinta);height:48px;display:flex;align-items:center;justify-content:flex-end;gap:12px;padding:0 var(--gut)}
.assinatura,.assinatura .por{color:#fff;font:400 25px/1 "Great Vibes","Segoe Script","Brush Script MT",cursive}
.insta{display:flex}.insta svg{width:17px;height:17px}

h1{font-size:clamp(25px,2.9vw,40px);font-weight:600;font-stretch:116%;line-height:1.12;letter-spacing:-.015em;max-width:44ch;text-wrap:balance}
.fichas{display:flex;flex-wrap:wrap;gap:4px 24px;margin-top:14px;color:var(--nevoa)}
.fichas li{display:flex;align-items:center;gap:8px}
.proporcao{height:18px;border:2px solid var(--tinta);border-radius:3px}.f16x9 .proporcao{height:13px}.f1x1 .proporcao{height:15px}

/* cada parte da página: o índice à esquerda, o conteúdo à direita */
.parte{display:grid;grid-template-columns:var(--lado) minmax(0,1fr);column-gap:var(--entre);margin-top:72px}
.lado h2{font-size:22px;font-weight:600;font-stretch:112%;line-height:1.2;text-wrap:balance}
.lado>p{margin-top:8px;color:var(--nevoa);font-size:15px;line-height:1.45;max-width:30ch}
.corpo{min-width:0}
.cam{flex:none;width:19px;height:13px;color:var(--tinta)}

/* quem aparece e onde */
.refs{margin-top:40px;padding:28px 0 32px;background:var(--papel);box-shadow:0 0 0 100vmax var(--papel);clip-path:inset(0 -100vmax)}
.figuras{display:flex;flex-wrap:wrap;gap:28px 24px;align-items:flex-start}
.figuras figure{display:flex;flex-direction:column;max-width:100%}
.figuras figure>a{display:block}
.figuras img{display:block;height:340px;max-width:100%;object-fit:cover;border-radius:8px;background:var(--mesa)}
.figuras .vazio{height:340px;aspect-ratio:var(--prop);border-radius:8px}
.figuras figcaption{margin-top:12px;max-width:min(100%,30ch);font-size:14px;line-height:1.4;color:var(--nevoa);overflow-wrap:anywhere}
.figuras figcaption b{display:block;color:var(--tinta);font-size:17px;font-weight:600;line-height:1.3;margin-bottom:2px}
.figuras figcaption span,.figuras figcaption small{display:block}.figuras figcaption small{margin-top:4px;font-size:12.5px;opacity:.85}

/* linha do tempo */
.tempo{margin-top:48px;align-items:start}
.final{color:var(--nevoa);font-size:14px;line-height:1.35}
.final b{display:block;color:var(--tinta);font-size:40px;font-weight:600;font-stretch:108%;line-height:1;margin-bottom:8px;white-space:nowrap}
.final span{display:block}
.capitulos{display:flex;align-items:flex-end;margin-bottom:8px;font-size:14px;font-weight:600;line-height:1.2}
.capitulos>span{min-width:0;padding:0 8px;border-left:2px solid var(--tinta)}
.capitulos>span>span{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;overflow-wrap:anywhere}
.capitulos .minimo>span{visibility:hidden}
.clipes{display:flex;height:76px}
.clipe{position:relative;display:block;color:#fff;text-decoration:none;padding-right:3px}
.clipe:last-child{padding-right:0}
.tira{display:block;height:100%;background:#8fa1a9 0 30%/auto 100% repeat-x;border-radius:6px}
.clipe:hover .tira{filter:brightness(1.12)}
.clipe b{position:absolute;left:6px;bottom:6px;min-width:22px;padding:0 6px;border-radius:4px;background:var(--tinta);font-size:14px;line-height:22px;text-align:center}
.clipe:has(+.segue){padding-right:0}.clipe:has(+.segue) .tira{border-radius:6px 0 0 6px}
.segue .tira{border-radius:0 6px 6px 0}.segue:has(+.segue) .tira{border-radius:0}
.falta .tira,.fita.falta .resto{background:repeating-linear-gradient(135deg,#fff 0 7px,#d3dcdf 7px 14px)}
.emenda{position:absolute;z-index:1;right:-15px;top:8px;width:34px;height:26px;display:grid;place-items:center;background:var(--papel);color:var(--tinta);border-radius:5px}
.emenda svg{width:25px}
.regua{position:relative;height:30px;margin-top:6px;font-size:13px;font-variant-numeric:tabular-nums;color:var(--nevoa);
 background-image:linear-gradient(90deg,var(--nevoa) 1px,transparent 1px);background-size:calc((100% - 1px)/var(--s)) 6px;background-repeat:repeat-x}
.regua span{position:absolute;top:9px;translate:-50% 0}.regua span:first-child{translate:none}.regua .fim{right:0;translate:none}
.regua .sem-pc{display:none}
.clipes.muitos .clipe b{left:4px;padding:0 4px;min-width:0}

/* momentos (vários cenários) */
.momento{position:relative;margin-top:64px;padding-top:22px;border-top:2px solid var(--tinta)}
.entrada{position:absolute;top:-1px;left:calc(var(--lado) + var(--entre) - 12px);translate:0 -50%;display:flex;align-items:center;gap:8px;
 padding:0 12px;background:var(--mesa);font-size:13.5px;line-height:1;color:var(--nevoa)}
.entrada svg{width:34px;color:var(--tinta)}
.tempo+.momentos .momento:first-child{margin-top:56px}
.momento .lado{align-self:start;position:sticky;top:20px}
.momento h2{font-size:28px;font-stretch:114%;line-height:1.12;letter-spacing:-.01em}
.quando{margin-top:10px;font-size:15px;color:var(--nevoa);font-variant-numeric:tabular-nums}
.quando b{display:block;color:var(--tinta);font-size:17px;font-weight:600}.quando span{display:block}
.planos{margin-top:22px;display:grid;gap:10px;font-size:14.5px;line-height:1.3}
.planos li{display:grid;grid-template-columns:auto minmax(0,1fr);column-gap:9px;align-items:start}
.planos .cam{margin-top:2px}.planos small{grid-column:2;font-size:13px;color:var(--nevoa)}
.cenas{margin-right:calc(var(--gut)*-1);display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,var(--col)),1fr));row-gap:48px}
.cenas>li{container-type:inline-size;scroll-margin-top:24px}
.cenas.sozinha{grid-template-columns:minmax(0,1fr)}.sozinha .texto{max-width:60ch}
.cartao{display:grid;grid-template-columns:minmax(0,1fr) var(--gut);row-gap:16px}
.quadro{position:relative;aspect-ratio:var(--prop);border-radius:8px;overflow:hidden;background:var(--papel)}
.quadro>a{display:block;height:100%}
.quadro img{width:100%;height:100%;object-fit:cover;display:block}
.vazio{display:grid;place-items:center;padding:24px;text-align:center;color:var(--nevoa);
 --c:var(--nevoa);background:
 linear-gradient(var(--c) 0 0) 14px 14px/26px 2px,linear-gradient(var(--c) 0 0) 14px 14px/2px 26px,
 linear-gradient(var(--c) 0 0) calc(100% - 14px) 14px/26px 2px,linear-gradient(var(--c) 0 0) calc(100% - 14px) 14px/2px 26px,
 linear-gradient(var(--c) 0 0) 14px calc(100% - 14px)/26px 2px,linear-gradient(var(--c) 0 0) 14px calc(100% - 14px)/2px 26px,
 linear-gradient(var(--c) 0 0) calc(100% - 14px) calc(100% - 14px)/26px 2px,linear-gradient(var(--c) 0 0) calc(100% - 14px) calc(100% - 14px)/2px 26px,
 var(--papel);background-repeat:no-repeat}
.vazio p{position:relative;max-width:19ch;font-size:16px;font-weight:500;line-height:1.35;color:var(--tinta)}
.eco{position:absolute;inset:0;background-size:cover;opacity:.22;filter:grayscale(1)}
.passagem{grid-column:2;grid-row:1;align-self:center;display:grid;justify-items:center;gap:6px;text-align:center;font-size:12.5px;font-stretch:88%;line-height:1.2;color:var(--nevoa)}
.passagem svg{width:40px;color:var(--tinta)}.passagem span{max-width:58px}
.texto{grid-column:1;min-width:0}
.dados{display:flex;flex-wrap:wrap;gap:0 14px;font-variant-numeric:tabular-nums;color:var(--nevoa);font-size:15px}
.dados b{color:var(--tinta);margin-right:auto;font-weight:700}
.angulo{display:flex;align-items:baseline;gap:8px;margin-top:6px;font-size:15.5px;font-weight:500;line-height:1.35}
.angulo .cam{transform:translateY(1px)}.angulo.do-prompt{font-weight:400;color:var(--nevoa)}
.texto h3{margin-top:6px;font-size:15px;font-weight:400;line-height:1.45;color:var(--nevoa)}
.mesma{margin-top:4px;font-size:14px;color:var(--nevoa)}
blockquote{margin-top:12px;font-size:18px;font-weight:500;line-height:1.4;text-indent:-.42em;text-wrap:pretty}
.dialogo{margin-top:4px}.dialogo .quem{margin-top:12px;font-size:13.5px;font-weight:600;color:var(--nevoa)}
.dialogo blockquote{margin-top:1px;font-size:17px}
.semfala{margin-top:12px;color:var(--nevoa)}
.usa{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-top:14px;font-size:14px;color:var(--nevoa)}.usa span{margin-right:4px}
.usa img{width:40px;height:40px;object-fit:cover;object-position:50% 20%;border-radius:5px}
@container (min-width:560px){.f9x16 .cartao,.f1x1 .cartao{grid-template-columns:min(var(--cartao),50%) minmax(0,1fr) var(--gut);column-gap:28px}
 .f9x16 .cartao .texto,.f1x1 .cartao .texto{grid-column:2;grid-row:1;align-self:start}.f9x16 .cartao .passagem,.f1x1 .cartao .passagem{grid-column:3}
 .cartao blockquote{font-size:19px}}

/* vídeo contínuo */
.continuo{margin-top:56px}
.continuo .lado h2{font-size:28px;font-stretch:114%;line-height:1.12}
.unico{margin-top:18px;display:grid;gap:14px}
.unico dt{font-size:13.5px;color:var(--nevoa)}
.unico dd{display:flex;align-items:baseline;gap:8px;font-size:17px;font-weight:500;line-height:1.3}
.unico .cam{transform:translateY(1px)}
.fita{position:relative;display:flex;border-radius:8px;overflow:hidden;background:var(--papel)}
.fita .quadro{flex:0 0 var(--quadro);border-radius:0}
.resto{flex:1;background:0 0/auto 100% repeat-x;position:relative}
.resto::after{content:"";position:absolute;inset:0;background:linear-gradient(90deg,rgba(233,238,240,.3),rgba(233,238,240,.82))}
.fita.falta .resto::after{content:none}
.continua{position:absolute;top:24px;max-width:24ch;padding:10px 14px;border-radius:0 6px 6px 0;background:var(--tinta);color:#fff;font-weight:500;line-height:1.3}
.falas{display:grid;grid-template-columns:var(--colunas);margin-top:20px}
.falas>li{padding-right:48px;scroll-margin-top:24px}.falas .dados b{margin-right:8px}.falas blockquote{max-width:52ch;font-size:19px}

/* créditos */
.barra{display:flex}
.barra li{position:relative;padding-right:3px;min-width:0;white-space:nowrap}.barra li:last-child{padding-right:0}
.barra span{display:block;overflow:hidden;font-size:14px;line-height:1.3;color:var(--nevoa)}
.barra em{font-style:normal}
.barra b{display:block;font-size:20px;font-weight:600;line-height:1.3;font-variant-numeric:tabular-nums}
.barra i{display:block;height:26px;margin-top:6px;border-radius:4px;background:linear-gradient(90deg,var(--tinta) var(--pago,100%),transparent 0),repeating-linear-gradient(135deg,#fff 0 6px,#bccacf 6px 12px)}
.barra .sobra i{background:var(--papel)}
.barra.muitas b{font-size:16px}.barra.lotada em{display:none}
.ponteiro{position:relative;height:34px;font-size:14px;font-weight:600}
.ponteiro::before{content:"";position:absolute;left:calc(var(--ate) - 1px);top:-32px;width:3px;height:60px;background:var(--falta)}
.ponteiro span{position:absolute;top:8px;color:var(--falta);white-space:nowrap}
.ponteiro.esq span{left:calc(var(--ate) + 10px)}.ponteiro.dir span{right:calc(100% - var(--ate) + 10px)}
.gratis{margin-top:12px;color:var(--nevoa)}
.saidas{margin-top:28px}.saidas h3{font-size:17px;font-weight:600;margin-bottom:12px}
.saidas ul{display:grid;grid-template-columns:repeat(3,1fr);gap:20px}
.saidas li{padding-top:12px;border-top:2px solid var(--tinta);line-height:1.4}

/* prompts */
details{border-top:1px solid var(--risco)}details:last-child{border-bottom:1px solid var(--risco)}
summary{display:flex;align-items:baseline;gap:16px;padding:16px 4px;cursor:pointer;list-style:none}
summary::-webkit-details-marker{display:none}
summary b{flex:none;min-width:72px;font-weight:600}summary span{color:var(--nevoa);min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
summary::after{content:"";flex:none;margin-left:auto;width:9px;height:9px;border:solid var(--tinta);border-width:0 2px 2px 0;rotate:45deg;translate:-4px -3px}
details[open] summary::after{rotate:225deg;translate:-4px 2px}summary:hover span{color:var(--tinta)}
.par{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:24px;padding:4px 0 12px}
.prompt{min-width:0}.prompt>div{display:flex;align-items:center;justify-content:space-between;min-height:36px;margin-bottom:8px}
.prompt h3{font-size:15px;font-weight:600}
pre{margin:0;padding:18px 20px;border-radius:8px;background:var(--papel);font:400 14px/1.55 Archivo,system-ui,"Segoe UI",sans-serif;white-space:pre-wrap;overflow-wrap:anywhere}
.copiar{font:600 14px/1 Archivo,system-ui,sans-serif;color:var(--tinta);background:none;border:1.5px solid var(--tinta);border-radius:6px;padding:9px 14px;cursor:pointer}
.copiar:hover,.copiar.feito{background:var(--tinta);color:#fff}
.arquivos{padding-bottom:20px;font-size:14px;color:var(--nevoa);overflow-wrap:anywhere}

.pedido{position:sticky;bottom:0;z-index:5;background:var(--lapis)}
.pedido>div{max-width:1440px;margin:0 auto;padding:16px var(--gut);display:flex;align-items:center;justify-content:space-between;gap:20px 56px}
.pergunta p{font-size:21px;font-weight:600;line-height:1.28;max-width:60ch;text-wrap:pretty}.pergunta small{display:block;margin-top:3px;font-size:14px}
.pedido dl{flex:none;display:flex;align-items:flex-end;gap:26px;font-variant-numeric:tabular-nums}
.pedido dl>div{display:flex;flex-direction:column}.pedido dt{font-size:14px;line-height:1.2}
.pedido dd{font-size:32px;font-weight:600;font-stretch:108%;line-height:1.05}.pedido .falta{color:var(--falta)}

@media(max-width:1100px){:root{--gut:40px}
 .parte{display:block}.lado{margin-bottom:22px}.lado>p{max-width:60ch}
 .momento .lado{position:static}.entrada{left:0;padding-left:0}.planos{display:flex;flex-wrap:wrap;gap:8px 22px}.planos li{display:flex;align-items:baseline;gap:8px}
 .planos small::before{content:"("}.planos small::after{content:")"}
 .tempo .lado{margin-bottom:14px}.final{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 10px}.final b{font-size:32px;margin:0}
 .unico{grid-template-columns:repeat(3,auto);justify-content:start;column-gap:40px}
 .cenas{margin-right:0}.passagem svg{width:32px}.saidas ul{grid-template-columns:1fr;gap:14px}}
@media(max-width:720px){:root{--gut:16px}
 main{padding-top:26px;padding-bottom:48px}.parte{margin-top:52px}
 .tarja{height:44px}.fichas{font-size:15px;gap:2px 16px}
 .refs{margin-top:28px;padding:22px 0 24px}.figuras{gap:20px 14px}
 .figuras img,.figuras .vazio{height:210px}.figuras figure{max-width:calc(50% - 7px)}.figuras img{width:100%}
 .figuras figcaption{font-size:13.5px}.figuras figcaption b{font-size:15.5px}
 .tempo{margin-top:40px}.clipes{height:64px}.emenda{width:26px;height:22px;right:-11px;top:6px}.emenda svg{width:19px}
 .capitulos{font-size:13px}.capitulos .curto>span{visibility:hidden}
 .clipes.muitos .clipe b{display:none}.regua .sem-cel{display:none}
 .momento{margin-top:48px;padding-top:18px}.momento h2,.continuo .lado h2{font-size:24px}
 .cenas{row-gap:28px}
 .cartao{grid-template-columns:minmax(0,1fr);row-gap:14px}
 .f9x16 .cartao{grid-template-columns:43% minmax(0,1fr);column-gap:14px}
 .f9x16 .cartao .texto{grid-column:2;grid-row:1}
 .cartao .passagem{grid-column:1/-1;grid-row:auto;display:flex;justify-content:center;align-items:center;gap:10px;font-size:14px;font-stretch:100%;padding-top:10px;border-top:1px solid var(--risco)}
 .passagem span{max-width:none}.passagem svg{width:28px}
 .cartao blockquote,.dialogo blockquote{font-size:16px}.dados{font-size:14px;gap:0 10px}.angulo{font-size:14.5px}
 .texto h3{font-size:14px}.dialogo .quem{font-size:12.5px;margin-top:9px}.usa img{width:34px;height:34px}
 .unico{grid-template-columns:1fr;gap:10px}
 .fita .quadro{flex-basis:38%}.f1x1 .fita .quadro{flex-basis:50%}.f16x9 .fita .quadro{flex-basis:70%}.fita{flex-wrap:wrap}.continua{position:static;flex:1 0 100%;max-width:none;padding:10px 14px;border-radius:0;font-size:15px}.continua~.continua{display:none}
 .falas{grid-template-columns:1fr;row-gap:32px}.falas>li{padding:0}.falas .dados b{margin-right:auto}.falas blockquote{font-size:17px}
 .falas>li+li{padding-top:22px;border-top:2px solid var(--tinta)}
 .cenas .vazio{aspect-ratio:var(--prop)}.cenas .vazio p{font-size:14px}
 .muitas em{display:none}
 .barra span{font-size:12.5px;font-stretch:85%}.barra b{font-size:17px}.barra.muitas b{font-size:13px;font-stretch:80%}.barra.muitas span{font-size:11.5px}
 summary span{white-space:normal}pre{padding:14px}
 .pedido>div{display:block;padding:12px 16px 14px}.pergunta p{font-size:16.5px}.pergunta small{font-size:13px;margin-top:2px}
 .pedido dl{margin-top:8px;gap:18px;align-items:baseline}.pedido dl>div{flex-direction:row;align-items:baseline;gap:6px}.pedido dd{font-size:22px}
}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
@media print{.pedido{position:static}.momento .lado{position:static}}
"""

JS_STORYBOARD = """
document.addEventListener('click', async ev => {
  const b = ev.target.closest('.copiar'); if (!b) return;
  const pre = b.closest('.prompt').querySelector('pre');
  let ok = true;
  try { await navigator.clipboard.writeText(pre.textContent); }
  catch { const s = getSelection(); s.selectAllChildren(pre); ok = document.execCommand('copy'); if (ok) s.removeAllRanges(); }
  b.textContent = ok ? 'Copiado' : 'Selecionado: use Ctrl+C'; b.classList.add('feito');
  setTimeout(() => { b.textContent = 'Copiar'; b.classList.remove('feito'); }, 1800);
});
"""

ASSINATURA = "criado por Wanessa Celys"  # na tarja do alto da página, à direita, em todo storyboard, letra manuscrita
INSTAGRAM = ""  # link do Instagram da autora; a assinatura vira link quando preenchido


ICONE_INSTAGRAM = ('<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" aria-hidden="true">'
                   '<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/>'
                   '<circle cx="17.5" cy="6.5" r="1" fill="#fff" stroke="none"/></svg>')


def _assinatura_html(e):
    """Assinatura manuscrita, pequena e branca; com INSTAGRAM, um ícone discreto ao lado leva ao perfil."""
    por, _, nome = ASSINATURA.partition(" por ")
    texto = f"<span class=assinatura><span class=por>{e(por)} por</span> {e(nome)}</span>"
    if not INSTAGRAM:
        return texto
    return (f'{texto}<a class=insta href="{e(INSTAGRAM)}" target="_blank" rel="noopener" '
            f'title="Instagram" aria-label="Instagram">{ICONE_INSTAGRAM}</a>')


def storyboard(arquivo, etapa=None, abrir=False):
    arquivo = Path(arquivo)
    proj = json.loads(arquivo.read_text(encoding="utf-8"))
    saida = arquivo.with_name("storyboard.html")
    saida.write_text(html_storyboard(proj, arquivo.parent), encoding="utf-8")
    print(f"Storyboard: {saida}")
    if etapa:
        itens = itens_do_projeto(proj, etapa)
        destino = arquivo.with_name(f"itens_{etapa}.json")
        destino.write_text(json.dumps(itens, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Itens do lote ({etapa}): {destino}")
    if abrir:
        if sys.platform == "win32":
            os.startfile(str(saida.resolve()))  # o webbrowser não abriu no Windows (visto em 18/11/2026)
        else:
            import webbrowser
            webbrowser.open(saida.resolve().as_uri())


TIPOS_DO_LOTE = ("imagem", "video")


def _dentro_da_pasta(base, caminho):
    raiz = Path(base).resolve()
    alvo = (raiz / caminho).resolve()
    if alvo != raiz and raiz not in alvo.parents:
        sys.exit(f"Caminho fora da pasta do lote: {caminho}. Use só caminhos dentro de {raiz}. Nada foi gerado.")
    return alvo


def validar_lote(itens, base):
    """Antes de planejar ou gastar: só tipos conhecidos e só caminhos dentro da pasta do JSON."""
    for i in itens:
        if i.get("tipo") not in TIPOS_DO_LOTE:
            sys.exit(f"Item com tipo inválido ({i.get('tipo')!r}): use \"imagem\" ou \"video\". Nada foi gerado.")
        _dentro_da_pasta(base, i["saida"])
        for r in i.get("referencias", []) + i.get("imagens", []) + [i[k] for k in ("imagem", "estender") if i.get(k)]:
            _dentro_da_pasta(base, r)


def plano_do_lote(itens, base):
    """Itens ainda não gerados (a saída não existe) e o custo em créditos dos vídeos. Item já gerado que só
    falta baixar (marcador) não conta de novo."""
    validar_lote(itens, base)
    faltam = [i for i in itens if not (Path(base) / i["saida"]).exists()]
    custo = 0
    for i in faltam:
        if i["tipo"] != "video":
            continue
        if ler_marcador(Path(base) / i["saida"]):
            continue
        segundos = int(i["segundos"])
        custo += custo_video(segundos)
        if i.get("baixar") == "1080p":
            custo += custo_1080p(segundos)
    return faltam, custo


def imagens_do_item(i):
    """As imagens que o item do lote precisa encontrar na pasta."""
    if i["tipo"] == "imagem":
        return list(i.get("referencias", []))
    return list(i.get("imagens") or ([i["imagem"]] if i.get("imagem") else []))


def lote(arquivo, confirmo=False, maximo_total=None):
    """Gera tudo o que está em `arquivo` (JSON: lista de {tipo, prompt, saida, imagem(ns), referencias, segundos, formato}).
    Caminhos relativos são relativos à pasta do JSON. Pula o que já existe e para na primeira falha."""
    arquivo = Path(arquivo)
    base = arquivo.parent
    faltam, custo = plano_do_lote(json.loads(arquivo.read_text(encoding="utf-8")), base)
    if not faltam:
        print("Nada para gerar: todas as saídas já existem.")
        return
    videos = [i for i in faltam if i["tipo"] == "video"]
    print(f"{len(faltam)} itens ({len(videos)} vídeos, {custo} créditos no total).")
    if videos:
        if not confirmo:
            sys.exit("Gasto não confirmado. Rode de novo com --confirmo depois de a pessoa aprovar o custo.")
        if maximo_total is not None and custo > maximo_total:
            sys.exit(f"O lote custa {custo}, acima do combinado ({maximo_total}). Nada foi gasto.")
    feitos = []
    for i in faltam:
        nome = i["saida"]
        try:
            faltando = [x for x in imagens_do_item(i) if not (base / x).exists()]
            if faltando:
                dica = (f'. Tire o quadro final do vídeo anterior: python flow.py quadro "{base / (faltando[0][:-8] + ".mp4")}"'
                        if faltando[0].endswith("_fim.jpg") else "")
                sys.exit(f"falta a imagem {', '.join(faltando)}{dica}. Este item não gastou nada")
            formato = formato_padrao(i.get("formato"))
            if i["tipo"] == "imagem":
                gerar_imagem(i["prompt"], base / nome, [base / r for r in i.get("referencias", [])], formato)
            elif i.get("estender"):
                anterior = i["estender"]
                if anterior in feitos:
                    sys.exit(f"confira {anterior} inteiro antes de continuar dele (python flow.py quadro "
                             f'"{base / anterior}" --inteiro, e o som até o fim). Está bom: rode o mesmo lote de novo, sem '
                             "pedir outro ok do custo. Saiu errado: guarde-o em descartados/ e combine com a pessoa antes de refazer. Este item não gastou nada")
                estender(base / anterior, i["prompt"], base / nome, int(i["segundos"]), True, maximo=i.get("max"))
            elif i["tipo"] == "video":
                imgs = i.get("imagens") or ([i["imagem"]] if i.get("imagem") else [])
                gerar_video(i["prompt"], [base / x for x in imgs], base / nome, int(i["segundos"]), True,
                            maximo=i.get("max"), formato=formato, baixar=i.get("baixar"))
            feitos.append(nome)
        except SystemExit as e:
            ficou = [x["saida"] for x in faltam if x["saida"] not in feitos]
            sys.exit(f"Parou em {nome}: {e}. Prontos: {feitos or 'nenhum'}. Faltam: {ficou}.")
    print(f"Lote pronto: {feitos}")


PLAYWRIGHT_MINIMO = (1, 45)  # ControlOrMeta (atalho que vale no Windows, no Linux e no Mac)


def versao_ok(texto, minima=PLAYWRIGHT_MINIMO):
    """"1.60.0" >= (1, 45)? Versão que não dá para ler conta como velha."""
    partes = re.findall(r"\d+", texto or "")[:2]
    return len(partes) == 2 and tuple(int(x) for x in partes) >= minima


def verificar():
    """Confere o que a instalação precisa e diz o que falta, em linguagem simples."""
    ok = True
    instalar = "python -m pip install -U playwright imageio-ffmpeg (no Mac e no Linux, python3; veja o README)"
    try:
        from importlib.metadata import version
        v = version("playwright")
        if versao_ok(v):
            print(f"OK  Playwright {v}.")
        else:
            ok = False
            print(f"ATUALIZE  Playwright {v}: o robô precisa da {'.'.join(map(str, PLAYWRIGHT_MINIMO))} ou mais nova. "
                  f"Rode: {instalar}")
    except Exception:
        ok = False
        print(f"FALTA  Playwright. Instale com: {instalar}. Não precisa baixar navegador.")
    try:
        print(f"OK  Chrome: {achar_chrome()}")
    except SystemExit as e:
        ok = False
        print(f"FALTA  {e}")
    try:
        print(f"OK  ffmpeg (para estender, conferir e juntar vídeos): {achar_ffmpeg()}")
    except SystemExit:
        ok = False
        print(f"FALTA  ffmpeg, que o robô usa para estender, conferir e juntar vídeos. Instale com: {instalar}")
    logadas = contas_com_login()
    if logadas:
        print(f"OK  Conta(s) com perfil criado: {logadas} (o login é conferido ao abrir o Flow). Pasta: {CONFIG}")
    else:
        ok = False
        print("FALTA  Conta conectada. Rode: python flow.py login (entre na sua conta Google na janela que abrir).")
    sys.exit(0 if ok else 1)


def _argumentos(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="flow.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verificar")
    s = sub.add_parser("login")
    s.add_argument("conta", nargs="?", type=int, default=1)
    sub.add_parser("saldo")
    s = sub.add_parser("mapear")
    s.add_argument("arquivo", nargs="?")
    for nome in ("imagem", "video"):
        s = sub.add_parser(nome)
        s.add_argument("--prompt")
        s.add_argument("--prompt-arquivo")
        s.add_argument("--saida", required=True)
        s.add_argument("--formato")
        if nome == "imagem":
            s.add_argument("--ref", action="append", default=[])
        else:
            s.add_argument("--imagem", action="append", default=[])
            s.add_argument("--baixar", choices=("720p", "1080p"))
            s.add_argument("--segundos", type=int, required=True)
            s.add_argument("--confirmo", action="store_true")
            s.add_argument("--max", type=int)
            s.add_argument("--frames", action="store_true")
    sub.add_parser("fechar")
    s = sub.add_parser("opcoes")
    s.add_argument("segundos", type=int)
    s.add_argument("--1080p", dest="hd", action="store_true")
    s = sub.add_parser("gastos")
    s.add_argument("--dias", type=int)
    s = sub.add_parser("storyboard")
    s.add_argument("projeto")
    s.add_argument("--itens", choices=("personagens", "imagens", "videos"))
    s.add_argument("--abrir", action="store_true")
    s = sub.add_parser("juntar")
    s.add_argument("entradas", nargs="+")
    s.add_argument("--saida", required=True)
    s.add_argument("--transicao", default="corte",
                   help="uma para todas ou uma por junção (corte,esmaecer-preto,...): corte, suave, esmaecer-preto, "
                        "esmaecer-branco, deslizar-esquerda, deslizar-direita, aproximar, afastar")
    s.add_argument("--musica")
    s.add_argument("--depoimento", action="store_true",
                   help="corte seco, vídeo 2 com zoom de 1.2, sem o trecho parado antes da fala e com o volume igualado")
    s.add_argument("--zoom", type=float, help="aproxima os vídeos 2, 4, ... (ex.: 1.2)")
    s.add_argument("--volume-musica", type=float, default=0.15)
    s.add_argument("--formato")
    s = sub.add_parser("ampliar")
    s.add_argument("midia", help="o vídeo baixado (com o <video>.flow.json ao lado, que diz a conta) ou o link da "
                                 "página dele no Flow")
    s.add_argument("--saida", required=True)
    s.add_argument("--confirmo", action="store_true")
    s.add_argument("--max", type=int)
    s = sub.add_parser("preferencias")
    for campo in OPCOES_PREF:
        s.add_argument(f"--{campo}", help=" ou ".join(OPCOES_PREF[campo]))
    s = sub.add_parser("quadro")
    s.add_argument("video")
    s.add_argument("--em", type=float)
    s.add_argument("--inteiro", action="store_true", help="um quadro por segundo do vídeo todo, para conferir")
    s.add_argument("--saida")
    s = sub.add_parser("estender")
    s.add_argument("video")
    s.add_argument("--prompt")
    s.add_argument("--prompt-arquivo")
    s.add_argument("--saida", required=True)
    s.add_argument("--segundos", type=int, required=True)
    s.add_argument("--link", help="página do vídeo no Flow, se não houver <video>.flow.json")
    s.add_argument("--confirmo", action="store_true")
    s.add_argument("--max", type=int)
    s.add_argument("--ensaio", action="store_true", help="confere tudo e para antes de gerar; 0 créditos")
    s = sub.add_parser("lote")
    s.add_argument("arquivo")
    s.add_argument("--confirmo", action="store_true")
    s.add_argument("--max", type=int)
    return ap.parse_args(argv)


def _saida_utf8():
    """No Windows o terminal usa cp1252: acentos saem errados e "→" quebra o comando. Força UTF-8."""
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv=None):
    _saida_utf8()
    a = _argumentos(sys.argv[1:] if argv is None else argv)
    if a.cmd == "verificar":
        verificar()
    elif a.cmd == "login":
        login(a.conta)
    elif a.cmd == "saldo":
        saldo()
    elif a.cmd == "mapear":
        mapear(a.arquivo)
    elif a.cmd == "preferencias":
        novas = {c: getattr(a, c) for c in OPCOES_PREF if getattr(a, c)}
        if novas:
            salvar_preferencias(novas)
        prefs = ler_preferencias()
        print(json.dumps(prefs, ensure_ascii=False, indent=2) if prefs else
              "Sem preferências salvas. Faça as perguntas iniciais (SKILL.md): plano da conta Google (pago ou gratuito), "
              "formato, resolução de download e se usa mais de uma conta. Salve com: python flow.py preferencias "
              "--plano gratuito --formato 9:16 --download 720p")
    elif a.cmd == "imagem":
        print(f"Imagem salva em {gerar_imagem(_ler_prompt(a.prompt, a.prompt_arquivo), a.saida, a.ref, formato_padrao(a.formato))}")
    elif a.cmd == "video":
        destino = gerar_video(_ler_prompt(a.prompt, a.prompt_arquivo), a.imagem, a.saida, a.segundos, a.confirmo, a.max,
                              "frames" if a.frames else "elementos", formato_padrao(a.formato), a.baixar)
        print(f"Clipe salvo em {destino}")
    elif a.cmd == "opcoes":
        print(texto_opcoes(a.segundos, a.hd))
    elif a.cmd == "gastos":
        mostrar_gastos(a.dias)
    elif a.cmd == "storyboard":
        storyboard(a.projeto, a.itens, a.abrir)
    elif a.cmd == "juntar":
        juntar(a.entradas, a.saida, a.transicao, a.musica, a.volume_musica, a.formato, a.depoimento, a.zoom)
    elif a.cmd == "fechar":
        for n in contas_com_login():
            usar(n)
            _fechar_chrome_da_conta()
        print("Janela(s) do robô fechada(s). O login continua salvo.")
    elif a.cmd == "ampliar":
        ampliar(a.midia, a.saida, a.confirmo, a.max)
    elif a.cmd == "quadro":
        conferir_inteiro(a.video) if a.inteiro else quadro(a.video, a.em, a.saida)
    elif a.cmd == "estender":
        estender(a.video, _ler_prompt(a.prompt, a.prompt_arquivo), a.saida, a.segundos, a.confirmo, a.max, a.link, a.ensaio)
    elif a.cmd == "lote":
        lote(a.arquivo, a.confirmo, a.max)


if __name__ == "__main__":
    main()
