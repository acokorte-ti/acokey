"""Conferência do certificado de composição química (Mín <= Resultado <= Máx) e o que volta da leitura pela IA."""
from app import certificado_quimico as cq
from app.certificado_quimico import ElementoEntrada as E


def test_nomes_e_numeros_aceitos():
    assert [cq.nome_elemento(t) for t in ("%C", " si ", "MN", "Fe2", "", "Carbono")] == ["C", "Si", "Mn", "", "", ""]
    assert [cq.texto_numero(t) for t in ("0,28", "0.350%", " 1,75 ", "-", "", "—", "abc", "101", "0,12345")] == [
        "0,28", "0,350", "1,75", "", "", "", None, None, None]


def test_conferir_cada_resultado_contra_a_faixa_do_proprio_certificado():
    linhas, problemas = cq.conferir([
        E(elemento="C", minimo="0,10", maximo="0,20", resultado="0,20"),  # no limite: ok
        E(elemento="Si", minimo="0,30", maximo="0,60", resultado="0,29"),
        E(elemento="Mn", minimo="", maximo="0,90", resultado="0,91"),
        E(elemento="P", minimo="-", maximo="0,035", resultado=""),
        E(elemento="S", minimo="0,5", maximo="0,1", resultado="0,2"),
        E(elemento="Cr", minimo="0,7", maximo="0,9", resultado="x"),
        E(elemento="Ni", minimo="-", maximo="-", resultado="1,2"),  # sem faixa: guardado, não confere
        E(elemento="Cu", minimo="-", maximo="-", resultado="-"),  # só traços: fica de fora
        E(elemento="", minimo="", maximo="", resultado=""),  # linha vazia da tela
    ])  # fmt: skip
    assert [(x["elemento"], x["status"]) for x in linhas] == [
        ("C", "ok"), ("Si", "abaixo"), ("Mn", "acima"), ("P", "sem_resultado"), ("S", "faixa_invalida"), ("Cr", "invalido"),
        ("Ni", "sem_faixa")]  # fmt: skip
    assert problemas == [
        "%Si: resultado 0,29 abaixo do mínimo 0,30", "%Mn: resultado 0,91 acima do máximo 0,90", "%P: falta o resultado",
        "%S: o mínimo (0,5) é maior que o máximo (0,1)", "%Cr: número inválido em Resultado"]  # fmt: skip


def test_tabela_sem_nada_conferivel_ou_com_elemento_repetido_nao_passa():
    vazia = ["preencha a tabela do certificado: nenhum elemento tem faixa e resultado"]
    assert cq.conferir([])[1] == vazia and cq.conferir([E(elemento="Ni", resultado="1,2")])[1] == vazia
    _, problemas = cq.conferir([E(elemento="C", minimo="0,1", maximo="0,2", resultado="0,15")] * 2)
    assert problemas == ["%C aparece duas vezes na tabela"]
    _, problemas = cq.conferir([E(elemento="Xyz", minimo="0,1", maximo="0,2", resultado="0,15")])
    assert problemas == ["'Xyz' não é um elemento químico (use C, Si, Mn...)"]


def test_corrida_do_certificado_comparada_so_por_letras_e_numeros():
    assert cq.mesma_corrida("Z901/26", "z-901-26") is True
    assert cq.mesma_corrida("Z901/26", "Z902/26") is False
    assert cq.mesma_corrida("", "Z901/26") is None
