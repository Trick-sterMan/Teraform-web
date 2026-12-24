"""
Admin HA Portal & Cross-Platform Helpers for CloudMart Load Balancer (Windows & macOS).

Cung cấp:
1. Hàm khởi tạo SSL đa nền tảng (`ensure_ssl_files`): ưu tiên sao chép từ `certs/`,
   chỉ gọi `openssl` khi chưa có sẵn để chạy mượt trên cả Windows & macOS.
2. Lưu/đọc cấu hình quản trị HA (`scripts/ssl/admin_config.json`): ngưỡng số người
   truy cập tối đa trên Web Chính, ngưỡng RPS quá tải, TTL phiên, ép chuyển backup
   (`force_backup`), và danh sách các cổng/máy local backup bổ sung.
3. Trang đăng nhập & Bảng điều khiển Admin HA tại `/ha-admin` (cổng `7443` và `6443`),
   tài khoản mặc định `admin` (hoặc `admin@cloudmart.vn`) / `admin123`.
"""

import hashlib
import hmac
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from http.cookies import SimpleCookie
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "scripts" / "ssl" / "admin_config.json"

ADMIN_USER = os.environ.get("CLOUDMART_ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("CLOUDMART_ADMIN_PASS", "admin123")
_SESSION_SECRET = os.environ.get("CLOUDMART_SESSION_SECRET") or secrets.token_hex(32)
ADMIN_COOKIE_NAME = "cm_ha_admin"


def init_console_utf8():
    """Bảo đảm terminal Windows và macOS hiển thị đúng tiếng Việt UTF-8 và màu ANSI."""
    if os.name == "nt":
        os.system("")
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def ensure_ssl_files(cert_file, key_file, base_dir=BASE_DIR):
    """Đảm bảo cặp SSL cert/key sẵn sàng trên cả Windows (không cần openssl) và macOS."""
    cert_path = Path(cert_file)
    key_path = Path(key_file)
    cert_path.parent.mkdir(parents=True, exist_ok=True)

    if cert_path.exists() and key_path.exists():
        return str(cert_path), str(key_path)

    repo_cert = Path(base_dir) / "certs" / "cert.pem"
    repo_key = Path(base_dir) / "certs" / "key.pem"
    if repo_cert.exists() and repo_key.exists():
        shutil.copyfile(repo_cert, cert_path)
        shutil.copyfile(repo_key, key_path)
        return str(cert_path), str(key_path)

    r = subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048",
            "-keyout", str(key_path), "-out", str(cert_path),
            "-days", "365", "-nodes",
            "-subj", "/C=VN/ST=HCM/L=HoChiMinh/O=CloudMart/CN=localhost",
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"Không thể tạo chứng chỉ SSL: {r.stderr.strip()}")
    return str(cert_path), str(key_path)


def load_admin_config():
    """Đọc cấu hình Admin HA từ đĩa nếu đã lưu trước đó."""
    defaults = {
        "main_max_users": 10,
        "overload_rps_threshold": 5.0,
        "user_session_ttl": 45.0,
        "force_backup": False,
        "extra_nodes": [],
    }
    if not CONFIG_FILE.exists():
        return defaults
    try:
        raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return defaults
        defaults["main_max_users"] = max(1, int(raw.get("main_max_users", 10)))
        defaults["overload_rps_threshold"] = max(0.5, float(raw.get("overload_rps_threshold", 5.0)))
        defaults["user_session_ttl"] = max(5.0, float(raw.get("user_session_ttl", 45.0)))
        defaults["force_backup"] = bool(raw.get("force_backup", False))
        extra = raw.get("extra_nodes", [])
        if isinstance(extra, list):
            defaults["extra_nodes"] = extra
    except Exception:
        pass
    return defaults


def save_admin_config(config_dict):
    """Lưu cấu hình Admin HA an toàn (atomic write)."""
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(config_dict, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG_FILE)


def _sign_token(username, issued_at):
    payload = f"{username}:{issued_at}"
    sig = hmac.new(_SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}:{sig}"


def _verify_token(token):
    if not token:
        return None
    parts = token.split(":")
    if len(parts) != 3:
        return None
    username, issued_str, sig = parts
    try:
        issued_at = int(issued_str)
    except ValueError:
        return None
    if time.time() - issued_at > 86400:
        return None
    expected = _sign_token(username, issued_at)
    if hmac.compare_digest(token, expected):
        return username
    return None


def get_authenticated_admin(handler):
    """Kiểm tra cookie đăng nhập Admin HA từ request headers."""
    raw_cookie = handler.headers.get("Cookie", "")
    if not raw_cookie:
        return None
    cookie = SimpleCookie()
    try:
        cookie.load(raw_cookie)
    except Exception:
        return None
    morsel = cookie.get(ADMIN_COOKIE_NAME)
    if not morsel:
        return None
    return _verify_token(morsel.value)


def _send_html(handler, code, html_text, extra_headers=None):
    data = html_text.encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    if extra_headers:
        for k, v in extra_headers.items():
            handler.send_header(k, v)
    handler.end_headers()
    handler.wfile.write(data)


def _send_json(handler, code, obj, extra_headers=None):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    if extra_headers:
        for k, v in extra_headers.items():
            handler.send_header(k, v)
    handler.end_headers()
    handler.wfile.write(data)


def _read_json_body(handler):
    length = int(handler.headers.get("Content-Length", "0") or 0)
    raw = handler.rfile.read(length) if length > 0 else b"{}"
    try:
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def build_login_html():
    return """<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Đăng nhập Admin HA | CloudMart Load Balancer</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    body {
      min-height: 100vh; display: flex; align-items: center; justify-content: center;
      background: radial-gradient(circle at top, #1e3a8a 0%, #0b1120 65%); color: #f8fafc; padding: 20px;
    }
    .card {
      width: 100%; max-width: 420px; background: rgba(17, 24, 39, 0.94);
      border: 1px solid rgba(56, 189, 248, 0.35); border-radius: 20px; padding: 30px;
      box-shadow: 0 24px 50px rgba(0, 0, 0, 0.45);
    }
    .badge {
      display: inline-block; background: rgba(56, 189, 248, 0.16); color: #7dd3fc;
      border: 1px solid rgba(56, 189, 248, 0.4); padding: 4px 10px; border-radius: 999px;
      font-size: 11px; font-weight: 700; margin-bottom: 12px;
    }
    h1 { font-size: 1.4rem; margin-bottom: 6px; }
    .sub { color: #94a3b8; font-size: 0.88rem; margin-bottom: 20px; line-height: 1.45; }
    label { display: block; font-size: 0.82rem; color: #cbd5e1; margin: 12px 0 6px; font-weight: 600; }
    input {
      width: 100%; padding: 11px 13px; border-radius: 10px; border: 1px solid #334155;
      background: #0f172a; color: #fff; font-size: 0.95rem; outline: none;
    }
    input:focus { border-color: #38bdf8; box-shadow: 0 0 0 3px rgba(56,189,248,0.18); }
    button {
      width: 100%; margin-top: 20px; padding: 12px; border: none; border-radius: 12px;
      background: linear-gradient(135deg, #2563eb, #0ea5e9); color: #fff;
      font-size: 0.95rem; font-weight: 700; cursor: pointer; transition: 0.15s;
    }
    button:hover { filter: brightness(1.08); transform: translateY(-1px); }
    .err {
      margin-top: 12px; padding: 10px; border-radius: 10px; display: none;
      background: rgba(239,68,68,0.16); border: 1px solid rgba(239,68,68,0.45); color: #fca5a5;
      font-size: 0.85rem; text-align: center;
    }
    .hint {
      margin-top: 16px; padding: 10px 12px; border-radius: 10px; font-size: 0.8rem;
      background: #0f172a; border: 1px solid #1e293b; color: #94a3b8;
    }
    .back { display: block; text-align: center; margin-top: 14px; color: #7dd3fc; font-size: 0.85rem; text-decoration: none; }
    .back:hover { text-decoration: underline; }
  </style>
</head>
<body>
  <div class="card">
    <span class="badge">🔐 CLOUDMART HA ADMIN GATEWAY</span>
    <h1>Quản trị Tải &amp; Backup Local</h1>
    <p class="sub">Đăng nhập tài khoản Admin để theo dõi người truy cập, chỉnh ngưỡng quá tải và chuyển hướng backup sang local khác.</p>
    <form id="loginForm">
      <label for="username">Tài khoản Admin</label>
      <input id="username" name="username" autocomplete="username" value="admin" required>
      <label for="password">Mật khẩu</label>
      <input id="password" name="password" type="password" autocomplete="current-password" placeholder="Nhập mật khẩu..." required>
      <button type="submit">Đăng nhập Quản trị →</button>
      <div class="err" id="errBox"></div>
    </form>
    <div class="hint">💡 Tài khoản: <b>admin</b> (hoặc <b>admin@cloudmart.vn</b>) • Mật khẩu: <b>admin123</b></div>
    <a class="back" href="/">← Quay lại Trang chủ CloudMart</a>
  </div>
  <script>
    document.getElementById('loginForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const errBox = document.getElementById('errBox');
      errBox.style.display = 'none';
      const res = await fetch('/ha-admin/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          username: document.getElementById('username').value.trim(),
          password: document.getElementById('password').value
        })
      });
      const data = await res.json();
      if (res.ok && data.ok) {
        window.location.href = '/ha-admin';
      } else {
        errBox.textContent = data.error || 'Sai tài khoản hoặc mật khẩu!';
        errBox.style.display = 'block';
      }
    });
  </script>
</body>
</html>"""


def build_dashboard_html(admin_username):
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Admin HA Control | CloudMart Load Balancer</title>
  <style>
    :root {{
      --bg: #0b1120; --card: #111827; --border: #1e293b; --text: #f8fafc; --muted: #94a3b8;
      --blue: #38bdf8; --green: #22c55e; --red: #ef4444; --amber: #f59e0b; --purple: #a78bfa;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
    body {{ background: var(--bg); color: var(--text); padding: 22px; line-height: 1.5; }}
    .wrap {{ max-width: 1220px; margin: 0 auto; }}
    .topbar {{
      background: linear-gradient(135deg, #0f172a, #1e3a8a); border: 1px solid #2563eb66;
      border-radius: 18px; padding: 18px 24px; margin-bottom: 18px;
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 14px;
    }}
    .topbar h1 {{ font-size: 1.3rem; }}
    .topbar p {{ color: #cbd5e1; font-size: 0.86rem; }}
    .top-actions {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }}
    .btn {{
      padding: 8px 14px; border-radius: 10px; border: none; font-size: 0.84rem; font-weight: 700;
      cursor: pointer; text-decoration: none; color: #fff; display: inline-flex; align-items: center; gap: 6px; transition: 0.15s;
    }}
    .btn:hover {{ filter: brightness(1.1); transform: translateY(-1px); }}
    .btn-blue {{ background: #2563eb; }}
    .btn-green {{ background: #059669; }}
    .btn-amber {{ background: #d97706; }}
    .btn-red {{ background: #dc2626; }}
    .btn-slate {{ background: #334155; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 14px; margin-bottom: 18px; }}
    .kpi {{
      background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 16px;
    }}
    .kpi-label {{ color: var(--muted); font-size: 0.78rem; font-weight: 600; text-transform: uppercase; }}
    .kpi-val {{ font-size: 1.65rem; font-weight: 800; margin-top: 4px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 18px; margin-bottom: 18px; }}
    .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 20px; }}
    .card h2 {{ font-size: 1.02rem; color: var(--blue); margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center; }}
    label {{ display: block; font-size: 0.8rem; color: var(--muted); margin: 10px 0 4px; font-weight: 600; }}
    input, select {{
      width: 100%; padding: 9px 11px; border-radius: 8px; border: 1px solid #334155;
      background: #0f172a; color: #fff; font-size: 0.88rem;
    }}
    .row2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
    .node-row {{
      background: #0f172a; border: 1px solid #1e293b; border-radius: 10px; padding: 10px 12px;
      margin-top: 8px; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; font-size: 0.84rem;
    }}
    .pill {{ padding: 2px 9px; border-radius: 999px; font-size: 0.73rem; font-weight: 700; }}
    .ok {{ background: rgba(34,197,94,0.2); color: #4ade80; }}
    .off {{ background: rgba(239,68,68,0.2); color: #f87171; }}
    .warn {{ background: rgba(245,158,11,0.2); color: #fbbf24; }}
    .toggle-box {{
      margin-top: 14px; padding: 12px; border-radius: 10px; background: #0f172a; border: 1px solid #334155;
      display: flex; justify-content: space-between; align-items: center; gap: 12px;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.82rem; margin-top: 8px; }}
    th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #1e293b; }}
    th {{ color: var(--muted); font-size: 0.75rem; text-transform: uppercase; }}
    .toast {{
      position: fixed; bottom: 18px; right: 18px; z-index: 999; background: #059669; color: #fff;
      padding: 10px 16px; border-radius: 10px; font-size: 0.85rem; font-weight: 700; display: none;
      box-shadow: 0 12px 24px rgba(0,0,0,0.35);
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="topbar">
      <div>
        <h1>🛡️ Admin HA Control — Quản lý Số người, Ngưỡng Quá tải &amp; Backup Local</h1>
        <p>Tài khoản đang đăng nhập: <b>{admin_username}</b> • Hoạt động đồng bộ trên Windows &amp; macOS</p>
      </div>
      <div class="top-actions">
        <a class="btn btn-blue" id="btnHome" href="/" target="_blank">🛒 Trang Chủ (:7443)</a>
        <a class="btn btn-slate" id="btnInv" href="https://localhost:6443/" target="_blank">📦 Kho &amp; Đơn hàng (:6443)</a>
        <button class="btn btn-amber" onclick="resetSessions()">🧹 Reset Phiên (0)</button>
        <button class="btn btn-slate" onclick="logout()">Đăng xuất</button>
      </div>
    </div>

    <div class="kpi-grid">
      <div class="kpi">
        <div class="kpi-label">Người trên Web Chính</div>
        <div class="kpi-val" id="kpiMain" style="color:#4ade80;">0 / 10</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Người đang ở Local Backup</div>
        <div class="kpi-val" id="kpiSupp" style="color:#38bdf8;">0</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Tổng người dùng đang vào</div>
        <div class="kpi-val" id="kpiTotal">0</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Lưu lượng (req/s) &amp; Chế độ</div>
        <div class="kpi-val" id="kpiRps" style="font-size:1.25rem; color:#fbbf24;">0.0 req/s</div>
      </div>
    </div>

    <div class="grid">
      <div class="card">
        <h2>⚙️ Cấu hình Ngưỡng Quá tải &amp; Backup</h2>
        <div class="row2">
          <div>
            <label>Số người tối đa Web Chính (ngưỡng quá tải)</label>
            <input type="number" id="cfgMaxUsers" min="1" max="10000" value="10">
          </div>
          <div>
            <label>Ngưỡng tốc độ quá tải (req/s)</label>
            <input type="number" id="cfgRps" min="0.5" step="0.5" max="1000" value="5">
          </div>
        </div>
        <label>Thời gian giữ phiên người dùng (giây TTL)</label>
        <input type="number" id="cfgTtl" min="5" max="3600" value="45">

        <div class="toggle-box">
          <div>
            <div style="font-weight:700; font-size:0.88rem;">🚨 Ép chuyển sang Local Backup ngay (Force Backup)</div>
            <div style="font-size:0.78rem; color:var(--muted);">Bật khi muốn bảo trì Web Chính và đẩy toàn bộ khách mới sang cổng/máy backup khác.</div>
          </div>
          <input type="checkbox" id="cfgForceBackup" style="width:22px; height:22px; cursor:pointer;">
        </div>

        <div style="margin-top:14px; display:flex; gap:10px; flex-wrap:wrap;">
          <button class="btn btn-green" onclick="saveConfig()">💾 Lưu Cấu Hình &amp; Áp Dụng Ngay</button>
        </div>
      </div>

      <div class="card">
        <h2>🖥️ Thêm Local Backup Khác (Cổng Local / Máy LAN)</h2>
        <p style="font-size:0.8rem; color:var(--muted); margin-bottom:6px;">
          Ngoài 2 cổng backup sẵn có (<code>9443</code>, <code>9444</code>), Admin có thể thêm cổng local khác (vd: <code>8081</code>) hoặc IP máy Windows/Mac khác cùng Wi-Fi (vd: <code>10.151.171.200:8443</code>).
        </p>
        <div class="row2">
          <div>
            <label>Tên Node Backup</label>
            <input id="nodeName" placeholder="VD: Backup-Mac-Hoa">
          </div>
          <div>
            <label>Giao thức</label>
            <select id="nodeScheme">
              <option value="https">HTTPS</option>
              <option value="http">HTTP</option>
            </select>
          </div>
        </div>
        <div class="row2">
          <div>
            <label>Địa chỉ IP / Host</label>
            <input id="nodeHost" value="localhost" placeholder="localhost hoặc 192.168.x.x">
          </div>
          <div>
            <label>Cổng (Port)</label>
            <input id="nodePort" type="number" value="9445" min="1" max="65535">
          </div>
        </div>
        <div style="margin-top:14px;">
          <button class="btn btn-blue" onclick="addNode()">➕ Thêm Local Backup Node</button>
        </div>
      </div>
    </div>

    <div class="grid">
      <div class="card">
        <h2>🌐 Danh sách Máy chủ &amp; Cổng Local Backup</h2>
        <div id="nodesList">Đang tải...</div>
      </div>

      <div class="card">
        <h2>👥 Phiên Người dùng Đang Truy cập</h2>
        <div style="max-height:260px; overflow-y:auto;">
          <table>
            <thead>
              <tr><th>Session ID</th><th>Đang ở</th><th>Còn lại</th></tr>
            </thead>
            <tbody id="sessionsBody"></tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <div class="toast" id="toast"></div>

  <script>
    const h = window.location.hostname || 'localhost';
    document.getElementById('btnHome').href = `https://${{h}}:7443/`;
    document.getElementById('btnInv').href = `https://${{h}}:6443/`;

    let editingConfig = false;
    ['cfgMaxUsers', 'cfgRps', 'cfgTtl', 'cfgForceBackup'].forEach(id => {{
      const el = document.getElementById(id);
      el.addEventListener('focus', () => editingConfig = true);
      el.addEventListener('change', () => editingConfig = true);
    }});

    function showToast(msg, isErr = false) {{
      const t = document.getElementById('toast');
      t.textContent = msg;
      t.style.background = isErr ? '#dc2626' : '#059669';
      t.style.display = 'block';
      setTimeout(() => {{ t.style.display = 'none'; }}, 2600);
    }}

    async function loadState() {{
      try {{
        const res = await fetch('/api/ha-admin/state', {{ cache: 'no-store' }});
        if (res.status === 401) {{
          window.location.href = '/ha-admin';
          return;
        }}
        const st = await res.json();
        const kpiMain = document.getElementById('kpiMain');
        kpiMain.textContent = `${{st.main_users}} / ${{st.main_max_users}}`;
        kpiMain.style.color = (st.main_users >= st.main_max_users || st.force_backup) ? '#f87171' : '#4ade80';
        document.getElementById('kpiSupp').textContent = st.support_users;
        document.getElementById('kpiTotal').textContent = st.total_users;
        document.getElementById('kpiRps').textContent = `${{st.req_per_sec}} req/s • ${{st.force_backup ? 'ÉP BACKUP' : (st.is_overloaded ? 'QUÁ TẢI' : 'BÌNH THƯỜNG')}}`;

        if (!editingConfig) {{
          document.getElementById('cfgMaxUsers').value = st.main_max_users;
          document.getElementById('cfgRps').value = st.overload_rps_threshold;
          document.getElementById('cfgTtl').value = st.user_session_ttl;
          document.getElementById('cfgForceBackup').checked = !!st.force_backup;
        }}

        const nodesBox = document.getElementById('nodesList');
        nodesBox.innerHTML = st.node_list.map(n => `
          <div class="node-row">
            <div>
              <div><b>${{n.icon}} ${{n.name}}</b> <span style="color:#94a3b8;">(${{n.scheme}}://${{n.host}}:${{n.port}})</span></div>
              <div style="font-size:0.75rem; color:#94a3b8;">Vai trò: ${{n.role === 'main' ? 'Web Chính' : 'Local Backup'}} • Requests: <b>${{n.req_total}}</b> ${{n.last_latency_ms ? '• ' + n.last_latency_ms + 'ms' : ''}}</div>
            </div>
            <div style="display:flex; align-items:center; gap:6px;">
              <span class="pill ${{!n.enabled ? 'warn' : (n.healthy ? 'ok' : 'off')}}">${{!n.enabled ? 'ĐÃ TẮT' : (n.healthy ? '● ONLINE' : '● OFFLINE')}}</span>
              ${{n.role !== 'main' ? `<button class="btn btn-slate" style="padding:4px 9px; font-size:0.75rem;" onclick="toggleNode('${{n.name}}')">${{n.enabled ? 'Tắt' : 'Bật'}}</button>` : ''}}
              ${{!n.builtin ? `<button class="btn btn-red" style="padding:4px 9px; font-size:0.75rem;" onclick="removeNode('${{n.name}}')">Xóa</button>` : ''}}
            </div>
          </div>
        `).join('');

        const tbody = document.getElementById('sessionsBody');
        if (!st.sessions.length) {{
          tbody.innerHTML = '<tr><td colspan="3" style="color:#94a3b8; text-align:center;">Chưa có phiên người dùng nào đang mở.</td></tr>';
        }} else {{
          tbody.innerHTML = st.sessions.map(s => `
            <tr>
              <td><code>${{s.uid}}</code></td>
              <td><span class="pill ${{s.node.includes('Main') ? 'ok' : 'warn'}}">${{s.node}}</span></td>
              <td>${{s.ttl_left}}s</td>
            </tr>
          `).join('');
        }}
      }} catch (e) {{}}
    }}

    async function saveConfig() {{
      const payload = {{
        main_max_users: parseInt(document.getElementById('cfgMaxUsers').value, 10),
        overload_rps_threshold: parseFloat(document.getElementById('cfgRps').value),
        user_session_ttl: parseFloat(document.getElementById('cfgTtl').value),
        force_backup: document.getElementById('cfgForceBackup').checked
      }};
      const res = await fetch('/api/ha-admin/config', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify(payload)
      }});
      const data = await res.json();
      if (res.ok && data.ok) {{
        editingConfig = false;
        showToast('✅ Đã lưu cấu hình ngưỡng & chế độ backup!');
        loadState();
      }} else {{
        showToast(data.error || 'Lỗi lưu cấu hình!', true);
      }}
    }}

    async function addNode() {{
      const payload = {{
        action: 'add',
        name: document.getElementById('nodeName').value.trim(),
        host: document.getElementById('nodeHost').value.trim(),
        port: parseInt(document.getElementById('nodePort').value, 10),
        scheme: document.getElementById('nodeScheme').value
      }};
      const res = await fetch('/api/ha-admin/nodes', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify(payload)
      }});
      const data = await res.json();
      if (res.ok && data.ok) {{
        document.getElementById('nodeName').value = '';
        showToast('✅ Đã thêm Local Backup Node mới!');
        loadState();
      }} else {{
        showToast(data.error || 'Không thể thêm node!', true);
      }}
    }}

    async function toggleNode(name) {{
      await fetch('/api/ha-admin/nodes', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{ action: 'toggle', name }})
      }});
      loadState();
    }}

    async function removeNode(name) {{
      await fetch('/api/ha-admin/nodes', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{ action: 'remove', name }})
      }});
      showToast('🗑️ Đã xóa node backup.');
      loadState();
    }}

    async function resetSessions() {{
      await fetch('/api/ha-admin/reset-sessions', {{ method: 'POST' }});
      showToast('🧹 Đã xóa toàn bộ phiên về 0!');
      loadState();
    }}

    async function logout() {{
      await fetch('/ha-admin/logout', {{ method: 'POST' }});
      window.location.href = '/ha-admin';
    }}

    loadState();
    setInterval(loadState, 1500);
  </script>
</body>
</html>"""


def handle_admin_get(handler, pool):
    """Xử lý các route GET của Admin HA (`/ha-admin`, `/api/ha-admin/state`)."""
    path_only = handler.path.split("?")[0].rstrip("/") or "/"
    admin_user = get_authenticated_admin(handler)

    if path_only in ("/ha-admin", "/ha-admin/login"):
        if admin_user:
            _send_html(handler, 200, build_dashboard_html(admin_user))
        else:
            _send_html(handler, 200, build_login_html())
        return True

    if path_only == "/api/ha-admin/state":
        if not admin_user:
            _send_json(handler, 401, {"error": "Chưa đăng nhập Admin HA"})
            return True
        _send_json(handler, 200, pool.get_admin_snapshot())
        return True

    return False


def handle_admin_post(handler, pool):
    """Xử lý các route POST của Admin HA."""
    path_only = handler.path.split("?")[0].rstrip("/") or "/"

    if path_only == "/ha-admin/login":
        body = _read_json_body(handler)
        user = str(body.get("username", ""))
        pwd = str(body.get("password", ""))
        valid_user = hmac.compare_digest(user, ADMIN_USER) or hmac.compare_digest(user, "admin@cloudmart.vn")
        if valid_user and hmac.compare_digest(pwd, ADMIN_PASS):
            token = _sign_token(user, int(time.time()))
            _send_json(
                handler,
                200,
                {"ok": True, "user": user},
                extra_headers={"Set-Cookie": f"{ADMIN_COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400"},
            )
        else:
            _send_json(handler, 401, {"ok": False, "error": "Sai tài khoản hoặc mật khẩu Admin!"})
        return True

    if path_only == "/ha-admin/logout":
        _send_json(
            handler,
            200,
            {"ok": True},
            extra_headers={"Set-Cookie": f"{ADMIN_COOKIE_NAME}=; Path=/; HttpOnly; Max-Age=0"},
        )
        return True

    admin_user = get_authenticated_admin(handler)
    if not admin_user:
        if path_only.startswith("/api/ha-admin/"):
            _send_json(handler, 401, {"ok": False, "error": "Phiên Admin đã hết hạn, vui lòng đăng nhập lại."})
            return True
        return False

    if path_only == "/api/ha-admin/config":
        body = _read_json_body(handler)
        try:
            ok, msg = pool.update_config(
                main_max_users=body.get("main_max_users"),
                overload_rps_threshold=body.get("overload_rps_threshold"),
                user_session_ttl=body.get("user_session_ttl"),
                force_backup=body.get("force_backup"),
            )
            _send_json(handler, 200 if ok else 400, {"ok": ok, "error": None if ok else msg})
        except Exception as e:
            _send_json(handler, 400, {"ok": False, "error": str(e)})
        return True

    if path_only == "/api/ha-admin/nodes":
        body = _read_json_body(handler)
        action = body.get("action", "")
        if action == "add":
            ok, msg = pool.add_custom_node(
                name=body.get("name", ""),
                host=body.get("host", "localhost"),
                port=body.get("port", 0),
                scheme=body.get("scheme", "https"),
            )
            _send_json(handler, 200 if ok else 400, {"ok": ok, "error": None if ok else msg})
            return True
        if action == "toggle":
            ok, msg = pool.toggle_node(body.get("name", ""))
            _send_json(handler, 200 if ok else 400, {"ok": ok, "error": None if ok else msg})
            return True
        if action == "remove":
            ok, msg = pool.remove_custom_node(body.get("name", ""))
            _send_json(handler, 200 if ok else 400, {"ok": ok, "error": None if ok else msg})
            return True
        _send_json(handler, 400, {"ok": False, "error": "Hành động không hợp lệ"})
        return True

    if path_only == "/api/ha-admin/reset-sessions":
        pool.reset_sessions()
        _send_json(handler, 200, {"ok": True})
        return True

    return False
