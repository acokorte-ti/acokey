/* A etiqueta em si, em milímetros: a prévia da tela e a impressão são o mesmo desenho. */
import { useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import type { DadosEtiqueta } from './tipos';

export interface Tamanho {
  largura: number;
  altura: number;
}

interface Props extends Tamanho {
  dados: DadosEtiqueta;
  /** Quantas etiquetas iguais saem (uma por página). */
  quantidade: number;
}

/** Letra menor que isso (em mm) não se lê no chão de fábrica: a tela avisa. */
const FONTE_MINIMA = 1.8;
const FONTE_MAXIMA = 8;
/** Folga para o navegador quebrar a linha um pouco diferente na impressão. */
const FOLGA = 0.97;

function Campo({ rotulo, valor }: { rotulo: string; valor: string }) {
  return (
    <span>
      {rotulo}: <strong>{valor}</strong>
    </span>
  );
}

/** Campo em branco não sai na etiqueta. */
function Linhas({ dados }: { dados: DadosEtiqueta }) {
  const linhas: [string, string][][] = [
    [['Cliente', dados.cliente]],
    [['Lote Trat. Térmico', dados.lote_tt]],
    [
      ['Qde. Lote', dados.qtd_lote],
      ['Cód. Item', dados.cod_item],
    ],
    [['Produto', dados.produto]],
    [['Material Item', dados.material_item]],
    [['MATERIAL', dados.material]],
    [['ENSAIO', dados.ensaio]],
  ];
  return (
    <>
      {linhas.map((linha) => {
        const comValor = linha.filter(([, valor]) => valor.trim() !== '');
        if (comValor.length === 0) return null;
        return (
          <div key={linha[0]?.[0]} className="etq-linha">
            {comValor.map(([rotulo, valor]) => (
              <Campo key={rotulo} rotulo={rotulo} valor={valor.trim()} />
            ))}
          </div>
        );
      })}
    </>
  );
}

function Miolo({ dados }: { dados: DadosEtiqueta }) {
  return (
    <div className="etq-miolo">
      <img className="etq-logo" src="/logo-acokorte.png" alt="AçoKorte" />
      <Linhas dados={dados} />
    </div>
  );
}

/** Maior letra (em mm) com que tudo cabe na etiqueta, e se a menor delas coube. */
function useLetraQueCabe(dados: DadosEtiqueta, { largura, altura }: Tamanho) {
  const caixa = useRef<HTMLDivElement>(null);
  const [letra, setLetra] = useState({ mm: FONTE_MINIMA, coube: true });
  const texto = JSON.stringify(dados);

  useLayoutEffect(() => {
    const alvo = caixa.current;
    const miolo = alvo?.firstElementChild as HTMLElement | null | undefined;
    if (!alvo || !miolo) return;
    const estilo = getComputedStyle(alvo);
    const alturaUtil = alvo.clientHeight - parseFloat(estilo.paddingTop) - parseFloat(estilo.paddingBottom);
    const cabe = (mm: number) => {
      alvo.style.fontSize = `${mm}mm`;
      return miolo.offsetHeight <= alturaUtil && miolo.scrollWidth <= miolo.clientWidth;
    };
    let menor = FONTE_MINIMA;
    let maior = FONTE_MAXIMA;
    const coube = cabe(menor);
    if (coube) {
      for (let i = 0; i < 12; i += 1) {
        const meio = (menor + maior) / 2;
        if (cabe(meio)) menor = meio;
        else maior = meio;
      }
    }
    const mm = Number((menor * FOLGA).toFixed(3));
    alvo.style.fontSize = `${mm}mm`;
    setLetra((atual) => (atual.mm === mm && atual.coube === coube ? atual : { mm, coube }));
  }, [texto, largura, altura]);

  return { caixa, ...letra };
}

/** Prévia em tamanho real na tela e, escondidas, as páginas que vão para a impressora. */
export function EtiquetaZebra({ dados, largura, altura, quantidade }: Props) {
  const { caixa, mm, coube } = useLetraQueCabe(dados, { largura, altura });

  // Enquanto esta tela está aberta, a impressão do navegador sai só com a etiqueta
  useLayoutEffect(() => {
    document.body.classList.add('etq-imprimindo');
    return () => document.body.classList.remove('etq-imprimindo');
  }, []);

  const estilo = { width: `${largura}mm`, height: `${altura}mm`, fontSize: `${mm}mm` };
  return (
    <>
      <div className="etq-moldura">
        <div ref={caixa} className="etq-etiqueta" style={estilo}>
          <Miolo dados={dados} />
        </div>
      </div>
      {!coube && (
        <p className="texto-alerta" role="status">
          As informações não cabem neste tamanho de etiqueta. Encurte os textos ou aumente o tamanho.
        </p>
      )}
      {createPortal(
        <div className="etq-impressao" aria-hidden="true">
          <style>{`@page { size: ${largura}mm ${altura}mm; margin: 0; }`}</style>
          {Array.from({ length: quantidade }, (_, i) => (
            <div key={i} className="etq-etiqueta" style={estilo}>
              <Miolo dados={dados} />
            </div>
          ))}
        </div>,
        document.body,
      )}
    </>
  );
}
