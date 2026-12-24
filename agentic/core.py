from __future__ import annotations
import hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
from typing import Any

IGNORE = {".git", ".agentic", "node_modules", "vendor", ".venv", "venv", "target", "build", "dist", ".next", ".gradle", ".dart_tool", "__pycache__", "Pods"}
ROLES = {"discovery":"architect", "install":"build", "test":"qa", "lint":"quality", "quality":"quality", "build":"build", "security":"devsecops", "docs":"documentation", "runtime":"sre", "platform":"architect"}
SECRET_PATTERN = re.compile(r"(?i)(authorization\s*[:=]\s*(?:bearer\s+)?|(?:api[_-]?key|access[_-]?token|password|secret|token)\s*[:=]\s*)[^\s,;]+")
TOKEN_PATTERN = re.compile(r"(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{16,}|AKIA[A-Z0-9]{16})")

def redact(value: str) -> str:
    value = SECRET_PATTERN.sub(r"\1[REDACTED]", value)
    return TOKEN_PATTERN.sub("[REDACTED]", value)

def safe_path(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise ValueError("invalid relative path")
    p = root / relative
    if not p.resolve().is_relative_to(root.resolve()):
        raise ValueError("path escapes repository")
    return p

def config(root: Path) -> dict:
    file = root / ".agentic.json"
    return json.loads(file.read_text()) if file.is_file() else {}

def read_json(path: Path, default=None):
    try: return json.loads(path.read_text())
    except (OSError, ValueError): return default

def fingerprint(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:18]

def finding(check: str, project: str, category: str, status: str, detail: str, severity: str = "medium", **extra) -> dict:
    return dict(id=fingerprint(check, project), check=check, project=project, category=category,
                agent=ROLES.get(category, "orchestrator"), status=status, severity=severity,
                detail=redact(detail)[-3500:], **extra)

def step(name, category, args):
    return {"name":name,"category":category,"command":args}

def node_steps(p: Path) -> tuple[str,list]:
    pkg=read_json(p/"package.json", {}) or {}
    scripts=pkg.get("scripts", {})
    deps={**pkg.get("dependencies",{}), **pkg.get("devDependencies",{})}
    kind="react-native" if "react-native" in deps else ("frontend" if any(x in deps for x in ("react","vue","next","vite","@angular/core")) else "node")
    if (p/"pnpm-lock.yaml").exists(): manager="pnpm"; install=["pnpm","install","--frozen-lockfile"]; run=["pnpm","run"]
    elif (p/"yarn.lock").exists():
        manager="yarn"; modern=str(pkg.get("packageManager","")).startswith("yarn@") and not str(pkg.get("packageManager","")).startswith("yarn@1.")
        install=["yarn","install","--immutable" if modern else "--frozen-lockfile"]; run=["yarn","run"]
    elif (p/"package-lock.json").exists() or (p/"npm-shrinkwrap.json").exists(): manager="npm"; install=["npm","ci","--no-audit","--no-fund"]; run=["npm","run"]
    else: return kind,[step("missing-lockfile","install",[])]
    steps=[step(f"{manager}-install","install",install)]
    for script in ("lint","typecheck","test","build"):
        if script in scripts:
            command=run+[script]
            steps.append(step(script, "quality" if script=="typecheck" else ("lint" if script=="lint" else script), command))
    return kind,steps

def discover(root: Path, settings:dict) -> list[dict]:
    if "projects" in settings:
        projects=[]
        for pr in settings["projects"]:
            p=safe_path(root,pr["path"])
            if not p.is_dir(): raise ValueError(f"project does not exist: {pr['path']}")
            for s in pr["steps"]:
                if not isinstance(s["command"],list) or not s["command"] or not all(isinstance(a,str) and a for a in s["command"]): raise ValueError("commands must be argv arrays")
            projects.append(pr)
        return projects
    projects=[]
    max_depth=int(settings.get("max_depth",6))
    excluded=set(settings.get("exclude",[]))
    for base,dirs,files in os.walk(root):
        p=Path(base); rel=p.relative_to(root).as_posix()
        dirs[:]=sorted(d for d in dirs if d not in IGNORE and not d.startswith(".") and not (p/d).is_symlink() and (p/d).relative_to(root).as_posix() not in excluded)
        if len(p.relative_to(root).parts)>=max_depth: dirs[:]=[]
        f=set(files)
        candidates=[]
        if "package.json" in f:
            try: candidates.append(node_steps(p))
            except (ValueError, TypeError): candidates.append(("node",[step("invalid-package-json","install",[])]))
        if f.intersection({"pyproject.toml","requirements.txt","setup.py","Pipfile"}):
            st=[]
            if "requirements.txt" in f: st.append(step("pip-install","install",[sys.executable,"-m","pip","install","-r","requirements.txt"]))
            elif "setup.py" in f or ("pyproject.toml" in f and "[build-system]" in (p/"pyproject.toml").read_text(errors="replace")): st.append(step("pip-install","install",[sys.executable,"-m","pip","install","."]))
            if (p/"tests").is_dir():
                st.append(step("unit-tests","test",[sys.executable,"-m","unittest","discover","-s","tests","-v"]))
            st.append(step("compile-python","build",[sys.executable,"-m","compileall","-q","."]))
            candidates.append(("python",st))
        if "pom.xml" in f:
            candidates.append(("java-maven",[step("maven-verify","test",["bash","mvnw","-B","verify"] if "mvnw" in f else ["mvn","-B","verify"])]))
        elif "gradlew" in f or f.intersection({"build.gradle","build.gradle.kts"}):
            gradle=["bash","gradlew"] if "gradlew" in f else ["gradle"]
            candidates.append(("android-gradle" if (p/"app").is_dir() else "java-gradle",[step("gradle-check","test",gradle+["--no-daemon","check"]),step("gradle-build","build",gradle+["--no-daemon","assemble"])]))
        if "go.mod" in f: candidates.append(("go",[step("go-test","test",["go","test","./..."]),step("go-build","build",["go","build","./..."])]))
        if any(x.endswith((".sln",".csproj",".fsproj")) for x in f):
            candidates.append(("dotnet",[step("dotnet-test","test",["dotnet","test"]),step("dotnet-build","build",["dotnet","build","--configuration","Release"])]))
        if "pubspec.yaml" in f: 
            candidates.append(("flutter",[step("flutter-deps","install",["flutter","pub","get"]),step("flutter-analyze","lint",["flutter","analyze"]),step("flutter-test","test",["flutter","test"])]))
        if "Package.swift" in f: candidates.append(("swift",[step("swift-test","test",["swift","test"])]))
        if any(x.endswith((".xcodeproj",".xcworkspace")) for x in dirs):
            candidates.append(("ios-xcode",[step("xcode-platform-config","platform",[])]))
            dirs[:]=[d for d in dirs if not d.endswith((".xcodeproj",".xcworkspace"))]
        for kind,steps in candidates:
            projects.append({"path":rel,"kind":kind,"steps":steps})
    return projects

def run_command(args:list[str], cwd:Path, timeout:int, output_limit:int=12000) -> tuple[int,str]:
    if not args: return 2,"Missing reproducible configuration: define explicit command or commit a lockfile."
    if not shutil.which(args[0]): return 127,f"Required executable unavailable: {args[0]}"
    env=os.environ.copy(); env.update({"CI":"true","GIT_TERMINAL_PROMPT":"0","PYTHONUNBUFFERED":"1"})
    # Programs run in a read-only CI job without credentials. Never pass model or publishing tokens.
    for key in list(env):
        if re.search(r"(?i)(token|secret|password|api_key|credentials|authorization)",key): env.pop(key,None)
    try:
        import tempfile
        with tempfile.TemporaryFile() as log:
            process=subprocess.run(args,cwd=cwd,stdout=log,stderr=subprocess.STDOUT,timeout=timeout,env=env)
            log.seek(0,os.SEEK_END); size=log.tell(); log.seek(max(0,size-output_limit))
            return process.returncode,redact(log.read().decode("utf-8",errors="replace"))
    except subprocess.TimeoutExpired: return 124,f"Step exceeded {timeout}s."
    except OSError as exc: return 126,redact(str(exc))

def inventory(projects:list[dict]) -> str:
    lines=["# Inventário de aplicações", "", "Gerado automaticamente pela Esteira Agentica.", "", "| Caminho | Stack | Verificações |","|---|---|---|"]
    for p in sorted(projects,key=lambda x:(x["path"],x["kind"])):
        lines.append("| "+" | ".join([p["path"].replace("|","\\|"),p["kind"],", ".join(s["name"] for s in p["steps"])])+" |")
    if not projects: lines.append("| — | Não detectada | Configure .agentic.json |")
    return "\n".join(lines)+"\n"

def audit(root:Path,out:Path, security:bool=False, emit=True) -> dict:
    cfg=config(root); out.mkdir(parents=True,exist_ok=True); findings=[]
    projects=discover(root,cfg)
    if not projects:
        findings.append(finding("no-project", ".", "discovery","fail","Nenhuma stack detectada; configure projects em .agentic.json.","high"))
    timeout=int(cfg.get("timeout_seconds",600))
    for p in projects:
        failed_install=False
        if not any(s["category"]=="test" for s in p["steps"]):
            findings.append(finding(f"{p['kind']}:no-test",p["path"],"test","fail","Nenhuma verificação de testes configurada.","high"))
        for s in p["steps"]:
            name=f"{p['kind']}:{s['name']}"
            if failed_install:
                findings.append(finding(name,p["path"],s["category"],"skip","Pré-requisito de instalação falhou."))
                continue
            start=time.monotonic()
            rc,detail=run_command(s["command"],safe_path(root,p["path"]),timeout)
            status="pass" if rc==0 else "fail"
            if s["category"]=="install" and rc: failed_install=True
            f=finding(name,p["path"],s["category"],status,detail,"high" if rc else "info",returncode=rc,seconds=round(time.monotonic()-start,2))
            findings.append(f)
            if emit: print(f"[{status.upper()}] {p['path']} {name}: {rc}",flush=True)
    doc=root/"docs/agentic-inventory.md"
    if not (root/"README.md").is_file(): findings.append(finding("readme",".","docs","fail","README.md ausente.","medium"))
    else: findings.append(finding("readme",".","docs","pass","README.md presente.","info"))
    expected=inventory(projects)
    if not doc.is_file() or doc.read_text()!=expected: findings.append(finding("inventory",".","docs","fail","Inventário de stacks ausente ou desatualizado.","medium"))
    else: findings.append(finding("inventory",".","docs","pass","Inventário atualizado.","info"))
    if security:
        from .security import scan
        findings.extend(scan(root,out,cfg))
    else:
        findings.append(finding("security-not-run",".","security","skip","Scanner externo não executado; use --security."))
    return write_report(out,projects,findings,security)

def write_report(out:Path,projects:list[dict],findings:list[dict],security:bool)->dict:
    """Write the same evidence schema for independent CI phases and merged audits."""
    out.mkdir(parents=True,exist_ok=True)
    summary={s:sum(x["status"]==s for x in findings) for s in ("pass","fail","skip","warn")}
    report={"schema":1,"projects":projects,"findings":findings,"summary":summary,"security_enabled":security}
    (out/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    rows=["# Relatório da Esteira Agentica","",f"Passaram: {summary['pass']} | Falharam: {summary['fail']} | Ignorados: {summary['skip']} | Alertas: {summary['warn']}","","| Status | Agente | Projeto | Verificação |","|---|---|---|---|"]
    for f in findings:
        rows.append("| "+" | ".join(str(f[k]).replace("|","\\|").replace("\n"," ") for k in ("status","agent","project","check"))+" |")
    (out/"report.md").write_text("\n".join(rows)+"\n")
    return report

def security_audit(root:Path,out:Path)->dict:
    """Run scanner/image/SBOM stages independently on a Linux runner."""
    from .security import scan
    cfg=config(root); out.mkdir(parents=True,exist_ok=True)
    return write_report(out,discover(root,cfg),scan(root,out,cfg),True)

def combine_reports(checks:Path,security:Path,out:Path)->dict:
    """Join reports from the same revision without treating an executed scanner as skipped."""
    a=json.loads(checks.read_text()); b=json.loads(security.read_text())
    if a.get("schema")!=1 or b.get("schema")!=1 or a.get("security_enabled") is not False or b.get("security_enabled") is not True:
        raise ValueError("expected quality-only and security-only reports")
    def identity(r):
        return sorted((p["path"],p["kind"],tuple(s["name"] for s in p["steps"])) for p in r["projects"])
    if identity(a)!=identity(b): raise ValueError("discovered project scope differs between CI phases")
    if not any(f["check"]=="trivy" and f["category"]=="security" for f in b["findings"]):
        raise ValueError("security report missing required scanner outcome")
    findings=[f for f in a["findings"] if not (f["check"]=="security-not-run" and f["status"]=="skip")]
    if any(f["category"]=="security" for f in findings) or any(f["category"]!="security" for f in b["findings"]): raise ValueError("invalid report phase")
    findings.extend(b["findings"])
    if len({f["id"] for f in findings})!=len(findings): raise ValueError("duplicate finding identity")
    report=write_report(out,a["projects"],findings,True)
    sbom=security.parent/"sbom.cdx.json"
    if sbom.is_file(): shutil.copyfile(sbom,out/"sbom.cdx.json")
    return report
