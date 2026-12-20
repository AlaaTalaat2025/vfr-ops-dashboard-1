"""
Stock Sync SFTP Proxy — hosted on Render.com (free tier)
Receives CSV files + SFTP credentials from the vendor portal and uploads via SFTP.
"""
from http.server import HTTPServer, BaseHTTPRequestHandler
import json, io, os, traceback

try:
    import paramiko
except ImportError:
    import sys
    print("ERROR: paramiko not installed"); sys.exit(1)

PORT = int(os.environ.get("PORT", 10000))


class Handler(BaseHTTPRequestHandler):

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin",  "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(200)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/ping"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path != "/upload":
            self.send_response(404)
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", 0))
        body   = self.rfile.read(length)

        try:
            payload       = json.loads(body)
            sftp_cfg      = payload["sftp"]
            files         = payload["files"]   # [{name, content}]

            host          = sftp_cfg["host"]
            port          = int(sftp_cfg.get("port", 22))
            username      = sftp_cfg["username"]
            password      = sftp_cfg["password"]
            remote_folder = sftp_cfg.get("remote_folder", "assortment")

            transport = paramiko.Transport((host, port))
            transport.connect(username=username, password=password)
            sftp = paramiko.SFTPClient.from_transport(transport)

            try:
                sftp.stat(remote_folder)
            except FileNotFoundError:
                sftp.mkdir(remote_folder)

            results = []
            for f in files:
                remote_path = remote_folder + "/" + f["name"]
                data = f["content"].encode("utf-8")
                sftp.putfo(io.BytesIO(data), remote_path)
                print("Uploaded:", remote_path)
                results.append({"name": f["name"], "ok": True})

            sftp.close()
            transport.close()

            resp = json.dumps({"status": "ok", "results": results}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.end_headers()
            self.wfile.write(resp)

        except Exception as e:
            traceback.print_exc()
            resp = json.dumps({"status": "error", "message": str(e)}).encode()
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.end_headers()
            self.wfile.write(resp)

    def log_message(self, fmt, *args):
        print(fmt % args)


if __name__ == "__main__":
    server = HTTPServer(("0.0.0.0", PORT), Handler)
    print(f"SFTP Proxy running on port {PORT}")
    server.serve_forever()
