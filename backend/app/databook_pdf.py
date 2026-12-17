"""Montagem do PDF do databook (dossiê de qualidade do produto que vai para o cliente).

Porte de legado/databook.py (função `montar`): capa, índice com links, página-separador por seção, os documentos
anexados, rodapé numerado ("Página X de Y"), marcadores e compressão final. Mesmo layout, textos e cálculos.

Diferenças em relação ao antigo, por causa do servidor:
- os documentos chegam prontos em `Secao`/`Documento` (o antigo copiava os anexos para pastas e lia de lá);
- assinatura na capa: a IMAGEM da assinatura digital de quem elaborou e de quem aprovou. O antigo escrevia o nome
  em letra cursiva do Windows (Segoe Script), que não existe no Linux; sem imagem cadastrada, sai o nome em itálico,
  que era o que o antigo fazia quando não achava a fonte cursiva;
- fontes de `pdf_comum.fontes()` (com acentos no servidor) no lugar da Helvetica;
- a compressão é feita na memória e só fica se o arquivo diminuir;
- o checklist só aceita o documento na seção dele (o antigo aceitava a palavra no nome do arquivo, em qualquer
  seção) e aponta o documento que cita o item, mas foi anexado em outro lugar.
"""
import io
import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from app.pdf_comum import fontes

IMG_EXT = {".jpg", ".jpeg", ".png"}
PDF_EXT = {".pdf"}
AZUL = colors.HexColor("#1F3A5F")
CINZA = colors.HexColor("#666666")
PRETO = colors.HexColor("#1B2430")
ROTULO_CZ = colors.HexColor("#555555")
FONTE_ASSINATURA = "Helvetica-Oblique"  # nome escrito quando o usuário não tem imagem de assinatura
LINHAS_POR_PAGINA = 38


class SemDocumentos(Exception):
    """Nenhum documento do lote pôde entrar no databook."""


@dataclass
class Documento:
    nome: str  # nome do arquivo, para o relatório de conferência
    caminho: Path | None  # None: o arquivo não está na pasta de arquivos (vira alerta no relatório)

    @property
    def titulo(self) -> str:
        return limpar_titulo(self.nome)


@dataclass
class Secao:
    titulo: str
    documentos: list[Documento] = field(default_factory=list)


@dataclass
class Capa:
    empresa: str
    cliente: str
    projeto: str
    produto: str
    pedido: str
    lote: str
    qtd: str
    numero_documento: str
    revisao: str
    data: str  # data de emissão (= data de aprovação digitada na tela), "dd/mm/aaaa"
    elaborado_por: str = ""
    elaborado_cargo: str = ""
    assinatura_elaborado: Path | None = None
    aprovado_por: str = ""
    aprovado_cargo: str = ""
    assinatura_aprovado: Path | None = None
    data_aprovacao: str = ""


@dataclass
class Resultado:
    pdf: bytes
    paginas: int
    relatorio: str  # texto do relatório de conferência (o antigo gravava Relatorio_Conferencia_*.txt)
    alertas: list[str]
    tamanho_antes: int
    tamanho_depois: int


# ----------------------------------------------------------------- utilidades
def _mb(tamanho: int) -> str:
    """Bytes em MB como os e-mails e portais contam (1 MB = 1.000.000 bytes), com vírgula: '10,4 MB'."""
    return f"{tamanho / 1_000_000:.1f} MB".replace(".", ",")


def limpar_titulo(nome: str) -> str:
    """'01_Certificado_Composicao_Quimica' -> 'Certificado Composicao Quimica'; tira a extensão de arquivo."""
    nome = Path(nome).stem if Path(nome).suffix.lower() in (PDF_EXT | IMG_EXT) else nome
    nome = re.sub(r"^\d+[\s_.\-]*", "", nome)
    return nome.replace("_", " ").strip() or "Sem título"


def normalizar(txt: str) -> str:
    txt = unicodedata.normalize("NFKD", txt)
    return "".join(c for c in txt if not unicodedata.combining(c)).lower()


def truncar(txt: str, fonte: str, tam: float, largura: float) -> str:
    if stringWidth(txt, fonte, tam) <= largura:
        return txt
    while txt and stringWidth(txt + "...", fonte, tam) > largura:
        txt = txt[:-1]
    return txt + "..."


def imagem_para_pdf(caminho: Path) -> bytes:
    """Foto ou digitalização (JPG/PNG) numa página A4, deitada se a imagem for mais larga que alta."""
    with Image.open(caminho) as im:
        w, h = im.size
    pw, ph = A4
    if w > h:  # paisagem
        pw, ph = ph, pw
    margem = 15 * mm
    esc = min((pw - 2 * margem) / w, (ph - 2 * margem) / h)
    iw, ih = w * esc, h * esc
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(pw, ph))
    c.drawImage(ImageReader(str(caminho)), (pw - iw) / 2, (ph - ih) / 2, iw, ih)
    c.save()
    return buf.getvalue()


def abrir_documento(caminho: Path | None) -> PdfReader:
    """Devolve um PdfReader ou levanta exceção (arquivo corrompido, com senha, sem páginas)."""
    if caminho is None or not caminho.is_file():
        raise ValueError("arquivo não encontrado no servidor")
    if caminho.suffix.lower() in IMG_EXT:
        return PdfReader(io.BytesIO(imagem_para_pdf(caminho)))
    reader = PdfReader(str(caminho))
    if reader.is_encrypted and reader.decrypt("") == 0:
        raise ValueError("PDF protegido por senha")
    if len(reader.pages) == 0:
        raise ValueError("PDF sem páginas")
    return reader


# ----------------------------------------------------------------- páginas geradas
def _assinatura(c: canvas.Canvas, x: float, largura: float, nome: str, imagem: Path | None) -> None:
    """Imagem da assinatura digital acima da linha; sem imagem, o nome em itálico (como o antigo sem a fonte cursiva)."""
    if imagem:
        try:
            c.drawImage(ImageReader(str(imagem)), x + 10 * mm, 38 * mm, largura - 20 * mm, 13 * mm,
                        preserveAspectRatio=True, anchor="s", mask="auto")  # fmt: skip
            return
        except Exception:  # imagem ilegível: cai no nome escrito, a capa não deixa de sair
            pass
    c.setFillColor(colors.black)
    c.setFont(FONTE_ASSINATURA, 10)
    c.drawCentredString(x + largura / 2, 42 * mm, truncar(nome, FONTE_ASSINATURA, 10, largura - 10 * mm))


def gerar_capa(capa: Capa, logo: Path | None) -> bytes:
    """Capa minimalista: sem barra de cabeçalho preenchida, título e rótulos em cinza escuro/preto, azul só como
    linha fina de destaque (pedido do cliente, para reduzir o peso visual da página)."""
    f = fontes()
    normal, negrito = f["normal"], f["negrito"]
    w, h = A4
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)

    x_texto = 20 * mm
    if logo and logo.exists():
        try:
            c.drawImage(ImageReader(str(logo)), 20 * mm, h - 32 * mm, 28 * mm, 18 * mm,
                        preserveAspectRatio=True, anchor="w", mask="auto")  # fmt: skip
            x_texto = 54 * mm
        except Exception:
            pass
    c.setFillColor(PRETO)
    c.setFont(negrito, 11)
    c.drawString(x_texto, h - 22 * mm, truncar(capa.empresa, negrito, 11, w - x_texto - 20 * mm))

    c.setStrokeColor(AZUL)
    c.setLineWidth(1.3)
    c.line(20 * mm, h - 38 * mm, w - 20 * mm, h - 38 * mm)

    c.setFillColor(PRETO)
    c.setFont(negrito, 32)
    c.drawCentredString(w / 2, h - 70 * mm, "DATABOOK")
    c.setFont(normal, 13)
    c.setFillColor(CINZA)
    c.drawCentredString(w / 2, h - 79 * mm, "Dossiê de Qualidade do Produto")

    campos = [
        ("Cliente", capa.cliente),
        ("Especificação / Projeto", capa.projeto),
        ("Produto", capa.produto),
        ("Nº do pedido (PO)", capa.pedido),
        ("Lote", capa.lote),
        ("QTD - Lote", capa.qtd),
        ("Nº do documento", capa.numero_documento),
        ("Revisão", capa.revisao),
        ("Data de emissão", capa.data),
    ]
    y = h - 98 * mm
    x1, x2 = 30 * mm, 98 * mm
    for rotulo, valor in campos:
        c.setFont(negrito, 9.5)
        c.setFillColor(ROTULO_CZ)
        c.drawString(x1, y, rotulo.upper())
        c.setFont(normal, 11)
        c.setFillColor(colors.black)
        c.drawString(x2, y, truncar(str(valor), normal, 11, w - x2 - 25 * mm))
        c.setStrokeColor(colors.HexColor("#DDDDDD"))
        c.setLineWidth(0.5)
        c.line(x1, y - 2.5 * mm, w - 25 * mm, y - 2.5 * mm)
        y -= 11 * mm

    # bloco de aprovação - discreto: sem caixa nem barra preenchida, só o título e uma linha fina separando
    data_assin = capa.data_aprovacao or capa.data
    blocos = [
        ("Elaborado por", capa.elaborado_por, capa.elaborado_cargo, capa.assinatura_elaborado),
        ("Aprovado por", capa.aprovado_por, capa.aprovado_cargo, capa.assinatura_aprovado),
    ]
    caixa_w = (w - 60 * mm) / 2
    topo = 60 * mm
    c.setStrokeColor(colors.HexColor("#DDDDDD"))
    c.setLineWidth(0.5)
    c.line(30 * mm, topo, w - 30 * mm, topo)
    for i, (titulo, nome, cargo, imagem) in enumerate(blocos):
        x = 30 * mm + i * caixa_w
        c.setFillColor(ROTULO_CZ)
        c.setFont(negrito, 9)
        c.drawCentredString(x + caixa_w / 2, topo - 7 * mm, titulo.upper())
        _assinatura(c, x, caixa_w, nome, imagem)
        c.setStrokeColor(colors.HexColor("#AAAAAA"))
        c.setLineWidth(0.4)
        c.line(x + 10 * mm, 37 * mm, x + caixa_w - 10 * mm, 37 * mm)
        # nome por extenso + cargo
        c.setFillColor(colors.black)
        c.setFont(negrito, 9)
        c.drawCentredString(x + caixa_w / 2, 32 * mm, truncar(nome, negrito, 9, caixa_w - 10 * mm))
        c.setFillColor(CINZA)
        c.setFont(normal, 8)
        if cargo:
            c.drawCentredString(x + caixa_w / 2, 27 * mm, truncar(cargo, normal, 8, caixa_w - 10 * mm))
        if data_assin:
            c.drawCentredString(x + caixa_w / 2, 22 * mm, f"Data: {data_assin}")
        if i == 0:
            c.setStrokeColor(colors.HexColor("#EEEEEE"))
            c.setLineWidth(0.4)
            c.line(x + caixa_w, 18 * mm, x + caixa_w, topo)
    c.save()
    return buf.getvalue()


def gerar_indice(entradas: list[tuple[int, str, int]]) -> tuple[bytes, int, list]:
    """entradas: (nivel, texto, pagina_destino). Devolve (pdf, nº de páginas, links), links = [(pág. do índice, ret., destino)]."""
    f = fontes()
    w, h = A4
    n_pags = max(1, math.ceil(len(entradas) / LINHAS_POR_PAGINA))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    links = []
    for p in range(n_pags):
        c.setFillColor(AZUL)
        c.setFont(f["negrito"], 20)
        c.drawString(20 * mm, h - 25 * mm, "ÍNDICE")
        c.setStrokeColor(AZUL)
        c.setLineWidth(1.2)
        c.line(20 * mm, h - 29 * mm, w - 20 * mm, h - 29 * mm)
        y = h - 40 * mm
        for nivel, texto, pg in entradas[p * LINHAS_POR_PAGINA:(p + 1) * LINHAS_POR_PAGINA]:
            if nivel == 0:
                fonte, tam, recuo = f["negrito"], 10.5, 0
                y -= 1.5 * mm
                c.setFillColor(AZUL)
            else:
                fonte, tam, recuo = f["normal"], 9.5, 8 * mm
                c.setFillColor(colors.black)
            x0 = 20 * mm + recuo
            x_pg = w - 20 * mm
            c.setFont(fonte, tam)
            texto_ok = truncar(texto, fonte, tam, x_pg - x0 - 22 * mm)
            c.drawString(x0, y, texto_ok)
            c.drawRightString(x_pg, y, str(pg))
            fim_txt = x0 + stringWidth(texto_ok, fonte, tam) + 2 * mm
            ini_num = x_pg - stringWidth(str(pg), fonte, tam) - 2 * mm
            if ini_num > fim_txt:  # pontilhado até o número da página
                c.setStrokeColor(colors.HexColor("#999999"))
                c.setLineWidth(0.6)
                c.setDash(0.6, 2.2)
                c.line(fim_txt, y + 0.8 * mm, ini_num, y + 0.8 * mm)
                c.setDash()
            links.append((p, (20 * mm, y - 1.5 * mm, x_pg, y + 4 * mm), pg))
            y -= 6.6 * mm if nivel == 0 else 6 * mm
        c.showPage()
    c.save()
    return buf.getvalue(), n_pags, links


def gerar_separador(numero: int, titulo: str, n_docs: int) -> bytes:
    """Página-separador no estilo da capa: bloco centralizado, texto cinza escuro e uma linha fina azul."""
    f = fontes()
    w, h = A4
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    cy = h / 2
    c.setFillColor(ROTULO_CZ)
    c.setFont(f["negrito"], 10)
    c.drawCentredString(w / 2, cy + 15 * mm, f"SEÇÃO {numero}")
    c.setFillColor(PRETO)
    c.setFont(f["negrito"], 20)
    c.drawCentredString(w / 2, cy + 5 * mm, truncar(titulo.upper(), f["negrito"], 20, w - 30 * mm))
    c.setStrokeColor(AZUL)
    c.setLineWidth(1.3)
    c.line(60 * mm, cy - 1 * mm, w - 60 * mm, cy - 1 * mm)
    c.setFillColor(CINZA)
    c.setFont(f["normal"], 10)
    c.drawCentredString(w / 2, cy - 9 * mm, f"{n_docs} documento(s)")
    c.save()
    return buf.getvalue()


def gerar_carimbos(tamanhos: list[tuple[float, float]], capa: Capa, primeira_numerada: int, total: int) -> PdfReader:
    """Uma página transparente por página final, com o rodapé numerado (a capa não é numerada)."""
    normal = fontes()["normal"]
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    ref = f"{capa.numero_documento} Rev. {capa.revisao}"
    for i, (w, h) in enumerate(tamanhos):
        c.setPageSize((w, h))
        if i >= primeira_numerada:
            c.setFont(normal, 7.5)
            c.setFillColor(CINZA)
            c.setStrokeColor(colors.HexColor("#AAAAAA"))
            c.setLineWidth(0.4)
            c.line(12 * mm, 9 * mm, w - 12 * mm, 9 * mm)
            c.drawString(12 * mm, 5.5 * mm, truncar(f"{capa.cliente} - {capa.projeto}", normal, 7.5, w * 0.45))
            if w > 400:
                c.drawCentredString(w / 2, 5.5 * mm, ref)
            c.drawRightString(w - 12 * mm, 5.5 * mm, f"Página {i + 1} de {total}")
        c.showPage()
    c.save()
    return PdfReader(io.BytesIO(buf.getvalue()))


# ----------------------------------------------------------------- checklist e compressão
def conferir_checklist(checklist: list[str], secoes: list[tuple[str, list[dict]]]) -> list[str]:
    """Itens do checklist sem a seção deles no databook (cada item é uma palavra do título da sua seção: "charpy" em
    "Ensaio de Impacto Charpy").

    O nome do arquivo não conta. O antigo aceitava o nome, e um laudo de Charpy anexado no ensaio de tração passava
    sem alerta, dentro da seção de tração, sem a seção do Charpy no índice.
    """
    titulos = [normalizar(titulo) for titulo, docs in secoes if docs]
    return [item for item in checklist if not any(normalizar(item) in t for t in titulos)]


def citados_fora_do_lugar(item: str, secoes: list[tuple[str, list[dict]]]) -> list[str]:
    """'Seção/arquivo' dos documentos que citam no nome um item do checklist que ficou sem seção (anexado no lugar errado)."""
    chave = normalizar(item)
    return [f"{titulo}/{d['nome']}" for titulo, docs in secoes for d in docs if chave in normalizar(d["nome"])]


# Níveis de compressão, do mais leve ao mais forte: (dpi das imagens grandes, qualidade JPEG, dpi das fotos pequenas).
# O databook usa o primeiro; se passar do tamanho máximo, tenta o seguinte (pedido de 17/12/2026: até 10 MB).
NIVEIS_COMPRESSAO = ((150, 75, 220), (120, 65, 170), (100, 55, 130), (85, 50, 110))
FILTROS_COMPRIMIDOS = {"FlateDecode", "DCTDecode", "JPXDecode", "CCITTFaxDecode", "JBIG2Decode", "LZWDecode", "RunLengthDecode"}


class DatabookGrande(Exception):
    """Nem a compressão mais forte deixou o databook dentro do tamanho máximo."""


def comprimir_pdf(
    pdf: bytes, dpi_max: int = 150, qualidade_jpeg: int = 75, dpi_pequenas: int = 220, area_min_fracao: float = 0.08
) -> bytes:
    """Reduz o PDF final para o envio ao cliente (comum 10+ MB -> 2-3 MB).

    Tira objetos repetidos/sem uso, comprime e reamostra as imagens com resolução além do necessário:
    - grandes (certificados digitalizados em página inteira): até `dpi_max`, recodificadas como JPEG;
    - pequenas (menos de `area_min_fracao` da página): fotos de celular num quadro de poucos centímetros chegam a
      1000 dpi; vão até `dpi_pequenas`. Foto (JPEG ou imagem de milhares de cores) vira JPEG; traço de assinatura,
      carimbo ou desenho, de poucas cores, é regravado sem perda;
    - imagem com transparência de verdade (assinatura, logo) fica como está; camada toda opaca é descartada;
    - imagem gravada sem compressão nenhuma (relatório que embute a foto em formato bruto) é regravada.
    Cada imagem só é trocada se ficar menor. Qualquer falha devolve o PDF original: a compressão nunca impede a
    entrega do databook.
    """
    try:
        doc = pymupdf.open(stream=pdf, filetype="pdf")
        feitas: set[int] = set()
        for page in doc:
            area_pagina = page.rect.width * page.rect.height or 1
            imagens = page.get_images(full=True)
            if not imagens:
                continue
            # onde cada imagem é desenhada, numa leitura só por página (get_image_rects por imagem refaz a página toda);
            # a página pode listar imagem que só outra página desenha
            caixas: dict[int, pymupdf.Rect] = {}
            for desenho in page.get_image_info(xrefs=True):
                caixas.setdefault(desenho["xref"], pymupdf.Rect(desenho["bbox"]))
            for img in imagens:
                xref, smask, pix_w, filtro = img[0], img[1], img[2], img[8]
                r = caixas.get(xref)
                if xref in feitas or r is None or r.width <= 0 or r.height <= 0:
                    continue
                feitas.add(xref)
                pequena = (r.width * r.height) / area_pagina < area_min_fracao
                dpi_atual = pix_w / (r.width / 72)
                limite = dpi_pequenas if pequena else dpi_max
                sem_compressao = not (set(filtro.split()) & FILTROS_COMPRIMIDOS) if filtro else True
                if dpi_atual <= limite and not sem_compressao:
                    continue
                try:
                    _trocar_imagem(doc, page, xref, pequena, smask, min(1.0, limite / dpi_atual), qualidade_jpeg)
                except Exception:
                    continue  # imagem de formato raro: mantém a original
        saida = doc.tobytes(garbage=4, deflate=True, clean=True)
        doc.close()
    except Exception:
        return pdf
    return saida if len(saida) < len(pdf) else pdf


def _trocar_imagem(doc, page, xref: int, pequena: bool, smask: int, fator: float, qualidade_jpeg: int) -> None:
    if smask and _transparente(doc, smask):
        return  # assinatura ou logo com transparência de verdade: fica como está
    info = doc.extract_image(xref)
    pil_img = Image.open(io.BytesIO(info["image"]))
    if pil_img.mode not in ("RGB", "L"):
        pil_img = pil_img.convert("RGB")
    if fator < 1:
        novo = (max(1, int(pil_img.width * fator)), max(1, int(pil_img.height * fator)))
        pil_img = pil_img.resize(novo, Image.Resampling.LANCZOS)
    # foto: JPEG de origem ou milhares de cores; traço (assinatura, carimbo, desenho) tem poucas cores
    foto = info["ext"] in ("jpg", "jpeg", "jpx") or pil_img.getcolors(maxcolors=2048) is None
    buf = io.BytesIO()
    if pequena and not foto:
        pil_img.save(buf, format="PNG")  # traço fino: sem perda
    else:
        pil_img.save(buf, format="JPEG", quality=min(90, qualidade_jpeg + 10) if pequena else qualidade_jpeg, optimize=True)
    antes = len(doc.xref_stream_raw(xref) or b"") + (len(doc.xref_stream_raw(smask) or b"") if smask else 0)
    if len(buf.getvalue()) < antes:
        page.replace_image(xref, stream=buf.getvalue())
        if smask and doc.xref_get_key(xref, "SMask")[0] != "null":
            doc.xref_set_key(xref, "SMask", "null")  # a camada era toda opaca: não faz falta


def _transparente(doc, smask: int) -> bool:
    """A camada de transparência tem algum ponto transparente? Relatório que embute foto costuma mandar uma camada
    toda opaca, que só pesa."""
    mascara = Image.open(io.BytesIO(doc.extract_image(smask)["image"])).convert("L")
    return mascara.getextrema()[0] < 255


def comprimir_ate(pdf: bytes, limite: int | None) -> bytes:
    """Comprime no nível mais leve que deixe o PDF com até `limite` bytes; sem limite, só o primeiro nível.
    Devolve o menor resultado: quem chama confere se coube."""
    menor = pdf
    for dpi, qualidade, dpi_pequenas in NIVEIS_COMPRESSAO:
        menor = min(menor, comprimir_pdf(pdf, dpi, qualidade, dpi_pequenas), key=len)
        if limite is None or len(menor) <= limite:
            break
    return menor


# ----------------------------------------------------------------- montagem
def montar(
    capa: Capa,
    secoes: list[Secao],
    checklist: list[str],
    logo: Path | None = None,
    pagina_separadora: bool = True,
    numerar_paginas: bool = True,
    indice_simples: bool = True,
    limite_bytes: int | None = None,
) -> Resultado:
    """Monta o databook. Levanta SemDocumentos se nenhum documento puder entrar e DatabookGrande se, mesmo com a
    compressão mais forte, o PDF passar de `limite_bytes` (a mensagem cita os documentos mais pesados)."""
    # 1) abre os documentos de cada seção; arquivo com problema fica de fora e vira alerta
    abertas: list[tuple[str, list[dict]]] = []
    problemas: list[str] = []
    vazias: list[str] = []
    for s in secoes:
        docs = []
        for d in s.documentos:
            try:
                reader = abrir_documento(d.caminho)
                docs.append({"titulo": d.titulo, "nome": d.nome, "reader": reader, "paginas": len(reader.pages),
                             "bytes": d.caminho.stat().st_size if d.caminho else 0})  # fmt: skip
            except Exception as e:  # arquivo corrompido, com senha etc.
                problemas.append(f"{s.titulo}/{d.nome}: {e}")
        if docs:
            abertas.append((s.titulo, docs))
        elif s.documentos:
            vazias.append(s.titulo)
    if not abertas:
        raise SemDocumentos("Nenhum documento (PDF/JPG/PNG) do lote pôde entrar no databook.")

    # 2) quantas páginas o índice ocupa (uma entrada por seção, no índice simples)
    n_entradas = len(abertas) if indice_simples else sum(1 + len(docs) for _, docs in abertas)
    _, n_idx, _ = gerar_indice([(0, "x", 0)] * n_entradas)

    # 3) página de cada seção e de cada documento
    pagina = 2 + n_idx
    entradas: list[tuple[int, str, int]] = []
    pag_secao: list[int] = []
    for i, (titulo, docs) in enumerate(abertas, 1):
        pag_secao.append(pagina)
        entradas.append((0, f"{i}. {titulo}", pagina))
        if pagina_separadora:
            pagina += 1
        for j, d in enumerate(docs, 1):
            d["pag_ini"] = pagina
            if not indice_simples:
                entradas.append((1, f"{i}.{j}  {d['titulo']}", pagina))
            pagina += d["paginas"]
    total = pagina - 1

    # 4) montagem
    w = PdfWriter()
    for pg in PdfReader(io.BytesIO(gerar_capa(capa, logo))).pages:
        w.add_page(pg)
    idx_bytes, _, links = gerar_indice(entradas)
    for pg in PdfReader(io.BytesIO(idx_bytes)).pages:
        w.add_page(pg)
    for i, (titulo, docs) in enumerate(abertas, 1):
        if pagina_separadora:
            w.add_page(PdfReader(io.BytesIO(gerar_separador(i, titulo, len(docs)))).pages[0])
        for d in docs:
            for pg in d["reader"].pages:
                if pg.get("/Rotate"):
                    pg.transfer_rotation_to_content()
                w.add_page(pg)

    if numerar_paginas:
        tamanhos = [(float(p.mediabox.width), float(p.mediabox.height)) for p in w.pages]
        carimbos = gerar_carimbos(tamanhos, capa, 1, total)
        for pg, ov in zip(w.pages, carimbos.pages, strict=True):
            pg.merge_page(ov)

    for p_idx, rect, destino in links:  # links clicáveis no índice
        w.add_annotation(page_number=1 + p_idx, annotation=Link(rect=rect, target_page_index=destino - 1))

    w.add_outline_item(title="Capa", page_number=0)  # marcadores
    w.add_outline_item(title="Índice", page_number=1)
    for i, (titulo, docs) in enumerate(abertas, 1):
        pai = w.add_outline_item(title=f"{i}. {titulo}", page_number=pag_secao[i - 1] - 1)
        for j, d in enumerate(docs, 1):
            w.add_outline_item(title=f"{i}.{j} {d['titulo']}", page_number=d["pag_ini"] - 1, parent=pai)

    w.add_metadata({
        "/Title": f"Databook - {capa.projeto}",
        "/Author": capa.empresa,
        "/Subject": f"{capa.numero_documento} Rev. {capa.revisao} - {capa.produto}",
    })  # fmt: skip
    w.page_mode = "/UseOutlines"
    buf = io.BytesIO()
    w.write(buf)
    bruto = buf.getvalue()
    final = comprimir_ate(bruto, limite_bytes)
    if limite_bytes is not None and len(final) > limite_bytes:
        pesados = sorted((d for _, docs in abertas for d in docs), key=lambda d: d["bytes"], reverse=True)[:3]
        lista = "; ".join(f"{d['nome']} ({_mb(d['bytes'])})" for d in pesados)
        raise DatabookGrande(
            f"o databook ficou com {_mb(len(final))}, acima do limite de {_mb(limite_bytes)}, mesmo com a compressão mais "
            f"forte. Os documentos mais pesados são: {lista}. Reduza esses arquivos (por exemplo, digitalize de novo com "
            "resolução menor) e gere outra vez."
        )

    # 5) relatório de conferência (como o do antigo; [FALTA] olha a seção e [LUGAR] aponta o anexo fora do lugar)
    alertas = []
    for f_ in conferir_checklist(checklist, abertas):
        alertas.append(f"[FALTA] Nenhum documento na seção de '{f_}' (checklist)")
        alertas += [f"[LUGAR] {c}: o nome cita '{f_}', confira se foi anexado no lugar certo"
                    for c in citados_fora_do_lugar(f_, abertas)]  # fmt: skip
    alertas += [f"[VAZIA] Seção sem documentos: {v}" for v in vazias]
    for titulo, docs in abertas:  # entram todos (17/12/2026); se um é a versão corrigida do outro, o antigo deve sair
        por_nome: dict[str, list[str]] = {}
        for d in docs:
            por_nome.setdefault(d["nome"].lower(), []).append(d["nome"])
        alertas += [f"[NOME ] {titulo}: {len(nomes)} documentos com o nome '{nomes[0]}' entraram; se um substitui o outro, "
                    "remova o antigo na etapa e gere de novo" for nomes in por_nome.values() if len(nomes) > 1]  # fmt: skip
    alertas += [f"[ERRO ] Arquivo ignorado: {p_}" for p_ in problemas]
    linhas = [f"RELATÓRIO DE CONFERÊNCIA - {capa.numero_documento} Rev. {capa.revisao}",
              f"Gerado em {capa.data}", f"Total de páginas: {total}", ""]  # fmt: skip
    for i, (titulo, docs) in enumerate(abertas, 1):
        linhas.append(f"{i}. {titulo}  (pág. {pag_secao[i - 1]})")
        for j, d in enumerate(docs, 1):
            linhas.append(f"   {i}.{j} {d['nome']}  -> pág. {d['pag_ini']}, {d['paginas']} pág.")
    linhas += ["", "ALERTAS"]
    linhas += [f"   {a}" for a in alertas] or ["   Nenhum."]
    return Resultado(pdf=final, paginas=total, relatorio="\n".join(linhas), alertas=alertas,
                     tamanho_antes=len(bruto), tamanho_depois=len(final))  # fmt: skip
