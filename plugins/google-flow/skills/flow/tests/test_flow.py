"""Testes do núcleo da skill flow (só lógica pura: nada abre o Chrome nem gasta crédito)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import flow as F  # noqa: E402


@pytest.fixture(autouse=True)
def sem_navegador(monkeypatch, tmp_path):
    """Nenhum teste pode abrir o Chrome nem usar a pasta real de login: se algum código chegar
    até o navegador, o teste falha na hora (sem gerar nada, sem gastar crédito)."""
    def proibido(*a, **k):
        raise AssertionError("o teste tentou abrir o Chrome")
    monkeypatch.setattr(F, "_abrir", proibido)
    monkeypatch.setattr(F, "_abrir_chrome", proibido)
    monkeypatch.setattr(F, "CONFIG", tmp_path / "flow-config")


def test_custo_do_omni_1_2_por_segundo():
    """Lido no menu do Flow em 17/12/2026: 3 créditos por segundo até 10 s e 6 por segundo extra até 15 s."""
    lido = {3: 9, 4: 12, 5: 15, 6: 18, 7: 21, 8: 24, 9: 27, 10: 30, 11: 36, 12: 42, 13: 48, 14: 54, 15: 60}
    assert {s: F.custo_video(s) for s in lido} == lido


def test_duracao_que_o_omni_nao_faz_para_sem_gastar():
    for segundos in (2, 16):
        with pytest.raises(SystemExit) as e:
            F.custo_video(segundos)
        assert str(segundos) in str(e.value) and "3 a 15 s" in str(e.value)


def test_omni_1_1_nao_existe_mais(monkeypatch):
    monkeypatch.setenv("FLOW_OMNI", "1.1")  # variável antiga: ignorada
    F.opcoes_video(8)
    assert F.SELETORES["omni"] == "Omni 1.2 Flash" and F.custo_video(8) == 24


def test_opcoes_de_video_levam_formato_e_barra():
    for segundos in (4, 10, 15):
        assert F.opcoes_video(segundos, formato="16:9")[-2] == "duracao_barra"
    assert F.SELETORES["formato"] == "16:9"


# ---------- tela do Flow de dezembro/2026 ----------

def test_formato_que_o_flow_nao_oferece_para_antes_de_abrir_o_chrome():
    F.conferir_formato("image", "21:9")
    F.conferir_formato("video", "9:16")
    with pytest.raises(SystemExit) as e:
        F.gerar_video("p", [], "nao_existe.mp4", 8, confirmo=True, formato="1:1")
    assert "16:9" in str(e.value) and "9:16" in str(e.value)
    with pytest.raises(SystemExit):
        F.gerar_imagem("p", "nao_existe.jpg", formato="7:3")


def test_passo_da_barra_respeita_o_limite_da_conta():
    assert F.passo_da_barra(3, 7) == 0 and F.passo_da_barra(10, 7) == 7 and F.passo_da_barra(15, 12) == 12
    with pytest.raises(SystemExit) as e:  # conta gratuita: a barra vai só até 10 s
        F.passo_da_barra(12, 7)
    assert "até 10 s" in str(e.value) and "Nada foi gerado" in str(e.value)


def test_modo_direto_dispensa_as_abas():
    opcoes = F.opcoes_video(8)
    assert F.opcoes_do_menu(opcoes, direto=False) == opcoes
    assert F.opcoes_do_menu(opcoes, direto=True) == ["formato", "omni", "resolucao", "duracao_barra", "x1"]


def test_link_da_imagem_em_tamanho_original():
    assert F.link_original("https://flow.google.com/asb/ABC=s512-rw") == "https://flow.google.com/asb/ABC=s0"
    assert F.link_original("https://flow.google.com/asb/ABC=s1600-rw") == "https://flow.google.com/asb/ABC=s0"
    assert F.link_original("https://flow.google.com/asb/ABC") == "https://flow.google.com/asb/ABC=s0"


def test_trava_de_gasto():
    with pytest.raises(SystemExit):
        F.conferir_gasto(saldo=7, custo=15)
    with pytest.raises(SystemExit):
        F.conferir_gasto(saldo=None, custo=15)
    assert F.conferir_gasto(saldo=52, custo=15) == 37


def test_video_sem_confirmacao_nao_gasta():
    with pytest.raises(SystemExit) as e:
        F.gerar_video("p", ["i.jpg"], "s.mp4", 8, confirmo=False)
    assert "--confirmo" in str(e.value)


def test_plano_do_lote_pula_o_que_existe_e_soma_so_videos(tmp_path):
    (tmp_path / "pronta.jpg").write_bytes(b"x")
    itens = [
        {"tipo": "imagem", "prompt": "a", "saida": "pronta.jpg"},
        {"tipo": "imagem", "prompt": "b", "saida": "nova.jpg"},
        {"tipo": "video", "prompt": "c", "saida": "c.mp4", "imagem": "nova.jpg", "segundos": 8},
        {"tipo": "video", "prompt": "d", "saida": "d.mp4", "imagem": "nova.jpg", "segundos": 15},
    ]
    faltam, custo = F.plano_do_lote(itens, tmp_path)
    assert [i["saida"] for i in faltam] == ["nova.jpg", "c.mp4", "d.mp4"]
    assert custo == 24 + 60


def test_lote_de_video_exige_confirmacao(tmp_path):
    arq = tmp_path / "itens.json"
    arq.write_text(json.dumps([{"tipo": "video", "prompt": "p", "saida": "v.mp4", "imagem": "i.jpg", "segundos": 8}]))
    with pytest.raises(SystemExit) as e:
        F.lote(arq, confirmo=False)
    assert "--confirmo" in str(e.value)


def test_lote_acima_do_limite_nao_gasta(tmp_path):
    arq = tmp_path / "itens.json"
    arq.write_text(json.dumps([{"tipo": "video", "prompt": "p", "saida": "v.mp4", "imagem": "i.jpg", "segundos": 15}]))
    with pytest.raises(SystemExit) as e:
        F.lote(arq, confirmo=True, maximo_total=20)
    assert "60" in str(e.value)


def test_pasta_de_perfis_pela_variavel(monkeypatch, tmp_path):
    monkeypatch.setenv("FLOW_HOME", str(tmp_path))
    assert F._pasta_de_perfis() == tmp_path


def test_pasta_padrao_e_config_flow(monkeypatch):
    monkeypatch.delenv("FLOW_HOME", raising=False)
    assert F._pasta_de_perfis() == Path.home() / ".config" / "flow"


def test_chrome_pela_variavel(monkeypatch):
    monkeypatch.setenv("FLOW_CHROME", "/meu/chrome")
    assert F.achar_chrome() == "/meu/chrome"


def test_pedido_sem_prompt_para():
    with pytest.raises(SystemExit):
        F._ler_prompt(None, None)


def test_argumentos_do_video():
    a = F._argumentos(["video", "--prompt", "x", "--imagem", "a.jpg", "--imagem", "b.jpg", "--saida", "s.mp4",
                       "--segundos", "15", "--confirmo", "--formato", "16:9"])
    assert (a.imagem, a.segundos, a.confirmo, a.formato) == (["a.jpg", "b.jpg"], 15, True, "16:9")


# ---------- versão compartilhável: durações novas, vídeo só com texto, preferências ----------

def test_video_sempre_em_720p():
    F.opcoes_video(8)
    assert F.SELETORES["resolucao"] == "720p"
    assert not hasattr(F, "RESOLUCOES")


def test_video_com_duracao_invalida_para_antes_do_chrome():
    with pytest.raises(SystemExit) as e:
        F.gerar_video("p", [], "s.mp4", 20, confirmo=True, maximo=500)
    assert "3 a 15 s" in str(e.value)


def test_preco_do_menu_diferente_para():
    assert F.conferir_custo_menu(24, 24) == 24
    for mostrado in (30, None):
        with pytest.raises(SystemExit):
            F.conferir_custo_menu(mostrado, 24)


def test_video_so_com_texto_nos_argumentos():
    a = F._argumentos(["video", "--prompt", "x", "--saida", "s.mp4", "--segundos", "8", "--confirmo"])
    assert a.imagem == []
    with pytest.raises(SystemExit):  # não existe mais escolha de resolução na geração
        F._argumentos(["video", "--prompt", "x", "--saida", "s.mp4", "--segundos", "8", "--resolucao", "360p"])


def test_preferencias_salvar_e_ler(monkeypatch, tmp_path):
    monkeypatch.setattr(F, "CONFIG", tmp_path)
    assert F.ler_preferencias() == {}
    F.salvar_preferencias({"formato": "16:9", "download": "720p"})
    assert F.ler_preferencias()["formato"] == "16:9"
    F.salvar_preferencias({"download": "1080p"})  # só muda o que veio
    p = F.ler_preferencias()
    assert (p["download"], p["formato"]) == ("1080p", "16:9")


def test_formato_padrao_vem_das_preferencias(monkeypatch, tmp_path):
    monkeypatch.setattr(F, "CONFIG", tmp_path)
    assert F.formato_padrao(None) == "9:16"
    F.salvar_preferencias({"formato": "16:9"})
    assert F.formato_padrao(None) == "16:9"
    assert F.formato_padrao("1:1") == "1:1"
    F.salvar_preferencias({"formato": "depende"})
    assert F.formato_padrao(None) == "9:16"


def test_preferencia_invalida_e_recusada(monkeypatch, tmp_path):
    monkeypatch.setattr(F, "CONFIG", tmp_path)
    with pytest.raises(SystemExit):
        F.salvar_preferencias({"download": "4K"})
    with pytest.raises(SystemExit):  # estilo, idioma, música e legendas ficam no prompt da pessoa
        F.salvar_preferencias({"estilo": "natural"})


def test_preferencia_de_download_1080p(monkeypatch, tmp_path):
    monkeypatch.setattr(F, "CONFIG", tmp_path)
    F.salvar_preferencias({"download": "1080p"})
    assert F.ler_preferencias()["download"] == "1080p"
    with pytest.raises(SystemExit):
        F.salvar_preferencias({"download": "4K"})


# ---------- download em 1080p (versão ampliada do Flow) ----------

def test_le_o_preco_do_1080p_no_menu():
    assert F.ler_custo_1080p("1080p Aprimorada") == 0  # sem preço no menu = sem custo (17/12/2026)
    assert F.ler_custo_1080p("1080p Resolução ampliada · 5 créditos") == 5
    assert F.ler_custo_1080p("1080p Aprimorada · 1 crédito") == 1
    assert F.ler_custo_1080p("1080p Aprimorada · créditos") is None  # fala em crédito e não deu para ler: não chuta


def test_custo_do_1080p_pela_duracao():
    """Ajuda do Google, 17/12/2026: 0 de 1 a 10 s e 1 crédito por segundo acima de 10 s."""
    assert [F.custo_1080p(s) for s in (4, 10, 11, 15)] == [0, 0, 1, 5]


def test_preco_do_1080p_acima_do_combinado_para():
    assert F.conferir_custo_1080p(0, 0) == 0 and F.conferir_custo_1080p(3, 5) == 3
    for mostrado, teto in ((5, 0), (None, 5)):
        with pytest.raises(SystemExit):
            F.conferir_custo_1080p(mostrado, teto)


def test_acha_o_1080p_baixado_na_pasta(tmp_path):
    import os
    import time
    velho = tmp_path / "antigo_1080p.mp4"
    velho.write_bytes(b"x" * 10)
    os.utime(velho, (time.time() - 3600, time.time() - 3600))
    inicio = time.time() - 1
    assert F.achar_1080p_baixado(tmp_path, inicio) is None
    (tmp_path / "video_abc_1080p.mp4.crdownload").write_bytes(b"x")  # ainda baixando: ignora
    assert F.achar_1080p_baixado(tmp_path, inicio) is None
    novo = tmp_path / "video_abc_1080p.mp4"
    novo.write_bytes(b"x" * 10)
    assert F.achar_1080p_baixado(tmp_path, inicio) == novo


def test_nome_da_saida_1080p():
    assert F.saida_1080p("pasta/cena01.mp4") == Path("pasta/cena01_1080p.mp4")


def test_lote_soma_o_1080p(tmp_path):
    itens = [{"tipo": "video", "prompt": "c", "saida": "c.mp4", "imagem": "i.jpg", "segundos": 12, "baixar": "1080p"},
             {"tipo": "video", "prompt": "d", "saida": "d.mp4", "imagem": "i.jpg", "segundos": 8}]
    faltam, custo = F.plano_do_lote(itens, tmp_path)
    assert custo == 42 + 2 + 24


def test_argumentos_do_1080p():
    a = F._argumentos(["video", "--prompt", "x", "--saida", "s.mp4", "--segundos", "8", "--confirmo", "--baixar", "1080p"])
    assert a.baixar == "1080p"
    b = F._argumentos(["ampliar", "https://flow.google.com/project/p/edit/m", "--saida", "s_1080p.mp4", "--confirmo"])
    assert (b.midia, b.saida, b.confirmo) == ("https://flow.google.com/project/p/edit/m", "s_1080p.mp4", True)


def test_ampliar_sem_confirmacao_nao_gasta():
    with pytest.raises(SystemExit) as e:
        F.ampliar("https://flow.google.com/project/p/edit/m", "s.mp4", confirmo=False)
    assert "--confirmo" in str(e.value)


# ---------- correções da auditoria de segurança (17/11/2026) ----------

def test_lote_recusa_tipo_desconhecido(tmp_path):
    for tipo in ("Video", "vídeo", "image", ""):
        with pytest.raises(SystemExit) as e:
            F.plano_do_lote([{"tipo": tipo, "prompt": "p", "saida": "x.mp4", "imagem": "i.jpg", "segundos": 8}], tmp_path)
        assert "tipo" in str(e.value)


def test_lote_recusa_caminho_fora_da_pasta(tmp_path):
    for item in ({"tipo": "imagem", "prompt": "p", "saida": "../fora.jpg"},
                 {"tipo": "imagem", "prompt": "p", "saida": str(tmp_path.parent / "abs.jpg")},
                 {"tipo": "imagem", "prompt": "p", "saida": "ok.jpg", "referencias": ["../../segredo.jpg"]},
                 {"tipo": "video", "prompt": "p", "saida": "ok.mp4", "imagem": "/etc/passwd", "segundos": 8}):
        with pytest.raises(SystemExit) as e:
            F.plano_do_lote([item], tmp_path)
        assert "fora da pasta" in str(e.value)


def test_max_inclui_o_1080p():
    with pytest.raises(SystemExit) as e:  # 60 + 5 = 65 > 60
        F.gerar_video("p", [], "nao_existe.mp4", 15, confirmo=True, maximo=60, baixar="1080p")
    assert "65" in str(e.value) and "limite" in str(e.value)


def test_marcador_de_gerado_nao_cobra_de_novo(tmp_path):
    F.marcador(tmp_path / "v.mp4").write_text('{"nome": "Clipe X", "conta": 1}', encoding="utf-8")
    itens = [{"tipo": "video", "prompt": "p", "saida": "v.mp4", "imagem": "i.jpg", "segundos": 8},
             {"tipo": "video", "prompt": "p", "saida": "w.mp4", "imagem": "i.jpg", "segundos": 8}]
    faltam, custo = F.plano_do_lote(itens, tmp_path)
    assert [i["saida"] for i in faltam] == ["v.mp4", "w.mp4"] and custo == 24  # v.mp4 só falta baixar


def test_nao_sobrescreve_saida(tmp_path):
    existe = tmp_path / "ja.jpg"
    existe.write_bytes(b"x")
    with pytest.raises(SystemExit) as e:
        F.gerar_imagem("p", existe)
    assert "já existe" in str(e.value)
    v = tmp_path / "ja.mp4"
    v.write_bytes(b"x")
    with pytest.raises(SystemExit):
        F.gerar_video("p", [], v, 8, confirmo=True)


def test_ampliar_so_aceita_link_do_flow():
    for link in ("https://exemplo.com/x", "http://flow.google.com/project/p/edit/m", "file:///c:/x"):
        with pytest.raises(SystemExit) as e:
            F.ampliar(link, "s.mp4", confirmo=True)
        assert "flow.google.com" in str(e.value)


def test_fechar_chrome_so_da_conta_certa():
    import re
    p1 = F.padrao_perfil(r"C:\Users\x\.config\flow\flow-perfil")
    assert re.search(p1, r'chrome.exe --remote-debugging-port=9333 --user-data-dir=C:\Users\x\.config\flow\flow-perfil --no-first-run')
    assert re.search(p1, r'chrome.exe "--user-data-dir=C:\Users\x\.config\flow\flow-perfil" x')
    assert not re.search(p1, r'chrome.exe --user-data-dir=C:\Users\x\.config\flow\flow-perfil-2 --no-first-run')


# ---------- juntar os vídeos (ffmpeg, sem crédito) ----------

def test_juntar_com_corte_usa_concat_e_normaliza_o_formato():
    cmd = F.comando_juntar("ffmpeg", ["a.mp4", "b.mp4", "c.mp4"], "f.mp4", duracoes=[8, 8, 8],
                           com_audio=[True, True, True], formato="9:16")
    filtro = cmd[cmd.index("-filter_complex") + 1]
    assert "concat=n=3:v=1:a=1" in filtro and "scale=720:1280" in filtro and "fps=30" in filtro
    assert cmd[-1] == "f.mp4" and "libx264" in cmd
    assert cmd[cmd.index("-pix_fmt") + 1] == "yuv420p"  # yuv444p não abre em celular nem no WhatsApp


def test_juntar_suave_calcula_os_pontos_da_transicao():
    cmd = F.comando_juntar("ffmpeg", ["a.mp4", "b.mp4", "c.mp4"], "f.mp4", duracoes=[8, 8, 8],
                           com_audio=[True, True, True], transicao="suave", formato="16:9")
    filtro = cmd[cmd.index("-filter_complex") + 1]
    assert "xfade=transition=fade:duration=0.4:offset=7.6" in filtro
    assert "offset=15.2" in filtro and "acrossfade=d=0.4" in filtro and "scale=1280:720" in filtro


def test_juntar_clipe_sem_som_ganha_silencio():
    cmd = F.comando_juntar("ffmpeg", ["a.mp4", "b.mp4"], "f.mp4", duracoes=[8, 6], com_audio=[True, False])
    filtro = cmd[cmd.index("-filter_complex") + 1]
    assert "anullsrc" in filtro and "atrim=duration=6" in filtro


def test_juntar_com_musica_de_fundo():
    cmd = F.comando_juntar("ffmpeg", ["a.mp4", "b.mp4"], "f.mp4", duracoes=[8, 8], com_audio=[True, True],
                           musica="m.mp3", volume_musica=0.2)
    assert cmd[cmd.index("m.mp3") - 3:cmd.index("m.mp3")] == ["-stream_loop", "-1", "-i"]
    filtro = cmd[cmd.index("-filter_complex") + 1]
    assert "volume=0.2" in filtro and "amix=inputs=2:duration=first" in filtro and "normalize=0" in filtro


def test_juntar_recusa_pedido_invalido():
    with pytest.raises(SystemExit):
        F.comando_juntar("ffmpeg", ["a.mp4"], "f.mp4", duracoes=[8], com_audio=[True])
    with pytest.raises(SystemExit):
        F.comando_juntar("ffmpeg", ["a.mp4", "b.mp4"], "f.mp4", duracoes=[8, 8], com_audio=[True, True], transicao="explosao")


def test_le_duracao_e_audio_do_ffmpeg():
    saida = ("Input #0, mov,mp4,m4a, from 'a.mp4':\n  Duration: 00:00:08.04, start: 0.000000, bitrate: 1840 kb/s\n"
             "  Stream #0:0[0x1](und): Video: h264\n  Stream #0:1[0x2](und): Audio: aac (LC), 48000 Hz, stereo\n")
    assert F.ler_info_ffmpeg(saida) == (8.04, True)
    assert F.ler_info_ffmpeg("  Duration: 00:01:02.50, start\n  Stream #0:0: Video: h264\n") == (62.5, False)


# ---------- transição por junção e storyboard visual ----------

def test_juntar_com_transicao_diferente_em_cada_juncao():
    cmd = F.comando_juntar("ffmpeg", ["a.mp4", "b.mp4", "c.mp4", "d.mp4"], "f.mp4", duracoes=[4, 6, 8, 6],
                           com_audio=[True] * 4, transicao=["corte", "deslizar", "suave"])
    filtro = cmd[cmd.index("-filter_complex") + 1]
    assert "concat=n=2:v=1:a=1" in filtro                                   # a→b: corte seco (10 s juntos)
    assert "settb=1/30" in filtro  # depois do corte, volta à régua de tempo de 30 q/s (senão o xfade seguinte falha)
    assert "xfade=transition=slideleft:duration=0.4:offset=9.6" in filtro  # b→c: desliza no fim dos 10 s
    assert "xfade=transition=fade:duration=0.4:offset=17.2" in filtro      # c→d: 10 + 8 - 0,4 - 0,4
    with pytest.raises(SystemExit):  # tem que ter uma transição por junção
        F.comando_juntar("ffmpeg", ["a.mp4", "b.mp4", "c.mp4"], "f.mp4", duracoes=[4, 4, 4], com_audio=[True] * 3,
                         transicao=["corte"])


PROJETO = {
    "titulo": "Teste", "formato": "9:16", "estilo": "natural", "idioma": "pt-BR", "musica": "sem", "legendas": "sem",
    "download": "720p", "saldo": 20,
    "cenas": [
        {"descricao": "Ela chega", "fala": "Oi!", "segundos": 4, "prompt_imagem": "img1", "prompt_video": "vid1",
         "referencias": ["ref/fachada.png"], "transicao": "corte"},
        {"descricao": "Ela entra", "fala": "", "segundos": 8, "prompt_imagem": "img2", "prompt_video": "vid2",
         "referencias": ["cena01.jpg"], "baixar": "1080p"},
    ],
}


def _bloco_do_topo(pagina):
    """O bloco "quem aparece e onde", no topo da página ("" quando a página não tem)."""
    marca = "<section class='parte refs'>"
    return pagina.split(marca)[1].split("</section>")[0] if marca in pagina else ""


def _cena_na_pagina(pagina, n):
    """O cartão da cena n (imagem, ângulo, fala, o que ela usa)."""
    return pagina.split(f'<li id="cena-{n}">')[1].split("</li>")[0]


def _cena(descricao, segundos=8, **extra):
    return {"descricao": descricao, "segundos": segundos, "prompt_imagem": "i", "prompt_video": "v", **extra}


def test_storyboard_calcula_custos_e_avisa_saldo():
    resumo = F.resumo_do_projeto(PROJETO)
    assert [c["creditos"] for c in resumo["cenas"]] == [12, 24]  # o 1080p de 8 s não tem custo
    assert resumo["total"] == 36 and resumo["falta"] == 16 and resumo["duracao"] == 12


def test_storyboard_diz_a_cena_com_duracao_invalida():
    with pytest.raises(SystemExit) as e:
        F.resumo_do_projeto({"cenas": [{"segundos": 8, "prompt_video": "a"}, {"segundos": 20, "prompt_video": "b"}]})
    assert "Cena 2" in str(e.value)


def test_storyboard_html_tem_creditos_prompts_e_pergunta(tmp_path):
    html = F.html_storyboard(PROJETO, tmp_path)
    assert "Teste" in html and "img1" in html and "vid2" in html and "Faltam 16" in html
    assert "Imagem ainda não gerada" in html  # cena sem imagem ainda
    assert "<b>Cena 2</b><span>8 s</span><span>1080p</span><span>24 créditos</span>" in html  # duração, 1080p e custo
    assert "<em>Cena </em>1</span><b>12</b>" in html and "<em>Cena </em>2</span><b>24</b>" in html  # créditos por cena
    assert "<dt>total de créditos</dt><dd>36</dd>" in html and "Posso gerar as 2 imagens (0 créditos)?" in html
    (tmp_path / "cena01.jpg").write_bytes(b"x")
    assert 'src="cena01.jpg"' in F.html_storyboard(PROJETO, tmp_path)


def test_storyboard_gera_os_itens_do_lote_por_etapa():
    imgs = F.itens_do_projeto(PROJETO, "imagens")
    assert [i["saida"] for i in imgs] == ["cena01.jpg", "cena02.jpg"] and imgs[1]["referencias"] == ["cena01.jpg"]
    vids = F.itens_do_projeto(PROJETO, "videos")
    assert [(v["saida"], v["imagem"], v["segundos"]) for v in vids] == [("cena01.mp4", "cena01.jpg", 4), ("cena02.mp4", "cena02.jpg", 8)]
    assert vids[1]["baixar"] == "1080p" and "baixar" not in vids[0]


def test_imagem_usa_a_conta_escolhida(monkeypatch):
    monkeypatch.setattr(F, "contas_com_login", lambda: [3, 1])
    F.usar(1)
    with pytest.raises(AssertionError):  # o teste para quando o robô tenta abrir o Chrome
        F.gerar_imagem("p", "nao_existe_ainda.jpg")
    assert F.ATUAL == 3


def test_video_com_mais_de_uma_imagem_de_referencia():
    proj = {"cenas": [{"segundos": 10, "prompt_imagem": "x", "prompt_video": "v", "imagens_extra": ["ref_loja.jpg"]}]}
    v = F.itens_do_projeto(proj, "videos")[0]
    assert v["imagens"] == ["cena01.jpg", "ref_loja.jpg"] and "imagem" not in v


def test_juntar_usa_so_um_trecho_do_video():
    assert F.ler_trecho("cena01.mp4@0-6") == ("cena01.mp4", 0.0, 6.0)
    assert F.ler_trecho(r"C:\pasta\cena01.mp4") == (r"C:\pasta\cena01.mp4", None, None)
    with pytest.raises(SystemExit):
        F.ler_trecho("cena01.mp4@6-2")
    cmd = F.comando_juntar("ffmpeg", ["a.mp4@0-6", "b.mp4"], "f.mp4", duracoes=[6, 8], com_audio=[True, True])
    i = cmd.index("a.mp4")
    assert cmd[i - 5:i] == ["-ss", "0", "-to", "6", "-i"] and cmd[cmd.index("b.mp4") - 1] == "-i"


def test_juntar_de_verdade_com_corte_e_transicao(tmp_path):
    """Roda o ffmpeg de verdade (sem Flow, sem crédito) com corte seco seguido de transição e um trecho."""
    import subprocess
    try:
        ff = F.achar_ffmpeg()
    except SystemExit:
        pytest.skip("ffmpeg não instalado")
    clipes = []
    for i, cor in enumerate(("red", "green", "blue")):
        c = tmp_path / f"c{i}.mp4"
        subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={cor}:s=360x640:d=1.5:r=24",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5", "-shortest", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", str(c)], check=True)
        clipes.append(str(c))
    final = tmp_path / "final.mp4"
    F.juntar([clipes[0] + "@0-1", clipes[1], clipes[2]], str(final), transicao="corte,deslizar", formato="9:16")
    assert final.exists() and final.stat().st_size > 1000


def test_duas_midias_novas_ao_mesmo_tempo_nao_adivinha():
    from collections import Counter
    antes = Counter({"Velha": 1})
    tiles = [{"nome": "Couple discussing personal train…", "src": "a"}, {"nome": "Woman pointing at store sign", "src": "b"},
             {"nome": "Velha", "src": "c"}, {"nome": "foto_123.jpg", "src": "d"}]
    assert F.midias_novas(antes, tiles) == ["Couple discussing personal train…", "Woman pointing at store sign"]
    assert F.midias_novas(antes, tiles[1:]) == ["Woman pointing at store sign"]


def test_marcador_com_candidatos_pede_escolha(tmp_path):
    saida = tmp_path / "v.mp4"
    F.marcador(saida).write_text('{"nome": null, "candidatos": ["A", "B"], "conta": 3}', encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        F.conferir_marcador(F.ler_marcador(saida), saida)
    assert "A" in str(e.value) and "B" in str(e.value) and "nome" in str(e.value)


def test_storyboard_mostra_as_referencias_extras(tmp_path):
    (tmp_path / "cena01.jpg").write_bytes(b"x")
    (tmp_path / "logo.png").write_bytes(b"x")
    proj = {"cenas": [{"segundos": 10, "prompt_imagem": "x", "prompt_video": "v", "imagens_extra": ["logo.png"]}]}
    html = F.html_storyboard(proj, tmp_path)
    assert '<span>Feita com</span><img src="logo.png"' in _cena_na_pagina(html, 1)  # na cena, o que ela usa
    assert 'src="logo.png"' in _bloco_do_topo(html)  # e no topo, com as outras fotos enviadas


# ---------- registro de gastos ----------

def test_registra_e_resume_os_gastos():
    F.registrar_gasto("imagem", 1, 0, "a.jpg")
    F.registrar_gasto("video", 3, 15, "v.mp4", saldo_depois=81)
    F.registrar_gasto("1080p", 3, 5, "v_1080p.mp4", saldo_depois=76)
    r = F.resumo_gastos()
    assert r["total"] == 20 and r["por_tipo"] == {"imagem": (1, 0), "video": (1, 15), "1080p": (1, 5)}
    assert r["por_conta"] == {1: 0, 3: 20} and r["ultimo_saldo"] == {3: 76}


def test_resumo_vazio_e_por_periodo():
    assert F.resumo_gastos()["total"] == 0
    F.registrar_gasto("video", 1, 12, "v.mp4")
    assert F.resumo_gastos(dias=1)["total"] == 12


# ---------- opções de duração e custo (antes do storyboard) ----------

def test_opcoes_para_30_segundos():
    ops = F.opcoes_de_duracao(30)
    assert ops[0] == {"clipes": [10, 10, 10], "creditos": 90}
    assert {"clipes": [8, 8, 7, 7], "creditos": 90} in ops
    assert ops[-1] == {"clipes": [15, 15], "creditos": 120}  # clipes acima de 10 s: por último, só plano pago


def test_opcoes_fecham_a_duracao_exata():
    for total in (3, 11, 25, 47, 90):
        ops = F.opcoes_de_duracao(total)
        assert ops and all(sum(o["clipes"]) == total for o in ops)
        assert all(3 <= s <= 15 for o in ops for s in o["clipes"])
    assert F.opcoes_de_duracao(2) == []


def test_texto_das_opcoes_mostra_creditos_plano_e_1080p():
    texto = F.texto_opcoes(30, com_1080p=True)
    assert "3 vídeos de 10 s" in texto and "90 créditos" in texto
    pago = next(l for l in texto.splitlines() if "2 vídeos de 15 s" in l)
    assert "plano pago" in pago and "+10 no 1080p" in pago
    assert "3 s" in F.texto_opcoes(2)


def test_storyboard_tem_regua_de_tempo(tmp_path):
    proj = {"titulo": "T", "cenas": [
        {"segundos": 10, "prompt_video": "a", "transicao": "suave", "descricao": "Um"},
        {"segundos": 8, "prompt_video": "b", "transicao": "corte", "descricao": "Dois"},
        {"segundos": 6, "prompt_video": "c", "descricao": "Três"}]}
    html = F.html_storyboard(proj, tmp_path)
    assert "<div class=regua" in html and "0–10 s" in html and "10–18 s" in html and "18–24 s" in html
    assert "<b>23,6 s</b>duração final" in html          # 24 s menos 0,4 s da transição suave
    assert F.texto_da_duracao_final(F.resumo_do_projeto(proj)["cenas"]) == "23,6 s"
    for n, largura in ((1, "41.667"), (2, "33.333"), (3, "25.000")):  # cada cena com a largura dos seus segundos
        assert f'href="#cena-{n}" style="width:{largura}%"' in html


def test_transicoes_classicas():
    for nome, efeito in [("esmaecer-preto", "fadeblack"), ("esmaecer-branco", "fadewhite"), ("deslizar-esquerda", "slideleft"),
                         ("deslizar-direita", "slideright"), ("aproximar", "zoomin")]:
        cmd = F.comando_juntar("ffmpeg", ["a.mp4", "b.mp4"], "f.mp4", duracoes=[8, 8], com_audio=[True, True], transicao=nome)
        assert f"xfade=transition={efeito}:" in cmd[cmd.index("-filter_complex") + 1]
    cmd = F.comando_juntar("ffmpeg", ["a.mp4", "b.mp4"], "f.mp4", duracoes=[8, 8], com_audio=[True, True], transicao="afastar")
    filtro = cmd[cmd.index("-filter_complex") + 1]
    assert "xfade=transition=custom" in filtro and "st(" not in filtro  # sem variáveis compartilhadas (dava chuvisco)


def test_juntar_de_verdade_com_afastar_e_esmaecer(tmp_path):
    import subprocess
    try:
        ff = F.achar_ffmpeg()
    except SystemExit:
        pytest.skip("ffmpeg não instalado")
    clipes = []
    for i, cor in enumerate(("red", "green", "blue")):
        c = tmp_path / f"c{i}.mp4"
        subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={cor}:s=360x640:d=1.5:r=24",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5", "-shortest", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", str(c)], check=True)
        clipes.append(str(c))
    final = tmp_path / "final.mp4"
    F.juntar(clipes, str(final), transicao="afastar,esmaecer-preto", formato="9:16")
    assert final.exists() and final.stat().st_size > 1000


def test_falha_nova_ignora_falhas_antigas_e_acha_a_nova():
    velha = "Falha Esta geração talvez viole nossas políticas. Não houve cobrança por esta geração."
    assert F.falha_nova([velha], [velha]) is None
    assert F.falha_nova([], []) is None
    assert "viole" in F.falha_nova([velha], [velha, velha])


def test_falha_nova_tira_nomes_de_icones():
    bruto = "warning Falha Esta geração talvez viole nossas políticas. Não houve cobrança por esta geração. refresh undo delete_forever"
    assert F.falha_nova([], [bruto]) == ("Falha Esta geração talvez viole nossas políticas. "
                                         "Não houve cobrança por esta geração")


def _proj_com_personagem():
    return {"titulo": "t", "formato": "9:16", "saldo": 50,
            "personagens": [{"nome": "Ana Luíza", "prompt_imagem": "retrato da Ana", "referencias": []},
                            {"nome": "Dono", "foto": "ref/dono.jpg"}],
            "cenas": [{"descricao": "a", "segundos": 10, "prompt_imagem": "cena com Ana",
                       "referencias": ["personagem_ana_luiza.jpg"], "prompt_video": "v"}]}


def test_personagem_gerado_vem_antes_das_cenas_e_foto_real_nao_gera():
    proj = _proj_com_personagem()
    so_retratos = F.itens_do_projeto(proj, "personagens")
    assert [i["saida"] for i in so_retratos] == ["personagem_ana_luiza.jpg"]
    imagens = F.itens_do_projeto(proj, "imagens")
    assert [i["saida"] for i in imagens] == ["personagem_ana_luiza.jpg", "cena01.jpg"]
    assert all(i["saida"] != "ref/dono.jpg" for i in imagens)
    assert [i["saida"] for i in F.itens_do_projeto(proj, "videos")] == ["cena01.mp4"]


def test_personagem_sem_foto_nem_prompt_para():
    proj = _proj_com_personagem()
    proj["personagens"] = [{"nome": "X"}]
    with pytest.raises(SystemExit):
        F.itens_do_projeto(proj, "personagens")


def test_storyboard_mostra_personagem_e_pede_retrato_primeiro(tmp_path):
    pagina = F.html_storyboard(_proj_com_personagem(), tmp_path)
    topo = _bloco_do_topo(pagina)
    assert topo.count("<figure") == 2 and "<b>Ana Luíza</b>" in topo and "<b>Dono</b>" in topo
    assert "Imagem gerada para o vídeo, 0 créditos" in topo and "Foto enviada, usada como está" in topo
    assert pagina.index("<section class='parte refs'>") < pagina.index('<li id="cena-1">')  # antes das cenas
    assert F.re.search(r"\.refs\{[^}]*background:var\(--papel\)", pagina)  # fundo diferente do resto da página
    assert "retrato da Ana" in pagina  # o prompt do retrato, para conferir
    assert "imagem de Ana Luíza" in pagina and "Posso gerar as" not in pagina
    (tmp_path / "personagem_ana_luiza.jpg").write_bytes(b"x")
    assert "Posso gerar a imagem" in F.html_storyboard(_proj_com_personagem(), tmp_path)


def test_projeto_sem_personagens_continua_igual(tmp_path):
    proj = _proj_com_personagem(); proj.pop("personagens")
    assert [i["saida"] for i in F.itens_do_projeto(proj, "imagens")] == ["cena01.jpg"]
    pagina = F.html_storyboard(proj, tmp_path)
    assert "<span>Personagem</span>" not in pagina and "Imagem gerada para o vídeo" not in pagina
    proj["cenas"][0]["referencias"] = []  # sem nenhuma imagem enviada, sem bloco de referências
    assert "class='parte refs'" not in F.html_storyboard(proj, tmp_path)


def test_copia_de_referencia_e_recusada_mas_imagem_nova_nao():
    assert not F.eh_copia_de_referencia([3.81])     # edição pequena (entrou só um celular na mão), medida em 17/12/2026
    assert F.eh_copia_de_referencia([1.2])          # mesma imagem recomprimida
    assert not F.eh_copia_de_referencia([35.0])     # imagem nova, mesmo personagem em outro cenário
    assert not F.eh_copia_de_referencia([None, 40])  # referência que não deu para comparar
    assert not F.eh_copia_de_referencia([])


def test_storyboard_tem_assinatura_na_tarja_do_topo(tmp_path):
    pagina = F.html_storyboard(_proj_com_personagem(), tmp_path)
    assert ('<body class="f9x16"><header class=tarja><span class=assinatura><span class=por>criado por</span> '
            "Wanessa Celys</span></header>") in pagina  # a primeira coisa da página
    assert F.re.search(r"\.tarja\{[^}]*justify-content:flex-end", pagina) and "Great Vibes" in pagina  # à direita, manuscrita


def test_recomenda_ate_um_minuto_sem_limitar():
    assert "recomendado é até 60 s" not in F.texto_opcoes(60)
    longo = F.texto_opcoes(90)
    assert "Não há limite" in longo and "até 60 s" in longo
    assert F.opcoes_de_duracao(180)  # vídeo longo continua tendo opções


def test_sem_alteracao_acrescenta_a_frase_no_fim_do_prompt(tmp_path):
    proj = _proj_com_personagem()
    assert F.SEM_ALTERACAO not in F.itens_do_projeto(proj, "imagens")[-1]["prompt"]  # padrão: prompt intacto
    proj["sem_alteracao"] = True
    img = F.itens_do_projeto(proj, "imagens")[-1]["prompt"]
    vid = F.itens_do_projeto(proj, "videos")[0]["prompt"]
    assert img.startswith("cena com Ana") and img.endswith(F.SEM_ALTERACAO)
    assert vid.startswith("v") and vid.endswith(F.SEM_ALTERACAO)
    assert F.SEM_ALTERACAO in F.html_storyboard(proj, tmp_path)  # a pessoa vê o prompt que vai ser usado
    proj["cenas"][0]["sem_alteracao"] = False  # a cena pode desligar
    assert F.SEM_ALTERACAO not in F.itens_do_projeto(proj, "imagens")[-1]["prompt"]


def test_sem_alteracao_nao_repete_a_frase():
    proj = _proj_com_personagem(); proj["sem_alteracao"] = True
    proj["cenas"][0]["prompt_imagem"] += " " + F.SEM_ALTERACAO
    assert F.itens_do_projeto(proj, "imagens")[-1]["prompt"].count(F.SEM_ALTERACAO) == 1


def test_bloco_do_topo_tem_todas_as_referencias_enviadas(tmp_path):
    proj = _proj_com_personagem()
    proj["cenas"][0]["referencias"] = ["personagem_ana_luiza.jpg", "ref/fachada.png"]
    proj["cenas"][0]["imagens_extra"] = ["ref/logo.png", "cena02.jpg"]
    proj["cenas"].append({"descricao": "b", "segundos": 10, "prompt_imagem": "x", "referencias": ["ref/fachada.png", "cena01.jpg"]})
    assert F.referencias_enviadas(proj) == ["ref/fachada.png", "ref/logo.png"]  # sem personagem, sem cena gerada, sem repetir
    bloco = _bloco_do_topo(F.html_storyboard(proj, tmp_path))
    assert "<b>Ana Luíza</b>" in bloco and "ref/fachada.png" in bloco and "ref/logo.png" in bloco
    assert "Foto enviada, usada nas cenas 1 e 2" in bloco  # onde a foto do lugar entra
    assert "cena02.jpg" not in bloco


def test_assinatura_vira_link_do_instagram(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "INSTAGRAM", "https://www.instagram.com/exemplo")
    pagina = F.html_storyboard(_proj_com_personagem(), tmp_path)
    assert '<span class=assinatura><span class=por>criado por</span> Wanessa Celys</span><a class=insta href="https://www.instagram.com/exemplo"' in pagina
    assert F.ICONE_INSTAGRAM in pagina
    monkeypatch.setattr(F, "INSTAGRAM", "")  # sem Instagram, sem ícone
    pagina = F.html_storyboard(_proj_com_personagem(), tmp_path)
    assert "class=insta" not in pagina and F.ICONE_INSTAGRAM not in pagina


def test_atividade_incomum_manda_parar_e_nao_mudar_o_pedido():
    m = F.mensagem_de_falha("Falha Notamos uma atividade incomum. As extensões do navegador podem causar problemas")
    assert "Pare de usar o robô" in m and "Mude o pedido" not in m
    assert "Mude o pedido" in F.mensagem_de_falha("Falha Esta geração talvez viole nossas políticas")


def test_linha_do_tempo_mostra_as_transicoes_e_tarja_com_assinatura(tmp_path):
    proj = {"titulo": "T", "cenas": [_cena("Um", 10, transicao="suave"), _cena("Dois", 8, transicao="corte"), _cena("Três", 6)]}
    pagina = F.html_storyboard(proj, tmp_path)
    assert pagina.count("<i class=emenda") == 1 and '<i class=emenda title="suave">' in pagina  # o corte seco não tem marca
    assert "cada transição sobrepõe 0,4 s" in pagina
    assert '<p class=entrada title="Passagem da cena 1 para a 2">' in pagina  # e entre as cenas, com o nome dela
    assert "<span>suave</span>" in pagina and "<span>corte</span>" in pagina
    assert "<header class=tarja><span class=assinatura>" in pagina


# ---------- imagem já enviada: marcar com @ em vez de subir de novo ----------

def test_nome_no_flow_vem_do_conteudo(tmp_path):
    """Mesmo conteúdo = mesmo nome (dá para achar com @); conteúdo novo = nome novo (nunca usa a imagem antiga)."""
    a, b = tmp_path / "cena 01 praça.JPG", tmp_path / "outra.jpg"
    a.write_bytes(b"foto 1")
    b.write_bytes(b"foto 2")
    antes = F.nome_no_flow(a)
    assert antes == F.nome_no_flow(a) and antes != F.nome_no_flow(b)
    assert F.re.fullmatch(r"cena-01-praca_[0-9a-f]{10}\.jpg", antes)
    a.write_bytes(b"foto 1 retocada")
    assert F.nome_no_flow(a) != antes


def test_nome_no_flow_sem_letra_que_o_flow_aceite(tmp_path):
    a = tmp_path / "写真.png"
    a.write_bytes(b"x")
    assert F.re.fullmatch(r"imagem_[0-9a-f]{10}\.png", F.nome_no_flow(a))


def test_imagem_enviada_com_nome_fixo_nao_vira_midia_gerada(tmp_path):
    a = tmp_path / "rosto.jpg"
    a.write_bytes(b"x")
    assert F.escolher_nova(F.Counter(), [{"nome": F.nome_no_flow(a), "src": "s"}]) is None


def test_pedido_com_mencoes_na_ordem():
    caixa = {"mencoes": ["a_1.jpg", "b_2.jpg"], "texto": "  Same woman as in\nthe first attached photo."}
    F.conferir_pedido(caixa, ["a_1.jpg", "b_2.jpg"], "Same woman as in the first attached photo.")


@pytest.mark.parametrize("mencoes", [["b_2.jpg", "a_1.jpg"], ["a_1.jpg"], []])
def test_pedido_com_imagem_faltando_ou_trocada_para(mencoes):
    with pytest.raises(SystemExit) as e:
        F.conferir_pedido({"mencoes": mencoes, "texto": "oi"}, ["a_1.jpg", "b_2.jpg"], "oi")
    assert "Nada foi gerado" in str(e.value)


def test_pedido_sem_o_texto_para():
    with pytest.raises(SystemExit) as e:
        F.conferir_pedido({"mencoes": [], "texto": "@"}, [], "A quiet beach at dawn")
    assert "Nada foi gerado" in str(e.value)


class _Pagina:
    """Projeto do Flow de mentira: guarda o que já foi enviado."""
    def __init__(self):
        self.no_projeto, self.envios = set(), []


def _flow_de_mentira(monkeypatch):
    monkeypatch.setattr(F, "_apagar_comando", lambda pg: None)
    monkeypatch.setattr(F, "_limpar_caixa", lambda pg: None)
    monkeypatch.setattr(F, "_marcar", lambda pg, nome, espera=0: nome in pg.no_projeto)

    def enviar(pg, arquivo, nome):
        pg.envios.append(nome)
        pg.no_projeto.add(nome)
    monkeypatch.setattr(F, "_enviar_arquivo", enviar)


def test_so_sobe_a_imagem_uma_vez(monkeypatch, tmp_path):
    _flow_de_mentira(monkeypatch)
    rosto, sala = tmp_path / "rosto.jpg", tmp_path / "sala.jpg"
    rosto.write_bytes(b"rosto")
    sala.write_bytes(b"sala")
    pg = _Pagina()
    primeira = F._anexar(pg, [rosto])
    segunda = F._anexar(pg, [rosto, sala, rosto])
    assert primeira == [F.nome_no_flow(rosto)]
    assert segunda == [F.nome_no_flow(rosto), F.nome_no_flow(sala)]  # na ordem, sem repetir
    assert pg.envios == [F.nome_no_flow(rosto), F.nome_no_flow(sala)]  # o rosto subiu uma vez só


def test_imagem_que_subiu_e_nao_aparece_no_arroba_para(monkeypatch, tmp_path):
    _flow_de_mentira(monkeypatch)
    monkeypatch.setattr(F, "_marcar", lambda pg, nome, espera=0: False)
    a = tmp_path / "a.jpg"
    a.write_bytes(b"a")
    with pytest.raises(SystemExit) as e:
        F._anexar(_Pagina(), [a])
    assert "Nada foi gerado" in str(e.value)


def test_mesma_foto_com_outro_nome_de_arquivo_vale():
    """Visto em 17/12/2026: rosto_1.jpg já tinha sido enviada como exemplo-cena1.jpg."""
    F.conferir_pedido({"mencoes": ["exemplo-cena1_159a7104f7.jpg"], "texto": " oi"}, ["rosto-1_159a7104f7.jpg"], "oi")


def test_copia_da_mesma_foto_entra_uma_vez(monkeypatch, tmp_path):
    _flow_de_mentira(monkeypatch)
    a, copia = tmp_path / "a.jpg", tmp_path / "copia.jpg"
    a.write_bytes(b"igual")
    copia.write_bytes(b"igual")
    assert F._anexar(_Pagina(), [a, copia]) == [F.nome_no_flow(a)]


# ---------- depoimento com continuidade: uma imagem só; o vídeo 2 começa do quadro final do vídeo 1 ----------

DEPOIMENTO = {"titulo": "Dep", "continuidade": "quadro", "cenas": [
    {"descricao": "a", "segundos": 10, "fala": "oi", "prompt_imagem": "img1", "prompt_video": "vid1"},
    {"descricao": "b", "segundos": 10, "fala": "oi", "prompt_video": "vid2"},
    {"descricao": "c", "segundos": 5, "fala": "oi", "prompt_video": "vid3"}]}


def test_continuidade_gera_so_a_primeira_imagem():
    assert [i["saida"] for i in F.itens_do_projeto(DEPOIMENTO, "imagens")] == ["cena01.jpg"]


def test_continuidade_video_seguinte_usa_quadro_final_e_imagem_base():
    v = F.itens_do_projeto(DEPOIMENTO, "videos")
    assert v[0]["imagem"] == "cena01.jpg" and "imagens" not in v[0]
    assert v[1]["imagens"] == ["cena01_fim.jpg", "cena01.jpg"] and "imagem" not in v[1]
    assert v[2]["imagens"] == ["cena02_fim.jpg", "cena01.jpg"]
    assert F.CONTINUA_FIM in v[0]["prompt"] and F.CONTINUA_INICIO not in v[0]["prompt"]
    assert F.CONTINUA_INICIO in v[1]["prompt"] and F.CONTINUA_FIM in v[1]["prompt"]
    assert all(i["prompt"].count("SPEAKER:") == 1 for i in v)  # em depoimento, só a pessoa da imagem fala
    assert F.CONTINUA_INICIO in v[2]["prompt"] and F.CONTINUA_FIM not in v[2]["prompt"]
    assert v[1]["prompt"].startswith("vid2")


def test_sem_continuidade_nada_muda():
    v = F.itens_do_projeto(PROJETO, "videos")
    assert v[0]["prompt"] == "vid1" and v[1]["imagem"] == "cena02.jpg"


def test_continuidade_storyboard_mostra_uma_imagem(tmp_path):
    html = F.html_storyboard(DEPOIMENTO, tmp_path)
    assert "Posso gerar a imagem (0 créditos)?" in html and "quadro final do vídeo 1" in html
    assert html.count('<section class="parte momento">') == 1  # o mesmo lugar do começo ao fim
    (tmp_path / "cena01.jpg").write_bytes(b"x")
    assert "Aprova a imagem e os 75 créditos dos vídeos?" in F.html_storyboard(DEPOIMENTO, tmp_path)
    (tmp_path / "cena01_fim.jpg").write_bytes(b"x")
    assert 'src="cena01_fim.jpg"' in F.html_storyboard(DEPOIMENTO, tmp_path)


def test_lote_para_antes_do_video_que_espera_o_quadro(tmp_path, monkeypatch):
    feitos = []
    monkeypatch.setattr(F, "gerar_video", lambda pr, im, saida, *a, **k: (feitos.append(Path(saida).name), Path(saida).write_bytes(b"v")))
    (tmp_path / "cena01.jpg").write_bytes(b"x")
    arq = tmp_path / "itens.json"
    arq.write_text(json.dumps(F.itens_do_projeto(DEPOIMENTO, "videos")), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        F.lote(arq, confirmo=True, maximo_total=75)
    assert feitos == ["cena01.mp4"] and "cena01_fim.jpg" in str(e.value) and "flow.py quadro" in str(e.value)


def _clipe(ff, destino, segundos=3):
    import subprocess
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s=360x640:d={segundos}:r=24",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(destino)], check=True)


def test_quadro_mostra_candidatos_e_salva_o_escolhido(tmp_path, capsys):
    try:
        ff = F.achar_ffmpeg()
    except SystemExit:
        pytest.skip("ffmpeg não instalado")
    v = tmp_path / "cena01.mp4"
    _clipe(ff, v)
    folha = F.quadro(v)
    assert folha.name == "cena01_candidatos.jpg" and folha.stat().st_size > 1000
    assert not (tmp_path / "cena01_fim.jpg").exists()
    q = F.quadro(v, em=2.7)
    assert q.name == "cena01_fim.jpg" and q.stat().st_size > 1000
    assert "cena01.mp4@0-2.7" in capsys.readouterr().out
    F.quadro(v, em=2.5)  # escolher outro quadro troca o anterior
    with pytest.raises(SystemExit):
        F.quadro(v, em=9)


def test_tempos_dos_candidatos_ficam_no_fim():
    t = F.tempos_dos_candidatos(10.0)
    assert len(t) == 12 and t[0] >= 8 and t[-1] < 10 and t == sorted(t)
    assert F.tempos_dos_candidatos(1.0)[0] >= 0


# ---------- juntar depoimento: corte seco com zoom no vídeo 2, sem o trecho parado antes da fala ----------

def _som(partes):
    """[(segundos, volume)] em PCM de 16 kHz."""
    import array
    a = array.array("h")
    for seg, vol in partes:
        a.extend(int(vol * (1 if (i // 40) % 2 else -1)) for i in range(int(seg * 16000)))
    return a.tobytes()


def test_limites_da_fala_ignora_respiracao():
    inicio, fim, _ = F.limites_da_fala(_som([(0.44, 600), (2.0, 8000), (0.6, 500)]))
    assert 0.36 <= inicio <= 0.44 and 2.44 <= fim <= 2.56
    assert F.limites_da_fala(_som([(1.0, 0)])) is None


def test_juntar_mantem_os_quadros_por_segundo_dos_clipes():
    cmd = " ".join(F.comando_juntar("ff", ["a.mp4", "b.mp4"], "s.mp4", [10, 10], [True, True], fps=24))
    assert "fps=24" in cmd and "fps=30" not in cmd


def test_fps_comum():
    assert F.fps_comum([24, 24]) == 24 and F.fps_comum([24, 30]) == 30 and F.fps_comum([None, 24]) == 30
    assert F.ler_fps("Stream #0:0: Video: h264, yuv420p, 720x1280, 1671 kb/s, 24 fps, 24 tbr") == 24


def test_zoom_so_nos_clipes_pares():
    cmd = F.comando_juntar("ff", ["a", "b", "c", "d"], "s.mp4", [5] * 4, [True] * 4, zoom=1.2)
    partes = cmd[cmd.index("-filter_complex") + 1].split(";")
    com = [i for i in range(4) if any(p.startswith(f"[{i}:v]") and "crop=" in p for p in partes)]
    assert com == [1, 3]


def test_juntar_depoimento_de_verdade(tmp_path):
    import subprocess
    try:
        ff = F.achar_ffmpeg()
    except SystemExit:
        pytest.skip("ffmpeg não instalado")
    for nome, vol in (("a", 0.2), ("b", 0.4)):  # fala de 0,5 a 2,5 s num clipe de 3 s
        subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=360x640:d=3:r=24", "-f", "lavfi", "-i",
                        f"aevalsrc='{vol}*sin(2*PI*300*t)*between(t,0.5,2.5)':d=3:s=44100", "-shortest", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", str(tmp_path / f"{nome}.mp4")], check=True)
    final = tmp_path / "f.mp4"
    F.juntar([str(tmp_path / "a.mp4"), str(tmp_path / "b.mp4")], str(final), depoimento=True, formato="9:16")
    dur, audio = F._info_do_video(ff, final)
    assert audio and 4.9 <= dur <= 5.3  # saíram ~0,5 s do fim do 1 e ~0,5 s do começo do 2


# ---------- Estender: depoimento e vídeo contínuo (o Flow continua o próprio vídeo) ----------

CONTINUO = {**DEPOIMENTO, "continuidade": True}


def test_continuidade_true_estende_o_video_anterior():
    v = F.itens_do_projeto(CONTINUO, "videos")
    assert [i["saida"] for i in v] == ["cena01.mp4", "ate_cena02.mp4", "ate_cena03.mp4"]
    assert [i.get("estender") for i in v] == [None, "cena01.mp4", "ate_cena02.mp4"]
    assert v[0]["imagem"] == "cena01.jpg" and not any(k in i for i in v[1:] for k in ("imagem", "imagens"))
    assert [i["saida"] for i in F.itens_do_projeto(CONTINUO, "imagens")] == ["cena01.jpg"]


def test_pedido_da_extensao_mantem_a_voz_e_nao_cita_imagem():
    v = F.itens_do_projeto(CONTINUO, "videos")
    for p in (v[1]["prompt"], v[2]["prompt"]):
        assert p.startswith("Continue this same video without any cut.") and F.MESMA_VOZ in p
        assert p.count("SPEAKER:") == 1 and "attached" not in p and "CONTINUITY:" not in p and "Brazilian Portuguese" in p
    assert F.CONTINUA_FIM in v[1]["prompt"] and F.CONTINUA_FIM not in v[2]["prompt"]


def test_video_continuo_sem_fala_nao_fala_de_pessoa():
    cenas = [{"descricao": "a", "segundos": 8, "prompt_imagem": "i", "prompt_video": "v1"},
             {"descricao": "b", "segundos": 8, "prompt_video": "ACTION: the camera keeps moving."}]
    v = F.itens_do_projeto({"titulo": "x", "continuidade": True, "cenas": cenas}, "videos")
    assert v[0]["prompt"] == "v1"
    assert not any(x in v[1]["prompt"] for x in ("SPEAKER", "person", "dialogue", "ENDING"))


@pytest.mark.parametrize("mudanca, aviso", [
    ({"segundos": 12}, "3 a 10 s"), ({"baixar": "1080p"}, "ampliar"),
    ({"prompt_video": "Create a 10-second video. Use the attached image."}, "ACTION")])
def test_cena_estendida_com_problema_para_no_storyboard(mudanca, aviso):
    cenas = [CONTINUO["cenas"][0], {**CONTINUO["cenas"][1], **mudanca}]
    with pytest.raises(SystemExit) as e:
        F.resumo_do_projeto({**CONTINUO, "cenas": cenas})
    assert aviso in str(e.value)


def test_continuidade_com_valor_errado_para():
    with pytest.raises(SystemExit):
        F.resumo_do_projeto({**CONTINUO, "continuidade": "extend"})


def test_storyboard_do_estender_nao_mostra_imagem_quebrada(tmp_path):
    (tmp_path / "cena01.jpg").write_bytes(b"x")
    html = F.html_storyboard(CONTINUO, tmp_path)
    assert 'src=""' not in html and "url('')" not in html
    assert "o Flow continua o próprio vídeo 1, sem corte (Estender)" in html  # a cena 2 não tem imagem própria
    assert "O mesmo vídeo continua na cena 2, sem corte" in html and "O mesmo vídeo continua na cena 3, sem corte" in html
    assert "<b>25 s</b>duração final" in html and "Aprova a imagem e os 75 créditos dos vídeos?" in html


def test_video_continuo_mostra_uma_imagem_e_um_video_so(tmp_path):
    (tmp_path / "cena01.jpg").write_bytes(b"x")
    html = F.html_storyboard(CONTINUO, tmp_path)
    parte = html.split('<section class="parte continuo">')[1].split("</section>")[0]
    assert parte.count("<img ") == 1 and 'src="cena01.jpg"' in parte
    assert "<h2>Um vídeo só, sem corte</h2>" in parte and "Uma só, para os 25 s" in parte
    assert all(f'<li id="cena-{n}">' in parte for n in (1, 2, 3))  # as falas das 3 partes, embaixo do vídeo
    assert "<span>um vídeo só, sem corte</span>" in html  # também na linha do tempo
    assert "parte momento" not in html and "class=cartao" not in html  # nada de cena por cena com imagem própria
    assert "Imagem do vídeo" in _bloco_do_topo(html)  # quem aparece já está nessa imagem


def test_comercial_continua_com_uma_imagem_e_um_video_por_cena():
    v = F.itens_do_projeto(PROJETO, "videos")
    assert not any("estender" in i for i in v) and all(i["saida"].startswith("cena") for i in v)


def test_lote_para_para_conferir_o_video_1_antes_de_estender(tmp_path, monkeypatch):
    gerados, estendidos = [], []
    monkeypatch.setattr(F, "gerar_video", lambda pr, im, saida, *a, **k: (gerados.append(Path(saida).name), Path(saida).write_bytes(b"v")))
    monkeypatch.setattr(F, "estender", lambda v, pr, saida, *a, **k: (estendidos.append(Path(v).name), Path(saida).write_bytes(b"v")))
    (tmp_path / "cena01.jpg").write_bytes(b"x")
    arq = tmp_path / "itens.json"
    arq.write_text(json.dumps(F.itens_do_projeto(CONTINUO, "videos")), encoding="utf-8")
    for esperado in ("confira cena01.mp4", "confira ate_cena02.mp4"):
        with pytest.raises(SystemExit) as e:
            F.lote(arq, confirmo=True, maximo_total=75)
        assert esperado in str(e.value)
    F.lote(arq, confirmo=True, maximo_total=75)
    assert gerados == ["cena01.mp4"] and estendidos == ["cena01.mp4", "ate_cena02.mp4"]


def test_duracao_lida_na_pagina():
    assert F.ler_duracao("Hora atual: 00:03:00 ... Duração total: 00:20:00") == 20
    assert F.ler_duracao("Duração total: 01:05:12") == 65.5 and F.ler_duracao("nada") is None


@pytest.mark.parametrize("no_flow, aviso", [(20, "já foi estendido"), (4, "não é o mesmo"), (None, "Não consegui")])
def test_nao_estende_video_com_outra_duracao(no_flow, aviso):
    with pytest.raises(SystemExit) as e:
        F.conferir_duracao_no_flow(no_flow, 10.0)
    assert aviso in str(e.value)
    F.conferir_duracao_no_flow(10, 10.03)


def test_refazer_extensao_e_proibido():
    assert "Refazer extensão" in F.PROIBIDOS  # cobra na hora, sem confirmar


class _Nada:
    """Página de mentira: nada do que o teste faz chega ao Flow."""
    def wait_for_timeout(self, ms): pass
    def inner_text(self, sel): return ""
    def close(self): pass


@pytest.fixture
def flow_falso(tmp_path, monkeypatch):
    import contextlib
    import playwright.sync_api as P
    monkeypatch.setattr(P, "sync_playwright", lambda: contextlib.nullcontext())
    cliques, pg = [], _Nada()
    for nome, f in {
            "contas_com_login": lambda: [3], "achar_ffmpeg": lambda: "ffmpeg", "_abrir": lambda p: (pg, pg),
            "_info_do_video": lambda ff, v: (20.0 if "ate_" in str(v) else 10.0, True), "_ir_ao_projeto": lambda pg: None,
            "_saldo": lambda pg: 100, "_ir_a_midia": lambda pg, url=None, nome=None: None,
            "_conferir_video_da_pagina": lambda *a: None, "_montar_extensao": lambda *a: None,
            "_clicar": lambda pg, chave: cliques.append(chave), "_esperar_extensao": lambda *a, **k: True,
            "_baixar_da_pagina": lambda pg: b"video"}.items():
        monkeypatch.setattr(F, nome, f)
    v = tmp_path / "cena01.mp4"
    v.write_bytes(b"v")
    F.usar(3)
    F.salvar_ficha(v, "https://flow.google.com/project/a/edit/b?hl=pt-BR", 10)
    yield v, tmp_path / "ate_cena02.mp4", cliques, monkeypatch
    F.usar(1)


def _gastos():
    arq = F._arq_gastos()
    return [json.loads(x)["creditos"] for x in arq.read_text(encoding="utf-8").splitlines()] if arq.exists() else []


def test_estender_gera_uma_vez_anota_e_guarda_o_link(flow_falso):
    v, saida, cliques, _ = flow_falso
    F.estender(v, "p", saida, 10, True, 30)
    assert cliques == ["gerar"] and _gastos() == [30] and saida.exists() and not F.marcador(saida).exists()
    assert F.ler_ficha(saida) == {"conta": 3, "link": "https://flow.google.com/project/a/edit/b", "segundos": 20}


def test_estender_que_nao_baixou_so_baixa_na_segunda_vez(flow_falso):
    v, saida, cliques, mp = flow_falso
    mp.setattr(F, "_baixar_da_pagina", lambda pg: b"")
    with pytest.raises(SystemExit):
        F.estender(v, "p", saida, 10, True, 30)
    assert F.marcador(saida).exists()
    mp.setattr(F, "_baixar_da_pagina", lambda pg: b"video")
    F.estender(v, "p", saida, 10, True, 30)
    assert cliques == ["gerar"] and _gastos() == [30] and saida.exists()


def test_estender_recusado_nao_deixa_marcador(flow_falso):
    v, saida, _, mp = flow_falso
    def recusa(*a, **k):
        raise SystemExit(F.mensagem_de_falha("viola as políticas"))
    mp.setattr(F, "_esperar_extensao", recusa)
    with pytest.raises(SystemExit):
        F.estender(v, "p", saida, 10, True, 30)
    assert not F.marcador(saida).exists() and _gastos() == []


def test_ensaio_do_estender_nao_gera(flow_falso):
    v, saida, cliques, _ = flow_falso
    F.estender(v, "p", saida, 10, False, ensaio=True)
    assert cliques == [] and _gastos() == [] and not saida.exists() and not F.marcador(saida).exists()


def test_estender_exige_ok_limite_link_e_conta(flow_falso):
    v, saida, cliques, mp = flow_falso
    for args in ((10, False, 30), (10, True, 20), (11, True, 99)):
        with pytest.raises(SystemExit):
            F.estender(v, "p", saida, *args)
    mp.setattr(F, "contas_com_login", lambda: [1])
    with pytest.raises(SystemExit) as e:
        F.estender(v, "p", saida, 10, True, 30)
    assert "conta 3" in str(e.value)
    F.ficha(v).unlink()
    with pytest.raises(SystemExit) as e:
        F.estender(v, "p", saida, 10, True, 30)
    assert "--link" in str(e.value) and cliques == []


def test_compara_videos_e_monta_a_folha_inteira(tmp_path):
    try:
        ff = F.achar_ffmpeg()
    except SystemExit:
        pytest.skip("ffmpeg não instalado")
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    _clipe(ff, a)
    import subprocess
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "color=white:s=360x640:d=3:r=24", str(b)], check=True)
    assert F.mesmo_video(ff, a, a, 3) and not F.mesmo_video(ff, a, b, 3)
    assert F.conferir_inteiro(a).name == "a_inteiro.jpg"


# ---------- correções da auditoria de 18/12/2026 ----------

def test_expressao_do_pkill_e_posix(tmp_path, monkeypatch):
    """O `pkill -f` (Mac e Linux) usa a expressão POSIX: não entende (?:...) nem \\s, e aí não fechava nada."""
    import re
    import shutil
    import subprocess
    perfil = "/home/x/.config/flow/flow-perfil"
    posix = F.padrao_perfil(perfil, posix=True)
    assert "(?:" not in posix and "\\s" not in posix and "\\-" not in posix and posix.endswith('"?([[:space:]]|$)')
    como_python = re.compile(posix.replace("[[:space:]]", r"\s"))
    assert como_python.search(f"chrome --user-data-dir={perfil} --no-first-run")
    assert not como_python.search(f"chrome --user-data-dir={perfil}-2 --no-first-run")
    assert F.padrao_perfil(perfil) == r'--user-data-dir="?' + re.escape(perfil) + r'"?(?:\s|$)'  # Windows igual
    # confere com um grep -E de verdade no Mac e no Linux (no Windows o grep do Git recebe as aspas reescritas)
    if sys.platform != "win32" and shutil.which("grep"):
        linhas = f"chrome --user-data-dir={perfil} --x\nchrome --user-data-dir={perfil}-2 --x\n"
        r = subprocess.run(["grep", "-E", "-c", "--", posix], input=linhas, capture_output=True, text=True)
        assert r.stdout.strip() == "1"
    chamadas = []
    monkeypatch.setattr(F.subprocess, "run", lambda cmd, **k: chamadas.append(cmd))
    monkeypatch.setattr(F.time, "sleep", lambda s: None)
    monkeypatch.setattr(F.sys, "platform", "linux")
    F._fechar_chrome_da_conta()
    assert chamadas[0][:3] == ["pkill", "-f", "--"] and chamadas[0][3].endswith("([[:space:]]|$)")


class _Teclas:
    def __init__(self):
        self.apertadas = []

    def press(self, tecla):
        self.apertadas.append(tecla)


class _CaixaDeTexto:
    last = property(lambda self: self)

    def click(self):
        pass

    def focus(self):
        pass


class _PaginaDeTeclas:
    def __init__(self):
        self.keyboard = _Teclas()

    def locator(self, seletor):
        return _CaixaDeTexto()


def test_atalhos_da_caixa_valem_no_mac():
    pg = _PaginaDeTeclas()
    F._limpar_caixa(pg)
    F._fim_da_caixa(pg)
    assert pg.keyboard.apertadas == ["ControlOrMeta+A", "Delete", F.tecla_fim_do_texto()]
    assert F.tecla_fim_do_texto("darwin") == "Meta+ArrowDown"  # o Playwright não tem Cmd+End no Mac
    assert F.tecla_fim_do_texto("win32") == F.tecla_fim_do_texto("linux") == "Control+End"
    assert '"Control+A"' not in Path(F.__file__).read_text(encoding="utf-8")


def test_versao_minima_do_playwright():
    assert F.versao_ok("1.60.0") and F.versao_ok("1.45") and F.versao_ok("2.0.1")
    assert not F.versao_ok("1.44.9") and not F.versao_ok("") and not F.versao_ok("x")


def test_ffmpeg_e_obrigatorio_e_verificar_nao_promete_login(monkeypatch, capsys):
    monkeypatch.delenv("FLOW_FFMPEG", raising=False)
    monkeypatch.setattr(F.shutil, "which", lambda nome: None)
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", None)
    with pytest.raises(SystemExit) as e:
        F.achar_ffmpeg()
    assert "estender" in str(e.value) and "juntar" in str(e.value) and "Para juntar vídeos falta" not in str(e.value)
    monkeypatch.setattr(F, "achar_chrome", lambda: "chrome")
    monkeypatch.setattr(F, "contas_com_login", lambda: [1])
    with pytest.raises(SystemExit) as e:
        F.verificar()
    saida = capsys.readouterr().out
    assert e.value.code == 1 and "FALTA  ffmpeg" in saida and "OPCIONAL" not in saida
    assert "perfil criado" in saida and "login salvo" not in saida


def test_ending_escrito_no_prompt_nao_repete():
    cenas = [{"descricao": "a", "segundos": 10, "fala": "oi", "prompt_imagem": "i",
              "prompt_video": "vid1\nENDING: she smiles at the camera."},
             {"descricao": "b", "segundos": 10, "fala": "oi", "prompt_video": 'ACTION: x\nDialogue: "oi"\nENDING: she waves.'},
             {"descricao": "c", "segundos": 5, "fala": "oi", "prompt_video": 'ACTION: y\nDialogue: "tchau"'}]
    for modo in (True, "quadro"):
        v = F.itens_do_projeto({"titulo": "x", "continuidade": modo, "cenas": cenas}, "videos")
        assert [i["prompt"].count("ENDING:") for i in v] == [1, 1, 0]
        assert F.CONTINUA_FIM not in v[0]["prompt"] and F.CONTINUA_FIM not in v[1]["prompt"]


def test_opcoes_nao_oferecem_15_mais_15_para_o_estender():
    texto = F.texto_opcoes(30)
    assert "não serve para o depoimento com Estender" in next(l for l in texto.splitlines() if "2 vídeos de 15 s" in l)
    assert "cada continuação até 10 s" in texto
    linha = next(l for l in F.texto_opcoes(21).splitlines() if "1 vídeo de 11 s + 1 vídeo de 10 s" in l)
    assert "plano pago" in linha and "Estender" not in linha  # 11 + 10: a continuação cabe nos 10 s
    assert "continuação" not in F.texto_opcoes(8)


def test_ampliar_usa_a_conta_em_que_o_video_foi_feito(tmp_path, monkeypatch):
    import contextlib
    import playwright.sync_api as P
    monkeypatch.setattr(P, "sync_playwright", lambda: contextlib.nullcontext())
    monkeypatch.setattr(F, "contas_com_login", lambda: [1, 3])
    v = tmp_path / "ate_cena02.mp4"
    v.write_bytes(b"v")
    F.usar(3)
    F.salvar_ficha(v, "https://flow.google.com/project/a/edit/b", 20)
    F.usar(1)
    with pytest.raises(AssertionError):  # o teste para quando o robô tenta abrir o Chrome
        F.ampliar(v, tmp_path / "v_1080p.mp4", confirmo=True, maximo=10)
    assert F.ATUAL == 3
    with pytest.raises(AssertionError):  # só o link, sem ficha: a primeira conta liberada
        F.ampliar("https://flow.google.com/project/a/edit/b", tmp_path / "w.mp4", confirmo=True)
    assert F.ATUAL == 1
    monkeypatch.setattr(F, "contas_com_login", lambda: [1])
    with pytest.raises(SystemExit) as e:
        F.ampliar(v, tmp_path / "x.mp4", confirmo=True)
    assert "conta 3" in str(e.value)
    with pytest.raises(SystemExit) as e:  # vídeo sem ficha e sem link
        F.ampliar(tmp_path / "solto.mp4", tmp_path / "y.mp4", confirmo=True)
    assert "flow.json" in str(e.value)
    F.usar(1)


def test_menu_com_refazer_extensao_nao_culpa_o_plano():
    assert F.aviso_do_menu_estender("Estender\nRefazer extensão", True) == F.JA_ESTENDIDO
    assert F.aviso_do_menu_estender("Refazer extensão\nTransição", False) == F.JA_ESTENDIDO
    assert "já foi estendido" in F.JA_ESTENDIDO and "planos pagos" not in F.JA_ESTENDIDO
    assert F.aviso_do_menu_estender("Transição", False) == F.SEM_ESTENDER
    assert F.aviso_do_menu_estender("Estender\nTransição", True) is None


def test_saldo_curto_manda_esperar_ou_encurtar():
    with pytest.raises(SystemExit) as e:
        F.conferir_gasto(20, 30)
    assert "espere os créditos renovarem ou use menos segundos" in str(e.value) and "Veo" not in str(e.value)


class _Grade:
    """Página de mentira para a espera da geração: a grade mostra `tiles`."""
    def __init__(self, tiles):
        self.tiles = list(tiles)

    def evaluate(self, js, *a):
        return self.tiles if js == F.JS_TILES else []

    def wait_for_timeout(self, ms):
        pass

    def reload(self):
        pass


def test_video_que_nao_aparece_a_tempo_deixa_marcador_e_depois_so_procura(tmp_path, monkeypatch):
    """Sem o marcador, rodar de novo geraria e cobraria outra vez."""
    cliques = []
    for nome, f in {"_falhas": lambda pg: [], "_desligar_agente": lambda pg: None,
                    "_escrever_comando": lambda *a, **k: None, "_conferir_geracao_direta": lambda pg: None,
                    "_clicar": lambda pg, chave: cliques.append(chave)}.items():
        monkeypatch.setattr(F, nome, f)
    monkeypatch.setattr(F, "ESPERA_GERACAO_MS", -1000)
    velho = {"src": "x", "nome": "Vídeo antigo"}
    pg, destino = _Grade([velho]), tmp_path / "v.mp4"
    with pytest.raises(SystemExit) as e:
        F._enviar_e_baixar(pg, "p", "video", destino)
    assert "Quando falhar" in str(e.value) and "flow.py saldo" in str(e.value) and cliques == ["gerar"]
    m = F.ler_marcador(destino)
    assert m["esgotado"] and m["nome"] is None and m["antes"] == {"Vídeo antigo": 1}
    _, custo = F.plano_do_lote([{"tipo": "video", "prompt": "p", "saida": "v.mp4", "segundos": 8}], tmp_path)
    assert custo == 0  # o lote não cobra de novo
    with pytest.raises(SystemExit) as e:  # rodou de novo e ainda não apareceu nada: para, sem gerar
        F._enviar_e_baixar(pg, "p", "video", destino)
    assert "apague" in str(e.value) and cliques == ["gerar"] and F.ler_marcador(destino)["esgotado"]
    pg.tiles = [{"src": "y", "nome": "Vídeo novo"}, velho]  # apareceu: guarda o nome e só baixa
    monkeypatch.setattr(F, "_mostrar_tipo", lambda pg, tipo: (_ for _ in ()).throw(RuntimeError("baixando")))
    with pytest.raises(RuntimeError, match="baixando"):
        F._enviar_e_baixar(pg, "p", "video", destino)
    assert F.ler_marcador(destino)["nome"] == "Vídeo novo" and cliques == ["gerar"]
    imagem = tmp_path / "i.jpg"  # imagem não gasta crédito: sem marcador, rodar de novo gera outra
    with pytest.raises(SystemExit) as e:
        F._enviar_e_baixar(_Grade([]), "p", "image", imagem)
    assert "Quando falhar" in str(e.value) and not F.marcador(imagem).exists()


def test_outro_angulo_usa_a_imagem_que_ja_existe(tmp_path):
    proj = {"titulo": "Diálogo", "cenas": [
        {"descricao": "Ela pergunta", "segundos": 8, "prompt_imagem": "img1", "prompt_video": "vid1", "transicao": "corte"},
        {"descricao": "Ele responde", "segundos": 8, "imagem": "cena01.jpg", "prompt_video": "vid2 over-the-shoulder"}]}
    assert [i["saida"] for i in F.itens_do_projeto(proj, "imagens")] == ["cena01.jpg"]
    assert [x["imagem"] for x in F.itens_do_projeto(proj, "videos")] == ["cena01.jpg", "cena01.jpg"]
    (tmp_path / "cena01.jpg").write_bytes(b"x")
    html = F.html_storyboard(proj, tmp_path)
    assert "Não gera imagem: usa cena01.jpg" in html and "Aprova a imagem e os 48 créditos dos vídeos?" in html
    with pytest.raises(SystemExit) as e:
        F.resumo_do_projeto({"cenas": [{**proj["cenas"][1], "prompt_imagem": "outra"}]})
    assert "não os dois" in str(e.value)


def test_sem_preferencias_pergunta_o_plano(capsys):
    F.main(["preferencias"])
    saida = capsys.readouterr().out
    assert "Sem preferências" in saida and "pago ou gratuito" in saida and "--plano" in saida
    assert "--plano" in F.__doc__ and "caminho completo" in F.__doc__


# ---------- storyboard: momentos, ângulo, fotos do lugar, pergunta e duração final ----------

def test_pergunta_da_etapa_em_cada_momento(tmp_path):
    proj = _proj_com_personagem()
    assert F.pergunta_da_etapa(proj, tmp_path) == ("Posso gerar primeiro a imagem de Ana Luíza (0 créditos), para você "
                                                    "aprovar a aparência antes das cenas?")
    (tmp_path / "personagem_ana_luiza.jpg").write_bytes(b"x")
    assert F.pergunta_da_etapa(proj, tmp_path) == "Posso gerar a imagem (0 créditos)?"
    (tmp_path / "cena01.jpg").write_bytes(b"x")
    assert F.pergunta_da_etapa(proj, tmp_path) == "Aprova a imagem e os 30 créditos dos vídeos?"
    assert F.pergunta_da_etapa(PROJETO, tmp_path) == "Aprova as 2 imagens e os 36 créditos dos vídeos?"
    assert F.pergunta_da_etapa({"cenas": [{"segundos": 8, "prompt_imagem": "i"}]}, tmp_path) == "Aprova a imagem?"
    assert "<p>Aprova a imagem e os 30 créditos dos vídeos?</p>" in F.html_storyboard(proj, tmp_path)  # no rodapé


def test_duracao_final_desconta_0_4_s_por_transicao():
    def cenas(*trans):
        return F.resumo_do_projeto({"cenas": [{"segundos": 10, "prompt_video": "v", "transicao": t} for t in trans]})["cenas"]
    assert F.texto_da_duracao_final(cenas("suave", "corte", "aproximar")) == "29,6 s"  # a da última cena não conta
    assert F.texto_da_duracao_final(cenas("corte", "corte", "corte")) == "30 s"
    assert F.texto_da_duracao_final(cenas(*["suave"] * 16)) == "154 s"  # 160 - 15 x 0,4, sem o 153,99999...
    assert F.duracao_final(cenas("suave", "suave")) == pytest.approx(19.6)
    assert F.texto_da_duracao_final([]) == "0 s"


def test_cenas_seguidas_no_mesmo_cenario_viram_um_momento(tmp_path):
    proj = {"titulo": "Comercial", "cenas": [_cena("Chega", cenario="Academia"), _cena("Treina", cenario="Academia"),
                                             _cena("Sai", cenario="Rua"), _cena("Volta", cenario="Academia")]}
    momentos = F.html_storyboard(proj, tmp_path).split('<section class="parte momento">')[1:]
    assert len(momentos) == 3  # Academia (1 e 2), Rua (3) e Academia de novo (4): só as seguidas se juntam
    assert "<h2>Academia</h2>" in momentos[0] and "<b>0–16 s</b>Cenas 1 e 2" in momentos[0]
    assert '<li id="cena-1">' in momentos[0] and '<li id="cena-2">' in momentos[0]
    assert "<h2>Rua</h2>" in momentos[1] and "<b>16–24 s</b>Cena 3" in momentos[1]
    assert "<h2>Academia</h2>" in momentos[2] and '<li id="cena-4">' in momentos[2]
    sem = {"titulo": "x", "cenas": [_cena("Chega"), _cena("Treina")]}  # sem cenário: cada cena é um momento
    momentos = F.html_storyboard(sem, tmp_path).split('<section class="parte momento">')[1:]
    assert len(momentos) == 2 and "<h2>Chega</h2>" in momentos[0] and "<h2>Treina</h2>" in momentos[1]


def test_sem_plano_o_angulo_vem_da_linha_camera(tmp_path):
    video = 'Create a video.\nCAMERA: Close-up of her hands, slow push in. Then it holds.\nDialogue: "Oi"'
    proj = {"titulo": "x", "cenas": [_cena("a", prompt_video=video), _cena("b", prompt_video=video, plano="Plano aberto da sala")]}
    html = F.html_storyboard(proj, tmp_path)
    cena1, cena2 = _cena_na_pagina(html, 1), _cena_na_pagina(html, 2)
    assert "<p class=angulo do-prompt" in cena1 and "<span>Close-up of her hands, slow push in.</span>" in cena1
    assert "Then it holds" not in cena1  # só a primeira frase
    assert "<p class=angulo>" in cena2 and "<span>Plano aberto da sala</span>" in cena2 and "Close-up" not in cena2
    sem_camera = F.html_storyboard({"titulo": "x", "cenas": [_cena("a")]}, tmp_path)
    assert "<p class=angulo" not in sem_camera  # sem plano e sem CAMERA: nada de ângulo inventado


def test_fotos_do_lugar_aparecem_no_topo(tmp_path):
    (tmp_path / "ref").mkdir()
    (tmp_path / "ref" / "salao.jpg").write_bytes(b"x")
    proj = {"titulo": "x", "fotos_do_lugar": ["ref/salao.jpg"], "cenas": [_cena("a", cenario="Salão")]}
    html = F.html_storyboard(proj, tmp_path)
    topo = _bloco_do_topo(html)
    assert 'src="ref/salao.jpg"' in topo and "Foto do lugar que você mandou" in topo and "<h2>Onde acontece</h2>" in topo
    assert html.index("<section class='parte refs'>") < html.index('class="parte tempo"') < html.index('<li id="cena-1">')
    assert "ref/salao.jpg" not in html.split("<section class='parte prompts'>")[1]  # não vai para o Flow


@pytest.mark.parametrize("continuidade", [None, True, "quadro"])
def test_campos_so_de_exibicao_nao_entram_no_lote_nem_no_prompt(tmp_path, continuidade):
    base = {"titulo": "x", "personagens": [{"nome": "Ana", "prompt_imagem": "retrato"}],
            "cenas": [_cena("a", fala="Oi", referencias=["personagem_ana.jpg"],
                            prompt_video='Create a video.\nCAMERA: Close-up.\nDialogue: "Oi"'),
                      {"descricao": "b", "segundos": 8, "fala": "Tchau", "prompt_video": 'ACTION: she waves.\nDialogue: "Tchau"'}]}
    if continuidade:
        base["continuidade"] = continuidade
    com = json.loads(json.dumps(base))
    com["fotos_do_lugar"] = ["ref/lugar_SO_PARA_VER.jpg"]
    for c in com["cenas"]:
        c.update(cenario="Cenario SO_PARA_VER", plano="Plano SO_PARA_VER")
    for etapa in ("personagens", "imagens", "videos"):
        itens = F.itens_do_projeto(com, etapa)
        assert itens == F.itens_do_projeto(base, etapa) and "SO_PARA_VER" not in json.dumps(itens)
    pagina = F.html_storyboard(com, tmp_path)
    assert all(x in pagina for x in ("Cenario SO_PARA_VER", "Plano SO_PARA_VER", "lugar_SO_PARA_VER"))  # a página mostra
    assert "SO_PARA_VER" not in pagina.split("<section class='parte prompts'>")[1]  # nenhum prompt leva


def test_pagina_sem_personagem_nem_foto_nao_mostra_o_bloco_do_topo(tmp_path):
    html = F.html_storyboard({"titulo": "x", "cenas": [_cena("a"), _cena("b")]}, tmp_path)
    assert "parte refs" not in html and not _bloco_do_topo(html)
    assert not any(t in html for t in ("Quem aparece", "Onde acontece", "Fotos de referência"))
    assert html.index("<ul class=fichas>") < html.index('class="parte tempo"')  # do título direto para a linha do tempo


def test_textos_do_projeto_saem_escapados(tmp_path):
    mau = "<script>alert(1)</script>"
    (tmp_path / "cena01.jpg").write_bytes(b"x")
    proj = {"titulo": mau, "estilo": mau, "personagens": [{"nome": mau, "prompt_imagem": mau}],
            "fotos_do_lugar": ['ref/x"><script>alert(1)</script>.jpg'],
            "cenas": [_cena(mau + '" onload="x', fala=mau, cenario=mau, plano=mau, prompt_imagem=mau, prompt_video=mau,
                            transicao=mau),
                      _cena("b", fala=f"A aluna: {mau}\nO pai: {mau}")]}
    html = F.html_storyboard(proj, tmp_path)
    assert "<script>alert" not in html and "alert(1)</script>" not in html and '" onload="x' not in html
    assert html.count("<script>") == 1  # só o do botão Copiar
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
