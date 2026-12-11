import type { TipoLote } from '../../lib/tipos';

/** O que sai na etiqueta, na ordem. Os mesmos campos da etiqueta do PDF do envio. */
export interface DadosEtiqueta {
  cliente: string;
  /** "Lote Trat. Térmico": o número do lote (sem ele, o da OP). */
  lote_tt: string;
  qtd_lote: string;
  cod_item: string;
  produto: string;
  /** Código do item no cliente (código alternativo no Mega): sai escrito e em código de barras. */
  codigo_cliente: string;
  material: string;
  ensaio: string;
}

export interface Processo {
  chave: string;
  nome: string;
  /** Texto do campo ENSAIO quando o processo é escolhido. */
  ensaio: string;
  /** Processo de prestador externo: o cliente não sai na etiqueta. */
  sem_cliente: boolean;
}

export interface LoteEtiqueta {
  id: number;
  op: string;
  numero: string;
  tipo: TipoLote;
  qtd: number;
  etapa_atual: string;
  /** Chave do processo em que o lote está; vazio quando já foi concluído. */
  processo: string;
  processos: Processo[];
  etiqueta: Omit<DadosEtiqueta, 'ensaio'>;
}

export interface RespostaEtiquetas {
  total: number;
  itens: LoteEtiqueta[];
  largura_mm: number;
  altura_mm: number;
}
