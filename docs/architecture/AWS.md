# Arquitetura AWS (proposta)

Os módulos em `infrastructure/aws` passam por `terraform test` em todo PR e por um plan real dos quatro ambientes nos PRs que
mudam a infraestrutura. O
[README da infraestrutura](../../infrastructure/aws/README.md) mostra o módulo de cada parte. Custos e limites
precisam ser confirmados na [calculadora da AWS](https://calculator.aws/) com a região e o volume reais.

## Contas

Use AWS Organizations, com contas separadas para dev, hml, prd, segurança, logs e rede. O objetivo é que um problema em dev
fique na conta de dev e que as trilhas fiquem numa conta que quem administra produção não controla. SCPs impedem desligar CloudTrail, GuardDuty e Config, criar chave de
acesso para pessoas e contornar o Object Lock.

## Acesso das pessoas

- **Identity Center com MFA**, conectado ao diretório da empresa. O acesso é dado a grupos, nunca a pessoas.
- **Permission sets por função**, com sessão de 1 a 4 horas: leitura, operação, auditoria de segurança e BreakGlass.
- **BreakGlass:** sem atribuição no dia a dia. Na emergência, a atribuição é criada com aprovação registrada e removida no fim;
  cada sessão dura 1 hora. Alarme imediato, revisão no dia seguinte e teste trimestral.
- **Se o IdP cair:** um usuário de emergência fora do IdP, sem chave de acesso, com MFA físico guardado em cofre e alarme a cada
  login. Ele entra no mesmo teste trimestral.
- **Access Analyzer:** aponta acesso externo e permissões sem uso há 90 dias, que entram na revisão trimestral.
- **Kubernetes:** acesso por EKS Access Entries, sem o ConfigMap `aws-auth` e sem administrador permanente.

### Migração dos usuários administrativos

1. Criar e **testar o BreakGlass** e exigir MFA de quem já tem acesso privilegiado.
2. Inventariar usuários, chaves, último uso, serviços acessados e responsável. Separar pessoas, sistemas e chaves sem dono.
3. Para pessoas, criar o permission set pelo uso real, e não copiar a política administrativa. Para sistemas, usar role.
4. Começar por um time piloto, com os dois acessos em paralelo por um período curto.
5. **Desativar** as chaves, sem apagá-las. Acompanhar erros e CloudTrail por um período que inclua rotinas mensais.
6. Se algo crítico parar, reativar só a chave afetada, com prazo, responsável e registro.
7. Apagar chaves, login de console, políticas e usuário. Só então avançar para a próxima onda.
8. Bloquear a criação de novas chaves de pessoas com SCP. Exceções precisam de aprovação e prazo.

Desativar uma chave não encerra sessões temporárias já emitidas. Em suspeita de comprometimento, revogue também as sessões.

## Acesso dos sistemas

- **GitHub Actions:** OIDC com `aud` e `sub` exatos, limitado ao environment `release`. O `sub` inclui os IDs do dono e do
  repositório, padrão em repositórios criados depois de 15/07/2026. A role só publica no ECR e não acessa o EKS.
- **Pods:** EKS Pod Identity, com uma role por carga. É mais simples que IRSA, porque não exige um provedor OIDC por cluster.
  O IRSA continua sendo a alternativa quando o Pod Identity não for compatível com a carga.
- **Nós:** só as permissões para entrar no cluster e baixar imagens. O CNI usa role própria. Com IMDSv2 e um salto, pods comuns não
  alcançam as credenciais do nó.

## Rede e EKS

- VPC com três zonas. Subnets públicas só para ALB e NAT, privadas para os nós e de dados sem rota para a internet.
- API do EKS **só privada**, acessada por VPN ou rede corporativa. Todos os logs do control plane vão para o CloudWatch com KMS.
- Nós Bottlerocket x86, compatíveis com as imagens do pipeline. Os discos do sistema **e dos containers** usam KMS.
- VPC CNI com NetworkPolicy, Pod Security `restricted` e Kyverno com várias réplicas.
- Endpoints privados para ECR, STS, Logs, Secrets Manager, KMS, SQS, SNS e Pod Identity, além do endpoint do S3.
- Kubernetes 1.36, com suporte padrão até 2 de agosto de 2027, segundo o
  [calendário da AWS](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html). A versão precisa ser atualizada
  antes disso, para evitar o suporte estendido, que é mais caro.

## Dados e mensagens

Esta seção é só arquitetura: RDS, MongoDB, SQS e SNS da aplicação ainda não têm módulos Terraform.

- **RDS PostgreSQL:** Multi-AZ, KMS, TLS com verificação do certificado, backup com recuperação por período, acesso só pelos pods
  autorizados e proteção contra exclusão.
- **MongoDB:** o serviço precisa ser identificado no inventário (Atlas, DocumentDB ou instância própria). Depois, aplicar conexão
  privada, TLS, criptografia, backup testado e auditoria. DocumentDB não é MongoDB e exige teste de compatibilidade.
- **SQS e SNS:** KMS, TLS, políticas por recurso, DLQ com alerta e consumidores idempotentes. A fila padrão pode entregar a mesma
  mensagem mais de uma vez. Reprocessar uma DLQ de pagamentos ou de folha exige conciliação antes.
- **Secrets Manager:** o Terraform cria o segredo **sem valor**, que nunca entra no state. Só as roles autorizadas leem. A rotação usa
  dois usuários do banco quando não pode haver interrupção.

## API Pix

Caminho: **WAF, ALB, pod e aplicação**.

1. **WAF:** lista de IPs maliciosos, regras comuns, entradas perigosas e SQL Injection. Esses grupos começam em **contagem**. Depois de analisar
   os falsos positivos, passam a bloquear, um de cada vez.
2. **Rate limit:** um limite geral por IP e outro para a consulta de chaves Pix, ambos com resposta 429 desde o início. Os valores são
   iniciais e dependem da medição do tráfego. Clientes atrás do mesmo IP podem ser afetados.
3. **Bot Control:** opcional e limitado à rota do Pix, porque tem custo adicional. Deve ser ativado se os dados mostrarem que vale a pena.
4. **Shield:** o Standard já vem incluído. O Advanced depende da análise de risco, porque tem custo fixo alto e compromisso de contratação.
5. **Aplicação:** limite por cliente autenticado e pelo resultado da consulta. É o controle principal contra enumeração.
6. **Logs do WAF:** sem cabeçalhos de autorização, cookies e caminho. O corpo da requisição não entra nesses logs.
7. **Resposta:** alarme de bloqueios na consulta de chaves, plano de resposta a incidentes e agente de incidentes como apoio. Uma
   pessoa aprova qualquer mudança.

## Detecção e auditoria

- **Alcance do código atual:** `infrastructure/aws/modules/security-baseline` protege cada conta separadamente. A trilha da organização,
  em uma conta de logs separada, é o próximo passo e ainda não tem código.
- **CloudTrail:** ações em todas as regiões, com validação de integridade, KMS e S3 com Object Lock. Eventos de dados são cobrados à parte
  e devem ser ativados para os recursos mais sensíveis.
- **GuardDuty:** ameaças na conta, logs do EKS e comportamento em execução.
- **Security Hub:** reúne os achados e compara com FSBP e CIS. Um resultado bom **não é certificação**.
- **Config:** histórico e desvios de configuração.
- **Inspector:** vulnerabilidades em imagens e instâncias. Complementa o Trivy no que já está em uso.
- **CloudWatch:** logs e alarmes de infraestrutura. O Prometheus cobre a aplicação e o cluster.
- **EventBridge e SNS:** enviam ao plantão achados graves, login do root, uso do BreakGlass e tentativas de desligar as
  trilhas. A região e o formato desses eventos precisam ser confirmados em uma conta real.

## Custos

Comparação qualitativa, do maior para o menor impacto provável. O uso real pode mudar essa ordem.

1. **Alto e sempre ligado:** nós do EKS, RDS Multi-AZ e MongoDB.
2. **Médio e sempre ligado:** control plane do EKS, NAT Gateway por zona (além do tráfego) e endpoints de interface, cobrados por endpoint e por zona.
   Em dev, um NAT e menos endpoints reduzem o custo, com menor disponibilidade.
3. **Cresce com o uso:** logs do CloudWatch, flow logs e logs do EKS, GuardDuty com Runtime Monitoring, Config, Security Hub, Inspector e
   eventos de dados do CloudTrail. Em ambientes com muitas mudanças ou tráfego, esse grupo pode passar dos anteriores.
4. **Médio ou baixo:** ALB, WAF (por regra e requisição), KMS, Secrets Manager, ECR, S3, SQS e SNS.
5. **Opcional e de custo relevante:** Bot Control e, principalmente, Shield Advanced.

Antes de implantar: estimar por ambiente, criar orçamento com alertas, exigir tags e definir a retenção por tipo de log. **Não reduza a
trilha de auditoria para economizar.**

## Antes da primeira implantação

1. Aprovar contas, regiões, faixas de rede, retenção, RTO, RPO e orçamento.
2. Criar o state remoto em S3, com criptografia, versionamento e lock, em conta separada.
3. Revisar o `terraform plan` salvo, em dev. Qualquer exclusão exige aprovação por recurso.
4. Testar BreakGlass, restauração dos bancos, alarmes e perda de uma zona antes de produção.
5. Validar regras regulatórias, privacidade, retenção e contratos com o jurídico e o compliance.
