"""Preenchimento dos modelos .docx de requisição de ensaio do laboratório externo.

Trazido do sistema antigo, com a regra do dono: o sistema preenche SÓ as células marcadas literalmente "Preencher" no
modelo (e o CONTATO, se a pessoa trocar) e não mexe em mais nada do layout ou do texto.

- São dois modelos, um por ensaio (pedido da Qualidade, 11/12/2026): o tipo de serviço do envio escolhe. "Ensaio de
  tração + Charpy" gera os dois documentos, um em cada botão.
- Os modelos são só para SC 4330 (material e valores são texto fixo): com lote ARK, o documento não sai, até a
  Qualidade definir o modelo do ARK.
- O que vai em cada célula "Preencher" sai do rótulo dela (a célula à esquerda terminada em ":" ou, senão, o
  título da coluna acima): DATA, IDENTIFICAÇÃO DA AMOSTRA, MATERIAL, ENSAIO, NORMA, QUANTIDADE, ITEM,
  INFORMAÇÕES ADICIONAIS. Rótulo desconhecido (ou sem valor): o marcador fica, para a Qualidade preencher à mão.
- A identificação vira um quadro com uma OP por casa, em colunas, e embaixo dele o texto da quantidade de CPs
  (parâmetro `modelo_ensaio_quantidade_<ensaio>`; vazio = não sai).
- Qual laboratório usa os modelos e quais são os arquivos ficam nos parâmetros (nada de nome de laboratório no
  código): `modelo_ensaio_prestador` (trecho do nome do prestador; vazio = os botões não aparecem) e
  `modelo_ensaio_arquivo_<ensaio>` (nome do .docx em recursos/modelos/).
- Pela tela, antes de baixar, a pessoa confere a data, o contato e a identificação e escolhe uma das fotos dos corpos
  de prova do envio, que entra no "preencher" do quadro da imagem (no modelo, uma tabela dentro da célula abaixo da
  identificação). As outras imagens do modelo ficam como estão.
"""
import io
import unicodedata
from collections.abc import Iterator
from copy import deepcopy
from datetime import date
from pathlib import Path

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor
from docx.table import Table, _Cell, _Row
from docx.text.paragraph import Paragraph
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.orm import Session

from app import parametros
from app.arquivos import caminho_seguro
from app.expedicao import material, numero_br
from app.models import EspecificacaoTipo

MARCADOR = "preencher"
# (trecho do rótulo, papel). A ordem importa: "NORMA DE ENSAIO" é norma, não ensaio.
_PAPEIS = (
    ("identifica", "identificacao"),
    ("norma", "norma"),
    ("material", "material"),
    ("ensaio", "ensaio"),
    ("analise", "ensaio"),
    ("quantidade", "quantidade"),
    ("qtd", "quantidade"),
    ("item", "item"),
    ("data", "data"),
    ("informa", "informacoes"),
    ("observa", "informacoes"),
)
ENSAIOS = {"tracao": "Tração", "charpy": "Charpy"}  # ensaio -> nome do modelo na tela
NOME_ENSAIO = {"tracao": "Ensaio de tração", "charpy": "Ensaio de impacto Charpy"}
NORMA_PADRAO = {"tracao": "ASTM A370", "charpy": "ASTM E23"}
CAMPO_CPS = {"tracao": "qt_cp_tracao", "charpy": "qt_cp_impacto"}
TIPOS_DO_MODELO = frozenset({"PIN", "BOX"})  # o texto fixo dos modelos é de SC 4330
ALTURA_MAX_FOTO = Cm(4.2)  # para a foto não empurrar o resto do formulário para a outra folha
# Elementos do parágrafo que carregam o texto do marcador (o resto, como a formatação do parágrafo, fica)
_COM_TEXTO = frozenset({"r", "hyperlink", "sdt", "ins", "smartTag", "fldSimple"})


def _normalizar(texto: str | None) -> str:
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower().strip()


# ---------------------------------------------------------------- qual modelo vale para o envio


def prestador_usa_modelo(db: Session, prestador: str | None) -> bool:
    trecho = _normalizar(parametros.ler(db, "modelo_ensaio_prestador", ""))
    return bool(trecho) and trecho in _normalizar(prestador)


def arquivo_modelo(db: Session, ensaio: str) -> Path | None:
    """O .docx do ensaio dentro de recursos/modelos/ (nunca fora da pasta de arquivos)."""
    nome = parametros.ler(db, f"modelo_ensaio_arquivo_{ensaio}").strip()
    return caminho_seguro(f"recursos/modelos/{Path(nome).name}") if nome else None


def rotulo_modelo(db: Session) -> str:
    """Nome do laboratório no botão ("Preencher modelo LAB EXEMPLO"), do parâmetro: nada de nome de laboratório no código."""
    return parametros.ler(db, "modelo_ensaio_prestador", "").strip().upper()


def _itens_do_ensaio(dados: dict, ensaio: str) -> list[dict]:
    """Os lotes com CP deste ensaio; se ninguém informou os CPs, todos os lotes do envio."""
    return [i for i in dados["itens"] if i[CAMPO_CPS[ensaio]]] or dados["itens"]


def impedimento(dados: dict, ensaio: str) -> str:
    """Por que o documento deste ensaio não pode sair ("" = pode)."""
    fora = [str(i["op"]) for i in _itens_do_ensaio(dados, ensaio) if i["tipo"] not in TIPOS_DO_MODELO]
    if not fora:
        return ""
    return (f"O modelo de {ENSAIOS[ensaio]} é só para PIN e BOX (SC 4330), e este envio tem ARK: OP {', '.join(fora)}. "
            "Tire o ARK do envio ou preencha o formulário do laboratório à mão.")  # fmt: skip


def modelos_do_envio(db: Session, dados: dict) -> list[dict]:
    """Os modelos que o envio pode gerar (um botão para cada), pelo tipo de serviço."""
    if not prestador_usa_modelo(db, dados["prestador"]):
        return []
    return [
        {"ensaio": ensaio, "nome": nome, "impedimento": impedimento(dados, ensaio)}
        for ensaio, nome in ENSAIOS.items()
        if dados[f"mostrar_{ensaio}"] and arquivo_modelo(db, ensaio) is not None
    ]


# ---------------------------------------------------------------- textos


def texto_material(db: Session, tipo: str) -> str:
    """'Aço SC 4330 – Temperado e Revenido para 30/39 HRc', com a dureza do cadastro de especificações."""
    espec = db.get(EspecificacaoTipo, tipo)
    base = f"Aço {material(tipo)} – Temperado e Revenido"
    if espec is not None and espec.dureza_min is not None and espec.dureza_max is not None:
        return f"{base} para {numero_br(espec.dureza_min)}/{numero_br(espec.dureza_max)} HRc"
    return base


def texto_norma(db: Session, ensaio: str) -> str:
    norma = parametros.ler(db, f"modelo_ensaio_norma_{ensaio}", NORMA_PADRAO[ensaio])
    codigo = parametros.ler(db, "especificacao_codigo").strip()
    return f"{norma}\n{codigo}" if codigo and codigo not in norma else norma


def texto_identificacao(dados: dict, ensaio: str) -> str:
    """Uma OP por linha (lotes da mesma OP juntos); a quantidade de CPs só aparece quando é mais de um."""
    por_op: dict[str, int] = {}
    for item in _itens_do_ensaio(dados, ensaio):
        por_op[str(item["op"])] = por_op.get(str(item["op"]), 0) + item[CAMPO_CPS[ensaio]]
    return "\n".join(f"OP {op} ({cps} CPs)" if cps > 1 else f"OP {op}" for op, cps in por_op.items())


def total_cps(dados: dict, ensaio: str) -> int:
    return sum(i[CAMPO_CPS[ensaio]] for i in dados["itens"])


def texto_quantidade(db: Session, dados: dict, ensaio: str) -> str | None:
    """Texto embaixo das OPs, como "(07 CPs – série de 3)". None: o modelo deste ensaio não tem esse texto."""
    formato = parametros.ler(db, f"modelo_ensaio_quantidade_{ensaio}").strip()
    if not formato:
        return None
    total = total_cps(dados, ensaio)
    texto = formato.replace("{cps}", f"{total:02d}")
    return "" if not total else texto.replace(" CPs", " CP") if total == 1 else texto


def _data_do_envio(dados: dict) -> date | None:
    return dados.get("data_emissao") or dados.get("data_envio")


def _valores(db: Session, dados: dict, ensaio: str) -> dict[str, str]:
    """O que entra nas células "Preencher", por papel."""
    data = _data_do_envio(dados)
    itens = _itens_do_ensaio(dados, ensaio)
    total = total_cps(dados, ensaio)
    informacoes = [dados["observacoes"]] if dados.get("observacoes") else []
    return {
        "data": data.strftime("%d/%m/%Y") if data else "",
        "identificacao": texto_identificacao(dados, ensaio),
        "material": texto_material(db, itens[0]["tipo"]) if itens else "",
        "ensaio": parametros.ler(db, f"modelo_ensaio_texto_{ensaio}", NOME_ENSAIO[ensaio]),
        "norma": texto_norma(db, ensaio),
        "quantidade": str(total) if total else "",
        "item": "1",
        "informacoes": " · ".join([*informacoes, f"Nº interno: {dados['numero']}"]),
    }


def previa_modelo(db: Session, caminho: Path, dados: dict, ensaio: str) -> dict:
    """O que a tela mostra para conferir antes de gerar."""
    data = _data_do_envio(dados)
    celula = _celula_do_contato(docx.Document(str(caminho)))
    contato = celula.text.strip() if celula is not None else None  # None: o modelo não tem o campo
    return {
        "data": data.isoformat() if data else None,
        "contato": "" if contato is not None and contato.lower() == MARCADOR else contato,
        "identificacao": texto_identificacao(dados, ensaio),
        "quantidade": texto_quantidade(db, dados, ensaio),
        "nome": ENSAIOS[ensaio],
        "rotulo": rotulo_modelo(db),
        "fotos": dados["fotos"],
    }


# ---------------------------------------------------------------- mexendo no .docx


def _diz_preencher(celula: _Cell) -> bool:
    return (celula.text or "").strip().lower() == MARCADOR


def _primeira_linha(texto: str | None) -> str:
    for linha in (texto or "").splitlines():
        if linha.strip():
            return linha.strip()
    return ""


def _celulas(linha: _Row) -> list[tuple[int, _Cell]]:
    """(coluna, célula) sem repetir a célula mesclada que ocupa várias colunas."""
    vistas, saida = set(), []
    for coluna, celula in enumerate(linha.cells):
        if id(celula._tc) in vistas:
            continue
        vistas.add(id(celula._tc))
        saida.append((coluna, celula))
    return saida


def _papel(tabela: Table, linha: int, coluna: int) -> str:
    """O que a célula "Preencher" pede, pelo rótulo à esquerda ("DATA:") ou pelo título da coluna acima."""
    linhas = list(tabela.rows)
    celulas = linhas[linha].cells
    esquerda = ""
    for c in range(coluna - 1, -1, -1):
        if celulas[c]._tc is not celulas[coluna]._tc:
            esquerda = _primeira_linha(celulas[c].text)
            break
    rotulo = esquerda if esquerda.endswith(":") else ""
    if not rotulo:
        for acima in range(linha - 1, -1, -1):
            celulas_acima = linhas[acima].cells
            if coluna >= len(celulas_acima):
                continue  # tabela irregular: a linha de cima tem menos colunas
            texto = _primeira_linha(celulas_acima[coluna].text)
            if texto and texto.lower() != MARCADOR:
                rotulo = texto
                break
    rotulo = _normalizar(rotulo or esquerda)
    return next((papel for trecho, papel in _PAPEIS if trecho in rotulo), "")


def _celula_do_contato(documento) -> _Cell | None:
    """A célula à direita de "CONTATO:"."""
    for tabela in documento.tables:
        for linha in tabela.rows:
            celulas = [celula for _, celula in _celulas(linha)]
            for rotulo, valor in zip(celulas, celulas[1:], strict=False):
                if _normalizar(rotulo.text) == "contato:":
                    return valor
    return None


def _tirar_texto(paragrafo: Paragraph) -> None:
    for filho in list(paragrafo._p):
        if filho.tag.rpartition("}")[2] in _COM_TEXTO:
            paragrafo._p.remove(filho)


def _escrever_no_paragrafo(paragrafo: Paragraph, texto: str, formato) -> None:
    """Põe o texto no parágrafo com a letra do marcador (`formato`: o rPr dele), sem o destaque (negrito, cor...)."""
    _tirar_texto(paragrafo)
    for indice, trecho in enumerate(texto.split("\n")):
        run = paragrafo.add_run()
        if formato is not None:
            run._r.insert(0, deepcopy(formato))
        if indice:
            run.add_break()
        run.add_text(trecho)
        run.bold = run.italic = run.underline = False
        run.font.highlight_color = None
        run.font.color.rgb = RGBColor(0, 0, 0)


def _formato(paragrafo: Paragraph):
    """O rPr (letra, tamanho) do primeiro texto do parágrafo."""
    return deepcopy(paragrafo.runs[0]._r.rPr) if paragrafo.runs and paragrafo.runs[0]._r.rPr is not None else None


def _escrever(celula: _Cell, texto: str) -> None:
    """Troca o marcador pelo texto, sem negrito/sublinhado/cor de destaque do marcador; mantém fonte e tamanho."""
    paragrafo = celula.paragraphs[0]
    _escrever_no_paragrafo(paragrafo, texto, _formato(paragrafo))
    for extra in list(celula.paragraphs[1:]):
        extra._element.getparent().remove(extra._element)


def _colunas(linhas: list[str]) -> int:
    """Em quantas colunas as OPs cabem no quadro da identificação, para o formulário continuar em uma folha."""
    maior = max(len(linha) for linha in linhas)
    if len(linhas) <= 7 or maior > 18:
        return 1
    return 2 if len(linhas) <= 14 or maior > 10 else 3


def _grade(celula: _Cell, linhas: int, colunas: int) -> Table:
    """Tabela com bordas, do tamanho da célula (sem depender dos estilos que existem no modelo)."""
    tabela = celula.add_table(linhas, colunas)
    tabela.alignment = WD_TABLE_ALIGNMENT.CENTER
    propriedades = tabela._tbl.tblPr
    largura = propriedades.find(qn("w:tblW"))
    if largura is None:
        largura = OxmlElement("w:tblW")
        propriedades.append(largura)
    largura.set(qn("w:type"), "pct")
    largura.set(qn("w:w"), "5000")
    bordas = OxmlElement("w:tblBorders")
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
        borda = OxmlElement(f"w:{lado}")
        for atributo, valor in (("val", "single"), ("sz", "4"), ("space", "0"), ("color", "auto")):
            borda.set(qn(f"w:{atributo}"), valor)
        bordas.append(borda)
    margens = OxmlElement("w:tblCellMar")
    for lado in ("left", "right"):
        margem = OxmlElement(f"w:{lado}")
        margem.set(qn("w:w"), "28")
        margem.set(qn("w:type"), "dxa")
        margens.append(margem)
    # A ordem dos elementos é a do padrão do Word: tblBorders e tblCellMar vêm antes de tblLook
    visual = propriedades.find(qn("w:tblLook"))
    for novo in (bordas, margens):
        if visual is not None:
            visual.addprevious(novo)
        else:
            propriedades.append(novo)
    return tabela


def _escrever_identificacao(celula: _Cell, texto: str, quantidade: str) -> None:
    """Troca o marcador pelo quadro das OPs (uma por casa, de cima para baixo) e, embaixo, o texto da quantidade."""
    linhas = [linha.strip() for linha in texto.split("\n") if linha.strip()]
    if not linhas:
        return  # o marcador fica, para preencher à mão
    marcador = celula.paragraphs[0]
    formato = _formato(marcador)
    paragrafo_modelo = deepcopy(marcador._p)
    colunas = _colunas(linhas)
    for paragrafo in list(celula.paragraphs):
        paragrafo._p.getparent().remove(paragrafo._p)

    def preparar(paragrafo: Paragraph, conteudo: str, antes_depois: float) -> None:
        """Deixa o parágrafo igual ao do marcador (alinhamento, letra), com as linhas mais juntas."""
        if paragrafo_modelo.pPr is not None:
            if paragrafo._p.pPr is not None:
                paragrafo._p.remove(paragrafo._p.pPr)
            paragrafo._p.insert(0, deepcopy(paragrafo_modelo.pPr))
        _escrever_no_paragrafo(paragrafo, conteudo, formato)
        if colunas == 3:  # letra menor, para "OP 900001" caber numa linha só
            for run in paragrafo.runs:
                run.font.size = Pt(7.5)
        ajuste = paragrafo.paragraph_format
        ajuste.left_indent = ajuste.right_indent = ajuste.first_line_indent = 0
        ajuste.line_spacing = 1
        ajuste.space_before = ajuste.space_after = Pt(antes_depois)

    por_coluna = -(-len(linhas) // colunas)
    grade = _grade(celula, por_coluna, colunas)
    for indice in range(por_coluna * colunas):
        coluna, linha = divmod(indice, por_coluna)
        preparar(grade.cell(linha, coluna).paragraphs[0], linhas[indice] if indice < len(linhas) else "", 1.5)
    preparar(celula.paragraphs[-1], quantidade, 2)  # o Word exige um parágrafo depois da tabela
    if not quantidade:
        celula.paragraphs[-1].paragraph_format.line_spacing = Pt(2)


# ---------------------------------------------------------------- foto do corpo de prova


def imagem_para_docx(conteudo: bytes) -> bytes:
    """Foto (JPG/PNG) em pé (orientação do celular), reduzida e em JPEG, para não inchar o .docx."""
    try:
        with Image.open(io.BytesIO(conteudo)) as imagem:
            imagem = ImageOps.exif_transpose(imagem).convert("RGB")
            imagem.thumbnail((1600, 1600))
            saida = io.BytesIO()
            imagem.save(saida, "JPEG", quality=85, optimize=True)
            return saida.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as erro:
        raise ValueError("A foto do corpo de prova não abriu como imagem.") from erro


def _tabelas_dentro(tabelas) -> Iterator[Table]:
    """As tabelas que estão dentro das células (o quadro da imagem do corpo de prova, no modelo, é uma delas)."""
    for tabela in tabelas:
        for linha in tabela.rows:
            for _, celula in _celulas(linha):
                yield from celula.tables
                yield from _tabelas_dentro(celula.tables)


def _lugar_da_foto(documento) -> tuple[_Cell, Paragraph] | None:
    """O parágrafo "preencher" do quadro da imagem (a tabela dentro da célula). As outras imagens do modelo (tabela de
    valores, desenho do CP) ficam onde estão."""
    for tabela in _tabelas_dentro(documento.tables):
        for linha in tabela.rows:
            for _, celula in _celulas(linha):
                for paragrafo in celula.paragraphs:
                    if _normalizar(paragrafo.text) == MARCADOR:
                        return celula, paragrafo
    return None


def _por_a_foto(celula: _Cell, paragrafo: Paragraph, jpeg: bytes) -> None:
    """Troca o marcador pela foto, sem distorcer: o maior tamanho que cabe na largura da célula (menos a margem) e em
    ALTURA_MAX_FOTO."""
    _tirar_texto(paragrafo)
    largura = max(int(celula.width) - int(Cm(0.4)), int(Cm(3))) if celula.width else int(Cm(7))
    with Image.open(io.BytesIO(jpeg)) as imagem:
        escala = min(largura / imagem.width, int(ALTURA_MAX_FOTO) / imagem.height)
        tamanho = (int(imagem.width * escala), int(imagem.height * escala))
    paragrafo.paragraph_format.line_spacing = 1  # o espaço entre linhas do modelo aumentaria a altura da foto
    run = paragrafo.add_run()
    run.underline = False  # o estilo do modelo é sublinhado: riscaria embaixo da foto
    run.add_picture(io.BytesIO(jpeg), width=Emu(tamanho[0]), height=Emu(tamanho[1]))


def preencher_modelo(db: Session, caminho: Path, dados: dict, ensaio: str, *, data: date | None = None, contato: str | None = None,
                     identificacao: str | None = None, quantidade: str | None = None, foto: bytes | None = None) -> bytes:  # fmt: skip
    """Preenche as células "Preencher" do modelo do ensaio. O que vem da tela (conferido pela pessoa) vale no lugar do
    calculado. `foto` (JPEG de imagem_para_docx) entra no "preencher" do quadro da imagem; sem esse campo no modelo,
    ValueError."""
    documento = docx.Document(str(caminho))
    valores = _valores(db, dados, ensaio)
    if data is not None:
        valores["data"] = data.strftime("%d/%m/%Y")
    if identificacao:
        valores["identificacao"] = identificacao
    if quantidade is None:
        quantidade = texto_quantidade(db, dados, ensaio) or ""
    celula_contato = _celula_do_contato(documento)
    if celula_contato is not None and contato and contato != celula_contato.text.strip():
        _escrever(celula_contato, contato)
    for tabela in documento.tables:
        for numero, linha in enumerate(tabela.rows):
            for coluna, celula in _celulas(linha):
                if not _diz_preencher(celula):
                    continue
                papel = _papel(tabela, numero, coluna)
                if papel == "identificacao":
                    _escrever_identificacao(celula, valores[papel], quantidade)
                elif valores.get(papel):  # sem valor, o marcador fica para preencher à mão
                    _escrever(celula, valores[papel])
    if foto is not None:
        lugar = _lugar_da_foto(documento)
        if lugar is None:
            raise ValueError('O modelo não tem o campo "preencher" da imagem do corpo de prova. Avise o administrador.')
        _por_a_foto(*lugar, foto)
    saida = io.BytesIO()
    documento.save(saida)
    return saida.getvalue()
