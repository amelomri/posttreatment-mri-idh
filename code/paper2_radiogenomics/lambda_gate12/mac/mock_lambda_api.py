"""Mock of the Lambda Cloud API on localhost (rehearsal of the Mac scripts only; never contacts Lambda).
  python mock_lambda_api.py <port>"""
import base64
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

STATE = {"instances": {}, "n": 0}
TYPES = {n: {"instance_type": {"name": n, "price_cents_per_hour": c},
             "regions_with_capacity_available": [{"name": "us-east-1"}] if cap else []}
         for n, c, cap in (("gpu_1x_a100_sxm4", 129, True), ("gpu_1x_a100", 129, True), ("gpu_1x_a10", 75, True),
                           ("gpu_8x_h100_sxm5", 2390, False))}


class H(BaseHTTPRequestHandler):
    def _auth(self):
        a = self.headers.get("Authorization", "")
        ok = a.startswith("Basic ") and base64.b64decode(a[6:]).decode() == "rehearsal_fake_key:"
        print("auth ok" if ok else "auth FAILED", self.path, flush=True)
        return ok

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if not self._auth():
            return self._send(401, {"error": "auth"})
        p = self.path.replace("/api/v1", "")
        if p == "/instances":
            return self._send(200, {"data": [i for i in STATE["instances"].values() if i["status"] != "terminated"]})
        if p.startswith("/instances/"):
            i = STATE["instances"].get(p.split("/")[-1])
            if not i or i["status"] == "terminated":
                return self._send(404, {"error": "not found"})
            return self._send(200, {"data": i})
        if p == "/instance-types":
            return self._send(200, {"data": TYPES})
        self._send(404, {})

    def do_POST(self):
        if not self._auth():
            return self._send(401, {"error": "auth"})
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        p = self.path.replace("/api/v1", "")
        if p == "/instance-operations/launch":
            STATE["n"] += 1
            iid = f"mock-{STATE['n']}"
            STATE["instances"][iid] = {"id": iid, "status": "active", "ip": "127.0.0.1",
                                       "instance_type": {"name": body["instance_type_name"]},
                                       "file_system_names": body.get("file_system_names", [])}
            return self._send(200, {"data": {"instance_ids": [iid]}})
        if p == "/instance-operations/terminate":
            out = []
            for iid in body.get("instance_ids", []):
                if iid in STATE["instances"]:
                    STATE["instances"][iid]["status"] = "terminated"
                    out.append({"id": iid})
            return self._send(200, {"data": {"terminated_instances": out}})
        self._send(404, {})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
