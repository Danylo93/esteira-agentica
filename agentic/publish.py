"""Trusted publication job: reapply the validated proposal, never execute candidate code."""
import json,os,subprocess
from pathlib import Path
from .remediation import apply

def run(args, capture=True):
    return subprocess.check_output(args,text=True).strip() if capture else subprocess.run(args,check=True)
def main():
    branch="agentic/remediation"
    base=os.environ["BASE_BRANCH"]; repo=os.environ["GITHUB_REPOSITORY"]; expected=os.environ["EXPECTED_SHA"]
    current=run(["gh","api",f"repos/{repo}/git/ref/heads/{base}","--jq",".object.sha"])
    if current!=expected: print("Default branch moved; next scheduled run will retry."); return
    prs=json.loads(run(["gh","pr","list","--repo",repo,"--head",branch,"--state","open","--json","number"]))
    if prs: print("Existing remediation PR; do not overwrite."); return
    run(["gh","auth","setup-git"],False)
    remote=run(["git","ls-remote","--heads","origin",branch])
    if remote: print("Existing remediation branch; review/delete it before retrying."); return
    obj=json.loads(Path(".agentic/proposal/plan.json").read_text())
    paths=apply(Path(".").resolve(),obj)
    if not paths: return
    run(["git","config","user.name","agentic-devops[bot]"],False)
    run(["git","config","user.email","agentic-devops[bot]@users.noreply.github.com"],False)
    run(["git","switch","-c",branch],False)
    run(["git","add","--",*paths],False)
    run(["git","commit","-m","fix: validated agentic remediation"],False)
    run(["git","push","origin",f"HEAD:refs/heads/{branch}"],False)
    run(["gh","pr","create","--repo",repo,"--head",branch,"--base",base,"--title","Agentic: remediation validated","--body","Correção proposta pelo orquestrador, aplicada em job isolado e validada pelo CI. Revise os diffs e as evidências da execução antes do merge."],False)
if __name__=="__main__": main()
