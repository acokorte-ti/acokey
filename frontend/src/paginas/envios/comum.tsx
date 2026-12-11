/* Peças comuns às telas de envio a prestador (e reaproveitadas pela ordem de faturamento). */
import { useState, type ReactNode } from 'react';
import { Campo } from '../../componentes/Campo';
import { ModalFormulario } from '../../componentes/Modal';
import { mensagemDeErro } from '../../lib/api';
import type { EspecificacaoTipo, Natureza, StatusEnvio } from './tipos';

const STATUS: Record<StatusEnvio, { rotulo: string; classe: string }> = {
  enviado: { rotulo: 'Enviado', classe: 'selo-alerta' },
  retornado: { rotulo: 'Retornado', classe: 'selo-ok' },
  cancelado: { rotulo: 'Cancelado', classe: 'selo-inativo' },
};

export function SeloStatusEnvio({ status }: { status: StatusEnvio }) {
  const aparencia = STATUS[status] ?? { rotulo: status, classe: '' };
  return <span className={`selo ${aparencia.classe}`}>{aparencia.rotulo}</span>;
}

/** "Há 12 dias" em vermelho quando passou do limite sem retorno. */
export function SeloDias({ dias, alerta }: { dias: number; alerta: boolean }) {
  if (!dias) return null;
  return (
    <span className={`env-dias ${alerta ? 'env-dias-alerta' : ''}`} title={alerta ? 'Enviado há muitos dias sem retorno' : undefined}>
      {dias} {dias === 1 ? 'dia' : 'dias'}
    </span>
  );
}

/** Aviso colorido do que sai da fábrica: azul (só CPs), verde (laboratório vem à fábrica), laranja (peças saem). */
export function NotaNatureza({ natureza }: { natureza: Natureza }) {
  return (
    <p className={`env-natureza env-natureza-${natureza.classe}`} role="note">
      <strong>Natureza do envio:</strong> {natureza.texto}
    </p>
  );
}

function ColunaEspecificacao({ titulo, classe, norma, linhas }: { titulo: string; classe: string; norma: string; linhas: [string, string][] }) {
  if (!linhas.length) return null;
  return (
    <div className={`env-spec-coluna ${classe}`}>
      <div className="env-spec-titulo">{titulo}</div>
      <div className="env-spec-norma">
        Norma de execução: <strong>{norma}</strong>
      </div>
      <dl>
        {linhas.map(([rotulo, valor]) => (
          <div key={rotulo} className="env-spec-linha">
            <dt>{rotulo}:</dt>
            <dd>{valor}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

/** Especificação aplicável, por tipo de peça, com Tração (azul) e Charpy (vermelho) lado a lado. */
export function QuadroEspecificacao({
  especificacao,
  normaCodigo,
  clienteCurto,
  titulo = 'Especificação aplicável',
  apoio,
}: {
  especificacao: EspecificacaoTipo[];
  normaCodigo: string;
  clienteCurto?: string;
  titulo?: string;
  apoio?: ReactNode;
}) {
  const referencia = [normaCodigo, clienteCurto].filter(Boolean).join(' · ');
  return (
    <section className="env-spec" aria-label={titulo}>
      <h3>
        {titulo}
        {referencia && <span className="env-spec-ref"> (Norma: {referencia})</span>}
      </h3>
      {apoio && <p className="dica">{apoio}</p>}
      {especificacao.map((sp) => (
        <div key={sp.tipo} className="env-spec-tipo">
          <div className="env-spec-cab">
            <strong>Tipo {sp.tipo}</strong> · <span>Material: {sp.material}</span>
          </div>
          {sp.vazio || (!sp.tracao.length && !sp.charpy.length) ? (
            <p className="env-spec-vazio">Nenhuma especificação cadastrada para este tipo.</p>
          ) : (
            <div className="env-spec-colunas">
              <ColunaEspecificacao titulo="TRAÇÃO" classe="env-spec-tracao" norma="ASTM A370" linhas={sp.tracao} />
              <ColunaEspecificacao titulo="IMPACTO CHARPY" classe="env-spec-charpy" norma="ASTM E23" linhas={sp.charpy} />
            </div>
          )}
        </div>
      ))}
    </section>
  );
}

// ---------------------------------------------------------------- números digitados

/** Inteiro digitado; vazio ou inválido vale 0. */
export function inteiroDe(texto: string | number | null | undefined): number {
  const valor = Number.parseInt(String(texto ?? '').trim(), 10);
  return Number.isFinite(valor) && valor > 0 ? valor : 0;
}

/** Número com vírgula ou ponto ("12,5"); vazio ou inválido vale 0. */
export function decimalDe(texto: string | number | null | undefined): number {
  const valor = Number.parseFloat(String(texto ?? '').trim().replace(',', '.'));
  return Number.isFinite(valor) && valor > 0 ? valor : 0;
}

/** 12.5 -> "12,50"; com gramas (peso de uma peça do cadastro de desenhos), 3 casas: 0.235 -> "0,235". */
export function pesoBr(valor: number): string {
  const tres = valor.toFixed(3);
  return (tres.endsWith('0') ? valor.toFixed(2) : tres).replace('.', ',');
}

/** 1234.5 -> "R$ 1.234,50"; zero ou vazio vira "—". */
export function moedaBr(valor: number | null | undefined): string {
  if (!valor) return '—';
  return `R$ ${valor.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

/** Valor guardado (número) para o campo de texto: 0 vira vazio, 12.5 vira "12,50". */
export function textoDoValor(valor: number | null | undefined): string {
  return valor ? valor.toFixed(2).replace('.', ',') : '';
}

/** Valor guardado (número) para mostrar no campo de texto: 0 vira vazio, 12.5 vira "12,5". */
export function textoDoPeso(valor: number | null | undefined): string {
  return valor ? String(valor).replace('.', ',') : '';
}

// ---------------------------------------------------------------- pesos pelo cadastro de desenhos (envio para revestimento e OF)

/** Acréscimo sobre o peso líquido no peso bruto (pedido de 04/12/2026). */
const ACRESCIMO_BRUTO = 0.1;

/** Peso em kg com 3 casas, sem o erro da conta em ponto flutuante (0,235 × 72 = 16,92). */
function kg(valor: number): string {
  return textoDoPeso(Math.round(valor * 1000) / 1000);
}

/** Peso líquido = peso de uma peça (cadastro de desenhos) × quantidade.
 * null = o item não tem peso no cadastro: fica o que foi digitado. */
export function pesoLiquido(pesoItem: number | null, qtd: number): string | null {
  if (!pesoItem) return null;
  return qtd ? kg(pesoItem * qtd) : '';
}

/** Peso bruto = peso líquido + 10%. */
export function pesoBruto(liquido: string): string {
  const liq = decimalDe(liquido);
  return liq ? kg(liq * (1 + ACRESCIMO_BRUTO)) : '';
}

// ---------------------------------------------------------------- confirmação com motivo

interface PropsModalMotivo {
  titulo: string;
  children?: ReactNode;
  rotulo?: string;
  /** Ajuda abaixo do campo (padrão: fica na auditoria) e exemplo dentro dele. */
  dica?: string;
  exemplo?: string;
  rotuloConfirmar: string;
  perigo?: boolean;
  aoFechar: () => void;
  /** Grava; se der erro, a mensagem aparece na janela. */
  aoConfirmar: (motivo: string) => Promise<void>;
}

/** Ação que exige motivo escrito (cancelar, remover foto): fica na auditoria, com o usuário. */
export function ModalMotivo({
  titulo,
  children,
  rotulo = 'Motivo',
  dica = 'Fica registrado na auditoria, com o seu usuário.',
  exemplo,
  rotuloConfirmar,
  perigo = false,
  aoFechar,
  aoConfirmar,
}: PropsModalMotivo) {
  const [motivo, setMotivo] = useState('');
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  async function confirmar() {
    if (motivo.trim().length < 5) {
      setErro(`Escreva o ${rotulo.toLowerCase()} (pelo menos 5 letras).`);
      document.getElementById('env-motivo')?.focus();
      return;
    }
    setErro(null);
    setEnviando(true);
    try {
      await aoConfirmar(motivo.trim());
    } catch (falha) {
      setErro(mensagemDeErro(falha));
      setEnviando(false);
    }
  }

  return (
    <ModalFormulario
      titulo={titulo}
      aoFechar={aoFechar}
      aoEnviar={() => void confirmar()}
      enviando={enviando}
      erro={erro}
      rotuloEnviar={rotuloConfirmar}
      perigo={perigo}
    >
      {children}
      <Campo rotulo={rotulo} para="env-motivo" obrigatorio dica={dica}>
        <textarea
          id="env-motivo"
          rows={3}
          maxLength={2000}
          required
          autoFocus
          placeholder={exemplo}
          value={motivo}
          onChange={(e) => setMotivo(e.target.value)}
        />
      </Campo>
    </ModalFormulario>
  );
}
