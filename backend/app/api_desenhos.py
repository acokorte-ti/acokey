"""Cadastro de desenhos por item (tela Cadastros › Especificações › Desenhos cadastrados).

Regras:
- Código do item: número (o código do produto no Mega). Um desenho por item.
- Descrição: do cadastro de produtos do Mega, lida ao cadastrar ou pelo botão "Atualizar do Mega". Código que não
  existe no Mega é recusado. Com o Mega fora do ar, a descrição é digitada (origem "manual") para o cadastro não
  travar; depois o botão troca pela do Mega. Descrição que veio do Mega não é editada aqui (muda no Mega).
- Código do desenho com a revisão: digitado (vai na capa do databook e nos relatórios); o sistema sugere o que achar
  na descrição. O Mega nem sempre tem a revisão.
- Peso (kg) e valor (R$) por peça: vazios = não cadastrados (nada é completado). Preenchem o envio para revestimento.
- Código do cliente (era "Material item"): o código do item no cliente, que no Mega é o código alternativo do produto.
  Vem ao cadastrar, no "Atualizar do Mega" e na busca das OPs (só o que estiver vazio); pode ser digitado quando o Mega
  não tiver. Sai nas etiquetas do lote (PDF do envio para líquido penetrante e menu Gerar etiqueta).
- PDF: anexado pela tela. O trocado continua guardado e o caminho antigo fica na auditoria: nada é apagado.
- "Trazer para o cadastro": os PDFs da pasta do sistema antigo (recursos/desenhos) entram uma vez, com a descrição do
  Mega (sem o Mega, a do nome do arquivo, origem "pasta") e o código do desenho achado no nome do arquivo.
- Ver: Qualidade ou Cadastros (GET /especificacoes). Gravar: Cadastros.
"""
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import desenhos as cadastro_desenhos
from app import mega
from app.api_especificacoes import GRAVAR, desenho_para_tela
from app.arquivos import PDF, salvar_upload
from app.config import agora_local
from app.db import get_db
from app.models import Desenho, EspecificacaoCota
from app.relatorios_dados import codigo_do_desenho
from app.seguranca import Contexto, auditar, diferencas, limpar_texto

log = logging.getLogger("uvicorn.error")
rota = APIRouter()

DEPOIS_ATUALIZE = 'Depois use "Atualizar do Mega" na lista.'


def _coditem(texto: str | None) -> str:
    coditem = limpar_texto(texto or "").strip()
    if not cadastro_desenhos.RE_CODITEM.match(coditem):
        raise HTTPException(422, "Código do item: use só números (o mesmo código do produto no Mega).")
    return coditem


def _buscar(db: Session, coditem: str) -> Desenho:
    desenho = cadastro_desenhos.do_item(db, coditem)
    if desenho is None:
        raise HTTPException(404, f"O item {coditem} não tem desenho cadastrado.")
    return desenho


def _do_mega(coditens: list[str]) -> dict[str, mega.ProdutoMega]:
    """{código: produto} lidos no Mega. Mega desligado ou com erro: MegaIndisponivel com a mensagem para a tela."""
    try:
        return mega.ler_produtos(coditens)
    except mega.MegaIndisponivel:
        raise
    except Exception as erro:  # noqa: BLE001 (conexão ou consulta: a tela mostra só o código do erro)
        log.warning("Falha ao ler o cadastro de produtos no Mega: %s", mega.mensagem_publica(erro))
        raise mega.MegaIndisponivel(f"O Mega não respondeu ({mega.mensagem_publica(erro)}).") from erro


def _sugestao_codigo(descricao: str) -> str:
    """Código do desenho achado na descrição ('' se não houver um reconhecível)."""
    descricao = (descricao or "").strip()
    codigo = codigo_do_desenho(descricao)
    return "" if codigo == descricao else codigo[:120]


def _peso(texto):
    return cadastro_desenhos.ler_numero(texto, "Peso por peça", 3, cadastro_desenhos.LIMITE_PESO)


def _valor(texto):
    return cadastro_desenhos.ler_numero(texto, "Valor por peça", 2, cadastro_desenhos.LIMITE_VALOR)


def _codigo_cliente(texto: str | None) -> str:
    return limpar_texto(texto or "").strip()[:40]


def _estado(d: Desenho) -> dict:
    """O que vai para a auditoria (antes e depois)."""
    return {"descricao": d.descricao, "origem_descricao": d.origem_descricao, "codigo_desenho": d.codigo_desenho,
            "arquivo": d.arquivo, "peso": cadastro_desenhos.texto_numero(d.peso),
            "valor": cadastro_desenhos.texto_numero(d.valor), "codigo_cliente": d.codigo_cliente}  # fmt: skip


def _para_tela(db: Session, d: Desenho) -> dict:
    n_cotas = db.scalar(select(func.count()).select_from(EspecificacaoCota).where(EspecificacaoCota.coditem == d.coditem))
    return desenho_para_tela(d, n_cotas or 0)


def _marcar_alteracao(d: Desenho, ctx: Contexto) -> None:
    d.alterado_em = agora_local()
    d.alterado_por = ctx.usuario.nome


@rota.get("/desenhos/mega/{coditem}")
def consultar_mega(coditem: str, _: Contexto = Depends(GRAVAR), db: Session = Depends(get_db)) -> dict:
    """Para a janela "Novo desenho": a descrição e o código do cliente do item no Mega (ou por que não deu para ler)."""
    coditem = _coditem(coditem)
    saida = {"coditem": coditem, "ja_cadastrado": cadastro_desenhos.do_item(db, coditem) is not None,
             "mega": True, "motivo": "", "encontrado": False, "descricao": "", "sugestao_codigo": "",
             "codigo_cliente": ""}  # fmt: skip
    try:
        achados = _do_mega([coditem])
    except mega.MegaIndisponivel as erro:
        return saida | {"mega": False, "motivo": str(erro)}
    if coditem in achados:
        produto = achados[coditem]
        saida |= {"encontrado": True, "descricao": produto.descricao, "sugestao_codigo": _sugestao_codigo(produto.descricao),
                  "codigo_cliente": _codigo_cliente(produto.codigo_cliente)}  # fmt: skip
    return saida


@rota.post("/desenhos", status_code=201)
def criar(
    coditem: str = Form(...),
    codigo_desenho: str = Form(""),
    peso: str = Form(""),
    valor: str = Form(""),
    codigo_cliente: str = Form(""),
    descricao: str = Form(""),
    arquivo: UploadFile | None = File(None),
    ctx: Contexto = Depends(GRAVAR),
    db: Session = Depends(get_db),
) -> dict:
    coditem = _coditem(coditem)
    if cadastro_desenhos.do_item(db, coditem):
        raise HTTPException(409, f"O item {coditem} já tem desenho cadastrado: altere na lista.")
    numero_peso, numero_valor = _peso(peso), _valor(valor)
    try:
        achados: dict[str, mega.ProdutoMega] | None = _do_mega([coditem])
        motivo = ""
    except mega.MegaIndisponivel as erro:
        achados, motivo = None, str(erro)
    if achados is not None:
        if coditem not in achados:
            raise HTTPException(422, f"O código {coditem} não existe no cadastro de produtos do Mega. Confira o código.")
        texto, origem, lida_em = achados[coditem].descricao[:300], "mega", datetime.now(UTC)
        codigo_cliente = codigo_cliente.strip() or achados[coditem].codigo_cliente
    else:
        texto, origem, lida_em = limpar_texto(descricao or "").strip()[:300], "manual", None
        if not texto:
            raise HTTPException(422, f"{motivo} Digite a descrição do item para cadastrar agora. {DEPOIS_ATUALIZE}")
    agora = agora_local()
    desenho = Desenho(
        coditem=coditem, descricao=texto, origem_descricao=origem, descricao_lida_em=lida_em,
        codigo_desenho=limpar_texto(codigo_desenho or "").strip()[:120], peso=numero_peso, valor=numero_valor,
        codigo_cliente=_codigo_cliente(codigo_cliente),
        criado_em=agora, criado_por=ctx.usuario.nome, alterado_em=agora, alterado_por=ctx.usuario.nome,
    )  # fmt: skip
    if arquivo is not None and arquivo.filename:
        desenho.arquivo, desenho.nome_arquivo = salvar_upload(arquivo, f"desenhos/{coditem}", PDF)
    db.add(desenho)
    db.flush()
    auditar(db, ctx, "CRIAR", "desenho", coditem, _estado(desenho))
    db.commit()
    aviso = "" if origem == "mega" else f" A descrição foi digitada porque o Mega não respondeu. {DEPOIS_ATUALIZE}"
    return {"mensagem": f"Desenho do item {coditem} cadastrado.{aviso}", "desenho": _para_tela(db, desenho)}


class DesenhoEntrada(BaseModel):
    codigo_desenho: str = Field("", max_length=120)
    peso: str | float | None = None
    valor: str | float | None = None
    codigo_cliente: str | None = Field(None, max_length=40)  # None: não muda
    # Só para descrição digitada (Mega fora do ar) ou trazida do nome do arquivo; a do Mega muda no Mega
    descricao: str | None = Field(None, max_length=300)


@rota.put("/desenhos/{coditem}")
def alterar(coditem: str, corpo: DesenhoEntrada, ctx: Contexto = Depends(GRAVAR), db: Session = Depends(get_db)) -> dict:
    desenho = _buscar(db, coditem)
    antes = _estado(desenho)
    numero_peso, numero_valor = _peso(corpo.peso), _valor(corpo.valor)
    if corpo.descricao is not None:
        nova = limpar_texto(corpo.descricao).strip()[:300]
        if nova != desenho.descricao:
            if desenho.origem_descricao == "mega":
                raise HTTPException(422, 'A descrição vem do Mega: altere no Mega e use "Atualizar do Mega".')
            if not nova:
                raise HTTPException(422, "Informe a descrição do item.")
            desenho.descricao, desenho.origem_descricao = nova, "manual"
    desenho.codigo_desenho = limpar_texto(corpo.codigo_desenho or "").strip()[:120]
    desenho.peso, desenho.valor = numero_peso, numero_valor
    if corpo.codigo_cliente is not None:
        desenho.codigo_cliente = _codigo_cliente(corpo.codigo_cliente)
    detalhes = diferencas(antes, _estado(desenho))
    if detalhes:
        _marcar_alteracao(desenho, ctx)
        auditar(db, ctx, "ALTERAR", "desenho", desenho.coditem, detalhes)
    db.commit()
    mensagem = f"Desenho do item {desenho.coditem} salvo." if detalhes else "Nada mudou."
    return {"mensagem": mensagem, "desenho": _para_tela(db, desenho)}


@rota.post("/desenhos/{coditem}/mega")
def atualizar_do_mega(coditem: str, ctx: Contexto = Depends(GRAVAR), db: Session = Depends(get_db)) -> dict:
    desenho = _buscar(db, coditem)
    try:
        achados = _do_mega([desenho.coditem])
    except mega.MegaIndisponivel as erro:
        raise HTTPException(422, f"{erro} O cadastro ficou como estava.") from None
    if desenho.coditem not in achados:
        raise HTTPException(422, f"O código {desenho.coditem} não existe no cadastro de produtos do Mega: o cadastro ficou como estava.")
    antes = _estado(desenho)
    produto = achados[desenho.coditem]
    desenho.descricao, desenho.origem_descricao = produto.descricao[:300], "mega"
    desenho.descricao_lida_em = datetime.now(UTC)
    if produto.codigo_cliente:  # sem código alternativo no Mega, fica o digitado
        desenho.codigo_cliente = _codigo_cliente(produto.codigo_cliente)
    detalhes = diferencas(antes, _estado(desenho))
    if detalhes:
        _marcar_alteracao(desenho, ctx)
    auditar(db, ctx, "ATUALIZAR_MEGA", "desenho", desenho.coditem, detalhes or {"descricao": "sem mudança"})
    db.commit()
    mensagem = "Item atualizado pelo Mega." if detalhes else "O item já está igual ao do Mega."
    return {"mensagem": mensagem, "desenho": _para_tela(db, desenho)}


@rota.post("/desenhos/{coditem}/pdf")
def trocar_pdf(
    coditem: str, arquivo: UploadFile = File(...), ctx: Contexto = Depends(GRAVAR), db: Session = Depends(get_db)
) -> dict:
    desenho = _buscar(db, coditem)
    anterior = desenho.arquivo
    desenho.arquivo, desenho.nome_arquivo = salvar_upload(arquivo, f"desenhos/{desenho.coditem}", PDF)
    _marcar_alteracao(desenho, ctx)
    # O PDF anterior continua guardado na pasta de arquivos; o caminho dele fica aqui
    auditar(db, ctx, "ALTERAR", "desenho", desenho.coditem, {"arquivo": [anterior, desenho.arquivo]})
    db.commit()
    return {"mensagem": f"PDF do desenho do item {desenho.coditem} {'trocado' if anterior else 'anexado'}.",
            "desenho": _para_tela(db, desenho)}  # fmt: skip


@rota.post("/desenhos/importar-pasta")
def importar_da_pasta(ctx: Contexto = Depends(GRAVAR), db: Session = Depends(get_db)) -> dict:
    """Traz para o cadastro os PDFs da pasta do sistema antigo que ainda não estão nele (uma vez só)."""
    pendentes = cadastro_desenhos.pendentes_da_pasta(db)
    if not pendentes:
        return {"mensagem": "Todos os desenhos da pasta já estão no cadastro.", "importados": 0, "do_mega": 0}
    try:
        achados, aviso = _do_mega([p["coditem"] for p in pendentes]), ""
    except mega.MegaIndisponivel as erro:
        achados, aviso = {}, f" {erro} As descrições vieram do nome dos arquivos. {DEPOIS_ATUALIZE}"
    agora, lida_em = agora_local(), datetime.now(UTC)
    trazidos = []
    for pdf in pendentes:
        produto = achados.get(pdf["coditem"])
        do_mega = produto is not None
        desenho = Desenho(
            coditem=pdf["coditem"], descricao=(produto.descricao if do_mega else pdf["descricao"])[:300],
            origem_descricao="mega" if do_mega else "pasta", descricao_lida_em=lida_em if do_mega else None,
            codigo_desenho=_sugestao_codigo(pdf["descricao"]), arquivo=pdf["arquivo"], nome_arquivo=pdf["nome"],
            codigo_cliente=_codigo_cliente(produto.codigo_cliente) if do_mega else "",
            criado_em=agora, criado_por=ctx.usuario.nome, alterado_em=agora, alterado_por=ctx.usuario.nome,
        )  # fmt: skip
        db.add(desenho)
        trazidos.append(desenho)
    auditar(db, ctx, "IMPORTAR", "desenho", None,
            {"itens": [{"coditem": d.coditem, "origem_descricao": d.origem_descricao, "codigo_desenho": d.codigo_desenho,
                        "arquivo": d.arquivo} for d in trazidos]})  # fmt: skip
    db.commit()
    n_mega = sum(1 for d in trazidos if d.origem_descricao == "mega")
    fora = [d.coditem for d in trazidos if d.origem_descricao != "mega"]
    if fora and not aviso:
        aviso = f" Não estão no cadastro de produtos do Mega (descrição do nome do arquivo): {', '.join(fora)}."
    return {"mensagem": f"{len(trazidos)} desenho(s) trazido(s) para o cadastro, {n_mega} com a descrição do Mega.{aviso}",
            "importados": len(trazidos), "do_mega": n_mega}  # fmt: skip
