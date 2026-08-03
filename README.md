# Esteira agêntica

Template de esteira CI/CD para ser herdado pelas outras esteiras da empresa, com
o **DevOps Guardian** — um agente que roda dentro da esteira, lê as evidências
de todos os estágios e traz os problemas à tona com veredito, contexto e plano
de ação.

Vem com um laboratório completo: nove cenários que injetam defeitos reais numa
aplicação de exemplo para você ver o Guardian trabalhando e mexer nas regras.

```bash
make cenarios      # o catálogo de cenários
make lab-todos     # roda os nove e mostra a matriz
make lab CENARIO=03-segredo-vazado
```

Só precisa de **Python 3.11+ e PyYAML**. Sem rede, sem serviço, sem chave de API.

---

## As duas coisas que vivem aqui

**1. O template** — `esteira.yml` + o runner. Define a sequência de estágios e o
contrato de evidência. Uma squad herda com quatro linhas e só declara o que muda.

**2. O Guardian** — `esteira/guardian/`. Não executa estágio nenhum: lê o que
eles produziram, aplica ~18 regras, aplica waivers e emite o veredito do gate.

A separação é o ponto. Estágio produz **fato**; Guardian produz **julgamento**.
Trocar ruff por eslint muda o estágio e não toca no Guardian. Mudar a política de
cobertura muda um número no YAML e não toca em estágio nenhum.

---

## Como a esteira funciona

```
esteira.yml                      guardian.yml
    │                                 │
    ▼                                 ▼
┌────────────────────────┐      ┌──────────────────────────────┐
│  runner                │      │  DevOps Guardian             │
│                        │      │                              │
│  lint  ──► evidência   │      │  1. percebe  evidências +    │
│  testes ─► evidência   ├─────►│              histórico       │
│  segur. ─► evidência   │      │  2. analisa  ~18 regras      │
│  build  ─► evidência   │      │  3. filtra   waivers, dedup  │
└────────────────────────┘      │  4. decide   veredito do gate│
                                └──────────┬───────────────────┘
                                           ▼
                             terminal · Markdown (PR) · HTML · JSON
                                           │
                                           ▼
                              histórico ──► regras de tendência
                                            da próxima execução
```

### O contrato de um estágio

Um estágio é **um comando** que imprime um JSON no stdout:

```json
{"status": "sucesso", "resumo": "...", "metricas": {...}, "dados": {...}}
```

Python, shell, um binário, `docker run` — o runner não liga. `metricas` é o que
as regras leem; `dados` é o payload cru para o detalhe do relatório. Um comando
que não imprime JSON também vira estágio válido: entra sem métricas, com o
código de saída definindo sucesso ou falha.

### O que o Guardian olha

| Família | Regras |
|---|---|
| Testes | quebrados (separando **regressão nova** de falha antiga), suíte vazia, pulados |
| Cobertura | piso absoluto, e **queda contra a mediana do histórico** |
| Segurança | segredos por padrão + entropia, dependências vulneráveis, sem pin |
| Qualidade | achados de lint agrupados por código, dívida marcada (TODO/FIXME) |
| Estabilidade | **teste instável (flaky)** pela alternância na linha do tempo |
| Performance | esteira acima do orçamento, teste lento, artefato inchado |
| Governança | estágio obrigatório ausente, **gate enfraquecido**, template desatualizado, waiver vencido |
| Rede de segurança | estágio falhou / não executou / foi pulado |

`make regras` lista todas com os limiares em vigor.

As regras de **governança** são as que justificam o padrão de template: elas
pegam a esteira derivada que desligou um controle. O cenário 07 do lab mostra
exatamente isso — todos os estágios "com sucesso", esteira verde, e bloqueada
porque removeram os testes e marcaram segurança como não bloqueante.

---

## Consumir o template

Do lado da squad são dois arquivos e um workflow.

**`esteira.yml`**

```yaml
herda: ../../esteira.yml     # ou uma tag do repositório do template

projeto:
  nome: checkout-api
  squad: checkout
  criticidade: alta
```

**`guardian.yml`** — serviço crítico aperta o gate:

```yaml
herda: ../../guardian.yml

gate:
  falhar_em: media           # padrão da empresa é `alta`

regras:
  cobertura_minima:
    minimo: 85.0             # padrão da empresa é 75

waivers:
  - regra: dependencia_vulneravel
    alvo: requests
    motivo: "Travado pela migração do gateway (RFC-142)"
    responsavel: "@squad-checkout"
    ate: "2026-09-30"
```

**`.github/workflows/ci.yml`**

```yaml
jobs:
  esteira:
    uses: danylo93/esteira-agentica/.github/workflows/esteira-template.yml@v1
    secrets:
      anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
```

Dicionários fundem, listas substituem. Redeclarar `estagios:` troca a sequência
inteira — de propósito: quem redeclara está assumindo a sequência. Quando o
template ganha uma regra nova, todas as esteiras ganham junto, sem PR nenhum
nos repositórios das squads.

Exemplo completo e comentado em [`lab/consumidor-exemplo/`](lab/consumidor-exemplo/).

### Waivers, e por que eles têm prazo

Um waiver suprime um achado — mas continua visível na seção "suprimidos por
waiver", com quem assinou e até quando. Waiver **vencido não suprime**: o achado
volta a valer *e* o vencimento vira um achado próprio. Waiver sem `ate` também.
Exceção que some do relatório vira permanente por inércia; esta não some.

---

## O modo LLM (opcional)

O agente inteiro funciona sem rede. O Claude entra só na última milha —
transformar uma lista de achados numa leitura executiva e num plano ordenado
por retorno, que é onde regra determinística é ruim e linguagem natural é boa:

```bash
pip install anthropic
export ANTHROPIC_API_KEY=...
make lab-llm CENARIO=09-caos-total
```

O que o LLM **não** faz: reclassificar severidade ou mudar o veredito. Isso já
foi decidido pelas regras. Se a chamada falhar, o relatório sai com o resumo
determinístico e a esteira nem pisca.

Usa `claude-opus-5` com adaptive thinking e saída estruturada por JSON Schema.
Configurável em `guardian.yml` → `llm:`.

---

## Mexer

**Adicionar uma regra** — uma classe em `esteira/guardian/regras/`:

```python
@registrar
class MinhaRegra(Regra):
    nome = "minha_regra"
    descricao = "O que ela procura."
    estagio_requerido = "testes"       # só roda se o estágio existir

    def avaliar(self, ctx):
        if ctx.metrica("testes", "total", 0) < ctx.opcao("minimo", 10):
            yield self.achado(
                Severidade.MEDIA,
                "Poucos testes",
                "detalhe do problema",
                sugestao="o que fazer a respeito",
                alvo="suite",           # identidade para waivers
            )
```

Importe no `__init__.py` do pacote e pronto — aparece em `make regras`, no
relatório e no gate. Uma regra que explode não derruba o agente: vira um achado
`guardian_interno`.

**Adicionar um estágio** — um bloco em `esteira.yml` com um comando que respeite
o contrato de evidência.

**Ajustar limiares** — `guardian.yml`. Para testar uma mudança de política sem
rodar a esteira de novo, reanalise uma execução gravada:

```bash
make guardian CENARIO=09-caos-total
```

---

## Mapa

```
esteira.yml                 o template: estágios e políticas
guardian.yml                a política do agente: gate, limiares, waivers

esteira/
  runner.py                 executa estágios, normaliza evidência
  modelo.py                 Execucao, ResultadoEstagio, Achado, Severidade
  config.py                 herança (`herda:`) e mesclagem
  relatorio.py              terminal · Markdown · HTML autocontido
  cli.py                    `python -m esteira ...`
  lab.py                    cenários, workspace descartável, histórico
  ferramentas/              lint, testes+cobertura, segredos, deps, build
  guardian/
    agente.py               o ciclo: percebe → analisa → filtra → decide
    contexto.py             o que uma regra enxerga (inclui o histórico)
    llm.py                  síntese opcional com o Claude
    regras/                 uma família de regras por arquivo

lab/                        a aplicação de exemplo e os nove cenários
tests/                      testes do framework + contrato dos cenários
.github/workflows/
  esteira-template.yml      o workflow reutilizável (`workflow_call`)
  exemplo-consumo.yml       o lado da squad — 8 linhas
  lab.yml                   a esteira que testa a esteira
```

## Comandos

```
make cenarios                 lista os cenários
make lab CENARIO=<id>         roda um cenário
make lab-todos                roda todos e mostra a matriz
make lab-llm CENARIO=<id>     roda com a síntese do Claude
make regras                   regras do Guardian e limiares
make guardian CENARIO=<id>    reanalisa sem rodar a esteira de novo
make relatorio CENARIO=<id>   abre o HTML
make executar                 roda a esteira no diretório atual (modo CI)
make testes                   testes do framework
make limpar                   apaga .esteira/
```

O código de saída em modo gate é **2** quando o Guardian bloqueia — distinto de
1 (erro do próprio comando), para o CI conseguir diferenciar "reprovado" de
"quebrado".
