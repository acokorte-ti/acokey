/**
 * Janela "Preencher modelo <LABORATÓRIO> <ENSAIO> (.docx)": a pessoa confere a data, o contato e as OPs (vêm prontos),
 * escolhe uma das fotos dos corpos de prova e baixa o .docx do modelo do laboratório para aquele ensaio (tração ou
 * Charpy) preenchido. O resto do documento sai como está no modelo (backend/app/modelo_ensaio.py).
 */
import { useEffect, useState } from 'react';
import { Campo } from '../../componentes/Campo';
import { Carregando, ErroCarga } from '../../componentes/Estados';
import { ModalFormulario } from '../../componentes/Modal';
import { api, baixarArquivo, enderecoApi, mensagemDeErro } from '../../lib/api';
import { useAvisos } from '../../lib/avisos';
import { useCarga } from '../../lib/useCarga';
import type { ModeloEnsaio, PreviaModelo } from './tipos';

interface Props {
  envioId: number;
  numero: string;
  ensaio: ModeloEnsaio['ensaio'];
  rotulo: string;
  hoje: string;
  aoFechar: () => void;
}

export function ModalModeloLaboratorio({ envioId, numero, ensaio, rotulo, hoje, aoFechar }: Props) {
  const avisos = useAvisos();
  const previa = useCarga<PreviaModelo>(
    (sinal) => api(`/envios/${envioId}/modelo-ensaio/previa?ensaio=${ensaio}`, { sinal }),
    [envioId, ensaio],
  );
  const [data, setData] = useState('');
  const [contato, setContato] = useState('');
  const [identificacao, setIdentificacao] = useState('');
  const [quantidade, setQuantidade] = useState('');
  const [fotoId, setFotoId] = useState('');
  const [gerando, setGerando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    if (!previa.dados) return;
    setData(previa.dados.data ?? hoje);
    setContato(previa.dados.contato ?? '');
    setIdentificacao(previa.dados.identificacao);
    setQuantidade(previa.dados.quantidade ?? '');
    setFotoId(previa.dados.fotos[0] ? String(previa.dados.fotos[0].id) : '');
  }, [previa.dados, hoje]);

  async function gerar() {
    if (!data) {
      setErro('Informe a DATA.');
      return;
    }
    if (!identificacao.trim()) {
      setErro('Informe a IDENTIFICAÇÃO DA AMOSTRA.');
      return;
    }
    setGerando(true);
    setErro(null);
    try {
      await baixarArquivo(`/envios/${envioId}/modelo-ensaio`, {
        metodo: 'POST',
        corpo: {
          ensaio,
          data,
          contato: contato.trim(),
          identificacao: identificacao.trim(),
          quantidade: quantidade.trim(),
          foto_id: fotoId ? Number(fotoId) : null,
        },
      });
      avisos.sucesso(`Modelo ${rotulo} do envio ${numero} gerado: confira o arquivo baixado.`);
      aoFechar();
    } catch (falha) {
      setErro(mensagemDeErro(falha));
      setGerando(false);
    }
  }

  const fotos = previa.dados?.fotos ?? [];
  return (
    <ModalFormulario
      titulo={`Preencher modelo ${rotulo} (.docx)`}
      aoFechar={aoFechar}
      aoEnviar={() => void gerar()}
      enviando={gerando}
      erro={erro}
      rotuloEnviar="Gerar .docx"
    >
      {previa.erro ? (
        <ErroCarga mensagem={previa.erro} aoTentar={previa.recarregar} />
      ) : !previa.dados ? (
        <Carregando />
      ) : (
        <>
          <p className="dica">
            Só estes campos mudam no modelo do laboratório; o resto do documento sai como está no modelo.
          </p>
          <Campo rotulo="Data" para="mod-data" obrigatorio>
            <input id="mod-data" type="date" value={data} onChange={(ev) => setData(ev.target.value)} required />
          </Campo>
          {previa.dados.contato !== null && (
            <Campo rotulo="Contato" para="mod-contato" dica="Em branco, fica o nome que está no modelo.">
              <input id="mod-contato" type="text" maxLength={120} value={contato} onChange={(ev) => setContato(ev.target.value)} />
            </Campo>
          )}
          <Campo
            rotulo="Identificação da amostra"
            para="mod-identificacao"
            obrigatorio
            dica="Uma OP por linha. Sai no relatório do laboratório. Não escreva o nome do cliente final."
          >
            <textarea
              id="mod-identificacao"
              rows={7}
              maxLength={2000}
              value={identificacao}
              onChange={(ev) => setIdentificacao(ev.target.value)}
              required
            />
          </Campo>
          {previa.dados.quantidade !== null && (
            <Campo rotulo="Quantidade de corpos de prova" para="mod-quantidade" dica="Sai embaixo das OPs. Em branco, não sai.">
              <input id="mod-quantidade" type="text" maxLength={120} value={quantidade} onChange={(ev) => setQuantidade(ev.target.value)} />
            </Campo>
          )}
          <fieldset className="env-modelo-fotos">
            <legend>Imagem do corpo de prova</legend>
            {fotos.length === 0 ? (
              <p className="dica">
                Este envio não tem fotos dos corpos de prova: o campo da imagem sai como &quot;preencher&quot;, para completar à
                mão. Para a foto sair no modelo, anexe as fotos no envio antes.
              </p>
            ) : (
              <div className="env-modelo-opcoes">
                {fotos.map((foto) => (
                  <label
                    key={foto.id}
                    className={`env-modelo-foto ${fotoId === String(foto.id) ? 'env-modelo-foto-marcada' : ''}`}
                  >
                    <input
                      type="radio"
                      name="mod-foto"
                      value={foto.id}
                      checked={fotoId === String(foto.id)}
                      onChange={() => setFotoId(String(foto.id))}
                    />
                    <img src={enderecoApi(`/envios/fotos/${foto.id}/arquivo`)} alt="" loading="lazy" />
                    <span className="sub-linha">{foto.legenda || foto.nome}</span>
                  </label>
                ))}
              </div>
            )}
          </fieldset>
        </>
      )}
    </ModalFormulario>
  );
}
