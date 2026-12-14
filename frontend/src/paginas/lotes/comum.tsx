/** Peças usadas pela página do lote e pela página da etapa. */
import { useState } from 'react';
import { Campo } from '../../componentes/Campo';
import { ModalFormulario } from '../../componentes/Modal';
import { api, mensagemDeErro } from '../../lib/api';
import { useAvisos } from '../../lib/avisos';
import { useSessao } from '../../lib/sessao';
import type { AnexoEtapa } from '../../lib/tipos';

/** Registrar, anexar, aprovar por documento, avançar e importar: Qualidade, PCP ou Produção (o backend confere de novo). */
export function usePodeRegistrar(): boolean {
  const { pode } = useSessao();
  return pode.qualidade || pode.pcp || pode.producaoTT || pode.producaoUsinagem;
}

/** Nome de quem vale para todos os ensaios da etapa (anexo sem ensaio, ex.: laudo único de tração + Charpy). */
export const TODOS_OS_ENSAIOS = 'Todos os ensaios';

/** Passa o documento para outro ensaio da etapa (ex.: laudo de Charpy anexado em Tração). O ensaio decide a seção do databook. */
export function ModalTrocarEnsaio({
  anexo,
  ensaios,
  aoFechar,
  aoTrocar,
}: {
  anexo: AnexoEtapa;
  ensaios: { sub: string; nome: string }[];
  aoFechar: () => void;
  aoTrocar: () => void;
}) {
  const avisos = useAvisos();
  const opcoes = [...ensaios, { sub: '', nome: `${TODOS_OS_ENSAIOS} (laudo único)` }];
  const [sub, setSub] = useState(() => opcoes.find((o) => o.sub !== anexo.sub)?.sub ?? '');
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  async function trocar() {
    if (sub === anexo.sub) {
      setErro('Escolha um ensaio diferente do atual.');
      return;
    }
    setEnviando(true);
    setErro(null);
    try {
      await api(`/anexos/${anexo.id}/ensaio`, { metodo: 'POST', corpo: { sub } });
      avisos.sucesso(`"${anexo.nome}" passou para ${sub ? opcoes.find((o) => o.sub === sub)?.nome : TODOS_OS_ENSAIOS}.`);
      aoTrocar();
    } catch (e) {
      setErro(mensagemDeErro(e));
      setEnviando(false);
    }
  }

  return (
    <ModalFormulario titulo="Trocar ensaio do documento" aoFechar={aoFechar} aoEnviar={trocar} enviando={enviando} erro={erro} rotuloEnviar="Trocar ensaio">
      <p>
        Em que ensaio fica <strong>{anexo.nome}</strong>? O ensaio decide em que seção do databook o documento entra. O databook já gerado não
        muda: depois, gere uma revisão nova.
      </p>
      <fieldset className="lt-ensaios" disabled={enviando}>
        <legend className="so-leitor">Ensaio</legend>
        {opcoes.map((o) => (
          <label key={o.sub || 'todos'}>
            <input type="radio" name="trocar-ensaio" value={o.sub} checked={sub === o.sub} onChange={() => setSub(o.sub)} />
            {o.nome}
            {o.sub === anexo.sub && ' (atual)'}
          </label>
        ))}
      </fieldset>
    </ModalFormulario>
  );
}

/** Remover anexo pede o motivo: nada é apagado, o anexo só sai da etapa e do databook. */
export function ModalRemoverAnexo({ anexo, aoFechar, aoRemover }: { anexo: AnexoEtapa; aoFechar: () => void; aoRemover: () => void }) {
  const avisos = useAvisos();
  const [motivo, setMotivo] = useState('');
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  async function remover() {
    if (motivo.trim().length < 3) {
      setErro('Escreva o motivo da remoção.');
      return;
    }
    setEnviando(true);
    setErro(null);
    try {
      await api(`/anexos/${anexo.id}/remover`, { metodo: 'POST', corpo: { motivo: motivo.trim() } });
      avisos.sucesso(`Anexo "${anexo.nome}" removido.`);
      aoRemover();
    } catch (e) {
      setErro(mensagemDeErro(e));
      setEnviando(false);
    }
  }

  return (
    <ModalFormulario titulo="Remover anexo" aoFechar={aoFechar} aoEnviar={remover} enviando={enviando} erro={erro} rotuloEnviar="Remover" perigo>
      <p>
        Remover <strong>{anexo.nome}</strong>? Ele sai da etapa e do databook, mas o arquivo continua guardado no sistema, com o seu nome e o motivo.
      </p>
      <Campo rotulo="Motivo" para="remover-motivo" obrigatorio dica="Ex.: arquivo da OP errada, versão sem assinatura.">
        <input id="remover-motivo" type="text" value={motivo} onChange={(e) => setMotivo(e.target.value)} maxLength={1000} />
      </Campo>
    </ModalFormulario>
  );
}
