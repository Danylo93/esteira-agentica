"""Modelo de domínio da esteira.

Tudo que os estágios produzem e que o Guardian consome passa por aqui.
O contrato é intencionalmente simples: JSON serializável, sem dependências externas.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import json
import pathlib
import typing as t


class Severidade(enum.IntEnum):
    """Ordenável: quanto maior, mais grave. Usado para comparar com o gate."""

    INFO = 0
    BAIXA = 1
    MEDIA = 2
    ALTA = 3
    BLOQUEANTE = 4

    @classmethod
    def de_texto(cls, valor: str) -> "Severidade":
        try:
            return cls[valor.strip().upper()]
        except KeyError as exc:
            validos = ", ".join(s.name.lower() for s in cls)
            raise ValueError(
                f"severidade desconhecida: {valor!r} (use um de: {validos})"
            ) from exc

    @property
    def rotulo(self) -> str:
        return self.name.lower()


class StatusEstagio(str, enum.Enum):
    SUCESSO = "sucesso"
    FALHA = "falha"
    PULADO = "pulado"
    ERRO = "erro"


class Veredito(str, enum.Enum):
    APROVADO = "aprovado"
    APROVADO_COM_RESSALVAS = "aprovado_com_ressalvas"
    BLOQUEADO = "bloqueado"


def _agora() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


@dataclasses.dataclass
class ResultadoEstagio:
    """Evidência produzida por um estágio da esteira.

    `metricas` é o canal estruturado que as regras do Guardian leem.
    `dados` guarda o payload cru da ferramenta (lista de testes, achados de
    scanner, etc.) para quem quiser detalhe.
    """

    nome: str
    status: StatusEstagio = StatusEstagio.SUCESSO
    duracao_s: float = 0.0
    codigo_saida: int = 0
    bloqueante: bool = True
    resumo: str = ""
    metricas: dict[str, t.Any] = dataclasses.field(default_factory=dict)
    dados: dict[str, t.Any] = dataclasses.field(default_factory=dict)
    log: str = ""
    iniciado_em: str = dataclasses.field(default_factory=_agora)

    @property
    def falhou(self) -> bool:
        return self.status in (StatusEstagio.FALHA, StatusEstagio.ERRO)

    def para_dict(self) -> dict[str, t.Any]:
        d = dataclasses.asdict(self)
        d["status"] = self.status.value
        return d

    @classmethod
    def de_dict(cls, d: dict[str, t.Any]) -> "ResultadoEstagio":
        d = dict(d)
        d["status"] = StatusEstagio(d.get("status", "sucesso"))
        campos = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in campos})


@dataclasses.dataclass
class Achado:
    """Um problema trazido à tona pelo Guardian."""

    regra: str
    severidade: Severidade
    titulo: str
    detalhe: str = ""
    estagio: str = ""
    sugestao: str = ""
    dono: str = ""
    evidencia: dict[str, t.Any] = dataclasses.field(default_factory=dict)
    referencia: str = ""
    suprimido_por: str = ""

    @property
    def id(self) -> str:
        """Identidade estável do achado — usada por waivers e por deduplicação."""
        alvo = self.evidencia.get("alvo") or self.evidencia.get("arquivo") or ""
        return f"{self.regra}:{alvo}" if alvo else self.regra

    @property
    def ativo(self) -> bool:
        return not self.suprimido_por

    def para_dict(self) -> dict[str, t.Any]:
        d = dataclasses.asdict(self)
        d["severidade"] = self.severidade.rotulo
        d["id"] = self.id
        return d

    @classmethod
    def de_dict(cls, d: dict[str, t.Any]) -> "Achado":
        d = dict(d)
        d.pop("id", None)
        d["severidade"] = Severidade.de_texto(str(d.get("severidade", "media")))
        campos = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in campos})


@dataclasses.dataclass
class Execucao:
    """Uma passagem completa da esteira: contexto + evidências + achados."""

    projeto: str = "desconhecido"
    esteira: str = "template"
    versao_template: str = "0.0.0"
    ref: str = "local"
    commit: str = "0000000"
    autor: str = "local"
    cenario: str = ""
    # Milissegundos no id: duas execuções no mesmo segundo (repetições do lab,
    # matriz do CI) precisam de arquivos de histórico distintos.
    id: str = dataclasses.field(
        default_factory=lambda: dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
    )
    iniciado_em: str = dataclasses.field(default_factory=_agora)
    estagios: list[ResultadoEstagio] = dataclasses.field(default_factory=list)
    achados: list[Achado] = dataclasses.field(default_factory=list)
    veredito: Veredito = Veredito.APROVADO
    resumo_guardian: str = ""
    plano_acao: list[str] = dataclasses.field(default_factory=list)
    duracao_s: float = 0.0

    # ---- consultas usadas pelas regras -------------------------------------

    def estagio(self, nome: str) -> ResultadoEstagio | None:
        for e in self.estagios:
            if e.nome == nome:
                return e
        return None

    def metrica(self, estagio: str, chave: str, padrao: t.Any = None) -> t.Any:
        e = self.estagio(estagio)
        if e is None:
            return padrao
        return e.metricas.get(chave, padrao)

    @property
    def achados_ativos(self) -> list[Achado]:
        return [a for a in self.achados if a.ativo]

    @property
    def severidade_maxima(self) -> Severidade:
        ativos = self.achados_ativos
        return max((a.severidade for a in ativos), default=Severidade.INFO)

    def contagem_por_severidade(self) -> dict[str, int]:
        contagem = {s.rotulo: 0 for s in reversed(Severidade)}
        for a in self.achados_ativos:
            contagem[a.severidade.rotulo] += 1
        return contagem

    # ---- serialização ------------------------------------------------------

    def para_dict(self) -> dict[str, t.Any]:
        return {
            "id": self.id,
            "projeto": self.projeto,
            "esteira": self.esteira,
            "versao_template": self.versao_template,
            "ref": self.ref,
            "commit": self.commit,
            "autor": self.autor,
            "cenario": self.cenario,
            "iniciado_em": self.iniciado_em,
            "duracao_s": round(self.duracao_s, 3),
            "veredito": self.veredito.value,
            "resumo_guardian": self.resumo_guardian,
            "plano_acao": self.plano_acao,
            "contagem": self.contagem_por_severidade(),
            "estagios": [e.para_dict() for e in self.estagios],
            "achados": [a.para_dict() for a in self.achados],
        }

    @classmethod
    def de_dict(cls, d: dict[str, t.Any]) -> "Execucao":
        exec_ = cls(
            id=d.get("id", ""),
            projeto=d.get("projeto", "desconhecido"),
            esteira=d.get("esteira", "template"),
            versao_template=d.get("versao_template", "0.0.0"),
            ref=d.get("ref", "local"),
            commit=d.get("commit", "0000000"),
            autor=d.get("autor", "local"),
            cenario=d.get("cenario", ""),
            iniciado_em=d.get("iniciado_em", _agora()),
            duracao_s=float(d.get("duracao_s", 0.0)),
            veredito=Veredito(d.get("veredito", "aprovado")),
            resumo_guardian=d.get("resumo_guardian", ""),
            plano_acao=list(d.get("plano_acao", [])),
        )
        exec_.estagios = [ResultadoEstagio.de_dict(e) for e in d.get("estagios", [])]
        exec_.achados = [Achado.de_dict(a) for a in d.get("achados", [])]
        return exec_

    def salvar(self, caminho: pathlib.Path) -> pathlib.Path:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(
            json.dumps(self.para_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return caminho

    @classmethod
    def carregar(cls, caminho: pathlib.Path) -> "Execucao":
        return cls.de_dict(json.loads(caminho.read_text(encoding="utf-8")))
