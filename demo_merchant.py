"""Tiny fake merchant service ("ABC") that answers GET /customers/<id>. Standard library only.
Run: python demo_merchant.py   (listens on :9000)"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

CUSTOMERS = {"alice": {"name": "Alice A.", "email": "alice@example.com", "active": True},
             "bob": {"name": "Bob B.", "email": "bob@example.com", "active": True}}


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        cid = self.path.rstrip("/").split("/")[-1]
        if self.path.startswith("/customers/") and cid in CUSTOMERS:
            body, code = json.dumps({"customer_id": cid, **CUSTOMERS[cid]}).encode(), 200
        else:
            body, code = b'{"error":"not found"}', 404
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 9000), H).serve_forever()
