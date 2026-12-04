# Runbook: segredo exposto

## Quando usar

Um token, senha, chave ou certificado apareceu em repositório, log, imagem, mensagem ou qualquer lugar sem autorização. Trate
como exposto mesmo que o repositório seja privado ou que o conteúdo já tenha sido apagado.

## Impacto

Quem copiou o segredo pode usá-lo até ele ser revogado. **Apagar o arquivo ou reescrever o histórico não desfaz a exposição.**

## Primeiros 5 minutos

1. **Conter vem primeiro.** Desative ou revogue o segredo agora. Não espere a investigação.
2. Se a revogação puder parar pagamentos, acione na hora o responsável pelo serviço e o coordenador do incidente. Eles decidem entre
   trocar a credencial com as duas versões ativas por poucos minutos ou aceitar a parada. Registre a decisão e o horário.
3. Anote, **sem copiar o valor**: tipo, dono, sistema, permissões, onde apareceu, desde quando e quem viu.
4. Não tire captura de tela com o segredo e não o cole em chat, chamado ou terminal compartilhado.
5. Preserve as trilhas que já existem, como CloudTrail, auditoria do GitHub e logs do banco. A revogação não apaga esses registros.

## Contenção por tipo

- **Chave IAM:** **desative**, sem apagar, para manter o identificador na investigação. Desativar não encerra sessões temporárias já
  emitidas: revogue também as sessões das roles que a chave podia assumir.
- **Sessão ou role da AWS:** revogue as sessões ativas e corrija a relação de confiança que permitiu o acesso.
- **Token do GitHub:** revogue o token e revise chaves SSH, chaves de deploy, webhooks, aplicativos e workflows criados no período.
- **Senha do banco:** faça a rotação no Secrets Manager e encerre as conexões antigas. Confirme que os pods já usam o valor novo. Nunca
  coloque a senha em um PR: o `ExternalSecret` guarda só a referência.
- **Chave que assina tokens da API:** retire a chave do JWKS, gere outra e considere inválidos todos os tokens assinados por ela.
- **Token do serviço de IA:** retire o hash do cliente em `PAYNORTE_AI_PRINCIPALS` e crie um novo token.

## Diagnóstico

Investigue **desde a criação ou a última rotação** do segredo, e não só desde a descoberta.

1. Monte a linha do tempo: criação, primeira exposição, descoberta e revogação.
2. Liste tudo o que a credencial podia acessar, inclusive outras roles e segredos.
3. Procure origem incomum, horários estranhos, leitura em massa, novos usuários, chaves ou políticas e tentativas de desligar logs.
4. Procure formas de manter o acesso. Revogar só a primeira chave não remove o que o invasor criou com ela.
5. Ausência de registro não prova ausência de uso. Anote as trilhas que não existiam ou já tinham expirado.

Para achar outras ocorrências sem mostrar os valores, rode na raiz do repositório:

```bash
source scripts/env.sh
gitleaks git --redact --no-banner --report-format json --report-path security/reports/gitleaks-incidente.json .
```

O comando termina com código 1 quando encontra segredos. O relatório ainda mostra arquivos e commits, então restrinja o acesso.

## Recuperação

1. Emita a nova credencial com menos permissões e duração menor. Prefira OIDC, Pod Identity ou acesso federado.
2. Atualize os consumidores pelo Secrets Manager e confirme cada um.
3. Remova o que o invasor criou e restaure as configurações alteradas, pelo Git ou por mudança aprovada.
4. **Só depois da revogação**, avalie reescrever o histórico do Git. Isso muda os commits, quebra clones e PRs e afeta a ligação com
   evidências e assinaturas. Planeje com os times, preserve uma cópia restrita para a investigação, se o jurídico autorizar, e peça ao
   provedor a limpeza de caches.

## Como confirmar que resolveu

- O segredo antigo é recusado, segundo o provedor ou um teste autorizado que não mostre o valor.
- As sessões derivadas foram encerradas, e não há acesso mantido pelo invasor.
- Os serviços funcionam com a credencial nova.
- A varredura não encontra outros segredos ativos. Se o histórico não foi reescrito, o Gitleaks ainda encontra o valor antigo e o
  gate continua bloqueando. **Segredo real nunca vira falso positivo nem risco aceito para liberar o pipeline.**
- Tentativas com a credencial antiga geram alerta pelo período definido pela equipe de segurança.

## Evidências a guardar

Linha do tempo, identificadores sem o valor secreto, trilhas preservadas com hash, decisões, aprovações, ações e testes. Use um local
restrito.

## Quem acionar

- Imediatamente: plantão de segurança, dono da credencial e responsável pelo serviço.
- Com sinal de acesso indevido: coordenador do incidente, jurídico, privacidade e compliance. Eles avaliam as comunicações
  obrigatórias. **Validar prazos e destinatários com o jurídico e o compliance.**

## Depois do incidente

Corrija a causa: credencial permanente, permissão excessiva, falta de detecção ou falha no processo. Cada ação precisa de responsável,
prazo e teste.
