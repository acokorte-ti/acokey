"""Peças comuns aos envios a prestador externo e à ordem de faturamento (grupo Expedição).

Regras do sistema antigo (legado/app.py): material por tipo de chaveta, descrição curta do cadastro de OPs,
nome curto do cliente nas telas, número do lote "completo" (ano-trimestre-número) da OF e formatação de pesos.
"""
import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import fluxo, parametros
from app.config import agora_local
from app.estado import estado_lotes
from app.models import Lote, OrdemProducao, Sequencia
from app.numeracao import COLUNAS

# Material de cada tipo de chaveta (CLAUDE.md: PIN/BOX em SC 4330, ARK em H11 Modified)
_MATERIAL = {"ARK": "H11 Modified"}
_MATERIAL_ESPEC = {"ARK": "H11 Modified NADCA Grade E"}
_PREFIXO_DESCRICAO = re.compile(r"INSTR\.?\s*CONTROLE\s*TRAVAMENTO\s*(?:DES\s+)?", re.IGNORECASE)
_LOTE_COMPLETO = re.compile(r"^\d{2}-\d-\d+$")
LIMITE_PESO = Decimal("9999999")  # a coluna é Numeric(10, 3)
LIMITE_VALOR = Decimal("99999999")  # a coluna é Numeric(12, 2)
# Peças que saem da fábrica para revestimento: no envio, o peso líquido é o peso de uma peça do cadastro de desenhos x
# qtd liberada, o peso bruto é o peso líquido + 10% e o valor de uma peça vem do cadastro, calculados na tela (tudo
# editável; pedidos de 03 e 04/12/2026). A OF calcula os pesos do mesmo jeito (pedido de 11/12/2026). No dashboard, viram
# o filtro e o cartão "Revestimento".
REVESTIMENTOS = ("Revestimento fosfato", "Revestimento oxidação negra")


def material(tipo: str | None) -> str:
    """Material curto, como sai nas tabelas de lotes: 'SC 4330' ou 'H11 Modified'."""
    return _MATERIAL.get((tipo or "").upper(), "SC 4330")


def material_especificacao(tipo: str | None) -> str:
    """Material por extenso, como sai no quadro da especificação."""
    return _MATERIAL_ESPEC.get((tipo or "").upper(), "SC 4330 (ASTM A958)")


def descricao_curta(descricao: str | None) -> str:
    """Descrição do produto sem o prefixo genérico do cadastro de OPs ("INSTR. CONTROLE TRAVAMENTO ...")."""
    if not descricao:
        return ""
    achado = _PREFIXO_DESCRICAO.search(descricao)
    return descricao[achado.end() :].strip() if achado else descricao.strip()


def cadastro_ops(db: Session, ops: Iterable[str]) -> dict[str, OrdemProducao]:
    """Cadastro das OPs pedidas, por número (o antigo lia a planilha de OPs a cada tela)."""
    chaves = sorted({(op or "").strip() for op in ops if op})
    if not chaves:
        return {}
    return {o.op.strip(): o for o in db.scalars(select(OrdemProducao).where(OrdemProducao.op.in_(chaves)))}


def cliente_curto(db: Session, cliente: str | None, padrao: str | None = None) -> str:
    """Primeira palavra do cliente da OP, em maiúsculas; sem cadastro, o nome curto dos parâmetros."""
    palavras = (cliente or "").split()
    if palavras:
        return palavras[0].upper()
    if padrao is None:
        padrao = parametros.ler(db, "cliente_nome_curto")
    return padrao.upper()


def etapas_atuais(db: Session, lotes: Iterable[Lote]) -> dict[int, tuple[int, str]]:
    """{lote_id: (índice da etapa real, nome curto)}; 'Concluído' quando todas as etapas estão resolvidas."""
    lotes = list(lotes)
    if not lotes:
        return {}
    estados, _ = estado_lotes(db, [lote.id for lote in lotes])
    saida = {}
    for lote in lotes:
        indice = fluxo.etapa_real(lote.tipo, estados.get(lote.id, {}))
        rotulo = "Concluído" if indice >= fluxo.CONCLUIDO else fluxo.ETAPAS[indice].curto_de(lote.tipo)
        saida[lote.id] = (indice, rotulo)
    return saida


def numero_previsto(db: Session, prefixo: str) -> str:
    """Próximo número, só para mostrar na tela (o número de verdade é reservado ao gravar)."""
    ano = agora_local().year
    linha = db.get(Sequencia, (prefixo, ano))
    if linha is not None:
        return f"{prefixo}-{ano}-{linha.ultimo + 1:03d}"
    coluna = COLUNAS[prefixo]
    padrao = re.compile(rf"^{prefixo}-{ano}-(\d+)$")
    maior = 0
    for numero in db.scalars(select(coluna).where(coluna.like(f"{prefixo}-{ano}-%"))):
        achado = padrao.match(numero or "")
        if achado:
            maior = max(maior, int(achado.group(1)))
    return f"{prefixo}-{ano}-{maior + 1:03d}"


def trimestre(dia: date) -> int:
    return (dia.month - 1) // 3 + 1


def lote_completo(numero: str | None, referencia: date | None = None) -> str:
    """Número completo do lote (AA-T-NNNNN). Se já estiver assim, fica como está; senão, monta com o ano e o
    trimestre da data de referência (os mesmos do código gravado a laser)."""
    numero = (numero or "").strip()
    if _LOTE_COMPLETO.match(numero):
        return numero
    referencia = referencia or agora_local().date()
    return f"{referencia.year % 100:02d}-{trimestre(referencia)}-{numero}"


def lote_com_qtd(numero: str | None, qtd: int | None, referencia: date | None = None) -> str:
    """Formato exclusivo da OF: '26-4-900001 (72 Peças)'."""
    return f"{lote_completo(numero, referencia)} ({qtd or 0} Peças)"


def decimal(valor) -> Decimal:
    """Número digitado (aceita vírgula), nunca negativo; vazio ou inválido vale zero."""
    if valor is None or valor == "":
        return Decimal("0")
    try:
        numero = Decimal(str(valor).strip().replace(",", "."))
    except InvalidOperation:
        return Decimal("0")
    return max(numero, Decimal("0")) if numero.is_finite() else Decimal("0")


def numero_br(valor) -> str:
    """Decimal da especificação em pt-BR, sem zeros à toa: 517.00 -> '517'; 18.50 -> '18,5'."""
    if valor is None or valor == "":
        return ""
    if not isinstance(valor, Decimal):
        try:
            valor = Decimal(str(valor).replace(",", "."))
        except InvalidOperation:
            return str(valor)
    texto = format(valor.normalize(), "f")
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def _kg(numero: Decimal) -> str:
    """2 casas; 3 quando o peso tem gramas (peso por peça do cadastro de desenhos): 1,50 / 0,235."""
    texto = f"{numero:.3f}"
    return (texto[:-1] if texto.endswith("0") else texto).replace(".", ",") + " kg"


def peso(valor) -> str:
    """'1,50 kg'; zero ou vazio vira '—' (como no PDF do sistema antigo)."""
    numero = decimal(valor)
    return _kg(numero) if numero else "—"


def peso_sempre(valor) -> str:
    """'0,00 kg' também quando é zero (tabela e totais da OF)."""
    return _kg(decimal(valor))


def moeda(valor) -> str:
    """'R$ 1.234,50'; zero ou vazio vira '—'."""
    numero = decimal(valor)
    if not numero:
        return "—"
    return "R$ " + f"{numero:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def ler_peso(valor, numero_lote: str) -> Decimal:
    """Peso digitado na tela (aceita vírgula). Vazio vale zero; texto, negativo ou absurdo é recusado."""
    if valor is None or str(valor).strip() == "":
        return Decimal("0")
    try:
        numero = Decimal(str(valor).strip().replace(",", "."))
    except InvalidOperation:
        raise HTTPException(422, f"Peso inválido no lote {numero_lote}: use só números (ex.: 12,5).") from None
    if not numero.is_finite() or numero < 0:
        raise HTTPException(422, f"Peso inválido no lote {numero_lote}: use só números (ex.: 12,5).")
    if numero > LIMITE_PESO:
        raise HTTPException(422, f"Peso grande demais no lote {numero_lote}.")
    return numero.quantize(Decimal("0.001"))


def ler_valor(valor, numero_lote: str) -> Decimal:
    """Valor por peça (R$) digitado no envio ('12,50' ou '1.234,50'). Vazio vale zero; texto, negativo ou absurdo
    é recusado."""
    texto = re.sub(r"\s+", "", str(valor if valor is not None else "")).removeprefix("R$")
    if not texto:
        return Decimal("0")
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        raise HTTPException(422, f"Valor inválido no lote {numero_lote}: use só números (ex.: 12,50).") from None
    if not numero.is_finite() or numero < 0:
        raise HTTPException(422, f"Valor inválido no lote {numero_lote}: use só números (ex.: 12,50).")
    if numero > LIMITE_VALOR:
        raise HTTPException(422, f"Valor grande demais no lote {numero_lote}.")
    return numero.quantize(Decimal("0.01"))
