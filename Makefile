PY ?= python
CENARIO ?= 01-tudo-verde

.DEFAULT_GOAL := ajuda

.PHONY: ajuda cenarios lab lab-todos lab-llm regras guardian relatorio executar testes limpar

ajuda:  ## mostra esta ajuda
	@echo ""
	@echo "  \033[1mEsteira template + DevOps Guardian\033[0m"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'
	@echo ""
	@echo "  Variáveis:  CENARIO=<id>   (padrão: $(CENARIO))"
	@echo "              PY=<python>    (padrão: $(PY))"
	@echo ""

cenarios:  ## lista os cenários do laboratório
	@$(PY) -m esteira lab listar

lab:  ## roda um cenário  (make lab CENARIO=03-segredo-vazado)
	@$(PY) -m esteira lab rodar $(CENARIO) --detalhado

lab-todos:  ## roda todos os cenários e mostra a matriz
	@$(PY) -m esteira lab todos

lab-llm:  ## roda um cenário com a síntese do Claude (precisa de ANTHROPIC_API_KEY)
	@$(PY) -m esteira lab rodar $(CENARIO) --llm --detalhado

regras:  ## lista as regras do Guardian e seus limiares
	@$(PY) -m esteira regras

guardian:  ## reanalisa o último relatório do cenário (útil ao mexer no guardian.yml)
	@$(PY) -m esteira guardian --execucao .esteira/relatorios/$(CENARIO)/execucao.json

relatorio:  ## abre o relatório HTML do cenário
	@$(PY) -c "import webbrowser,pathlib,sys; \
		p=pathlib.Path('.esteira/relatorios/$(CENARIO)/guardian.html'); \
		sys.exit(print('rode `make lab CENARIO=$(CENARIO)` antes') or 1) if not p.exists() \
		else webbrowser.open(p.resolve().as_uri()) or print(p.resolve())"

executar:  ## roda a esteira no diretório atual (modo CI, com gate)
	@$(PY) -m esteira executar --gate

testes:  ## roda os testes do próprio framework
	@$(PY) -m unittest discover -s tests -v

limpar:  ## apaga .esteira/ (workspaces, histórico e relatórios)
	@$(PY) -m esteira limpar
