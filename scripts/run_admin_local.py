#!/usr/bin/env python3
"""
CloudMart — Dedicated Admin Server (Cổng Quản Trị Riêng Biệt)
HTTPS port 6443 | Tách biệt hoàn toàn khỏi 3 local Web Bán Hàng (7443, 8443, 9443/9444)

Chạy trên Terminal riêng:
  python3 scripts/run_admin_local.py

Truy cập:
  https://localhost:6443/
"""

import http.server
import json
import mimetypes
import ssl
import subprocess
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from admin_portal import init_console_utf8, ensure_ssl_files
from cloudmart_sync import inject_head_sync, route_api_request, get_sync_toast_script

init_console_utf8()

# ─── Cấu hình ─────────────────────────────────────────────────────────────────
ADMIN_PORT = 6443
LB_PORT    = 7443
BASE_DIR   = Path(__file__).parent.parent
DEMO_DIR   = BASE_DIR / "demo_pages"
SSL_DIR    = BASE_DIR / "scripts" / "ssl"
CERT_FILE  = SSL_DIR / "server.crt"
KEY_FILE   = SSL_DIR / "server.key"

C = {
    'green': '\033[92m', 'yellow': '\033[93m', 'red': '\033[91m',
    'blue': '\033[94m', 'cyan': '\033[96m', 'magenta': '\033[95m',
    'bold': '\033[1m', 'dim': '\033[2m', 'reset': '\033[0m',
}
def clr(t, *cs): return ''.join(C[c] for c in cs if c in C) + str(t) + C['reset']
def ts(): return datetime.now().strftime('%H:%M:%S')


def ensure_ssl_cert():
    return ensure_ssl_files(CERT_FILE, KEY_FILE, BASE_DIR)


class AdminHandler(http.server.BaseHTTPRequestHandler):

    def _resolve(self):
        path = self.path.split('?')[0].split('#')[0]
        clean = path.lstrip('/')

        if path == '/' or clean in ('', 'admin', 'admin/'):
            return DEMO_DIR / "admin" / "index.html"
        if clean.startswith('admin/'):
            return DEMO_DIR / "admin" / clean[len('admin/'):]

        if clean.startswith('assets/'):
            asset = clean[len('assets/'):]
            for base in [DEMO_DIR / "admin" / "assets",
                         DEMO_DIR / "assets",
                         DEMO_DIR / "products" / "assets",
                         DEMO_DIR / "frontend" / "assets"]:
                f = base / asset
                if f.exists():
                    return f
            return DEMO_DIR / "assets" / asset

        return DEMO_DIR / clean

    def _send_lb_stats_proxy(self):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            with urllib.request.urlopen(f"https://127.0.0.1:{LB_PORT}/lb-stats", context=ctx, timeout=1.5) as r:
                data = r.read()
        except Exception:
            data = json.dumps({
                "main_users": 0,
                "main_max_users": 10,
                "support_users": 0,
                "is_overloaded": False,
                "active_nodes": [],
                "req_per_sec": 0.0,
            }).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, file_path):
        try:
            data = file_path.read_bytes()
        except Exception as e:
            self.send_error(500, str(e))
            return
        ct, _ = mimetypes.guess_type(str(file_path))
        if (ct or '').startswith('text/html'):
            try:
                html = data.decode('utf-8')
                html = inject_head_sync(html)
                idx = html.lower().rfind('</body>')
                if idx != -1:
                    html = html[:idx] + get_sync_toast_script() + html[idx:]
                data = html.encode('utf-8')
            except Exception:
                pass
        self.send_response(200)
        self.send_header('Content-Type', ct or 'application/octet-stream')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('X-Served-By', f'Admin-Local-{ADMIN_PORT}')
        self.send_header('Cache-Control', 'no-cache, no-store')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(data)

    def _proxy_ha_admin(self, method):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        target_url = f"https://127.0.0.1:{LB_PORT}{self.path}"
        body_bytes = None
        if method == 'POST':
            length = int(self.headers.get('Content-Length', '0') or 0)
            body_bytes = self.rfile.read(length) if length > 0 else b'{}'
        req = urllib.request.Request(target_url, data=body_bytes, method=method)
        for h in ('Cookie', 'Content-Type'):
            v = self.headers.get(h)
            if v:
                req.add_header(h, v)
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=3) as resp:
                data = resp.read()
                self.send_response(resp.status)
                for k, v in resp.headers.items():
                    if k.lower() not in ('transfer-encoding', 'connection', 'content-length'):
                        self.send_header(k, v)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        except urllib.error.HTTPError as e:
            data = e.read()
            self.send_response(e.code)
            self.send_header('Content-Type', e.headers.get('Content-Type', 'application/json; charset=utf-8'))
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception:
            msg = json.dumps({"error": "Chưa chạy Load Balancer HA (cổng 7443)"}).encode('utf-8')
            self.send_response(503)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)

    def do_GET(self):
        path_only = self.path.split('?')[0].split('#')[0].rstrip('/')
        if path_only == '/ha-admin' or path_only.startswith('/ha-admin/') or path_only.startswith('/api/ha-admin/'):
            self._proxy_ha_admin('GET')
            return
        if path_only == '/lb-stats':
            self._send_lb_stats_proxy()
            return
        if route_api_request(self, self.path, 'GET'):
            return
        # Storefront shortcuts clicked from Admin portal redirect cleanly to LB (:7443)
        if path_only in ('/frontend', '/products', '/checkout'):
            target = f"https://localhost:{LB_PORT}{path_only}/"
            self.send_response(302)
            self.send_header('Location', target)
            self.end_headers()
            return
        fp = self._resolve()
        if fp.is_dir():
            fp = fp / "index.html"
        if not fp.exists():
            self.send_error(404, f"Not found: {self.path}")
            return
        self._send_file(fp)

    def do_POST(self):
        path_only = self.path.split('?')[0].split('#')[0].rstrip('/')
        if path_only == '/ha-admin' or path_only.startswith('/ha-admin/') or path_only.startswith('/api/ha-admin/'):
            self._proxy_ha_admin('POST')
            return
        if route_api_request(self, self.path, 'POST'):
            return
        self.send_error(404)

    def do_HEAD(self):
        self.send_response(200)
        self.send_header('X-Served-By', f'Admin-Local-{ADMIN_PORT}')
        self.end_headers()

    def log_message(self, fmt, *args):
        status = args[1] if len(args) > 1 else '???'
        sc = 'green' if status.startswith('2') else ('yellow' if status.startswith('3') else 'red')
        path = self.path[:55] + ('…' if len(self.path) > 55 else '')
        print(clr(f"  [{ts()}][ADMIN:{ADMIN_PORT}] {self.command} {path}", 'dim') +
              " → " + clr(status, sc))


def main():
    cert, key = ensure_ssl_cert()

    print(clr("""
╔══════════════════════════════════════════════════════════╗
║   🛡️   CloudMart — LOCAL RIÊNG CHO TÀI KHOẢN ADMIN      ║
║        Quản Lý Kho & Nhận Cảnh Báo Quá Tải Hệ Thống     ║
╚══════════════════════════════════════════════════════════╝""", 'bold', 'magenta'))

    print(f"""
  {clr('🌐 Admin Kho & Đơn hàng:', 'cyan')}   {clr(f'https://localhost:{ADMIN_PORT}/', 'bold', 'cyan')}
  {clr('🛡️  Admin Ngưỡng & Backup HA:', 'cyan')} {clr(f'https://localhost:{ADMIN_PORT}/ha-admin', 'bold', 'yellow')}
  {clr('🔐 Tài khoản:', 'yellow')}   admin@cloudmart.vn (hoặc admin)  /  admin123
  {clr('📦 Kho dữ liệu:', 'blue')} {BASE_DIR / 'scripts' / 'ssl' / 'shared_store.json'}

  {clr('Tách biệt hoàn toàn khỏi 3 local Web Khách hàng:', 'green')}
    • Web Load Balancer : https://localhost:7443/
    • Web Chính (Main)  : https://localhost:8443/
    • Web Dự Phòng      : https://localhost:9443/ & :9444/

  {clr('💡 Nhấn Ctrl+C để tắt Admin Server.', 'dim')}
  {clr('─' * 58, 'dim')}
""")

    class ThreadedHTTPSServer(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True
        request_queue_size = 64

    server = ThreadedHTTPSServer(('0.0.0.0', ADMIN_PORT), AdminHandler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print(clr(f"\n  🛑 Đã dừng Admin Server (Port {ADMIN_PORT}).\n", 'yellow', 'bold'))
        server.server_close()


if __name__ == '__main__':
    main()
