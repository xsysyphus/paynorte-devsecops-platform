# Runbook: rollback

## Quando usar

Uma versão promovida causou falha e há uma versão anterior comprovadamente boa para recuperar o serviço.
A volta de versão é feita pelo Git, nunca por alteração direta no cluster: o Argo CD desfaria a mudança manual.

O rollback pelo Git foi ensaiado no laboratório com a API respondendo o tempo todo (`scripts/lab/gitops.sh`).

Escolha sempre o commit de destino. Desfazer duas vezes o último commit também desfaz o rollback e pode pedir de novo
uma imagem sem assinatura. Nesse caso o Kyverno recusa a imagem, e as réplicas anteriores continuam no ar.

## Impacto

O rollback muda a imagem, mas não desfaz migrações do banco.
Se o esquema atual não for compatível com a versão anterior, não volte: corrija para frente.
Uma imagem anterior sem assinatura válida ou com vulnerabilidade crítica não pode ser usada.

O commit de destino traz de volta tudo o que estava nele: manifests, políticas do Kyverno e observabilidade.

## Primeiros 5 minutos

1. Comece a contenção antes da investigação completa, pelo fluxo de mudança aprovada.
2. Acione o dono do serviço e a plataforma. Preserve as trilhas existentes sem atrasar a contenção.
3. Registre ambiente, sintomas, início do problema, commit publicado e digest em execução.
4. Identifique o commit anterior bom no histórico, sem assumir que a versão anterior é segura.
5. Confira a compatibilidade do esquema do banco antes de decidir pelo rollback.
6. Não crie exceção, aumente limite, silencie alerta ou desligue controle para deixar o painel ou o pipeline verde.

## Diagnóstico

Estado das aplicações e commit que cada uma está seguindo:

```bash
scripts/lab/argocd.sh status
```

Histórico publicado e digest da API em cada commit. O Git do laboratório fica em `lab-secrets/gitops`:

```bash
git -C lab-secrets/gitops log --oneline -10
git -C lab-secrets/gitops show COMMIT:kubernetes/overlays/dev/kustomization.yaml | grep digest
```

Imagem que os pods estão rodando de fato:

```bash
export KUBECONFIG=lab-secrets/kubeconfig
kubectl get pods --namespace paynorte-dev --selector app.kubernetes.io/name=payments-api \
  --output custom-columns='POD:.metadata.name,IMAGEM:.status.containerStatuses[0].imageID'
```

## Rollback

```bash
scripts/lab/argocd.sh rollback COMMIT
```

O script:

1. Recusa commit que não faz parte do histórico publicado.
2. Confere com o cosign a assinatura da imagem daquele commit. Sem assinatura válida, para antes de publicar.
3. Cria um commit novo com o conteúdo do commit escolhido. O histórico só avança: nada é reescrito.
4. Espera o Argo CD sincronizar todas as aplicações com esse commit.

Antes de rodar, passe o digest de destino pela varredura e pelo gate de imagem. Uma versão que era boa na semana
passada pode ter vulnerabilidade crítica publicada depois.

Em produção, o mesmo fluxo vale por PR no repositório de GitOps, com revisão de outra pessoa.

## Como confirmar que resolveu

- `scripts/lab/argocd.sh status` mostra todas as aplicações em `Synced` e `Healthy` no commit do rollback.
- Os pods mostram o digest aprovado, e a assinatura foi conferida pelo script.
- A nova varredura passou pelo gate, sem vulnerabilidade crítica.
- Os sintomas que motivaram a volta não reaparecem nos painéis, nos alertas e nos logs.
- O serviço funciona com o esquema atual, sem desfazer migração.

## Evidências a guardar

Guarde os commits atual e de destino, os digests, a saída do rollback, os relatórios e a decisão do gate.
Registre compatibilidade do banco, contenção, horário, responsável, consultas e resultado da recuperação.
Mantenha logs e demais evidências em local restrito, sem valores sensíveis.

## Quem acionar (papéis)

- Dono do serviço: sintomas, compatibilidade e decisão entre rollback e correção para frente.
- Plataforma: contenção aprovada e sincronização.
- Engenharia de segurança: assinatura, vulnerabilidades e suspeita de comprometimento.
- Coordenador do incidente: coordenação das decisões quando houver incidente.

## Depois do incidente

Corrija a causa em PR, revise os testes e preserve a ligação entre promoção, rollback e evidências.
Registre ações de melhoria com responsável e prazo, sem retirar controles para facilitar futuras promoções.
