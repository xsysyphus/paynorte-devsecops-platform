# Laboratório na AWS

O mesmo laboratório do `scripts/lab`, com Kind, Argo CD, Kyverno, a API e a observabilidade, numa máquina da AWS em
us-east-2. Ao contrário dos outros ambientes, este foi aplicado de verdade.

## Como é

- **Sem internet:** a rede não tem internet gateway nem NAT. A máquina só alcança os endpoints privados do Session Manager e,
  pelo endpoint do S3, o repositório de pacotes do Amazon Linux e o bucket de artefatos, e só para ler.
- **Sem porta aberta:** nenhuma regra de entrada e nenhuma chave SSH. O acesso é pelo Session Manager.
- **Imagens:** um espelho local entrega as 13 imagens de terceiros do laboratório com o mesmo digest dos manifests, e a imagem
  da API é a que passou no `scripts/lab/images.sh`. O espelho é montado nesta máquina, que tem internet, e enviado pelo bucket.
- **Máquina:** m7i-flex.large, com 2 vCPUs e 8 GiB, o maior tipo que o plano gratuito da AWS aceita. O disco de 50 GB e o bucket
  usam uma chave KMS própria. O registro de tráfego da VPC vai para o bucket.
- **Custo:** cerca de US$ 3,20 por dia ligada e US$ 0,90 desligada, que são os endpoints e o disco. Um orçamento de US$ 50 por mês
  avisa por e-mail quando a previsão passa de 80%, sem contar os créditos.

## Comandos

```bash
scripts/lab/aws.sh bootstrap   # uma vez: bucket do estado do Terraform, com versionamento e criptografia
scripts/lab/aws.sh plan        # grava o plan em lab-secrets/aws/tfplan e mostra o resumo
scripts/lab/aws.sh apply       # aplica o plan gravado
scripts/lab/aws.sh publish     # envia ao bucket o espelho, as ferramentas, a evidência da imagem e o código
scripts/lab/aws.sh setup       # instala ou atualiza o laboratório na máquina
scripts/lab/aws.sh shell       # terminal na máquina, como o usuário paynorte
scripts/lab/aws.sh stop        # desliga a máquina; start religa a máquina e o cluster
```

A conta fica em `lab-secrets/aws/conta` e o e-mail do orçamento em `lab-secrets/aws-alerta-email`, fora do Git. O `shell` e o
`tunnel` precisam do `session-manager-plugin` da AWS. Ele pode ser instalado sem root:

```bash
curl -fsSLo /tmp/smp.deb https://s3.amazonaws.com/session-manager-downloads/plugin/latest/ubuntu_64bit/session-manager-plugin.deb
dpkg-deb -x /tmp/smp.deb ~/.local/session-manager-plugin
ln -sf ~/.local/session-manager-plugin/usr/local/sessionmanagerplugin/bin/session-manager-plugin ~/.local/bin/
```

## Limites

- O estado do Terraform fica no S3 sem trava: a guarda da conta proíbe apagar objetos, e soltar a trava é apagar o arquivo
  dela. Só uma pessoa opera este ambiente.
- A mesma guarda proíbe apagar recursos com a credencial do laboratório. Desmontar é com o dono da conta.
- A varredura do Trivy, o gate e os agentes de IA continuam no CI e nesta máquina: eles precisam de internet.
