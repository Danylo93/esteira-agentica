"""Limited GitHub issue sink; deduplicate by evidence fingerprint."""
import json, os, re, urllib.request
from .core import redact

def api(repo,token,path,method="GET",data=None):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo): raise ValueError("Invalid repository")
    req=urllib.request.Request(f"https://api.github.com/repos/{repo}/{path}",method=method,
        headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"agentic-devops"},data=json.dumps(data).encode() if data is not None else None)
    with urllib.request.urlopen(req,timeout=30) as r: return json.load(r)

def publish_issues(report,repo=None,token=None):
    repo=repo or os.getenv("GITHUB_REPOSITORY"); token=token or os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")
    if not repo or not token: raise RuntimeError("Configure GITHUB_REPOSITORY and an issue-scoped token.")
    old={}
    for page in range(1,21):
        rows=api(repo,token,f"issues?state=open&per_page=100&page={page}")
        for row in rows:
            if row.get("pull_request"): continue
            marker=re.search(r"<!-- agentic:([a-f0-9]{18}) -->",row.get("body") or "")
            if marker: old[marker.group(1)]=row
        if len(rows)<100: break
    outcomes=[]
    actionable=[f for f in report["findings"] if f["status"]=="fail"]
    actionable.sort(key=lambda f:{"critical":0,"high":1,"medium":2,"low":3}.get(f["severity"],4))
    for f in actionable[:25]:
        marker=f"<!-- agentic:{f['id']} -->"
        title=redact(f"[Agentic/{f['agent']}] {f['check']} — {f['project']}")[:235]
        detail=redact(f["detail"]).replace("```","'''").replace("@","@\u200b")
        body=f"{marker}\n**Agente:** {f['agent']} | **Severidade:** {f['severity']}\n\nProjeto: `{f['project']}`\n\nEvidência sanitizada:\n\n```text\n{detail[:2200]}\n```\n\nAção: investigar a causa, validar uma correção via CI e revisão."
        if f["id"] in old:
            row=old[f["id"]]
            if row.get("body")!=body: api(repo,token,f"issues/{row['number']}","PATCH",{"title":title,"body":body})
            outcomes.append({"id":f["id"],"number":row["number"],"state":"existing"})
        else:
            row=api(repo,token,"issues","POST",{"title":title,"body":body})
            outcomes.append({"id":f["id"],"number":row["number"],"state":"created"})
    return outcomes
