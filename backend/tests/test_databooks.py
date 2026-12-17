"""Databook: geração do PDF, conferência e controle de envio ao cliente (Enviado-DB). Tudo com dados fictícios."""
import io
import os
import time
import uuid
from datetime import date, datetime

import pymupdf
import pytest
from conftest import desenho_exemplo, lote_exemplo
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy import select

from app import api_databooks, fluxo
from app.databook_pdf import comprimir_ate, comprimir_pdf, limpar_titulo, normalizar
from app.models import Anexo, Auditoria, DatabookEnviado, Evento, OrdemProducao, Parametro, Registro, Usuario

ARQ_PIN = "Databook_DB-26-4-900001-PIN_Rev0.pdf"


# ---------------------------------------------------------------- montagem do cenário


def _pdf(*linhas: str, paginas: int = 1) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for _ in range(paginas):
        y = 780
        for linha in linhas:
            c.drawString(72, y, linha)
            y -= 20
        c.showPage()
    c.save()
    return buf.getvalue()


def _png(largura: int = 300, altura: int = 200) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (largura, altura), (200, 30, 30)).save(buf, format="PNG")
    return buf.getvalue()


def _anexar(db, pasta, lote, etapa, nome, conteudo, sub="", **extra):
    relativo = f"lotes/{lote.id}/anexos/{uuid.uuid4().hex[:8]}_{nome.replace(' ', '_')}"
    (pasta / relativo).parent.mkdir(parents=True, exist_ok=True)
    (pasta / relativo).write_bytes(conteudo)
    anexo = Anexo(lote_id=lote.id, etapa=etapa, sub=sub, nome=nome, arquivo=relativo, quando=datetime(2026, 11, 21, 9, 0), **extra)
    db.add(anexo)
    db.commit()
    return anexo


def _concluir(db, lote):
    """Registro aprovado em todas as etapas que se aplicam ao tipo (lote concluído)."""
    for etapa in fluxo.ETAPAS:
        if etapa.aplicavel(lote.tipo):
            for sub in etapa.subs_de(lote.tipo):
                db.add(Registro(lote_id=lote.id, etapa=etapa.chave, sub=sub, status="aprovado",
                                quando=datetime(2026, 11, 21, 9, 0), responsavel="Fulano"))  # fmt: skip
    db.commit()


def _op(db, op="900001", tipo="PIN") -> None:
    """A OP fictícia no cadastro: sem ela o databook não é gerado."""
    db.add(OrdemProducao(op=op, cliente="CLIENTE EXEMPLO", tipo=tipo))
    db.commit()


def _lote_pin_completo(db, pasta):
    db.add(OrdemProducao(op="900001", cliente="EXEMPLO INDUSTRIAL S.A.", coditem="12345", projeto="PROJETO EXEMPLO",
                         po="PO-123", descricao="INSTR. CONTROLE TRAVAMENTO PIN 18-24 EXEMPLO", tipo="PIN"))  # fmt: skip
    lote = lote_exemplo(db, coditem="12345", corrida="M999/26")
    ref = "OP 900001 - Lote 26-4-900001"
    _anexar(db, pasta, lote, "receb_mp", "01 Certificado MP.pdf", _pdf("CERTIFICADO MP", ref))
    _anexar(db, pasta, lote, "trat_termico", "Relatorio TT.pdf", _pdf("RELATORIO TT", ref, paginas=2))
    _anexar(db, pasta, lote, "dureza", "Relatorio Dureza.pdf", _pdf("RELATORIO DUREZA", ref))
    _anexar(db, pasta, lote, "lab_ext", "Laudo Tracao Charpy.pdf", _pdf("LAUDO LABORATORIO", ref))  # sem sub: vale para as duas
    _anexar(db, pasta, lote, "usinagem", "Foto usinagem.png", _png())
    _anexar(db, pasta, lote, "dim_final", "RIP-33A.pdf", _pdf("DIMENSIONAL", ref))
    _anexar(db, pasta, lote, "lp", "Liquido penetrante.pdf", _pdf("LIQUIDO PENETRANTE", ref))
    _anexar(db, pasta, lote, "fosfato", "Certificado fosfato.pdf", _pdf("CERTIFICADO FOSFATO", ref))
    _anexar(db, pasta, lote, "visual", "Relatorio Visual.pdf", _pdf("VISUAL ANTIGO", ref))
    visual_novo = _pdf("VISUAL NOVO", ref)
    _anexar(db, pasta, lote, "visual", "Relatorio Visual.pdf", visual_novo)  # mesmo nome, outro relatório: entram os dois
    _anexar(db, pasta, lote, "visual", "Relatorio Visual.pdf", visual_novo)  # o mesmo documento de novo: entra uma vez
    _anexar(db, pasta, lote, "visual", "Foto interna.pdf", _pdf("FOTO INTERNA"), apenas_registro=True)
    _anexar(db, pasta, lote, "lp", "Errado.pdf", _pdf("ANEXO REMOVIDO"), removido_em=datetime(2026, 11, 21, 10, 0))
    _anexar(db, pasta, lote, "embalagem", "10-Certificado Parafuso.pdf", _pdf("CERTIFICADO PARAFUSO", ref))
    _concluir(db, lote)
    return lote


def _aprovador(como, db, pasta, com_assinatura=True):
    como(modulos=["qualidade"], pode_aprovar=True, login="aprovador", nome="Beltrano Aprovador")
    usuario = db.scalar(select(Usuario).where(Usuario.login == "aprovador"))
    usuario.cargo = "Gerente da Qualidade"
    if com_assinatura:
        (pasta / "assinaturas").mkdir(parents=True, exist_ok=True)
        (pasta / "assinaturas" / "aprovador.png").write_bytes(_png(400, 120))
        usuario.assinatura_arquivo = "assinaturas/aprovador.png"
    db.commit()
    return usuario


def _gerar(cliente, csrf, lote_id, aprovador_id, data="2026-11-24", **extra):
    corpo = {"data_aprovacao": data, "aprovador_id": aprovador_id, **extra}
    return cliente.post(f"/api/databooks/lote/{lote_id}/gerar", json=corpo, headers={"X-CSRF-Token": csrf})


def _paginas(conteudo: bytes) -> list[str]:
    with pymupdf.open(stream=conteudo, filetype="pdf") as doc:
        return [pagina.get_text() for pagina in doc]


# ---------------------------------------------------------------- geração


def test_gera_databook_com_capa_indice_secoes_e_rodape(como, db, pasta_arquivos):
    lote = _lote_pin_completo(db, pasta_arquivos)
    aprovador = _aprovador(como, db, pasta_arquivos)
    qualidade, csrf = como(modulos=["qualidade"], nome="Fulano Elaborador")

    r = _gerar(qualidade, csrf, lote.id, aprovador.id)
    assert r.status_code == 201, r.text
    resposta = r.json()
    assert resposta["arquivo"] == ARQ_PIN and resposta["revisao"] == 0
    assert resposta["alertas"] == [  # os dois relatórios visuais de mesmo nome entram, com aviso para conferir
        "[NOME ] Inspecao Visual e Marcacao Laser: 2 documentos com o nome 'Relatorio_Visual.pdf' entraram; se um "
        "substitui o outro, remova o antigo na etapa e gere de novo"
    ]

    pdf = (pasta_arquivos / f"lotes/{lote.id}/databook/saida/{ARQ_PIN}").read_bytes()
    assert pdf.startswith(b"%PDF")
    # cópia na pasta da OP (a antiga DATABOOK\LOTE-OP...) e o relatório de conferência
    assert (pasta_arquivos / f"databooks/LOTE-OP900001-PIN/{ARQ_PIN}").read_bytes() == pdf
    relatorio = (pasta_arquivos / f"lotes/{lote.id}/databook/saida/Relatorio_Conferencia_DB-26-4-900001-PIN_Rev0.txt").read_text("utf-8")
    assert "ALERTAS" in relatorio and "[NOME ] Inspecao Visual e Marcacao Laser: 2 documentos" in relatorio

    paginas = _paginas(pdf)
    capa = paginas[0]
    for texto in ("DATABOOK", "Dossiê de Qualidade do Produto", "Exemplo", "PROJETO EXEMPLO", "PIN 18-24 EXEMPLO", "PO-123",
                  "26-4-900001", "72", "DB-26-4-900001", "24/11/2026", "Fulano Elaborador", "Beltrano Aprovador",
                  "Gerente da Qualidade", "AçoKorte Indústria Metalúrgica e Comércio"):  # fmt: skip
        assert texto in capa, texto
    assert "Página" not in capa  # a capa não é numerada
    assert "ÍNDICE" in paginas[1] and "1. Certificado Composicao Quimica" in paginas[1]
    assert f"Página 2 de {len(paginas)}" in paginas[1] and "Exemplo - PROJETO EXEMPLO" in paginas[1]
    tudo = "\n".join(paginas)
    for secao in ("CERTIFICADO COMPOSICAO QUIMICA", "RELATORIO TRATAMENTO TERMICO", "RELATORIO DUREZA HRC", "ENSAIO DE TRACAO",
                  "ENSAIO DE IMPACTO CHARPY", "RELATORIO DIMENSIONAL", "ENSAIO LIQUIDO PENETRANTE",
                  "CERTIFICADO FOSFATO DE MANGANES", "INSPECAO VISUAL E MARCACAO LASER", "EMBALAGEM E PARAFUSOS"):  # fmt: skip
        assert secao in tudo, secao
    assert "10. Embalagem e Parafusos" in paginas[1] and "CERTIFICADO PARAFUSO" in tudo  # etapa 8 (embalagem) entra
    assert tudo.count("LAUDO LABORATORIO") == 2  # laudo sem subdivisão entra em tração e em Charpy
    assert tudo.count("VISUAL ANTIGO") == 1 and tudo.count("VISUAL NOVO") == 1
    assert "FOTO INTERNA" not in tudo and "ANEXO REMOVIDO" not in tudo
    # capa (1) + índice (1) + 10 separadores + 13 páginas de documento (TT tem 2; a foto vira 1 página; 2 relatórios visuais)
    assert len(paginas) == 2 + 10 + 13

    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        assert len(doc[0].get_images()) == 2  # logo + assinatura digital do aprovador
        links = doc[1].get_links()
        assert len(links) == 10 and links[0]["page"] == 2  # o índice leva à seção 1 (página 3)
        marcadores = [t[1] for t in doc.get_toc()]
        assert marcadores[:3] == ["Capa", "Índice", "1. Certificado Composicao Quimica"]

    db.expire_all()
    assert db.scalar(select(Evento.texto).where(Evento.lote_id == lote.id)) == "Databook gerado (rev. 0)"
    auditoria = db.scalar(select(Auditoria).where(Auditoria.acao == "GERAR"))
    assert auditoria.lote_id == lote.id and auditoria.detalhes["aprovado_por"] == "Beltrano Aprovador"

    # nova revisão: Rev 1, sem mexer na Rev 0
    r = _gerar(qualidade, csrf, lote.id, aprovador.id, produto="CHAVETA PIN EXEMPLO")
    assert r.status_code == 201 and r.json()["revisao"] == 1
    assert (pasta_arquivos / f"lotes/{lote.id}/databook/saida/{ARQ_PIN}").read_bytes() == pdf
    info = qualidade.get(f"/api/databooks/lote/{lote.id}").json()
    assert info["databook"]["revisao"] == 1 and [r["revisao"] for r in info["revisoes"]] == [1, 0]
    assert info["capa"]["proxima_revisao"] == 2 and info["concluido"] is True
    baixado = qualidade.get(f"/api/databooks/lote/{lote.id}/pdf")
    assert baixado.status_code == 200 and "CHAVETA PIN EXEMPLO" in _paginas(baixado.content)[0]
    antigo = qualidade.get(f"/api/databooks/lote/{lote.id}/pdf", params={"arquivo": ARQ_PIN})
    assert antigo.content == pdf


def test_ark_sem_tracao_dureza_e_com_oxidacao_negra(como, db, pasta_arquivos):
    # Sem código digitado no cadastro: o código do desenho é achado na descrição
    desenho_exemplo(db, "55555", "ARK 18-24 EXEMPLO DES ABC-DE-ARK-99-99 REV 0")
    lote = lote_exemplo(db, numero="26-4-900003", op="900003", tipo="ARK", coditem="55555")
    _op(db, "900003", "ARK")
    _anexar(db, pasta_arquivos, lote, "receb_mp", "Certificado.pdf", _pdf("MP"))
    _anexar(db, pasta_arquivos, lote, "lab_ext", "Charpy.pdf", _pdf("CHARPY ARK"))
    _anexar(db, pasta_arquivos, lote, "fosfato", "Oxidacao.pdf", _pdf("OXIDACAO"))
    _anexar(db, pasta_arquivos, lote, "embalagem", "6-Parafusos M10.pdf", _pdf("PARAFUSO ARK"))
    _anexar(db, pasta_arquivos, lote, "embalagem", "7-Apendice lotes.pdf", _pdf("APENDICE LOTES"))
    _concluir(db, lote)
    aprovador = _aprovador(como, db, pasta_arquivos, com_assinatura=False)
    qualidade, csrf = como(modulos=["qualidade"])

    info = qualidade.get(f"/api/databooks/lote/{lote.id}").json()
    # Na capa vai o número do desenho (só a revisão muda de forma); o nome do ARK fica como opção
    assert info["capa"]["produto"] == "ABC-DE-ARK-99-99 Rev.0"
    assert info["capa"]["produto_sugestoes"] == ["ABC-DE-ARK-99-99 Rev.0", 'ANTI-ROTATIONAL KEY 18-24"']
    r = _gerar(qualidade, csrf, lote.id, aprovador.id)
    assert r.status_code == 201, r.text
    tudo = "\n".join(_paginas((pasta_arquivos / f"lotes/{lote.id}/databook/saida/{r.json()['arquivo']}").read_bytes()))
    assert "CERTIFICADO OXIDACAO NEGRA" in tudo and "FOSFATO" not in tudo
    assert "ENSAIO DE TRACAO" not in tudo and tudo.count("CHARPY ARK") == 1
    assert tudo.index("PARAFUSO ARK") < tudo.index("APENDICE LOTES")  # os dois da embalagem, na ordem dos nomes
    assert "ABC-DE-ARK-99-99 Rev.0" in tudo and "ANTI-ROTATIONAL KEY" not in tudo
    # o checklist do ARK não cobra dureza nem tração
    alertas = r.json()["alertas"]
    assert not any("dureza" in a or "tracao" in a for a in alertas)
    assert any("termico" in a for a in alertas) and any("oxidacao" not in a for a in alertas)


def test_alertas_de_checklist_e_arquivo_com_problema(como, db, pasta_arquivos):
    lote = lote_exemplo(db)
    _op(db)
    _anexar(db, pasta_arquivos, lote, "receb_mp", "Certificado.pdf", _pdf("MP"))
    _anexar(db, pasta_arquivos, lote, "trat_termico", "Corrompido.pdf", b"%PDF-1.4 isto nao e um pdf")
    sumido = _anexar(db, pasta_arquivos, lote, "lp", "Sumiu.pdf", _pdf("LP"))
    (pasta_arquivos / sumido.arquivo).unlink()
    _concluir(db, lote)
    aprovador = _aprovador(como, db, pasta_arquivos, com_assinatura=False)
    qualidade, csrf = como(modulos=["qualidade"])

    r = _gerar(qualidade, csrf, lote.id, aprovador.id)
    assert r.status_code == 201, r.text
    alertas = r.json()["alertas"]
    assert "[FALTA] Nenhum documento na seção de 'dureza' (checklist)" in alertas
    assert any(a.startswith("[ERRO ] Arquivo ignorado: Relatorio Tratamento Termico/Corrompido.pdf") for a in alertas)
    assert any("Sumiu.pdf: arquivo não encontrado no servidor" in a for a in alertas)
    assert "[VAZIA] Seção sem documentos: Relatorio Tratamento Termico" in alertas
    assert qualidade.get(f"/api/databooks/lote/{lote.id}").json()["alertas"] == alertas


def test_charpy_anexado_em_tracao_avisa_e_entra_no_indice_depois_de_trocar_o_ensaio(como, db, pasta_arquivos):
    """Laudo de Charpy anexado no ensaio de tração fica dentro da seção de tração, e o índice fica sem a do Charpy.
    O nome do arquivo não basta para o checklist; com o ensaio trocado, a revisão nova tem as duas seções."""
    lote = lote_exemplo(db)
    _op(db)
    _anexar(db, pasta_arquivos, lote, "lab_ext", "Laudo tracao.pdf", _pdf("LAUDO TRACAO"), sub="tracao")
    charpy = _anexar(db, pasta_arquivos, lote, "lab_ext", "Laudo CHARPY.pdf", _pdf("LAUDO CHARPY"), sub="tracao")
    _concluir(db, lote)
    aprovador = _aprovador(como, db, pasta_arquivos, com_assinatura=False)
    qualidade, csrf = como(modulos=["qualidade"])

    def indice(resposta) -> str:
        pdf = (pasta_arquivos / f"lotes/{lote.id}/databook/saida/{resposta.json()['arquivo']}").read_bytes()
        return _paginas(pdf)[1]

    r = _gerar(qualidade, csrf, lote.id, aprovador.id)
    assert r.status_code == 201, r.text
    alertas = r.json()["alertas"]
    assert "[FALTA] Nenhum documento na seção de 'charpy' (checklist)" in alertas
    assert "[LUGAR] Ensaio de Tracao/Laudo_CHARPY.pdf: o nome cita 'charpy', confira se foi anexado no lugar certo" in alertas
    assert "1. Ensaio de Tracao" in indice(r) and "Charpy" not in indice(r)

    trocou = qualidade.post(f"/api/anexos/{charpy.id}/ensaio", json={"sub": "charpy"}, headers={"X-CSRF-Token": csrf})
    assert trocou.status_code == 200, trocou.text
    r = _gerar(qualidade, csrf, lote.id, aprovador.id)
    assert r.status_code == 201 and r.json()["revisao"] == 1
    assert not any("charpy" in a for a in r.json()["alertas"])
    assert "1. Ensaio de Tracao" in indice(r) and "2. Ensaio de Impacto Charpy" in indice(r)


def test_cada_item_do_checklist_esta_no_titulo_da_sua_secao():
    """O checklist procura o item no título da seção: uma seção nova precisa ter a palavra dela no título."""
    pares = [(pasta, palavra) for pasta, palavra, _ in api_databooks.SECOES_DB] + list(api_databooks.SECOES_POR_TIPO.values())
    for pasta, palavra in pares:
        assert normalizar(palavra) in normalizar(limpar_titulo(pasta)), pasta


# ---------------------------------------------------------------- tamanho máximo (10 MB para o cliente)


def _foto(largura: int, altura: int) -> bytes:
    """Foto de celular: ruído não comprime, como uma foto de verdade."""
    buf = io.BytesIO()
    canais = [Image.effect_noise((largura, altura), 80) for _ in range(3)]  # colorida: milhares de cores
    Image.merge("RGB", canais).save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def _assinatura() -> bytes:
    img = Image.new("RGBA", (1200, 400), (0, 0, 0, 0))
    for x in range(100, 1100):
        img.putpixel((x, 200 + (x % 40) - 20), (20, 20, 120, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_compressao_reduz_fotos_pequenas_e_imagem_sem_compressao_e_preserva_assinatura():
    doc = pymupdf.open()
    pagina = doc.new_page(width=595, height=842)
    pagina.insert_image(pymupdf.Rect(40, 40, 184, 148), stream=_foto(2400, 1800))  # 2" de largura: 1200 dpi
    desenho = Image.new("RGB", (900, 600), "white")
    for y in range(0, 600, 12):
        for x in range(900):
            desenho.putpixel((x, y), (0, 0, 0))
    buf = io.BytesIO()
    desenho.save(buf, format="PNG")
    bruta = pagina.insert_image(pymupdf.Rect(200, 40, 344, 136), stream=buf.getvalue())  # 450 dpi, gravada sem compressão
    doc.update_stream(bruta, desenho.tobytes(), compress=False)
    doc.xref_set_key(bruta, "Filter", "null")
    doc.xref_set_key(bruta, "DecodeParms", "null")
    pagina.insert_image(pymupdf.Rect(40, 700, 184, 748), stream=_assinatura())  # assinatura com transparência
    opaca = Image.open(io.BytesIO(_foto(1600, 1000))).convert("RGBA")  # foto com camada de transparência toda opaca
    buf = io.BytesIO()
    opaca.save(buf, format="PNG")
    pagina.insert_image(pymupdf.Rect(200, 700, 344, 790), stream=buf.getvalue())  # 800 dpi
    original = doc.tobytes()

    menor = comprimir_pdf(original)
    assert len(menor) < len(original) / 3
    with pymupdf.open(stream=menor, filetype="pdf") as saida:
        imagens = saida[0].get_images(full=True)
    assinatura = [img for img in imagens if img[2] == 1200]
    assert len(assinatura) == 1 and assinatura[0][1] != 0  # a assinatura ficou como estava, com a transparência
    resto = [img for img in imagens if img[2] != 1200]
    assert len(resto) == 3 and all(img[2] <= 441 for img in resto)  # o resto: até 220 dpi num quadro de 2"
    assert sorted(img[8] for img in resto) == ["DCTDecode", "DCTDecode", "FlateDecode"]  # fotos em JPEG; desenho sem perda
    assert all(img[1] == 0 for img in resto)  # a camada toda opaca da foto saiu


def test_compressao_sobe_de_nivel_ate_caber_no_limite():
    doc = pymupdf.open()
    doc.new_page(width=595, height=842).insert_image(pymupdf.Rect(0, 0, 595, 842), stream=_foto(2480, 3508))  # A4, 300 dpi
    original = doc.tobytes()
    leve = comprimir_ate(original, None)  # sem limite: só o primeiro nível (150 dpi)
    assert len(leve) < len(original)
    assert len(comprimir_ate(original, len(leve) - 1)) <= len(leve) - 1  # um nível mais forte coube
    assert len(comprimir_ate(original, 1000)) > 1000  # nem o mais forte cabe: devolve o menor e quem chama recusa


def test_databook_acima_do_tamanho_maximo_nao_e_gerado(como, db, pasta_arquivos):
    lote = _lote_pin_completo(db, pasta_arquivos)
    aprovador = _aprovador(como, db, pasta_arquivos)
    qualidade, csrf = como(modulos=["qualidade"])
    assert api_databooks.tamanho_maximo(db) == 10_000_000  # padrão: 10 MB
    db.add(Parametro(chave="databook_tamanho_max_mb", valor="0,005", alterado_por="teste"))  # 5 mil bytes
    db.commit()
    assert api_databooks.tamanho_maximo(db) == 5_000

    r = _gerar(qualidade, csrf, lote.id, aprovador.id)
    assert r.status_code == 422, r.text
    detalhe = r.json()["detail"]
    assert "acima do limite de 0,0 MB" in detalhe and "Os documentos mais pesados são: " in detalhe
    assert "Reduza esses arquivos" in detalhe
    assert not (pasta_arquivos / f"lotes/{lote.id}/databook/saida").exists()
    assert db.scalar(select(Auditoria).where(Auditoria.acao == "GERAR")) is None

    db.get(Parametro, "databook_tamanho_max_mb").valor = "dez"  # valor inválido: vale o padrão
    db.commit()
    assert api_databooks.tamanho_maximo(db) == 10_000_000
    assert _gerar(qualidade, csrf, lote.id, aprovador.id).status_code == 201


def test_bloqueios_da_geracao(como, db, pasta_arquivos):
    lote = lote_exemplo(db)
    _anexar(db, pasta_arquivos, lote, "receb_mp", "Certificado.pdf", _pdf("MP"))
    aprovador = _aprovador(como, db, pasta_arquivos, com_assinatura=False)
    qualidade, csrf = como(modulos=["qualidade"], login="semaprovar")
    sem_poder = db.scalar(select(Usuario).where(Usuario.login == "semaprovar"))

    r = _gerar(qualidade, csrf, lote.id, aprovador.id)
    assert r.status_code == 409 and "todas as etapas" in r.json()["detail"]
    _concluir(db, lote)
    r = _gerar(qualidade, csrf, lote.id, aprovador.id)
    assert r.status_code == 422 and "OP 900001 deste lote não existe no cadastro" in r.json()["detail"]  # OP digitada errada
    assert not (pasta_arquivos / f"lotes/{lote.id}/databook").exists()
    _op(db)
    r = _gerar(qualidade, csrf, lote.id, aprovador.id, data=None)
    assert r.status_code == 422 and "DATA DE APROVAÇÃO" in r.json()["detail"]
    r = _gerar(qualidade, csrf, lote.id, sem_poder.id)
    assert r.status_code == 422 and "Aprovado por" in r.json()["detail"]
    assert qualidade.get(f"/api/databooks/lote/{lote.id}/pdf").status_code == 404
    assert qualidade.get(f"/api/databooks/lote/{lote.id}/conferencia").status_code == 404

    vazio = lote_exemplo(db, numero="26-4-900009", op="900009")
    _op(db, "900009")
    _concluir(db, vazio)
    r = _gerar(qualidade, csrf, vazio.id, aprovador.id)
    assert r.status_code == 422 and "Nenhum documento" in r.json()["detail"]
    assert not (pasta_arquivos / f"lotes/{vazio.id}/databook").exists()


def test_revisao_nunca_sobrescreve_pdf_da_pasta_da_op(como, db, pasta_arquivos):
    """PDF trazido do sistema antigo na pasta da OP, sem o da pasta do lote: a geração continua a numeração."""
    lote = _lote_pin_completo(db, pasta_arquivos)
    antigo = pasta_arquivos / f"databooks/LOTE-OP900001-PIN/{ARQ_PIN}"
    antigo.parent.mkdir(parents=True)
    antigo.write_bytes(b"%PDF-1.4 antigo")
    aprovador = _aprovador(como, db, pasta_arquivos, com_assinatura=False)
    qualidade, csrf = como(modulos=["qualidade"])
    r = _gerar(qualidade, csrf, lote.id, aprovador.id)
    assert r.status_code == 201 and r.json()["revisao"] == 1
    assert antigo.read_bytes() == b"%PDF-1.4 antigo"
    # a revisão que só está na pasta da OP também abre pelo lote; nome fora do padrão não abre nada
    assert qualidade.get(f"/api/databooks/lote/{lote.id}/pdf", params={"arquivo": ARQ_PIN}).content == b"%PDF-1.4 antigo"
    assert qualidade.get(f"/api/databooks/lote/{lote.id}/pdf", params={"arquivo": "../../teste.db"}).status_code == 404


# ---------------------------------------------------------------- conferência


def test_conferencia_aponta_pagina_com_op_errada(como, db, pasta_arquivos):
    lote = _lote_pin_completo(db, pasta_arquivos)
    _anexar(db, pasta_arquivos, lote, "dim_final", "Trocado.pdf", _pdf("RELATORIO DA OP 900002", "Lote 26-4-900002"))
    aprovador = _aprovador(como, db, pasta_arquivos, com_assinatura=False)
    qualidade, csrf = como(modulos=["qualidade"])
    assert _gerar(qualidade, csrf, lote.id, aprovador.id).status_code == 201

    r = qualidade.get(f"/api/databooks/lote/{lote.id}/conferencia")
    assert r.status_code == 200, r.text
    corpo = r.json()
    resultado = corpo["resultado"]
    assert corpo["arquivo"] == ARQ_PIN and resultado["ok"] is True
    assert resultado["op_esperada"] == "900001" and resultado["lote_esperado"] == "26-4-900001"
    paginas = _paginas((pasta_arquivos / f"lotes/{lote.id}/databook/saida/{ARQ_PIN}").read_bytes())
    pagina_trocada = next(i + 1 for i, texto in enumerate(paginas) if "900002" in texto)
    assert [i["pagina"] for i in resultado["inconsistencias"]] == [pagina_trocada]
    inconsistencia = resultado["inconsistencias"][0]
    assert inconsistencia["ops_erradas"] == ["900002"] and inconsistencia["lotes_errados"] == ["26-4-900002"]
    assert "900002" in inconsistencia["contexto"]
    assert resultado["total_paginas"] == len(paginas)
    assert resultado["paginas_ok"] == resultado["paginas_com_referencia"] - 1


# ---------------------------------------------------------------- controle de envio (Enviado-DB)


def test_marcar_enviado_e_desfazer_sem_apagar_nada(como, db, pasta_arquivos):
    lote = _lote_pin_completo(db, pasta_arquivos)
    aprovador = _aprovador(como, db, pasta_arquivos, com_assinatura=False)
    qualidade, csrf = como(modulos=["qualidade"], nome="Fulano Qualidade")
    cab = {"X-CSRF-Token": csrf}
    assert _gerar(qualidade, csrf, lote.id, aprovador.id).status_code == 201

    painel = qualidade.get("/api/databooks").json()
    assert painel["n_a_enviar"] == 1 and painel["n_enviados"] == 0
    item = painel["a_enviar"][0]
    assert (item["op"], item["tipo"], item["lote"], item["revisao"], item["arquivo"], item["lote_id"]) == (
        "900001", "PIN", "26-4-900001", 0, ARQ_PIN, lote.id)  # fmt: skip
    assert qualidade.get("/api/databooks", params={"tipo": "BOX"}).json()["a_enviar"] == []
    aberto = qualidade.get("/api/databooks/arquivo", params={"op": "900001", "tipo": "PIN", "arquivo": ARQ_PIN})
    assert aberto.status_code == 200 and aberto.content.startswith(b"%PDF")
    assert qualidade.get(f"/api/databooks/lote/{lote.id}").json()["pendente_envio"]["arquivo"] == ARQ_PIN

    envio = {"op": "900001", "tipo": "PIN", "arquivo": ARQ_PIN, "data_envio": "2026-11-24", "destinatario": "  ",
             "nf_saida": "NF 123", "observacoes": "Enviado por e-mail"}  # fmt: skip
    r = qualidade.post("/api/databooks/envios", json=envio, headers=cab)
    assert r.status_code == 422 and "destinatário" in r.json()["detail"]
    envio["destinatario"] = "Fulano (CLIENTE EXEMPLO)"
    r = qualidade.post("/api/databooks/envios", json=envio, headers=cab)
    assert r.status_code == 201, r.text
    criado = r.json()
    assert criado["revisao"] == 0 and criado["lote"] == "26-4-900001" and criado["enviado_por"] == "Fulano Qualidade"
    assert criado["data_envio"] == "2026-11-24" and criado["lote_id"] == lote.id
    # copiado para Enviados; o original continua na pasta da OP
    assert (pasta_arquivos / f"databooks/Enviados/{ARQ_PIN}").is_file()
    assert (pasta_arquivos / f"databooks/LOTE-OP900001-PIN/{ARQ_PIN}").is_file()
    assert qualidade.post("/api/databooks/envios", json=envio, headers=cab).status_code == 409

    painel = qualidade.get("/api/databooks").json()
    assert painel["n_a_enviar"] == 0 and painel["n_enviados"] == 1
    assert painel["enviados"][0]["destinatario"] == "Fulano (CLIENTE EXEMPLO)"
    assert qualidade.get(f"/api/databooks/envios/{criado['id']}/arquivo").content.startswith(b"%PDF")
    info = qualidade.get(f"/api/databooks/lote/{lote.id}").json()
    assert info["pendente_envio"] is None and info["envios"][0]["id"] == criado["id"]
    assert api_databooks.ops_com_databook_enviado(db) == {("900001", "PIN")}
    assert api_databooks.databook_enviado(db, "900001", "pin") is True

    r = qualidade.post(f"/api/databooks/envios/{criado['id']}/desfazer", json={"motivo": ""}, headers=cab)
    assert r.status_code == 422
    r = qualidade.post(f"/api/databooks/envios/{criado['id']}/desfazer", json={"motivo": "Marcado por engano"}, headers=cab)
    assert r.status_code == 200 and r.json()["desfeito_por"] == "Fulano Qualidade"
    assert qualidade.post(f"/api/databooks/envios/{criado['id']}/desfazer", json={"motivo": "De novo"}, headers=cab).status_code == 409
    db.expire_all()
    linha = db.get(DatabookEnviado, criado["id"])
    assert linha is not None and linha.desfeito_em is not None and linha.desfeito_motivo == "Marcado por engano"
    assert (pasta_arquivos / f"databooks/Enviados/{ARQ_PIN}").is_file()  # nada é apagado
    painel = qualidade.get("/api/databooks").json()
    assert painel["n_a_enviar"] == 1 and painel["n_enviados"] == 0 and painel["enviados"] == []
    assert len(qualidade.get("/api/databooks", params={"incluir_desfeitos": True}).json()["enviados"]) == 1
    assert api_databooks.databook_enviado(db, "900001", "PIN") is False

    # de novo, agora é outro nome em Enviados (o primeiro continua lá)
    r = qualidade.post("/api/databooks/envios", json=envio, headers=cab)
    assert r.status_code == 201
    assert len(list((pasta_arquivos / "databooks/Enviados").iterdir())) == 2
    acoes = list(db.scalars(select(Auditoria.acao).where(Auditoria.entidade == "databook_envio").order_by(Auditoria.id)))
    assert acoes == ["ENVIAR", "DESFAZER", "ENVIAR"]


def test_envio_trazido_do_sistema_antigo(como, db, pasta_arquivos):
    """No antigo o PDF enviado SAÍA da pasta da OP. Desfazer devolve uma cópia para lá."""
    lote = lote_exemplo(db)
    enviado = pasta_arquivos / f"databooks/Enviados/{ARQ_PIN}"
    enviado.parent.mkdir(parents=True)
    enviado.write_bytes(_pdf("DATABOOK ANTIGO"))
    (pasta_arquivos / "databooks/LOTE-OP900001-PIN").mkdir()
    db.add(DatabookEnviado(op="900001", tipo="PIN", lote="26-4-900001", revisao=0, arquivo=ARQ_PIN,
                           caminho=f"databooks/Enviados/{ARQ_PIN}", destinatario="Fulano"))  # fmt: skip
    db.commit()
    qualidade, csrf = como(modulos=["qualidade"])
    painel = qualidade.get("/api/databooks").json()
    assert painel["n_a_enviar"] == 0 and painel["enviados"][0]["lote_id"] == lote.id
    envio_id = painel["enviados"][0]["id"]
    r = qualidade.post(f"/api/databooks/envios/{envio_id}/desfazer", json={"motivo": "Teste"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert (pasta_arquivos / f"databooks/LOTE-OP900001-PIN/{ARQ_PIN}").read_bytes() == enviado.read_bytes()
    assert qualidade.get("/api/databooks").json()["a_enviar"][0]["arquivo"] == ARQ_PIN


def test_a_enviar_mostra_so_a_revisao_mais_recente_de_cada_lote(como, db, pasta_arquivos):
    pasta = pasta_arquivos / "databooks/LOTE-OP900001-PIN"
    pasta.mkdir(parents=True)
    for nome in (ARQ_PIN, "Databook_DB-26-4-900001-PIN_Rev1.pdf", "Databook_DB-26-4-900001A-PIN_Rev0.pdf", "outro.pdf"):
        (pasta / nome).write_bytes(_pdf("X"))
    (pasta_arquivos / "databooks/Enviados").mkdir()
    qualidade, _csrf = como(modulos=["qualidade"])
    itens = qualidade.get("/api/databooks").json()["a_enviar"]
    assert [(i["lote"], i["revisao"]) for i in itens] == [("26-4-900001", 1), ("26-4-900001A", 0)]
    # revisão mais nova já enviada: a antiga não volta para a lista
    db.add(DatabookEnviado(op="900001", tipo="PIN", lote="26-4-900001", revisao=1, arquivo="Databook_DB-26-4-900001-PIN_Rev1.pdf",
                           caminho="", destinatario="Fulano"))  # fmt: skip
    db.commit()
    (pasta / "Databook_DB-26-4-900001-PIN_Rev1.pdf").unlink()
    itens = qualidade.get("/api/databooks").json()["a_enviar"]
    assert [(i["lote"], i["revisao"]) for i in itens] == [("26-4-900001A", 0)]
    # databook de lote cancelado não vai para o cliente
    lote_exemplo(db, numero="26-4-900001A", cancelado_em=datetime(2026, 11, 22, 8, 0), cancelado_motivo="Teste")
    assert qualidade.get("/api/databooks").json()["a_enviar"] == []


def test_aba_todos_lista_todas_as_revisoes_e_baixa(como, db, pasta_arquivos):
    pasta = pasta_arquivos / "databooks/LOTE-OP900001-PIN"
    pasta.mkdir(parents=True)
    rev1 = "Databook_DB-26-4-900001-PIN_Rev1.pdf"
    for nome in (ARQ_PIN, rev1, "outro.pdf"):
        (pasta / nome).write_bytes(_pdf("X"))
    antigo = "Databook_DB-26-4-900002-BOX_Rev0.pdf"  # enviado pelo sistema antigo: só existe na pasta Enviados
    (pasta_arquivos / "databooks/Enviados").mkdir()
    (pasta_arquivos / f"databooks/Enviados/{antigo}").write_bytes(_pdf("ANTIGO"))
    lote = lote_exemplo(db)
    db.add(DatabookEnviado(op="900002", tipo="BOX", lote="26-4-900002", revisao=0, arquivo=antigo, data_envio=date(2026, 11, 20),
                           caminho=f"databooks/Enviados/{antigo}", destinatario="Fulano"))  # fmt: skip
    db.commit()
    qualidade, _csrf = como(modulos=["qualidade"])

    itens = {i["arquivo"]: i for i in qualidade.get("/api/databooks/todos").json()["itens"]}
    assert set(itens) == {ARQ_PIN, rev1, antigo}  # "outro.pdf" não é databook
    assert itens[rev1]["ultima"] and not itens[ARQ_PIN]["ultima"] and itens[ARQ_PIN]["lote_id"] == lote.id
    assert itens[antigo]["envio_id"] and itens[antigo]["enviado_em"] == "2026-11-20" and itens[antigo]["lote_id"] is None

    r = qualidade.get("/api/databooks/arquivo", params={"op": "900001", "tipo": "PIN", "arquivo": rev1, "baixar": "true"})
    assert r.status_code == 200 and r.headers["content-disposition"].startswith("attachment")
    r = qualidade.get(f"/api/databooks/envios/{itens[antigo]['envio_id']}/arquivo", params={"baixar": "true"})
    assert r.status_code == 200 and r.headers["content-disposition"].startswith("attachment")
    r = qualidade.get("/api/databooks/arquivo", params={"op": "900001", "tipo": "PIN", "arquivo": rev1})
    assert r.headers["content-disposition"].startswith("inline")  # "Abrir PDF" continua abrindo no navegador

    so_pcp, _csrf = como(modulos=["pcp"], login="pcp")
    assert so_pcp.get("/api/databooks/todos").status_code == 403


def test_nomes_de_arquivo_invalidos(como):
    qualidade, csrf = como(modulos=["qualidade"])
    for params in ({"op": "900001", "tipo": "PIN", "arquivo": "../../teste.db"},
                   {"op": "..", "tipo": "PIN", "arquivo": ARQ_PIN},
                   {"op": "900001", "tipo": "XYZ", "arquivo": ARQ_PIN},
                   {"op": "900001", "tipo": "PIN", "arquivo": ARQ_PIN}):  # fmt: skip
        assert qualidade.get("/api/databooks/arquivo", params=params).status_code == 404, params
    r = qualidade.post("/api/databooks/envios", json={"op": "900001", "tipo": "PIN", "arquivo": "../x.pdf", "destinatario": "Fulano"},
                       headers={"X-CSRF-Token": csrf})  # fmt: skip
    assert r.status_code == 404


# ---------------------------------------------------------------- funções para o painel


def test_pendentes_e_concluidos_sem_databook(como, db, pasta_arquivos):
    lote = _lote_pin_completo(db, pasta_arquivos)
    outro = lote_exemplo(db, numero="26-4-900005", op="900005", tipo="BOX")
    _concluir(db, outro)
    assert {d["lote_id"] for d in api_databooks.concluidos_sem_databook(db)} == {lote.id, outro.id}
    aprovador = _aprovador(como, db, pasta_arquivos, com_assinatura=False)
    qualidade, csrf = como(modulos=["qualidade"])
    assert _gerar(qualidade, csrf, lote.id, aprovador.id).status_code == 201
    assert [d["lote_id"] for d in api_databooks.concluidos_sem_databook(db)] == [outro.id]
    assert api_databooks.databooks_pendentes(db) == []  # gerado agora: ainda não passou de 3 dias

    quatro_dias = time.time() - 4 * 86400
    os.utime(pasta_arquivos / f"lotes/{lote.id}/databook/saida/{ARQ_PIN}", (quatro_dias, quatro_dias))
    pendentes = api_databooks.databooks_pendentes(db, dias=3)
    assert [(p["lote_id"], p["dias"]) for p in pendentes] == [(lote.id, 4)]
    db.add(DatabookEnviado(op="900001", tipo="PIN", lote="26-4-900001", revisao=0, arquivo=ARQ_PIN, destinatario="Fulano"))
    db.commit()
    assert api_databooks.databooks_pendentes(db) == []


# ---------------------------------------------------------------- permissões


@pytest.mark.parametrize("metodo,caminho", [
    ("get", "/api/databooks"),
    ("get", "/api/databooks/arquivo?op=900001&tipo=PIN&arquivo=" + ARQ_PIN),
    ("post", "/api/databooks/envios"),
    ("post", "/api/databooks/envios/1/desfazer"),
    ("get", "/api/databooks/envios/1/arquivo"),
    ("get", "/api/databooks/lote/1"),
    ("post", "/api/databooks/lote/1/gerar"),
    ("get", "/api/databooks/lote/1/pdf"),
    ("get", "/api/databooks/lote/1/conferencia"),
])  # fmt: skip
def test_sem_modulo_qualidade_nao_acessa(como, db, metodo, caminho):
    lote_exemplo(db)
    outro, csrf = como(modulos=["pcp", "producao_tt"], pode_aprovar=True)
    if metodo == "get":
        r = outro.get(caminho)
    else:
        r = outro.post(caminho, json={}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 403, r.text


def test_capa_sem_codigo_no_desenho_fica_com_a_descricao_da_op(como, db, pasta_arquivos):
    """Desenho sem código reconhecível: a capa continua com a descrição do produto (sem o 'INSTR.'). Com o código
    digitado no cadastro de desenhos, a capa usa ele."""
    desenho = desenho_exemplo(db, "12345", "DESENHO SEM CODIGO")
    lote = _lote_pin_completo(db, pasta_arquivos)
    qualidade, _ = como(modulos=["qualidade"])
    capa = qualidade.get(f"/api/databooks/lote/{lote.id}").json()["capa"]
    assert capa["produto"] == "PIN 18-24 EXEMPLO" and capa["produto_sugestoes"] == ["PIN 18-24 EXEMPLO"]

    desenho.codigo_desenho = "ABC-DE-XYZ-PIN-99-99 rev.2"
    db.commit()
    capa = qualidade.get(f"/api/databooks/lote/{lote.id}").json()["capa"]
    assert capa["produto"] == "ABC-DE-XYZ-PIN-99-99 Rev.2"
    assert capa["produto_sugestoes"] == ["ABC-DE-XYZ-PIN-99-99 Rev.2", "PIN 18-24 EXEMPLO"]

    # código digitado sem hífens: sai no padrão (o cadastro não muda)
    desenho.codigo_desenho = "ABCPIN1822 REV 1"
    db.commit()
    assert qualidade.get(f"/api/databooks/lote/{lote.id}").json()["capa"]["produto"] == "ABC-PIN-18-22 Rev.1"
    db.refresh(desenho)
    assert desenho.codigo_desenho == "ABCPIN1822 REV 1"


def test_so_o_administrador_escolhe_quem_elaborou(como, db, pasta_arquivos):
    """"Elaborado por" é quem gera; só um administrador escolhe outra pessoa (ativa e da Qualidade)."""
    lote = _lote_pin_completo(db, pasta_arquivos)
    aprovador = _aprovador(como, db, pasta_arquivos, com_assinatura=False)
    qualidade, csrf_q = como(modulos=["qualidade"], login="elaboradora", nome="Fulana Elaboradora")
    como(modulos=["pcp"], login="sopcp", nome="Ciclano Sem Qualidade")
    adm, csrf_a = como(modulos=["qualidade"], eh_admin=True, login="adm", nome="Beltrano Administrador")
    ids = {u.login: u.id for u in db.scalars(select(Usuario))}
    url = f"/api/databooks/lote/{lote.id}"

    assert qualidade.get(url).json()["elaboradores"] == []  # a lista só vem para o administrador
    nomes = [e["nome"] for e in adm.get(url).json()["elaboradores"]]
    assert "Fulana Elaboradora" in nomes and "Beltrano Administrador" in nomes and "Ciclano Sem Qualidade" not in nomes

    r = _gerar(qualidade, csrf_q, lote.id, aprovador.id, elaborado_por_id=ids["adm"])
    assert r.status_code == 403, r.text  # quem não é administrador não troca o elaborador
    r = _gerar(adm, csrf_a, lote.id, aprovador.id, elaborado_por_id=ids["sopcp"])
    assert r.status_code == 422 and "Qualidade" in r.json()["detail"]
    assert not (pasta_arquivos / f"lotes/{lote.id}/databook/saida/{ARQ_PIN}").exists()

    r = _gerar(adm, csrf_a, lote.id, aprovador.id, elaborado_por_id=ids["elaboradora"])
    assert r.status_code == 201, r.text
    capa = _paginas((pasta_arquivos / f"lotes/{lote.id}/databook/saida/{ARQ_PIN}").read_bytes())[0]
    assert "Fulana Elaboradora" in capa and "Beltrano Administrador" not in capa
    registro = db.scalar(select(Auditoria).where(Auditoria.acao == "GERAR", Auditoria.entidade == "databook"))
    assert registro.login == "adm" and registro.detalhes["elaborado_por"] == "Fulana Elaboradora"
    assert registro.detalhes["elaborador_escolhido"] is True

    r = _gerar(qualidade, csrf_q, lote.id, aprovador.id, elaborado_por_id=ids["elaboradora"])  # o próprio id: pode
    assert r.status_code == 201, r.text
