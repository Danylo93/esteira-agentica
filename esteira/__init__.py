"""Template de esteira CI/CD com o agente DevOps Guardian.

Dois artefatos vivem aqui:

* **o template** (`esteira.yml` + `runner.py`) — a sequência de estágios que
  outras esteiras da empresa herdam;
* **o Guardian** (`guardian/`) — o agente que lê as evidências dos estágios e
  traz os problemas à tona, com veredito de gate.
"""

__version__ = "1.0.0"
