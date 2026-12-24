"""Generate real Dependabot update schedules for detected stacks; no guessed versions."""
import json
from pathlib import Path
from .core import config,discover

ECOSYSTEM={"node":"npm","frontend":"npm","react-native":"npm","python":"pip","java-maven":"maven","java-gradle":"gradle","android-gradle":"gradle","go":"gomod","dotnet":"nuget","flutter":"pub","swift":"swift"}

def generate(root:Path):
    cfg=config(root); targets={("github-actions","/")}
    for project in discover(root,cfg):
        ecosystem=ECOSYSTEM.get(project["kind"])
        if ecosystem: targets.add((ecosystem,"/" if project["path"]=="." else "/"+project["path"].strip("/")))
    for c in cfg.get("containers",[]):
        # Dependabot Docker updates expect standard Dockerfile paths.
        p=Path(c["dockerfile"])
        if p.name=="Dockerfile": targets.add(("docker","/"+p.parent.as_posix().strip("./")))
    return {"version":2,"updates":[{"package-ecosystem":ecosystem,"directory":directory,"schedule":{"interval":"weekly"},"open-pull-requests-limit":5} for ecosystem,directory in sorted(targets)]}
def write(root:Path):
    path=root/".github/dependabot.yml"
    if path.exists(): raise ValueError("Dependabot config already exists; preserve it.")
    path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(generate(root),indent=2)+"\n")
    return path
