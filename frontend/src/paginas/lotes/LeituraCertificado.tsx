/**
 * "Preencher pelo certificado" no formulário da etapa Receb. MP (pedido de 14/12/2026): a mesma leitura pela IA do
 * certificado de composição química da matéria-prima. Marcar o documento já manda ler; a resposta preenche o
 * formulário para a pessoa conferir com o papel (quem grava e confere a faixa é o servidor, como sempre).
 */
import { useEffect, useRef, useState } from 'react';
import { Faixa } from '../../componentes/Estados';
import { enviarArquivos, ErroApi, mensagemDeErro } from '../../lib/api';
import type { PaginaEtapaDados, RespostaLeituraCertificadoEtapa } from './tipos';

const LEGIVEL = /\.(pdf|jpe?g|png)$/i;
const OUTRO_ARQUIVO = 'arquivo';

interface Props {
  dados: PaginaEtapaDados;
  aoLer: (resposta: RespostaLeituraCertificadoEtapa) => void;
}

export function LeituraCertificado({ dados, aoLer }: Props) {
  const documentos = dados.anexos.filter((a) => LEGIVEL.test(a.nome));
  const [escolha, setEscolha] = useState(documentos.length ? '' : OUTRO_ARQUIVO);
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [lendo, setLendo] = useState(false);
  const [resultado, setResultado] = useState<{ tipo: 'sucesso' | 'alerta' | 'erro'; texto: string } | null>(null);
  // Leitura em andamento: marcar outro documento cancela, e a resposta antiga não preenche nada.
  const leitura = useRef<AbortController | null>(null);
  useEffect(() => () => leitura.current?.abort(), []);

  if (!dados.leitura_ia) {
    return (
      <p className="dica col-4">
        A leitura automática do certificado não está ligada neste servidor: preencha a composição olhando o certificado.
      </p>
    );
  }

  async function ler(alvo: { anexo_id: number } | { arquivo: File }) {
    leitura.current?.abort();
    const controle = new AbortController();
    leitura.current = controle;
    setLendo(true);
    setResultado(null);
    try {
      const caminho = `/lotes/${dados.lote.id}/etapas/${dados.etapa.chave}/certificado/ler`;
      const r = await enviarArquivos<RespostaLeituraCertificadoEtapa>(caminho, alvo, { sinal: controle.signal });
      if (controle.signal.aborted) return;
      aoLer(r);
      if (r.elementos.length === 0) {
        setResultado({ tipo: 'alerta', texto: r.aviso || 'Nenhum elemento foi encontrado no certificado. Preencha a tabela à mão.' });
        return;
      }
      const partes = [`O formulário foi preenchido com ${r.elementos.length} elementos lidos do certificado.`];
      partes.push(
        r.nao_lidos === 0
          ? 'Confira cada número com o certificado antes de gravar.'
          : `${r.nao_lidos === 1 ? '1 campo não pôde ser lido e está' : `${r.nao_lidos} campos não puderam ser lidos e estão`} em vermelho: digite olhando o certificado.`,
      );
      if (r.aviso) partes.push(r.aviso);
      setResultado({ tipo: r.nao_lidos > 0 || r.aviso ? 'alerta' : 'sucesso', texto: partes.join(' ') });
    } catch (falha) {
      if (controle.signal.aborted) return;
      setResultado({ tipo: 'erro', texto: falha instanceof ErroApi ? falha.message : mensagemDeErro(falha) });
    } finally {
      if (leitura.current === controle) {
        leitura.current = null;
        setLendo(false);
      }
    }
  }

  function lerDeNovo() {
    if (escolha === OUTRO_ARQUIVO) {
      if (arquivo) void ler({ arquivo });
    } else if (escolha) {
      void ler({ anexo_id: Number(escolha) });
    }
  }

  return (
    <fieldset className="col-4 lt-cert-leitura">
      <legend>Preencher pelo certificado</legend>
      <p className="dica">
        {documentos.length
          ? 'Marque qual documento é o certificado de composição química: a leitura começa sozinha e preenche corrida, certificado, norma, fornecedor e a tabela para você conferir com o papel.'
          : 'Escolha o arquivo do certificado de composição química: a leitura começa sozinha e preenche corrida, certificado, norma, fornecedor e a tabela para você conferir com o papel.'}
      </p>
      {documentos.length > 0 && (
        <div className="lt-cert-opcoes" role="radiogroup" aria-label="Certificado de composição química">
          {documentos.map((a) => (
            <label key={a.id}>
              <input
                type="radio"
                name="lt-cert-documento"
                checked={escolha === String(a.id)}
                onChange={() => {
                  setEscolha(String(a.id));
                  void ler({ anexo_id: a.id });
                }}
              />
              {a.nome}
            </label>
          ))}
          <label>
            <input
              type="radio"
              name="lt-cert-documento"
              checked={escolha === OUTRO_ARQUIVO}
              onChange={() => {
                leitura.current?.abort();
                setEscolha(OUTRO_ARQUIVO);
                setArquivo(null);
              }}
            />
            Outro arquivo do computador
          </label>
        </div>
      )}
      {escolha === OUTRO_ARQUIVO && (
        <>
          <input
            type="file"
            accept=".pdf,.jpg,.jpeg,.png"
            aria-label="Arquivo do certificado de composição química"
            onChange={(e) => {
              const escolhido = e.target.files?.[0] ?? null;
              setArquivo(escolhido);
              if (escolhido) void ler({ arquivo: escolhido });
            }}
          />
          <p className="dica">O arquivo escolhido aqui só é lido: para entrar no databook, anexe o certificado em "Arquivos anexados à etapa".</p>
        </>
      )}
      <div className="lt-cert-acoes">
        {(escolha === OUTRO_ARQUIVO ? arquivo : escolha) && (
          <button type="button" className="botao" onClick={lerDeNovo} disabled={lendo}>
            {lendo ? 'Lendo o certificado…' : 'Ler o certificado de novo'}
          </button>
        )}
        {lendo && (
          <span className="dica" role="status">
            Lendo o certificado… pode levar até um minuto.
          </span>
        )}
      </div>
      {resultado && <Faixa tipo={resultado.tipo}>{resultado.texto}</Faixa>}
    </fieldset>
  );
}
