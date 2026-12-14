import { useEffect, useRef, useState } from 'react';
import { Faixa } from '../../componentes/Estados';
import { enviarArquivos, ErroApi, mensagemDeErro } from '../../lib/api';
import type { CampoComposicao, ElementoConferido, RespostaLeituraCertificado, StatusElemento } from './tipos';

/*
 * Certificado de composição química da corrida (pedido da Qualidade, 09/12/2026): a tabela Elemento / Mín. / Máx. /
 * Resultado é conferida antes de anexar. As contas são as mesmas do servidor (backend/app/certificado_quimico.py),
 * que confere de novo: aqui é só para a pessoa ver na hora o que está fora.
 */

export interface LinhaComposicao {
  chave: number;
  elemento: string;
  minimo: string;
  maximo: string;
  resultado: string;
  /** Campos que a IA não leu com certeza: ficam em vermelho até a pessoa digitar. */
  naoLidos: CampoComposicao[];
}

const CAMPOS: CampoComposicao[] = ['minimo', 'maximo', 'resultado'];
const NOME_CAMPO: Record<CampoComposicao, string> = { minimo: 'Mín.', maximo: 'Máx.', resultado: 'Resultado' };
// Colunas que costumam vir no certificado. Só o nome: mínimo, máximo e resultado são sempre os do papel.
const ELEMENTOS_COMUNS = ['C', 'Si', 'Mn', 'P', 'S', 'Cr', 'Ni', 'Mo', 'Cu'];
const VAZIOS = new Set(['', '-', '–', '—']);

let contador = 0;
function novaLinha(elemento = '', valores: Partial<Record<CampoComposicao, string>> = {}, naoLidos: CampoComposicao[] = []): LinhaComposicao {
  contador += 1;
  return { chave: contador, elemento, minimo: '', maximo: '', resultado: '', ...valores, naoLidos };
}

export function linhasIniciais(): LinhaComposicao[] {
  return ELEMENTOS_COMUNS.map((e) => novaLinha(e));
}

export function nomeElemento(texto: string): string {
  const limpo = texto.replace(/[\s%]/g, '');
  const nome = limpo.slice(0, 1).toUpperCase() + limpo.slice(1).toLowerCase();
  return /^[A-Z][a-z]?$/.test(nome) ? nome : '';
}

/** '0.350%' -> '0,350'; '' para traço ou vazio; null se não for um percentual (0 a 100). */
export function textoNumero(texto: string): string | null {
  const limpo = texto.trim().replace(/\s/g, '').replace(/%$/, '').replace(/\./g, ',');
  if (VAZIOS.has(limpo)) return '';
  if (!/^\d{1,3}(,\d{1,4})?$/.test(limpo) || Number(limpo.replace(',', '.')) > 100) return null;
  return limpo;
}

function numero(texto: string | null): number | null {
  return texto ? Number(texto.replace(',', '.')) : null;
}

export type SituacaoLinha = StatusElemento | 'vazia' | 'sem_nome';

export function situacao(l: LinhaComposicao): SituacaoLinha {
  const textos = { minimo: textoNumero(l.minimo), maximo: textoNumero(l.maximo), resultado: textoNumero(l.resultado) };
  const preenchida = CAMPOS.some((c) => !VAZIOS.has(l[c].trim()));
  if (!nomeElemento(l.elemento)) return preenchida || l.elemento.trim() ? 'sem_nome' : 'vazia';
  if (CAMPOS.some((c) => textos[c] === null)) return 'invalido';
  const [minimo, maximo, resultado] = CAMPOS.map((c) => numero(textos[c]));
  if (minimo === null && maximo === null) return resultado === null ? 'vazia' : 'sem_faixa';
  if (resultado === null) return 'sem_resultado';
  if (minimo !== null && maximo !== null && minimo > maximo) return 'faixa_invalida';
  if (minimo !== null && resultado < minimo) return 'abaixo';
  if (maximo !== null && resultado > maximo) return 'acima';
  return 'ok';
}

/** O que impede anexar (mesmas frases do servidor). */
export function problemas(linhas: LinhaComposicao[]): string[] {
  const lista: string[] = [];
  const vistos = new Set<string>();
  let algumOk = false;
  for (const l of linhas) {
    const s = situacao(l);
    const nome = nomeElemento(l.elemento);
    if (s === 'vazia') continue;
    if (s === 'sem_nome') {
      lista.push(`'${l.elemento.trim() || '(sem nome)'}' não é um elemento químico (use C, Si, Mn...)`);
      continue;
    }
    if (vistos.has(nome)) {
      lista.push(`%${nome} aparece duas vezes na tabela`);
      continue;
    }
    vistos.add(nome);
    if (s === 'ok') algumOk = true;
    else if (s === 'invalido') lista.push(`%${nome}: número inválido em ${CAMPOS.filter((c) => textoNumero(l[c]) === null).map((c) => NOME_CAMPO[c]).join(', ')}`);
    else if (s === 'sem_resultado') lista.push(`%${nome}: falta o resultado`);
    else if (s === 'faixa_invalida') lista.push(`%${nome}: o mínimo (${l.minimo.trim()}) é maior que o máximo (${l.maximo.trim()})`);
    else if (s === 'abaixo') lista.push(`%${nome}: resultado ${textoNumero(l.resultado)} abaixo do mínimo ${textoNumero(l.minimo)}`);
    else if (s === 'acima') lista.push(`%${nome}: resultado ${textoNumero(l.resultado)} acima do máximo ${textoNumero(l.maximo)}`);
  }
  if (lista.length === 0 && !algumOk) lista.push('preencha a tabela do certificado: nenhum elemento tem faixa e resultado');
  return lista;
}

/** Corpo do campo "composicao" no envio dos anexos. */
export function paraEnvio(linhas: LinhaComposicao[]): string {
  return JSON.stringify(
    linhas
      .filter((l) => situacao(l) !== 'vazia')
      .map((l) => ({ elemento: l.elemento.trim(), minimo: l.minimo.trim(), maximo: l.maximo.trim(), resultado: l.resultado.trim() })),
  );
}

const ROTULO_SITUACAO: Record<SituacaoLinha, { texto: string; classe: string }> = {
  ok: { texto: 'Dentro da faixa', classe: 'selo-ok' },
  abaixo: { texto: 'Abaixo do mínimo', classe: 'selo-erro' },
  acima: { texto: 'Acima do máximo', classe: 'selo-erro' },
  sem_resultado: { texto: 'Falta o resultado', classe: 'selo-alerta' },
  faixa_invalida: { texto: 'Mín. maior que o Máx.', classe: 'selo-erro' },
  invalido: { texto: 'Número inválido', classe: 'selo-erro' },
  sem_faixa: { texto: 'Sem faixa (não confere)', classe: 'selo-inativo' },
  sem_nome: { texto: 'Elemento inválido', classe: 'selo-erro' },
  vazia: { texto: '—', classe: '' },
};

export function SeloSituacao({ status }: { status: SituacaoLinha }) {
  const r = ROTULO_SITUACAO[status];
  return r.classe ? <span className={`selo ${r.classe}`}>{r.texto}</span> : <span className="sub-linha">{r.texto}</span>;
}

/** Tabela gravada (só leitura), na lista de documentos anexados. */
export function TabelaConferida({ elementos }: { elementos: ElementoConferido[] }) {
  return (
    <details className="mp-cert-gravado">
      <summary>
        Ver a composição química conferida ({elementos.length} {elementos.length === 1 ? 'elemento' : 'elementos'})
      </summary>
      <div className="tabela-rolagem">
        <table className="tabela mp-cert-tabela">
          <caption className="so-leitor">Composição química conferida</caption>
          <thead>
            <tr>
              <th scope="col">Elemento</th>
              <th scope="col" className="num">Mín.</th>
              <th scope="col" className="num">Máx.</th>
              <th scope="col" className="num">Resultado</th>
              <th scope="col">Situação</th>
            </tr>
          </thead>
          <tbody>
            {elementos.map((e) => (
              <tr key={e.elemento}>
                <td>%{e.elemento}</td>
                <td className="num">{e.minimo || '—'}</td>
                <td className="num">{e.maximo || '—'}</td>
                <td className="num"><strong>{e.resultado || '—'}</strong></td>
                <td><SeloSituacao status={e.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

interface PropsCertificado {
  corridaId: number;
  arquivo: File;
  leituraLigada: boolean;
  linhas: LinhaComposicao[];
  aoMudar: (linhas: LinhaComposicao[]) => void;
  desabilitado: boolean;
}

/**
 * Tabela editável do certificado marcado. Com a leitura ligada, a IA lê o arquivo assim que ele é marcado como
 * certificado (pedido de 14/12/2026) e preenche a tabela; o botão lê de novo.
 */
export function ConferenciaCertificado({ corridaId, arquivo, leituraLigada, linhas, aoMudar, desabilitado }: PropsCertificado) {
  const [lendo, setLendo] = useState(false);
  const [resultado, setResultado] = useState<{ tipo: 'sucesso' | 'alerta' | 'erro'; texto: string } | null>(null);
  const bloqueado = desabilitado || lendo;
  // Leitura em andamento: trocar o certificado marcado (ou desmarcar) cancela, e a resposta antiga não preenche nada.
  const leitura = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!leituraLigada) return;
    void ler();
    return () => leitura.current?.abort();
  }, [arquivo, leituraLigada]); // só quando muda o arquivo marcado

  async function ler() {
    leitura.current?.abort();
    const controle = new AbortController();
    leitura.current = controle;
    setLendo(true);
    setResultado(null);
    try {
      const r = await enviarArquivos<RespostaLeituraCertificado>(`/materia-prima/${corridaId}/certificado/ler`, { arquivo },
        { sinal: controle.signal });
      if (controle.signal.aborted) return;
      if (r.elementos.length === 0) {
        setResultado({ tipo: 'alerta', texto: r.aviso || 'Nenhum elemento foi encontrado no certificado. Digite a tabela.' });
        return;
      }
      aoMudar(r.elementos.map((e) => novaLinha(e.elemento, { minimo: e.minimo, maximo: e.maximo, resultado: e.resultado }, e.nao_lidos)));
      const partes = [`A tabela foi preenchida com ${r.elementos.length} elementos lidos do certificado.`];
      partes.push(
        r.nao_lidos === 0
          ? 'Confira cada número com o certificado antes de anexar.'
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

  function mudar(chave: number, campo: 'elemento' | CampoComposicao, valor: string) {
    aoMudar(
      linhas.map((l) =>
        l.chave === chave ? { ...l, [campo]: valor, naoLidos: l.naoLidos.filter((c) => c !== campo) } : l,
      ),
    );
  }

  return (
    <div className="mp-cert" role="group" aria-labelledby="mp-cert-titulo">
      <h3 id="mp-cert-titulo">Composição química do certificado: {arquivo.name}</h3>
      <p className="dica">
        Para cada elemento, o Mín. e o Máx. impressos no certificado e o RESULTADO da corrida. Traço (-) no papel fica em
        branco. Se algum resultado estiver fora da faixa, os documentos não são anexados.
      </p>
      {leituraLigada ? (
        <div className="mp-cert-acoes">
          <button type="button" className="botao" onClick={() => void ler()} disabled={bloqueado}>
            {lendo ? 'Lendo o certificado…' : 'Ler o certificado de novo'}
          </button>
          {lendo && (
            <span className="dica" role="status">
              Lendo o certificado… pode levar até um minuto.
            </span>
          )}
        </div>
      ) : (
        <p className="dica">A leitura automática do certificado não está ligada neste servidor: digite a tabela olhando o certificado.</p>
      )}
      {resultado && <Faixa tipo={resultado.tipo}>{resultado.texto}</Faixa>}
      <div className="tabela-rolagem">
        <table className="tabela mp-cert-tabela">
          <caption className="so-leitor">Composição química do certificado</caption>
          <thead>
            <tr>
              <th scope="col">Elemento (%)</th>
              <th scope="col" className="num">Mín.</th>
              <th scope="col" className="num">Máx.</th>
              <th scope="col" className="num">Resultado</th>
              <th scope="col">Situação</th>
              <th scope="col">
                <span className="so-leitor">Remover</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {linhas.map((l) => (
              <tr key={l.chave}>
                <td>
                  <input
                    type="text"
                    className="mp-cert-elemento"
                    maxLength={4}
                    value={l.elemento}
                    aria-label="Elemento químico"
                    disabled={bloqueado}
                    onChange={(e) => mudar(l.chave, 'elemento', e.target.value)}
                  />
                </td>
                {CAMPOS.map((campo) => {
                  const naoLido = l.naoLidos.includes(campo) && !l[campo].trim();
                  return (
                    <td key={campo} className="num">
                      <input
                        type="text"
                        inputMode="decimal"
                        maxLength={12}
                        className={`mp-cert-numero ${naoLido ? 'mp-cert-nao-lido' : ''}`}
                        placeholder={naoLido ? 'não lido' : ''}
                        value={l[campo]}
                        aria-label={`${NOME_CAMPO[campo]} de %${l.elemento || 'elemento'}`}
                        disabled={bloqueado}
                        onChange={(e) => mudar(l.chave, campo, e.target.value.replace(/[^\d.,%\-–—]/g, ''))}
                      />
                    </td>
                  );
                })}
                <td>
                  <SeloSituacao status={situacao(l)} />
                </td>
                <td>
                  <button
                    type="button"
                    className="botao-icone"
                    aria-label={`Remover a linha %${l.elemento || 'sem nome'}`}
                    disabled={bloqueado}
                    onClick={() => aoMudar(linhas.filter((x) => x.chave !== l.chave))}
                  >
                    ×
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button type="button" className="botao botao-pequeno" disabled={bloqueado} onClick={() => aoMudar([...linhas, novaLinha()])}>
        + Adicionar elemento
      </button>
    </div>
  );
}
