.PHONY: tools up demo status logs k9s port down discover audit audit-security plan apply test inventory
tools up demo status logs k9s port down:
	./scripts/lab.sh $@
discover:
	python3 -m agentic discover
audit:
	python3 -m agentic audit
audit-security:
	python3 -m agentic audit --security
plan:
	python3 -m agentic plan
apply:
	python3 -m agentic apply
test:
	python3 -m unittest discover -s tests -v
inventory:
	python3 -m agentic inventory
