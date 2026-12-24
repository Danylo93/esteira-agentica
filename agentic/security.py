"""Read-only Trivy scan. Never copy secret matches into reports."""
from __future__ import annotations
import json, os, shutil, subprocess, tempfile
from pathlib import Path
from .core import finding, fingerprint, redact, safe_path, run_command

TRIVY_IMAGE="aquasec/trivy:0.77.0"

def run_trivy(root:Path,args:list[str],timeout=900, image=TRIVY_IMAGE, target_mount=True):
    if shutil.which("trivy"):
        cmd=["trivy"]+args
        if target_mount: cmd.append(str(root.resolve()))
    elif shutil.which("docker"):
        cmd=["docker","run","--rm","-v",f"{root.resolve()}:/src:ro",image]+args
        if target_mount: cmd.append("/src")
    else: return 127,"","Trivy/Docker unavailable."
    try:
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            r=subprocess.run(cmd,stdout=stdout,stderr=stderr,timeout=timeout,env={k:v for k,v in os.environ.items() if not any(x in k.lower() for x in ("token","secret","password","api_key"))})
            stdout.seek(0); stderr.seek(0)
            return r.returncode,stdout.read().decode(errors="replace"),redact(stderr.read().decode(errors="replace"))[-1500:]
    except (OSError, subprocess.TimeoutExpired) as e: return 126,"",redact(str(e))

def parse_results(data:dict, block:set[str]) -> list[dict]:
    issues=[]
    for result in data.get("Results") or []:
        target=str(result.get("Target") or ".")[:250]
        if not target: target="."
        for category,key,idkey,detailkeys in [
            ("vulnerability","Vulnerabilities","VulnerabilityID",("PkgName","InstalledVersion","FixedVersion")),
            ("misconfiguration","Misconfigurations","ID",("Title","Status")),
            ("secret","Secrets","RuleID",("Category",)),
        ]:
            for item in result.get(key) or []:
                if category=="misconfiguration" and item.get("Status") not in (None,"FAIL"): continue
                severity=str(item.get("Severity") or "UNKNOWN").upper()
                detector=str(item.get(idkey) or "unknown")[:100]
                # Never include secret matches, code fragments, or full scanner JSON.
                detail="; ".join(f"{k}={str(item.get(k,''))[:200]}" for k in detailkeys)
                if category=="secret": detail="Possible credential detected; inspect securely and rotate if confirmed."
                check=f"{category}:{detector}"
                if category=="vulnerability": check+=":"+str(item.get("PkgName",""))[:150]
                metadata={"scanner":"trivy","target_class":str(result.get("Class") or "")}
                if category=="vulnerability":
                    metadata.update(vulnerability_id=detector,package=str(item.get("PkgName") or ""),installed_version=str(item.get("InstalledVersion") or ""),fixed_version=str(item.get("FixedVersion") or ""))
                if result.get("AgenticImage"): metadata["image"]=str(result["AgenticImage"])
                issues.append(finding(check,target,"security","fail" if severity in block or category=="secret" else "warn",detail,severity.lower(),**metadata))
    return list({i["id"]:i for i in issues}.values())

def scan(root:Path,out:Path,cfg:dict) -> list[dict]:
    sec=cfg.get("security",{}); block={x.upper() for x in sec.get("block_severities",["HIGH","CRITICAL"])}
    image=sec.get("trivy_image",TRIVY_IMAGE)
    rc,raw,err=run_trivy(root,["fs","--scanners","vuln,misconfig,secret","--format","json","--exit-code","0","--skip-dirs",".git,.agentic,node_modules"],image=image)
    if rc!=0: return [finding("trivy",".","security","fail",f"Scanner unavailable or failed ({rc}): {err}","high")]
    try: data=json.loads(raw)
    except ValueError: return [finding("trivy",".","security","fail","Invalid scanner output.","high")]
    findings=parse_results(data,block)
    findings.append(finding("trivy",".","security","pass",f"Scan executed; {len(findings)} finding(s).","info"))
    rc,sbom,err=run_trivy(root,["fs","--format","cyclonedx","--skip-dirs",".git,.agentic,node_modules"],image=image)
    if rc==0:
        try:
            data=json.loads(sbom); (out/"sbom.cdx.json").write_text(json.dumps(data,indent=2))
            findings.append(finding("sbom",".","security","pass","CycloneDX generated.","info"))
        except ValueError: findings.append(finding("sbom",".","security","fail","Invalid SBOM.","high"))
    else: findings.append(finding("sbom",".","security","fail",f"SBOM generation failed: {err}","high"))
    for container in cfg.get("containers",[]):
        findings.extend(scan_image(root,container,block,image))
    return findings

def scan_image(root:Path,container:dict,block:set[str],scanner_image:str)->list[dict]:
    """Build a declared image, export to tar; scanner does not need Docker socket."""
    name=container.get("name","image")
    import re
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,60}",name):
        return [finding("image-config",".","security","fail","Invalid image name.","high")]
    try:
        ctx=safe_path(root,container["context"]); dockerfile=safe_path(root,container["dockerfile"])
    except (KeyError,ValueError):
        return [finding("image-config",name,"security","fail","Invalid image paths.","high")]
    tag=f"agentic-scan/{name}:{os.getpid()}"
    code,detail=run_command(["docker","build","--pull","-f",str(dockerfile),"-t",tag,str(ctx)],root,1200)
    if code: return [finding("image-build",name,"security","fail",detail,"high")]
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tar=Path(tmp)/"image.tar"
            code,detail=run_command(["docker","save","-o",str(tar),tag],root,600)
            if code: return [finding("image-export",name,"security","fail",detail,"high")]
            args=["image","--input",str(tar) if shutil.which("trivy") else "/scan/image.tar","--scanners","vuln,secret","--format","json","--exit-code","0"]
            cmd=["trivy"]+args if shutil.which("trivy") else ["docker","run","--rm","-v",f"{tmp}:/scan:ro",scanner_image]+args
            proc=subprocess.run(cmd,capture_output=True,text=True,timeout=900,env={k:v for k,v in os.environ.items() if not any(x in k.lower() for x in ("token","secret","password","api_key"))})
            if proc.returncode: return [finding("image-scan",name,"security","fail",redact(proc.stderr)[-1500:],"high")]
            try: data=json.loads(proc.stdout)
            except ValueError: return [finding("image-scan",name,"security","fail","Invalid image scan output.","high")]
            for row in data.get("Results") or []:
                row["Target"]=name+":"+str(row.get("Target") or "image")
                row["AgenticImage"]=name
            return [finding("image-scan",name,"security","pass","Image scanned.","info")]+parse_results(data,block)
    except (OSError,subprocess.TimeoutExpired) as e: return [finding("image-scan",name,"security","fail",type(e).__name__,"high")]
    finally:
        run_command(["docker","image","rm",tag],root,30)
