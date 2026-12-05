# Plano de 90 Dias: PayNorte Secure Platform

Documento para o diretor de tecnologia e o time de plataforma. As atividades consideram o
ambiente descrito no Discovery: Java/Spring Boot, Go, Python, EKS, Argo CD, Bitbucket com
Bitbucket Pipelines, RDS PostgreSQL, MongoDB, SQS e SNS. O Bitbucket continua: o gate é um script
e um arquivo de regras, que rodam no Bitbucket Pipelines com os mesmos comandos do CI desta demonstração
(o `bitbucket-pipelines.yml` mostra os estágios de código e de imagem).

O plano mantém o fluxo de entregas de produto. A correção de biblioteca sai em PR separado da feature,
mudança estrutural não acontece em dia crítico da folha, e a dívida antiga entra como exceção com
dono e prazo, para o gate avisar sobre o que é novo na primeira semana e bloquear a partir da segunda (F1-04). Atividades de contenção da
primeira semana vêm antes das fases. Cada atividade tem ID único usado nas dependências.

Para evitar parar as entregas, os gates entram primeiro em modo aviso (warn) e só depois
bloqueiam (block), com piloto por serviço, janelas de mudança pré-definidas e critério de
reversão documentado para cada etapa. Serviços Go e Python seguem o mesmo fluxo dos
serviços Java: mesmo gate, mesma ferramenta de scan, mesma exigência de SBOM e assinatura.
MongoDB é incluído no inventário, na varredura de dependências (driver) e nos testes de
recuperação.


## Premissas e pontos que o case não informa

O case não responde às perguntas abaixo, e as respostas podem mudar a ordem do plano. Até a confirmação, vale a premissa
indicada. A parte regulatória precisa ser validada pelo jurídico e pelo compliance.

1. **O deploy passa mesmo pelo Argo CD?** O contexto diz que sim, mas o problema 2 cita deploy direto pelo pipeline.
   Premissa: existe um caminho que contorna o Argo CD. A F1-15 retira do pipeline o acesso ao cluster.
2. **Alguém já explorou essas falhas?** Premissa: é possível, e a falta de alerta não prova o contrário. A S1-07 preserva
   os registros, e a S1-08 e a F1-12 investigam. Corrigir antes de preservar pode apagar provas. Se houver risco imediato,
   contenha sem esperar e registre o que foi feito.
3. **O Actuator vazou segredos?** Depende dos endpoints expostos, como `env` e `heapdump`. Premissa: os segredos dessas
   aplicações podem ter vazado. A S1-04 fecha o acesso, e a S1-02 troca também esses segredos.
4. **A PayNorte se comunica pela RSFN?** Se sim, o art. 3º-A da Resolução BCB 85, incluído pela Resolução BCB 538, exige
   isolar o ambiente Pix e, na nuvem, usar uma instância dedicada. Também exige MFA no acesso administrativo e controle
   dos certificados. O prazo de adequação terminou em 1º de março de 2026. O case cita um só cluster, mas isso não prova
   descumprimento. A F1-16 confirma a situação e, se a regra se aplicar, a F2-12 começa a separação.
5. **Há histórico para a auditoria?** Premissa: quase nenhum. Um controle criado no dia 85 quase não terá histórico no dia
   90. Por isso, a coleta começa na primeira semana.
6. **Quando a folha é paga?** Premissa: há dias críticos todo mês, e o fim do ano pode ter mais volume. A S1-09 define os
   dias sem mudanças arriscadas, com exceção para contenção urgente.
7. **Quem mais tem acesso?** O case só cita os desenvolvedores. Premissa: pipelines, aplicações, ex-funcionários, a conta
   root e o acesso direto aos bancos também precisam de revisão (S1-01, F1-06, F1-14 e F1-18).
8. **O que já está em produção?** O gate só barra versões novas. A F1-17 verifica as imagens em execução de Java, Go e
   Python. O que já existe recebe prazo conforme o risco e não bloqueia entregas sem relação com o problema.
9. **Como os dados e as mensagens são protegidos?** O case não diz onde o MongoDB roda, se testes usam dados reais nem
   como SQS e SNS são protegidos. A F1-14, a F2-10 e a F2-13 tratam acessos, recuperação, dados de teste e mensagens.
10. **Quem decide e avisa em um incidente?** Pela regra geral da ANPD, um incidente com dados pessoais e risco ou dano
    relevante deve ser comunicado ao órgão e aos titulares em três dias úteis, salvo prazo específico em outra lei. A
    Resolução BCB 85 prevê comunicação tempestiva ao Banco Central dos incidentes relevantes que configurem crise.
    Premissa: esses papéis ainda não foram definidos. O jurídico decide sobre as comunicações, e a S1-08 aciona essa
    decisão.
11. **Qual é a equipe e o orçamento?** O case não informa. A equipe na seção de capacidade é uma premissa, e os custos da
    AWS e de licenças precisam ser estimados. Com menos pessoas, o prazo muda antes da qualidade.

Fontes: Resolução BCB 85 (texto atualizado), Resolução BCB 538 e página de comunicação de incidentes da ANPD, consultadas
em 2026-11-30. Confira novamente antes de apresentar.

### O que fica fora dos 90 dias

Para proteger a capacidade, não entram trocas de linguagem, service mesh, uma segunda região ativa nem a substituição do
MongoDB. A automação de respostas a incidentes também fica para depois, porque os alertas ainda precisam ser ajustados.


## Como levar correções Java para a produção sem parar as entregas

1. **Priorizar pelo risco real:** primeiro vêm as falhas já exploradas e os serviços expostos à internet. A nota da
   vulnerabilidade, sozinha, não define a ordem.
2. **Separar correção de mudança de produto:** cada PR atualiza uma dependência ou um grupo compatível. Uma atualização
   grande do Spring Boot segue separada, com testes de contrato e revisão dos avisos de incompatibilidade.
3. **Reduzir o risco enquanto a correção não sai:** desligar a função afetada, restringir o acesso ou criar uma regra
   temporária no WAF, com responsável e prazo. Isso não substitui a correção.
4. **Passar pelo mesmo caminho:** testes, gate, imagem assinada e promoção por digest em dev, hml e produção, sempre por
   PR e pelo Argo CD.
5. **Começar por um serviço piloto:** primeiro um serviço menos crítico, depois os demais em ondas e o Pix com a maior
   atenção. Nada arriscado vai para produção em dia crítico de folha.
6. **Trocar os pods aos poucos:** `maxUnavailable: 0`, probe de prontidão, tempo para sair do balanceamento e encerramento
   gradual. Mudanças de banco precisam funcionar com a versão antiga e a nova ao mesmo tempo.
7. **Definir antes quando parar:** aumento de erros, de latência ou de reinícios interrompe a onda. O limite de cada
   serviço é definido com a linha de base.
8. **Voltar pelo Git:** o rollback é um novo commit com o digest anterior, aplicado pelo Argo CD. Se a versão anterior tem
   uma falha grave, aplique primeiro a proteção temporária. Voltar o código não desfaz mudanças no banco.
9. **Manter o ritmo:** depois da contenção, as atualizações entram na rotina semanal. A meta é não criar outra grande
   fila de correções.


## Ação imediata: Primeira semana (contenção)

Executar na ordem de risco, iniciando no dia 0.

### S1-01: Criar e testar BreakGlass e exigir MFA nos usuários privilegiados

- Prioridade: Crítica
- Responsável: Engenharia de plataforma
- Dependências: Nenhuma
- Riscos: Sessão de BreakGlass usada indevidamente por falta de alarme; usuário legado sem
  dispositivo MFA é bloqueado
- Esforço: 2,2 pessoa-dias
- Critério de conclusão: BreakGlass de 1 hora criado e testado com sucesso: a permissão
  eleva, o alarme dispara via SNS e a ação fica registrada no CloudTrail; todos os usuários
  privilegiados no Identity Center ou IAM com política administrativa possuem MFA ativo; a
  conta root tem MFA, não tem chave de acesso, e seu uso gera alarme;
  relatório de usuários sem MFA zerado
- Impacto operacional: Usuários administrativos precisam cadastrar MFA no primeiro dia;
  acesso sem MFA fica bloqueado após 24 horas
- Apoio: Engenharia de segurança

### S1-02: Revogar ou rotacionar os segredos expostos, começando pelos de produção

- Prioridade: Crítica
- Responsável: Engenharia de plataforma
- Dependências: Nenhuma
- Riscos: Janela sem segredo durante a troca; aplicação não suportar recarga a quente e
  cair; segredo de produção rotacionado antes do de staging e causar inconsistência
- Esforço: 2,0 pessoa-dias
- Critério de conclusão: Todos os segredos encontrados em repositórios (inclusive histórico)
  e os que o Actuator pode ter exposto foram rotacionados, começando pelos ambientes de produção; aplicações usam novos segredos
  injetados via AWS Secrets Manager com rotação automática configurada; nenhum segredo em
  texto plano no código fonte atual
- Impacto operacional: Janelas curtas de indisponibilidade se a aplicação não suportar
  reload; coordenar com o time de produto os horários; produção executado em janela noturna
- Apoio: Engenharia de aplicação

### S1-03: Desativar as chaves IAM sem uso há mais de 90 dias

- Prioridade: Alta
- Responsável: Engenharia de segurança
- Dependências: S1-01
- Riscos: Chave desativada ainda em uso por processo automatizado não documentado; serviço
  parar por falta de acesso
- Esforço: 1,0 pessoa-dia
- Critério de conclusão: Relatório de Credential Report com último uso extraído; todas as
  chaves de acesso sem uso há mais de 90 dias desativadas (não apagadas); alarme CloudWatch
  para chave com mais de 90 dias sem uso ativado; exceções documentadas com aprovação do
  responsável e prazo máximo de 30 dias para regularização
- Impacto operacional: Serviços que dependiam de chaves esquecidas podem falhar; monitorar
  por 72 horas após desativação
- Apoio: Engenharia de plataforma

### S1-04: Tirar o Spring Boot Actuator da exposição pública

- Prioridade: Crítica
- Responsável: Engenharia de aplicação
- Dependências: Nenhuma
- Riscos: Health check do load balancer quebrar; endpoint de métricas usado por ferramenta
  externa ser cortado
- Esforço: 0,5 pessoa-dia
- Critério de conclusão: Actuator acessível somente em porta e interface de gerenciamento
  separadas, não expostas pelo ingress ou load balancer; health e metrics disponíveis
  internamente para Prometheus; info e env desabilitados; health check do ALB ajustado para
  endpoint customizado sem exposição de detalhes internos
- Impacto operacional: Ajustar scrape do Prometheus para a nova porta; comunicar ao time
  de monitoração

### S1-05: WAF com rate limit na API Pix (grupos gerenciados em contagem)

- Prioridade: Crítica
- Responsável: Engenharia de plataforma
- Dependências: Nenhuma
- Riscos: Regra de contagem gerar volume excessivo de logs e custo no CloudWatch; limite
  por IP baixo demais afetar clientes que dividem o mesmo IP
- Esforço: 1,5 pessoa-dia
- Critério de conclusão: WAF associado ao ALB da API Pix; limite geral por IP e limite na
  consulta de chaves Pix bloqueando com HTTP 429 desde o início; grupos gerenciados (IPs
  maliciosos, regras comuns, entradas perigosas e SQL Injection) em modo count; logs no
  CloudWatch com KMS, sem autorização, cookie, caminho e parâmetros; alarme de bloqueios na
  consulta de chaves (módulo `infrastructure/aws/modules/waf`)
- Impacto operacional: O volume abusivo já é bloqueado; as regras gerenciadas só contam
- Apoio: Engenharia de segurança

### S1-06: Gitleaks em todo pull request

- Prioridade: Crítica
- Responsável: Engenharia de plataforma
- Dependências: S1-02
- Riscos: Falso positivo bloquear entrega urgente; segredo já rotacionado ainda disparar
  alerta; time de desenvolvimento não saber como resolver
- Esforço: 1,0 pessoa-dia
- Critério de conclusão: Gitleaks no pre-commit dos desenvolvedores e em todo pull request
  nos repositórios principais; gate bloqueia merge se houver segredo detectado; lista de falsos positivos
  versionada com justificativa; alerta para o canal de segurança no primeiro disparo;
  instrução no README de cada repositório explicando como agir em caso de bloqueio
- Impacto operacional: Desenvolvedores podem ter o commit ou o merge bloqueado; exceções exigem aprovador
  do time de segurança
- Apoio: Engenharia de segurança

### S1-07: Preservar evidências (CloudTrail protegido e registro das ações tomadas)

- Prioridade: Alta
- Responsável: Engenharia de segurança
- Dependências: Nenhuma
- Riscos: CloudTrail não estar habilitado em todas as regiões; log ser alterado ou apagado
  por atacante com acesso administrativo; volume de log inviabilizar análise
- Esforço: 1,5 pessoa-dia
- Critério de conclusão: CloudTrail habilitado em todas as regiões com integridade de
  arquivo ativada e bucket S3 com versionamento e Object Lock, como no módulo
  `infrastructure/aws/modules/security-baseline`; log de todas as ações tomadas
  na semana 1 registrado em documento versionado com timestamp, responsável, ação e
  resultado; CloudWatch Logs com retenção mínima de 90 dias para trilhas de gestão
- Impacto operacional: Nenhum; configuração adicional de logging
- Apoio: Engenharia de plataforma


### S1-08: Investigar se as falhas já foram exploradas

- Prioridade: Crítica
- Responsável: Engenharia de segurança
- Dependências: S1-07
- Riscos: Registros incompletos impedirem uma conclusão; a investigação atrasar a contenção;
  conclusão precipitada de que nada aconteceu
- Esforço: 0,9 pessoa-dia
- Critério de conclusão: Usos das chaves expostas, acessos ao Actuator, picos da API Pix e
  ações administrativas revisados nos registros disponíveis; lacunas registradas como
  desconhecidas, e não como ausência de ataque; indícios tratados como incidente; jurídico e
  compliance acionados para avaliar as comunicações à ANPD, aos titulares e ao Banco Central
- Impacto operacional: Nenhum, salvo se houver um incidente confirmado
- Apoio: Líder de plataforma, jurídico e compliance

### S1-09: Definir o calendário de mudanças com os dias críticos da folha

- Prioridade: Alta
- Responsável: Líder de plataforma
- Dependências: Nenhuma
- Riscos: Dias críticos incompletos; uma correção urgente ficar presa ao calendário
- Esforço: 0,5 pessoa-dia
- Critério de conclusão: Calendário aprovado por produto e operações, com os dias de folha e os
  períodos de maior volume; mudanças arriscadas bloqueadas nesses dias; contenção urgente
  liberada com aprovação e registro
- Impacto operacional: Mudanças arriscadas mudam de data; a contenção urgente não espera
- Apoio: Produto e operações


## Fase 1: Dias 1 a 30 (diagnóstico, inventário e contenção adicional)

### F1-01: Inventário completo de ativos, dependências e versões

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: Nenhuma
- Riscos: Ativo não documentado ficar fora das correções subsequentes; desconhecimento de
  dependências transitivas ocultar vulnerabilidade
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Catálogo de todos os serviços, bibliotecas, versões, imagens base,
  bancos de dados, filas, tópicos e integrações externas documentado em arquivo versionado;
  dependências Java extraídas com mvn dependency:tree; dependências Python com pip freeze;
  dependências Go com go mod graph; coleções e índices do MongoDB documentados
- Impacto operacional: Nenhum; trabalho de leitura

### F1-02: Varredura completa de vulnerabilidades nas dependências Java, Python e Go

- Prioridade: Crítica
- Responsável: Engenharia de segurança
- Dependências: F1-01
- Riscos: Varredura revelar volume de vulnerabilidades que paralise as entregas; falsos
  positivos consumirem tempo de triagem
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Trivy executado com saída SARIF em todos os repositórios; relatório
  consolidado com severidade, CVE, componente afetado e versão corrigida; vulnerabilidades
  críticas e altas listadas separadamente para correção imediata; cobertura de Java, Go,
  Python e driver MongoDB
- Impacto operacional: Nenhum; leitura e classificação

### F1-03: Correção de vulnerabilidades críticas e altas com correção disponível

- Prioridade: Crítica
- Responsável: Engenharia de aplicação
- Dependências: F1-02
- Riscos: Upgrade de versão quebrar compatibilidade; correção indisponível exigir mitigação
  via configuração ou WAF
- Esforço: 6,0 pessoa-dias
- Critério de conclusão: Nenhuma vulnerabilidade crítica ou alta com correção disponível
  permanece nos serviços Java, Go ou Python; para as sem correção, mitigação documentada e
  aprovada pelo responsável de segurança; atualização aplicada, build verde e testes de
  regressão passando em todos os serviços
- Impacto operacional: Pode exigir mudança de versão de biblioteca e recompilação;
  implantação gradual por serviço com janela de mudança
- Apoio: Engenharia de plataforma

### F1-04: Gate determinístico no pipeline: Semgrep, Trivy, Gitleaks e exceções

- Prioridade: Crítica
- Responsável: Engenharia de plataforma
- Dependências: S1-06
- Riscos: Gate muito rigoroso atrasar todas as entregas; exceções banalizarem o processo
- Esforço: 4,0 pessoa-dias
- Critério de conclusão: Script de gate executado em cada pull request; Semgrep, Trivy e
  Gitleaks geram relatórios padronizados; gate consolida e decide aprovação ou bloqueio;
  exceções em arquivo versionado com ID, prazo de validade (risco aceito até 30 dias, falha
  crítica até 15 dias com dois aprovadores, falso positivo até 90 dias) e aprovador humano
  identificado; exceção vencida bloqueia o merge; primeira semana em modo warn,
  segunda semana em block com override manual permitido, terceira semana em block pleno;
  falhas que já existiam entram como exceção com dono e prazo, sem esperar a correção do
  legado (F1-03), que segue em paralelo
- Impacto operacional: Pull requests passam a ser bloqueados por falha de segurança;
  desenvolvedores precisam conhecer o arquivo de exceções
- Apoio: Engenharia de segurança

### F1-05: SBOM CycloneDX e assinatura das imagens com Cosign

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: F1-04
- Riscos: Permissão de assinar concedida a mais pipelines do que o necessário; imagem
  antiga sem assinatura bloqueada no rollback
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Toda imagem publicada no ECR tem SBOM CycloneDX anexado e
  assinatura com Cosign; no Bitbucket Pipelines, a chave fica no AWS KMS e o pipeline a usa
  pelo OIDC, sem que ela saia do KMS; política Kyverno em modo Audit verificando assinatura;
  verificação com cosign verify-attestation bem-sucedida para imagens Java, Go e Python. No
  GitHub, o workflow de release desta demonstração já assina e anexa o SBOM, sem chave
- Impacto operacional: Nenhum; etapa adicional no build
- Apoio: Engenharia de segurança

### F1-06: Pod Identity para todas as cargas de trabalho no EKS

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: S1-01
- Riscos: Role errada conceder privilégio excessivo a pod; aplicação que usa chave estática
  precisar de alteração de código
- Esforço: 4,0 pessoa-dias
- Critério de conclusão: Nenhum pod usa chave de acesso IAM; todas as permissões AWS são
  concedidas via IRSA ou EKS Pod Identity; roles com privilégio mínimo verificadas com IAM
  Access Analyzer; serviços Java, Go e Python usam a cadeia padrão de credenciais do SDK
  de cada linguagem, que lê o Pod Identity, sem chave estática como alternativa
- Impacto operacional: Aplicações que leem credencial de arquivo ou variável de ambiente
  precisam ser adaptadas; piloto por serviço com janela de mudança
- Apoio: Engenharia de aplicação

### F1-07: Kyverno com políticas CEL em modo Audit nos namespaces de produção

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: F1-06
- Riscos: Política em Audit gerar volume de logs que esconda violação real; política mal
  escrita não capturar o que deveria
- Esforço: 4,0 pessoa-dias
- Critério de conclusão: ValidatingPolicy e ImageValidatingPolicy aplicadas em modo Audit;
  políticas cobrem: não root, read-only root filesystem, drop capabilities, verificação de
  assinatura de imagem, proibição de latest tag, limites de CPU e memória obrigatórios;
  relatório de violações no Grafana
- Impacto operacional: Nenhum bloqueio ainda; gera logs e métricas

### F1-08: Linha de base de indicadores e primeiras evidências de auditoria

- Prioridade: Alta
- Responsável: Engenharia de segurança
- Dependências: S1-06, S1-07
- Riscos: Indicador medido errado distorcer meta da fase seguinte; evidência insuficiente
  para auditoria simulada
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Linha de base medida na primeira semana para os indicadores que já
  existem; os de assinatura e de admissão entram quando F1-05 e F1-07 terminam;
  matriz de controles inicial preenchida com as primeiras evidências; manifesto de hash
  gerado para cada evidência coletada
- Impacto operacional: Nenhum; coleta e documentação

### F1-09: Configurar Prometheus, alertas e painéis de segurança

- Prioridade: Média
- Responsável: Engenharia de plataforma
- Dependências: F1-07
- Riscos: Volume de métricas sobrecarregar o Prometheus; alerta falso positivo gerar fadiga
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Prometheus coletando métricas de todos os namespaces; alertas
  configurados para: violação de política Kyverno, falha de assinatura de imagem, pod
  executando como root, gate bloqueado, segredo detectado; painel no Grafana com visão
  consolidada de segurança
- Impacto operacional: Nenhum; incremento de observabilidade

### F1-10: Controle de enumeração de chaves Pix na aplicação (balde de fichas)

- Prioridade: Alta
- Responsável: Engenharia de aplicação
- Dependências: Nenhuma
- Riscos: Usuário legítimo ser bloqueado por erro de implementação; valores do balde
  defasados em relação à norma vigente do DICT
- Esforço: 4,0 pessoa-dias
- Critério de conclusão: Implementação de balde de fichas por usuário final, parametrizável:
  consulta bem-sucedida (200 ou 400) consome 1 ficha; chave inexistente (404) consome 20
  fichas; ordem de pagamento devolve 1 ficha (PF) ou 2 (PJ); baldes de 100 fichas (PF) com
  recarga de 2 por minuto e 1.000 fichas (PJ) com recarga de 20 por minuto; valores
  configuráveis e revalidados antes de produção; testes de unidade e integração cobrem os
  cenários de exaustão e recarga; implantação com feature flag e rollback automático se
  taxa de erro subir
- Impacto operacional: Nenhum para usuários legítimos; bots e enumeradores recebem HTTP 429

### F1-11: Aplicar NetworkPolicy restritiva nos namespaces de produção

- Prioridade: Crítica
- Responsável: Engenharia de aplicação
- Dependências: F1-01
- Riscos: Bloquear tráfego legítimo entre serviços e causar indisponibilidade; egress para
  AWS API ou banco de dados ser cortado
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Políticas deny-all padrão por namespace, com regras explícitas de
  ingress e egress para cada par serviço-destino; somente portas documentadas abertas;
  teste de conectividade automatizado passa; aplicado primeiro em staging por uma semana,
  depois em produção
- Impacto operacional: Pode revelar dependências não documentadas; preparar rollback rápido;
  janela de mudança noturna
- Apoio: Engenharia de plataforma

### F1-12: Concluir a investigação de possível comprometimento

- Prioridade: Crítica
- Responsável: Engenharia de segurança
- Dependências: S1-08
- Riscos: Registros vencerem antes da análise; nova evidência mudar a ordem do plano
- Esforço: 2,0 pessoa-dias
- Critério de conclusão: Linha do tempo com fontes, escopo e lacunas; credenciais e sistemas
  afetados tratados; conclusão revisada por outra pessoa; hipóteses sem prova identificadas
  como hipóteses; lições incluídas nos alertas e no plano
- Impacto operacional: Se houver incidente, a contenção passa na frente das outras atividades
- Apoio: Engenharia de plataforma

### F1-13: Migração de usuários IAM administrativos para Identity Center (em ondas)

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: S1-01
- Riscos: Serviço interrompido por erro na migração; credencial travada em pipeline ativo
- Esforço: 5,0 pessoa-dias
- Critério de conclusão: Nenhum usuário IAM com política administrativa ativa; o acesso
  administrativo existe só no BreakGlass, que fica sem atribuição no dia a dia, é atribuído
  na emergência com aprovação registrada e removido no fim (cada sessão dura 1 hora), e no
  usuário de emergência fora do IdP, com MFA físico em cofre e alarme a cada login;
  exceções documentadas, aprovadas e com prazo máximo de 30 dias
- Impacto operacional: Equipes de desenvolvimento e operação precisam configurar AWS CLI v2
  com Identity Center; nenhuma chave de acesso de longa duração permanece ativa
- Apoio: Engenharia de segurança

Migração em ondas:

1. Gerar inventário de chaves IAM, último uso (via Credential Report e CloudTrail) e
   políticas associadas, separando as administrativas das de serviço.
2. Começar por um time piloto: criar o permission set pelo uso real, visto no CloudTrail e
   no Access Analyzer, sem copiar a política administrativa; atribuir ao grupo e confirmar
   que a pessoa executa as operações do dia a dia.
3. Manter chave original ativa e Identity Center em paralelo por 48 horas úteis.
4. Desativar (não apagar) a chave IAM; observar alarmes e CloudTrail por um período que
   inclua as rotinas mensais do serviço, como o fechamento da folha.
5. Se não houver incidente, apagar a chave. Repetir para os demais usuários, em ondas
   de até 5 usuários por vez.
6. A revisão final (zero usuários administrativos) é concluída na F3-01.

### F1-14: Revisão de acessos e permissões do MongoDB

- Prioridade: Alta
- Responsável: Engenharia de segurança
- Dependências: F1-01
- Riscos: Acesso legítimo removido e serviço parar; conta de aplicação com privilégio
  excessivo não detectada
- Esforço: 2,0 pessoa-dias
- Critério de conclusão: Todas as contas de aplicação do MongoDB com permissão granular
  por coleção; conta administrativa humana protegida por MFA e sem uso recorrente;
  auditoria de acesso habilitada; rotação de credenciais configurada
- Impacto operacional: Pode exigir reinicialização de serviço com nova credencial
- Apoio: Engenharia de plataforma


### F1-15: Retirar do pipeline o acesso direto ao cluster

- Prioridade: Crítica
- Responsável: Engenharia de plataforma
- Dependências: F1-01, F1-04
- Riscos: Serviço sem Argo CD ficar sem caminho de deploy; credencial antiga continuar
  válida; script desconhecido ainda usar o caminho direto
- Esforço: 1,5 pessoa-dia
- Critério de conclusão: Todos os caminhos de deploy inventariados; serviços migrados para o Argo
  CD, um piloto por vez; credenciais do pipeline para o cluster revogadas; tentativa de
  deploy direto negada e registrada; uso emergencial só por BreakGlass
- Impacto operacional: Cada serviço muda de caminho após o piloto, com um modo de voltar definido
- Apoio: Engenharia de aplicação

### F1-16: Confirmar o uso da RSFN e o isolamento do ambiente Pix

- Prioridade: Crítica
- Responsável: Líder de plataforma
- Dependências: F1-01
- Riscos: Interpretação errada da norma; arquitetura real diferente da documentada; custo
  da separação não previsto
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Conexão com a RSFN confirmada com evidência; situação comparada com o
  art. 3º-A da Resolução BCB 85 e validada pelo jurídico e pelo compliance; certificados e
  acessos do Pix inventariados; decisão e prazo da F2-12 aprovados pela diretoria
- Impacto operacional: Nenhuma mudança no ambiente durante a análise
- Apoio: Jurídico, compliance e Engenharia de segurança

### F1-17: Verificar as imagens que já estão em produção

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: F1-01
- Riscos: Imagem sem dono; volume de achados esconder os riscos mais urgentes
- Esforço: 1,5 pessoa-dia
- Critério de conclusão: Imagens em execução de Java, Go e Python listadas por digest, com dono e
  varredura; achados ordenados por exploração, exposição e correção disponível; exceções com
  responsável e prazo
- Impacto operacional: Nenhum; a análise usa cópias das imagens e não altera os serviços
- Apoio: Engenharia de aplicação

### F1-18: Remover acessos de ex-funcionários e o acesso direto aos bancos

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: S1-01, F1-01
- Riscos: Rotina desconhecida depender de um acesso antigo; suporte perder o acesso em uma
  emergência
- Esforço: 2,0 pessoa-dias
- Critério de conclusão: Acessos comparados com a lista atual do RH; contas sem dono desativadas
  antes de apagadas; acesso de pessoas ao RDS e ao MongoDB temporário, individual e
  registrado; acesso de emergência testado
- Impacto operacional: Consultas diretas passam a exigir um pedido com prazo
- Apoio: Engenharia de segurança e RH


## Fase 2: Dias 31 a 60 (hardening, correção e GitOps)

### F2-01: Ajuste de JVM e recursos para eliminar OOMKilled

- Prioridade: Crítica
- Responsável: Engenharia de aplicação
- Dependências: F1-01, F1-09
- Riscos: Ajuste insuficiente não resolver; ajuste excessivo desperdiçar recurso do cluster
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: JVM com o ponto de partida do `application/Dockerfile`: heap em 60%
  do limite (-XX:MaxRAMPercentage=60), limites de metaspace, code cache e memória direta,
  -XX:+ExitOnOutOfMemoryError e sem heap dump; coletor escolhido pela medição de cada serviço;
  limites de CPU e memória do container definidos com folga
  de 25% sobre o consumo máximo observado; nenhum OOMKilled nos últimos 7 dias corridos
  após a implantação; métricas de heap, GC e uso de memória visíveis no Grafana; serviços
  Go e Python revisados quanto a limites de memória e ajustados quando necessário
- Impacto operacional: Reinicialização dos pods de aplicação; implantação gradual por
  serviço

### F2-02: Dockerfile base distroless nonroot e proibição de root no Kyverno

- Prioridade: Crítica
- Responsável: Engenharia de aplicação
- Dependências: F1-07
- Riscos: Aplicação que escreve em sistema de arquivos quebrar com read-only root; binary
  legado esperar uid 0
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Todas as imagens usam base distroless nonroot (gcr.io/distroless/
  java25-debian13:nonroot para Java, equivalente para Go e Python); Kyverno
  ValidatingPolicy bloqueia pod sem runAsNonRoot: true no securityContext, e a imagem
  declara um usuário diferente de root; política em Deny após uma semana sem violação em
  Audit
- Impacto operacional: Rebuild de todas as imagens; piloto com um serviço de cada
  linguagem
- Apoio: Engenharia de plataforma

### F2-03: Kyverno de Audit para Deny nas políticas validadas

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: F2-02
- Riscos: Bloquear deploy legítimo por política mal calibrada; rollback manual necessário
- Esforço: 2,0 pessoa-dias
- Critério de conclusão: Todas as políticas que passaram 7 dias em Audit sem violação de
  produção passam para Deny; teste de deploy com violação forçada confirma bloqueio;
  procedimento de exceção de emergência documentado e testado
- Impacto operacional: Deploys que violem política são rejeitados; time de plataforma
  precisa estar disponível para suporte na primeira semana

### F2-04: WAF de contagem para bloqueio (regras validadas)

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: S1-05, F1-10
- Riscos: Regra gerenciada bloquear tráfego legítimo; limite por IP mal calibrado afetar
  parceiros ou clientes reais
- Esforço: 2,5 pessoa-dias
- Critério de conclusão: Regras gerenciadas que não geraram falso positivo em 30 dias de
  contagem passam para block, e os limites por IP são ajustados ao tráfego medido; recusas
  de clientes legítimos medidas por cliente e mantidas abaixo do limite acordado com o
  negócio;
  procedimento de rollback documentado e testado; transição gradual: uma regra por vez,
  com intervalo de 48 horas entre cada
- Impacto operacional: Tráfego malicioso passa a ser bloqueado; equipe de plantão precisa
  monitorar os primeiros dias

### F2-05: GitOps completo com Argo CD: imagem promovida por digest

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: F1-05, F2-03
- Riscos: Sincronização automática aplicar configuração errada em produção
- Esforço: 4,0 pessoa-dias
- Critério de conclusão: Argo CD gerencia todos os namespaces de produção; PR de promoção
  atualiza o digest da imagem no manifesto; sincronização automática com prune habilitado;
  AppProject com whitelist de repositórios e namespaces; health check dos apps no Grafana;
  piloto com um serviço Go e um Java antes de generalizar
- Impacto operacional: Mudança no fluxo de deploy: desenvolvedor não aplica manifesto
  diretamente; promoção é via PR no repositório de GitOps

### F2-06: Varredura contínua de imagem no ECR (Trivy schedule)

- Prioridade: Média
- Responsável: Engenharia de segurança
- Dependências: F1-02, F1-05
- Riscos: Custo de scan frequente em repositório com muitas imagens; vulnerabilidade nova
  em imagem já em produção sem correção disponível
- Esforço: 2,0 pessoa-dias
- Critério de conclusão: Workflow semanal varre todas as imagens do ECR com Trivy;
  vulnerabilidade nova em imagem de produção gera ticket automático com severidade;
  relatório comparativo entre semanas disponível no painel
- Impacto operacional: Nenhum; automação

### F2-07: Integração dos agentes de IA de segurança (serviço separado)

- Prioridade: Média
- Responsável: Engenharia de segurança
- Dependências: F1-04, F1-09
- Riscos: IA alucinar parecer e influenciar decisão humana incorretamente; consumo de
  tokens exceder orçamento; serviço de IA indisponível e sem resposta
- Esforço: 4,0 pessoa-dias
- Critério de conclusão: Quatro agentes (vulnerabilidade, configuração, ameaça e evidência)
  respondendo via API do serviço Python; cada agente recebe entrada delimitada, sem
  ferramentas; saída validada contra contrato e recusada se não bater; parecer nunca contém
  decisão de aprovação ou reprovação; timeout de 30 segundos com retry limitado e erro
  explícito em caso de falha; resposta registrada em evidências com hash
- Impacto operacional: Nenhum; serviço consultivo, não bloqueante
- Apoio: Engenharia de plataforma

### F2-08: Cadeia de suprimentos dos scanners: binários fixados com SHA-256

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: F1-04
- Riscos: Checksum fixado quebrar na atualização de versão; release nova com correção de
  segurança não ser adotada por atraso na atualização manual do checksum
- Esforço: 1,5 pessoa-dia
- Critério de conclusão: Trivy, Semgrep, Gitleaks e Cosign instalados como binários com
  SHA-256 fixado em .tools/; nenhum workflow usa action de terceiros para esses scanners;
  atualização de versão exige PR com novo checksum e revisão
- Impacto operacional: Nenhum; substituição de actions por scripts

### F2-09: Ajuste de limites, requests e HPA para todos os serviços

- Prioridade: Média
- Responsável: Engenharia de plataforma
- Dependências: F2-01, F1-09
- Riscos: Request muito alto desperdiçar recurso; limit muito baixo causar throttle ou
  OOMKilled; HPA escalar por métrica errada
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Todo deployment tem requests e limits de CPU e memória definidos;
  HPA configurado com métrica de CPU (target 70%) e métrica de aplicação quando relevante;
  política Kyverno exige limits obrigatórios em Deny; nenhum throttling nos últimos 7 dias;
  cobertura de serviços Java, Go e Python
- Impacto operacional: Redistribuição de pods no cluster; possível necessidade de mais nós

### F2-10: Teste de recuperação de desastre: RDS, MongoDB e EKS

- Prioridade: Alta
- Responsável: Engenharia de plataforma
- Dependências: F1-01, F2-05
- Riscos: Teste causar incidente real; snapshot não restaurar corretamente; DNS não apontar
  para o recurso recuperado
- Esforço: 4,0 pessoa-dias
- Critério de conclusão: RDS restaurado a partir de snapshot em AZ diferente e aplicação
  conecta com sucesso; MongoDB restaurado a partir de backup e coleções verificadas; cluster
  EKS recriado via Terraform e Argo CD sincroniza todos os apps em menos de 4 horas;
  procedimento documentado e executado por operador que não participou da criação
- Impacto operacional: Ambiente de teste isolado; sem impacto em produção


### F2-11: Limpar histórico do Git nos repositórios afetados

- Prioridade: Média
- Responsável: Engenharia de segurança
- Dependências: S1-02
- Riscos: Histórico reescrito quebrar branches abertas; commit SHA referenciado em issues,
  PRs e deploys perder rastreabilidade; desenvolvedor reenviar segredo em force-push
  desavisado
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: BFG ou git filter-repo executado em todos os repositórios com
  segredo; clones limpos não contêm segredo; branches abertas recriadas a partir do
  histórico limpo; Gitleaks não acusa mais os segredos antigos
- Impacto operacional: Todos os desenvolvedores precisam clonar de novo; branches em
  andamento precisam ser rebaseadas; comunicar com 24 horas de antecedência
- Apoio: Engenharia de segurança

### F2-12: Começar a separação do ambiente Pix, se a regra se aplicar

- Prioridade: Crítica
- Responsável: Engenharia de plataforma
- Dependências: F1-16
- Riscos: Dependências ocultas entre o Pix e outros sistemas; migração apressada causar
  indisponibilidade; custo maior que o previsto
- Esforço: 6,0 pessoa-dias
- Critério de conclusão: Arquitetura com ambiente dedicado aprovada; ambiente de teste separado
  criado por código e validado; migração em etapas, retorno e custo aprovados; prazo final e
  risco restante formalizados. Se a regra não se aplicar, decisão documentada e validada
- Impacto operacional: Nenhum corte em produção nesta fase; a data final depende do piloto e da diretoria
- Apoio: Engenharia de segurança e Engenharia de aplicação

### F2-13: Proteger dados de teste, SQS e SNS

- Prioridade: Alta
- Responsável: Engenharia de aplicação
- Dependências: F1-01
- Riscos: Dado mascarado ainda permitir identificar alguém; política restritiva parar
  mensagens legítimas
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Dados reais removidos dos testes ou mascarados e revisados; filas e
  tópicos com criptografia, sem acesso público e com permissão por serviço; DLQ, alertas e
  reprocessamento sem duplicidade testados
- Impacto operacional: Times de produto precisam trocar seus dados de teste
- Apoio: Engenharia de segurança


## Fase 3: Dias 61 a 90 (consolidação, auditoria e resposta)

### F3-01: Revisão completa de acessos: IAM, Kubernetes RBAC e banco de dados

- Prioridade: Alta
- Responsável: Engenharia de segurança
- Dependências: F1-06, F1-13, F2-03
- Riscos: Acesso legítimo removido e serviço parar; acesso excessivo não detectado por
  falta de traço de uso
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Relatório de todos os acessos com último uso; privilégio reduzido
  ao mínimo necessário para cada identidade humana e de serviço; IAM Access Analyzer sem
  findings externos; RBAC do Kubernetes revisado, sem ClusterRoleBinding para usuário humano;
  banco de dados com contas de aplicação por schema e permissão granular; zero usuários IAM
  administrativos ativos (exceções documentadas, aprovadas e com prazo)
- Impacto operacional: Pode exigir recriação de roles e reinicialização de serviço
- Apoio: Engenharia de plataforma

### F3-02: Auditoria simulada (ensaio regulatório)

- Prioridade: Crítica
- Responsável: Engenharia de segurança
- Dependências: F1-08, F3-01
- Riscos: Simulação revelar lacuna grave próxima do prazo; evidência insuficiente ou
  inválida
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Simulação de auditoria executada por profissional externo à
  equipe de segurança (pode ser consultor ou líder de outra área); matriz de controles
  preenchida com evidência para cada item; gaps documentados com plano de remediação;
  relatório executivo com resultado da simulação
- Impacto operacional: Equipe de segurança e plataforma dedicada à simulação por 4 dias

### F3-03: Remediação de gaps da auditoria simulada

- Prioridade: Crítica
- Responsável: Engenharia de segurança
- Dependências: F3-02
- Riscos: Gap sem correção possível no prazo; evidência forjada para tampar lacuna
- Esforço: 4,0 pessoa-dias
- Critério de conclusão: Todos os gaps críticos e altos da simulação resolvidos; gaps
  médios com plano de remediação e data acordada com o compliance; evidências atualizadas
  e verificadas
- Impacto operacional: Pode exigir mudanças de configuração e deploy
- Apoio: Engenharia de plataforma

### F3-04: Teste de resposta a incidente: credencial comprometida e imagem maliciosa

- Prioridade: Alta
- Responsável: Engenharia de segurança
- Dependências: F2-03, F2-04
- Riscos: Teste ser confundido com incidente real e escalar desnecessariamente; ferramenta
  de teste deixar artefato no ambiente
- Esforço: 2,0 pessoa-dias
- Critério de conclusão: Dois cenários executados em ambiente de teste: (a) credencial de
  serviço detectada como comprometida e rotacionada, acesso é revogado e evidência é
  coletada em menos de 1 hora; (b) imagem com assinatura inválida é detectada pelo Kyverno,
  alerta dispara, container não é admitido, e investigação é documentada; playbook de
  resposta atualizado com os aprendizados
- Impacto operacional: Apenas ambiente de teste
- Apoio: Engenharia de plataforma

### F3-05: Revisão de vulnerabilidades e atualização de dependências (segunda rodada)

- Prioridade: Média
- Responsável: Engenharia de aplicação
- Dependências: F2-06
- Riscos: Nova vulnerabilidade crítica aparecer e exigir correção urgente; janela de
  atualização conflitar com preparação da auditoria
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Segunda varredura completa executada; vulnerabilidades novas
  tratadas conforme política de severidade; dependências atualizadas para a versão estável
  mais recente compatível; relatório comparativo com a varredura da Fase 1; cobertura de
  Java, Go e Python
- Impacto operacional: Build e deploy de atualização

### F3-06: Polimento de alertas e redução de ruído

- Prioridade: Média
- Responsável: Engenharia de plataforma
- Dependências: F1-09, F2-09
- Riscos: Alerta importante ser silenciado junto com ruído; threshold errado esconder
  incidente
- Esforço: 2,0 pessoa-dias
- Critério de conclusão: Nenhum alerta com mais de 5 disparos por semana sem ação humana;
  alertas classificados por severidade (P1 a P4) com procedimento de resposta para cada
  nível; falsos positivos reduzidos em 80% em relação à linha de base
- Impacto operacional: Ajuste de thresholds e remoção de alertas redundantes

### F3-07: Atualização da matriz de controles e manifesto de evidências para auditoria real

- Prioridade: Alta
- Responsável: Engenharia de segurança
- Dependências: F3-02, F3-03
- Riscos: Evidência com hash quebrado por mudança de arquivo; documentação incompleta
  para algum controle obrigatório
- Esforço: 2,0 pessoa-dias
- Critério de conclusão: Matriz de controles completa com status Comprovado ou Validado
  estaticamente para cada item; manifesto de evidências com hash SHA-256 verificado para
  cada arquivo; instrução de verificação reproduzível para cada evidência; pasta audit/
  pronta para entrega
- Impacto operacional: Nenhum; documentação e verificação

### F3-08: Relatório executivo e apresentação para diretoria

- Prioridade: Alta
- Responsável: Líder de plataforma
- Dependências: F3-07
- Riscos: Relatório não responder às perguntas do regulador; métrica sem contexto
- Esforço: 3,0 pessoa-dias
- Critério de conclusão: Relatório executivo com: escopo, cronograma realizado, indicadores
  (linha de base, meta e valor atual), vulnerabilidades corrigidas, incidentes do período,
  resultado da auditoria simulada, gaps e plano de remediação, e próximos passos;
  apresentação de 30 minutos ensaiada com o time
- Impacto operacional: Nenhum

### F3-09: Definição do processo de conformidade contínua pós-90 dias

- Prioridade: Média
- Responsável: Engenharia de segurança
- Dependências: F3-07
- Riscos: Processo ser abandonado após a auditoria; automação depender de pessoa específica
- Esforço: 2,0 pessoa-dias
- Critério de conclusão: Processo documentado com: frequência de varredura, revisão de
  exceções, atualização de políticas, rotação de segredos, teste de recuperação, revisão
  de acessos; responsável por cada rotina; calendário anual; integração com o ciclo de
  auditoria regulatória
- Impacto operacional: Nenhum; institucionalização da rotina

### F3-10: Revisão de arquitetura de segurança e atualização do modelo de ameaças

- Prioridade: Média
- Responsável: Engenharia de plataforma
- Dependências: F3-04, F3-05
- Riscos: Ameaça nova não coberta pelos controles atuais; revisão consumir tempo que
  seria usado na remediação
- Esforço: 2,0 pessoa-dias
- Critério de conclusão: Modelo de ameaças atualizado com os controles implantados;
  ameaças residuais classificadas; recomendações para o próximo ciclo; documento versionado
  no repositório
- Impacto operacional: Nenhum


## Marcos e critérios de avanço entre fases

### Entrada na Fase 2 (dia 31)

- BreakGlass testado e MFA obrigatório nos usuários privilegiados
- Segredos expostos rotacionados, começando por produção
- Chaves IAM sem uso há mais de 90 dias desativadas
- Actuator fora de exposição pública
- WAF em contagem na API Pix
- Gitleaks executando em todo pull request
- CloudTrail protegido e evidências da semana 1 registradas
- Investigação concluída, ou incidente aberto e em tratamento
- Pipeline sem acesso direto ao cluster nos serviços migrados
- Uso da RSFN e situação do ambiente Pix confirmados
- Calendário da folha em uso
- Nenhum segredo no código atual, e todos os que estão no histórico do Git já revogados
- Gate determinístico em execução (warn na primeira semana)
- Primeiras evidências coletadas e com hash
- Linha de base de indicadores medida
- Nenhuma vulnerabilidade crítica com correção disponível sem correção

### Entrada na Fase 3 (dia 61)

- Histórico do Git limpo nos repositórios afetados
- Políticas Kyverno em Deny para não root e assinatura
- WAF em block para regras validadas
- Argo CD gerenciando produção com promoção por digest
- Separação do Pix iniciada, ou decisão de que a regra não se aplica documentada e validada
- JVM ajustada e zero OOMKilled nos últimos 7 dias
- Teste de recuperação de RDS, MongoDB e EKS executado com sucesso
- Migração para Identity Center concluída (zero usuários IAM administrativos)
- NetworkPolicy restritiva em produção

### Pronto para auditoria (dia 90)

- Auditoria simulada executada e gaps resolvidos
- Matriz de controles completa e verificada
- Relatório executivo entregue
- Processo de conformidade contínua definido


## Capacidade por papel

Cada profissional tem 80% do tempo disponível para o plano (descontados férias, suporte,
reuniões e outras atividades). A soma do esforço das atividades atribuídas ao papel não
pode exceder 85% da capacidade por fase.

A equipe conta com os seguintes profissionais:

Papel: Engenharia de plataforma
  Pessoas: 3 (Fase 1, com reforço temporário de uma pessoa dos times de produto), 2 (Fase 2)
  e 1,5 (Fase 3, uma pessoa emprestada para segurança)
  Capacidade por fase (80%): 44,0 / 32,0 / 24,0 pessoa-dias (o reforço entra na semana 2)
  Teto de 85% por fase: 37,4 / 27,2 / 20,4 pessoa-dias

Papel: Engenharia de segurança
  Pessoas: 1 (Fases 1 e 2), 1,5 (Fase 3, com reforço de plataforma)
  Capacidade por fase (80%): 16,0 / 16,0 / 24,0 pessoa-dias
  Teto de 85% por fase: 13,6 / 13,6 / 20,4 pessoa-dias

Papel: Engenharia de aplicação
  Pessoas: 1
  Capacidade por fase (80%): 16,0 / 16,0 / 16,0 pessoa-dias
  Teto de 85% por fase: 13,6 / 13,6 / 13,6 pessoa-dias

Papel: Líder de plataforma
  Pessoas: 1 (meio período dedicado ao plano)
  Capacidade por fase (80%): 8,0 / 8,0 / 8,0 pessoa-dias
  Teto de 85% por fase: 6,8 / 6,8 / 6,8 pessoa-dias


### Semana 1 (esforço por papel)

Engenharia de plataforma: S1-01 (2,2) + S1-02 (2,0) + S1-05 (1,5) + S1-06 (1,0) = 6,7
  Capacidade semanal: 8,0 (2 pessoas x 5 dias x 80%), teto 6,8. Ok (6,7), sem folga para imprevistos

Engenharia de segurança: S1-03 (1,0) + S1-07 (1,5) + S1-08 (0,9) = 3,4
  Capacidade semanal: 4,0 (1 pessoa x 5 dias x 80%), teto 3,4. Ok (3,4), sem folga para imprevistos

Engenharia de aplicação: S1-04 (0,5) = 0,5
  Capacidade semanal: 4,0 (1 pessoa x 5 dias x 80%), teto 3,4. Ok (0,5)

Líder de plataforma: S1-09 (0,5) = 0,5
  Capacidade semanal: 2,0 (meio período x 5 dias x 80%), teto 1,7. Ok (0,5)


### Fase 1 (esforço por papel)

A investigação (F1-12) entrou antes da limpeza do histórico do Git, que passou para a Fase 2 (F2-11). Trocar os
segredos expostos reduz o risco agora; limpar o histórico não invalida um segredo já copiado.

A semana 1 faz parte dos dias 1 a 30. O total abaixo soma as atividades S1 e F1. Sem o reforço
temporário em plataforma, a Fase 1 passaria de 100% da capacidade. Se ele não for aprovado, a
F1-09 e a F1-05 passam para a Fase 2, e a F1-13 fica restrita ao time piloto.

Engenharia de plataforma: F1-01 (3,0) + F1-04 (4,0) + F1-05 (3,0) + F1-06 (4,0) +
  F1-07 (4,0) + F1-09 (3,0) + F1-13 (5,0) + F1-15 (1,5) + F1-17 (1,5) + F1-18 (2,0) = 31,0
  Com a semana 1 (6,7): 37,7. Capacidade: 44,0 (2 pessoas na semana 1 e 3 nas outras três), teto
  37,4. Passa 0,3 do teto: a F1-17 começa na última semana e termina no início da Fase 2

Engenharia de segurança: F1-02 (3,0) + F1-08 (3,0) + F1-12 (2,0) + F1-14 (2,0) = 10,0
  Com a semana 1 (3,4): 13,4. Capacidade: 16,0, teto 13,6. Ok (13,4), sem folga para imprevistos

Engenharia de aplicação: F1-03 (6,0) + F1-10 (4,0) + F1-11 (3,0) = 13,0
  Com a semana 1 (0,5): 13,5. Capacidade: 16,0, teto 13,6. Ok (13,5), sem folga para imprevistos

Líder de plataforma: F1-16 (3,0) = 3,0
  Com a semana 1 (0,5): 3,5. Capacidade: 8,0, teto 6,8. Ok (3,5)


### Fase 2 (esforço por papel)

Engenharia de plataforma: F2-03 (2,0) + F2-04 (2,5) + F2-05 (4,0) + F2-08 (1,5) +
  F2-09 (3,0) + F2-10 (4,0) + F2-12 (6,0) = 23,0
  Capacidade: 32,0, teto 27,2. Ok (23,0)

Engenharia de segurança: F2-06 (2,0) + F2-07 (4,0) + F2-11 (3,0) = 9,0
  Capacidade: 16,0, teto 13,6. Ok (9,0)

Engenharia de aplicação: F2-01 (3,0) + F2-02 (3,0) + F2-13 (3,0) = 9,0
  Capacidade: 16,0, teto 13,6. Ok (9,0)

Líder de plataforma: 0,0
  Capacidade: 8,0, teto 6,8. Ok (0,0)


### Fase 3 (esforço por papel)

Engenharia de plataforma: F3-06 (2,0) + F3-10 (2,0) = 4,0
  Capacidade: 24,0, teto 20,4. Ok (4,0)

Engenharia de segurança: F3-01 (3,0) + F3-02 (3,0) + F3-03 (4,0) + F3-04 (2,0) +
  F3-07 (2,0) + F3-09 (2,0) = 16,0
  Capacidade: 24,0, teto 20,4. Ok (16,0)

Engenharia de aplicação: F3-05 (3,0) = 3,0
  Capacidade: 16,0, teto 13,6. Ok (3,0)

Líder de plataforma: F3-08 (3,0) = 3,0
  Capacidade: 8,0, teto 6,8. Ok (3,0)


## Indicadores de sucesso

Os indicadores têm linha de base medida a partir da semana 1 (F1-08). Nenhum número é inventado;
todos estão marcados como "a medir".

- Usuários IAM administrativos ativos
  Linha de base: A medir na semana 1
  Meta: Zero (com exceções documentadas, aprovadas e com prazo)

- Segredos detectados por Gitleaks
  Linha de base: A medir na semana 1
  Meta: Zero

- Vulnerabilidades críticas com correção disponível
  Linha de base: A medir na semana 1
  Meta: Zero

- Vulnerabilidades altas com correção disponível
  Linha de base: A medir na semana 1
  Meta: Zero

- Imagens executando como root
  Linha de base: A medir na semana 1
  Meta: Zero

- OOMKilled por semana
  Linha de base: A medir na semana 1
  Meta: Zero

- Tempo médio para correção de vulnerabilidade crítica
  Linha de base: A medir na semana 1
  Meta: Menor ou igual a 7 dias

- Cobertura de evidências na matriz de controles
  Linha de base: A medir na semana 1
  Meta: 100%

- Tempo de recuperação de desastre (RDS)
  Linha de base: A medir na semana 1
  Meta: Menor ou igual a 4 horas

- Tempo de resposta a incidente de credencial
  Linha de base: A medir na semana 1
  Meta: Menor ou igual a 1 hora

- Falsos positivos em alertas de segurança
  Linha de base: A medir na semana 1
  Meta: Redução de 80%


## Riscos do plano e respostas

### R1: Equipe insuficiente para a carga de trabalho

Probabilidade alta, impacto alto. As estimativas foram ajustadas e estão dentro da
capacidade de cada papel, mas com pouca folga na Fase 1 para Engenharia de plataforma.
Resposta: priorizar atividades críticas e altas; cortar ou adiar atividades médias se
houver estouro; líder de plataforma assume atividades médias de plataforma se necessário;
reforço de plataforma para segurança na Fase 3 já previsto.

### R2: Vulnerabilidade crítica sem correção disponível

Probabilidade média, impacto alto. Resposta: mitigação por WAF, network policy ou
configuração; documentar risco residual e levar ao comitê de segurança para aceite
formal com prazo.

### R3: Resistência dos times de desenvolvimento ao gate bloqueante

Probabilidade alta, impacto médio. Resposta: comunicação prévia com exemplos; período
inicial de 1 semana com gate em warn, não em block; canal de suporte dedicado na primeira
semana de bloqueio.

### R4: Serviço de IA indisponível durante a integração dos agentes

Probabilidade média, impacto baixo. Resposta: serviço de IA desacoplado, timeout e
erro explícito; nenhuma decisão depende da IA; integração pode ser adiada sem impacto
no gate ou na segurança.

### R5: Auditoria simulada revelar lacuna que exija mudança de arquitetura

Probabilidade baixa, impacto alto. Resposta: executar simulação no dia 75 (F3-02),
deixando 15 dias para remediação; lacuna arquitetural que não puder ser resolvida em
15 dias vai para o plano do próximo ciclo com aceite do compliance.

### R6: Repositórios do Bitbucket com pipelines diferentes entre si

Probabilidade média, impacto médio. Resposta: um modelo único de pipeline chama os mesmos
scripts de varredura e o mesmo gate desta demonstração; o check do gate é exigido no merge;
repositório fora do modelo não recebe a role que publica no ECR.

### R7: Incidente de produção real durante o plano

Probabilidade média, impacto alto. Resposta: incidente real tem prioridade sobre
atividades do plano; recalcular cronograma ao final do incidente; líder de plataforma
renegocia prazos com o diretor de tecnologia.
