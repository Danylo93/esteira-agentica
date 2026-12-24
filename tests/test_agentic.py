import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from agentic.core import audit,discover,inventory,finding,redact
from agentic.remediation import plan,apply,validate,edit
from agentic.security import parse_results
from agentic.agents import route
from agentic.runtime import Controller,GOOD,REV,MANAGED,AUTO,FAILED,good_template,patch_operations

def put(root,path,value):
    p=root/path; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(value); return p

class AgenticTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
    def tearDown(self): self.temp.cleanup()
    def test_stack_discovery_polyglot(self):
        for path,value in {
            "backend/go.mod":"module example",
            "web/package.json":json.dumps({"dependencies":{"react":"1"},"scripts":{"test":"test","build":"build"}}),
            "web/package-lock.json":"{}",
            "mobile/package.json":json.dumps({"dependencies":{"react-native":"1"},"scripts":{"test":"test"}}),
            "mobile/package-lock.json":"{}",
            "api/pom.xml":"<project/>",
            "flutter/pubspec.yaml":"name: example",
            "py/pyproject.toml":"[project]",
            "native/gradlew":"#!/bin/sh\n",
            "windows/app.csproj":"<Project/>",
            "ios/Package.swift":"// swift",
            "web/node_modules/fake/package.json":"{}"
        }.items(): put(self.root,path,value)
        kinds={p["kind"] for p in discover(self.root,{})}
        self.assertEqual(kinds,{"go","frontend","react-native","java-maven","flutter","python","java-gradle","dotnet","swift"})
    def test_context_routing(self):
        f=finding("frontend:test","web","test","fail","error","high")
        obj={"findings":[f],"projects":[{"kind":"frontend","path":"web"}]}
        roles=route(obj)
        self.assertEqual(roles["frontend"],[f]); self.assertEqual(roles["qa"],[f])
        self.assertFalse(roles["mobile"])
    def test_docs_remediation_and_validation(self):
        put(self.root,"service/pyproject.toml","[project]\nname='demo'\n")
        put(self.root,"service/tests/test_ok.py","import unittest\nclass T(unittest.TestCase):\n def test_ok(self): self.assertTrue(True)\n")
        baseline=audit(self.root,self.root/".agentic/base",emit=False)
        self.assertEqual(baseline["summary"]["fail"],2)
        proposal=plan(self.root,baseline)
        self.assertEqual(len(proposal["edits"]),2)
        self.assertEqual(set(apply(self.root,proposal)),{"README.md","docs/agentic-inventory.md"})
        candidate=audit(self.root,self.root/".agentic/candidate",emit=False)
        self.assertTrue(validate(baseline,candidate,proposal))
        self.assertEqual(candidate["summary"]["fail"],0)
    def test_bad_patch_is_rejected(self):
        with self.assertRaises(ValueError): edit(self.root,"../outside.py","bad",{"allowed_prefixes":["../"]})
        with self.assertRaises(ValueError): edit(self.root,".github/workflows/ci.yml","bad",{"allowed_prefixes":[".github/"]})
        put(self.root,"src/a.py","ok")
        proposal=edit(self.root,"src/a.py","new",{"allowed_prefixes":["src/"]})
        put(self.root,".agentic.json",json.dumps({"remediation":{"allowed_prefixes":["src/"]}}))
        put(self.root,"src/a.py","modified")
        with self.assertRaises(ValueError): apply(self.root,{"edits":[proposal]})
    def test_scanner_does_not_leak_matches(self):
        data={"Results":[{"Target":"package.json","Vulnerabilities":[{"VulnerabilityID":"CVE-test","PkgName":"foo","Severity":"HIGH"}],"Secrets":[{"RuleID":"secret","Match":"should-not-leak","Severity":"LOW"}]}]}
        findings=parse_results(data,{"HIGH","CRITICAL"})
        self.assertEqual(len(findings),2); self.assertTrue(all(f["status"]=="fail" for f in findings))
        self.assertNotIn("should-not-leak",json.dumps(findings))
    def test_lockfile_missing_is_reported(self):
        put(self.root,"package.json",'{"scripts":{"test":"ok"}}')
        self.assertEqual(discover(self.root,{})[0]["steps"][0]["name"],"missing-lockfile")
    def test_security_skipped_fails_validation(self):
        old={"findings":[],"security_enabled":True,"summary":{"skip":0}}
        self.assertFalse(validate(old,{"findings":[],"security_enabled":False,"summary":{"skip":0}},{"edits":[{}]}))
    def test_dependabot_polyglot(self):
        from agentic.dependencies import generate
        put(self.root,"app/package.json",'{"scripts":{"test":"ok"}}')
        put(self.root,"api/go.mod","module example")
        updates=generate(self.root)["updates"]
        self.assertEqual({(x["package-ecosystem"],x["directory"]) for x in updates},{("github-actions","/"),("npm","/app"),("gomod","/api")})
    def test_github_dedup(self):
        from agentic.github import publish_issues
        f=finding("compile","api","build","fail","compile error","high")
        with patch("agentic.github.api") as api:
            api.side_effect=[[{"number":42,"body":"<!-- agentic:"+f["id"]+" -->"}],{}]
            result=publish_issues({"findings":[f]},"test/repo","test-token")
            self.assertEqual(result[0]["state"],"existing")
            self.assertEqual(api.call_args_list[1].args[3],"PATCH")
    def test_pre_authorized_base_remediation(self):
        from agentic.remediation import base_edit
        put(self.root,"Dockerfile","FROM python:3.12-slim\nUSER 10001\n")
        container={"name":"api","dockerfile":"Dockerfile","base_image_replacements":[{"from":"python:3.12-slim","to":"python:3.12-alpine"}]}
        put(self.root,".agentic.json",json.dumps({"containers":[container]}))
        f=finding("vulnerability:CVE-example:lib","api:image","security","fail","no fixed version","high",image="api",target_class="os-pkgs")
        report={"projects":[],"findings":[f]}
        obj=plan(self.root,report)
        self.assertEqual(len(obj["edits"]),1)
        self.assertEqual(obj["edits"][0]["kind"],"base-image")
        bad=copy.deepcopy(obj); bad["edits"][0]["content"]+="RUN evil-command\n"
        with self.assertRaises(ValueError): apply(self.root,bad)
        apply(self.root,obj)
        self.assertEqual((self.root/"Dockerfile").read_text(),"FROM python:3.12-alpine\nUSER 10001\n")
    def test_alpine_package_upgrade_uses_real_fix_evidence(self):
        put(self.root,"Dockerfile","FROM python:3.12-alpine\nUSER 10001\n")
        cfg={"containers":[{"name":"api","dockerfile":"Dockerfile","alpine_upgrade_base":"python:3.12-alpine"}]}
        put(self.root,".agentic.json",json.dumps(cfg))
        f=finding("vulnerability:CVE-example:busybox","api:image","security","fail","fixed available","high",image="api",target_class="os-pkgs",fixed_version="1.2-r1")
        proposal=plan(self.root,{"projects":[],"findings":[f]})
        self.assertEqual(proposal["edits"][0]["kind"],"alpine-upgrade")
        bad=copy.deepcopy(proposal); bad["edits"][0]["content"]=bad["edits"][0]["content"].replace("apk upgrade","apk add")
        with self.assertRaises(ValueError): apply(self.root,bad)
        apply(self.root,proposal)
        self.assertEqual((self.root/"Dockerfile").read_text(),"FROM python:3.12-alpine\nRUN apk upgrade --no-cache\nUSER 10001\n")
        self.assertFalse(plan(self.root,{"projects":[],"findings":[f]})["edits"])
    def test_split_pipeline_combines_evidence(self):
        from agentic.core import security_audit,combine_reports
        put(self.root,"pyproject.toml","[project]\nname='demo'\n")
        put(self.root,"tests/test_ok.py","import unittest\nclass T(unittest.TestCase):\n def test_ok(self): self.assertTrue(True)\n")
        put(self.root,"README.md","# Demo\n")
        put(self.root,"docs/agentic-inventory.md",inventory(discover(self.root,{})))
        checks=audit(self.root,self.root/".agentic/checks",emit=False)
        self.assertEqual(checks["summary"]["skip"],1)
        with patch("agentic.security.scan",return_value=[finding("trivy",".","security","fail","scanner blocked CVE","high")]):
            sec=security_audit(self.root,self.root/".agentic/security")
        report=combine_reports(self.root/".agentic/checks/report.json",self.root/".agentic/security/report.json",self.root/".agentic/baseline")
        self.assertTrue(report["security_enabled"])
        self.assertEqual(report["summary"]["fail"],1)
        self.assertEqual(report["summary"]["skip"],0)
        self.assertEqual(report["summary"]["pass"],checks["summary"]["pass"])
        sec["projects"]=[]
        put(self.root,".agentic/security/report.json",json.dumps(sec))
        with self.assertRaises(ValueError):
            combine_reports(self.root/".agentic/checks/report.json",self.root/".agentic/security/report.json",self.root/".agentic/invalid")
    def test_redaction(self):
        self.assertNotIn("example-value",redact("token=example-value"))
    def test_symlink_is_rejected(self):
        outside=Path(self.temp.name)/"real.py"; outside.write_text("ok")
        (self.root/"src").mkdir(); (self.root/"src"/"link.py").symlink_to(outside)
        with self.assertRaises(ValueError): edit(self.root,"src/link.py","changed",{"allowed_prefixes":["src/"]})

class FakeKube:
    ns="test"
    def __init__(self,allow=True,stable=True):
        self.dep={"metadata":{"name":"web","uid":"d","resourceVersion":"1","generation":2,"labels":{MANAGED:"true",AUTO:"true" if allow else "false"},"annotations":{REV:"2",**({GOOD:"1"} if stable else {})}},"spec":{"replicas":1,"template":{"metadata":{"labels":{"app":"web"}},"spec":{"containers":[{"name":"web","image":"bad"}]}}},"status":{"observedGeneration":2,"updatedReplicas":1,"replicas":2}}
        def rs(rev,img,uid): return {"metadata":{"uid":uid,"annotations":{REV:rev},"ownerReferences":[{"uid":"d","controller":True}]},"spec":{"template":{"metadata":{"labels":{"app":"web","pod-template-hash":"hash"}},"spec":{"containers":[{"name":"web","image":img}]}}}}
        self.rs=[rs("1","good","r1"),rs("2","bad","r2")]
        self.pods=[{"metadata":{"ownerReferences":[{"uid":"r2"}]},"status":{"containerStatuses":[{"state":{"waiting":{"reason":"ErrImageNeverPull"}}}]}}]
        self.patches=[]
    def list_deployments(self): return [self.dep]
    def list_rs(self): return self.rs
    def list_pods(self): return self.pods
    def patch(self,d,values,template=None):
        self.patches.append((values,template)); d["metadata"]["annotations"].update({k:str(v) for k,v in values.items()})
        if template: d["spec"]["template"]=template

class KubernetesTest(unittest.TestCase):
    def test_recovery_and_dedup(self):
        k=FakeKube(); now=[1000]; c=Controller(k,grace=20,now=lambda:now[0])
        c.reconcile(); self.assertFalse(k.patches); now[0]+=25; c.reconcile()
        self.assertEqual(k.dep["spec"]["template"]["spec"]["containers"][0]["image"],"good")
        self.assertNotIn("pod-template-hash",k.dep["spec"]["template"]["metadata"]["labels"])
        self.assertEqual(k.patches[0][0][FAILED],"2")
        c.reconcile(); self.assertEqual(len(k.patches),1)
    def test_not_authorized(self):
        k=FakeKube(allow=False); c=Controller(k,grace=0,now=lambda:1000); c.reconcile(); self.assertFalse(k.patches)
    def test_no_known_good(self):
        k=FakeKube(stable=False); Controller(k,grace=0,now=lambda:1000).reconcile(); self.assertFalse(k.patches)
    def test_healthy_revision_recorded(self):
        k=FakeKube(stable=False); k.dep["status"].update({"replicas":1,"availableReplicas":1,"readyReplicas":1})
        Controller(k,now=lambda:1000).reconcile(); self.assertEqual(k.patches[0][0][GOOD],"2")
    def test_patch_compare_and_swap(self):
        k=FakeKube(); ops=patch_operations(k.dep,{GOOD:"1"},good_template(k.dep,k.rs))
        self.assertEqual(ops[0],{"op":"test","path":"/metadata/resourceVersion","value":"1"})
        self.assertEqual(ops[-1]["path"],"/spec/template")
