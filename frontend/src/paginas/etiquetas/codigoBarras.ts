/*
 * Código de barras Code 128 (conjunto B: letras, números e os sinais do teclado), lido por qualquer leitor.
 * Aqui só a conta: quais módulos (a menor unidade de largura) são barra. Quem desenha é a EtiquetaZebra.
 */

/** Larguras barra/espaço/barra/... de cada símbolo, pelo valor dele: 0 a 95 são os caracteres, 104 o início B, 106 o fim. */
const SIMBOLOS = `
  212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231
  113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211
  212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 112133 112331 132131
  113123 113321 133121 313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111
  314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211
  241211 221114 413111 241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141
  214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 211214
  211232 2331112
`.trim().split(/\s+/);
const INICIO_B = 104;
const FIM = 106;
/** Espaço em branco obrigatório de cada lado, em módulos. */
const MARGEM = 10;

export interface CodigoDeBarras {
  /** Largura total, em módulos, com a margem em branco dos dois lados. */
  modulos: number;
  barras: { inicio: number; largura: number }[];
}

/** null = texto vazio ou com algum caractere que o código de barras não aceita (ex.: letra com acento). */
export function codigoDeBarras(texto: string): CodigoDeBarras | null {
  if (!/^[ -~]+$/.test(texto)) return null;
  const valores = [...texto].map((letra) => letra.charCodeAt(0) - 32);
  const verificador = valores.reduce((soma, valor, i) => soma + valor * (i + 1), INICIO_B) % 103;
  const barras: CodigoDeBarras['barras'] = [];
  let posicao = MARGEM;
  for (const simbolo of [INICIO_B, ...valores, verificador, FIM]) {
    [...(SIMBOLOS[simbolo] ?? '')].forEach((digito, i) => {
      const largura = Number(digito);
      if (i % 2 === 0) barras.push({ inicio: posicao, largura });
      posicao += largura;
    });
  }
  return { modulos: posicao + MARGEM, barras };
}
