"""Cadastro de desenhos por item (tabela `desenhos`): leitura e regras comuns.

Antes, o sistema lia os PDFs da pasta recursos/desenhos e tirava o código do item e a descrição do NOME do arquivo
("ORIGEM - <CODITEM> <descrição>.pdf"). Agora:
- a descrição vem do cadastro de produtos do Mega (com o Mega fora do ar, é digitada e pode ser atualizada depois);
- o código do desenho com a revisão é digitado (o Mega nem sempre tem a revisão; é o que vai na capa do databook);
- o PDF é anexado pela tela; o peso e o valor por peça preenchem o envio para revestimento (e o peso, a OF);
- os PDFs da pasta antiga entram uma vez pelo botão da tela Especificações (rotas em api_desenhos.py).
"""
import re
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import config
from app.models import Desenho

PASTA_ANTIGA = "recursos/desenhos"
RE_PDF_DA_PASTA = re.compile(r"^ORIGEM\s*-\s*(\d+)\s+(.*)\.pdf$", re.IGNORECASE)
RE_CODITEM = re.compile(r"^\d{1,20}$")  # o código do item no Mega é um número
LIMITE_PESO = Decimal("9999999")  # kg; a coluna é Numeric(10, 3)
LIMITE_VALOR = Decimal("99999999")  # R$; a coluna é Numeric(12, 2)


def pdfs_da_pasta() -> list[dict]:
    """PDFs da pasta antiga, em ordem alfabética: código e descrição tirados do nome do arquivo."""
    pasta = config().pasta_arquivos / PASTA_ANTIGA
    saida = []
    for arquivo in sorted(pasta.glob("*.pdf")) if pasta.is_dir() else []:
        achado = RE_PDF_DA_PASTA.match(arquivo.name)
        if achado:
            saida.append({"coditem": achado.group(1), "descricao": achado.group(2).strip(),
                          "arquivo": f"{PASTA_ANTIGA}/{arquivo.name}", "nome": arquivo.name})  # fmt: skip
    return saida


def do_item(db: Session, coditem: str | None) -> Desenho | None:
    coditem = (coditem or "").strip()
    return db.scalar(select(Desenho).where(Desenho.coditem == coditem)) if coditem else None


def todos(db: Session) -> list[Desenho]:
    return list(db.scalars(select(Desenho).order_by(Desenho.coditem)))


def por_item(db: Session, coditens) -> dict[str, Desenho]:
    codigos = {(c or "").strip() for c in coditens} - {""}
    if not codigos:
        return {}
    return {d.coditem: d for d in db.scalars(select(Desenho).where(Desenho.coditem.in_(codigos)))}


def pendentes_da_pasta(db: Session) -> list[dict]:
    """PDFs da pasta antiga cujo código ainda não está no cadastro (código repetido: o primeiro, como antes)."""
    cadastrados = set(db.scalars(select(Desenho.coditem)))
    vistos: set[str] = set()
    saida = []
    for pdf in pdfs_da_pasta():
        if pdf["coditem"] in cadastrados or pdf["coditem"] in vistos:
            continue
        vistos.add(pdf["coditem"])
        saida.append(pdf)
    return saida


def texto_numero(valor: Decimal | None) -> str:
    """Decimal('0.250') -> '0.25'; None -> '' (a tela troca o ponto por vírgula)."""
    if valor is None:
        return ""
    texto = format(valor, "f")
    return texto.rstrip("0").rstrip(".") if "." in texto else texto


def ler_numero(texto: str | float | None, rotulo: str, casas: int, limite: Decimal) -> Decimal | None:
    """Número digitado na tela ('0,235', '1.234,56'). Vazio = não cadastrado (None). Texto, negativo, absurdo ou
    com mais casas do que a coluna guarda é recusado (o sistema não arredonda o que foi digitado)."""
    s = re.sub(r"\s+", "", str(texto if texto is not None else ""))
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    if not re.fullmatch(r"\d+(?:\.\d+)?", s):
        raise HTTPException(422, f"{rotulo}: '{texto}' não é um número (use, por exemplo, 12,5).")
    valor = Decimal(s)
    try:
        exato = valor == valor.quantize(Decimal(1).scaleb(-casas))
    except InvalidOperation:
        exato = False
    if not exato:
        raise HTTPException(422, f"{rotulo}: use no máximo {casas} casas decimais.")
    if valor > limite:
        raise HTTPException(422, f"{rotulo}: valor grande demais.")
    return valor
