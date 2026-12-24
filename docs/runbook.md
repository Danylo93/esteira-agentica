# Runbook operacional

## 1. Mac / Docker Desktop

Abra o Docker Desktop e confirme `docker info`. No Terminal (não na interface do Docker):
```bash
cd ~/Downloads/esteira-agentica
python3 --version
make tools
make up
make status
```

`make tools` usa Homebrew para Kind, kubectl, k9s e gh se estiverem ausentes. Se Homebrew não estiver instalado, siga https://brew.sh/; em Linux siga as instruções oficiais:
- https://kind.sigs.k8s.io/docs/user/quick-start/
- https://kubernetes.io/docs/tasks/tools/
- https://k9scli.io/topics/install/
- https://docs.docker.com/engine/install/

Não ative Kubernetes do Docker Desktop: o Kind já executa um cluster em containers separados. A disponibilidade depende da arquitetura do host e das imagens; comece com 1 node e mantenha pelo menos ~4 GB de memória disponível para o Docker.

```bash
make demo
make k9s
make logs
make port
# em outro terminal
curl http://localhost:18080/healthz
```

O teste de caos injeta uma imagem inexistente apenas no deployment demo. O controlador usa o estado dos pods pertencentes à ReplicaSet atual, espera a janela de falha, valida a revisão anteriormente saudável e aplica patch com teste de resourceVersion. A cada nova revisão observada saudável, atualiza a anotação last-known-good. Evita repetição por cooldown. Se não houver revisão saudável, não executa rollback. Reinicializar uma demo já recuperada dentro da janela de cooldown pode não disparar segunda recuperação; aguarde 5 minutos.

Caso o teste falhe, use `make status`, `make logs`; não faça rollback manual durante a prova. Para voltar manualmente após investigação:
```bash
kubectl --kubeconfig .agentic/kubeconfig -n agentic-lab rollout undo deployment/demo
```

## 2. GitHub

Crie um repositório privado novo (ou use outro repo onde tenha autorização). Em um terminal no diretório:
```bash
git init -b main
git add .
git commit -m "feat: esteira agentica"
gh auth login
gh repo create esteira-agentica --private --source=. --remote=origin --push
```
Se já existir repositório ou remote, não rode essa sequência; revise `git remote -v` e abra PR pela branch apropriada.

No GitHub:
- Actions > General: permita workflows e, se usar GITHUB_TOKEN para PR, habilite “Allow GitHub Actions to create and approve pull requests” conforme política da organização.
- Configure regra de proteção para a default branch: exija `Quality Gate · decisão Go/No-Go`, revisão humana e bloqueie push direto. Em projetos com o lab, exija também `SRE · integração Kubernetes e chaos test` quando executado.
- Há uma única pipeline: `Esteira Agentica CI/CD` (`.github/workflows/pipeline.yml`), ativada no push, PR, manual e a cada 2h.
- Architect detecta stacks; Build/QA/Docs e DevSecOps executam em paralelo. O scanner sempre usa Ubuntu, mesmo se os testes da aplicação exigirem macOS.
- O Orquestrador combina os relatórios e executa especialistas; o Quality Gate bloqueia CD se qualquer etapa obrigatória estiver incompleta ou apresentar falha.
- No caminho de falha, a remediação proposta executa retest e novo scan em jobs isolados. Reviewer libera a proposta apenas sem regressão e com todos os bloqueios resolvidos. Só branches confiáveis permitem publicar PR.
- O Issue Tracker registra problemas detalhados na default branch e metadados mínimos de PRs do próprio repo; ignora PRs de forks e não baixa artefatos de PR no job privilegiado.
- No caminho saudável, Kubernetes executa o teste efêmero se o lab estiver presente. CD só roda na default branch de repo privado, com integração aprovada, runner dedicado e opt-in. Execuções agendadas não fazem deploy; `AGENTIC_K8S_SCHEDULE=true` habilita smoke agendado.

PRs criados pelo GITHUB_TOKEN podem depender de aprovação do workflow. Para execução automática sem essa aprovação, use um token de GitHub App ou PAT fine-grained restrito ao repo com Contents e Pull requests: Read/write, armazenado no secret `AGENTIC_PR_TOKEN`. Não use token pessoal amplo; veja https://docs.github.com/en/actions/concepts/security/github_token. Faça merge manual após revisão. Issues não são fechadas automaticamente — confirme a solução. O arquivo .github/dependabot.yml agenda atualizações de dependências detectadas; no GitHub, ative Dependabot alerts e security updates conforme suas políticas. Dependabot cria PRs com lockfiles reais em vez de inventar versões. Não habilite auto-merge sem branch protection e política de atualização.

### Agentes com IA

Por padrão, análise por evidência determinística. Em Settings > Secrets and variables > Actions configure:
- Variable `AGENTIC_LLM_ENABLED=true`
- Variable `AGENTIC_LLM_BASE_URL=https://api.openai.com/v1` (ou endpoint compatível de sua escolha)
- Variable `AGENTIC_LLM_MODEL`: identificador exato de um modelo com Chat Completions.
- Secret `AGENTIC_LLM_API_KEY`: chave do provedor.

Para autorizar propostas de código, ajuste `.agentic.json` -> remediation.allow_ai_edits=true e limite allowed_prefixes. Mesmo ativado, exige revisão por outro papel, alterações delimitadas, checks objetivos e PR; não faz merge direto. O endpoint deve ser confiável. Evidências sanitizadas e trechos de código permitidos podem ser enviados ao provedor; para dados sensíveis, mantenha a IA remota desligada ou utilize provedor privado. Redação por padrões não garante anonimização completa. Não habilite em código com segredos.

Para testar com um servidor compatível local (por exemplo, Ollama com /v1), use AGENTIC_LLM_BASE_URL=http://127.0.0.1:11434/v1 e AGENTIC_LLM_MODEL com o nome de um modelo que você já tenha instalado. O runtime e o scanner são independentes disso.

Localmente, pode definir as mesmas variáveis no ambiente, sem salvar chaves no repo. Endpoint HTTP somente loopback; quando usar serviço local compatível, configure seu base URL e modelo. O plano registra explicações individuais em `.agentic/plan.json`. Se LLM falhar, mantém diagnóstico por evidência e correções determinísticas.

### CD do Mac
Não exponha kube-apiserver nem Docker pela internet. Configure runner self-hosted dedicado com label `agentic-lab` seguindo https://docs.github.com/en/actions/hosting-your-own-runners/managing-self-hosted-runners/adding-self-hosted-runners. Use somente num repositório privado e com branch protegida; não execute PRs/forks no runner. O runner precisa de Docker Desktop iniciado, ferramentas e PATH. Defina environment `local-lab` e variable `AGENTIC_LOCAL_CD=true`. O job de CD na pipeline verifica que o repositório é privado, roda só na default branch e repete a auditoria antes de atualizar o cluster. O Kind CI remoto é efêmero; não acessa seu Mac.

### Issues de runtime (opcional)
Por padrão o SRE registra JSON nos logs locais; não envia nada a terceiros.
Para publicação direta de incidentes, provisionar um token fine-grained com **Issues: write** apenas para o repo. Criar Secret Kubernetes de forma segura e configurar env `GH_TOKEN` via secretKeyRef, `GITHUB_REPOSITORY=owner/repo`, `AGENTIC_RUNTIME_ISSUES=true` no deployment do controlador. Não colocar o valor da chave em YAML versionado. O agente envia somente nome do deployment, revisão/sinais de falha mínimos; revoke quando não usar.

## 3. Adaptadores

Detecção automática de manifestos em até seis níveis: Node npm/pnpm/yarn, Python unittest, Maven, Gradle/Android, Go, .NET, Flutter e Swift. React Native e frontend recebem agente próprio. Python é configurado sempre; Node, Java, Go, .NET e Flutter são provisionados somente quando detectados. Versões podem ser ajustadas por AGENTIC_PYTHON_VERSION, AGENTIC_NODE_VERSION, AGENTIC_JAVA_VERSION, AGENTIC_GO_VERSION e AGENTIC_DOTNET_VERSION. Swift/Xcode seleciona macOS automaticamente. Para iOS, também é possível definir a variável `AGENTIC_RUNNER=macos-latest` e forneça um projeto explícito como:

```json
{
  "projects":[
    {
      "path":"ios",
      "kind":"ios-xcode",
      "steps":[
        {"name":"ios-test","category":"test","command":["xcodebuild","test","-scheme","MeuApp","-destination","platform=iOS Simulator,name=iPhone 17","CODE_SIGNING_ALLOWED=NO"]}
      ]
    },
    {
      "path":"backend",
      "kind":"python",
      "steps":[
        {"name":"install","category":"install","command":["python3","-m","pip","install","-r","requirements.txt"]},
        {"name":"tests","category":"test","command":["python3","-m","pytest","-q"]}
      ]
    }
  ],
  "security":{"block_severities":["HIGH","CRITICAL"]},
  "remediation":{"allow_ai_edits":false,"max_files":5,"allowed_prefixes":["backend/src/","ios/","docs/"]}
}
```

Os exemplos são para adaptar; substitua nomes de scheme, simulador e diretórios. Para containers, declare `containers: [{"name":"api","context":"backend","dockerfile":"backend/Dockerfile"}]`. O scanner constrói a imagem e lê seu tar exportado, sem montar Docker socket no scanner. O scan de imagens roda em Ubuntu na pipeline, mesmo que a aplicação use runner macOS. É possível configurar outros tipos de aplicação com argv explícito. O motor nunca usa shell para executar comandos gerados pelo modelo.

## 4. Segurança, observabilidade e produção
- Trivy scan de filesystem, dependências, secrets e configuração; SBOM CycloneDX; imagens declaradas. A auditoria usa `docker build --pull` para evitar testar apenas uma base obsoleta em cache.
- Quando o Trivy identifica CVEs de pacotes do sistema de uma imagem declarada, `containers[].base_image_replacements` pode autorizar opções explícitas `{"from":"python:3.12-slim","to":"python:3.12-alpine"}`. O remediador modifica unicamente a linha FROM correspondente. Se o scanner indicar versão corrigida, a política opcional `containers[].alpine_upgrade_base` também autoriza a instrução fixa `RUN apk upgrade --no-cache` nessa base Alpine. Ambas as estratégias exigem novo build, testes e scan completo. Não desabilita CVEs sem correção nem aceita comandos arbitrários.
- A engine exige testes detectados/declarados e falha se ferramentas necessárias ou scanner não estiverem disponíveis. Issues e PRs não fingem correção.
- O controlador limita permissões a deployments, ReplicaSets e pods em namespace próprio; não lê Secrets via RBAC e não tem acesso ao Docker socket. A role pode patchar deployments nesse namespace; em produção complemente com admission policy para limitar labels e campos. 
- Antes de produção: fixar actions e imagens por digest/SHA verificado, assinatura e provenance (Cosign/SLSA), política de SBOM/licenças, observabilidade Prometheus/Grafana, alertas e SLOs, ambiente staging, GitOps Argo CD/Flux, estratégia canary, proteção de branches e revisão de RBAC. GitOps reconciliaria mudanças locais de runtime: integre o rollback ao repositório GitOps antes de habilitar auto-remediação em produção.
- O motor não corrige CVEs, credenciais comprometidas ou falhas arbitrárias sem uma mudança válida; prioridade é abrir issue e evitar uma correção perigosa.
