# Runbook: vulnerabilidade crítica

## Quando usar

O gate bloqueou uma vulnerabilidade crítica, ou surgiu uma falha grave com exploração ativa em um componente em uso.

## Impacto

Depende da exposição. Uma falha na API pública com exploração ativa é um incidente. Uma falha em componente não usado ainda precisa de
correção, mas pode ter outra urgência. **A nota da vulnerabilidade, sozinha, não define a prioridade.**

## Primeiros 5 minutos

1. Guarde a decisão do gate e os relatórios. Os do CI ficam nos artefatos da execução.
2. Anote CVE ou regra, componente, versão, imagem por digest, ambientes e se há sinais de exploração.
3. Se a falha está exposta e há exploração ativa, abra um incidente e comece a contenção **sem esperar a correção**.
4. Não desligue o scanner, não altere a severidade e não crie exceção só para deixar o pipeline verde.

## Diagnóstico

Rode a mesma varredura do CI na raiz do repositório:

```bash
security/scripts/scan.sh source security/reports/source
python3 security/gate/gate.py --stage source --reports security/reports/source \
  --output security/reports/gate-source.json --commit "$(git rev-parse HEAD)"
```

- Código 0: aprovado. Código 1: bloqueado por achado. Código 2: relatório, política ou exceção inválida. O código 2 **também bloqueia**.
- O campo `blocked` do arquivo de saída traz o achado exato e o motivo.

Depois, responda com evidências:

1. O componente está na imagem em uso? Confira pelo SBOM do **digest**, e não pela tag.
2. A parte vulnerável é usada? Um atacante externo consegue alcançá-la? Precisa de login?
3. Existe exploração conhecida? Há sinais nos logs desde que a versão foi publicada?
4. Há versão corrigida na linha de versão em uso? A injeção de SQL do driver do PostgreSQL (CVE-2024-1597), por exemplo,
   foi corrigida em seis linhas, da 42.2.28 à 42.7.2. O gate mostra a lista no campo `blocked`.

O agente `vulnerability-intelligence` pode ajudar a priorizar e recomendar a correção. **Ele não pode dispensar o achado, aprovar
exceção nem liberar o deploy.** Uma pessoa confere as evidências citadas.

## Contenção

Escolha a menor medida que reduza a exposição, com responsável e forma de desfazer: desativar a função afetada, restringir a rota
no ALB ou no WAF, reduzir o tráfego ou isolar o componente por NetworkPolicy, sempre pelo fluxo aprovado.

Uma regra do WAF pode ser contornada e **não substitui a correção**. Se houver sinal de exploração, use também
`docs/runbooks/segredo-exposto.md` e, para voltar a uma versão sem a falha, `docs/runbooks/rollback.md`.

## Recuperação

### Corrigir (caminho padrão)

1. Atualize, remova ou substitua o componente em um PR próprio.
2. Rode `scripts/verify.sh` e confira se o gate retorna código 0.
3. Siga o fluxo normal de revisão, assinatura e promoção. A urgência reduz o tempo de espera, mas **não retira controles**.
4. Promova o digest corrigido e confirme a versão em cada ambiente.

### Exceção (último recurso)

Só vale quando existe falso positivo comprovado ou quando não há correção imediata e o risco **já foi reduzido por uma medida
verificada**. Ela nunca serve para esconder uma falha explorável. O gate exige, em `security/policies/exceptions.toml`:

- `tool`, `id` e `component` exatos, sem curinga. Copie os valores do campo `blocked`. Para dependência e pacote, `component`
  inclui a versão.
- `kind` igual a `risk-accepted` (até 30 dias) ou `false-positive` (até 90 dias). Achado **crítico: no máximo 15 dias** nos dois casos.
- Justificativa com pelo menos 40 caracteres, chamado, datas e quem pediu.
- Aprovadores humanos listados em `security/policies/gate.toml` e diferentes de quem pediu. Achado **crítico: dois aprovadores**.
- Revisão do PR pelo time de segurança. O nome no arquivo, sozinho, não prova a aprovação.

Segredo exposto nunca pode ser aceito como risco. Quando a exceção vence, o gate volta a bloquear até haver uma nova avaliação.

## Como confirmar que resolveu

- O gate da imagem corrigida retorna 0, e o SBOM não tem mais a versão vulnerável.
- O digest em uso em cada ambiente é o corrigido.
- Não há novos sinais de exploração, e as medidas temporárias foram retiradas com segurança.
- A varredura seguinte passa **sem** uma exceção para esse achado.

Se a liberação usou uma exceção, o incidente continua aberto até a correção, com revisão antes do vencimento.

## Evidências a guardar

Relatórios e decisão do gate, com hashes; SBOM; digests; linha do tempo; análise de exposição; PR; aprovações e testes. Se a IA foi
usada, guarde também a análise e a revisão humana.

## Quem acionar

- Dono do serviço e engenharia de segurança em todos os casos.
- Plataforma, se for preciso restringir rota, rede ou imagem.
- Coordenador do incidente, jurídico e compliance, se houver sinal de exploração. **Validar as obrigações com eles.**

## Depois do incidente

Descubra por que a falha chegou tão longe e quanto tempo levou para corrigi-la. Melhore testes, inventário, atualização de dependências
ou critérios, com responsável e prazo. Remova do arquivo as exceções que o gate listar como sem uso.
