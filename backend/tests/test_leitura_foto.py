"""Leitura da foto do RIP-35: preparo da imagem, chamada à API (com um cliente falso) e conferência do que volta.

Nenhum teste fala com a API de verdade.
"""
import io
from types import SimpleNamespace

import anthropic
import httpx2
import pymupdf
import pytest
from PIL import Image

from app import leitura_foto
from app.config import config
from app.leitura_foto import CelulaLida, ErroLeitura, FolhaLida, LinhaLida

# Credenciais fictícias: nenhum teste fala com a AWS nem com a Anthropic.
CHAVE_AWS, SEGREDO_AWS = "chave-aws-de-teste", "segredo-de-teste"  # fictícias (sem o formato real, para o scanner não acusar)


@pytest.fixture(autouse=True)
def cfg_leitura(monkeypatch):
    """Cada teste começa com a API direta da Anthropic e nenhuma credencial (o .env local não interfere)."""
    cfg = config()
    for campo, valor in [("leitura_foto_provedor", "anthropic"), ("leitura_foto_modelo", ""), ("anthropic_api_key", ""),
                         ("aws_region", ""), ("aws_access_key_id", ""), ("aws_secret_access_key", ""),
                         ("aws_bearer_token_bedrock", "")]:  # fmt: skip
        monkeypatch.setattr(cfg, campo, valor)
    for variavel in ("AWS_REGION", "AWS_DEFAULT_REGION", "AWS_BEARER_TOKEN_BEDROCK", "ANTHROPIC_AWS_API_KEY",
                     "ANTHROPIC_BEDROCK_MANTLE_BASE_URL"):  # fmt: skip
        monkeypatch.delenv(variavel, raising=False)
    return cfg


def _usar_bedrock(cfg, regiao: str = "sa-east-1", **credenciais: str) -> None:
    cfg.leitura_foto_provedor = "bedrock"
    cfg.aws_region = regiao
    for campo, valor in (credenciais or {"aws_access_key_id": CHAVE_AWS, "aws_secret_access_key": SEGREDO_AWS}).items():
        setattr(cfg, campo, valor)


def _c(valor: str, duvida: bool = False) -> CelulaLida:
    return CelulaLida(valor=valor, duvida=duvida)


def _linha(peca, *valores) -> LinhaLida:
    return LinhaLida(num_peca=peca if isinstance(peca, CelulaLida) else _c(peca),
                     leituras=[v if isinstance(v, CelulaLida) else _c(v) for v in valores])  # fmt: skip


def _folha(*linhas: LinhaLida, tabela: bool = True, observacao: str = "") -> FolhaLida:
    return FolhaLida(e_tabela_de_dureza=tabela, linhas=list(linhas), observacao=observacao)


# ---------------------------------------------------------------- conferência


def test_normalizar_deixa_em_branco_e_marca_o_que_nao_leu():
    linhas = leitura_foto.normalizar(_folha(
        _linha("17", "44", "44", "45", "45", "45"),
        _linha("10", "44", _c("4?", True), "44.5", "4", "450"),  # dúvida, ponto decimal, números absurdos
        _linha(_c("2", True), "43", "44"),  # só 2 leituras: as outras 3 voltam marcadas
        _linha("", "", "", "", "", ""),  # linha vazia: some
        _linha("40 ", "abc", "44", "44", "44", "44", "99"),  # texto no lugar do número; mais de 5 leituras
        _linha("33", _c("", True), _c("", True), _c("", True), _c("", True), _c("", True)),  # tudo ilegível: fica
    ))  # fmt: skip
    assert linhas[0] == {"peca": "17", "peca_nao_lida": False, "valores": ["44", "44", "45", "45", "45"],
                         "nao_lidos": [False] * 5}  # fmt: skip
    assert linhas[1]["valores"] == ["44", "", "44,5", "", ""]
    assert linhas[1]["nao_lidos"] == [False, True, False, True, True]
    assert linhas[2]["peca"] == "" and linhas[2]["peca_nao_lida"] is True
    assert linhas[2]["valores"] == ["43", "44", "", "", ""] and linhas[2]["nao_lidos"] == [False, False, True, True, True]
    assert linhas[3]["peca"] == "40" and linhas[3]["valores"] == ["", "44", "44", "44", "44"]
    assert linhas[4]["peca"] == "33" and linhas[4]["nao_lidos"] == [True] * 5
    assert len(linhas) == 5


# ---------------------------------------------------------------- imagem


def _imagem(tamanho: tuple[int, int], formato: str = "PNG", **salvar) -> bytes:
    saida = io.BytesIO()
    Image.new("RGB", tamanho, (240, 240, 240)).save(saida, format=formato, **salvar)
    return saida.getvalue()


def _tamanho(jpeg: bytes) -> tuple[int, int]:
    assert jpeg[:2] == b"\xff\xd8"
    with Image.open(io.BytesIO(jpeg)) as imagem:
        return imagem.size


def test_foto_grande_e_reduzida_e_foto_deitada_fica_em_pe():
    [grande] = leitura_foto.preparar_imagens(_imagem((4000, 3000)), ".png")
    assert _tamanho(grande) == (2576, 1932)

    exif = Image.Exif()
    exif[0x0112] = 6  # orientação: celular de lado
    [deitada] = leitura_foto.preparar_imagens(_imagem((300, 100), "JPEG", exif=exif), ".jpg")
    assert _tamanho(deitada) == (100, 300)


def test_pdf_vira_ate_3_paginas_e_arquivo_estragado_e_recusado():
    with pymupdf.open() as documento:
        for _ in range(4):
            documento.new_page()
        pdf = documento.tobytes()
    paginas = leitura_foto.preparar_imagens(pdf, ".pdf")
    assert len(paginas) == 3 and all(_tamanho(p)[1] <= 2576 for p in paginas)

    with pytest.raises(ErroLeitura) as erro:
        leitura_foto.preparar_imagens(b"\xff\xd8\xff\xe0 nao e uma foto", ".jpg")
    assert erro.value.status == 422


# ---------------------------------------------------------------- chamada à API (cliente falso)


class _ClienteFalso:
    def __init__(self, resposta=None, erro: Exception | None = None):
        self.resposta, self.erro, self.criado_com, self.pedido, self.rota = resposta, erro, None, None, None
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=lambda **p: self._parse("beta", **p)))
        self.messages = SimpleNamespace(parse=lambda **p: self._parse("messages", **p))

    def __call__(self, **opcoes):  # faz o papel de anthropic.Anthropic(...) / anthropic.AnthropicBedrockMantle(...)
        self.criado_com = opcoes
        return self

    def _parse(self, rota: str, **pedido):
        self.rota, self.pedido = rota, pedido
        if self.erro:
            raise self.erro
        return self.resposta


def _resposta(folha: FolhaLida | None, parada: str = "end_turn"):
    return SimpleNamespace(stop_reason=parada, parsed_output=folha, model="claude-opus-5-5", _request_id="req_teste")


def test_chamada_manda_as_imagens_com_o_modelo_e_o_esquema(monkeypatch):
    folha = _folha(_linha("17", "44", "44", "45", "45", "45"))
    falso = _ClienteFalso(_resposta(folha))
    monkeypatch.setattr(leitura_foto.anthropic, "Anthropic", falso)

    assert leitura_foto.chamar_ia([b"\xff\xd8um", b"\xff\xd8dois"]) is folha
    pedido = falso.pedido
    assert falso.rota == "beta"
    assert pedido["model"] == "claude-opus-5-5" and pedido["output_format"] is FolhaLida
    assert pedido["fallbacks"] == "default" and pedido["betas"] == ["server-side-fallback-2026-07-01"]
    assert pedido["output_config"] == {"effort": "high"} and "NÃO adivinhe" in pedido["system"]
    conteudo = pedido["messages"][0]["content"]
    assert [b["type"] for b in conteudo] == ["image", "image", "text"]
    assert conteudo[0]["source"]["media_type"] == "image/jpeg"
    assert falso.criado_com["max_retries"] == 0 and falso.criado_com["timeout"] < 120  # o nginx corta em 120 s


@pytest.mark.parametrize(
    ("resposta", "erro", "status"),
    [
        (_resposta(None, "refusal"), None, 422),
        (_resposta(None, "max_tokens"), None, 502),
        (None, anthropic.APITimeoutError(request=httpx2.Request("POST", "https://api.exemplo")), 504),
        (None, anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.exemplo")), 502),
    ],
)
def test_falhas_da_api_viram_mensagem_simples(monkeypatch, resposta, erro, status):
    monkeypatch.setattr(leitura_foto.anthropic, "Anthropic", _ClienteFalso(resposta, erro))
    with pytest.raises(ErroLeitura) as falha:
        leitura_foto.chamar_ia([b"\xff\xd8"])
    assert falha.value.status == status and "à mão" in str(falha.value)


def _erro_status(classe, status: int):
    resposta = httpx2.Response(status, request=httpx2.Request("POST", "https://api.exemplo"))
    return classe("recusado", response=resposta, body=None)


def test_credencial_ou_permissao_recusada_pede_para_avisar_a_ti(monkeypatch):
    for erro in (_erro_status(anthropic.AuthenticationError, 401), _erro_status(anthropic.PermissionDeniedError, 403)):
        monkeypatch.setattr(leitura_foto.anthropic, "Anthropic", _ClienteFalso(erro=erro))
        with pytest.raises(ErroLeitura) as falha:
            leitura_foto.chamar_ia([b"\xff\xd8"])
        assert falha.value.status == 503 and "Avise a TI" in str(falha.value)


# ---------------------------------------------------------------- provedor (API direta ou Amazon Bedrock)


def test_leitura_so_liga_com_as_credenciais_do_provedor_escolhido(cfg_leitura):
    cfg = cfg_leitura
    assert not leitura_foto.disponivel()
    cfg.anthropic_api_key = "chave-exemplo"
    assert leitura_foto.disponivel() and leitura_foto.modelo() == "claude-opus-5-5"

    _usar_bedrock(cfg, aws_access_key_id=CHAVE_AWS)  # chave sem o segredo: não liga
    assert leitura_foto.provedor() == "bedrock" and not leitura_foto.disponivel()
    cfg.aws_secret_access_key = SEGREDO_AWS
    assert leitura_foto.disponivel() and leitura_foto.modelo() == "anthropic.claude-opus-5-5"
    cfg.aws_region = ""  # sem região: não liga
    assert not leitura_foto.disponivel()

    _usar_bedrock(cfg, aws_access_key_id="", aws_secret_access_key="", aws_bearer_token_bedrock="token-exemplo")
    assert leitura_foto.disponivel()

    cfg.leitura_foto_modelo = "anthropic.claude-sonnet-5-5"  # troca pelo .env
    assert leitura_foto.modelo() == "anthropic.claude-sonnet-5-5"

    cfg.leitura_foto_provedor = "outro"  # valor errado no .env: desliga, sem derrubar a API
    assert leitura_foto.provedor() == "" and not leitura_foto.disponivel()
    with pytest.raises(ErroLeitura) as falha:
        leitura_foto.chamar_ia([b"\xff\xd8"])
    assert falha.value.status == 503


def test_bedrock_usa_o_cliente_da_aws_sem_a_troca_de_modelo_no_servidor(monkeypatch, cfg_leitura):
    _usar_bedrock(cfg_leitura)
    folha = _folha(_linha("17", "44", "44", "45", "45", "45"))
    falso = _ClienteFalso(_resposta(folha))
    monkeypatch.setattr(leitura_foto.anthropic, "AnthropicBedrockMantle", falso)
    monkeypatch.setattr(leitura_foto.anthropic, "Anthropic", None)  # não pode cair na API direta

    assert leitura_foto.chamar_ia([b"\xff\xd8um"]) is folha
    assert falso.rota == "messages"
    pedido = falso.pedido
    assert pedido["model"] == "anthropic.claude-opus-5-5" and pedido["output_format"] is FolhaLida
    assert "fallbacks" not in pedido and "betas" not in pedido  # o Bedrock não tem a troca de modelo no servidor
    assert pedido["output_config"] == {"effort": "high"} and "NÃO adivinhe" in pedido["system"]
    assert [b["type"] for b in pedido["messages"][0]["content"]] == ["image", "text"]
    criado = falso.criado_com
    assert criado["aws_region"] == "sa-east-1" and criado["aws_access_key"] == CHAVE_AWS
    assert criado["aws_secret_key"] == SEGREDO_AWS and "api_key" not in criado
    assert criado["max_retries"] == 0 and criado["timeout"] < 120

    _usar_bedrock(cfg_leitura, aws_access_key_id="", aws_secret_access_key="", aws_bearer_token_bedrock="token-exemplo")
    leitura_foto.chamar_ia([b"\xff\xd8um"])
    assert falso.criado_com["api_key"] == "token-exemplo" and "aws_access_key" not in falso.criado_com


def test_cliente_de_verdade_do_bedrock_aceita_a_configuracao(cfg_leitura):
    """Confere os nomes dos argumentos contra o SDK instalado (só monta o cliente, não faz chamada)."""
    _usar_bedrock(cfg_leitura)
    cliente = leitura_foto._cliente("bedrock")
    assert isinstance(cliente, anthropic.AnthropicBedrockMantle)
    assert "bedrock-mantle.sa-east-1.api.aws" in str(cliente.base_url)
    assert cliente.max_retries == 0

    cfg_leitura.aws_region = ""  # sem região o SDK recusa: vira aviso de configuração, não erro 500
    with pytest.raises(ErroLeitura) as falha:
        leitura_foto._cliente("bedrock")
    assert falha.value.status == 503
