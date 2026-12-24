# Esteira Agentica
**Platform Engineering / DevSecOps / SRE — laboratório local e pipeline portátil.**

Uma plataforma de agentes especializados que descobre aplicações, executa verificações reais, coleta evidências, propõe correções limitadas, abre issues deduplicadas e prepara pull requests só após nova validação. O laboratório Kind executa um controlador SRE no próprio Kubernetes e demonstra rollback de um release defeituoso.

## Comece no Mac com Docker Desktop

Pré-requisitos: Docker Desktop em execução, Homebrew e Python 3.10+.

```bash
make tools       # instala apenas ferramentas ausentes via Homebrew
make up          # cluster Kind isolado, aplicação demo e controlador
make status
make k9s          # observação interativa do namespace isolado
```

Em outro terminal:

```bash
make demo         # injeta imagem inexistente e espera rollback REAL
make port         # http://localhost:18080/healthz
make logs         # eventos JSON do agente SRE
```

`make down` remove **somente** o cluster Kind `esteira-agentica`. O script usa kubeconfig dedicado em `.agentic/kubeconfig`, não faz prune nem modifica outros projetos.

## CI/CD portátil

```bash
make test
make discover
make audit
make audit-security
make plan
```

Para uma aplicação existente (frontend, backend, mobile ou monorepo):

```bash
./scripts/adopt.sh /caminho/do/repositorio
cd /caminho/do/repositorio
python3 -m agentic discover
python3 -m agentic audit --security
```

O Dependabot complementa a remediação com PRs de atualização de dependências e GitHub Actions. O adopt evita sobrescrever uma instalação existente e copia somente motor, configuração e workflows de CI/manutenção. Revise parâmetros e faça o commit. Para integrar ao GitHub, veja [runbook](docs/runbook.md).

## Especialistas

| Contexto | Agente | Ação |
|---|---|---|
| Descoberta e monorepo | Architect | Seleciona adaptadores e detecta lacunas |
| Serviços/APIs | Backend | Contextualiza erros de testes e build |
| Web | Frontend | Analisa lint, tipos, testes, build |
| Mobile | Mobile | React Native, Flutter, Gradle, Swift/Xcode |
| Reprodutibilidade | Build | Instala dependências e executa builds |
| Qualidade | Quality | Lint, tipos e consistência |
| Regressões | QA | Executa testes e identifica hipóteses |
| Supply chain e IaC | DevSecOps | Trivy, CVEs, secrets, misconfig, SBOM e Dependabot |
| Documentação | Documentation | README e inventário |
| Kubernetes | SRE | Detecta falha de rollout e restaura versão saudável |
| Remediação | Remediator | Correções determinísticas ou IA opt-in |
| Validação | Reviewer | Revisão independente, depois gate objetivo |

Os agentes operam por evidências e regras mesmo sem LLM. Com modelo habilitado, especialistas relevantes recebem evidências sanitizadas, propõem diagnóstico e o revisor avalia alterações candidatas. Nenhum resultado de modelo é executado como comando. Correções de código ficam desabilitadas por padrão; PRs exigem validação e revisão humana.

## Fluxo

```mermaid
flowchart TD
  A[Push, PR, agenda] --> B[Architect: detectar stacks]
  B --> C[Build, QA, Quality]
  B --> D[DevSecOps & Documentation]
  C --> E[Relatório + evidência]
  D --> E
  E --> F[Especialistas + issues]
  F --> G[Remediator]
  G --> H[Reviewer]
  H --> I[Validação isolada sem secrets]
  I -->|Passou| J[Pull request]
  I -->|Falhou| K[Issue permanece]
  J --> L[Revisão e merge]
  L --> M[CD autorizado]
  M --> N[SRE no Kubernetes]
  N -->|Falha de release| O[Rollback restrito]
```

## Limites reais

- O cluster e os scanners em containers exigem Docker e rede para imagens/bancos de CVEs. O laboratório não substitui um ambiente production-grade.
- iOS requer runner macOS e configuração explícita de scheme/destino; assinatura e publicação mobile não são automatizadas aqui.
- Detecção de stack não garante cobertura: projetos com comandos especiais, Bazel, Rust, Ruby, Terraform ou pipelines proprietárias devem declarar seus passos.
- Lockfiles, upgrades de segurança e alterações de infraestrutura sensíveis requerem correções verificadas. Não há garantia de reparar qualquer falha do mundo real.
- O controlador só reverte releases problemáticos para uma ReplicaSet anteriormente observada saudável, no namespace e workloads opt-in. Não repara banco de dados, dados persistentes ou incidentes de rede automaticamente.
- GitHub e o provedor LLM devem ser configurados pelo proprietário do repositório; sem esses acessos não há execução remota nem análise por modelo.
