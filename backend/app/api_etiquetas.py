"""Etiqueta do lote para a impressora Zebra (menu "Gerar etiqueta", pedido de 11/12/2026).

Aberta a todos os usuários. Busca o lote pela OP e/ou pelo número e devolve os mesmos campos da etiqueta do PDF do
envio (pdf_expedicao.py), só que para qualquer processo: o campo ENSAIO já vem com o da etapa atual do lote. O que a
pessoa mudar na tela vale só para a impressão; nada é gravado, e por isso aqui só há leitura. Só nesta etiqueta (e não
na do PDF), o "Lote Trat. Térmico" é o número do lote e o Código do Cliente sai também em código de barras.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import desenhos as cadastro_desenhos
from app import fluxo, parametros
from app.db import get_db
from app.expedicao import cadastro_ops, descricao_curta, etapas_atuais, material
from app.models import Lote
from app.seguranca import QUALQUER, Contexto

rota = APIRouter()
LIMITE = 50

# Texto do campo ENSAIO em cada processo (chave da etapa em fluxo.py)
ENSAIOS = {
    "receb_mp": "RECEBIMENTO DE MATÉRIA-PRIMA",
    "trat_termico": "TRATAMENTO TÉRMICO",
    "dureza": "DUREZA HRC",
    "lab_ext": "TRAÇÃO E IMPACTO CHARPY",
    "usinagem": "USINAGEM",
    "dim_final": "INSPEÇÃO DIMENSIONAL FINAL",
    "lp": "LÍQUIDO PENETRANTE",
    "tambor": "TAMBOREAMENTO",
    "fosfato": "FOSFATO DE MANGANÊS",
    "visual": "INSPEÇÃO VISUAL E GRAVAÇÃO A LASER",
    "embalagem": "EMBALAGEM",
}
ENSAIOS_POR_TIPO = {"ARK": {"lab_ext": "IMPACTO CHARPY", "fosfato": "OXIDAÇÃO NEGRA"}}
# Processos feitos por prestador externo em que a etiqueta sai sem o cliente (pedido de 11/12/2026)
SEM_CLIENTE = frozenset({"lab_ext", "fosfato"})
# Limites em milímetros (os mesmos da tela); valor fora disso no parâmetro vale o padrão. Folgados de propósito: a
# Qualidade escolhe o tamanho livremente (pedido de 14/12/2026), mesmo acima dos 104 mm que a Zebra ZT230 imprime.
TAMANHO_MIN = 5
TAMANHO_MAX = {"etiqueta_largura_mm": 1000, "etiqueta_altura_mm": 1000}


def processos(tipo: str) -> list[dict]:
    """Processos pelos quais o tipo de chaveta passa, na ordem, com o texto que vai no campo ENSAIO e se o cliente sai."""
    proprios = ENSAIOS_POR_TIPO.get(tipo, {})
    return [{"chave": e.chave, "nome": e.nome_de(tipo), "ensaio": proprios.get(e.chave, ENSAIOS[e.chave]),
             "sem_cliente": e.chave in SEM_CLIENTE}
            for e in fluxo.ETAPAS if e.abrivel(tipo)]  # fmt: skip


def _milimetros(db: Session, chave: str) -> int:
    texto = parametros.ler(db, chave).strip()
    if texto.isdecimal() and TAMANHO_MIN <= int(texto) <= TAMANHO_MAX[chave]:
        return int(texto)
    return int(parametros.PADROES[chave][0])


@rota.get("/etiquetas/lotes")
def buscar_lotes(
    op: str = Query("", max_length=40),
    lote: str = Query("", max_length=40),
    db: Session = Depends(get_db),
    _: Contexto = Depends(QUALQUER),
) -> dict:
    """Lotes (menos os cancelados) cuja OP e/ou número contêm o que foi digitado, do mais novo ao mais antigo."""
    op, lote = op.strip(), lote.strip()
    if not op and not lote:
        raise HTTPException(422, "Digite o número da OP ou o número do lote.")
    filtros = [Lote.cancelado_em.is_(None)]
    if op:
        filtros.append(Lote.op.icontains(op, autoescape=True))
    if lote:
        filtros.append(Lote.numero.icontains(lote, autoescape=True))
    total = db.scalar(select(func.count()).select_from(Lote).where(*filtros)) or 0
    lotes = db.scalars(select(Lote).where(*filtros).order_by(Lote.id.desc()).limit(LIMITE)).all()

    cad = cadastro_ops(db, [x.op for x in lotes])
    etapas = etapas_atuais(db, lotes)
    padrao_nome = parametros.ler(db, "cliente_nome")
    coditens = {x.id: (x.coditem or getattr(cad.get(x.op.strip()), "coditem", "")).strip() for x in lotes}
    desenhos = cadastro_desenhos.por_item(db, coditens.values())
    itens = []
    for x in lotes:
        cadastro = cad.get(x.op.strip())
        desenho = desenhos.get(coditens[x.id])
        indice, rotulo = etapas[x.id]
        itens.append({
            "id": x.id, "op": x.op, "numero": x.numero, "tipo": x.tipo, "qtd": x.qtd or 0, "etapa_atual": rotulo,
            # Lote concluído não está em nenhum processo: a pessoa escolhe na tela
            "processo": fluxo.ETAPAS[indice].chave if indice < fluxo.CONCLUIDO else "",
            "processos": processos(x.tipo),
            "etiqueta": {
                "cliente": ((cadastro.cliente if cadastro else "") or padrao_nome).strip(),
                "lote_tt": x.numero.strip() or x.op.strip(),  # o número do lote; sem ele, o da OP
                "qtd_lote": f"{x.qtd or 0} Peças",
                "cod_item": coditens[x.id],
                "produto": descricao_curta(cadastro.descricao if cadastro else ""),
                "codigo_cliente": desenho.codigo_cliente if desenho is not None else "",
                "material": material(x.tipo),
            },
        })  # fmt: skip
    return {
        "total": total,
        "itens": itens,
        "largura_mm": _milimetros(db, "etiqueta_largura_mm"),
        "altura_mm": _milimetros(db, "etiqueta_altura_mm"),
    }
