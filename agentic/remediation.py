"""Propose and apply strictly bounded edits; no execution from model output."""
from __future__ import annotations
import hashlib, json, os, re
from pathlib import Path
from .agents import Model, specialist_reports
from .core import config, inventory, safe_path, redact

EXT={".py",".js",".jsx",".ts",".tsx",".java",".kt",".kts",".go",".cs",".dart",".swift",".json",".md",".yaml",".yml",".css",".scss",".html",".txt",".xml",".toml",".gradle"}
DENIED_PARTS={".git",".github",".agentic","agentic","scripts",".ssh","secrets","node_modules","vendor"}
DENIED_NAMES={".agentic.json","Dockerfile","Makefile","CODEOWNERS","package-lock.json","yarn.lock","pnpm-lock.yaml"}
def sha(value:bytes)->str: return hashlib.sha256(value).hexdigest()
def permitted(root:Path,path:str,cfg:dict, deterministic=False)->Path:
    p=safe_path(root,path); parts=Path(path).parts
    if any(x in DENIED_PARTS or x.startswith(".") for x in parts) or any((root.joinpath(*parts[:i])).is_symlink() for i in range(1,len(parts)+1)):
        raise ValueError("protected or symlink path")
    if deterministic and path in ("README.md","docs/agentic-inventory.md"): return p
    if path in DENIED_NAMES or p.name in DENIED_NAMES or not p.suffix in EXT: raise ValueError("protected file type")
    if not any(path.startswith(prefix) for prefix in cfg.get("allowed_prefixes",[])): raise ValueError("path not allowlisted")
    if not p.is_file(): raise ValueError("model may edit existing files only")
    return p

def edit(root,path,new,cfg,deterministic=False):
    p=permitted(root,path,cfg,deterministic)
    if not isinstance(new,str) or "\x00" in new or len(new.encode())>int(cfg.get("max_bytes_per_file",24000)): raise ValueError("invalid content size")
    old=p.read_bytes() if p.is_file() else b""
    if not deterministic and redact(new)!=new: raise ValueError("possible secret detected")
    return {"path":path,"old_sha256":sha(old),"exists":p.exists(),"content":new,"kind":"deterministic" if deterministic else "model"}

BASE_REFERENCE=re.compile(r"[A-Za-z0-9][A-Za-z0-9._/:@-]{0,199}")
def container_dockerfile(root,container):
    path=container["dockerfile"]
    p=safe_path(root,path); parts=Path(path).parts
    if not p.is_file() or any(x in DENIED_PARTS or x.startswith(".") for x in parts) or any(root.joinpath(*parts[:i]).is_symlink() for i in range(1,len(parts)+1)):
        return None
    if p.name!="Dockerfile" and not p.name.endswith(".Dockerfile"): return None
    return p

def base_edit(root,container):
    """Only authorized, exact FROM substitutions; no arbitrary Dockerfile writes."""
    path=container["dockerfile"]; p=container_dockerfile(root,container)
    if p is None: return None
    old=p.read_text()
    for rule in container.get("base_image_replacements",[]):
        source,target=rule.get("from"),rule.get("to")
        if not isinstance(source,str) or not isinstance(target,str) or source==target or not BASE_REFERENCE.fullmatch(source) or not BASE_REFERENCE.fullmatch(target): continue
        pattern=r"(?m)^(FROM[ \t]+)"+re.escape(source)+r"(?=[ \t\r]*$|[ \t]+(?:AS|as)[ \t]+[\w.-]+[ \t\r]*$)"
        new,count=re.subn(pattern,lambda m:m.group(1)+target,old,flags=0)
        if count==1:
            return {"path":path,"old_sha256":sha(p.read_bytes()),"exists":True,"content":new,"kind":"base-image","image":container["name"]}
    return None

def alpine_upgrade_edit(root,container):
    """Only insert a constant package update instruction for an explicitly authorized Alpine base."""
    base=container.get("alpine_upgrade_base")
    if not isinstance(base,str) or not BASE_REFERENCE.fullmatch(base) or "alpine" not in base.lower(): return None
    p=container_dockerfile(root,container)
    if p is None: return None
    old=p.read_text()
    command="RUN apk upgrade --no-cache"
    if any(line.strip()==command for line in old.splitlines()): return None
    pattern=r"(?m)^(FROM[ \t]+"+re.escape(base)+r"[ \t]*)(?:\r?\n|$)"
    new,count=re.subn(pattern,lambda m:m.group(1)+"\n"+command+"\n",old)
    if count!=1: return None
    return {"path":container["dockerfile"],"old_sha256":sha(p.read_bytes()),"exists":True,"content":new,"kind":"alpine-upgrade","image":container["name"]}

def base_plans(root,findings):
    edits=[]
    for container in config(root).get("containers",[]):
        # Image vulnerabilities from the OS package scanner only; candidates are explicitly declared.
        matching=[f for f in findings if f.get("image")==container["name"] and f.get("target_class")=="os-pkgs" and f.get("status")=="fail" and f.get("check","").startswith("vulnerability:")]
        if not matching: continue
        candidate=alpine_upgrade_edit(root,container) if any(f.get("fixed_version") for f in matching) else None
        if not candidate: candidate=base_edit(root,container)
        if candidate: edits.append(candidate)
    return edits

def context_files(root,report,policy):
    files=[]; projects={f["project"] for f in report["findings"] if f["status"]=="fail"}
    for prefix in policy.get("allowed_prefixes",[]):
        p=safe_path(root,prefix.rstrip("/"))
        if not p.is_dir(): continue
        for file in sorted(p.rglob("*")):
            if len(files)>=12: return files
            path=file.relative_to(root).as_posix()
            if not any(proj=="." or path.startswith(proj+"/") for proj in projects): continue
            try:
                permitted(root,path,policy); raw=file.read_text()
                if len(raw.encode())>10000 or redact(raw)!=raw: continue
                files.append({"path":path,"content":raw})
            except (ValueError,OSError,UnicodeError): continue
    return files

def plan(root:Path, report:dict)->dict:
    policy=config(root).get("remediation",{}); model=Model()
    agents=specialist_reports(report,model)
    findings=[f for f in report["findings"] if f["status"]=="fail"]
    edits=[]; reasons=[]
    if any(f["check"]=="inventory" for f in findings):
        edits.append(edit(root,"docs/agentic-inventory.md",inventory(report["projects"]),policy,True)); reasons.append("Atualiza inventário por detecção real de stacks.")
    if any(f["check"]=="readme" for f in findings):
        content="# Aplicação\n\n## Estrutura\n\nConsulte [o inventário de aplicações](docs/agentic-inventory.md).\n\n## Verificações\n\nExecute `python3 -m agentic audit --security`.\n"
        edits.append(edit(root,"README.md",content,policy,True)); reasons.append("Adiciona README mínimo com comandos reais.")
    # Try only base replacements declared by the repository operator. A successful full rescan is mandatory.
    for candidate in base_plans(root,findings):
        if len(edits)<int(policy.get("max_files",5)) and candidate["path"] not in {e["path"] for e in edits}:
            edits.append(candidate); reasons.append("Testa atualização de pacotes ou imagem-base pré-autorizada com base em CVEs de pacotes do sistema.")
    # No model-generated changes unless explicitly enabled in both repo policy and environment.
    model_status="disabled"
    if model.enabled and policy.get("allow_ai_edits") and any(f["category"] not in ("docs","discovery") for f in findings):
        try:
            files=context_files(root,report,policy)
            response=model.ask("remediator",{"task":"Retorne {reason, edits:[{path,content}]} com arquivos existentes completos; alterações mínimas. Não altere credenciais, CI, testes para mascarar falhas, permissões ou dependências sem evidência.", "failures":findings[:12],"specialists":agents,"files":files})
            candidate=[]; allowed={x["path"] for x in files}
            for change in response.get("edits",[]):
                if change["path"] not in allowed: raise ValueError("unknown model path")
                candidate.append(edit(root,change["path"],change["content"],policy))
            if len({e["path"] for e in candidate+edits})!=len(candidate+edits) or len(candidate+edits)>int(policy.get("max_files",5)): raise ValueError("bounded edit limit exceeded")
            review=model.ask("reviewer",{"task":"Retorne {approved: true/false, reason}. Revise o conteúdo antes e depois e a relação com a causa. Rejeite tentativas de reduzir testes/segurança.","failures":findings[:10],"before":files,"edits":candidate})
            if review.get("approved") is True:
                edits.extend(candidate); reasons.append(str(response.get("reason","Model candidate"))[:1000]); model_status="reviewed"
            else: model_status="rejected"
        except Exception as e: model_status="error:"+type(e).__name__
    return {"schema":1,"edits":edits,"reason":reasons,"specialists":agents,"model_status":model_status,
            "baseline_failures":[f["id"] for f in findings]}

def apply(root:Path,obj:dict)->list[str]:
    cfg=config(root).get("remediation",{}); changes=[]; seen=set()
    if not isinstance(obj.get("edits"),list) or len(obj["edits"])>int(cfg.get("max_files",5)): raise ValueError("too many edits")
    for e in obj["edits"]:
        path=e["path"]; deterministic=e.get("kind")=="deterministic"
        if path in seen: raise ValueError("duplicate path")
        seen.add(path)
        if e.get("kind") in ("base-image","alpine-upgrade"):
            matches=[c for c in config(root).get("containers",[]) if c.get("name")==e.get("image") and c.get("dockerfile")==path]
            validated=(alpine_upgrade_edit(root,matches[0]) if e.get("kind")=="alpine-upgrade" else base_edit(root,matches[0])) if len(matches)==1 else None
            if not validated or validated["content"]!=e["content"]: raise ValueError("invalid or unauthorized base image edit")
        else: validated=edit(root,path,e["content"],cfg,deterministic)
        if validated["old_sha256"]!=e["old_sha256"] or validated["exists"]!=e["exists"]: raise ValueError(f"stale file: {path}")
        changes.append((safe_path(root,path),e["content"]))
    # Validate every edit before writing any.
    for p,content in changes: p.parent.mkdir(parents=True,exist_ok=True); p.write_text(content)
    return [str(p.relative_to(root)) for p,_ in changes]

def validate(baseline:dict,candidate:dict,proposal:dict)->bool:
    if not proposal["edits"]: return False
    if baseline["security_enabled"] and not candidate["security_enabled"]: return False
    # All explicit failures must be resolved and no previously passing check can disappear.
    failed={f["id"] for f in candidate["findings"] if f["status"]=="fail"}
    covered={f["id"] for f in candidate["findings"] if f["status"]=="pass"}
    baseline_pass={f["id"] for f in baseline["findings"] if f["status"]=="pass"}
    baseline_fail={f["id"] for f in baseline["findings"] if f["status"]=="fail"}
    return bool(baseline_fail) and not failed and baseline_pass.issubset(covered) and candidate["summary"]["skip"]<=baseline["summary"]["skip"]
