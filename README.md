# AçoKey Q — Controle de lotes de fabricação (Qualidade, AçoKorte)

Sistema da Qualidade para acompanhar os lotes de chavetas PIN, BOX e ARK pelas 11 etapas de fabricação
(recebimento de matéria-prima até embalagem), com registro de cada aprovação, anexos, não conformidades
e trilha de auditoria. Reescrita, no padrão dos sistemas internos, do sistema que o Gerente da Qualidade
montou em Flask. O sistema antigo fica em `legado/` **só na máquina de desenvolvimento**: ele não vai para o
repositório, porque tem dados reais e informações do cliente.

**Este repositório é público. Dados reais nunca entram nele** (banco, anexos, planilhas, PDFs, assinaturas,
nomes do cliente e de funcionários). Ver `.gitignore` e o aviso no topo do `CLAUDE.md`.

## Estado da reescrita

| Fase | O que entra | Situação |
|---|---|---|
| 1. Base | Login, sessões, CSRF, usuários e permissões, auditoria, modelo de dados completo, carga do sistema antigo | **pronta** |
| 2. Lote e etapas | Novo/editar/cancelar lote, formulários de cada etapa (verde/vermelho ao vivo pela especificação), aprovação por documento, anexos e fotos, avanço, importação em massa, PDF do registro, NC automática | **pronta** |
| 3. Qualidade | Não conformidades (4 disposições, correção de dureza), especificações, cadastro de desenhos (descrição do Mega, PDF, peso e valor por peça), verificação dimensional RIP-33A | **pronta** |
| 4. Relatórios e databook | Dureza RIP-35, Tratamento Térmico (por carga), Visual, databook (capa, índice, anexos), conferência, controle "Enviado-DB" | **pronta** |
| 5. Demais módulos | Matéria-prima (carimbo e propagação), cadastros, ordens de produção (importação da planilha), parâmetros, assinaturas, cargas de TT, envios a prestador (PDF e modelo do laboratório), ordem de faturamento, início, painel com alertas, dashboard, Gantt, KPIs, indicadores, busca (Ctrl+K), exportações Excel | **pronta** |
| 6. Mega | Busca das OPs (com pedido, PO e notas de saída), das entradas de peças fundidas e da descrição do item no cadastro de desenhos | **pronta** (ligada na produção) |
| 7. Visita guiada e manual | Tutorial por tela (o antigo tinha 25) e manual do usuário | a fazer |
| 8. Virada | Homologação no system-lab, carga final dos dados reais, desligamento do notebook | a fazer |

Até a virada, o sistema antigo continua em uso no notebook da Qualidade. A carga pode ser repetida (com o banco
novo vazio) quantas vezes for preciso.

## Arquitetura

```
navegador ──HTTPS──> nginx do servidor (certificado, lista de IPs da empresa)
                        └─> 127.0.0.1:8093  contêiner web (nginx: site + /api)
                                               └─> contêiner api (FastAPI, Python 3.12)
                                                      ├─> contêiner db (PostgreSQL 16, sem porta exposta)
                                                      └─> volume "arquivos" (anexos, certificados, fotos, assinaturas)
```

| Pasta | Conteúdo |
|---|---|
| `backend/app/` | API: `api_*.py` (rotas), `models.py` (tabelas), `fluxo.py` (regras das etapas, funções puras), `estado.py` (lê o estado dos lotes), `carga.py` (importa o sistema antigo), `seguranca.py`, `admin.py` (socorro pela linha de comando) |
| `backend/alembic/` | Migrações do banco (rodam sozinhas quando a API sobe) |
| `backend/tests/` | pytest, em SQLite temporário (no CI também em PostgreSQL) |
| `frontend/` | Telas (React + TypeScript + Vite) |
| `deploy/` | Dockerfile do site, nginx, backup |
| `legado/` | Sistema antigo (Flask), com seus dados. **Só na máquina local, fora do Git** |

### O que mudou em relação ao sistema antigo

| Antes (Flask) | Agora |
|---|---|
| SQLite, colunas quase todas texto, sem chave estrangeira, `ALTER TABLE` a cada requisição | PostgreSQL, colunas tipadas, chaves estrangeiras e restrições de status, migrações Alembic |
| Usuários, OPs, equipamentos, prestadores e fornecedores em planilhas Excel lidas a cada requisição | Tabelas no banco (`usuarios`, `ordens_producao`, `equipamentos`, `prestadores`, `fornecedores_mp`) |
| Caminho absoluto do Windows gravado em cada anexo (`C:\...\data\lotes\...`) | Caminho relativo à pasta de arquivos (volume), servido só de dentro dela |
| Sem CSRF; escape de HTML dependente do nome do template | Token CSRF em toda gravação; React escapa por padrão; CSP no nginx |
| Metade das rotas só exigia estar logado (qualquer um alterava a especificação) | Toda rota declara a permissão (`exigir(...)`) e tem teste |
| Senha administrativa única compartilhada (`SENHA_EDICAO`) | Perfil de administrador por usuário; "pode aprovar" continua separado |
| Senhas pbkdf2/scrypt, algumas em texto puro, cópias da planilha com os hashes | Argon2id; ninguém traz senha do sistema antigo (todos recebem provisória) |
| Sessão sem validade; responsável digitado à mão | Sessão no banco com validade e teto; o registro guarda também o usuário logado |
| Notebook com `.bat`, tarefa agendada e watchdog | Docker no system-lab, `restart: unless-stopped`, backup cifrado |

### Segurança

Senhas com Argon2id; sessão em cookie `__Host-` HttpOnly/Secure/SameSite=Strict, guardada no banco, com
validade de 12 h renovada no uso e teto de 7 dias; token CSRF em toda gravação; bloqueio após 5 tentativas
de login; permissões por módulo (Qualidade, PCP, Produção – TT, Produção – Usinagem, Cadastros), administrador
e "pode aprovar"; auditoria de todas as alterações; nada é apagado (inativa-se, anula-se ou cancela-se);
contêineres sem privilégios, API com sistema de arquivos só de leitura e banco sem porta exposta; CSP e
demais cabeçalhos no nginx.

## Desenvolvimento (Windows)

Cada bloco parte da pasta do repositório.

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\ruff check app tests
```

```powershell
cd frontend
npm install
npm run build
```

Para subir localmente, crie `backend\.env` (fica fora do Git) com:

```
APP_ENV=dev
DATABASE_URL=sqlite:///../dados_dev/acokey.db
ARQUIVOS_DIR=../dados_dev/arquivos
ADMIN_SENHA_INICIAL=<uma senha só para o primeiro acesso: o sistema obriga a trocar>
```

```powershell
cd backend
.venv\Scripts\alembic upgrade head
.venv\Scripts\python -m app.carga ..\legado --dados data_teste --aplicar
.venv\Scripts\uvicorn app.main:app --port 8000
```

```powershell
cd frontend
npm run dev
```

O site abre em http://localhost:5173 (o Vite repassa `/api` para a porta 8000). Entre como `admin` com a
senha do `.env`, troque a senha e, em Usuários, defina uma senha provisória para quem for testar. Com
`APP_ENV=dev`, a documentação da API fica em http://localhost:8000/api/docs. A carga com `--dados data_teste`
usa a base de **testes** do sistema antigo.

## Carga do sistema antigo

`python -m app.carga <pasta do sistema antigo>` lê o `data/sistema.db` (só leitura), as planilhas e as pastas
de arquivos e mostra um relatório; com `--aplicar`, grava. Só roda com o banco novo sem lotes, sem
matéria-prima e sem OPs. Mantém os ids (o lote 7 continua lote 7) e copia os arquivos para a pasta nova com
caminho relativo.

- **Senhas não são migradas.** Todos os usuários entram sem senha utilizável e com troca obrigatória; o
  administrador define uma provisória para cada um na tela Usuários.
- **Só vira administrador quem for indicado com `--admin LOGIN`** (o login novo). O relatório avisa quem
  tinha o módulo Cadastros no sistema antigo (lá ele também cadastrava usuários) e não foi indicado.
- **`--renomear ANTIGO=NOVO`** troca o login de um usuário na carga (ex.: para o padrão `nome.sobrenome`).
  A assinatura e o histórico da auditoria vão junto para o login novo. As duas opções podem se repetir.
- Os logins de verdade são passados só na linha de comando, no servidor: **não os escreva neste repositório**.
- **Especificação que não seja número bloqueia a carga** (nunca se inventa valor da especificação técnica).
- O relatório lista arquivos referenciados que não existem no disco e arquivos da pasta de dados que o banco
  não referencia (por exemplo, os databooks gerados em `lotes/<id>/databook/`, que ficam só no sistema antigo
  até o módulo de databook ser feito).

Simulação com os dados reais em 23/11/2026: 18 lotes, 97 registros, 90 anexos, 106 OPs, 7 usuários,
111 arquivos (101,7 MB), nenhum arquivo faltando e nenhum bloqueio. Avisos: 4 OPs repetidas na
planilha de OPs (fica a última linha, igual ao sistema antigo) e 2 usuários com o módulo Cadastros.

No servidor, com a pasta do sistema antigo copiada para `~/acokey-carga/`. A carga roda com o usuário da
imagem (`app`, uid 10001), que é o dono do volume de arquivos; por isso a pasta passa a ser dele, sem acesso
para mais ninguém:

```bash
sudo chown -R 10001:10001 ~/acokey-carga && sudo chmod -R u+rX,go-rwx ~/acokey-carga
RODAR='docker compose run --rm --no-deps -v /home/ubuntu/acokey-carga:/carga:ro api'
CARGA='python -m app.carga /carga --renomear <antigo>=<novo> --admin <novo>'
$RODAR $CARGA              # só confere e mostra o relatório
$RODAR $CARGA --aplicar    # grava
```

Rode a carga depois da primeira subida da API: o administrador do `.env` (`ADMIN_LOGIN`) já existe e não é
tocado pela carga.

Depois da carga, apague a cópia (`sudo rm -rf ~/acokey-carga`): ela tem os dados reais e as planilhas.

## Publicação (system-lab)

Pasta `~/apps/acokey`, no mesmo padrão dos outros sistemas do servidor. Site: `acokey.acokorte.com.br`.
**A confirmar:** a porta local (8093), que precisa estar livre no servidor.

```bash
cp .env.example .env && chmod 600 .env     # trocar POSTGRES_PASSWORD, DATABASE_URL, ADMIN_LOGIN e ADMIN_SENHA_INICIAL
docker compose up -d --build               # site em 127.0.0.1:8093
```

Administradores: o da TI entra pelo `.env` (`ADMIN_LOGIN`, `ADMIN_NOME`, `ADMIN_SENHA_INICIAL`, criado na
primeira subida); o da Qualidade entra pela carga, com `--admin` (seção "Carga do sistema antigo"). Os dois
trocam a senha no primeiro acesso.

HTTPS (uma vez; o DNS `acokey.acokorte.com.br` já precisa apontar para o servidor, o mesmo IP de
`manutencao.acokorte.com.br`): `deploy/ativar_https.sh` emite o certificado, liga o site no nginx do servidor,
testa a configuração e recarrega (se o teste falhar, desliga o site de novo).

Backup e busca das OPs no Mega (crontab do usuário `ubuntu`):

```
50 2 * * *    $HOME/apps/acokey/deploy/backup/backup.sh >> $HOME/.local/state/acokey-backup.log 2>&1
15 6-18 * * 1-6  cd $HOME/apps/acokey && docker compose exec -T api python -m app.mega sincronizar </dev/null >> $HOME/.local/state/acokey-mega.log 2>&1
```

`deploy/backup/backup.sh` gera, por dia, um dump do banco e um pacote dos arquivos, ambos cifrados com
GPG/AES256 (banco guardado 30 dias, arquivos 7 dias, uma cópia mensal de cada por 12 meses). A senha fica em
`~/.config/acokey/backup.env` (`BACKUP_GPG_SENHA=...`, permissão 600) — **guarde uma cópia no cofre de
senhas; sem ela o backup não abre**. `deploy/backup/restaurar.sh <arquivo>` restaura o banco em um banco de
conferência e mostra as contagens.

## Decisões pendentes (com a Qualidade)

O sistema novo já funciona assim; cada item pode ser revertido se a Qualidade preferir o comportamento antigo.

1. **Relatórios gerados pelo sistema (Dureza RIP-35, TT, Visual)** estão ligados para todos. No antigo só
   funcionavam no modo de teste.
2. **Registro do tratamento térmico é sempre aprovado**, mesmo quando a dureza medida depois do TT dá reprovada
   (a reprovação aparece só no PDF), como no antigo.
3. **Databook do ARK:** a seção 08 sai "Oxidação Negra", as seções de etapas que não se aplicam ao ARK ficam de
   fora e o checklist não cobra dureza e tração. O antigo misturava.
4. **Limites da especificação travados:** quando o limite está cadastrado, o formulário da etapa usa o valor do
   cadastro e não deixa mudar; só o limite não cadastrado é digitado.
5. **Lote cancelado** tem o número trocado por `<número>-CANC<id>`, para o número voltar a ficar livre (o original
   fica na linha do tempo e na auditoria).
6. **Tirar um lote de uma carga de TT, envio ou OF** em edição apaga só o vínculo (com antes/depois na auditoria).
7. **Modelos do laboratório (.docx):** um para tração e outro para Charpy, escolhidos pelo tipo de serviço do envio
   (`recursos/modelos/modelo_tracao.docx` e `modelo_charpy.docx`, fora do Git). Só as células marcadas "Preencher"
   (data, OPs e foto) e o contato mudam. Material, ensaio e norma são texto fixo de SC 4330: com lote ARK, o
   documento não sai, até a Qualidade definir o modelo do ARK.
8. **Reabrir NC e corrigir dureza** exigem "pode aprovar" (o antigo exigia só o módulo Qualidade).
9. **Checklist do databook olha a seção:** o documento só conta para o item na seção dele (o antigo aceitava a
   palavra no nome do arquivo, em qualquer seção). Um laudo de Charpy anexado no ensaio de tração gera os alertas
   `[FALTA]` e `[LUGAR]`. Na etapa de tração e Charpy, o ensaio de cada arquivo é escolhido ao anexar (com palpite
   pelo nome do arquivo) e o botão "Trocar ensaio" corrige depois.
10. **Documentos de mesmo nome entram todos no databook** (17/12/2026). O antigo deixava só o mais recente, porque
    copiava tudo para uma pasta só. Entra uma vez só o mesmo documento (mesmo nome e mesmo conteúdo). A conferência
    avisa com `[NOME ]`: se um substitui o outro, remova o antigo na etapa.
11. **Databook de no máximo 10 MB** (17/12/2026, limite do envio ao cliente; parâmetro `databook_tamanho_max_mb`
    em Administração › Parâmetros, 1 MB = 1.000.000 bytes). A compressão reduz a resolução das imagens (também
    das fotos pequenas, que chegavam a 1000 dpi, e das gravadas sem compressão), sem mexer em assinatura e logo
    com transparência. Se passar do limite, tenta níveis mais fortes; se nem o mais forte couber, o databook não é
    gerado e a mensagem aponta os três documentos mais pesados.

## Mega (ERP, somente leitura)

Mesmo padrão do EstoqueACK e dos Indicadores de Manutenção: usuário de banco **próprio deste sistema**
(`acokey_ro`), só com SELECT nas tabelas usadas, conexão em modo thick a partir do system-lab, toda sessão em
`SET TRANSACTION READ ONLY`. O sistema copia o que lê para o PostgreSQL e nunca grava no ERP. Mapeamento e
validação das tabelas: `docs/integracao_mega.md`.

**Ordens de produção** (Cadastros > Ordens de produção, botão "Buscar no Mega", e o cron de hora em hora): entram
as OPs de chaveta abertas no Mega; nas já cadastradas, o Mega só preenche campo vazio (nada digitado é trocado) e
o que estiver diferente aparece para conferência. PIV, NF, data e quantidade faturada não são preenchidos: a OP
mostra, como referência, as notas de saída do item no pedido (o PIV digitado ou, sem ele, o pedido de origem da OP
no Mega). Regras completas no topo de `backend/app/mega.py`.

```bash
docker compose exec -T api python -m app.mega testar </dev/null                   # conexão e privilégios
docker compose exec -T api python -m app.mega sincronizar --simular </dev/null    # mostra o que mudaria, sem gravar
docker compose exec -T api python -m app.mega sincronizar </dev/null              # grava (é o que o cron roda)
```

Ligar: `MEGA_HABILITADO=true` no `.env` do servidor e `docker compose up -d api`. Depois de conferir a primeira
busca, o DBA roda o bloco D de `scripts/mega/01_criar_usuario_leitura.sql` (tira a leitura ampla do mapeamento) e
o `testar` acima confirma "Somente leitura".

**Matéria-prima** (botão "Buscar no Mega" na tela Matéria-prima): lê na hora as entradas de peças fundidas dos
últimos 12 meses, mostra o que já foi lançado de cada nota e abre o formulário com NF, fornecedor, data, tipo e
QT-FUND. preenchidos. A corrida não existe no Mega: é digitada a partir do certificado.

Socorro, quando ninguém consegue entrar:

```bash
docker compose exec api python -m app.admin desbloquear LOGIN
docker compose exec api python -m app.admin senha-provisoria LOGIN
```

## Leitura por IA: foto do RIP-35 e certificado químico (Claude, pela Anthropic ou pelo Amazon Bedrock)

No Relatório de Dureza, "Preencher pela foto da folha" lê a tabela escrita à mão no RIP-35 de papel (foto JPG/PNG
ou PDF digitalizado, até 3 páginas) e preenche o Nº da peça e as 5 leituras de cada linha. O que o modelo não lê
com certeza volta em branco e em vermelho para a pessoa digitar: nada é "adivinhado", e a especificação não é
enviada (para não puxar a leitura para dentro da faixa). A foto vira anexo interno da etapa (fora do databook) ao
salvar o relatório. Código e regras: `backend/app/leitura_foto.py`.

A foto **sai da empresa** (vai para o Claude; o cabeçalho do papel tem o nome do cliente), decisão tomada com a
Qualidade. O provedor é escolhido no `.env` do servidor (`LEITURA_FOTO_PROVEDOR`), depois `docker compose up -d api`:

- `anthropic` (padrão): `ANTHROPIC_API_KEY=...`, chave criada no Console da Anthropic, com limite de gasto. Se o
  modelo recusar a foto, a API tenta outro modelo na mesma chamada.
- `bedrock`: `AWS_REGION` e as chaves (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`) de um usuário IAM só com
  permissão de inferência no Bedrock (ação `bedrock-mantle:CreateInference`), ou uma chave de API do Bedrock em
  `AWS_BEARER_TOKEN_BEDROCK` (precisa também de `bedrock-mantle:CallWithBearerToken`; a AWS recomenda a chave de longo
  prazo só para teste, então o usuário IAM é o caminho para o servidor). Antes, liberar o Claude Opus 5.5 no console
  do Bedrock (acesso aos modelos). Região: `us-east-1` (em 14/12/2026 o Bedrock de `sa-east-1` respondia que o
  `anthropic.claude-opus-5-5` não existe). O Bedrock não tem a troca de modelo no servidor: se recusar, a pessoa
  digita.

`LEITURA_FOTO_MODELO` troca o modelo (vazio: Claude Opus 5.5 com o nome de cada provedor). Sem as credenciais do
provedor escolhido, o bloco aparece como desligado e a tabela é digitada.
Cada leitura fica na auditoria (`LER_FOTO`, com o lote e quantos campos não foram lidos).

O mesmo provedor lê o **certificado de composição química** da matéria-prima (abaixo). Com as credenciais no `.env`,
a leitura começa sozinha quando a pessoa marca qual arquivo é o certificado (pedido de 14/12/2026) e preenche Mín.,
Máx. e Resultado de cada elemento para conferir; "Ler o certificado de novo" repete. Trocar ou desmarcar o arquivo
cancela a leitura em andamento. Auditoria: `LER_CERTIFICADO`.

A mesma leitura está no formulário da etapa **Receb. MP** do lote ("Preencher pelo certificado", pedido de 14/12/2026):
marcar um documento já anexado à etapa, ou escolher um arquivo do computador (só lido, não anexado), preenche corrida
(se estiver vazia), fornecedor, nº do certificado, norma e Valor / Mín. / Máx. dos elementos que o formulário tem
(parâmetro `elementos_quimicos`; o que o certificado traz a mais vira aviso). O que não foi lido fica em vermelho, e o
registro só é gravado quando a pessoa salva (`POST /lotes/{id}/etapas/receb_mp/certificado/ler`; auditoria
`LER_CERTIFICADO` com o lote).

## Peso na ordem de faturamento (pedido da Qualidade, 11/12/2026)

A OF voltou a ter peso líquido e bruto (tela, detalhe e PDF), com a mesma conta do envio para revestimento: peso de uma
peça (cadastro de desenhos) × qtd liberada, e o bruto é o líquido + 10%. A tela calcula e a pessoa pode alterar. Item sem
peso no cadastro fica vazio para digitar.

## Certificado químico da corrida e etiqueta do envio (pedido da Qualidade, 09/12/2026)

**Matéria-prima:** a corrida precisa de pelo menos 2 documentos anexados, e um deles é o certificado de composição
química. Ao anexar, a pessoa marca qual arquivo é o certificado e confere a tabela Elemento / Mín. / Máx. / Resultado
(preenchida pela IA ou digitada). Se algum resultado estiver fora do Mín./Máx. impresso no próprio certificado, ou
faltar documento, nada é anexado. Os limites vêm sempre do certificado (nada é completado pelo sistema); o servidor
refaz a conta (`backend/app/certificado_quimico.py`) e grava a tabela conferida no anexo (`composicao`). A
corrida que já tinha documentos antes dessa regra recebe outros sem o certificado (`_exige_certificado`).

**Envio a prestador:** só no serviço "NDT - líquido penetrante", o PDF tem, abaixo das assinaturas, uma etiqueta por
lote (cliente, lote do TT, qtd liberada, código do item, produto, código do cliente, material e ensaio). O campo "Lote
Trat. Térmico" traz o número da OP do lote (pedido de 11/12/2026).
O corpo do comprovante e o PDF dos outros serviços continuam sem o cliente final; a etiqueta cita, por decisão da
Qualidade. O cliente vem da OP (ou do parâmetro `cliente_nome`) e o código do cliente, do cadastro de desenhos.

**Código do cliente** (era "Material item"): o código do item no cliente, que no Mega é o código alternativo do produto
(`EST_PRODUTOS.PRO_ST_ALTERNATIVO`). Aparece em Cadastros › Especificações. Vem do Mega ao cadastrar o desenho, no
"Atualizar do Mega" e, para os desenhos que estiverem sem ele, na busca das OPs (a do cron também). É copiado como está no
Mega. No banco, a coluna ainda se chama `material_item`.

## Gerar etiqueta, para a impressora Zebra (pedido da Qualidade, 11/12/2026)

Menu **Gerar etiqueta**, aberto a todos os usuários (`GET /api/etiquetas/lotes`, só leitura). A pessoa procura pelo
número da OP e/ou do lote e a tela monta a mesma etiqueta do PDF do envio, para qualquer processo: o campo ENSAIO vem
com o processo atual do lote e muda ao escolher outro. Todos os campos podem ser alterados, mas só para a impressão: nada é
gravado. Campo em branco não sai na etiqueta. Nos processos de laboratório externo (tração/Charpy) e de revestimento
(fosfato/oxidação negra), a etiqueta sai sem o cliente. Ao contrário da etiqueta do PDF, o "Lote Trat. Térmico" é o número
do lote (sem ele, o da OP) e o código do cliente sai também em código de barras (Code 128, `codigoBarras.ts`), com a barra
mais fina de 2 ou 3 pontos da impressora, o maior que couber na largura.

A impressão é a do navegador (`@page` no tamanho da etiqueta, margem zero), pelo driver da Zebra instalado no computador; a
letra se ajusta ao maior tamanho que couber. A pessoa escolhe a quantidade (uma etiqueta por página, até 500), a largura e a
altura do papel (livres, de 5 a 1000 mm; acima de 104 mm de largura, o máximo da ZT230, a tela só avisa) e a orientação:
paisagem (deitada) ou retrato (em pé). Quando a orientação não bate com o formato do papel, o texto sai girado 90° no mesmo
papel, e a prévia mostra a etiqueta como é lida. O último tamanho e a orientação ficam lembrados no computador. O tamanho
padrão vem dos parâmetros `etiqueta_largura_mm` e `etiqueta_altura_mm` (100 × 50 mm, provisório até medir o rolo); mudar
o padrão esquece o que estava lembrado nos computadores.
