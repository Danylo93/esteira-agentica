import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

def payload(path):
    if path in ("/healthz", "/readyz"): return 200,{"status":"ok"}
    if path=="/": return 200,{"app":"esteira-agentica-demo","version":"1.0.0"}
    return 404,{"error":"not found"}

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path=="/metrics":
            body=b"agentic_demo_up 1\n"; self.send_response(200); self.send_header("Content-Type","text/plain"); self.end_headers(); self.wfile.write(body); return
        status,data=payload(self.path); body=json.dumps(data).encode()
        self.send_response(status); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)

if __name__=="__main__": ThreadingHTTPServer(("0.0.0.0",8080),Handler).serve_forever()
