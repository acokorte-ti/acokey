/* A etiqueta em si, em milímetros: a prévia da tela e a impressão são o mesmo desenho. */
import { useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { codigoDeBarras, type CodigoDeBarras } from './codigoBarras';
import type { DadosEtiqueta } from './tipos';

export interface Tamanho {
  largura: number;
  altura: number;
}

/** Paisagem: o texto corre no lado maior da etiqueta. Retrato: a etiqueta fica em pé, o texto corre no lado menor. */
export type Orientacao = 'paisagem' | 'retrato';

interface Props extends Tamanho {
  dados: DadosEtiqueta;
  orientacao: Orientacao;
  /** Quantas etiquetas iguais saem (uma por página). */
  quantidade: number;
}

/**
 * A etiqueta como é lida, a partir do papel (largura × altura como sai da impressora) e da orientação. Quando a
 * orientação não bate com o formato do papel, a impressão gira o texto 90° dentro do mesmo papel.
 */
export function etiquetaLida({ largura, altura }: Tamanho, orientacao: Orientacao): Tamanho & { girar: boolean } {
  const maior = Math.max(largura, altura);
  const menor = Math.min(largura, altura);
  const lida = orientacao === 'paisagem' ? { largura: maior, altura: menor } : { largura: menor, altura: maior };
  return { ...lida, girar: lida.largura !== largura };
}

/** Letra menor que isso (em mm) não se lê no chão de fábrica: a tela avisa. */
const FONTE_MINIMA = 1.8;
const FONTE_MAXIMA = 8;
/** Folga para o navegador quebrar a linha um pouco diferente na impressão. */
const FOLGA = 0.97;
/** Larguras da barra mais fina, em mm, da melhor para a mínima: 3 e 2 pontos da ZT230 (8 pontos por mm). */
const MODULOS = [0.375, 0.25];
/** Margem interna da etiqueta dos dois lados, em mm (etiquetas.css). */
const MARGENS = 6;

interface Barras {
  codigo: CodigoDeBarras;
  largura: number;
  altura: number;
}

/** Barras do código do cliente com a maior largura que cabe na etiqueta, ou por que não dá para imprimir. */
function barrasDe(texto: string, { largura, altura }: Tamanho): { barras: Barras | null; problema: string } {
  if (!texto) return { barras: null, problema: '' };
  const codigo = codigoDeBarras(texto);
  if (!codigo) return { barras: null, problema: 'O código de barras não aceita letra com acento: confira o Código do Cliente.' };
  const modulo = MODULOS.find((mm) => codigo.modulos * mm <= largura - MARGENS);
  if (!modulo) return { barras: null, problema: 'O código de barras não cabe nesta largura de etiqueta.' };
  return { barras: { codigo, largura: codigo.modulos * modulo, altura: Math.min(12, Math.max(5, altura * 0.18)) }, problema: '' };
}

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
    [['Código do Cliente', dados.codigo_cliente]],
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

function DesenhoBarras({ barras: { codigo, largura, altura } }: { barras: Barras }) {
  return (
    <svg
      className="etq-barras"
      style={{ width: `${largura}mm`, height: `${altura}mm` }}
      viewBox={`0 0 ${codigo.modulos} 1`}
      preserveAspectRatio="none"
      shapeRendering="crispEdges"
      role="img"
      aria-label="Código de barras do código do cliente"
    >
      <path d={codigo.barras.map((b) => `M${b.inicio} 0h${b.largura}v1h-${b.largura}z`).join('')} />
    </svg>
  );
}

function Miolo({ dados, barras }: { dados: DadosEtiqueta; barras: Barras | null }) {
  return (
    <div className="etq-miolo">
      <img className="etq-logo" src="/logo-acokorte.png" alt="AçoKorte" />
      <Linhas dados={dados} />
      {barras && <DesenhoBarras barras={barras} />}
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

/**
 * Prévia em tamanho real na tela (de pé, como se lê) e, escondidas, as páginas que vão para a impressora: uma página no
 * tamanho do papel, com o texto girado 90° quando a orientação pede.
 */
export function EtiquetaZebra({ dados, largura, altura, orientacao, quantidade }: Props) {
  const lida = etiquetaLida({ largura, altura }, orientacao);
  const { caixa, mm, coube } = useLetraQueCabe(dados, lida);
  const { barras, problema } = barrasDe(dados.codigo_cliente.trim(), lida);

  // Enquanto esta tela está aberta, a impressão do navegador sai só com a etiqueta
  useLayoutEffect(() => {
    document.body.classList.add('etq-imprimindo');
    return () => document.body.classList.remove('etq-imprimindo');
  }, []);

  const estilo = { width: `${lida.largura}mm`, height: `${lida.altura}mm`, fontSize: `${mm}mm` };
  // Girada 90° no sentido do relógio a partir do canto de cima, e empurrada de volta para dentro do papel
  const naPagina = lida.girar ? { ...estilo, transformOrigin: '0 0', transform: `translateX(${largura}mm) rotate(90deg)` } : estilo;
  return (
    <>
      <div className="etq-moldura">
        <div ref={caixa} className="etq-etiqueta" style={estilo}>
          <Miolo dados={dados} barras={barras} />
        </div>
      </div>
      {!coube && (
        <p className="texto-alerta" role="status">
          As informações não cabem neste tamanho de etiqueta. Encurte os textos ou aumente o tamanho.
        </p>
      )}
      {problema && (
        <p className="texto-alerta" role="status">
          {problema}
        </p>
      )}
      {lida.girar && (
        <p className="dica">
          No papel de {largura} × {altura} mm, a impressora gira o texto 90° para a etiqueta ficar {orientacao === 'retrato' ? 'em pé' : 'deitada'}.
        </p>
      )}
      {createPortal(
        <div className="etq-impressao" aria-hidden="true">
          <style>{`@page { size: ${largura}mm ${altura}mm; margin: 0; }`}</style>
          {Array.from({ length: quantidade }, (_, i) => (
            <div key={i} className="etq-pagina" style={{ width: `${largura}mm`, height: `${altura}mm` }}>
              <div className="etq-etiqueta" style={naPagina}>
                <Miolo dados={dados} barras={barras} />
              </div>
            </div>
          ))}
        </div>,
        document.body,
      )}
    </>
  );
}
