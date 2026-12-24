# Evidências da validação local

Executado no ambiente de desenvolvimento disponibilizado nesta sessão.

| Verificação | Resultado |
|---|---|
| 16 testes unitários do motor e controlador | PASSOU |
| Descoberta de 9 stacks em monorepo de teste | PASSOU |
| Roteamento frontend e QA por contexto | PASSOU |
| Correção automática de README e inventário, seguida de auditoria | PASSOU |
| Bloqueio de symlink, traversal, alteração de workflow, conflito de versão | PASSOU |
| Simulação de ErrImageNeverPull, retorno à imagem saudável, deduplicação | PASSOU |
| Bloqueio sem last-known-good e sem label opt-in | PASSOU |
| Aplicação de exemplo: testes, compilação e documentação | PASSOU (4 checks) |
| Copiar o motor para repositório separado e executar descoberta/testes | PASSOU |
| Parse YAML de workflows e manifestos, bash -n, compilação Python | PASSOU |
| Scanner Trivy real | NÃO EXECUTADO: Docker/Trivy indisponíveis no ambiente |
| Kind / Kubernetes reais e K9s | NÃO EXECUTADO: Docker indisponível no ambiente |
| GitHub Actions / criação real de issues / PR | NÃO EXECUTADO: sem repo remoto configurado |
| LLM remoto e edição de código por IA | NÃO EXECUTADO: sem modelo/chave configurados |

Os resultados simulados não equivalem a uma prova em um cluster real. No Mac, execute `make tools && make up && make demo` para a prova de recuperação e `make audit-security` para escaneamento real. O código falha de forma explícita se um scanner obrigatório estiver indisponível.

## Validação real no Mac do operador — 24/12/2026

O operador executou `make demo` e confirmou o resultado: primeira revisão saudável registrada, falha `ErrImageNeverPull` na revisão 2 detectada, pedido de rollback à revisão 1 e rollout concluído. O teste imprimiu `PASSOU: imagem restaurada pelo controlador.` O scanner Trivy e as Actions do GitHub ainda requerem validação real.
