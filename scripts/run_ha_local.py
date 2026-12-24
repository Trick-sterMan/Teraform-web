#!/usr/bin/env python3
"""
CloudMart — Load Balancer (7443) + Node-2 (9443) + Node-3 (9444)

Giải pháp chống quá tải: 1 link duy nhất (7443) nhưng chia đều traffic
sang 3 backend nodes bằng thuật toán Round-Robin.

  Node-1 (Main):     port 8443  → Tab 1: python3 scripts/run_local_demo.py
  Node-2 (Backup-1): port 9443  → script này (tự khởi động)
  Node-3 (Backup-2): port 9444  → script này (tự khởi động)
  Load Balancer:     port 7443  → script này (điểm vào duy nhất)

Luồng traffic khi 100 người truy cập:
  Request  1 → Node-1 (8443)
  Request  2 → Node-2 (9443)
  Request  3 → Node-3 (9444)
  Request  4 → Node-1 (8443)
  ... (lặp lại)

Khi 1 node sập → LB tự loại khỏi pool, 2 node còn lại chia đều
Khi node phục hồi → LB tự thêm lại vào pool

Tab 2: python3 scripts/run_ha_local.py
"""

import ssl
import http.server
import urllib.request
import threading
import time
import json
import sys
import uuid
import subprocess
import mimetypes
from http.cookies import SimpleCookie
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent))
from admin_portal import (
    init_console_utf8,
    ensure_ssl_files,
    load_admin_config,
    save_admin_config,
    handle_admin_get,
    handle_admin_post,
)
from cloudmart_sync import (
    inject_head_sync,
    inject_before_body_end,
    build_overload_widget,
    build_backup_badge,
    route_api_request,
    record_overload_alert,
)

init_console_utf8()


def _push_admin_alert_async(alert_type, title, message, main_cnt=0, main_max=10, supp_cnt=0, rps=0.0):
    threading.Thread(
        target=record_overload_alert,
        args=(alert_type, title, message, main_cnt, main_max, supp_cnt, rps),
        daemon=True,
    ).start()

# ─── Cấu hình ─────────────────────────────────────────────────────────────────
LB_PORT      = 7443   # Load Balancer — điểm vào duy nhất
NODE2_PORT   = 9443   # Web Support 1 (script này)
NODE3_PORT   = 9444   # Web Support 2 (script này)
MAIN_PORT    = 8443   # Web Chính (run_local_demo.py)

MAIN_MAX_USERS         = 10    # Tối đa 10 người trên Web Chính; người thứ 11+ sang Web Support
USER_SESSION_TTL       = 45.0  # Giây giữ phiên người dùng (đủ thời gian quan sát trên trình duyệt & monitor)
CHECK_INTERVAL         = 2.0   # Giây giữa các health check
FAIL_THRESHOLD         = 2     # Số lần fail liên tiếp → loại khỏi pool
RECOVER_THRESHOLD      = 2     # Số lần ok liên tiếp → thêm lại vào pool
OVERLOAD_RPS_THRESHOLD = 5.0   # Ngưỡng req/s phụ trợ

BASE_DIR  = Path(__file__).parent.parent
DEMO_DIR  = BASE_DIR / "demo_pages"
SSL_DIR   = BASE_DIR / "scripts" / "ssl"
CERT_FILE = SSL_DIR / "server.crt"
KEY_FILE  = SSL_DIR / "server.key"

# ─── Danh sách backend nodes ──────────────────────────────────────────────────
ALL_NODES = [
    {'name': 'Node-1 (Main)',      'host': 'localhost', 'port': MAIN_PORT,  'scheme': 'https', 'icon': '🟢', 'role': 'main',    'enabled': True, 'builtin': True},
    {'name': 'Node-2 (Support-1)', 'host': 'localhost', 'port': NODE2_PORT, 'scheme': 'https', 'icon': '🔵', 'role': 'support', 'enabled': True, 'builtin': True},
    {'name': 'Node-3 (Support-2)', 'host': 'localhost', 'port': NODE3_PORT, 'scheme': 'https', 'icon': '🟣', 'role': 'support', 'enabled': True, 'builtin': True},
]

# ─── Node Pool (Dynamic Max Users Config + Overflow to Support/Local Backup) ──
class NodePool:
    """
    Quản lý pool các backend nodes và cấu hình động từ Admin HA Portal:
    - Web Chính (Node-1): tối đa main_max_users (mặc định 10) người dùng hoạt động.
    - Người vượt ngưỡng (hoặc khi bật Force Backup / Node-1 sập): chuyển sang Local Backup.
    """
    def __init__(self, nodes):
        cfg = load_admin_config()
        self.main_max_users = cfg['main_max_users']
        self.overload_rps_threshold = cfg['overload_rps_threshold']
        self.user_session_ttl = cfg['user_session_ttl']
        self.force_backup = cfg['force_backup']

        self._all = [dict(n) for n in nodes]
        for ex in cfg.get('extra_nodes', []):
            if isinstance(ex, dict) and ex.get('name') and ex.get('port'):
                if not any(n['name'] == ex['name'] for n in self._all):
                    self._all.append({
                        'name': str(ex['name']),
                        'host': str(ex.get('host', 'localhost')),
                        'port': int(ex['port']),
                        'scheme': str(ex.get('scheme', 'https')),
                        'icon': '🟠',
                        'role': 'support',
                        'enabled': bool(ex.get('enabled', True)),
                        'builtin': False,
                    })

        self._active = [n for n in self._all if n.get('enabled', True)]
        self._support_idx = 0
        self._lock = threading.Lock()
        self._fail_count = {n['name']: 0 for n in self._all}
        self._recover_count = {n['name']: 0 for n in self._all}
        self._stats = {
            n['name']: {
                'host': n.get('host', 'localhost'),
                'port': n['port'],
                'scheme': n.get('scheme', 'https'),
                'icon': n['icon'],
                'role': n['role'],
                'enabled': n.get('enabled', True),
                'builtin': n.get('builtin', True),
                'healthy': True,
                'req_total': 0,
                'req_ok': 0,
                'req_fail': 0,
                'last_latency_ms': None,
            }
            for n in self._all
        }
        self._events = []
        self._start_time = time.time()
        self._req_history = []
        self._main_sessions = {}     # uid -> last_seen
        self._support_sessions = {}  # uid -> {'node': name, 'last_seen': ts}
        self._was_overloaded = False

    def _persist_config_locked(self):
        extra_nodes = [
            {
                'name': n['name'],
                'host': n.get('host', 'localhost'),
                'port': n['port'],
                'scheme': n.get('scheme', 'https'),
                'enabled': n.get('enabled', True),
            }
            for n in self._all if not n.get('builtin', True)
        ]
        save_admin_config({
            'main_max_users': self.main_max_users,
            'overload_rps_threshold': self.overload_rps_threshold,
            'user_session_ttl': self.user_session_ttl,
            'force_backup': self.force_backup,
            'extra_nodes': extra_nodes,
        })

    def get_all_nodes(self):
        with self._lock:
            return [dict(n) for n in self._all]

    def _prune_sessions_locked(self, now):
        cutoff = now - self.user_session_ttl
        self._main_sessions = {k: v for k, v in self._main_sessions.items() if v > cutoff}
        self._support_sessions = {k: v for k, v in self._support_sessions.items() if v['last_seen'] > cutoff}

    def _calc_rps_locked(self):
        cutoff = time.time() - 3.0
        self._req_history = [t for t in self._req_history if t > cutoff]
        return round(len(self._req_history) / 3.0, 1)

    def get_overload_state_locked(self):
        now = time.time()
        self._prune_sessions_locked(now)
        rps = self._calc_rps_locked()
        main_cnt = len(self._main_sessions)
        supp_cnt = len(self._support_sessions)
        main_healthy = self._stats['Node-1 (Main)']['healthy']

        is_overloaded = (
            self.force_backup
            or (main_cnt >= self.main_max_users)
            or (supp_cnt > 0)
            or (not main_healthy)
            or (rps >= self.overload_rps_threshold)
        )
        reason = []
        if self.force_backup:
            reason.append("Admin đang bật chế độ Ép chuyển Backup")
        elif not main_healthy:
            reason.append("Web chính đang bảo trì/sự cố")
        elif main_cnt >= self.main_max_users:
            reason.append(f"Web chính đã đạt giới hạn ({main_cnt}/{self.main_max_users} người)")
        if supp_cnt > 0:
            reason.append(f"Đã đẩy {supp_cnt} người dư sang Web Support")
        if rps >= self.overload_rps_threshold and main_cnt < self.main_max_users:
            reason.append(f"Lưu lượng cao ({rps} req/s)")
        return is_overloaded, rps, " • ".join(reason), main_cnt, supp_cnt

    def _get_node_by_name_locked(self, name):
        for n in self._active:
            if n['name'] == name and n.get('enabled', True):
                return n
        return None

    def _next_support_node_locked(self):
        supports = [n for n in self._active if n['role'] == 'support' and n.get('enabled', True)]
        if not supports:
            return None
        node = supports[self._support_idx % len(supports)]
        self._support_idx += 1
        return node

    def assign_node(self, uid, is_asset=False, is_probe=False):
        """
        Chọn node cho user `uid`.
        Trả về: (node_dict | None, is_overflow, is_overloaded, rps, reason, main_cnt, supp_cnt)
        """
        with self._lock:
            now = time.time()
            self._prune_sessions_locked(now)
            if not is_probe:
                self._req_history.append(now)

            if not self._active:
                return None, True, True, 0.0, "Tất cả server đều đang quá tải hoặc bảo trì", 0, 0

            main_node = self._get_node_by_name_locked('Node-1 (Main)')
            node = None
            is_overflow = False

            if self.force_backup:
                node = self._next_support_node_locked() or main_node
                if node and node['role'] == 'support':
                    is_overflow = True
                    if not is_asset and not is_probe:
                        self._main_sessions.pop(uid, None)
                        self._support_sessions[uid] = {'node': node['name'], 'last_seen': now}
            elif uid in self._main_sessions and main_node:
                self._main_sessions[uid] = now
                node = main_node
            elif uid in self._support_sessions:
                supp_info = self._support_sessions[uid]
                supp_info['last_seen'] = now
                node = self._get_node_by_name_locked(supp_info['node']) or self._next_support_node_locked()
                is_overflow = True
            else:
                if main_node and len(self._main_sessions) < self.main_max_users:
                    if not is_asset and not is_probe:
                        self._main_sessions[uid] = now
                    node = main_node
                else:
                    node = self._next_support_node_locked() or main_node
                    if node and node['role'] == 'support':
                        is_overflow = True
                        if not is_asset and not is_probe:
                            self._support_sessions[uid] = {'node': node['name'], 'last_seen': now}

            if not node:
                return None, True, True, 0.0, "Không có server khả dụng", len(self._main_sessions), len(self._support_sessions)

            if not is_probe:
                self._stats[node['name']]['req_total'] += 1
            is_overloaded, rps, reason, main_cnt, supp_cnt = self.get_overload_state_locked()

            if (main_cnt >= self.main_max_users and supp_cnt > 0) or rps >= self.overload_rps_threshold or self.force_backup:
                if not self._was_overloaded:
                    self._was_overloaded = True
                    msg = f"🔥 QUÁ TẢI WEB CHÍNH ({main_cnt}/{self.main_max_users} người) → Đang đẩy {supp_cnt} người dư sang Web Support!"
                    self._events.append({'time': _ts(), 'type': 'OVERLOAD', 'msg': msg})
                    _push_admin_alert_async(
                        'OVERLOAD',
                        f'Quá tải Web Chính ({main_cnt}/{self.main_max_users} người)',
                        msg,
                        main_cnt, self.main_max_users, supp_cnt, rps,
                    )
                    print(_clr(f"\n  [{_ts()}] {msg}\n", 'red', 'bold'))
            elif self._was_overloaded and main_cnt < self.main_max_users and supp_cnt == 0 and rps < self.overload_rps_threshold * 0.6:
                self._was_overloaded = False
                msg = f"✨ Web chính đã giảm tải ({main_cnt}/{self.main_max_users} người)"
                self._events.append({'time': _ts(), 'type': 'RECOVER', 'msg': msg})
                _push_admin_alert_async(
                    'RECOVER',
                    f'Web Chính ổn định lại ({main_cnt}/{self.main_max_users} người)',
                    msg,
                    main_cnt, self.main_max_users, supp_cnt, rps,
                )
                print(_clr(f"\n  [{_ts()}] {msg}\n", 'green'))

            return node, is_overflow, is_overloaded, rps, reason, main_cnt, supp_cnt

    def next_node(self):
        """Fallback helper cho retry."""
        with self._lock:
            supp = self._next_support_node_locked()
            return supp or (self._active[0] if self._active else None)

    def report_ok(self, name, latency_ms):
        with self._lock:
            self._stats[name]['req_ok'] += 1
            self._stats[name]['last_latency_ms'] = latency_ms

    def report_fail(self, name):
        with self._lock:
            self._stats[name]['req_fail'] += 1

    def health_update(self, name, is_healthy):
        """Cập nhật trạng thái health, xử lý failover/recovery."""
        with self._lock:
            if name not in self._stats:
                return
            st = self._stats[name]
            target_node = next((n for n in self._all if n['name'] == name), None)
            if not target_node or not target_node.get('enabled', True):
                return
            if is_healthy:
                self._fail_count[name] = 0
                self._recover_count[name] += 1
                if (not st['healthy'] and
                        self._recover_count[name] >= RECOVER_THRESHOLD):
                    st['healthy'] = True
                    if not any(a['name'] == name for a in self._active):
                        self._active.append(target_node)
                    self._events.append({
                        'time': _ts(), 'type': 'RECOVER',
                        'msg': f"✅ {name} phục hồi → đã thêm lại vào pool"
                    })
                    _push_admin_alert_async(
                        'RECOVER',
                        f'{name} đã phục hồi',
                        f'✅ {name} đã hoạt động trở lại trong pool cân bằng tải.',
                    )
                    print(_clr(
                        f"\n  [{_ts()}] ✅ RECOVER: {name} → thêm lại pool "
                        f"({len(self._active)}/{len(self._all)} nodes)\n",
                        'green', 'bold'))
            else:
                self._recover_count[name] = 0
                self._fail_count[name] += 1
                if (st['healthy'] and
                        self._fail_count[name] >= FAIL_THRESHOLD):
                    st['healthy'] = False
                    self._active = [n for n in self._active if n['name'] != name]
                    self._support_idx = 0
                    self._events.append({
                        'time': _ts(), 'type': 'DOWN',
                        'msg': f"🔴 {name} đã sập → loại khỏi pool"
                    })
                    _push_admin_alert_async(
                        'DOWN',
                        f'{name} ngừng phản hồi',
                        f'🔴 {name} vừa sập hoặc ngắt kết nối → LB đã loại khỏi pool và chuyển tải sang node còn lại.',
                    )
                    print(_clr(
                        f"\n  [{_ts()}] 🔴 DOWN: {name} → loại khỏi pool "
                        f"({len(self._active)}/{len(self._all)} nodes còn hoạt động)\n",
                        'red', 'bold'))

    def update_config(self, main_max_users=None, overload_rps_threshold=None, user_session_ttl=None, force_backup=None):
        """Cập nhật ngưỡng quá tải & chế độ backup từ Admin HA Portal."""
        with self._lock:
            if main_max_users is not None:
                val = int(main_max_users)
                if val < 1 or val > 10000:
                    return False, "Số người tối đa phải từ 1 đến 10000"
                self.main_max_users = val
            if overload_rps_threshold is not None:
                rps_val = float(overload_rps_threshold)
                if rps_val < 0.5 or rps_val > 1000:
                    return False, "Ngưỡng RPS phải từ 0.5 đến 1000"
                self.overload_rps_threshold = rps_val
            if user_session_ttl is not None:
                ttl_val = float(user_session_ttl)
                if ttl_val < 5 or ttl_val > 3600:
                    return False, "Thời gian giữ phiên (TTL) phải từ 5 đến 3600 giây"
                self.user_session_ttl = ttl_val
            if force_backup is not None:
                self.force_backup = bool(force_backup)

            self._events.append({
                'time': _ts(),
                'type': 'ADMIN',
                'msg': f"⚙️ Admin cập nhật: Max={self.main_max_users} | RPS={self.overload_rps_threshold} | ForceBackup={self.force_backup}"
            })
            self._persist_config_locked()
            return True, "OK"

    def add_custom_node(self, name, host, port, scheme="https"):
        """Thêm 1 Local/LAN Backup node khác từ Admin HA Portal."""
        name = str(name).strip()
        host = str(host).strip() or "localhost"
        scheme = str(scheme).strip().lower()
        try:
            port = int(port)
        except Exception:
            return False, "Port không hợp lệ"
        if not name:
            return False, "Vui lòng nhập tên Node Backup"
        if scheme not in ("http", "https"):
            return False, "Giao thức chỉ hỗ trợ http hoặc https"
        if port < 1 or port > 65535:
            return False, "Port phải từ 1 đến 65535"

        with self._lock:
            if any(n['name'].lower() == name.lower() for n in self._all):
                return False, f"Đã tồn tại node tên '{name}'"
            node = {
                'name': name,
                'host': host,
                'port': port,
                'scheme': scheme,
                'icon': '🟠',
                'role': 'support',
                'enabled': True,
                'builtin': False,
            }
            self._all.append(node)
            self._active.append(node)
            self._fail_count[name] = 0
            self._recover_count[name] = 0
            self._stats[name] = {
                'host': host,
                'port': port,
                'scheme': scheme,
                'icon': '🟠',
                'role': 'support',
                'enabled': True,
                'builtin': False,
                'healthy': True,
                'req_total': 0,
                'req_ok': 0,
                'req_fail': 0,
                'last_latency_ms': None,
            }
            self._events.append({
                'time': _ts(),
                'type': 'ADMIN',
                'msg': f"➕ Admin thêm Local Backup: {name} ({scheme}://{host}:{port})"
            })
            self._persist_config_locked()
            return True, "OK"

    def toggle_node(self, name):
        """Bật/tắt một Support Backup node."""
        with self._lock:
            target = next((n for n in self._all if n['name'] == name), None)
            if not target:
                return False, "Không tìm thấy node"
            if target['role'] == 'main':
                return False, "Không thể tắt node chính tại đây (dùng Force Backup)"
            new_state = not target.get('enabled', True)
            target['enabled'] = new_state
            self._stats[name]['enabled'] = new_state
            if new_state:
                if self._stats[name]['healthy'] and not any(a['name'] == name for a in self._active):
                    self._active.append(target)
            else:
                self._active = [a for a in self._active if a['name'] != name]
            self._persist_config_locked()
            return True, "OK"

    def remove_custom_node(self, name):
        """Xóa node backup tùy chỉnh do Admin thêm."""
        with self._lock:
            target = next((n for n in self._all if n['name'] == name), None)
            if not target or target.get('builtin', True):
                return False, "Không thể xóa node mặc định"
            self._all = [n for n in self._all if n['name'] != name]
            self._active = [n for n in self._active if n['name'] != name]
            self._stats.pop(name, None)
            self._fail_count.pop(name, None)
            self._recover_count.pop(name, None)
            self._persist_config_locked()
            return True, "OK"

    def reset_sessions(self):
        """Xóa toàn bộ phiên hiện tại để reset bộ đếm về 0."""
        with self._lock:
            self._main_sessions.clear()
            self._support_sessions.clear()
            self._req_history.clear()
            self._was_overloaded = False
            self._events.append({'time': _ts(), 'type': 'ADMIN', 'msg': "🧹 Admin đã reset toàn bộ phiên về 0"})

    def get_stats(self):
        """Trả về JSON stats cho endpoint /lb-stats."""
        with self._lock:
            uptime = int(time.time() - self._start_time)
            is_overloaded, rps, overload_reason, main_cnt, supp_cnt = self.get_overload_state_locked()

            total_reqs = sum(s['req_total'] for s in self._stats.values())
            return {
                'active_nodes':       [n['name'] for n in self._active],
                'inactive_nodes':     [n['name'] for n in self._all
                                       if n['name'] not in [a['name'] for a in self._active]],
                'algorithm':          f'Max-{self.main_max_users}-Main + Overflow-Support',
                'main_max_users':     self.main_max_users,
                'main_users':         main_cnt,
                'support_users':      supp_cnt,
                'total_users':        main_cnt + supp_cnt,
                'total_requests':     total_reqs,
                'req_per_sec':        rps,
                'overload_threshold': self.overload_rps_threshold,
                'user_session_ttl':   self.user_session_ttl,
                'force_backup':       self.force_backup,
                'is_overloaded':      is_overloaded,
                'overload_reason':    overload_reason,
                'uptime_sec':         uptime,
                'nodes':              dict(self._stats),
                'events':             self._events[-20:],
            }

    def get_admin_snapshot(self):
        """Trả về dữ liệu chi tiết cho trang Admin HA Dashboard."""
        with self._lock:
            now = time.time()
            is_overloaded, rps, overload_reason, main_cnt, supp_cnt = self.get_overload_state_locked()
            sessions = []
            for uid, ts_seen in self._main_sessions.items():
                sessions.append({
                    'uid': uid,
                    'node': 'Node-1 (Main)',
                    'ttl_left': max(0, round(self.user_session_ttl - (now - ts_seen))),
                })
            for uid, info in self._support_sessions.items():
                sessions.append({
                    'uid': uid,
                    'node': info['node'],
                    'ttl_left': max(0, round(self.user_session_ttl - (now - info['last_seen']))),
                })
            node_list = []
            for n in self._all:
                st = self._stats[n['name']]
                node_list.append({
                    'name': n['name'],
                    'host': n.get('host', 'localhost'),
                    'port': n['port'],
                    'scheme': n.get('scheme', 'https'),
                    'icon': n['icon'],
                    'role': n['role'],
                    'enabled': n.get('enabled', True),
                    'builtin': n.get('builtin', True),
                    'healthy': st['healthy'],
                    'req_total': st['req_total'],
                    'last_latency_ms': st['last_latency_ms'],
                })
            return {
                'main_max_users': self.main_max_users,
                'overload_rps_threshold': self.overload_rps_threshold,
                'user_session_ttl': self.user_session_ttl,
                'force_backup': self.force_backup,
                'main_users': main_cnt,
                'support_users': supp_cnt,
                'total_users': main_cnt + supp_cnt,
                'req_per_sec': rps,
                'is_overloaded': is_overloaded,
                'overload_reason': overload_reason,
                'node_list': node_list,
                'sessions': sessions[:100],
            }

# ─── Khởi tạo pool ────────────────────────────────────────────────────────────
pool = NodePool(ALL_NODES)

# ─── Colors & helpers ─────────────────────────────────────────────────────────
C = {
    'green':   '\033[92m', 'yellow': '\033[93m', 'red':     '\033[91m',
    'blue':    '\033[94m', 'cyan':   '\033[96m', 'magenta': '\033[95m',
    'bold':    '\033[1m',  'dim':    '\033[2m',  'reset':   '\033[0m',
}
def _clr(t, *cs): return ''.join(C[c] for c in cs if c in C) + str(t) + C['reset']
def _ts(): return datetime.now().strftime('%H:%M:%S')

# ─── SSL ──────────────────────────────────────────────────────────────────────
def ensure_ssl():
    ensure_ssl_files(CERT_FILE, KEY_FILE, BASE_DIR)

def server_ssl_ctx():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(CERT_FILE), str(KEY_FILE))
    return ctx

def client_ssl_ctx():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx

_CLIENT_CTX = None
def get_client_ctx():
    global _CLIENT_CTX
    if _CLIENT_CTX is None:
        _CLIENT_CTX = client_ssl_ctx()
    return _CLIENT_CTX

# ─── Shared file resolver ─────────────────────────────────────────────────────
def resolve_path(raw_path):
    path = raw_path.split('?')[0].split('#')[0]
    clean = path.lstrip('/')
    if path == '/' or clean in ('', 'frontend', 'frontend/'):
        return DEMO_DIR / "frontend" / "index.html"
    if clean.startswith('frontend/'):
        return DEMO_DIR / "frontend" / clean[len('frontend/'):]
    if clean in ('products', 'products/'):
        return DEMO_DIR / "products" / "index.html"
    if clean.startswith('products/'):
        return DEMO_DIR / "products" / clean[len('products/'):]
    if clean in ('checkout', 'checkout/'):
        return DEMO_DIR / "checkout" / "index.html"
    if clean.startswith('checkout/'):
        return DEMO_DIR / "checkout" / clean[len('checkout/'):]
    if clean in ('admin', 'admin/'):
        return DEMO_DIR / "admin" / "index.html"
    if clean.startswith('admin/'):
        return DEMO_DIR / "admin" / clean[len('admin/'):]
    if clean.startswith('assets/'):
        asset = clean[len('assets/'):]
        for base in [DEMO_DIR / "assets",
                     DEMO_DIR / "products" / "assets",
                     DEMO_DIR / "frontend" / "assets"]:
            f = base / asset
            if f.exists():
                return f
        return DEMO_DIR / "assets" / asset
    return DEMO_DIR / clean

# ─── Backend Node Handler (Node-2 & Node-3) ───────────────────────────────────
def make_node_handler(node_name, node_port):
    """Factory: tạo handler class cho từng backend node."""
    class NodeHandler(http.server.BaseHTTPRequestHandler):
        _name = node_name
        _port = node_port

        def do_GET(self):
            if route_api_request(self, self.path, 'GET'):
                return
            fp = resolve_path(self.path)
            if fp.is_dir():
                fp = fp / "index.html"
            if not fp.exists():
                self.send_error(404)
                return
            try:
                data = fp.read_bytes()
            except Exception as e:
                self.send_error(500, str(e))
                return
            ct, _ = mimetypes.guess_type(str(fp))
            if (ct or '').startswith('text/html') and self.headers.get('X-Via-LB') != '1':
                try:
                    html = data.decode('utf-8')
                    if '</body>' in html.lower():
                        html = inject_head_sync(html)
                        peer_port = NODE3_PORT if self._port == NODE2_PORT else NODE2_PORT
                        peer_label = "Cổng Hỗ Trợ 2" if self._port == NODE2_PORT else "Cổng Hỗ Trợ 1"
                        backup_badge = build_backup_badge(
                            self._name, self._port, LB_PORT, peer_port, peer_label
                        )
                        data = inject_before_body_end(html, backup_badge).encode('utf-8')
                except Exception:
                    pass
            self.send_response(200)
            self.send_header('Content-Type', ct or 'application/octet-stream')
            self.send_header('Content-Length', len(data))
            self.send_header('X-Served-By',  self._name)
            self.send_header('X-Node-Port',  str(self._port))
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if route_api_request(self, self.path, 'POST'):
                return
            self.send_error(404)

        def do_HEAD(self):
            self.send_response(200)
            self.send_header('X-Served-By', self._name)
            self.end_headers()

        def log_message(self, fmt, *args):
            status = args[1] if len(args) > 1 else '???'
            sc = 'green' if status.startswith('2') else 'yellow'
            path = self.path[:45] + ('…' if len(self.path) > 45 else '')
            print(_clr(f"  [{_ts()}][{self._name}:{self._port}] {path}", 'dim') +
                  " → " + _clr(status, sc))

    return NodeHandler

# ─── Load Balancer Handler ────────────────────────────────────────────────────
class LBHandler(http.server.BaseHTTPRequestHandler):

    def do_GET(self):
        if handle_admin_get(self, pool):
            return
        # Endpoint stats & shared APIs (Auth, Orders, State)
        if self.path.split('?')[0].rstrip('/') == '/lb-stats':
            self._send_stats()
            return
        if route_api_request(self, self.path, 'GET'):
            return
        self._proxy()

    def do_POST(self):
        if handle_admin_post(self, pool):
            return
        if route_api_request(self, self.path, 'POST'):
            return
        self.send_error(404)

    def do_HEAD(self):
        self._proxy()

    def _send_stats(self):
        """Trả về JSON stats cho ha_test.py monitor."""
        data = json.dumps(pool.get_stats(), indent=2, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', len(data))
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(data)

    def _inject_overload_widget(self, body_bytes, node, is_overflow, is_overloaded, rps, reason, main_cnt, supp_cnt):
        """Chèn thông báo quá tải & auto-polling /lb-stats vào HTML mà không cần sửa demo_pages/."""
        try:
            html = body_bytes.decode('utf-8')
        except UnicodeDecodeError:
            return body_bytes

        if '</body>' not in html.lower():
            return body_bytes

        widget = build_overload_widget(
            node_name=node['name'],
            node_port=node['port'],
            main_cnt=main_cnt,
            main_max=pool.main_max_users,
            supp_cnt=supp_cnt,
            node2_port=NODE2_PORT,
            node3_port=NODE3_PORT,
            is_overflow=is_overflow,
            is_overloaded=is_overloaded,
            is_direct_main=False,
        )
        html = inject_head_sync(html)
        new_html = inject_before_body_end(html, widget)
        return new_html.encode('utf-8')

    def _send_overload_503(self):
        """Trang thông báo thân thiện khi tất cả server đều quá tải/sập."""
        html = """<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><title>Hệ thống đang quá tải — CloudMart</title>
<style>
  body { font-family: -apple-system, sans-serif; background: #0f172a; color: #f8fafc;
         display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; }
  .card { background: #1e293b; padding: 36px; border-radius: 16px; max-width: 480px;
          text-align: center; border: 1px solid #ef4444; box-shadow: 0 20px 50px rgba(239,68,68,0.25); }
  h1 { color: #f87171; margin-top: 0; }
  p { color: #cbd5e1; line-height: 1.6; }
  .btn { display: inline-block; margin-top: 16px; padding: 10px 24px; background: #3b82f6;
         color: #fff; border-radius: 8px; text-decoration: none; font-weight: 600; }
</style>
<meta http-equiv="refresh" content="5">
</head><body><div class="card">
  <h1>🚨 Hệ Thống Đang Quá Tải</h1>
  <p>Hiện tại lượng người truy cập quá lớn hoặc tất cả máy chủ đang bảo trì.</p>
  <p>Trang sẽ tự động tải lại sau <b>5 giây</b>...</p>
  <a class="btn" href="/">Thử lại ngay</a>
</div></body></html>""".encode('utf-8')
        self.send_response(503)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', len(html))
        self.send_header('Retry-After', '5')
        self.end_headers()
        self.wfile.write(html)

    def _get_uid_and_is_new(self):
        test_u = self.headers.get('X-Test-User')
        if test_u:
            return test_u, False
        raw_cookie = self.headers.get('Cookie', '')
        if raw_cookie:
            c = SimpleCookie()
            try:
                c.load(raw_cookie)
                if 'cm_user' in c and c['cm_user'].value:
                    return 'user:' + c['cm_user'].value, False
                if 'cm_uid' in c and c['cm_uid'].value:
                    return c['cm_uid'].value, False
            except Exception:
                pass
        return f"u-{uuid.uuid4().hex[:10]}", True

    def _proxy(self):
        path_only = self.path.split('?')[0].lower()
        is_asset = (
            path_only.startswith('/assets/')
            or any(path_only.endswith(ext) for ext in ('.css', '.js', '.png', '.jpg', '.jpeg', '.webp', '.svg', '.ico', '.woff2'))
        )
        is_probe = (self.command == 'HEAD') or (self.headers.get('X-Health-Probe') == '1')
        uid, is_new_uid = self._get_uid_and_is_new()
        node, is_overflow, is_overloaded, rps, reason, main_cnt, supp_cnt = pool.assign_node(
            uid, is_asset=is_asset, is_probe=is_probe
        )
        if node is None:
            self._send_overload_503()
            return

        scheme = node.get('scheme', 'https')
        host = node.get('host', 'localhost')
        url = f"{scheme}://{host}:{node['port']}{self.path}"
        open_kwargs = {'timeout': 5}
        if scheme == 'https':
            open_kwargs['context'] = get_client_ctx()
        t0 = time.time()
        try:
            req = urllib.request.Request(url, method=self.command)
            req.add_header('X-Via-LB', '1')
            for h in ('Accept', 'Accept-Language', 'User-Agent'):
                v = self.headers.get(h)
                if v:
                    req.add_header(h, v)

            with urllib.request.urlopen(req, **open_kwargs) as resp:
                body = resp.read() if self.command != 'HEAD' else b''
                latency_ms = int((time.time() - t0) * 1000)
                pool.report_ok(node['name'], latency_ms)

                ctype = resp.headers.get('Content-Type', '')
                if body and 'text/html' in ctype.lower():
                    body = self._inject_overload_widget(body, node, is_overflow, is_overloaded, rps, reason, main_cnt, supp_cnt)

                self.send_response(resp.status)
                skip = {'transfer-encoding', 'connection', 'content-length'}
                for k, v in resp.headers.items():
                    if k.lower() not in skip:
                        self.send_header(k, v)

                if is_new_uid and not is_asset and not is_probe:
                    self.send_header('Set-Cookie', f'cm_uid={uid}; Path=/; Max-Age={int(pool.user_session_ttl)}')

                # LB headers — quan trọng để client biết đang nói chuyện với node nào
                self.send_header('X-LB-Node',          node['name'])
                self.send_header('X-LB-Port',          str(node['port']))
                self.send_header('X-Served-By',        node['name'])
                self.send_header('X-Latency-Ms',       str(latency_ms))
                self.send_header('X-LB-Overload',      'true' if is_overloaded else 'false')
                self.send_header('X-LB-Overflow',      'true' if is_overflow else 'false')
                self.send_header('X-LB-Main-Users',    f'{main_cnt}/{pool.main_max_users}')
                self.send_header('X-LB-Support-Users', str(supp_cnt))
                self.send_header('X-LB-RPS',           str(rps))
                if body:
                    self.send_header('Content-Length', len(body))
                self.end_headers()
                if body:
                    self.wfile.write(body)

        except Exception as e:
            pool.report_fail(node['name'])
            # Thử lại node tiếp theo ngay lập tức (tránh request bị lỗi)
            fallback = pool.next_node()
            if fallback and fallback['name'] != node['name']:
                fb_scheme = fallback.get('scheme', 'https')
                fb_host = fallback.get('host', 'localhost')
                url2 = f"{fb_scheme}://{fb_host}:{fallback['port']}{self.path}"
                fb_kwargs = {'timeout': 5}
                if fb_scheme == 'https':
                    fb_kwargs['context'] = get_client_ctx()
                try:
                    req2 = urllib.request.Request(url2, method=self.command)
                    with urllib.request.urlopen(req2, **fb_kwargs) as resp2:
                        body2 = resp2.read() if self.command != 'HEAD' else b''
                        ctype2 = resp2.headers.get('Content-Type', '')
                        if body2 and 'text/html' in ctype2.lower():
                            body2 = self._inject_overload_widget(body2, fallback, True, True, rps, f"{node['name']} gặp sự cố", main_cnt, supp_cnt)
                        self.send_response(resp2.status)
                        skip = {'transfer-encoding', 'connection', 'content-length'}
                        for k, v in resp2.headers.items():
                            if k.lower() not in skip:
                                self.send_header(k, v)
                        self.send_header('X-LB-Node',     fallback['name'])
                        self.send_header('X-LB-Fallback', node['name'])
                        self.send_header('X-Served-By',   fallback['name'])
                        self.send_header('X-LB-Overload', 'true')
                        if body2:
                            self.send_header('Content-Length', len(body2))
                        self.end_headers()
                        if body2:
                            self.wfile.write(body2)
                        return
                except Exception:
                    pass
            self._send_overload_503()

    def log_message(self, fmt, *args):
        pass   # Logging được xử lý trong _proxy để có màu đẹp hơn

# ─── Health Checker ───────────────────────────────────────────────────────────
def health_checker_loop():
    ctx = client_ssl_ctx()
    while True:
        for node in pool.get_all_nodes():
            if not node.get('enabled', True):
                continue
            scheme = node.get('scheme', 'https')
            host = node.get('host', 'localhost')
            kwargs = {'timeout': 3}
            if scheme == 'https':
                kwargs['context'] = ctx
            try:
                req = urllib.request.Request(
                    f"{scheme}://{host}:{node['port']}/", method='HEAD'
                )
                urllib.request.urlopen(req, **kwargs)
                is_healthy = True
            except Exception:
                is_healthy = False
            pool.health_update(node['name'], is_healthy)
        time.sleep(CHECK_INTERVAL)

# ─── Khởi chạy server ─────────────────────────────────────────────────────────
def run_https_server(port, handler_class, label):
    class ThreadedHTTPSServer(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True
        request_queue_size = 128

    srv = ThreadedHTTPSServer(('0.0.0.0', port), handler_class)
    ctx = server_ssl_ctx()
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    print(_clr(f"  ✅ {label} đang chạy tại https://localhost:{port}/", 'green'))
    srv.serve_forever()

# ─── Live stats printer ───────────────────────────────────────────────────────
def stats_printer_loop():
    """In stats phân phối tải ra terminal mỗi 5 giây."""
    time.sleep(3)  # Chờ servers khởi động
    while True:
        time.sleep(5)
        st = pool.get_stats()
        total = st['total_requests'] or 1
        main_u = st.get('main_users', 0)
        main_max = st.get('main_max_users', MAIN_MAX_USERS)
        supp_u = st.get('support_users', 0)
        print(_clr(f"\n  [{_ts()}] 📊 Trạng thái tải (Web Chính: {main_u}/{main_max} người | Web Support: {supp_u} người):", 'cyan', 'bold'))
        if st.get('is_overloaded'):
            print(_clr(f"  🚨 CẢNH BÁO QUÁ TẢI: {st.get('overload_reason')} → Đã đẩy sang đường link hỗ trợ!", 'red', 'bold'))
        for name, info in st['nodes'].items():
            pct = round(info['req_total'] / total * 100)
            bar = '█' * (pct // 5) + '░' * (20 - pct // 5)
            status = _clr('✅ ONLINE ', 'green') if info['healthy'] else _clr('❌ OFFLINE', 'red')
            lat = f" {info['last_latency_ms']}ms" if info['last_latency_ms'] else ''
            print(f"    {info['icon']} {name:<22} {status} "
                  f"{_clr(bar, 'blue')} {pct:3d}% ({info['req_total']} reqs{lat})")
        print(f"    {'─'*65}")
        print(f"    Total: {total} reqs | "
              f"{st['req_per_sec']} req/s | "
              f"{len(st['active_nodes'])}/{len(st['nodes'])} nodes active\n")

# ─── Main ─────────────────────────────────────────────────────────────────────
def main():
    ensure_ssl()

    print(_clr("""
╔══════════════════════════════════════════════════════════╗
║  ⚖️   CloudMart — Load Balancer + 2 Backend Nodes       ║
║       Chống quá tải: Phân phối tải tự động             ║
╚══════════════════════════════════════════════════════════╝""", 'bold', 'cyan'))

    print(f"""
  {_clr('⚖️  Load Balancer (điểm vào duy nhất):', 'bold')}
     {_clr(f'🌐 https://localhost:{LB_PORT}/', 'cyan', 'bold')}
     Thuật toán: {_clr('Round-Robin', 'yellow')} (chia đều request sang 3 nodes)

  {_clr('Backend Nodes:', 'bold')}
     🟢 Node-1 (Main)     → https://localhost:{MAIN_PORT}/   [Tab 1]
     🔵 Node-2 (Backup-1) → https://localhost:{NODE2_PORT}/   [script này]
     🟣 Node-3 (Backup-2) → https://localhost:{NODE3_PORT}/   [script này]

  {_clr('Khi quá tải / node sập:', 'yellow')}
     • Load Balancer tự loại node chết sau {FAIL_THRESHOLD * CHECK_INTERVAL:.0f}s
     • Traffic tự động chia đều sang các node còn lại
     • Node phục hồi → tự thêm lại vào pool sau {RECOVER_THRESHOLD * CHECK_INTERVAL:.0f}s

  {_clr('Admin HA Control (Chỉnh ngưỡng & Backup Local):', 'bold')}
     {_clr(f'🛡️  https://localhost:{LB_PORT}/ha-admin', 'yellow', 'bold')}  (Tài khoản: admin / admin123)

  {_clr('Stats endpoint:', 'dim')}
     curl -k https://localhost:{LB_PORT}/lb-stats
""")

    # Khởi chạy Node-2 và Node-3
    for port, label in [(NODE2_PORT, "Node-2 (Backup-1)"),
                        (NODE3_PORT, "Node-3 (Backup-2)")]:
        handler = make_node_handler(label.split('(')[0].strip(), port)
        threading.Thread(target=run_https_server,
                         args=(port, handler, label),
                         daemon=True).start()
        time.sleep(0.3)

    # Health checker
    threading.Thread(target=health_checker_loop, daemon=True).start()

    # Stats printer
    threading.Thread(target=stats_printer_loop, daemon=True).start()

    # Load Balancer (chạy ở main thread)
    time.sleep(0.5)
    print(f"\n  {_clr('─' * 58, 'dim')}")
    print(f"  {_clr('💡 Mô phỏng quá tải: Ctrl+C ở Tab 1 để tắt Node-1', 'yellow')}")
    print(f"  {_clr('💡 Monitor: python3 scripts/ha_test.py monitor (Tab 3)', 'dim')}")
    print(f"  {_clr('─' * 58, 'dim')}\n")

    try:
        run_https_server(LB_PORT, LBHandler, "Load Balancer")
    except KeyboardInterrupt:
        print(_clr("\n  ⚠️  Load Balancer đã dừng!\n", 'yellow', 'bold'))

if __name__ == '__main__':
    main()
