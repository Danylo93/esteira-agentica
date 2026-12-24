#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo "Uso: $0 /caminho/repositorio"; exit 2; }
SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="$(cd "$1" && pwd)"
[[ "$SOURCE" != "$TARGET" ]] || { echo "Use outro diretório."; exit 1; }
for p in agentic .agentic.json .github/workflows/ci.yml .github/workflows/maintenance.yml .github/workflows/ci-triage.yml; do
  [[ ! -e "$TARGET/$p" ]] || { echo "Conflito: $TARGET/$p; nenhuma alteração foi feita."; exit 1; }
done
mkdir -p "$TARGET/.github/workflows"
cp -R "$SOURCE/agentic" "$TARGET/"
find "$TARGET/agentic" -name __pycache__ -type d -prune -exec rm -rf {} +
python3 - "$SOURCE/.agentic.json" "$TARGET/.agentic.json" <<'PYCODE'
import json,sys
cfg=json.load(open(sys.argv[1])); cfg.pop("containers",None); cfg["remediation"]["allowed_prefixes"]=["src/","app/","lib/","tests/","docs/"]
open(sys.argv[2],"w").write(json.dumps(cfg,indent=2)+"\n")
PYCODE
cp "$SOURCE/.github/workflows/ci.yml" "$SOURCE/.github/workflows/maintenance.yml" "$SOURCE/.github/workflows/ci-triage.yml" "$TARGET/.github/workflows/"
touch "$TARGET/.gitignore"
grep -qxF '.agentic/' "$TARGET/.gitignore" || printf '\n.agentic/\n' >> "$TARGET/.gitignore"
cd "$TARGET"
python3 -m agentic inventory
if [[ ! -f .github/dependabot.yml ]]; then python3 -m agentic dependabot; fi
echo "Integração local pronta. Revise .agentic.json, faça commit e publique no GitHub."
