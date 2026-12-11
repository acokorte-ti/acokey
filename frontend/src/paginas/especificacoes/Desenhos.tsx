/**
 * Seção "Desenhos cadastrados" da tela Especificações (backend/app/api_desenhos.py).
 *
 * A descrição e o código do cliente de cada item vêm do cadastro de produtos do Mega; o código do desenho com a revisão é digitado (vai na
 * capa do databook). Peso e valor por peça são digitados direto na tabela: preenchem o envio para revestimento.
 * Os PDFs da pasta do sistema antigo entram uma vez pelo botão "Trazer para o cadastro".
 */
import { useEffect, useState, type KeyboardEvent } from 'react';
import { Campo } from '../../componentes/Campo';
import { Faixa, Vazio } from '../../componentes/Estados';
import { ModalFormulario } from '../../componentes/Modal';
import { SeloTipo } from '../../componentes/Selos';
import { api, enderecoApi, enviarArquivos, mensagemDeErro } from '../../lib/api';
import { useAvisos } from '../../lib/avisos';
import { inteiro, TRACO } from '../../lib/formato';
import type { ConsultaMega, Desenho, RespostaDesenho, TelaEspecificacoes } from './tipos';

const ORIGEM: Record<Desenho['origem_descricao'], string> = {
  mega: 'do Mega',
  manual: 'digitada (o Mega não respondeu)',
  pasta: 'do nome do arquivo antigo',
};

/** "0.235" -> "0,235" (o que a pessoa digita e vê). */
function comVirgula(texto: string): string {
  return texto.replace('.', ',');
}

function moeda(texto: string): string {
  return texto ? Number(texto).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }) : TRACO;
}

/** Só números, vírgula e ponto (o servidor confere o resto). */
function soNumero(texto: string): string {
  return texto.replace(/[^\d.,]/g, '');
}

// ---------------------------------------------------------------- linha da tabela (peso e valor digitados nela)

interface PropsLinha {
  desenho: Desenho;
  podeEditar: boolean;
  aoTrocar: (novo: Desenho) => void;
  aoEditar: () => void;
  abrirItem: (coditem: string) => void;
}

function LinhaDesenho({ desenho: d, podeEditar, aoTrocar, aoEditar, abrirItem }: PropsLinha) {
  const avisos = useAvisos();
  const [peso, setPeso] = useState(comVirgula(d.peso));
  const [valor, setValor] = useState(comVirgula(d.valor));
  const [gravando, setGravando] = useState(false);

  // Gravado (aqui ou na janela Editar): os campos mostram o que ficou no cadastro
  useEffect(() => {
    setPeso(comVirgula(d.peso));
    setValor(comVirgula(d.valor));
  }, [d.peso, d.valor]);

  const mudou = peso.trim() !== comVirgula(d.peso) || valor.trim() !== comVirgula(d.valor);

  async function salvar() {
    if (!mudou || gravando) return;
    setGravando(true);
    try {
      const r = await api<RespostaDesenho>(`/desenhos/${encodeURIComponent(d.coditem)}`, {
        metodo: 'PUT',
        corpo: { codigo_desenho: d.codigo_desenho, peso: peso.trim(), valor: valor.trim() },
      });
      aoTrocar(r.desenho);
      avisos.sucesso(`Peso e valor do item ${d.coditem} salvos.`);
    } catch (falha) {
      avisos.erro(mensagemDeErro(falha));
    } finally {
      setGravando(false);
    }
  }

  function teclas(evento: KeyboardEvent<HTMLInputElement>) {
    if (evento.key === 'Enter') {
      evento.preventDefault();
      void salvar();
    }
  }

  return (
    <tr>
      <td className="mono">
        <strong>{d.coditem}</strong>
      </td>
      <td>{d.classificacao ? <SeloTipo tipo={d.classificacao} /> : TRACO}</td>
      <td>
        {d.descricao || TRACO}
        <span className={`sub-linha esp-origem ${d.origem_descricao === 'mega' ? '' : 'esp-origem-alerta'}`}>
          Descrição {ORIGEM[d.origem_descricao]}
        </span>
      </td>
      <td className="mono">
        {d.codigo_desenho || <span className="sub-linha">não informado</span>}
      </td>
      <td className="mono">{d.codigo_cliente || TRACO}</td>
      {podeEditar ? (
        <>
          <td className="num">
            <input
              type="text"
              inputMode="decimal"
              className="esp-num-desenho"
              aria-label={`Peso por peça (kg) do item ${d.coditem}`}
              placeholder="0,000"
              value={peso}
              onChange={(e) => setPeso(soNumero(e.target.value))}
              onKeyDown={teclas}
              disabled={gravando}
            />
          </td>
          <td className="num">
            <input
              type="text"
              inputMode="decimal"
              className="esp-num-desenho"
              aria-label={`Valor por peça (R$) do item ${d.coditem}`}
              placeholder="0,00"
              value={valor}
              onChange={(e) => setValor(soNumero(e.target.value))}
              onKeyDown={teclas}
              disabled={gravando}
            />
          </td>
        </>
      ) : (
        <>
          <td className="num">{d.peso ? `${comVirgula(d.peso)} kg` : TRACO}</td>
          <td className="num">{moeda(d.valor)}</td>
        </>
      )}
      <td>
        <span className="acoes-linha">
          {podeEditar && mudou && (
            <button type="button" className="botao botao-primario botao-pequeno" onClick={() => void salvar()} disabled={gravando}>
              {gravando ? 'Salvando…' : 'Salvar'}
            </button>
          )}
          {d.tem_pdf ? (
            <a href={enderecoApi(`/recursos/desenhos/${encodeURIComponent(d.coditem)}`)} target="_blank" rel="noopener" className="botao-link">
              Ver desenho<span className="so-leitor"> (abre em outra aba)</span>
            </a>
          ) : (
            <span className="sub-linha">sem PDF</span>
          )}
          <button type="button" className="botao-link" onClick={() => abrirItem(d.coditem)}>
            Cotas{d.n_cotas > 0 && ` (${inteiro(d.n_cotas)})`}
          </button>
          {podeEditar && (
            <button type="button" className="botao-link" onClick={aoEditar}>
              Editar<span className="so-leitor"> o desenho do item {d.coditem}</span>
            </button>
          )}
        </span>
      </td>
    </tr>
  );
}

// ---------------------------------------------------------------- janela Editar (descrição, código do desenho, código do cliente, PDF)

const DICA_CODIGO_CLIENTE =
  'Código do item no cliente. Vem do Mega (código alternativo do produto) e sai nas etiquetas do lote; digite só se o Mega não tiver.';

interface PropsEditar {
  desenho: Desenho;
  aoFechar: () => void;
  aoTrocar: (novo: Desenho) => void;
}

function ModalEditarDesenho({ desenho: d, aoFechar, aoTrocar }: PropsEditar) {
  const avisos = useAvisos();
  const [codigo, setCodigo] = useState(d.codigo_desenho);
  const [codigoCliente, setCodigoCliente] = useState(d.codigo_cliente);
  const [descricao, setDescricao] = useState(d.descricao);
  const [pdf, setPdf] = useState<File | null>(null);
  const [atual, setAtual] = useState(d);
  const [enviando, setEnviando] = useState(false);
  const [buscando, setBuscando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const descricaoDoMega = atual.origem_descricao === 'mega';

  async function atualizarDoMega() {
    setBuscando(true);
    setErro(null);
    try {
      const r = await api<RespostaDesenho>(`/desenhos/${encodeURIComponent(d.coditem)}/mega`, { metodo: 'POST' });
      setAtual(r.desenho);
      setDescricao(r.desenho.descricao);
      setCodigoCliente(r.desenho.codigo_cliente);
      aoTrocar(r.desenho);
      avisos.sucesso(r.mensagem);
    } catch (falha) {
      setErro(mensagemDeErro(falha));
    } finally {
      setBuscando(false);
    }
  }

  async function salvar() {
    setEnviando(true);
    setErro(null);
    try {
      let r = await api<RespostaDesenho>(`/desenhos/${encodeURIComponent(d.coditem)}`, {
        metodo: 'PUT',
        corpo: {
          codigo_desenho: codigo.trim(),
          peso: atual.peso,
          valor: atual.valor,
          codigo_cliente: codigoCliente.trim(),
          ...(descricaoDoMega ? {} : { descricao: descricao.trim() }),
        },
      });
      if (pdf) r = await enviarArquivos<RespostaDesenho>(`/desenhos/${encodeURIComponent(d.coditem)}/pdf`, { arquivo: pdf });
      aoTrocar(r.desenho);
      avisos.sucesso(`Desenho do item ${d.coditem} salvo.`);
      aoFechar();
    } catch (falha) {
      setErro(mensagemDeErro(falha));
      setEnviando(false);
    }
  }

  return (
    <ModalFormulario titulo={`Desenho do item ${d.coditem}`} aoFechar={aoFechar} aoEnviar={() => void salvar()} enviando={enviando} erro={erro}>
      <Campo
        rotulo="Descrição do item"
        para="des-descricao"
        dica={descricaoDoMega ? 'Vem do cadastro de produtos do Mega. Para mudar, altere no Mega e clique em "Atualizar do Mega".' : undefined}
      >
        {descricaoDoMega ? (
          <div id="des-descricao" className="automatico">
            {atual.descricao}
          </div>
        ) : (
          <textarea id="des-descricao" rows={2} maxLength={300} value={descricao} onChange={(e) => setDescricao(e.target.value)} />
        )}
      </Campo>
      <p className="esp-linha-mega">
        <button type="button" className="botao botao-pequeno" onClick={() => void atualizarDoMega()} disabled={buscando || enviando}>
          {buscando ? 'Consultando o Mega…' : 'Atualizar do Mega'}
        </button>
        <span className="sub-linha">Descrição {ORIGEM[atual.origem_descricao]}</span>
      </p>
      <Campo
        rotulo="Desenho / revisão"
        para="des-codigo"
        dica='Como está no desenho, com a revisão (ex.: ABC-DE-PIN-18-22 REV 0). Sai na capa do databook e nos relatórios.'
      >
        <input id="des-codigo" type="text" maxLength={120} className="mono" value={codigo} onChange={(e) => setCodigo(e.target.value)} />
      </Campo>
      <Campo rotulo="Código do cliente" para="des-codigo-cliente" dica={DICA_CODIGO_CLIENTE}>
        <input id="des-codigo-cliente" type="text" maxLength={40} className="mono" value={codigoCliente} onChange={(e) => setCodigoCliente(e.target.value)} />
      </Campo>
      <Campo
        rotulo={atual.tem_pdf ? 'Trocar o PDF do desenho' : 'PDF do desenho'}
        para="des-pdf"
        dica={atual.tem_pdf ? `Atual: ${atual.nome_arquivo || 'desenho.pdf'}. O PDF anterior continua guardado.` : 'Ainda sem PDF.'}
      >
        <input id="des-pdf" type="file" accept="application/pdf,.pdf" onChange={(e) => setPdf(e.target.files?.[0] ?? null)} />
      </Campo>
    </ModalFormulario>
  );
}

// ---------------------------------------------------------------- janela Novo desenho

interface PropsNovo {
  megaPronto: boolean;
  aoFechar: () => void;
  aoCriar: (novo: Desenho) => void;
}

function ModalNovoDesenho({ megaPronto, aoFechar, aoCriar }: PropsNovo) {
  const avisos = useAvisos();
  const [coditem, setCoditem] = useState('');
  const [consulta, setConsulta] = useState<ConsultaMega | null>(null);
  const [buscando, setBuscando] = useState(false);
  const [descricao, setDescricao] = useState('');
  const [codigo, setCodigo] = useState('');
  const [peso, setPeso] = useState('');
  const [valor, setValor] = useState('');
  const [codigoCliente, setCodigoCliente] = useState('');
  const [pdf, setPdf] = useState<File | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const codigoLimpo = coditem.trim();
  const consultaValida = consulta !== null && consulta.coditem === codigoLimpo;

  async function buscar() {
    if (!codigoLimpo || buscando || consultaValida) return;
    setBuscando(true);
    setErro(null);
    try {
      const r = await api<ConsultaMega>(`/desenhos/mega/${encodeURIComponent(codigoLimpo)}`);
      setConsulta(r);
      if (r.encontrado && r.sugestao_codigo) setCodigo((atual) => atual || r.sugestao_codigo);
      if (r.encontrado) setCodigoCliente(r.codigo_cliente);
    } catch (falha) {
      setConsulta(null);
      setErro(mensagemDeErro(falha));
    } finally {
      setBuscando(false);
    }
  }

  async function salvar() {
    if (!codigoLimpo) return setErro('Informe o código do item.');
    if (!consultaValida) return void buscar();
    if (consulta.ja_cadastrado) return setErro(`O item ${codigoLimpo} já tem desenho cadastrado: altere na lista.`);
    if (consulta.mega && !consulta.encontrado) return setErro(`O código ${codigoLimpo} não existe no cadastro de produtos do Mega.`);
    if (!consulta.mega && !descricao.trim()) return setErro('O Mega não respondeu: digite a descrição do item.');
    setEnviando(true);
    setErro(null);
    try {
      const r = await enviarArquivos<RespostaDesenho>('/desenhos', {
        coditem: codigoLimpo,
        codigo_desenho: codigo.trim(),
        peso: peso.trim(),
        valor: valor.trim(),
        codigo_cliente: codigoCliente.trim(),
        descricao: consulta.mega ? '' : descricao.trim(),
        arquivo: pdf,
      });
      aoCriar(r.desenho);
      avisos.sucesso(r.mensagem);
      aoFechar();
    } catch (falha) {
      setErro(mensagemDeErro(falha));
      setEnviando(false);
    }
  }

  return (
    <ModalFormulario
      titulo="Novo desenho"
      aoFechar={aoFechar}
      aoEnviar={() => void salvar()}
      enviando={enviando}
      erro={erro}
      rotuloEnviar={consultaValida ? 'Cadastrar' : 'Buscar no Mega'}
    >
      {!megaPronto && (
        <Faixa tipo="alerta">A consulta ao Mega está desligada neste servidor: a descrição do item vai ser digitada.</Faixa>
      )}
      <Campo rotulo="Código do item" para="novo-coditem" obrigatorio dica="O mesmo código do produto no Mega (só números).">
        <div className="esp-linha-mega">
          <input
            id="novo-coditem"
            type="text"
            inputMode="numeric"
            className="mono"
            maxLength={20}
            value={coditem}
            onChange={(e) => setCoditem(e.target.value.replace(/\D/g, ''))}
            onBlur={() => void buscar()}
            autoFocus
          />
          <button type="button" className="botao botao-pequeno" onClick={() => void buscar()} disabled={!codigoLimpo || buscando}>
            {buscando ? 'Consultando…' : 'Buscar no Mega'}
          </button>
        </div>
      </Campo>
      {consultaValida &&
        (consulta.ja_cadastrado ? (
          <Faixa tipo="erro">O item {consulta.coditem} já tem desenho cadastrado: altere na lista.</Faixa>
        ) : consulta.encontrado ? (
          <Campo rotulo="Descrição do item (do Mega)" para="novo-descricao-mega">
            <div id="novo-descricao-mega" className="automatico">
              {consulta.descricao}
            </div>
          </Campo>
        ) : consulta.mega ? (
          <Faixa tipo="erro">O código {consulta.coditem} não existe no cadastro de produtos do Mega. Confira o código.</Faixa>
        ) : (
          <>
            <Faixa tipo="alerta">
              {consulta.motivo} Digite a descrição para cadastrar agora; depois use &quot;Atualizar do Mega&quot; na lista.
            </Faixa>
            <Campo rotulo="Descrição do item" para="novo-descricao" obrigatorio>
              <textarea id="novo-descricao" rows={2} maxLength={300} value={descricao} onChange={(e) => setDescricao(e.target.value)} />
            </Campo>
          </>
        ))}
      <Campo rotulo="Desenho / revisão" para="novo-codigo" dica="Como está no desenho, com a revisão (ex.: ABC-DE-PIN-18-22 REV 0).">
        <input id="novo-codigo" type="text" maxLength={120} className="mono" value={codigo} onChange={(e) => setCodigo(e.target.value)} />
      </Campo>
      <div className="linha-campos">
        <Campo rotulo="Peso por peça (kg)" para="novo-peso">
          <input id="novo-peso" type="text" inputMode="decimal" placeholder="0,000" value={peso} onChange={(e) => setPeso(soNumero(e.target.value))} />
        </Campo>
        <Campo rotulo="Valor por peça (R$)" para="novo-valor">
          <input id="novo-valor" type="text" inputMode="decimal" placeholder="0,00" value={valor} onChange={(e) => setValor(soNumero(e.target.value))} />
        </Campo>
      </div>
      <Campo rotulo="Código do cliente" para="novo-codigo-cliente" dica={DICA_CODIGO_CLIENTE}>
        <input id="novo-codigo-cliente" type="text" maxLength={40} className="mono" value={codigoCliente} onChange={(e) => setCodigoCliente(e.target.value)} />
      </Campo>
      <Campo rotulo="PDF do desenho" para="novo-pdf" dica="Pode anexar depois, pelo Editar da lista.">
        <input id="novo-pdf" type="file" accept="application/pdf,.pdf" onChange={(e) => setPdf(e.target.files?.[0] ?? null)} />
      </Campo>
    </ModalFormulario>
  );
}

// ---------------------------------------------------------------- seção

interface Props {
  tela: TelaEspecificacoes;
  aoMudarLista: (desenhos: Desenho[]) => void;
  recarregar: () => void;
  abrirItem: (coditem: string) => void;
}

export function SecaoDesenhos({ tela, aoMudarLista, recarregar, abrirItem }: Props) {
  const avisos = useAvisos();
  const [editando, setEditando] = useState<Desenho | null>(null);
  const [novo, setNovo] = useState(false);
  const [trazendo, setTrazendo] = useState(false);

  function trocar(desenho: Desenho) {
    aoMudarLista(tela.desenhos.map((d) => (d.coditem === desenho.coditem ? desenho : d)));
  }

  function incluir(desenho: Desenho) {
    aoMudarLista([...tela.desenhos, desenho].sort((a, b) => a.coditem.localeCompare(b.coditem)));
  }

  async function trazerDaPasta() {
    setTrazendo(true);
    try {
      const r = await api<{ mensagem: string }>('/desenhos/importar-pasta', { metodo: 'POST' });
      avisos.sucesso(r.mensagem);
      recarregar();
    } catch (falha) {
      avisos.erro(mensagemDeErro(falha));
    } finally {
      setTrazendo(false);
    }
  }

  return (
    <section className="cartao" aria-labelledby="esp-titulo-desenhos">
      <div className="cartao-topo">
        <h2 id="esp-titulo-desenhos">Desenhos cadastrados</h2>
        {tela.pode_editar && (
          <button type="button" className="botao botao-primario" onClick={() => setNovo(true)}>
            Novo desenho
          </button>
        )}
      </div>
      <p className="dica">
        A descrição e o código do cliente (o código alternativo do produto) vêm do Mega; o código do cliente sai nas etiquetas do
        lote (Gerar etiqueta e PDF do envio para líquido penetrante). Peso e valor são <strong>por peça</strong> e preenchem o envio
        para revestimento: peso líquido = peso por peça × qtd liberada, peso bruto = peso líquido + 10%, e o valor vai por peça. O
        peso também preenche a ordem de faturamento, com a mesma conta.
        {tela.pode_editar && ' Digite na tabela e tecle Enter ou clique em Salvar.'}
      </p>
      {tela.pode_editar && tela.desenhos_da_pasta > 0 && (
        <Faixa tipo="info">
          {tela.desenhos_da_pasta === 1
            ? 'Há 1 desenho na pasta do sistema antigo que ainda não está neste cadastro.'
            : `Há ${inteiro(tela.desenhos_da_pasta)} desenhos na pasta do sistema antigo que ainda não estão neste cadastro.`}{' '}
          <button type="button" className="botao botao-pequeno" onClick={() => void trazerDaPasta()} disabled={trazendo}>
            {trazendo ? 'Trazendo…' : 'Trazer para o cadastro'}
          </button>
        </Faixa>
      )}
      {tela.desenhos.length === 0 ? (
        <Vazio titulo="Nenhum desenho cadastrado." />
      ) : (
        <div className="tabela-rolagem">
          <table className="tabela esp-desenhos">
            <thead>
              <tr>
                <th scope="col">Código do item</th>
                <th scope="col">Tipo</th>
                <th scope="col">Descrição</th>
                <th scope="col">Desenho / revisão</th>
                <th scope="col">Código do cliente</th>
                <th scope="col" className="num">
                  Peso por peça (kg)
                </th>
                <th scope="col" className="num">
                  Valor por peça (R$)
                </th>
                <th scope="col">
                  <span className="so-leitor">Ações</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {tela.desenhos.map((d) => (
                <LinhaDesenho
                  key={d.coditem}
                  desenho={d}
                  podeEditar={tela.pode_editar}
                  aoTrocar={trocar}
                  aoEditar={() => setEditando(d)}
                  abrirItem={abrirItem}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editando && <ModalEditarDesenho desenho={editando} aoFechar={() => setEditando(null)} aoTrocar={trocar} />}
      {novo && <ModalNovoDesenho megaPronto={tela.mega.pronto} aoFechar={() => setNovo(false)} aoCriar={incluir} />}
    </section>
  );
}
