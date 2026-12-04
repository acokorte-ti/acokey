"""Arquivos de referência que ficam na pasta de arquivos (fora do Git, porque são do cliente ou internos):

- recursos/desenhos/      PDFs dos desenhos do sistema antigo ("ORIGEM - <CODITEM> <descrição>.pdf"). Agora o
                          desenho de cada item vem do cadastro (tabela `desenhos`, app/desenhos.py); a pasta só é
                          lida para trazer esses PDFs para o cadastro
- recursos/instrucoes/    instruções da Qualidade (PDF)
- recursos/relatorios/    imagens usadas nos relatórios (ex.: pontos de dureza)
- recursos/modelos/       modelos de documento de terceiros (ex.: requisição de ensaio do laboratório)

A carga do sistema antigo copia tudo para lá.
"""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app import desenhos as cadastro_desenhos
from app.arquivos import resposta_arquivo
from app.config import config
from app.db import get_db
from app.seguranca import QUALQUER, Contexto

rota = APIRouter()


def pasta_recursos(nome: str) -> Path:
    return config().pasta_arquivos / "recursos" / nome


def listar_desenhos(db: Session) -> list[dict]:
    """Desenhos cadastrados (código do item, descrição e PDF), na ordem do código."""
    return [{"coditem": d.coditem, "descricao": d.descricao, "arquivo": d.arquivo} for d in cadastro_desenhos.todos(db)]


def caminho_recurso(pasta: str, nome: str) -> str:
    """Relativo à pasta de arquivos, só com o nome do arquivo (nada de subpastas vindas da URL)."""
    return f"recursos/{pasta}/{Path(nome).name}"


@rota.get("/recursos/desenhos")
def desenhos(_: Contexto = Depends(QUALQUER), db: Session = Depends(get_db)) -> list[dict]:
    return listar_desenhos(db)


@rota.get("/recursos/desenhos/{coditem}")
def desenho(coditem: str, _: Contexto = Depends(QUALQUER), db: Session = Depends(get_db)) -> FileResponse:
    achado = cadastro_desenhos.do_item(db, coditem)
    if not achado or not achado.arquivo:
        raise HTTPException(404, f"Não há PDF de desenho cadastrado para o item {coditem}.")
    return resposta_arquivo(achado.arquivo, achado.nome_arquivo or Path(achado.arquivo).name)


@rota.get("/recursos/instrucoes")
def instrucoes(_: Contexto = Depends(QUALQUER)) -> list[dict]:
    pasta = pasta_recursos("instrucoes")
    return [
        {"nome": p.stem, "arquivo": p.name, "tamanho_kb": p.stat().st_size // 1024}
        for p in (sorted(pasta.glob("*.pdf")) if pasta.is_dir() else [])
    ]


@rota.get("/recursos/instrucoes/{arquivo}")
def instrucao(arquivo: str, _: Contexto = Depends(QUALQUER)) -> FileResponse:
    if not arquivo.lower().endswith(".pdf"):
        raise HTTPException(404, "Instrução não encontrada.")
    return resposta_arquivo(caminho_recurso("instrucoes", arquivo), Path(arquivo).name)


@rota.get("/recursos/relatorios/{arquivo}")
def imagem_relatorio(arquivo: str, _: Contexto = Depends(QUALQUER)) -> FileResponse:
    if Path(arquivo).suffix.lower() not in (".png", ".jpg", ".jpeg"):
        raise HTTPException(404, "Imagem não encontrada.")
    return resposta_arquivo(caminho_recurso("relatorios", arquivo), Path(arquivo).name)
