import argparse,json
from pathlib import Path
from .core import audit,config,discover,inventory,security_audit,combine_reports
from .remediation import plan,apply,validate
from .github import publish_issues

def load(path): return json.loads(Path(path).read_text())
def dump(path,obj):
    p=Path(path); p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+"\n")
def main():
    parser=argparse.ArgumentParser(prog="agentic")
    parser.add_argument("--root",default=".")
    sub=parser.add_subparsers(dest="action",required=True)
    a=sub.add_parser("audit"); a.add_argument("--out",default=".agentic"); a.add_argument("--security",action="store_true"); a.add_argument("--report-only",action="store_true")
    a=sub.add_parser("security-audit"); a.add_argument("--out",default=".agentic/security"); a.add_argument("--report-only",action="store_true")
    a=sub.add_parser("combine"); a.add_argument("--checks",required=True); a.add_argument("--security",required=True); a.add_argument("--out",default=".agentic/baseline")
    sub.add_parser("discover"); sub.add_parser("inventory"); sub.add_parser("dependabot")
    p=sub.add_parser("plan"); p.add_argument("--report",default=".agentic/report.json"); p.add_argument("--out",default=".agentic/plan.json")
    p=sub.add_parser("apply"); p.add_argument("--plan",default=".agentic/plan.json")
    p=sub.add_parser("validate"); p.add_argument("--baseline",required=True); p.add_argument("--candidate",required=True); p.add_argument("--plan",required=True)
    p=sub.add_parser("issues"); p.add_argument("--report",default=".agentic/report.json")
    p=sub.add_parser("runtime"); p.add_argument("--namespace",default="agentic-lab"); p.add_argument("--once",action="store_true")
    args=parser.parse_args(); root=Path(args.root).resolve()
    if args.action=="audit":
        report=audit(root,Path(args.out),args.security); print(json.dumps(report["summary"])); return int(report["summary"]["fail"]>0 and not args.report_only)
    if args.action=="security-audit":
        report=security_audit(root,Path(args.out)); print(json.dumps(report["summary"])); return int(report["summary"]["fail"]>0 and not args.report_only)
    if args.action=="combine":
        report=combine_reports(Path(args.checks),Path(args.security),Path(args.out)); print(json.dumps(report["summary"])); return 0
    if args.action=="discover": print(json.dumps(discover(root,config(root)),indent=2)); return 0
    if args.action=="dependabot":
        from .dependencies import write
        print(write(root)); return 0
    if args.action=="inventory":
        doc=root/"docs/agentic-inventory.md"; doc.parent.mkdir(exist_ok=True); doc.write_text(inventory(discover(root,config(root)))); print(doc); return 0
    if args.action=="plan":
        p=plan(root,load(args.report)); dump(args.out,p); print(f"Proposed edits: {len(p['edits'])}; model: {p['model_status']}"); return 0
    if args.action=="apply": print(json.dumps(apply(root,load(args.plan)))); return 0
    if args.action=="validate":
        ok=validate(load(args.baseline),load(args.candidate),load(args.plan)); print(f"Validated: {ok}"); return 0 if ok else 1
    if args.action=="issues": print(json.dumps(publish_issues(load(args.report)),indent=2)); return 0
    if args.action=="runtime":
        from .runtime import run
        return run(args.namespace,args.once)
if __name__=="__main__": raise SystemExit(main())
