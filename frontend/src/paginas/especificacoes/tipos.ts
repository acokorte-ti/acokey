/** Formatos da API de especificações (backend/app/api_especificacoes.py). */
import type { TipoLote } from '../../lib/tipos';

/** Limites por tipo. Números vêm como texto com ponto ("39.5"); vazio = não cadastrado (nunca um valor inventado). */
export interface EspecificacaoTipo {
  tipo: TipoLote;
  cadastrada: boolean;
  dureza_min: string;
  dureza_max: string;
  tr_le_min: string;
  tr_le_max: string;
  tr_lr_min: string;
  tr_lr_max: string;
  tr_al_min: string;
  tr_ra_min: string;
  ch_temp: string;
  ch_med_min: string;
  ch_ind_min: string;
  ch_dim_cp: string;
}

export type CampoEspecificacao = Exclude<keyof EspecificacaoTipo, 'tipo' | 'cadastrada'>;

/** Desenho cadastrado do item (backend/app/api_desenhos.py). */
export interface Desenho {
  coditem: string;
  /** Descrição do cadastro de produtos do Mega (ou digitada / do nome do arquivo antigo, ver origem_descricao). */
  descricao: string;
  origem_descricao: 'mega' | 'manual' | 'pasta';
  descricao_lida_em: string | null;
  /** Código do desenho com a revisão, como digitado ("ABC-DE-PIN-18-22 REV 0"): vai na capa do databook. */
  codigo_desenho: string;
  /** PIN, BOX, ARK ou "" (detectado pela descrição ou pelo código do desenho). */
  classificacao: TipoLote | '';
  tem_pdf: boolean;
  nome_arquivo: string;
  /** Por peça, com ponto ("0.235"); vazio = não cadastrado. */
  peso: string;
  valor: string;
  /** Código do item no cliente (código alternativo do produto no Mega): sai nas etiquetas do lote. */
  codigo_cliente: string;
  n_cotas: number;
  alterado_em: string | null;
  alterado_por: string;
}

/** GET /desenhos/mega/{coditem}: a descrição do item no Mega (ou por que não deu para ler). */
export interface ConsultaMega {
  coditem: string;
  ja_cadastrado: boolean;
  mega: boolean;
  motivo: string;
  encontrado: boolean;
  descricao: string;
  sugestao_codigo: string;
  codigo_cliente: string;
}

/** POST/PUT /desenhos... */
export interface RespostaDesenho {
  mensagem: string;
  desenho: Desenho;
}

export interface ItemComCotas {
  coditem: string;
  n_cotas: number;
  descricao: string;
}

/** GET /especificacoes */
export interface TelaEspecificacoes {
  tipos: EspecificacaoTipo[];
  desenhos: Desenho[];
  /** PDFs da pasta do sistema antigo que ainda não estão no cadastro. */
  desenhos_da_pasta: number;
  mega: { pronto: boolean; motivo: string };
  itens: ItemComCotas[];
  pode_editar: boolean;
}

/** Cota dimensional: texto, exatamente como foi cadastrado. */
export interface Cota {
  id?: number;
  descricao: string;
  nominal: string;
  tol_min: string;
  tol_max: string;
}

/** GET /especificacoes/cotas/{coditem} */
export interface CotasDoItem {
  coditem: string;
  desenho: { descricao: string; classificacao: TipoLote | '' } | null;
  cotas: Cota[];
}

/** PUT /especificacoes/cotas */
export interface RespostaCotas {
  mensagem: string;
  coditem: string;
  cotas: Cota[];
}

/** PUT /especificacoes/tipos/{tipo} */
export interface RespostaTipo {
  mensagem: string;
  tipo: EspecificacaoTipo;
}
