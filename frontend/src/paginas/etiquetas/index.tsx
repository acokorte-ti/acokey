/* Gerar etiqueta: procura o lote pela OP ou pelo número, deixa ajustar os textos e imprime na Zebra. Nada é gravado. */
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Campo } from '../../componentes/Campo';
import { Cabecalho, Faixa, Vazio } from '../../componentes/Estados';
import { SeloTipo } from '../../componentes/Selos';
import { api, consulta, mensagemDeErro } from '../../lib/api';
import { inteiro } from '../../lib/formato';
import { EtiquetaZebra, type Orientacao, type Tamanho } from './EtiquetaZebra';
import type { DadosEtiqueta, LoteEtiqueta, RespostaEtiquetas } from './tipos';
import './etiquetas.css';

const CAMPOS: [keyof DadosEtiqueta, string][] = [
  ['cliente', 'Cliente'],
  ['lote_tt', 'Lote Trat. Térmico'],
  ['qtd_lote', 'Qde. Lote'],
  ['cod_item', 'Cód. Item'],
  ['produto', 'Produto'],
  ['codigo_cliente', 'Código do Cliente'],
  ['material', 'MATERIAL'],
  ['ensaio', 'ENSAIO'],
];
// Os mesmos limites do backend (api_etiquetas.py), em mm: folgados, o tamanho é livre
const TAMANHO_MIN = 5;
const TAMANHO_MAX = 1000;
/** A Zebra ZT230 imprime no máximo 104 mm de largura: acima disso a tela só avisa. */
const LARGURA_ZEBRA = 104;
const QUANTIDADE_MAX = 500;
const ORIENTACOES: [Orientacao, string][] = [
  ['paisagem', 'Paisagem (deitada)'],
  ['retrato', 'Retrato (em pé)'],
];

function ensaioDe(lote: LoteEtiqueta, chave: string): string {
  return lote.processos.find((p) => p.chave === chave)?.ensaio ?? '';
}

function milimetros(texto: string): number | null {
  const valor = Number(texto);
  return texto.trim() !== '' && valor >= TAMANHO_MIN && valor <= TAMANHO_MAX ? valor : null;
}

function quantas(texto: string): number | null {
  const valor = Number(texto);
  return Number.isInteger(valor) && valor >= 1 && valor <= QUANTIDADE_MAX ? valor : null;
}

type Formato = Tamanho & { orientacao: Orientacao };

/*
 * O último tamanho e a orientação usados ficam lembrados neste computador (cada um pode ter uma etiqueta). O padrão faz
 * parte da chave: quando ele mudar nos Parâmetros, o que estava lembrado deixa de valer.
 */
function chaveTamanho(padrao: Tamanho): string {
  return `acokey_etiqueta_${padrao.largura}x${padrao.altura}`;
}

function lerTamanho(padrao: Tamanho): Formato {
  // Sem nada lembrado, a orientação acompanha o papel (100 × 50 sai deitada, como sempre saiu)
  const natural: Orientacao = padrao.largura >= padrao.altura ? 'paisagem' : 'retrato';
  try {
    const lido = JSON.parse(localStorage.getItem(chaveTamanho(padrao)) ?? '{}') as Partial<Formato>;
    return {
      largura: milimetros(String(lido.largura ?? '')) ?? padrao.largura,
      altura: milimetros(String(lido.altura ?? '')) ?? padrao.altura,
      orientacao: lido.orientacao === 'paisagem' || lido.orientacao === 'retrato' ? lido.orientacao : natural,
    };
  } catch {
    return { ...padrao, orientacao: natural };
  }
}

function guardarTamanho(padrao: Tamanho, tamanho: Formato): void {
  try {
    localStorage.setItem(chaveTamanho(padrao), JSON.stringify(tamanho));
  } catch {
    // navegador sem armazenamento local: só não lembra o tamanho
  }
}

// ---------------------------------------------------------------- ajuste e impressão

function Editor({ lote, padrao }: { lote: LoteEtiqueta; padrao: Tamanho }) {
  const inicial: DadosEtiqueta = { ...lote.etiqueta, ensaio: ensaioDe(lote, lote.processo) };
  const [dados, setDados] = useState(inicial);
  const [processo, setProcesso] = useState(lote.processo);
  const [lembrado] = useState(() => lerTamanho(padrao));
  const [largura, setLargura] = useState(String(lembrado.largura));
  const [altura, setAltura] = useState(String(lembrado.altura));
  const [orientacao, setOrientacao] = useState<Orientacao>(lembrado.orientacao);
  const [quantidade, setQuantidade] = useState('1');
  const larguraMm = milimetros(largura);
  const alturaMm = milimetros(altura);
  const copias = quantas(quantidade);
  // Nos processos de prestador externo o cliente não sai; o texto fica guardado para o caso de trocar de processo
  const semCliente = lote.processos.some((p) => p.chave === processo && p.sem_cliente);
  const campos = semCliente ? CAMPOS.filter(([chave]) => chave !== 'cliente') : CAMPOS;
  const mudou = processo !== lote.processo || CAMPOS.some(([chave]) => dados[chave] !== inicial[chave]);

  useEffect(() => {
    if (larguraMm !== null && alturaMm !== null) {
      guardarTamanho({ largura: padrao.largura, altura: padrao.altura }, { largura: larguraMm, altura: alturaMm, orientacao });
    }
  }, [larguraMm, alturaMm, orientacao, padrao.largura, padrao.altura]);

  function escolherProcesso(chave: string) {
    setProcesso(chave);
    setDados((atual) => ({ ...atual, ensaio: ensaioDe(lote, chave) }));
  }

  function desfazer() {
    setProcesso(lote.processo);
    setDados(inicial);
  }

  return (
    <section className="cartao" aria-labelledby="etq-titulo">
      <div className="cartao-topo">
        <h2 id="etq-titulo">
          Etiqueta do lote <span className="mono">{lote.numero}</span> <SeloTipo tipo={lote.tipo} />
        </h2>
        <button type="button" className="botao botao-fantasma botao-pequeno" onClick={desfazer} disabled={!mudou}>
          Voltar aos dados do sistema
        </button>
      </div>
      <Faixa tipo="info">
        O que você mudar aqui vale só para a etiqueta impressa: nada é alterado no lote nem nos cadastros.
      </Faixa>

      <div className="etq-grade">
        <div className="form-grade etq-campos">
          <Campo rotulo="Processo" para="etq-processo" classe="col-4" dica="Ao trocar, o campo ENSAIO da etiqueta muda junto.">
            <select id="etq-processo" value={processo} onChange={(e) => escolherProcesso(e.target.value)}>
              <option value="">{lote.processo ? 'Nenhum' : 'Lote concluído: escolha o processo'}</option>
              {lote.processos.map((p) => (
                <option key={p.chave} value={p.chave}>
                  {p.nome}
                  {p.chave === lote.processo ? ' (processo atual)' : ''}
                </option>
              ))}
            </select>
          </Campo>
          {campos.map(([chave, rotulo]) => (
            <Campo key={chave} rotulo={rotulo} para={`etq-${chave}`} classe="col-2">
              <input
                id={`etq-${chave}`}
                type="text"
                autoComplete="off"
                maxLength={120}
                value={dados[chave]}
                onChange={(e) => setDados((atual) => ({ ...atual, [chave]: e.target.value }))}
              />
            </Campo>
          ))}
          <p className="dica col-4">
            Campo em branco não sai na etiqueta.{semCliente && ' Neste processo, o cliente também não sai.'}
          </p>
        </div>

        <div className="etq-saida">
          <h3>Como vai sair</h3>
          <EtiquetaZebra
            dados={semCliente ? { ...dados, cliente: '' } : dados}
            largura={larguraMm ?? lembrado.largura}
            altura={alturaMm ?? lembrado.altura}
            orientacao={orientacao}
            quantidade={copias ?? 1}
          />
          <fieldset className="etq-orientacao">
            <legend>Orientação</legend>
            {ORIENTACOES.map(([valor, rotulo]) => (
              <label key={valor}>
                <input type="radio" name="etq-orientacao" value={valor} checked={orientacao === valor} onChange={() => setOrientacao(valor)} />
                {rotulo}
              </label>
            ))}
          </fieldset>
          <div className="etq-tamanho">
            <Campo rotulo="Largura (mm)" para="etq-largura">
              <input id="etq-largura" type="number" step="any" min={TAMANHO_MIN} max={TAMANHO_MAX} value={largura} onChange={(e) => setLargura(e.target.value)} />
            </Campo>
            <Campo rotulo="Altura (mm)" para="etq-altura">
              <input id="etq-altura" type="number" step="any" min={TAMANHO_MIN} max={TAMANHO_MAX} value={altura} onChange={(e) => setAltura(e.target.value)} />
            </Campo>
            <Campo rotulo="Quantidade de etiquetas" para="etq-quantidade" classe="etq-quantidade">
              <input id="etq-quantidade" type="number" min={1} max={QUANTIDADE_MAX} value={quantidade} onChange={(e) => setQuantidade(e.target.value)} />
            </Campo>
          </div>
          <p className="dica">Largura e altura do papel da etiqueta, como ele sai da impressora.</p>
          {(larguraMm === null || alturaMm === null) && (
            <p className="texto-erro" role="alert">
              A largura e a altura vão de {TAMANHO_MIN} a {inteiro(TAMANHO_MAX)} mm.
            </p>
          )}
          {larguraMm !== null && larguraMm > LARGURA_ZEBRA && (
            <p className="texto-alerta" role="status">
              A Zebra ZT230 imprime no máximo {LARGURA_ZEBRA} mm de largura: numa etiqueta mais larga, o que passar disso não sai.
            </p>
          )}
          {copias === null && (
            <p className="texto-erro" role="alert">
              A quantidade precisa ser um número inteiro de 1 a {QUANTIDADE_MAX}.
            </p>
          )}
          <button
            type="button"
            className="botao botao-primario"
            disabled={larguraMm === null || alturaMm === null || copias === null}
            onClick={() => window.print()}
          >
            {copias !== null && copias > 1 ? `Imprimir ${inteiro(copias)} etiquetas` : 'Imprimir etiqueta'}
          </button>
          <p className="dica">
            Na janela de impressão, escolha a impressora Zebra, margens “Nenhuma” e escala 100%. Deixe as cópias em 1: a
            quantidade já vai daqui.
          </p>
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- busca

function Resultados({ resposta, escolhido, aoEscolher }: {
  resposta: RespostaEtiquetas;
  escolhido: LoteEtiqueta | null;
  aoEscolher: (lote: LoteEtiqueta) => void;
}) {
  const { itens, total } = resposta;
  return (
    <section className="cartao" aria-labelledby="etq-titulo-lotes">
      <h2 id="etq-titulo-lotes">Escolha o lote</h2>
      <p className="contagem">
        {total > itens.length ? `Mostrando ${inteiro(itens.length)} de ${inteiro(total)} lotes: refine a busca.` : `${inteiro(total)} lotes encontrados.`}
      </p>
      <div className="tabela-rolagem">
        <table className="tabela">
          <caption className="so-leitor">Lotes encontrados</caption>
          <thead>
            <tr>
              <th scope="col">OP</th>
              <th scope="col">Lote</th>
              <th scope="col">Tipo</th>
              <th scope="col">Produto</th>
              <th scope="col" className="num">
                Qtd
              </th>
              <th scope="col">Etapa atual</th>
              <th scope="col">
                <span className="so-leitor">Ação</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {itens.map((lote) => (
              <tr key={lote.id} className={lote.id === escolhido?.id ? 'etq-escolhido' : undefined}>
                <td className="mono">{lote.op}</td>
                <td className="mono">{lote.numero}</td>
                <td>
                  <SeloTipo tipo={lote.tipo} />
                </td>
                <td>{lote.etiqueta.produto}</td>
                <td className="num">{inteiro(lote.qtd)}</td>
                <td>{lote.etapa_atual}</td>
                <td>
                  <button type="button" className="botao botao-pequeno" aria-label={`Gerar a etiqueta do lote ${lote.numero}`} onClick={() => aoEscolher(lote)}>
                    Gerar etiqueta
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function GerarEtiqueta() {
  const [op, setOp] = useState('');
  const [numero, setNumero] = useState('');
  const [buscando, setBuscando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [resposta, setResposta] = useState<RespostaEtiquetas | null>(null);
  const [escolhido, setEscolhido] = useState<LoteEtiqueta | null>(null);
  const [vez, setVez] = useState(0); // cada escolha começa dos dados do sistema, mesmo repetindo o lote
  const editor = useRef<HTMLDivElement>(null);

  function escolher(lote: LoteEtiqueta) {
    setEscolhido(lote);
    setVez((v) => v + 1);
    window.setTimeout(() => editor.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }), 0);
  }

  async function buscar(evento: FormEvent) {
    evento.preventDefault();
    if (buscando) return;
    setErro(null);
    if (!op.trim() && !numero.trim()) {
      setErro('Digite o número da OP ou o número do lote.');
      return;
    }
    setBuscando(true);
    try {
      const achados = await api<RespostaEtiquetas>(`/etiquetas/lotes${consulta({ op: op.trim(), lote: numero.trim() })}`);
      setResposta(achados);
      setEscolhido(null);
      const unico = achados.itens[0];
      if (achados.total === 1 && unico) escolher(unico);
    } catch (falha) {
      setResposta(null);
      setEscolhido(null);
      setErro(mensagemDeErro(falha));
    } finally {
      setBuscando(false);
    }
  }

  return (
    <>
      <Cabecalho titulo="Gerar etiqueta" apoio="Etiqueta do lote para a impressora Zebra, em qualquer processo." />

      <form className="cartao" onSubmit={(e) => void buscar(e)} noValidate>
        <div className="filtros">
          <Campo rotulo="Número da OP" para="etq-busca-op">
            <input id="etq-busca-op" type="search" autoComplete="off" maxLength={40} autoFocus value={op} onChange={(e) => setOp(e.target.value)} />
          </Campo>
          <Campo rotulo="Número do lote" para="etq-busca-lote">
            <input id="etq-busca-lote" type="search" autoComplete="off" maxLength={40} value={numero} onChange={(e) => setNumero(e.target.value)} />
          </Campo>
          <button type="submit" className="botao botao-primario" disabled={buscando}>
            {buscando ? 'Buscando…' : 'Buscar'}
          </button>
        </div>
        {erro && (
          <Faixa tipo="erro" papel="alert">
            {erro}
          </Faixa>
        )}
      </form>

      {resposta && resposta.total === 0 && <Vazio titulo="Nenhum lote encontrado.">Confira o número da OP ou do lote.</Vazio>}
      {resposta && resposta.total > 1 && <Resultados resposta={resposta} escolhido={escolhido} aoEscolher={escolher} />}
      {resposta && escolhido && (
        <div ref={editor}>
          <Editor key={`${escolhido.id}-${vez}`} lote={escolhido} padrao={{ largura: resposta.largura_mm, altura: resposta.altura_mm }} />
        </div>
      )}
    </>
  );
}
