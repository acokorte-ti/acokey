"""Parâmetros configuráveis pela tela (tabela `parametros`).

Tudo o que identifica o cliente final, endereços e padrões da fábrica fica aqui, e não no código: o
repositório é público. A carga do sistema antigo preenche os valores a partir de um arquivo local
(`parametros_acokey.json`, fora do Git).
"""
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Parametro

# chave -> (valor padrão, descrição para a tela). Chave fora desta lista também funciona com ler(..., padrao).
PADROES: dict[str, tuple[str, str]] = {
    "empresa_razao_social": ("AçoKorte Indústria Metalúrgica e Comércio", "Razão social nos documentos (sem 'Ltda.', sem CNPJ)"),
    "empresa_endereco": ("", "Endereço da fábrica nos documentos"),
    "cliente_nome": ("", "Nome do cliente final. Em documentos INTERNOS e nas etiquetas de lote (envio para líquido penetrante e "
                     "menu Gerar etiqueta), quando a OP não tem o cliente"),
    "cliente_nome_curto": ("", "Nome curto do cliente final (ex.: no topo das telas e na OF)"),
    "especificacao_codigo": ("", "Código e revisão da especificação técnica do cliente, como deve sair nos documentos"),
    "laser_formato": ("{ano}T{tri}-C{corrida}-L{lote}-{seq:03d}", "Formato do código gravado a laser em cada peça"),
    "forno_tempera_padrao": ("", "Forno de têmpera pré-selecionado no relatório de tratamento térmico"),
    "forno_revenimento_padrao": ("", "Forno de revenimento pré-selecionado no relatório de tratamento térmico"),
    "elementos_quimicos": ("C,Mn,Si,P,S,Cr,Ni,Mo,Cu,V,Al", "Elementos da composição química, na ordem do formulário"),
    "qualidade_responsavel": ("", "Nome que sai em 'Qualidade - <nome>' na assinatura do PDF de registro de etapa"),
    # Relatórios gerados pelo sistema (Dureza, Tratamento térmico, Visual). {tipo} vira PIN, BOX ou ARK.
    "relatorio_nome_peca_padrao": ("", "Nome da peça nos relatórios quando a OP não tem descrição"),
    "relatorio_desenho_padrao": ("", "Desenho/revisão nos relatórios quando não há desenho cadastrado para o item"),
    "relatorio_tt_item": ("Chaveta {tipo}", "Campo 'Item' do relatório de tratamento térmico"),
    "visual_designacao_pin_box": ("PIN/BOX", "Designação do produto PIN/BOX no relatório de inspeção visual"),
    "visual_designacao_laser_pin_box": ("PIN/BOX", "Designação gravada a laser no PIN/BOX (relatório visual)"),
    "databook_tamanho_max_mb": ("10", "Tamanho máximo do databook gerado, em MB: o sistema comprime as imagens até caber e, "
                                "se não couber, não gera e aponta os documentos mais pesados"),
    # Etiqueta da impressora Zebra (menu Gerar etiqueta). Na tela a pessoa pode escolher outro tamanho.
    "etiqueta_largura_mm": ("100", "Largura da etiqueta da Zebra, em milímetros, de 5 a 1000 (menu Gerar etiqueta)"),
    "etiqueta_altura_mm": ("50", "Altura da etiqueta da Zebra, em milímetros, de 5 a 1000 (menu Gerar etiqueta)"),
    # Modelos .docx de requisição de ensaio do laboratório (envios a prestador), um para tração e outro para Charpy
    "modelo_ensaio_prestador": ("", "Trecho do nome do laboratório que usa os modelos .docx (vazio = botões escondidos)"),
    "modelo_ensaio_arquivo_tracao": ("modelo_tracao.docx", "Arquivo .docx do modelo de tração, na pasta recursos/modelos/"),
    "modelo_ensaio_arquivo_charpy": ("modelo_charpy.docx", "Arquivo .docx do modelo de Charpy, na pasta recursos/modelos/"),
    "modelo_ensaio_quantidade_tracao": ("", "Texto embaixo das OPs no modelo de tração; {cps} vira o total de CPs (vazio = não sai)"),
    "modelo_ensaio_quantidade_charpy": ("({cps} CPs – série de 3)", "Texto embaixo das OPs no modelo de Charpy; {cps} vira o total de CPs"),
    "modelo_ensaio_texto_tracao": ("Ensaio de tração", "Texto do ensaio de tração no modelo do laboratório"),
    "modelo_ensaio_texto_charpy": ("Ensaio de impacto Charpy", "Texto do ensaio Charpy no modelo do laboratório"),
    "modelo_ensaio_norma_tracao": ("ASTM A370", "Norma de execução do ensaio de tração"),
    "modelo_ensaio_norma_charpy": ("ASTM E23", "Norma de execução do ensaio Charpy"),
}  # fmt: skip


def ler(db: Session, chave: str, padrao: str | None = None) -> str:
    """Valor gravado; se não houver, o padrão de PADROES (ou o informado)."""
    linha = db.get(Parametro, chave)
    if linha is not None and linha.valor != "":
        return linha.valor
    if padrao is not None:
        return padrao
    return PADROES.get(chave, ("", ""))[0]


def todos(db: Session) -> dict[str, str]:
    gravados = {p.chave: p.valor for p in db.scalars(select(Parametro))}
    return {chave: gravados.get(chave) or padrao for chave, (padrao, _) in PADROES.items()} | {
        k: v for k, v in gravados.items() if k not in PADROES
    }


def gravar(db: Session, chave: str, valor: str, login: str) -> tuple[str, str]:
    """Grava e devolve (antes, depois). Quem chama audita e faz o commit."""
    linha = db.get(Parametro, chave)
    antes = linha.valor if linha else ""
    if linha is None:
        linha = Parametro(chave=chave)
        db.add(linha)
    linha.valor = valor
    linha.alterado_em = datetime.now(UTC)
    linha.alterado_por = login
    return antes, valor
