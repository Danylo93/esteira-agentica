# Laboratório

Aqui você mexe. Cada cenário injeta um defeito controlado na aplicação de
exemplo, roda a esteira inteira em cima e mostra o que o DevOps Guardian
encontrou.

```bash
make cenarios                        # o catálogo
make lab CENARIO=03-segredo-vazado   # um cenário
make lab-todos                       # a matriz inteira
make relatorio CENARIO=03-segredo-vazado   # abre o HTML
```

## O que tem aqui

| Caminho | O que é |
|---|---|
| `app-exemplo/` | Mini-domínio de pedidos (preços, carrinho, validação) + 48 testes. É código real: a esteira linta, testa, mede cobertura e empacota de verdade. |
| `cenarios/*.yml` | Os defeitos. Cada arquivo descreve mutações sobre a app. |
| `consumidor-exemplo/` | Como a squad de checkout herda o template mudando ~20 linhas. |
| `base-vulns.json` | Catálogo **fictício** de vulnerabilidades (IDs `LAB-*`). Existe para o lab rodar offline e determinístico. |

## Os cenários

| # | Cenário | O que demonstra |
|---|---|---|
| 01 | `tudo-verde` | A linha de base. É o histórico dele que alimenta as regras de tendência. |
| 02 | `teste-quebrado` | Regressão de negócio. O Guardian separa **regressão nova** de falha preexistente olhando o histórico — muda quem age e com que pressa. |
| 03 | `segredo-vazado` | Credencial commitada. Um achado por arquivo (não 40 do mesmo `.env`) e a ordem certa: rotacionar → remover → limpar histórico. |
| 04 | `cobertura-caiu` | Módulo novo sem teste. **O piso de 75% não pega** (cai para ~80%); quem pega é a comparação com a linha de base. "Está ruim" ≠ "piorou agora". |
| 05 | `dependencia-vulneravel` | Vulnerabilidade com exploração ativa é promovida a bloqueante mesmo classificada abaixo disso no catálogo. |
| 06 | `teste-instavel` | Flaky. Roda 5x porque instabilidade **só existe no histórico** — uma execução isolada não distingue flaky de bug. |
| 07 | `gate-enfraquecido` | A esteira desligou os próprios controles e ficou verde. Bloqueado mesmo com todos os estágios "com sucesso". É o cenário que mais justifica o template. |
| 08 | `waiver-vencido` | Exceção com prazo vencido volta a valer, e o próprio waiver vira achado. O que está no prazo aparece na seção "suprimidos". |
| 09 | `caos-total` | Tudo junto. Serve para ver a **priorização** — rode com `--llm` para comparar o plano do Claude com o determinístico. |

## Escrever um cenário

Um arquivo em `cenarios/`. Quatro tipos de mutação:

```yaml
nome: Meu cenário
descricao: O que ele encena.
esperado: O que o Guardian deveria encontrar.

repeticoes: 1                  # >1 para regras que dependem de histórico
linha_de_base: 01-tudo-verde   # contra qual histórico comparar (como PR vs main)

# Sobreposições opcionais — mesclam com esteira.yml / guardian.yml
config:   {}
guardian: {}

mutacoes:
  - tipo: criar_arquivo
    caminho: app/novo.py
    conteudo: |
      ...

  - tipo: substituir        # troca a primeira ocorrência
    caminho: app/precos.py
    de: "texto exato"
    para: "outro texto"

  - tipo: acrescentar       # append no fim do arquivo
    caminho: requirements.txt
    conteudo: "flask>=2.0\n"

  - tipo: remover
    caminho: tests/test_precos.py
```

Cada execução parte de uma cópia limpa de `app-exemplo/` em
`.esteira/trabalho/<cenario>/`. Os arquivos ficam lá depois — dá para entrar e
rodar os comandos na mão para investigar.

## Notas

- **O cenário 06 usa um contador** em `.esteira/estado/` para alternar de forma
  determinística. `make limpar` reinicia a alternância.
- **O cenário 04 precisa do 01 no histórico.** `make lab-todos` roda na ordem
  certa; se for rodar isolado, rode o 01 antes.
- **Os segredos dos cenários 03 e 07 são sintéticos.** Têm o formato que os
  detectores procuram e não autenticam em lugar nenhum.
