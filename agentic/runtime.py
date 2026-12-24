"""Namespace-scoped Kubernetes reconciler. Last-known-good rollback, never arbitrary shell."""
from __future__ import annotations
import copy,json,os,re,ssl,time,urllib.request,urllib.error
from pathlib import Path
from urllib.parse import quote
from .core import finding

MANAGED="agentic.devops/managed"
AUTO="agentic.devops/autoremediate"
GOOD="agentic.devops/last-good-revision"
ROLLED="agentic.devops/last-rollback-at"
FAILED="agentic.devops/last-failed-revision"
REV="deployment.kubernetes.io/revision"
BAD_REASONS={"ImagePullBackOff","ErrImagePull","ErrImageNeverPull","CrashLoopBackOff","CreateContainerConfigError","CreateContainerError","RunContainerError"}
SERVICEACCOUNT=Path("/var/run/secrets/kubernetes.io/serviceaccount")

def log(event,**data):
    print(json.dumps({"agent":"sre-kubernetes","event":event,**data},ensure_ascii=False),flush=True)

def annotations(obj): return obj["metadata"].get("annotations") or {}
def owns(child,parent):
    return any(x.get("uid")==parent["metadata"].get("uid") and x.get("controller") for x in child["metadata"].get("ownerReferences",[]))
def healthy(dep):
    s=dep.get("status",{}); meta=dep["metadata"]; count=dep["spec"].get("replicas",1)
    return count>0 and s.get("observedGeneration",0)>=meta.get("generation",1) and all(s.get(x,0)==count for x in ("updatedReplicas","availableReplicas","readyReplicas","replicas"))

def signals(dep,sets,pods):
    revision=annotations(dep).get(REV)
    uid={rs["metadata"].get("uid") for rs in sets if owns(rs,dep) and annotations(rs).get(REV)==revision}
    reasons=set()
    for pod in pods:
        if not any(o.get("uid") in uid for o in pod["metadata"].get("ownerReferences",[])): continue
        for container in pod.get("status",{}).get("containerStatuses",[])+pod.get("status",{}).get("initContainerStatuses",[]):
            waiting=container.get("state",{}).get("waiting",{}).get("reason")
            if waiting in BAD_REASONS: reasons.add(waiting)
    if any(x.get("type")=="Progressing" and x.get("reason")=="ProgressDeadlineExceeded" for x in dep.get("status",{}).get("conditions",[])):
        reasons.add("ProgressDeadlineExceeded")
    return sorted(reasons)

def good_template(dep,sets):
    good=annotations(dep).get(GOOD); current=annotations(dep).get(REV)
    if not good or good==current: return None
    previous=[r for r in sets if owns(r,dep) and annotations(r).get(REV)==good]
    if len(previous)!=1: return None
    template=copy.deepcopy(previous[0]["spec"]["template"])
    template.get("metadata",{}).get("labels",{}).pop("pod-template-hash",None)
    return template

def ann_path(name): return "/metadata/annotations/"+name.replace("~","~0").replace("/","~1")
def patch_operations(dep,values,template=None):
    ops=[{"op":"test","path":"/metadata/resourceVersion","value":dep["metadata"]["resourceVersion"]}]
    if not dep["metadata"].get("annotations"): ops.append({"op":"add","path":"/metadata/annotations","value":{}})
    for name,value in values.items(): ops.append({"op":"add","path":ann_path(name),"value":str(value)})
    if template is not None: ops.append({"op":"replace","path":"/spec/template","value":template})
    return ops

class Kube:
    def __init__(self,namespace):
        if not re.fullmatch(r"[a-z0-9]([-a-z0-9]*[a-z0-9])?",namespace): raise ValueError("invalid namespace")
        self.ns=namespace
        host=os.environ["KUBERNETES_SERVICE_HOST"]; port=os.getenv("KUBERNETES_SERVICE_PORT","443")
        self.base=f"https://{host}:{port}"
        self.ssl=ssl.create_default_context(cafile=str(SERVICEACCOUNT/"ca.crt"))
    def request(self,path,method="GET",data=None):
        headers={"Authorization":"Bearer "+(SERVICEACCOUNT/"token").read_text().strip(),"Accept":"application/json"}
        if data is not None: headers["Content-Type"]="application/json-patch+json"
        req=urllib.request.Request(self.base+path,headers=headers,method=method,data=json.dumps(data).encode() if data is not None else None)
        with urllib.request.urlopen(req,context=self.ssl,timeout=15) as r: return json.load(r)
    def list_deployments(self): return self.request(f"/apis/apps/v1/namespaces/{self.ns}/deployments?labelSelector={quote(MANAGED+'=true')}")["items"]
    def list_rs(self): return self.request(f"/apis/apps/v1/namespaces/{self.ns}/replicasets")["items"]
    def list_pods(self): return self.request(f"/api/v1/namespaces/{self.ns}/pods")["items"]
    def patch(self,dep,values,template=None):
        return self.request(f"/apis/apps/v1/namespaces/{self.ns}/deployments/{quote(dep['metadata']['name'])}","PATCH",patch_operations(dep,values,template))

class Controller:
    def __init__(self,kube,grace=30,cooldown=300,now=time.time,action=True,issue_sink=None):
        self.kube=kube; self.grace=grace; self.cooldown=cooldown; self.now=now; self.action=action; self.issue_sink=issue_sink; self.seen={}; self.reported=set()
    def reconcile(self):
        deployments=self.kube.list_deployments(); rs=self.kube.list_rs(); pods=self.kube.list_pods()
        active=set()
        for d in deployments:
            meta=d["metadata"]; name=meta["name"]; a=annotations(d); revision=a.get(REV)
            if meta.get("labels",{}).get(MANAGED)!="true" or not revision: continue
            key=(meta["uid"],revision); active.add(key)
            if healthy(d):
                self.seen.pop(key,None); self.reported.discard(key)
                if a.get(GOOD)!=revision and self.action:
                    self.kube.patch(d,{GOOD:revision}); log("last_known_good",deployment=name,revision=revision)
                continue
            if d["spec"].get("replicas",1)<=0: continue
            # Never act until the deployment controller observes this spec.
            if d.get("status",{}).get("observedGeneration",0)<meta.get("generation",1): continue
            reason=signals(d,rs,pods)
            if not reason: self.seen.pop(key,None); continue
            first=self.seen.setdefault(key,self.now())
            if self.now()-first<self.grace and "ProgressDeadlineExceeded" not in reason: continue
            if key not in self.reported:
                log("incident",deployment=name,revision=revision,reasons=reason)
                self.reported.add(key)
                if self.issue_sink:
                    try: self.issue_sink({"findings":[finding("rollout:"+name,self.kube.ns,"runtime","fail",", ".join(reason),"high")]})
                    except Exception as e: log("issue_sink_error",error=type(e).__name__)
            if meta.get("labels",{}).get(AUTO)!="true" or not self.action: continue
            try: last=float(a.get(ROLLED,"0"))
            except ValueError: last=self.now()
            if a.get(FAILED)==revision or self.now()-last<self.cooldown: continue
            template=good_template(d,rs)
            if template is None:
                if self.now()-first<self.grace+15: log("rollback_unavailable",deployment=name,reason="No recorded healthy prior ReplicaSet")
                continue
            self.kube.patch(d,{ROLLED:self.now(),FAILED:revision},template)
            log("rollback_requested",deployment=name,failed_revision=revision,last_good=a.get(GOOD),reasons=reason)
        self.seen={k:v for k,v in self.seen.items() if k in active}
        self.reported.intersection_update(active)

def run(namespace,once=False):
    from .github import publish_issues
    sink=publish_issues if os.getenv("AGENTIC_RUNTIME_ISSUES","false").lower()=="true" and (os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")) else None
    kube=Kube(namespace)
    ctl=Controller(kube,int(os.getenv("AGENTIC_FAILURE_GRACE","30")),int(os.getenv("AGENTIC_COOLDOWN","300")),action=os.getenv("AGENTIC_RUNTIME_MODE","observe")=="repair",issue_sink=sink)
    log("started",namespace=namespace,repair=ctl.action,github_issues=bool(sink))
    while True:
        try: ctl.reconcile()
        except Exception as e:
            log("reconcile_error",error=type(e).__name__)
            if once: return 1
        if once: return 0
        time.sleep(int(os.getenv("AGENTIC_POLL_SECONDS","10")))
