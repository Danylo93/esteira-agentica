"""Enriquecimento opcional do Guardian com o Claude.

O agente já funciona sem isto. O LLM entra só na última milha: transformar
uma lista de achados em uma leitura executiva e um plano priorizado, que é
justamente onde regra determinística é ruim e linguagem natural é boa.

Se o pacote `anthropic` não estiver instalado, se não houver credencial ou se a
chamada falhar, devolvemos `(False, motivo)` e a execução mantém o resumo
determinístico.
"""

from __future__ import annotations

import json
import typing as t

from ..modelo import Execucao, Severidade

MODELO_PADRAO = "claude-opus-5"

SISTEMA = """\
Você é o DevOps Guardian, o agente responsável por revisar execuções de esteira \
CI/CD e trazer os problemas à tona para o time de engenharia.

Você recebe as evidências já coletadas e os achados já classificados pelas regras \
determinísticas. Seu trabalho NÃO é reclassificar severidade nem reverter o \
veredito do gate — isso já foi decidido. Seu trabalho é:

1. Explicar, em uma leitura curta, o que de fato aconteceu nesta execução e qual \
   é o risco real de seguir adiante.
2. Ordenar as ações por retorno: o que destrava a esteira primeiro, o que reduz \
   mais risco, o que pode esperar.
3. Conectar achados que têm a mesma causa raiz, quando houver — três achados de \
   um mesmo commit valem uma frase, não três.

Escreva em português do Brasil, para uma pessoa desenvolvedora que vai agir agora. \
Seja direto: sem preâmbulo, sem repetir a lista de achados item a item, sem \
elogiar nem dramatizar. Cada passo do plano deve começar com um verbo no \
imperativo e caber em uma linha.\
"""


def _payload(execucao: Execucao) -> str:
    """Contexto compacto: sem logs crus, que só gastariam tokens."""
    estagios = [
        {
            "nome": e.nome,
            "status": e.status.value,
            "bloqueante": e.bloqueante,
            "duracao_s": e.duracao_s,
            "resumo": e.resumo,
            "metricas": e.metricas,
        }
        for e in execucao.estagios
    ]
    achados = [
        {
            "regra": a.regra,
            "severidade": a.severidade.rotulo,
            "titulo": a.titulo,
            "detalhe": a.detalhe[:600],
            "estagio": a.estagio,
            "sugestao_da_regra": a.sugestao,
        }
        for a in execucao.achados_ativos
    ]
    contexto = {
        "projeto": execucao.projeto,
        "esteira": execucao.esteira,
        "cenario": execucao.cenario,
        "ref": execucao.ref,
        "commit": execucao.commit,
        "veredito_do_gate": execucao.veredito.value,
        "duracao_total_s": round(execucao.duracao_s, 2),
        "estagios": estagios,
        "achados": achados,
    }
    return json.dumps(contexto, ensure_ascii=False, indent=2)


ESQUEMA = {
    "type": "object",
    "properties": {
        "resumo": {
            "type": "string",
            "description": "2 a 4 frases sobre o que aconteceu e o risco de seguir.",
        },
        "risco_principal": {
            "type": "string",
            "description": "Uma frase: o risco que mais importa agora.",
        },
        "plano_acao": {
            "type": "array",
            "items": {"type": "string"},
            "description": "3 a 6 passos, em ordem de execução, começando por verbo.",
        },
    },
    "required": ["resumo", "risco_principal", "plano_acao"],
    "additionalProperties": False,
}


def _chamar(cliente: t.Any, modelo: str, esforco: str, pergunta: str) -> t.Any:
    """Chama a API preferindo fallback server-side; degrada se o SDK for antigo."""
    comum: dict[str, t.Any] = {
        "model": modelo,
        "max_tokens": 4000,
        "system": SISTEMA,
        "thinking": {"type": "adaptive"},
        "output_config": {
            "effort": esforco,
            "format": {"type": "json_schema", "schema": ESQUEMA},
        },
        "messages": [{"role": "user", "content": pergunta}],
    }

    try:
        # Se um classificador recusar, a própria API re-executa no modelo de
        # fallback recomendado, em vez de devolver a recusa para o usuário.
        with cliente.beta.messages.stream(
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            **comum,
        ) as fluxo:
            return fluxo.get_final_message()
    except TypeError:
        pass  # SDK sem suporte a `fallbacks` — segue no caminho padrão
    except Exception as exc:  # noqa: BLE001 - erro de beta não deve ser fatal
        if "fallback" not in str(exc).lower() and "beta" not in str(exc).lower():
            raise

    with cliente.messages.stream(**comum) as fluxo:
        return fluxo.get_final_message()


def sintetizar(
    execucao: Execucao, modelo: str = MODELO_PADRAO, esforco: str = "medium"
) -> tuple[bool, str]:
    try:
        import anthropic
    except ImportError:
        return False, "pacote `anthropic` não instalado (pip install anthropic)"

    try:
        cliente = anthropic.Anthropic()
    except Exception as exc:  # noqa: BLE001
        return False, f"não foi possível criar o cliente: {exc}"

    pergunta = (
        "Analise esta execução de esteira e produza a síntese executiva.\n\n"
        f"```json\n{_payload(execucao)}\n```"
    )

    try:
        resposta = _chamar(cliente, modelo, esforco, pergunta)
    except Exception as exc:  # noqa: BLE001 - LLM é enriquecimento, não dependência
        return False, f"{type(exc).__name__}: {exc}"

    # Em Opus 5 um classificador pode recusar: checar antes de ler o conteúdo.
    if getattr(resposta, "stop_reason", None) == "refusal":
        detalhes = getattr(resposta, "stop_details", None)
        categoria = getattr(detalhes, "category", None) if detalhes else None
        return False, f"a API recusou a requisição (categoria: {categoria or 'n/d'})"

    texto = next(
        (bloco.text for bloco in resposta.content if getattr(bloco, "type", "") == "text"),
        "",
    )
    if not texto:
        return False, "resposta sem conteúdo textual"

    try:
        dados = json.loads(texto)
    except json.JSONDecodeError:
        return False, "resposta não veio em JSON válido"

    resumo = str(dados.get("resumo", "")).strip()
    risco = str(dados.get("risco_principal", "")).strip()
    plano = [str(p).strip() for p in dados.get("plano_acao", []) if str(p).strip()]

    if resumo:
        execucao.resumo_guardian = resumo + (f"\n\nRisco principal: {risco}" if risco else "")
    if plano:
        execucao.plano_acao = plano

    uso = getattr(resposta, "usage", None)
    tokens = (
        f"{getattr(uso, 'input_tokens', 0)} in / {getattr(uso, 'output_tokens', 0)} out"
        if uso
        else "n/d"
    )
    return True, f"síntese gerada por {getattr(resposta, 'model', modelo)} ({tokens} tokens)"


def severidade_mais_alta(execucao: Execucao) -> Severidade:
    """Exposto para quem quiser montar prompts próprios sobre a execução."""
    return execucao.severidade_maxima
