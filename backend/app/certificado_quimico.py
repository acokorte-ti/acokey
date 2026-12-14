"""Certificado de composição química da corrida: leitura pela IA e conferência Mín <= Resultado <= Máx.

O certificado da fundição (em geral um PDF digitalizado) tem uma tabela por elemento (%C, %Si, %Mn...) com o Mín e o
Máx e, embaixo, o RESULTADO da análise da corrida. Pedido da Qualidade (09/12/2026): a corrida só recebe os documentos
se cada resultado estiver dentro da faixa do próprio certificado.

A IA (o mesmo caminho da leitura do RIP-35, app/leitura_foto) só preenche a tabela na tela: o que ela não leu com
certeza volta em branco e marcado. Quem anexa confere com o papel, e o servidor valida o que foi confirmado. Os limites
vêm sempre do certificado: o sistema não inventa faixa.

A mesma leitura preenche o formulário da etapa Receb. MP do lote (pedido de 14/12/2026): além da tabela, o nº do
certificado, a norma e o fornecedor; só os elementos que o formulário tem (parâmetro elementos_quimicos).
"""
import re
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, Field

from app import leitura_foto

CAMPOS = ("minimo", "maximo", "resultado")
MAX_ELEMENTOS = 30
_RE_ELEMENTO = re.compile(r"[A-Z][a-z]?")
_RE_NUMERO = re.compile(r"\d{1,3}(,\d{1,4})?")
_VAZIOS = {"", "-", "–", "—"}
_NOME_CAMPO = {"minimo": "Mín.", "maximo": "Máx.", "resultado": "Resultado"}

INSTRUCOES = """Você transcreve certificados de composição química de fundições (aço fundido). A transcrição vai para \
o registro oficial de qualidade de uma metalúrgica, então um número errado é muito pior que um número em branco.

O certificado tem uma tabela de elementos químicos. Cada coluna é um elemento (cabeçalhos como "%C", "%Si", "%Mn", \
"%P", "%S", "%Cr", "%Ni", "%Mo", "%Cu", "%V"...). Em cada coluna há o limite mínimo ("Mín") e o máximo ("Máx") e, \
numa linha abaixo (normalmente "RESULTADO" ou "RESULT"), o valor medido na corrida. A tabela pode ocupar mais de uma \
faixa de colunas.

Regras:
- Devolva um item por coluna de elemento, na ordem do papel: o símbolo químico sem o "%" (ex.: "C", "Si", "Mn"), \
o mínimo, o máximo e o resultado.
- Copie cada número como está impresso, com vírgula se tiver casa decimal e sem o "%". Não arredonde nem corrija.
- Traço ("-") ou campo vazio: valor vazio e duvida = false.
- Se um número estiver ilegível, cortado ou borrado, NÃO adivinhe: valor vazio e duvida = true.
- Em corrida, copie o número do lote/corrida impresso no cabeçalho (vazio se não houver).
- Em numero, copie o número do certificado; em norma, a norma e o material/grau do aço como estão impressos \
(ex.: "ASTM A958 - 4330"); em fornecedor, o nome da empresa que emitiu o certificado (fundição ou usina), como \
aparece no cabeçalho ou no logotipo. Vazio no que não houver.
- Se o documento não for um certificado de composição química, devolva e_certificado_quimico = false e nenhum \
elemento.
- Em observacao, escreva em português, numa frase curta, qualquer problema que a pessoa deva conferir (página \
cortada, valor ilegível, tabela incompleta). Deixe vazio se não houver."""

PEDIDO = "Transcreva a tabela de composição química deste certificado seguindo as regras."


class ValorLido(BaseModel):
    valor: str = Field(description="Como está impresso, ex.: '0,28' ou '0,350'. Vazio se for traço ou se não leu com certeza.")
    duvida: bool = Field(description="true quando há um número mas não dá para ler com certeza.")


class ElementoLido(BaseModel):
    elemento: str = Field(description="Símbolo químico sem o %, ex.: 'C', 'Si', 'Mn'.")
    minimo: ValorLido
    maximo: ValorLido
    resultado: ValorLido


class CertificadoLido(BaseModel):
    e_certificado_quimico: bool
    corrida: str = Field(description="Número do lote/corrida impresso no certificado, como está escrito.")
    numero: str = Field(description="Número do certificado, como está escrito.")
    norma: str = Field(description="Norma e material/grau do aço, como estão impressos.")
    fornecedor: str = Field(description="Empresa que emitiu o certificado (fundição ou usina).")
    elementos: list[ElementoLido]
    observacao: str


class ElementoEntrada(BaseModel):
    """Uma linha da tabela conferida na tela (texto como foi digitado: '0,28')."""

    elemento: str = Field("", max_length=10)
    minimo: str = Field("", max_length=12)
    maximo: str = Field("", max_length=12)
    resultado: str = Field("", max_length=12)


def nome_elemento(texto: str) -> str:
    """' %si ' -> 'Si'; '' se não tiver cara de símbolo químico."""
    limpo = re.sub(r"[\s%]", "", texto or "")
    limpo = limpo[:1].upper() + limpo[1:].lower()
    return limpo if _RE_ELEMENTO.fullmatch(limpo) else ""


def texto_numero(texto: str) -> str | None:
    """'0.350%' -> '0,350'; '' para traço ou vazio; None se não for um percentual válido (0 a 100)."""
    limpo = (texto or "").strip().replace(" ", "").rstrip("%").replace(".", ",")
    if limpo in _VAZIOS:
        return ""
    if not _RE_NUMERO.fullmatch(limpo) or Decimal(limpo.replace(",", ".")) > 100:
        return None
    return limpo


def _decimal(texto: str) -> Decimal | None:
    try:
        return Decimal(texto.replace(",", ".")) if texto else None
    except InvalidOperation:
        return None


# ---------------------------------------------------------------- leitura pela IA


def ler(conteudo: bytes, extensao: str) -> CertificadoLido:
    """Manda as páginas do certificado para a IA. Levanta leitura_foto.ErroLeitura (texto para a tela)."""
    imagens = leitura_foto.preparar_imagens(conteudo, extensao)
    return leitura_foto.chamar_ia(imagens, CertificadoLido, INSTRUCOES, PEDIDO)


def normalizar(lido: CertificadoLido) -> list[dict]:
    """Linhas para a tela: {elemento, minimo, maximo, resultado, nao_lidos: [campos para a pessoa digitar]}.

    Coluna só com traços (elemento sem faixa e sem resultado) é descartada.
    """
    linhas = []
    for item in lido.elementos[:MAX_ELEMENTOS]:
        nome = nome_elemento(item.elemento)
        if not nome:
            continue
        valores, nao_lidos = {}, []
        for campo in CAMPOS:
            celula: ValorLido = getattr(item, campo)
            texto = "" if celula.duvida else texto_numero(celula.valor)
            valores[campo] = texto or ""
            if celula.duvida or texto is None:
                nao_lidos.append(campo)
        if not any(valores.values()) and not nao_lidos:
            continue
        linhas.append({"elemento": nome, **valores, "nao_lidos": nao_lidos})
    return linhas


def cabecalho(lido: CertificadoLido) -> dict[str, str]:
    """Campos do cabeçalho para o formulário de Receb. MP (texto limpo); vazios se o arquivo não for um certificado."""
    def limpo(texto: str, tamanho: int) -> str:
        return re.sub(r"\s+", " ", texto or "").strip()[:tamanho] if lido.e_certificado_quimico else ""

    return {"corrida": limpo(lido.corrida, 60), "certificado": limpo(lido.numero, 60), "norma": limpo(lido.norma, 120),
            "fornecedor": limpo(lido.fornecedor, 120)}  # fmt: skip


def para_formulario(linhas: list[dict], elementos_formulario: list[str]) -> tuple[list[dict], list[str]]:
    """Separa o que foi lido entre os elementos do formulário (com a grafia dele, na ordem dele) e os que ele não tem."""
    por_nome = {linha["elemento"].lower(): linha for linha in linhas}
    dentro = [{**por_nome[el.lower()], "elemento": el} for el in elementos_formulario if el.lower() in por_nome]
    conhecidos = {el.lower() for el in elementos_formulario}
    fora = [linha["elemento"] for linha in linhas if linha["elemento"].lower() not in conhecidos and linha["resultado"]]
    return dentro, fora


# ---------------------------------------------------------------- conferência do que a pessoa confirmou


def conferir(entradas: list[ElementoEntrada]) -> tuple[list[dict], list[str]]:
    """Valida a tabela confirmada. Devolve (linhas com o status de cada elemento, problemas que impedem anexar).

    Status: ok, abaixo, acima, sem_resultado, faixa_invalida, sem_faixa (resultado sem Mín nem Máx: guardado, não
    confere) ou invalido (número que não é um percentual).
    """
    linhas: list[dict] = []
    problemas: list[str] = []
    vistos: set[str] = set()
    if len(entradas) > MAX_ELEMENTOS:
        return [], [f"A tabela tem mais de {MAX_ELEMENTOS} elementos."]
    for entrada in entradas:
        textos = {campo: texto_numero(getattr(entrada, campo)) for campo in CAMPOS}
        preenchida = any(getattr(entrada, campo).strip() not in _VAZIOS for campo in CAMPOS)
        nome = nome_elemento(entrada.elemento)
        if not nome:
            if preenchida or entrada.elemento.strip():
                problemas.append(f"'{entrada.elemento.strip() or '(sem nome)'}' não é um elemento químico (use C, Si, Mn...)")
            continue
        if nome in vistos:
            problemas.append(f"%{nome} aparece duas vezes na tabela")
            continue
        vistos.add(nome)
        invalidos = [campo for campo, texto in textos.items() if texto is None]
        minimo, maximo, resultado = (_decimal(textos[c] or "") for c in CAMPOS)
        if invalidos:
            status = "invalido"
            problemas.append(f"%{nome}: número inválido em {', '.join(_NOME_CAMPO[c] for c in invalidos)}")
        elif minimo is None and maximo is None:
            if resultado is None:
                continue  # coluna só com traços
            status = "sem_faixa"
        elif resultado is None:
            status = "sem_resultado"
            problemas.append(f"%{nome}: falta o resultado")
        elif minimo is not None and maximo is not None and minimo > maximo:
            status = "faixa_invalida"
            problemas.append(f"%{nome}: o mínimo ({textos['minimo']}) é maior que o máximo ({textos['maximo']})")
        elif minimo is not None and resultado < minimo:
            status = "abaixo"
            problemas.append(f"%{nome}: resultado {textos['resultado']} abaixo do mínimo {textos['minimo']}")
        elif maximo is not None and resultado > maximo:
            status = "acima"
            problemas.append(f"%{nome}: resultado {textos['resultado']} acima do máximo {textos['maximo']}")
        else:
            status = "ok"
        linhas.append({"elemento": nome, **{c: textos[c] or "" for c in CAMPOS}, "status": status})
    if not problemas and not any(linha["status"] == "ok" for linha in linhas):
        problemas.append("preencha a tabela do certificado: nenhum elemento tem faixa e resultado")
    return linhas, problemas



def mesma_corrida(lida: str, lancada: str) -> bool | None:
    """Compara só letras e números ('Z901/26' = 'z-901-26'). None se o certificado não trouxer a corrida."""
    a, b = (re.sub(r"[^0-9A-Z]", "", (t or "").upper()) for t in (lida, lancada))
    return None if not a else a == b
