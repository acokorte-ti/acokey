"""Etiqueta do lote para a impressora Zebra (menu Gerar etiqueta)."""
from datetime import datetime

from conftest import desenho_exemplo, lote_exemplo
from sqlalchemy import func, select

from app import fluxo, parametros
from app.api_etiquetas import ENSAIOS, processos
from app.models import Auditoria, Lote, OrdemProducao, Registro


def _buscar(cliente, **filtros):
    return cliente.get("/api/etiquetas/lotes", params=filtros)


def _base(db):
    db.add(OrdemProducao(op="900001", cliente="CLIENTE EXEMPLO LTDA", coditem="123456", descricao="INSTR. CONTROLE TRAVAMENTO PIN 18"))
    desenho_exemplo(db, "123456", codigo_cliente="99001")
    return lote_exemplo(db)


def test_exige_login(cliente):
    assert _buscar(cliente, op="900001").status_code == 401


def test_qualquer_usuario_busca_a_etiqueta_mesmo_sem_nenhum_modulo(como, db):
    lote = _base(db)
    usuario, _ = como(modulos=[])
    antes = db.scalar(select(func.count()).select_from(Auditoria))
    r = _buscar(usuario, op="900001")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["total"] == 1 and (d["largura_mm"], d["altura_mm"]) == (100, 50)
    item = d["itens"][0]
    assert item["id"] == lote.id and item["numero"] == "26-4-900001" and item["tipo"] == "PIN"
    assert item["etiqueta"] == {
        "cliente": "CLIENTE EXEMPLO LTDA", "lote_tt": "26-4-900001", "qtd_lote": "72 Peças", "cod_item": "123456",
        "produto": "PIN 18", "codigo_cliente": "99001", "material": "SC 4330",
    }  # fmt: skip
    assert item["processo"] == "receb_mp"  # lote novo: primeira etapa
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Auditoria)) == antes  # só leitura: nada gravado


def test_busca_por_op_por_lote_e_pelos_dois(cliente, admin, db):
    _base(db)
    lote_exemplo(db, numero="26-4-900002", op="900001")
    lote_exemplo(db, numero="26-4-900003", op="900003")
    lote_exemplo(db, numero="26-4-900004", op="900001", cancelado_em=datetime(2026, 12, 1))

    def numeros(**filtros):
        return [i["numero"] for i in _buscar(cliente, **filtros).json()["itens"]]

    assert numeros(op="900001") == ["26-4-900002", "26-4-900001"]  # o cancelado não aparece
    assert numeros(lote=" 900003 ") == ["26-4-900003"]
    assert numeros(op="900001", lote="900002") == ["26-4-900002"]
    assert numeros(op="900003", lote="900002") == []
    assert numeros(lote="%") == []  # o que a pessoa digita não vira curinga
    for vazio in ({}, {"op": "  ", "lote": ""}):
        r = _buscar(cliente, **vazio)
        assert r.status_code == 422 and "OP" in r.json()["detail"]


def test_lote_sem_op_no_cadastro_usa_o_cliente_dos_parametros(cliente, admin, db):
    parametros.gravar(db, "cliente_nome", "CLIENTE EXEMPLO", "admin")
    lote_exemplo(db, op="900005", numero="26-4-900005", tipo="ARK", qtd=10)
    etiqueta = _buscar(cliente, op="900005").json()["itens"][0]["etiqueta"]
    assert etiqueta == {"cliente": "CLIENTE EXEMPLO", "lote_tt": "26-4-900005", "qtd_lote": "10 Peças", "cod_item": "", "produto": "",
                        "codigo_cliente": "", "material": "H11 Modified"}  # fmt: skip


def test_lote_sem_numero_usa_o_da_op(cliente, admin, db):
    lote_exemplo(db, op="900006", numero="")
    assert _buscar(cliente, op="900006").json()["itens"][0]["etiqueta"]["lote_tt"] == "900006"


def test_o_processo_acompanha_a_etapa_do_lote_e_some_no_concluido(cliente, admin, db):
    lote = _base(db)

    def aprovar(chave):
        for sub in fluxo.POR_CHAVE[chave].subs_de(lote.tipo):
            db.add(Registro(lote_id=lote.id, etapa=chave, sub=sub, status="aprovado", quando=datetime(2026, 12, 1, 8)))
        db.commit()

    for etapa in fluxo.ETAPAS:
        assert _buscar(cliente, op="900001").json()["itens"][0]["processo"] == etapa.chave
        aprovar(etapa.chave)
    assert _buscar(cliente, op="900001").json()["itens"][0]["processo"] == ""


def test_processos_de_cada_tipo():
    assert set(ENSAIOS) == {e.chave for e in fluxo.ETAPAS}
    pin = {p["chave"]: p["ensaio"] for p in processos("PIN")}
    ark = {p["chave"]: p["ensaio"] for p in processos("ARK")}
    assert len(pin) == 11 and pin["lp"] == ark["lp"] == "LÍQUIDO PENETRANTE"
    assert "tambor" not in ark and "dureza" in ark  # a dureza é opcional no ARK, mas pode ser feita
    assert ark["lab_ext"] == "IMPACTO CHARPY" and ark["fosfato"] == "OXIDAÇÃO NEGRA"


def test_laboratorio_e_revestimento_saem_sem_o_cliente():
    """Vão para prestador externo: a tela tira o campo Cliente da etiqueta nesses dois processos, em qualquer tipo."""
    for tipo in ("PIN", "BOX", "ARK"):
        assert {p["chave"] for p in processos(tipo) if p["sem_cliente"]} == {"lab_ext", "fosfato"}, tipo


def test_tamanho_da_etiqueta_vem_dos_parametros_e_valor_invalido_vale_o_padrao(cliente, admin, db):
    _base(db)

    def tamanho(largura, altura):
        parametros.gravar(db, "etiqueta_largura_mm", largura, "admin")
        parametros.gravar(db, "etiqueta_altura_mm", altura, "admin")
        db.commit()
        d = _buscar(cliente, op="900001").json()
        return d["largura_mm"], d["altura_mm"]

    assert tamanho("80", " 40 ") == (80, 40)
    assert tamanho("oitenta", "0") == (100, 50)
    assert tamanho("150", "1000") == (150, 1000)  # livre, mesmo acima dos 104 mm da Zebra ZT230
    assert tamanho("1001", "4") == (100, 50)
    assert db.scalar(select(func.count()).select_from(Lote)) == 1
