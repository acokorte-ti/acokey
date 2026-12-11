"""Cadastro de desenhos por item: descrição do Mega, PDFs da pasta antiga, peso e valor por peça, PDF e permissões."""
from conftest import desenho_exemplo
from sqlalchemy import select

from app import mega
from app.models import Auditoria, Desenho

PDF = b"%PDF-1.4 desenho exemplo"
PDF2 = b"%PDF-1.4 desenho exemplo revisao 2"
MEGA = {
    "90001": "CHAVETA DE TRAVAMENTO PIN EXEMPLO DES ABC-DE-PIN-99-99 REV 0",
    "90002": "CHAVETA DE TRAVAMENTO ARK EXEMPLO",
}
CODIGO_CLIENTE = {"90001": "99001-", "90002": ""}  # código alternativo no Mega: sai como está lá


def _h(csrf: str) -> dict:
    return {"X-CSRF-Token": csrf}


def _mega_ligado(monkeypatch, produtos=None):
    """Mega "respondendo" com o cadastro de produtos fictício."""
    produtos = MEGA if produtos is None else produtos
    monkeypatch.setattr(mega, "ler_produtos", lambda codigos: {
        c: mega.ProdutoMega(produtos[c], CODIGO_CLIENTE.get(c, "")) for c in codigos if c in produtos
    })


def _novo(cliente, csrf, coditem, arquivo=None, **campos):
    arquivos = {"arquivo": ("desenho.pdf", arquivo, "application/pdf")} if arquivo else None
    return cliente.post("/api/desenhos", data={"coditem": coditem, **campos}, files=arquivos, headers=_h(csrf))


def _auditorias(db, acao):
    return db.scalars(select(Auditoria).where(Auditoria.entidade == "desenho", Auditoria.acao == acao).order_by(Auditoria.id)).all()


def test_trazer_da_pasta_usa_a_descricao_do_mega_e_o_codigo_do_nome_do_arquivo(cliente, admin, db, pasta_arquivos, monkeypatch):
    pasta = pasta_arquivos / "recursos" / "desenhos"
    pasta.mkdir(parents=True)
    (pasta / "ORIGEM - 90001 CHAVETA PIN EXEMPLO DES ABCPIN1822 REV 3.pdf").write_bytes(PDF)
    (pasta / "ORIGEM - 90003 CHAVETA BOX SEM MEGA.pdf").write_bytes(PDF2)
    (pasta / "anotacoes.pdf").write_bytes(PDF)  # fora do padrão "ORIGEM - <código> <descrição>": fica de fora
    _mega_ligado(monkeypatch)
    assert cliente.get("/api/especificacoes").json()["desenhos_da_pasta"] == 2

    r = cliente.post("/api/desenhos/importar-pasta", headers=_h(admin))
    assert r.status_code == 200, r.text
    assert r.json()["importados"] == 2 and r.json()["do_mega"] == 1 and "90003" in r.json()["mensagem"]
    pin = db.scalar(select(Desenho).where(Desenho.coditem == "90001"))
    assert pin.descricao == MEGA["90001"] and pin.origem_descricao == "mega" and pin.descricao_lida_em is not None
    assert pin.codigo_cliente == "99001-"
    assert pin.codigo_desenho == "ABCPIN1822 REV 3"  # do nome do arquivo (o Mega nem sempre tem a revisão)
    assert pin.arquivo == "recursos/desenhos/ORIGEM - 90001 CHAVETA PIN EXEMPLO DES ABCPIN1822 REV 3.pdf"
    box = db.scalar(select(Desenho).where(Desenho.coditem == "90003"))
    assert box.descricao == "CHAVETA BOX SEM MEGA" and box.origem_descricao == "pasta" and box.codigo_desenho == ""
    # O PDF continua no mesmo endereço de sempre (lote, etapas, especificações)
    assert cliente.get("/api/recursos/desenhos/90001").content == PDF
    assert [d["coditem"] for d in cliente.get("/api/recursos/desenhos").json()] == ["90001", "90003"]

    # Uma vez só: na segunda não há nada a trazer
    assert cliente.post("/api/desenhos/importar-pasta", headers=_h(admin)).json()["importados"] == 0
    tela = cliente.get("/api/especificacoes").json()
    assert tela["desenhos_da_pasta"] == 0
    assert [(d["coditem"], d["classificacao"], d["origem_descricao"]) for d in tela["desenhos"]] == [
        ("90001", "PIN", "mega"), ("90003", "BOX", "pasta")]  # fmt: skip
    (auditoria,) = _auditorias(db, "IMPORTAR")
    assert [i["coditem"] for i in auditoria.detalhes["itens"]] == ["90001", "90003"]


def test_novo_desenho_vem_do_mega_e_recusa_codigo_que_nao_existe_la(cliente, admin, db, monkeypatch):
    _mega_ligado(monkeypatch)
    consulta = cliente.get("/api/desenhos/mega/90001").json()
    assert consulta["mega"] is True and consulta["encontrado"] is True and consulta["descricao"] == MEGA["90001"]
    assert consulta["sugestao_codigo"] == "ABC-DE-PIN-99-99 REV 0" and consulta["ja_cadastrado"] is False
    assert consulta["codigo_cliente"] == "99001-"
    assert cliente.get("/api/desenhos/mega/99999").json()["encontrado"] is False
    assert cliente.get("/api/desenhos/mega/ABC").status_code == 422

    r = _novo(cliente, admin, "99999")
    assert r.status_code == 422 and "não existe no cadastro de produtos do Mega" in r.json()["detail"]
    assert _novo(cliente, admin, "12A").status_code == 422
    r = _novo(cliente, admin, "90001", arquivo=PDF, codigo_desenho="ABC-DE-PIN-99-99 REV 0", peso="0,235", valor="1.234,5",
              descricao="DIGITADA NAO VALE COM O MEGA NO AR")  # fmt: skip
    assert r.status_code == 201, r.text
    d = r.json()["desenho"]
    assert d["descricao"] == MEGA["90001"] and d["origem_descricao"] == "mega" and d["classificacao"] == "PIN"
    assert d["peso"] == "0.235" and d["valor"] == "1234.5" and d["tem_pdf"] is True and d["nome_arquivo"] == "desenho.pdf"
    assert d["codigo_cliente"] == "99001-"  # não digitado: o do Mega
    assert cliente.get("/api/recursos/desenhos/90001").content == PDF
    assert _novo(cliente, admin, "90001").status_code == 409  # um desenho por item
    assert cliente.get("/api/desenhos/mega/90001").json()["ja_cadastrado"] is True
    (auditoria,) = _auditorias(db, "CRIAR")
    assert auditoria.entidade_id == "90001" and auditoria.detalhes["peso"] == "0.235"

    # Sem PDF também entra (anexa depois); a tela avisa que não tem PDF
    r = _novo(cliente, admin, "90002")
    assert r.status_code == 201 and r.json()["desenho"]["tem_pdf"] is False
    assert cliente.get("/api/recursos/desenhos/90002").status_code == 404


def test_com_o_mega_fora_do_ar_a_descricao_e_digitada_e_atualizada_depois(cliente, admin, db, monkeypatch):
    consulta = cliente.get("/api/desenhos/mega/90002").json()  # nos testes o Mega começa desligado
    assert consulta["mega"] is False and consulta["motivo"]
    r = _novo(cliente, admin, "90002")
    assert r.status_code == 422 and "Digite a descrição" in r.json()["detail"]
    r = _novo(cliente, admin, "90002", descricao="ARK DIGITADO", codigo_cliente="99002")
    assert r.status_code == 201 and r.json()["desenho"]["origem_descricao"] == "manual"
    assert "Mega não respondeu" in r.json()["mensagem"]
    # Descrição digitada pode ser corrigida aqui
    r = cliente.put("/api/desenhos/90002", json={"descricao": "ARK DIGITADO CORRIGIDO"}, headers=_h(admin))
    assert r.status_code == 200 and r.json()["desenho"]["descricao"] == "ARK DIGITADO CORRIGIDO"

    r = cliente.post("/api/desenhos/90002/mega", headers=_h(admin))
    assert r.status_code == 422 and "ficou como estava" in r.json()["detail"]

    def quebra(codigos):
        raise RuntimeError("ORA-12541: TNS:no listener")

    monkeypatch.setattr(mega, "ler_produtos", quebra)
    r = cliente.post("/api/desenhos/90002/mega", headers=_h(admin))
    assert r.status_code == 422 and "ORA-12541" in r.json()["detail"]
    assert cliente.get("/api/desenhos/mega/90002").json()["mega"] is False

    _mega_ligado(monkeypatch)
    r = cliente.post("/api/desenhos/90002/mega", headers=_h(admin))
    assert r.status_code == 200 and r.json()["mensagem"] == "Item atualizado pelo Mega."
    assert r.json()["desenho"]["codigo_cliente"] == "99002"  # o Mega não tem: fica o digitado
    assert r.json()["desenho"]["descricao"] == MEGA["90002"] and r.json()["desenho"]["origem_descricao"] == "mega"
    assert cliente.post("/api/desenhos/90002/mega", headers=_h(admin)).json()["mensagem"] == "O item já está igual ao do Mega."
    assert len(_auditorias(db, "ATUALIZAR_MEGA")) == 2
    # A do Mega não é editada aqui (muda no Mega)
    r = cliente.put("/api/desenhos/90002", json={"descricao": "OUTRA"}, headers=_h(admin))
    assert r.status_code == 422 and "vem do Mega" in r.json()["detail"]


def test_peso_e_valor_por_peca_validados_sem_arredondar(cliente, admin, db):
    desenho_exemplo(db, "90001")

    def salvar(**campos):
        return cliente.put("/api/desenhos/90001", json={"codigo_desenho": "ABC-DE-PIN-99-99 REV 0", **campos}, headers=_h(admin))

    for peso, erro in (("abc", "não é um número"), ("0,1234", "3 casas"), ("-1", "não é um número"), ("99999999", "grande demais")):
        r = salvar(peso=peso)
        assert r.status_code == 422 and erro in r.json()["detail"], peso
    r = salvar(valor="12,345")
    assert r.status_code == 422 and "2 casas" in r.json()["detail"]

    r = salvar(peso=" 1,5 ", valor="1.234,50")
    assert r.status_code == 200, r.text
    assert r.json()["desenho"]["peso"] == "1.5" and r.json()["desenho"]["valor"] == "1234.5"
    assert r.json()["desenho"]["codigo_desenho"] == "ABC-DE-PIN-99-99 REV 0"
    (auditoria,) = _auditorias(db, "ALTERAR")
    assert auditoria.detalhes["peso"] == ["", "1.5"] and auditoria.detalhes["valor"] == ["", "1234.5"]
    assert salvar(peso="1,500", valor="1234,5").json()["mensagem"] == "Nada mudou."

    r = salvar(peso="", valor="")  # vazio = não cadastrado (nada é completado)
    assert r.json()["desenho"]["peso"] == "" and r.json()["desenho"]["valor"] == ""
    desenho = db.scalar(select(Desenho).where(Desenho.coditem == "90001"))
    db.refresh(desenho)
    assert desenho.peso is None and desenho.valor is None and desenho.alterado_por == "Administrador"
    assert cliente.put("/api/desenhos/99999", json={}, headers=_h(admin)).status_code == 404


def test_codigo_do_cliente_digitado_e_pelo_mega(cliente, admin, db, monkeypatch):
    desenho_exemplo(db, "90001")
    r = cliente.put("/api/desenhos/90001", json={"codigo_cliente": " 99002 "}, headers=_h(admin))
    assert r.status_code == 200 and r.json()["desenho"]["codigo_cliente"] == "99002"
    (auditoria,) = _auditorias(db, "ALTERAR")
    assert auditoria.detalhes["codigo_cliente"] == ["", "99002"]
    # Sem o campo (tabela de peso e valor, tela antiga): não apaga o que está lá
    assert cliente.put("/api/desenhos/90001", json={"peso": "1"}, headers=_h(admin)).json()["desenho"]["codigo_cliente"] == "99002"
    r = cliente.put("/api/desenhos/90001", json={"codigo_cliente": "x" * 41}, headers=_h(admin))
    assert r.status_code == 422
    # A busca automática não troca o que está preenchido; o "Atualizar do Mega" troca
    _mega_ligado(monkeypatch)
    assert mega.preencher_codigos_cliente(db) == {}
    r = cliente.post("/api/desenhos/90001/mega", headers=_h(admin))
    assert r.json()["desenho"]["codigo_cliente"] == "99001-"
    assert _auditorias(db, "ATUALIZAR_MEGA")[-1].detalhes["codigo_cliente"] == ["99002", "99001-"]


def test_trocar_o_pdf_guarda_o_anterior(cliente, admin, db, pasta_arquivos):
    desenho_exemplo(db, "90001")

    def enviar(nome, conteudo, coditem="90001"):
        return cliente.post(f"/api/desenhos/{coditem}/pdf", files={"arquivo": (nome, conteudo, "application/pdf")}, headers=_h(admin))

    r = enviar("rev1.pdf", PDF)
    assert r.status_code == 200 and r.json()["mensagem"].endswith("anexado.")
    primeiro = db.scalar(select(Desenho.arquivo).where(Desenho.coditem == "90001"))
    assert primeiro.startswith("desenhos/90001/")
    r = enviar("rev2.pdf", PDF2)
    assert r.status_code == 200 and r.json()["mensagem"].endswith("trocado.") and r.json()["desenho"]["nome_arquivo"] == "rev2.pdf"
    assert cliente.get("/api/recursos/desenhos/90001").content == PDF2
    assert (pasta_arquivos / primeiro).read_bytes() == PDF  # nada é apagado
    ultima = _auditorias(db, "ALTERAR")[-1]
    assert ultima.detalhes["arquivo"][0] == primeiro and ultima.detalhes["arquivo"][1] != primeiro

    assert enviar("foto.png", b"\x89PNG\r\n\x1a\n0000").status_code == 422  # só PDF
    assert enviar("rev3.pdf", PDF, coditem="99999").status_code == 404


def test_so_quem_tem_cadastros_grava_desenhos(como, db):
    desenho_exemplo(db, "90001")
    qualidade, csrf_q = como(modulos=["qualidade"])
    assert qualidade.get("/api/especificacoes").status_code == 200  # consulta, sem alterar
    negados = (
        ("get", "/api/desenhos/mega/90001", {}),
        ("post", "/api/desenhos", {"data": {"coditem": "90002"}}),
        ("put", "/api/desenhos/90001", {"json": {"peso": "1"}}),
        ("post", "/api/desenhos/90001/mega", {}),
        ("post", "/api/desenhos/90001/pdf", {"files": {"arquivo": ("d.pdf", PDF, "application/pdf")}}),
        ("post", "/api/desenhos/importar-pasta", {}),
    )
    for metodo, caminho, extra in negados:
        r = getattr(qualidade, metodo)(caminho, headers=_h(csrf_q), **extra)
        assert r.status_code == 403, caminho
    pcp, csrf_p = como(modulos=["pcp"])
    assert pcp.put("/api/desenhos/90001", json={"peso": "1"}, headers=_h(csrf_p)).status_code == 403
    cadastros, csrf_c = como(modulos=["cadastros"])
    assert cadastros.put("/api/desenhos/90001", json={"peso": "2"}, headers=_h(csrf_c)).status_code == 200
    assert cadastros.put("/api/desenhos/90001", json={"peso": "3"}).status_code == 403  # sem CSRF


def test_consulta_de_produtos_so_leva_inteiros(monkeypatch):
    sql = mega.consulta_produtos([90001, 90002])
    assert "EST_PRODUTOS" in sql and "PRO_IN_CODIGO IN (90001, 90002)" in sql and "PRO_ST_ALTERNATIVO" in sql
    monkeypatch.setattr(mega, "situacao", lambda: (True, ""))

    def nao_conecta():
        raise AssertionError("não devia conectar")

    monkeypatch.setattr(mega, "conectar", nao_conecta)
    assert mega.ler_produtos(["ABC", "1; DROP TABLE X"]) == {}
