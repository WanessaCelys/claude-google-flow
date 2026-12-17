"""Gera imagens e vídeos no Google Flow (flow.google.com) controlando o Chrome por Playwright, sem o Claude
clicar na tela passo a passo (um comando por geração, bem menos tokens). Serve a qualquer projeto: o pedido
(prompt) e os arquivos vêm de quem chama; este script não conhece roteiro nem estilo.

  python flow.py verificar                          # confere Python, Playwright, Chrome e login
  python flow.py login [2|3]                        # abre o Chrome da conta; a pessoa entra uma vez e deixa aberto
  python flow.py saldo                              # saldo de cada conta com login
  python flow.py mapear [arquivo]                   # lista os botões da tela (para ajustar SELETORES se o Flow mudar)
  python flow.py preferencias [--formato 9:16] [--download 720p]
  python flow.py imagem --prompt-arquivo p.txt --saida img.jpg [--ref a.jpg --ref b.jpg] [--formato 9:16]
  python flow.py video  --prompt-arquivo p.txt [--imagem img.jpg] --saida clipe.mp4 --segundos 8 --confirmo [--max N]
                        [--formato 9:16] [--baixar 1080p]   # sem --imagem: so texto; gera sempre em 720p
  python flow.py juntar cena01.mp4@0-6 cena02.mp4 --saida final.mp4 [--transicao suave] [--musica m.mp3]   # sem crédito
  python flow.py storyboard projeto.json [--itens imagens|videos] [--abrir]   # página para aprovar + itens do lote
  python flow.py opcoes 30 [--1080p]                 # jeitos de dividir um vídeo de 30 s em clipes, com o custo
  python flow.py gastos [--dias 7]                  # quanto já gastou, por tipo e por conta (registro local)
  python flow.py fechar                             # fecha a janela do robô quando terminar (o login continua salvo)
  python flow.py ampliar <link do vídeo no Flow> --saida clipe_1080p.mp4 --confirmo   # 1080p de um vídeo já gerado
  python flow.py lote itens.json [--confirmo] [--max N]   # várias gerações; pula as que já existem

Imagem: Nano Banana (sem gasto de crédito). Vídeo: gasta crédito, então exige --confirmo.
Omni 1.2 Flash, de 3 a 15 s: 3 créditos por segundo até 10 s (8 s = 24, 10 s = 30) e 6 por segundo extra de 11 a 15 s
(15 s = 60; só planos pagos). O Omni 1.1 saiu do Flow em 5/12/2026.
Vídeo é gerado sempre em 720p (o tamanho original do Flow). 1080p é opcional, no download (--baixar 1080p; sem custo até 10 s, só planos pagos).
Duração fora da tabela de custos: o script lê o preço que o próprio Flow mostra e só gera se couber no --max.
A pessoa faz o login; o Claude nunca digita senha. Variáveis: FLOW_HOME (pasta de perfis), FLOW_CHROME, FLOW_CONTAS.
"""
import hashlib
import json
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
    """FLOW_CONTAS=1 (ou "1,3") limita às contas que a pessoa liberou no dia."""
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
}
AGENTE = re.compile(r"^Agente( do Flow)?$")  # era "Agente" até nov/2026
COMANDOS_DIRETOS = {"image": "/image", "video": "/video"}  # layout novo: gera direto, sem o agente
PROIBIDOS = ("Fazer upgrade", "Adicionar créditos")  # nunca clicar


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
        sys.exit(f"Saldo {saldo} créditos, a cena custa {custo}. Nada foi gasto: use a API do Veo ou espere renovar.")
    return saldo - custo


# ---------- navegador ----------

def padrao_perfil(perfil):
    """Expressão que acha, na linha de comando de um processo, exatamente este perfil (não o -2, -3...)."""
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
    padrao = padrao_perfil(conta(ATUAL)["perfil"]).replace("'", "''")
    if sys.platform != "win32":
        subprocess.run(["pkill", "-f", "--", padrao], capture_output=True)
        time.sleep(3)
        return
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


def _limpar_caixa(pg):
    """A caixa do comando é um editor ProseMirror (não é a busca do topo)."""
    caixa = pg.locator(".ProseMirror[contenteditable=true]").last
    caixa.click()
    pg.keyboard.press("Control+A")
    pg.keyboard.press("Delete")
    return caixa


def _fim_da_caixa(pg):
    """Cursor no fim da caixa do comando, sem clicar (o clique pode cair em cima de uma imagem marcada)."""
    pg.locator(".ProseMirror[contenteditable=true]").last.focus()
    pg.keyboard.press("Control+End")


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
DIFERENCA_MINIMA = 4  # média 0–255 numa miniatura 24x24: abaixo disso é a mesma imagem (só recomprimida)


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
    pendente = conferir_marcador(ler_marcador(destino), destino)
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
            sys.exit("A geração não apareceu na grade a tempo (falhou ou demorou). Confira no Flow antes de tentar de novo.")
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


def login(n=1):
    usar(n)
    _abrir_chrome()
    print("Entre na sua conta Google na janela do Chrome que abriu. Deixe a janela aberta.")


def mapear(saida=None):
    """Lista os botões da tela. Não depende de nenhum filtro ou menu: serve justamente para quando o Flow mudou."""
    from playwright.sync_api import sync_playwright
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
            if baixar == "1080p":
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
        if baixar == "1080p":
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
    """1080p de um vídeo que já está no Flow (o link da página dele). Até 10 s não tem custo; acima disso gasta
    crédito e precisa de `maximo`, o teto aprovado pela pessoa. Exige `confirmo`."""
    if not confirmo:
        sys.exit("Gasto não confirmado. Rode de novo com --confirmo depois de a pessoa aprovar o custo.")
    if not str(midia).startswith("https://flow.google.com/"):
        sys.exit("O link precisa ser da página do vídeo no Flow (https://flow.google.com/...). Nada foi gasto.")
    _nao_sobrescrever(saida)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx, pg = _abrir(p)
        _ir_ao_projeto(pg)
        conferir_gasto(_saldo(pg), maximo or 0)
        _ir_a_midia(pg, url=midia)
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
        sys.exit("Para juntar vídeos falta o ffmpeg. Instale com: pip install imageio-ffmpeg")


def ler_info_ffmpeg(texto):
    """(duração em segundos, tem áudio?) a partir do que o `ffmpeg -i arquivo` escreve."""
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", texto or "")
    if not m:
        sys.exit("Não consegui ler a duração do vídeo.")
    duracao = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return round(duracao, 3), bool(re.search(r"Stream #.*: Audio:", texto))


def _info_do_video(ffmpeg, arquivo):
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(arquivo)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return ler_info_ffmpeg(r.stderr)


def comando_juntar(ffmpeg, entradas, saida, duracoes, com_audio, transicao="corte", musica=None,
                   volume_musica=0.15, formato="9:16"):
    """Monta o comando do ffmpeg: todos os clipes no mesmo tamanho e ritmo (30 q/s), na ordem, com corte seco
    ou transição suave; clipe sem som ganha silêncio; música opcional em loop, baixa, por baixo das falas."""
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
        partes.append(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                      f"setsar=1,fps=30,format=yuv420p[v{i}]")
        if a:
            partes.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo[a{i}]")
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
                partes.append(f"[c{i}]settb=1/30{vo}")  # o concat muda a base de tempo; o xfade exige 1/30 dos dois lados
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


def juntar(entradas, saida, transicao="corte", musica=None, volume_musica=0.15, formato=None):
    """Une os clipes na ordem dada num único vídeo. Roda no computador da pessoa; não gasta crédito."""
    _nao_sobrescrever(saida)
    for e in [ler_trecho(x)[0] for x in entradas] + ([musica] if musica else []):
        if not Path(e).exists():
            sys.exit(f"Não achei {e}.")
    ffmpeg = achar_ffmpeg()
    infos = []
    for e in entradas:
        arquivo, inicio, fim = ler_trecho(e)
        duracao, audio = _info_do_video(ffmpeg, arquivo)
        if inicio is not None:
            if fim > duracao + 0.05:
                sys.exit(f"{arquivo} tem {duracao:.1f} s; o trecho pedido vai até {fim:g} s.")
            duracao = fim - inicio
        infos.append((duracao, audio))
    cmd = comando_juntar(ffmpeg, entradas, saida, [d for d, _ in infos], [a for _, a in infos], transicao,
                         musica, volume_musica, formato_padrao(formato))
    Path(saida).parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not Path(saida).exists():
        Path(saida).unlink(missing_ok=True)  # não deixa arquivo final quebrado
        ultima = (r.stderr or "erro desconhecido").strip().splitlines()[-1]
        sys.exit(f"O ffmpeg não conseguiu juntar: {ultima}")
    total = sum(d for d, _ in infos) - TRANSICAO_S * sum(1 for t in lista_de_transicoes(transicao, len(entradas)) if t != "corte")
    print(f"Vídeo final: {saida} ({len(entradas)} clipes, {total:.1f} s)")
    return Path(saida)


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
        linhas.append(f"  {i}. {partes} = {total} s → {o['creditos']} créditos{extra}{aviso}")
    linhas.append("De 3 a 10 s, cada segundo custa 3 créditos: dividir em mais clipes só aumenta os cortes. "
                  "De 11 a 15 s, cada segundo extra custa 6 e só existe nos planos pagos.")
    if com_1080p:
        linhas.append("O download em 1080p só existe nos planos pagos e não tem custo em clipes de até 10 s.")
    if total > DURACAO_RECOMENDADA:
        linhas.append(f"Não há limite de duração, mas o recomendado é até {DURACAO_RECOMENDADA} s (1 minuto): "
                      "mais longo custa mais e prende menos a atenção.")
    return "\n".join(linhas)


# ---------- storyboard (página visual para aprovar) e itens do lote, a partir de projeto.json ----------

def _nome_cena(n, ext):
    return f"cena{n:02d}.{ext}"


def resumo_do_projeto(proj):
    """Custos por cena (vídeo + 1080p), total, duração e quanto falta do saldo."""
    cenas, total, duracao = [], 0, 0
    for n, c in enumerate(proj["cenas"], 1):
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
        cenas.append({**c, "n": n, "creditos": cred, "imagem": _nome_cena(n, "jpg"), "video": _nome_cena(n, "mp4")})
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


def prompt_final(proj, c, campo):
    """O prompt da pessoa, exatamente como está; com "sem_alteracao", acrescenta no fim a frase que pede para
    usar só as imagens enviadas como referência (se ela já não estiver lá)."""
    texto = (c.get(campo) or "").rstrip()
    if texto and sem_alteracao(proj, c) and SEM_ALTERACAO not in texto:
        texto = texto + chr(10) * 2 + SEM_ALTERACAO
    return texto


CENA_GERADA = re.compile(r"(^|/)cena\d+\.(jpe?g|png|mp4)$", re.I)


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
    for c in resumo_do_projeto(proj)["cenas"]:
        if etapa == "imagens" and c.get("prompt_imagem"):
            itens.append({"tipo": "imagem", "prompt": prompt_final(proj, c, "prompt_imagem"), "saida": c["imagem"],
                          "referencias": list(c.get("referencias", [])), "formato": fmt})
        elif etapa == "videos" and c.get("prompt_video"):
            item = {"tipo": "video", "prompt": prompt_final(proj, c, "prompt_video"), "saida": c["video"], "segundos": int(c["segundos"]),
                    "formato": fmt}
            if c.get("prompt_imagem"):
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


def html_storyboard(proj, pasta):
    """Página do storyboard: cabeçalho, tabela resumo com créditos, aviso de saldo, cada cena com a imagem
    (quando já existe), os prompts e a transição, e a pergunta da etapa."""
    import html as H
    e = lambda t: H.escape(str(t or ""))
    r = resumo_do_projeto(proj)
    pasta = Path(pasta)
    tem_imagens = any((pasta / c["imagem"]).exists() for c in r["cenas"])
    linhas = "".join(
        f"<tr><td>{c['n']}</td><td>{e(c.get('descricao'))}</td><td class=num>{c.get('segundos', 0)} s</td>"
        f"<td>{e(c['imagem'])}{' (ref. ' + e(', '.join(c.get('referencias', []))) + ')' if c.get('referencias') else ''}</td>"
        f"<td>{e(c['video']) + ' · 720p' + (' + 1080p' if c.get('baixar') == '1080p' else '') if c.get('prompt_video') else '-'}</td>"
        f"<td>{e(c.get('transicao', '') if c['n'] < len(r['cenas']) else 'fim')}</td>"
        f"<td class=num>0 + {c['creditos']}</td></tr>" for c in r["cenas"])
    blocos = []
    pers = personagens_do_projeto(proj)
    falta_retrato = [p for p in pers if p["gerar"] and not (pasta / p["imagem"]).exists()]
    cartoes = []
    for p in pers:
        img = (f'<img src="{e(p["imagem"])}" alt="{e(p.get("nome"))}">' if (pasta / p["imagem"]).exists()
               else '<div class=vazio>imagem ainda não gerada</div>')
        origem = ("<p>Imagem enviada: usada como está.</p>" if not p["gerar"]
                  else f"<h3>Prompt da imagem</h3><pre>{e(p.get('prompt_imagem'))}</pre>")
        cartoes.append(f"""<article class=personagem>{img}<h2>Personagem · {e(p.get('nome'))}</h2>
<small>{e(p['imagem'])} · 0 créditos</small>{origem}</article>""")
    for ref in referencias_enviadas(proj):
        img = (f'<img src="{e(ref)}" alt="{e(ref)}">' if (pasta / ref).exists()
               else '<div class=vazio>arquivo não encontrado</div>')
        cartoes.append(f"<article class=personagem>{img}<h2>{e(Path(ref).stem)}</h2><small>{e(ref)}</small></article>")
    if cartoes:  # num bloco só, no topo, um ao lado do outro, com fundo diferente das cenas
        blocos.append('<section class=personagens><p class=rotulo>Imagens de referência · personagens, cenário, '
                      f'produto, logo</p><div class=linha>{"".join(cartoes)}</div></section>')
    for c in r["cenas"]:
        img = (f'<img src="{e(c["imagem"])}" alt="cena {c["n"]}">' if (pasta / c["imagem"]).exists()
               else '<div class=vazio>imagem ainda não gerada</div>')
        extras = [x for x in list(c.get("referencias", [])) + list(c.get("imagens_extra", [])) if (pasta / x).exists()]
        if extras:
            img += ('<p class=refs>Referências</p><div class=miniaturas>'
                    + "".join(f'<figure><img src="{e(x)}" alt="{e(x)}"><figcaption>{e(x)}</figcaption></figure>' for x in extras)
                    + "</div>")
        fala = f'<p><b>Fala:</b> “{e(c["fala"])}”</p>' if c.get("fala") else ""
        blocos.append(f"""<section class=cena><div class=quadro>{img}</div><div class=texto>
<h2>Cena {c['n']} · {e(c.get('descricao'))} <small>{c.get('segundos', 0)} s · {c['creditos']} créditos</small></h2>{fala}
<p><b>Transição para a próxima:</b> {e(c.get('transicao', '-') if c['n'] < len(r['cenas']) else 'fim do vídeo')}</p>
<h3>Prompt da imagem</h3><pre>{e(prompt_final(proj, c, 'prompt_imagem'))}</pre>
<h3>Prompt do vídeo</h3><pre>{e(prompt_final(proj, c, 'prompt_video'))}</pre></div></section>""")
    if r["saldo"] is None:
        saldo = ""
    elif r["falta"]:
        saldo = (f"<div class=aviso><b>Saldo: {r['saldo']} créditos. Faltam {r['falta']}.</b> Dá para gerar agora todas as "
                 "imagens (0 créditos) e só os vídeos que o saldo paga, encurtar cenas, ou esperar os créditos renovarem.</div>")
    else:
        saldo = f"<div class=ok><b>Saldo: {r['saldo']} créditos → sobram {r['saldo'] - r['total']}.</b></div>"
    n_img = len(r["cenas"])
    if falta_retrato:
        nomes = ", ".join(str(p.get("nome")) for p in falta_retrato)
        pergunta_retrato = f"Posso gerar primeiro a imagem de {nomes} (0 créditos), para você aprovar a aparência antes das cenas?"
    pergunta = pergunta_retrato if falta_retrato else (f"Aprova as {n_img} imagens? Se sim, os vídeos custam {r['total']} créditos (mostro de novo antes de gerar)."
                if tem_imagens else f"Posso gerar as {n_img} imagens (0 créditos)?")
    prefs = " · ".join(e(proj.get(k)) for k in ("estilo", "idioma", "musica", "legendas") if proj.get(k))
    regua = _regua_html(r["cenas"], e)
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Storyboard · {e(proj.get('titulo'))}</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Great+Vibes&display=swap"><style>
:root{{--fundo:#f6f5f2;--cartao:#fff;--texto:#1f1d1a;--suave:#6b665e;--linha:#e3dfd7;--destaque:#b4531f}}
body{{margin:0;background:var(--fundo);color:var(--texto);font:16px/1.55 system-ui,"Segoe UI",sans-serif}}
main{{max-width:1000px;margin:0 auto;padding:72px 16px 64px}}
.tarja{{position:fixed;top:0;left:0;right:0;z-index:10;height:44px;background:#2b2b2b;display:flex;align-items:center;justify-content:flex-end;gap:10px;padding:0 18px}}
.insta{{display:flex;opacity:.7}}.insta:hover{{opacity:1}}.insta svg{{width:16px;height:16px}}
.assinatura{{color:#fff;font:400 20px/1 "Great Vibes","Segoe Script","Brush Script MT",cursive;text-decoration:none}}
.assinatura .por{{font:300 10px/1 system-ui,"Segoe UI",sans-serif;letter-spacing:.14em;text-transform:uppercase;opacity:.75;margin-right:4px;vertical-align:middle}}
h1{{font-size:24px;margin:0 0 4px;text-transform:uppercase;letter-spacing:.04em}}.sub{{color:var(--suave);margin:0 0 20px}}
table{{width:100%;border-collapse:collapse;background:var(--cartao);border:1px solid var(--linha)}}
th,td{{text-align:left;padding:9px 11px;border-bottom:1px solid var(--linha);font-size:14px;vertical-align:top}}
th{{background:#efece6;font-size:12px;text-transform:uppercase;color:var(--suave)}}tr.t td{{font-weight:700}}.num{{white-space:nowrap}}
.aviso{{margin:18px 0;padding:12px 14px;background:#fff4e5;border-left:4px solid #e8a33d;border-radius:6px}}
.ok{{margin:18px 0;padding:12px 14px;background:#ecf8ef;border-left:4px solid #2f9e57;border-radius:6px}}
.regua{{display:flex;gap:2px;margin:6px 0 4px;height:58px}}.regua .seg{{display:flex;flex-direction:column;justify-content:center;padding:0 8px;color:#431407;border-radius:6px;font-size:12px;line-height:1.3;overflow:hidden;white-space:nowrap}}
.regua .seg b{{font-size:13px}}.reguaeixo{{display:flex;justify-content:space-between;color:var(--suave);font-size:12px;margin-bottom:6px}}
.transicoes{{color:var(--suave);font-size:12px;margin:0 0 18px}}.duracao{{font-weight:700;color:var(--texto)}}
.personagens{{margin-top:20px;padding:16px;border-radius:10px;background:rgba(250,190,140,.8)}}
.personagens .rotulo{{margin:0 0 10px;font-weight:700;color:#1f1d1a}}.personagens .linha{{display:flex;flex-wrap:wrap;gap:12px}}
.personagem{{flex:0 1 220px;background:var(--cartao);border-radius:8px;padding:10px}}.personagem img,.personagem .vazio{{width:100%;border-radius:6px;display:block}}
.personagem h2{{font-size:16px;margin:8px 0 0}}.personagem small{{color:var(--suave);font-size:12px}}.personagem pre{{font-size:11.5px}}.cena{{display:flex;gap:20px;background:var(--cartao);border:1px solid var(--linha);border-radius:10px;padding:16px;margin-top:20px}}
.quadro{{flex:0 0 220px}}.quadro img{{width:220px;border-radius:8px;display:block}}
.vazio{{width:220px;aspect-ratio:9/16;border:2px dashed var(--linha);border-radius:8px;display:flex;align-items:center;justify-content:center;color:var(--suave);font-size:13px;text-align:center}}
.refs{{font-size:12px;text-transform:uppercase;color:var(--suave);margin:10px 0 4px}}
.miniaturas{{display:flex;flex-wrap:wrap;gap:6px;width:220px}}.miniaturas figure{{margin:0;width:68px}}
.miniaturas img{{width:68px;height:68px;object-fit:cover;border-radius:6px}}.miniaturas figcaption{{font-size:10px;color:var(--suave);word-break:break-all}}
.texto{{flex:1;min-width:0}}h2{{font-size:17px;margin:0 0 6px}}h2 small{{color:var(--suave);font-weight:400}}
h3{{font-size:12px;text-transform:uppercase;color:var(--suave);margin:12px 0 4px}}
pre{{background:#f1efea;border:1px solid var(--linha);border-radius:8px;padding:10px;white-space:pre-wrap;font:12.5px/1.5 Consolas,monospace;margin:0}}
.pergunta{{margin-top:28px;padding:16px;border:2px solid var(--destaque);border-radius:10px;font-weight:600;background:var(--cartao)}}
@media(max-width:700px){{.cena{{flex-direction:column}}th:nth-child(4),td:nth-child(4){{display:none}}}}
</style></head><body><header class=tarja>{_assinatura_html(e)}</header><main>
<h1>Storyboard: {e(proj.get('titulo'))}</h1>
<p class=sub>{e(proj.get('formato', '9:16'))} · {r['duracao']} s · {prefs} · download em {e(proj.get('download', '720p'))}</p>
{regua}
<table><thead><tr><th>#</th><th>Cena</th><th>Dur.</th><th>Imagem</th><th>Vídeo</th><th>Transição</th><th>Créditos</th></tr></thead>
<tbody>{linhas}<tr class=t><td></td><td>Total</td><td class=num>{r['duracao']} s</td><td>{n_img} imagens: 0</td><td></td><td></td><td class=num>{r['total']}</td></tr></tbody></table>
{saldo}{''.join(blocos)}<div class=pergunta>{e(pergunta)}</div></main></body></html>"""


ASSINATURA = "criado por Wanessa Celys"  # fixa no canto de cima, à direita, em todo storyboard, letra manuscrita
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

CORES_REGUA = ("#d97757", "#e8a68a", "#c15f3c", "#f0c4b0", "#cc6b49", "#e39a7f")  # tons de laranja da paleta do Claude


def _cor_do_texto(fundo):
    """Texto branco em laranja escuro, escuro em laranja claro (para ler bem)."""
    r, g, b = (int(fundo[i:i + 2], 16) for i in (1, 3, 5))
    return "#fff" if (0.299 * r + 0.587 * g + 0.114 * b) < 150 else "#3d1a0c"


def _regua_html(cenas, e):
    """Barra de tempo: cada cena com largura proporcional aos segundos, o início e o fim de cada uma,
    as transições entre elas e a duração final (cada transição que não é corte sobrepõe 0,4 s)."""
    if not cenas:
        return ""
    inicio, segs = 0, []
    for i, c in enumerate(cenas):
        d = int(c.get("segundos", 0))
        cor = CORES_REGUA[i % len(CORES_REGUA)]
        segs.append(f'<div class="seg" style="flex:{max(d, 1)};background:{cor};color:{_cor_do_texto(cor)}">'
                    f'<b>Cena {c["n"]}</b><span>{inicio}–{inicio + d} s</span></div>')
        inicio += d
    trans = [c.get("transicao", "corte") for c in cenas[:-1]]
    final = inicio - TRANSICAO_S * sum(1 for t in trans if t != "corte")
    juncoes = " · ".join(f"{c['n']}→{c['n'] + 1}: {e(t)}" for c, t in zip(cenas, trans)) or "uma cena só"
    final_txt = f"{final:.1f}".replace(".", ",").replace(",0", "") if final != int(final) else str(int(final))
    return (f'<div class="regua">{"".join(segs)}</div>'
            f'<div class="reguaeixo"><span>0 s</span><span>{inicio} s</span></div>'
            f'<p class="transicoes">Transições: {juncoes} · <span class="duracao">Duração final: {final_txt} s</span></p>')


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
        for r in i.get("referencias", []) + i.get("imagens", []) + ([i["imagem"]] if i.get("imagem") else []):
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
            formato = formato_padrao(i.get("formato"))
            if i["tipo"] == "imagem":
                gerar_imagem(i["prompt"], base / nome, [base / r for r in i.get("referencias", [])], formato)
            elif i["tipo"] == "video":
                imgs = i.get("imagens") or ([i["imagem"]] if i.get("imagem") else [])
                gerar_video(i["prompt"], [base / x for x in imgs], base / nome, int(i["segundos"]), True,
                            maximo=i.get("max"), formato=formato, baixar=i.get("baixar"))
            feitos.append(nome)
        except SystemExit as e:
            ficou = [x["saida"] for x in faltam if x["saida"] not in feitos]
            sys.exit(f"Parou em {nome}: {e}. Prontos: {feitos or 'nenhum'}. Faltam: {ficou}.")
    print(f"Lote pronto: {feitos}")


def verificar():
    """Confere o que a instalação precisa e diz o que falta, em linguagem simples."""
    ok = True
    try:
        import playwright  # noqa: F401
        print("OK  Playwright instalado.")
    except ImportError:
        ok = False
        print("FALTA  Playwright. Instale com: pip install playwright (não precisa baixar navegador).")
    try:
        print(f"OK  Chrome: {achar_chrome()}")
    except SystemExit as e:
        ok = False
        print(f"FALTA  {e}")
    try:
        import imageio_ffmpeg  # noqa: F401
        print("OK  ffmpeg para juntar vídeos (imageio-ffmpeg).")
    except ImportError:
        if shutil.which("ffmpeg"):
            print("OK  ffmpeg para juntar vídeos (do sistema).")
        else:
            print("OPCIONAL  ffmpeg, só para juntar vídeos: pip install imageio-ffmpeg")
    logadas = contas_com_login()
    if logadas:
        print(f"OK  Conta(s) com login salvo: {logadas}. Pasta: {CONFIG}")
    else:
        ok = False
        print("FALTA  Login. Rode: python flow.py login (entre na sua conta Google na janela que abrir).")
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
    s.add_argument("--volume-musica", type=float, default=0.15)
    s.add_argument("--formato")
    s = sub.add_parser("ampliar")
    s.add_argument("midia")
    s.add_argument("--saida", required=True)
    s.add_argument("--confirmo", action="store_true")
    s.add_argument("--max", type=int)
    s = sub.add_parser("preferencias")
    for campo in OPCOES_PREF:
        s.add_argument(f"--{campo}")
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
              "Sem preferências salvas. Faça as perguntas iniciais (SKILL.md) e salve com: python flow.py preferencias --formato 9:16 --download 720p")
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
        juntar(a.entradas, a.saida, a.transicao, a.musica, a.volume_musica, a.formato)
    elif a.cmd == "fechar":
        for n in contas_com_login():
            usar(n)
            _fechar_chrome_da_conta()
        print("Janela(s) do robô fechada(s). O login continua salvo.")
    elif a.cmd == "ampliar":
        ampliar(a.midia, a.saida, a.confirmo, a.max)
    elif a.cmd == "lote":
        lote(a.arquivo, a.confirmo, a.max)


if __name__ == "__main__":
    main()
