#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
ROOT="$PWD"
CLUSTER=esteira-agentica
NS=agentic-lab
mkdir -p .agentic
KCFG="$ROOT/.agentic/kubeconfig"
k() { kubectl --kubeconfig "$KCFG" -n "$NS" "$@"; }
need() { command -v "$1" >/dev/null || { echo "Ferramenta ausente: $1. Execute make tools."; exit 1; }; }
check() { for bin in docker kind kubectl; do need "$bin"; done; docker info >/dev/null; }
tools() {
  if ! command -v docker >/dev/null; then echo "Instale/inicie Docker Desktop primeiro."; exit 1; fi
  if command -v brew >/dev/null; then
    for formula in kind kubectl k9s gh; do
      command -v "$formula" >/dev/null || brew install "$formula"
    done
  else
    echo "Homebrew não encontrado. Instale kind, kubectl e k9s pelos sites oficiais (docs/runbook.md)."
  fi
  check
}
up() {
  check
  if ! kind get clusters | grep -Fxq "$CLUSTER"; then
    kind create cluster --name "$CLUSTER" --config lab/kind.yaml --kubeconfig "$KCFG" --wait 180s
  else
    kind export kubeconfig --name "$CLUSTER" --kubeconfig "$KCFG"
  fi
  # Do not change context or prune any existing Docker resources.
  local demo_tag controller_tag
  demo_tag="$(python3 -c 'import hashlib,pathlib; h=hashlib.sha256(); [h.update(p.read_bytes()) for p in sorted(pathlib.Path("lab/demo").rglob("*")) if p.is_file() and "__pycache__" not in p.parts]; print(h.hexdigest()[:16])')"
  controller_tag="$(python3 -c 'import hashlib,pathlib; h=hashlib.sha256(pathlib.Path("lab/Controller.Dockerfile").read_bytes()); [h.update(p.read_bytes()) for p in sorted(pathlib.Path("agentic").glob("*.py"))]; print(h.hexdigest()[:16])')"
  docker build --pull -t "esteira-agentica/demo:$demo_tag" lab/demo
  docker build --pull -f lab/Controller.Dockerfile -t "esteira-agentica/controller:$controller_tag" .
  # Use the built image IDs as deployment tags, so a patched base also causes a rollout.
  local demo_id controller_id
  demo_id="$(docker image inspect --format '{{.Id}}' "esteira-agentica/demo:$demo_tag")"
  controller_id="$(docker image inspect --format '{{.Id}}' "esteira-agentica/controller:$controller_tag")"
  docker tag "esteira-agentica/demo:$demo_tag" "esteira-agentica/demo:${demo_id#sha256:}"
  docker tag "esteira-agentica/controller:$controller_tag" "esteira-agentica/controller:${controller_id#sha256:}"
  demo_tag="${demo_id#sha256:}"
  controller_tag="${controller_id#sha256:}"
  kind load docker-image --name "$CLUSTER" "esteira-agentica/demo:$demo_tag" "esteira-agentica/controller:$controller_tag"
  sed -e "s|esteira-agentica/demo:1.0.0|esteira-agentica/demo:$demo_tag|g" -e "s|esteira-agentica/controller:1.0.0|esteira-agentica/controller:$controller_tag|g" lab/k8s/manifest.yaml | k apply -f -
  k rollout status deploy/demo --timeout=180s
  k rollout status deploy/agentic-controller --timeout=120s
  k get deploy,pods,svc
}
chaos() {
  check
  [[ -f "$KCFG" ]] || { echo "Execute make up antes."; exit 1; }
  local old good before_revision
  old="$(k get deployment demo -o jsonpath='{.spec.template.spec.containers[0].image}')"
  [[ "$old" == esteira-agentica/demo:* && "$old" != "esteira-agentica/demo:invalid-test" ]] || { echo "Demo deve estar na imagem saudável antes do teste."; exit 1; }
  k rollout status deploy/demo --timeout=120s
  for i in $(seq 1 30); do
    good="$(k get deploy demo -o jsonpath='{.metadata.annotations.agentic\.devops/last-good-revision}')"
    before_revision="$(k get deploy demo -o jsonpath='{.metadata.annotations.deployment\.kubernetes\.io/revision}')"
    [[ -n "$good" && "$good" == "$before_revision" ]] && break
    sleep 2
  done
  [[ -n "$good" && "$good" == "$before_revision" ]] || { echo "Controlador ainda não registrou revisão saudável."; exit 1; }
  # Inject an invalid image locally. Never touch other namespaces or clusters.
  k set image deployment/demo demo=esteira-agentica/demo:invalid-test
  echo "Falha injetada. Aguardando agente SRE reverter automaticamente..."
  for i in $(seq 1 90); do
    if [[ "$(k get deploy demo -o jsonpath='{.spec.template.spec.containers[0].image}')" == "$old" ]]; then
      k rollout status deploy/demo --timeout=120s
      k logs deployment/agentic-controller --tail=30
      echo "PASSOU: imagem restaurada pelo controlador."
      exit 0
    fi
    sleep 2
  done
  k get pods; k logs deployment/agentic-controller --tail=30
  echo "FALHOU: a recuperação automática não foi observada."; exit 1
}
case "${1:-}" in
 tools) tools;;
 up) up;;
 demo) chaos;;
 status) k get deploy,pods,svc,events;;
 logs) k logs -f deployment/agentic-controller;;
 k9s) need k9s; KUBECONFIG="$KCFG" k9s -n "$NS";;
 port) k port-forward svc/demo 18080:8080;;
 down) need kind; kind delete cluster --name "$CLUSTER";;
 *) echo "Uso: $0 {tools|up|demo|status|logs|k9s|port|down}"; exit 2;;
esac
