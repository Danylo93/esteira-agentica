"""Trusted workflow_run handler; only consume GitHub event metadata, not PR artifacts."""
import json,os
from pathlib import Path
from .core import finding
from .github import publish_issues
def main():
    evt=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    r=evt["workflow_run"]
    if r["conclusion"]!="failure" or r["head_repository"]["full_name"]!=os.environ["GITHUB_REPOSITORY"]: return
    f=finding("workflow-failure",str(r["head_branch"])[:200],"build","fail",f"Agentic CI failed. Run ID: {int(r['id'])}. Inspect workflow evidence: https://github.com/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{int(r['id'])}","high")
    print(json.dumps(publish_issues({"findings":[f]})))
if __name__=="__main__": main()
