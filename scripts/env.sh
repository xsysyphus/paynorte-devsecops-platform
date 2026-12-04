# Carregue com: source scripts/env.sh
# Põe as ferramentas fixadas do projeto na frente do PATH, só neste shell.
PAYNORTE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PAYNORTE_ROOT
export JAVA_HOME="$PAYNORTE_ROOT/.tools/jdk"
export PATH="$PAYNORTE_ROOT/.tools/bin:$JAVA_HOME/bin:$PAYNORTE_ROOT/.tools/maven/bin:$PATH"
