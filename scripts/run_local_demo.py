#!/usr/bin/env python3
"""
CloudMart — ALB Chính (Main Load Balancer)
HTTPS port 8443 | Phục vụ từ demo_pages/

Tab 1: python3 scripts/run_local_demo.py
Ctrl+C để mô phỏng node sập → HA sẽ tự failover sang backup
"""

import ssl
import http.server
import urllib.request
import json
import os
import sys
import subprocess
import mimetypes
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent))
from cloudmart_sync import inject_head_sync, inject_before_body_end

# ─── Cấu hình ─────────────────────────────────────────────────────────────────
PORT      = 8443
NODE_NAME = "main"
BASE_DIR  = Path(__file__).parent.parent
DEMO_DIR  = BASE_DIR / "demo_pages"
SSL_DIR   = BASE_DIR / "scripts" / "ssl"
CERT_FILE = SSL_DIR / "server.crt"
KEY_FILE  = SSL_DIR / "server.key"

# ─── Màu sắc terminal ──────────────────────────────────────────────────────────
C = {
    'green':   '\033[92m', 'yellow': '\033[93m', 'red':     '\033[91m',
    'blue':    '\033[94m', 'cyan':   '\033[96m', 'magenta': '\033[95m',
    'bold':    '\033[1m',  'dim':    '\033[2m',  'reset':   '\033[0m',
}
def clr(t, *cs): return ''.join(C[c] for c in cs if c in C) + str(t) + C['reset']
def ts(): return datetime.now().strftime('%H:%M:%S')

# ─── SSL Certificate ───────────────────────────────────────────────────────────
def ensure_ssl_cert():
    SSL_DIR.mkdir(parents=True, exist_ok=True)
    if not CERT_FILE.exists() or not KEY_FILE.exists():
        print(clr("🔐 Tạo SSL certificate tự ký...", 'yellow'))
        r = subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048",
            "-keyout", str(KEY_FILE), "-out", str(CERT_FILE),
            "-days", "365", "-nodes",
            "-subj", "/C=VN/ST=HCM/L=HoChiMinh/O=CloudMart/OU=Demo/CN=localhost"
        ], capture_output=True, text=True)
        if r.returncode != 0:
            print(clr(f"❌ Lỗi tạo SSL: {r.stderr}", 'red'))
            sys.exit(1)
        print(clr("✅ SSL cert đã tạo!", 'green'))
    return str(CERT_FILE), str(KEY_FILE)

# ─── ALB Handler ───────────────────────────────────────────────────────────────
class ALBHandler(http.server.BaseHTTPRequestHandler):

    def _resolve(self):
        """Phân giải path sang file thực tế trong demo_pages/"""
        path = self.path.split('?')[0].split('#')[0]
        clean = path.lstrip('/')

        if path == '/' or clean == '' or clean == 'frontend' or clean == 'frontend/':
            return DEMO_DIR / "frontend" / "index.html"
        if clean.startswith('frontend/'):
            return DEMO_DIR / "frontend" / clean[len('frontend/'):]

        if clean == 'products' or clean == 'products/':
            return DEMO_DIR / "products" / "index.html"
        if clean.startswith('products/'):
            return DEMO_DIR / "products" / clean[len('products/'):]

        if clean == 'checkout' or clean == 'checkout/':
            return DEMO_DIR / "checkout" / "index.html"
        if clean.startswith('checkout/'):
            return DEMO_DIR / "checkout" / clean[len('checkout/'):]

        if clean.startswith('assets/'):
            asset = clean[len('assets/'):]
            for base in [DEMO_DIR / "assets",
                         DEMO_DIR / "products" / "assets",
                         DEMO_DIR / "frontend" / "assets",
                         DEMO_DIR / "checkout" / "assets"]:
                f = base / asset
                if f.exists():
                    return f
            return DEMO_DIR / "assets" / asset

        return DEMO_DIR / clean

    def _inject_direct_backup_widget(self, body_bytes):
        """Khi người dùng mở trực tiếp port 8443, vẫn hiện link dự phòng 9443/9444 nếu trang chính đầy."""
        try:
            html = body_bytes.decode('utf-8')
        except UnicodeDecodeError:
            return body_bytes
        if '</body>' not in html.lower():
            return body_bytes
        widget = """
<!-- CloudMart Direct Main Backup Links Widget -->
<style>
  #cm-lb-banner {
    position: fixed; top: 14px; left: 50%; transform: translateX(-50%);
    z-index: 999999; display: none; flex-wrap: wrap; align-items: center; gap: 10px;
    background: linear-gradient(135deg, #dc2626, #ea580c);
    color: #fff; padding: 12px 18px; border-radius: 14px;
    box-shadow: 0 12px 32px rgba(220, 38, 38, 0.45);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 13.5px; line-height: 1.4; max-width: 94vw;
    border: 1.5px solid rgba(255,255,255,0.35);
  }
  .cm-backup-link {
    display: inline-flex; align-items: center; gap: 6px;
    background: #ffffff; color: #b91c1c !important; text-decoration: none !important;
    padding: 6px 12px; border-radius: 999px; font-weight: 800; font-size: 12.5px;
    box-shadow: 0 3px 10px rgba(0,0,0,0.18); white-space: nowrap;
  }
  .cm-backup-link:hover { background: #fef2f2; transform: translateY(-1px); }
  #cm-lb-banner .cm-close {
    background: rgba(255,255,255,0.22); border: none; color: #fff;
    width: 26px; height: 26px; border-radius: 50%; cursor: pointer; font-weight: bold; margin-left: auto;
  }
  #cm-lb-pill {
    position: fixed; bottom: 16px; left: 16px; z-index: 999998;
    background: rgba(15, 23, 42, 0.92); color: #e2e8f0;
    padding: 7px 14px; border-radius: 999px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 12px; border: 1px solid rgba(255,255,255,0.15);
    display: flex; align-items: center; gap: 7px;
  }
  #cm-lb-dot { width: 8px; height: 8px; border-radius: 50%; background: #22c55e; }
</style>
<div id="cm-lb-banner">
  <span style="font-size:18px;">🔥</span>
  <span id="cm-lb-text">🚨 <b>TRANG CHỦ CHÍNH ĐÃ ĐẦY</b> — Vui lòng chuyển sang đường link dự phòng bên cạnh:</span>
  <div style="display:flex;flex-wrap:wrap;gap:8px;">
    <a class="cm-backup-link" id="cm-backup-1" href="https://localhost:9443/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://localhost:9443');">🔵 Dự phòng 1 (https://localhost:9443)</a>
    <a class="cm-backup-link" id="cm-backup-2" href="https://localhost:9444/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://localhost:9444');">🟣 Dự phòng 2 (https://localhost:9444)</a>
  </div>
  <button class="cm-close" onclick="document.getElementById('cm-lb-banner').style.display='none'">×</button>
</div>
<div id="cm-lb-pill">
  <span id="cm-lb-dot"></span>
  <span id="cm-lb-pill-text">Server: <b>Node-1 (Main:8443)</b></span>
</div>
<script>
(function() {
  let dismissed = false;
  const suffix = window.location.pathname + window.location.search;
  const b1 = document.getElementById('cm-backup-1');
  const b2 = document.getElementById('cm-backup-2');
  if (b1) b1.href = 'https://localhost:9443' + suffix;
  if (b2) b2.href = 'https://localhost:9444' + suffix;
  const closeBtn = document.querySelector('#cm-lb-banner .cm-close');
  if (closeBtn) closeBtn.addEventListener('click', () => { dismissed = true; });
  async function checkLb() {
    try {
      const res = await fetch('/lb-stats', { cache: 'no-store' });
      if (!res.ok) return;
      const st = await res.json();
      const banner = document.getElementById('cm-lb-banner');
      const text = document.getElementById('cm-lb-text');
      const dot = document.getElementById('cm-lb-dot');
      const pill = document.getElementById('cm-lb-pill-text');
      if (pill && st.main_max_users) {
        pill.innerHTML = 'Server: <b>Node-1 (Main:8443)</b> • Web chính: <b>' + st.main_users + '/' + st.main_max_users + '</b> người | Support: <b>' + st.support_users + '</b>';
      }
      if (st.is_overloaded || (st.main_max_users && st.main_users >= st.main_max_users)) {
        if (dot) dot.style.background = '#ef4444';
        if (banner && !dismissed) {
          text.innerHTML = '🚨 <b>TRANG CHỦ CHÍNH ĐÃ ĐẦY (' + st.main_users + '/' + st.main_max_users + ' người)</b> — Bấm vào đường link dự phòng bên cạnh để chuyển ngay:';
          banner.style.display = 'flex';
        }
      } else {
        if (dot) dot.style.background = '#22c55e';
        if (banner) banner.style.display = 'none';
        dismissed = false;
      }
    } catch(e) {}
  }
  checkLb();
  setInterval(checkLb, 1500);
})();
</script>
"""
        html = inject_head_sync(html)
        return inject_before_body_end(html, widget).encode('utf-8')

    def _send_lb_stats_proxy(self):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            with urllib.request.urlopen("https://127.0.0.1:7443/lb-stats", context=ctx, timeout=1.5) as r:
                data = r.read()
        except Exception:
            data = json.dumps({"main_users": 0, "main_max_users": 10, "support_users": 0, "is_overloaded": False}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', len(data))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, file_path):
        try:
            data = file_path.read_bytes()
        except Exception as e:
            self.send_error(500, str(e))
            return
        ct, _ = mimetypes.guess_type(str(file_path))
        if (ct or '').startswith('text/html') and self.headers.get('X-Via-LB') != '1':
            data = self._inject_direct_backup_widget(data)
        self.send_response(200)
        self.send_header('Content-Type',  ct or 'application/octet-stream')
        self.send_header('Content-Length', len(data))
        self.send_header('X-Served-By',   NODE_NAME)
        self.send_header('X-HA-Node',     f'{NODE_NAME}-{PORT}')
        self.send_header('Cache-Control', 'no-cache, no-store')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.rstrip('/') == '/lb-stats':
            self._send_lb_stats_proxy()
            return
        fp = self._resolve()
        if fp.is_dir():
            fp = fp / "index.html"
        if not fp.exists():
            self.send_error(404, f"Not found: {self.path}")
            return
        self._send_file(fp)

    def do_HEAD(self):
        """Health-check endpoint cho HA Entry"""
        fp = self._resolve()
        if fp.is_dir():
            fp = fp / "index.html"
        if fp.exists():
            self.send_response(200)
            self.send_header('X-Served-By', NODE_NAME)
            self.send_header('X-HA-Node', f'{NODE_NAME}-{PORT}')
            self.end_headers()
        else:
            self.send_error(404)

    def log_message(self, fmt, *args):
        status = args[1] if len(args) > 1 else '???'
        sc = 'green' if status.startswith('2') else ('yellow' if status.startswith('3') else 'red')
        path = self.path[:55] + ('…' if len(self.path) > 55 else '')
        print(clr(f"  [{ts()}][MAIN:{PORT}] {self.command} {path}", 'dim') +
              " → " + clr(status, sc))

# ─── Main ─────────────────────────────────────────────────────────────────────
def main():
    cert, key = ensure_ssl_cert()

    print(clr("""
╔══════════════════════════════════════════════════════╗
║   🏪  CloudMart — ALB CHÍNH (Main Load Balancer)   ║
╚══════════════════════════════════════════════════════╝""", 'bold', 'green'))

    print(f"""
  {clr('🌐 URL:', 'cyan')}    {clr(f'https://localhost:{PORT}/', 'bold', 'cyan')}
  {clr('📦 Nguồn:', 'blue')}  {DEMO_DIR}
  {clr('📡 Node:', 'blue')}   {NODE_NAME} | Port {PORT}

  {clr('Routes:', 'yellow')}
    /              → Frontend (trang chủ)
    /products      → Danh sách sản phẩm (114 SP)
    /checkout      → Thanh toán
    /assets/*      → Tài nguyên tĩnh

  {clr('⚡ Nhấn Ctrl+C để mô phỏng node sập → HA tự failover!', 'bold', 'green')}
  {clr('─' * 54, 'dim')}
""")

    class ThreadedHTTPSServer(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True
        request_queue_size = 128

    server = ThreadedHTTPSServer(('0.0.0.0', PORT), ALBHandler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print(clr(f"\n  ⚠️  ALB Chính (Port {PORT}) ĐÃ SẬP! HA sẽ failover sang backup…\n",
                  'red', 'bold'))
        server.server_close()

if __name__ == '__main__':
    main()
