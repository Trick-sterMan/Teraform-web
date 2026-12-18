"""
Shared cross-origin state sync, Authentication, Real Order persistence,
and modern overload portal UI helpers for CloudMart local servers.

Provides across Main (8443), Load Balancer (7443), and Support links (9443, 9444):
1. Real-time server-side shared Cart / Wishlist / Auth state (/api/shared-state)
2. User Registration / Login / Session verification (/api/auth/register, /login, /logout, /me)
3. Real Order creation & lookup (/api/orders)
4. Modern glassmorphic overload portal switch buttons + Auth & Order History UI
"""

import hashlib
import json
import os
import secrets
import threading
import time
import urllib.parse
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
STATE_FILE = BASE_DIR / "scripts" / "ssl" / "shared_cart_state.json"
STORE_FILE = BASE_DIR / "scripts" / "ssl" / "shared_store.json"
_STATE_LOCK = threading.Lock()
_STORE_LOCK = threading.Lock()


def _hash_password(password, salt=None):
    salt = salt or secrets.token_hex(8)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 50000)
    return f"{salt}${dk.hex()}"


def _verify_password(password, stored_hash):
    try:
        salt, hex_hash = stored_hash.split("$", 1)
        return secrets.compare_digest(_hash_password(password, salt), stored_hash)
    except Exception:
        return False


def _default_store():
    demo_uid = "u_demo001"
    return {
        "users": [
            {
                "id": demo_uid,
                "name": "Nguyễn Minh Khôi",
                "phone": "0901234567",
                "email": "demo@cloudmart.vn",
                "address": "227 Nguyễn Văn Cừ, Q.5, TP.HCM",
                "passwordHash": _hash_password("123456", "demo2026"),
                "createdAt": "2026-11-01 09:00:00",
            }
        ],
        "sessions": {},
        "orders": [
            {
                "code": "CMD8899",
                "userId": demo_uid,
                "name": "Nguyễn Minh Khôi",
                "phone": "0901234567",
                "address": "227 Nguyễn Văn Cừ, Q.5, TP.HCM",
                "method": "Chuyển khoản VietQR 24/7 (Đã xác nhận)",
                "items": [
                    {
                        "name": "iPhone 17 Pro Max",
                        "color": "Titan Bạc Ánh Xanh",
                        "storage": "256GB",
                        "price": 38990000,
                        "qty": 1,
                    }
                ],
                "subTotal": "38.990.000 ₫",
                "discount": "- 1.500.000 ₫",
                "finalTotal": "37.490.000 ₫",
                "status": "Đang giao hàng hỏa tốc (2H)",
                "date": "02/12/2026, 09:15:00",
                "servedBy": "Node-1 (Main)",
            }
        ],
    }


def _read_store_locked():
    if not STORE_FILE.exists():
        data = _default_store()
        STORE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STORE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data
    try:
        data = json.loads(STORE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("users", [])
            data.setdefault("sessions", {})
            data.setdefault("orders", [])
            return data
    except Exception:
        pass
    return _default_store()


def _write_store_locked(data):
    STORE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STORE_FILE)


def _public_user(u):
    if not u:
        return None
    return {
        "id": u.get("id"),
        "name": u.get("name"),
        "phone": u.get("phone"),
        "email": u.get("email"),
        "address": u.get("address", ""),
        "createdAt": u.get("createdAt", ""),
    }


def _send_json(handler, status, payload, extra_cookies=None):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Access-Control-Allow-Origin", "*")
    if extra_cookies:
        for c in extra_cookies:
            handler.send_header("Set-Cookie", c)
    handler.end_headers()
    handler.wfile.write(data)


def _read_json_body(handler):
    length = int(handler.headers.get("Content-Length", "0") or 0)
    raw = handler.rfile.read(length) if length > 0 else b"{}"
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return {}


def _extract_token(handler):
    auth = handler.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:].strip()
    raw_cookie = handler.headers.get("Cookie", "")
    for part in raw_cookie.split(";"):
        k, _, v = part.strip().partition("=")
        if k == "cm_auth" and v:
            return v
    return ""


def read_shared_state():
    """Read shared cart/wishlist/auth state safely from disk."""
    with _STATE_LOCK:
        if not STATE_FILE.exists():
            return {"cart": None, "cleared": None, "wishlist": None, "auth": None, "updatedAt": 0}
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {"cart": None, "cleared": None, "wishlist": None, "auth": None, "updatedAt": 0}


def write_shared_state(payload):
    """Persist shared cart/wishlist/auth state atomically if newer than current."""
    if not isinstance(payload, dict):
        return read_shared_state()
    with _STATE_LOCK:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        current = {"cart": None, "cleared": None, "wishlist": None, "auth": None, "updatedAt": 0}
        if STATE_FILE.exists():
            try:
                loaded = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    current = loaded
            except Exception:
                pass

        new_ts = int(payload.get("updatedAt") or int(time.time() * 1000))
        cur_ts = int(current.get("updatedAt") or 0)
        if new_ts >= cur_ts:
            merged = {
                "cart": payload.get("cart", current.get("cart")),
                "cleared": payload.get("cleared", current.get("cleared")),
                "wishlist": payload.get("wishlist", current.get("wishlist")),
                "auth": payload.get("auth", current.get("auth")),
                "updatedAt": new_ts,
            }
            tmp_file = STATE_FILE.with_suffix(".tmp")
            tmp_file.write_text(json.dumps(merged, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp_file, STATE_FILE)
            return merged
        return current


def handle_state_request(handler, method):
    """Handle GET/POST /api/shared-state HTTP endpoints."""
    if method == "GET":
        _send_json(handler, 200, read_shared_state())
        return
    if method == "POST":
        payload = _read_json_body(handler)
        _send_json(handler, 200, write_shared_state(payload))


def handle_auth_request(handler, path, method):
    """Handle /api/auth/register, /api/auth/login, /api/auth/logout, /api/auth/me."""
    if path == "/api/auth/register" and method == "POST":
        body = _read_json_body(handler)
        name = str(body.get("name") or "").strip()
        phone = str(body.get("phone") or "").strip()
        email = str(body.get("email") or "").strip().lower()
        address = str(body.get("address") or "").strip()
        password = str(body.get("password") or "")

        if not name or not phone or not email or len(password) < 4:
            _send_json(handler, 400, {"ok": False, "error": "Vui lòng nhập đầy đủ Họ tên, SĐT, Email và Mật khẩu (tối thiểu 4 ký tự)."})
            return

        with _STORE_LOCK:
            store = _read_store_locked()
            for u in store["users"]:
                if u.get("email", "").lower() == email or u.get("phone") == phone:
                    _send_json(handler, 409, {"ok": False, "error": "Email hoặc Số điện thoại này đã được đăng ký."})
                    return

            uid = f"u_{secrets.token_hex(4)}"
            user_obj = {
                "id": uid,
                "name": name,
                "phone": phone,
                "email": email,
                "address": address,
                "passwordHash": _hash_password(password),
                "createdAt": time.strftime("%d/%m/%Y %H:%M:%S"),
            }
            store["users"].append(user_obj)
            token = secrets.token_hex(16)
            store["sessions"][token] = uid
            _write_store_locked(store)

        cookies = [
            f"cm_auth={token}; Path=/; Max-Age=86400",
            f"cm_user={uid}; Path=/; Max-Age=86400",
        ]
        _send_json(handler, 200, {"ok": True, "token": token, "user": _public_user(user_obj)}, cookies)
        return

    if path == "/api/auth/login" and method == "POST":
        body = _read_json_body(handler)
        ident = str(body.get("identifier") or body.get("email") or body.get("phone") or "").strip().lower()
        password = str(body.get("password") or "")

        if not ident or not password:
            _send_json(handler, 400, {"ok": False, "error": "Vui lòng nhập Email/SĐT và Mật khẩu."})
            return

        with _STORE_LOCK:
            store = _read_store_locked()
            matched = None
            for u in store["users"]:
                if u.get("email", "").lower() == ident or u.get("phone", "").lower() == ident:
                    matched = u
                    break
            if not matched or not _verify_password(password, matched.get("passwordHash", "")):
                _send_json(handler, 401, {"ok": False, "error": "Sai Email/SĐT hoặc Mật khẩu."})
                return

            token = secrets.token_hex(16)
            store["sessions"][token] = matched["id"]
            _write_store_locked(store)

        cookies = [
            f"cm_auth={token}; Path=/; Max-Age=86400",
            f"cm_user={matched['id']}; Path=/; Max-Age=86400",
        ]
        _send_json(handler, 200, {"ok": True, "token": token, "user": _public_user(matched)}, cookies)
        return

    if path == "/api/auth/logout" and method == "POST":
        tok = _extract_token(handler)
        if tok:
            with _STORE_LOCK:
                store = _read_store_locked()
                store["sessions"].pop(tok, None)
                _write_store_locked(store)
        cookies = [
            "cm_auth=; Path=/; Max-Age=0",
            "cm_user=; Path=/; Max-Age=0",
        ]
        _send_json(handler, 200, {"ok": True}, cookies)
        return

    if path == "/api/auth/me" and method == "GET":
        tok = _extract_token(handler)
        with _STORE_LOCK:
            store = _read_store_locked()
            uid = store["sessions"].get(tok) if tok else None
            user_obj = next((u for u in store["users"] if u["id"] == uid), None) if uid else None
        _send_json(handler, 200, {"ok": bool(user_obj), "user": _public_user(user_obj)})
        return

    _send_json(handler, 405, {"ok": False, "error": "Method not allowed"})


def handle_orders_request(handler, raw_path, method):
    """Handle GET /api/orders and POST /api/orders."""
    parsed = urllib.parse.urlparse(raw_path)
    qs = urllib.parse.parse_qs(parsed.query)

    if method == "GET":
        code_q = (qs.get("code", [""])[0] or "").strip().lstrip("#").upper()
        phone_q = (qs.get("phone", [""])[0] or "").strip()
        user_q = (qs.get("userId", [""])[0] or "").strip()

        with _STORE_LOCK:
            store = _read_store_locked()
            orders = list(reversed(store.get("orders", [])))

        if code_q:
            # Support looking up either by order code (#CMD8899) or phone number in code input
            matches = [
                o for o in orders
                if str(o.get("code", "")).upper() == code_q or str(o.get("phone", "")) == code_q
            ]
        elif phone_q:
            matches = [o for o in orders if str(o.get("phone", "")) == phone_q]
        elif user_q:
            matches = [o for o in orders if str(o.get("userId", "")) == user_q]
        else:
            matches = orders[:20]

        _send_json(handler, 200, {"ok": True, "orders": matches})
        return

    if method == "POST":
        body = _read_json_body(handler)
        code = str(body.get("code") or f"CMD{secrets.randbelow(9000) + 1000}").lstrip("#").upper()
        tok = _extract_token(handler)
        with _STORE_LOCK:
            store = _read_store_locked()
            uid = store["sessions"].get(tok) if tok else body.get("userId")
            order_record = {
                "code": code,
                "userId": uid or "",
                "name": str(body.get("name") or "").strip(),
                "phone": str(body.get("phone") or "").strip(),
                "address": str(body.get("address") or "").strip(),
                "method": str(body.get("method") or "VietQR").strip(),
                "items": body.get("items") or [],
                "subTotal": str(body.get("subTotal") or ""),
                "discount": str(body.get("discount") or ""),
                "finalTotal": str(body.get("finalTotal") or ""),
                "status": "Đã tiếp nhận • Đang giao hàng hỏa tốc (2H)",
                "date": str(body.get("date") or time.strftime("%d/%m/%Y, %H:%M:%S")),
                "servedBy": str(body.get("servedBy") or "CloudMart Store"),
            }
            # Replace if same code exists, else append
            store["orders"] = [o for o in store["orders"] if o.get("code") != code]
            store["orders"].append(order_record)
            _write_store_locked(store)
        _send_json(handler, 200, {"ok": True, "order": order_record})
        return

    _send_json(handler, 405, {"ok": False, "error": "Method not allowed"})


def route_api_request(handler, raw_path, method):
    """Dispatch /api/* endpoints uniformly across LB, Main, and Support servers."""
    path_only = raw_path.split("?")[0].rstrip("/")
    if path_only == "/api/shared-state":
        handle_state_request(handler, method)
        return True
    if path_only.startswith("/api/auth/"):
        handle_auth_request(handler, path_only, method)
        return True
    if path_only == "/api/orders":
        handle_orders_request(handler, raw_path, method)
        return True
    return False


def get_head_sync_script():
    """Return a synchronous <head> script for hash import + automatic localStorage <-> /api/shared-state sync."""
    return """
<!-- CloudMart Cross-Port Cart, Wishlist & Auth Real-Time Sync -->
<script>
(function() {
  var origSetItem = Storage.prototype.setItem;
  var origRemoveItem = Storage.prototype.removeItem;
  var SYNC_KEYS = {
    cloudmart_cart: 1,
    cloudmart_cart_user_cleared: 1,
    cloudmart_wishlist: 1,
    cloudmart_auth: 1
  };
  var isApplyingRemote = false;
  var userInteracted = false;

  document.addEventListener('pointerdown', function() { userInteracted = true; }, true);
  document.addEventListener('keydown', function() { userInteracted = true; }, true);
  document.addEventListener('click', function() { userInteracted = true; }, true);

  window.__cmEncodeState = function(obj) {
    var bytes = new TextEncoder().encode(JSON.stringify(obj));
    var bin = '';
    for (var i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return encodeURIComponent(btoa(bin));
  };
  window.__cmDecodeState = function(str) {
    var bin = atob(decodeURIComponent(str));
    var bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return JSON.parse(new TextDecoder().decode(bytes));
  };

  function readLocalPayload() {
    var payload = {};
    try {
      var rawCart = localStorage.getItem('cloudmart_cart');
      if (rawCart !== null) payload.cart = JSON.parse(rawCart);
      payload.cleared = localStorage.getItem('cloudmart_cart_user_cleared');
      var rawWl = localStorage.getItem('cloudmart_wishlist');
      if (rawWl !== null) payload.wishlist = JSON.parse(rawWl);
      var rawAuth = localStorage.getItem('cloudmart_auth');
      if (rawAuth !== null) payload.auth = JSON.parse(rawAuth);
      payload.updatedAt = parseInt(localStorage.getItem('cm_state_ts') || '0', 10) || Date.now();
    } catch (e) {}
    return payload;
  }

  function applyPayloadToLocal(payload, ts) {
    if (!payload || typeof payload !== 'object') return false;
    isApplyingRemote = true;
    var changed = false;
    try {
      if (Array.isArray(payload.cart)) {
        var nextCartStr = JSON.stringify(payload.cart);
        if (localStorage.getItem('cloudmart_cart') !== nextCartStr) {
          origSetItem.call(localStorage, 'cloudmart_cart', nextCartStr);
          changed = true;
        }
        if (payload.cart.length === 0) {
          origSetItem.call(localStorage, 'cloudmart_cart_user_cleared', 'true');
        } else {
          origRemoveItem.call(localStorage, 'cloudmart_cart_user_cleared');
        }
      } else if (payload.cleared === 'true') {
        if (localStorage.getItem('cloudmart_cart') !== '[]') {
          origSetItem.call(localStorage, 'cloudmart_cart', '[]');
          changed = true;
        }
        origSetItem.call(localStorage, 'cloudmart_cart_user_cleared', 'true');
      }
      if (Array.isArray(payload.wishlist)) {
        var nextWlStr = JSON.stringify(payload.wishlist);
        if (localStorage.getItem('cloudmart_wishlist') !== nextWlStr) {
          origSetItem.call(localStorage, 'cloudmart_wishlist', nextWlStr);
          changed = true;
        }
      }
      if (payload.auth !== undefined) {
        if (payload.auth === null) {
          if (localStorage.getItem('cloudmart_auth') !== null) {
            origRemoveItem.call(localStorage, 'cloudmart_auth');
            changed = true;
          }
        } else {
          var nextAuthStr = JSON.stringify(payload.auth);
          if (localStorage.getItem('cloudmart_auth') !== nextAuthStr) {
            origSetItem.call(localStorage, 'cloudmart_auth', nextAuthStr);
            changed = true;
          }
        }
      }
      if (ts) {
        origSetItem.call(localStorage, 'cm_state_ts', String(ts));
      }
    } catch (e) {}
    isApplyingRemote = false;
    return changed;
  }

  function refreshPageCartUI() {
    try {
      if (typeof updateCartBadge === 'function') updateCartBadge();
      if (typeof updateWishlistBadges === 'function') updateWishlistBadges();
      if (typeof window.__cmRefreshAuthUI === 'function') window.__cmRefreshAuthUI();
      if (typeof renderCartDrawer === 'function') {
        var drawer = document.getElementById('cartDrawer');
        if (drawer && drawer.classList.contains('active')) renderCartDrawer();
      }
      if (typeof renderCart === 'function') renderCart();
      var raw = localStorage.getItem('cloudmart_cart');
      if (raw !== null) {
        var arr = JSON.parse(raw) || [];
        var qty = arr.reduce(function(acc, it) { return acc + (it.qty || 1); }, 0);
        document.querySelectorAll('.cart-badge').forEach(function(b) { b.innerText = qty; });
      }
    } catch (e) {}
  }

  function pushLocalToServer() {
    try {
      var ts = Date.now();
      origSetItem.call(localStorage, 'cm_state_ts', String(ts));
      var payload = readLocalPayload();
      payload.updatedAt = ts;
      fetch('/api/shared-state', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        keepalive: true
      }).catch(function() {});
    } catch (e) {}
  }
  window.__cmForcePushState = pushLocalToServer;

  var pushTimer = null;
  function schedulePush() {
    if (pushTimer) clearTimeout(pushTimer);
    pushTimer = setTimeout(pushLocalToServer, 60);
  }

  Storage.prototype.setItem = function(key, val) {
    origSetItem.call(this, key, val);
    if (this === window.localStorage && !isApplyingRemote && SYNC_KEYS[key] && userInteracted) {
      schedulePush();
    }
  };
  Storage.prototype.removeItem = function(key) {
    origRemoveItem.call(this, key);
    if (this === window.localStorage && !isApplyingRemote && SYNC_KEYS[key] && userInteracted) {
      schedulePush();
    }
  };

  window.__cmBuildSyncUrl = function(baseOrigin) {
    var payload = readLocalPayload();
    var path = window.location.pathname + window.location.search;
    var existingHash = (window.location.hash || '').replace(/[#&]?cm_state=[^&]+/, '').replace(/^&/, '');
    var encoded = window.__cmEncodeState(payload);
    var finalHash = existingHash
      ? ('#' + existingHash.replace(/^#/, '') + '&cm_state=' + encoded)
      : ('#cm_state=' + encoded);
    return baseOrigin + path + finalHash;
  };

  // 1. Synchronous hash import before DOMContentLoaded
  try {
    var h = window.location.hash || '';
    var m = h.match(/[#&]?cm_state=([^&]+)/);
    if (m && m[1]) {
      var payload = window.__cmDecodeState(m[1]);
      if (applyPayloadToLocal(payload, payload.updatedAt || Date.now())) {
        sessionStorage.setItem('cm_synced_toast', String((payload.cart || []).length) + '|' + String((payload.wishlist || []).length));
      }
      var cleanHash = h.replace(/(^#|&)cm_state=[^&]+/, '').replace(/^&/, '#');
      if (cleanHash === '#') cleanHash = '';
      history.replaceState(null, '', window.location.pathname + window.location.search + cleanHash);
    }
  } catch (e) {}

  // 2. Real-time pull from /api/shared-state on load, focus, and every 2s
  async function pullSharedState() {
    try {
      var res = await fetch('/api/shared-state', { cache: 'no-store' });
      if (!res.ok) return;
      var remote = await res.json();
      if (!remote || !remote.updatedAt) return;
      var localTs = parseInt(localStorage.getItem('cm_state_ts') || '0', 10) || 0;
      if (remote.updatedAt > localTs) {
        if (applyPayloadToLocal(remote, remote.updatedAt)) {
          refreshPageCartUI();
        }
      }
    } catch (e) {}
  }

  document.addEventListener('DOMContentLoaded', function() {
    pullSharedState();
  });
  window.addEventListener('focus', pullSharedState);
  document.addEventListener('visibilitychange', function() {
    if (!document.hidden) pullSharedState();
  });
  setInterval(pullSharedState, 2000);
})();
</script>
"""


def get_auth_modal_widget():
    """Return global Account (Đăng nhập / Đăng ký / Lịch sử đơn hàng) UI injected across all pages."""
    return """
<!-- CloudMart Account & Order History System -->
<style>
  #cm-auth-nav-btn {
    display: inline-flex; align-items: center; gap: 6px;
    background: #f8fafc; color: #0f172a; border: 1.5px solid #cbd5e1;
    padding: 0.45rem 0.9rem; border-radius: 9999px; font-weight: 700; font-size: 0.85rem;
    cursor: pointer; transition: 0.2s; font-family: inherit; white-space: nowrap;
  }
  #cm-auth-nav-btn:hover { border-color: #10b981; color: #059669; background: #ecfdf5; }
  #cm-auth-nav-btn.logged-in {
    background: linear-gradient(135deg, #ecfdf5, #d1fae5); border-color: #34d399; color: #065f46;
  }
  #cmAuthModal {
    position: fixed; inset: 0; background: rgba(15, 23, 42, 0.65); backdrop-filter: blur(6px);
    z-index: 1000000; display: none; align-items: center; justify-content: center; padding: 1rem;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  #cmAuthModal.active { display: flex; }
  .cm-auth-card {
    background: #ffffff; width: 100%; max-width: 500px; max-height: 90vh; overflow-y: auto;
    border-radius: 20px; padding: 1.75rem; box-shadow: 0 25px 50px rgba(0,0,0,0.3); position: relative;
  }
  .cm-auth-close {
    position: absolute; top: 14px; right: 14px; width: 32px; height: 32px; border-radius: 50%;
    border: 1px solid #e2e8f0; background: #f8fafc; color: #475569; cursor: pointer; font-weight: 700;
  }
  .cm-auth-tabs {
    display: flex; gap: 0.5rem; margin-bottom: 1.25rem; border-bottom: 2px solid #f1f5f9; padding-bottom: 0.65rem;
  }
  .cm-auth-tab {
    flex: 1; padding: 0.55rem; border-radius: 10px; border: none; background: #f1f5f9;
    color: #475569; font-weight: 700; font-size: 0.85rem; cursor: pointer;
  }
  .cm-auth-tab.active { background: #10b981; color: #ffffff; }
  .cm-auth-field { margin-bottom: 0.85rem; }
  .cm-auth-field label { display: block; font-size: 0.8rem; font-weight: 700; color: #334155; margin-bottom: 0.3rem; }
  .cm-auth-field input {
    width: 100%; padding: 0.65rem 0.85rem; border: 1.5px solid #e2e8f0; border-radius: 10px;
    font-size: 0.88rem; outline: none; box-sizing: border-box;
  }
  .cm-auth-field input:focus { border-color: #10b981; }
  .cm-auth-submit {
    width: 100%; background: linear-gradient(135deg, #10b981, #059669); color: #fff;
    border: none; padding: 0.78rem; border-radius: 12px; font-weight: 800; font-size: 0.92rem; cursor: pointer;
  }
  .cm-demo-fill {
    width: 100%; margin-top: 0.6rem; background: #eff6ff; color: #1d4ed8; border: 1px dashed #93c5fd;
    padding: 0.55rem; border-radius: 10px; font-weight: 700; font-size: 0.8rem; cursor: pointer;
  }
  .cm-auth-err {
    background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; padding: 0.55rem 0.75rem;
    border-radius: 8px; font-size: 0.82rem; font-weight: 600; margin-bottom: 0.75rem; display: none;
  }
  .cm-order-item {
    border: 1.5px solid #e2e8f0; border-radius: 12px; padding: 0.85rem; margin-bottom: 0.75rem; background: #f8fafc;
  }
</style>
<div id="cmAuthModal" onclick="if(event.target===this) window.closeCmAuthModal()">
  <div class="cm-auth-card">
    <button type="button" class="cm-auth-close" onclick="window.closeCmAuthModal()">✕</button>
    <h3 style="margin:0 0 0.25rem;font-size:1.25rem;font-weight:800;color:#0f172a;">👤 Tài Khoản CloudMart</h3>
    <p style="margin:0 0 1rem;font-size:0.82rem;color:#64748b;">Đăng nhập để tự động điền thông tin đặt hàng, theo dõi đơn hàng & đồng bộ xuyên suốt khi quá tải sang cổng hỗ trợ.</p>

    <div id="cmAuthGuestView">
      <div class="cm-auth-tabs">
        <button type="button" class="cm-auth-tab active" id="cmTabLoginBtn" onclick="window.switchCmAuthTab('login')">Đăng nhập</button>
        <button type="button" class="cm-auth-tab" id="cmTabRegBtn" onclick="window.switchCmAuthTab('register')">Đăng ký mới</button>
      </div>
      <div class="cm-auth-err" id="cmAuthErr"></div>

      <div id="cmLoginPane">
        <div class="cm-auth-field">
          <label>Email hoặc Số điện thoại</label>
          <input type="text" id="cmLoginIdent" placeholder="demo@cloudmart.vn hoặc 0901234567">
        </div>
        <div class="cm-auth-field">
          <label>Mật khẩu</label>
          <input type="password" id="cmLoginPass" placeholder="Nhập mật khẩu...">
        </div>
        <button type="button" class="cm-auth-submit" onclick="window.submitCmLogin()">🔐 Đăng nhập ngay</button>
        <button type="button" class="cm-demo-fill" onclick="window.fillCmDemoAccount()">⚡ Dùng tài khoản Demo (demo@cloudmart.vn / 123456)</button>
      </div>

      <div id="cmRegPane" style="display:none;">
        <div class="cm-auth-field">
          <label>Họ và tên *</label>
          <input type="text" id="cmRegName" placeholder="Nguyễn Văn A">
        </div>
        <div class="cm-auth-field">
          <label>Số điện thoại *</label>
          <input type="tel" id="cmRegPhone" placeholder="09xxxxxxxx">
        </div>
        <div class="cm-auth-field">
          <label>Email *</label>
          <input type="email" id="cmRegEmail" placeholder="email@example.com">
        </div>
        <div class="cm-auth-field">
          <label>Địa chỉ nhận hàng mặc định</label>
          <input type="text" id="cmRegAddr" placeholder="Số nhà, đường, quận/huyện, tỉnh/TP">
        </div>
        <div class="cm-auth-field">
          <label>Mật khẩu (tối thiểu 4 ký tự) *</label>
          <input type="password" id="cmRegPass" placeholder="••••••">
        </div>
        <button type="button" class="cm-auth-submit" onclick="window.submitCmRegister()">✨ Tạo tài khoản & Đăng nhập</button>
      </div>
    </div>

    <div id="cmAuthUserView" style="display:none;">
      <div style="background:#ecfdf5;border:1px solid #a7f3d0;border-radius:14px;padding:1rem;margin-bottom:1rem;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <div>
            <div style="font-weight:800;color:#065f46;font-size:1rem;" id="cmUserFullName">—</div>
            <div style="font-size:0.8rem;color:#047857;" id="cmUserMeta">—</div>
          </div>
          <button type="button" onclick="window.logoutCmAuth()" style="background:#fff;border:1px solid #fca5a5;color:#dc2626;padding:0.4rem 0.75rem;border-radius:8px;font-weight:700;font-size:0.78rem;cursor:pointer;">Đăng xuất</button>
        </div>
      </div>
      <h4 style="margin:0 0 0.65rem;font-size:0.95rem;font-weight:800;color:#0f172a;">📦 Lịch Sử Đơn Hàng Của Bạn</h4>
      <div id="cmUserOrdersList" style="font-size:0.84rem;color:#475569;">Đang tải đơn hàng...</div>
    </div>
  </div>
</div>
<script>
(function() {
  function mountNavAuthBtn() {
    if (document.getElementById('cm-auth-nav-btn')) return;
    var nav = document.querySelector('header .nav-menu') || document.querySelector('header .nav-container');
    if (!nav) return;
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'cm-auth-nav-btn';
    btn.onclick = window.openCmAuthModal;
    btn.innerHTML = '<span>👤</span><span id="cm-auth-nav-label">Đăng nhập</span>';
    nav.appendChild(btn);
    window.__cmRefreshAuthUI();
  }

  window.getCmAuth = function() {
    try {
      var raw = localStorage.getItem('cloudmart_auth');
      if (raw) return JSON.parse(raw);
    } catch (e) {}
    return null;
  };

  window.__cmRefreshAuthUI = function() {
    var auth = window.getCmAuth();
    var btn = document.getElementById('cm-auth-nav-btn');
    var lbl = document.getElementById('cm-auth-nav-label');
    if (btn && lbl) {
      if (auth && auth.user) {
        btn.classList.add('logged-in');
        lbl.textContent = auth.user.name;
      } else {
        btn.classList.remove('logged-in');
        lbl.textContent = 'Đăng nhập';
      }
    }
    // Auto-fill checkout fields if empty
    if (auth && auth.user) {
      var n = document.getElementById('custName');
      var p = document.getElementById('custPhone');
      var a = document.getElementById('custAddress');
      if (n && !n.value.trim()) n.value = auth.user.name || '';
      if (p && !p.value.trim()) p.value = auth.user.phone || '';
      if (a && !a.value.trim()) a.value = auth.user.address || '';
    }
  };

  window.openCmAuthModal = function() {
    var m = document.getElementById('cmAuthModal');
    if (!m) return;
    m.classList.add('active');
    var auth = window.getCmAuth();
    if (auth && auth.user) {
      document.getElementById('cmAuthGuestView').style.display = 'none';
      document.getElementById('cmAuthUserView').style.display = 'block';
      document.getElementById('cmUserFullName').innerText = auth.user.name;
      document.getElementById('cmUserMeta').innerText = (auth.user.phone || '') + ' • ' + (auth.user.email || '');
      loadUserOrders(auth.user.id);
    } else {
      document.getElementById('cmAuthGuestView').style.display = 'block';
      document.getElementById('cmAuthUserView').style.display = 'none';
    }
  };

  window.closeCmAuthModal = function() {
    var m = document.getElementById('cmAuthModal');
    if (m) m.classList.remove('active');
  };

  window.switchCmAuthTab = function(tab) {
    document.getElementById('cmAuthErr').style.display = 'none';
    if (tab === 'register') {
      document.getElementById('cmTabLoginBtn').classList.remove('active');
      document.getElementById('cmTabRegBtn').classList.add('active');
      document.getElementById('cmLoginPane').style.display = 'none';
      document.getElementById('cmRegPane').style.display = 'block';
    } else {
      document.getElementById('cmTabLoginBtn').classList.add('active');
      document.getElementById('cmTabRegBtn').classList.remove('active');
      document.getElementById('cmLoginPane').style.display = 'block';
      document.getElementById('cmRegPane').style.display = 'none';
    }
  };

  window.fillCmDemoAccount = function() {
    document.getElementById('cmLoginIdent').value = 'demo@cloudmart.vn';
    document.getElementById('cmLoginPass').value = '123456';
  };

  function showAuthErr(msg) {
    var el = document.getElementById('cmAuthErr');
    if (el) { el.innerText = msg; el.style.display = 'block'; }
  }

  window.submitCmLogin = async function() {
    var ident = document.getElementById('cmLoginIdent').value.trim();
    var pass = document.getElementById('cmLoginPass').value;
    try {
      var res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ identifier: ident, password: pass })
      });
      var data = await res.json();
      if (!res.ok || !data.ok) { showAuthErr(data.error || 'Đăng nhập thất bại.'); return; }
      localStorage.setItem('cloudmart_auth', JSON.stringify({ token: data.token, user: data.user }));
      if (window.__cmForcePushState) window.__cmForcePushState();
      window.__cmRefreshAuthUI();
      window.openCmAuthModal();
    } catch (e) { showAuthErr('Không kết nối được máy chủ.'); }
  };

  window.submitCmRegister = async function() {
    var payload = {
      name: document.getElementById('cmRegName').value.trim(),
      phone: document.getElementById('cmRegPhone').value.trim(),
      email: document.getElementById('cmRegEmail').value.trim(),
      address: document.getElementById('cmRegAddr').value.trim(),
      password: document.getElementById('cmRegPass').value
    };
    try {
      var res = await fetch('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      var data = await res.json();
      if (!res.ok || !data.ok) { showAuthErr(data.error || 'Đăng ký thất bại.'); return; }
      localStorage.setItem('cloudmart_auth', JSON.stringify({ token: data.token, user: data.user }));
      if (window.__cmForcePushState) window.__cmForcePushState();
      window.__cmRefreshAuthUI();
      window.openCmAuthModal();
    } catch (e) { showAuthErr('Không kết nối được máy chủ.'); }
  };

  window.logoutCmAuth = async function() {
    try { await fetch('/api/auth/logout', { method: 'POST' }); } catch (e) {}
    localStorage.removeItem('cloudmart_auth');
    if (window.__cmForcePushState) window.__cmForcePushState();
    window.__cmRefreshAuthUI();
    window.closeCmAuthModal();
  };

  async function loadUserOrders(uid) {
    var listEl = document.getElementById('cmUserOrdersList');
    if (!listEl) return;
    try {
      var res = await fetch('/api/orders?userId=' + encodeURIComponent(uid), { cache: 'no-store' });
      var data = await res.json();
      var orders = (data && data.orders) ? data.orders : [];
      if (orders.length === 0) {
        listEl.innerHTML = '<div style="padding:1rem;text-align:center;color:#64748b;background:#f8fafc;border-radius:10px;">Bạn chưa có đơn hàng nào.</div>';
        return;
      }
      var html = '';
      orders.forEach(function(o) {
        var itemNames = (o.items || []).map(function(it) { return it.name + ' x' + (it.qty || 1); }).join(', ');
        html += '<div class="cm-order-item">' +
          '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">' +
            '<strong style="color:#7c3aed;">#' + o.code + '</strong>' +
            '<span style="background:#ecfdf5;color:#059669;padding:2px 8px;border-radius:999px;font-size:0.72rem;font-weight:700;">' + (o.status || 'Đang xử lý') + '</span>' +
          '</div>' +
          '<div style="font-size:0.78rem;color:#334155;margin-bottom:3px;">' + (itemNames || 'Sản phẩm CloudMart') + '</div>' +
          '<div style="display:flex;justify-content:space-between;font-size:0.78rem;color:#64748b;">' +
            '<span>' + (o.date || '') + '</span>' +
            '<strong style="color:#0f172a;">' + (o.finalTotal || '') + '</strong>' +
          '</div>' +
        '</div>';
      });
      listEl.innerHTML = html;
    } catch (e) {
      listEl.innerHTML = '<div style="color:#b91c1c;">Lỗi tải lịch sử đơn hàng.</div>';
    }
  }

  document.addEventListener('DOMContentLoaded', mountNavAuthBtn);
  if (document.readyState !== 'loading') mountNavAuthBtn();
})();
</script>
"""


def get_sync_toast_script():
    """Show a non-intrusive confirmation toast when state was just synced from another port."""
    return """
<script>
(function() {
  try {
    var synced = sessionStorage.getItem('cm_synced_toast');
    if (!synced) return;
    sessionStorage.removeItem('cm_synced_toast');
    var parts = synced.split('|');
    var cartCount = parseInt(parts[0] || '0', 10) || 0;
    var wlCount = parseInt(parts[1] || '0', 10) || 0;
    var toast = document.createElement('div');
    toast.style.cssText = 'position:fixed;bottom:66px;left:16px;z-index:999999;background:linear-gradient(135deg,#065f46,#059669);color:#fff;padding:10px 16px;border-radius:12px;font-family:-apple-system,sans-serif;font-size:12.5px;font-weight:700;box-shadow:0 10px 28px rgba(5,150,105,0.35);border:1px solid rgba(255,255,255,0.25);display:flex;align-items:center;gap:8px;transition:opacity 0.4s ease;';
    toast.innerHTML = '<span>✅</span><span>Đã đồng bộ trọn vẹn <b>' + cartCount + '</b> sản phẩm giỏ hàng & <b>' + wlCount + '</b> yêu thích sang cổng mới!</span>';
    document.body.appendChild(toast);
    setTimeout(function() { toast.style.opacity = '0'; setTimeout(function() { toast.remove(); }, 450); }, 4000);
  } catch (e) {}
})();
</script>
"""


def build_overload_widget(
    node_name,
    node_port,
    main_cnt,
    main_max,
    supp_cnt,
    node2_port=9443,
    node3_port=9444,
    is_overflow=False,
    is_overloaded=False,
    is_direct_main=False,
):
    """Build the modern glassmorphism overload alert bar & dual backup portal switch buttons."""
    show_banner = is_overflow or is_overloaded
    init_display = 'flex' if show_banner else 'none'

    if is_overflow:
        init_title = f"TRANG CHÍNH ĐÃ ĐẦY ({main_cnt}/{main_max} NGƯỜI)"
        init_sub = f"Đã chuyển bạn sang <b>{node_name}</b> (cổng {node_port}). Chuyển nhanh cổng hỗ trợ:"
    elif show_banner:
        init_title = f"TRANG CHÍNH ĐÃ ĐẦY ({main_cnt}/{main_max} NGƯỜI)"
        init_sub = "Chọn cổng dự phòng bên cạnh để trải nghiệm mượt hơn (giữ 100% Giỏ hàng & Đăng nhập):"
    else:
        init_title = "TRANG CHÍNH ĐÃ ĐẦY"
        init_sub = "Chọn cổng dự phòng bên cạnh để trải nghiệm mượt hơn:"

    active1_badge = '<span class="cm-active-tag">✓ Đang ở đây</span>' if node_port == node2_port else '<span class="cm-go-arrow">Vào ngay →</span>'
    active2_badge = '<span class="cm-active-tag">✓ Đang ở đây</span>' if node_port == node3_port else '<span class="cm-go-arrow">Vào ngay →</span>'
    pill_init = f'Server: <b>{node_name}</b> • Web chính: <b>{main_cnt}/{main_max}</b> người | Support: <b>{supp_cnt}</b>'

    return f"""
<!-- CloudMart Modern Overload Portal Switcher -->
<style>
  #cm-lb-banner {{
    position: relative; z-index: 1000;
    display: {init_display}; flex-wrap: wrap; align-items: center; justify-content: center; gap: 12px;
    background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
    color: #f8fafc; padding: 10px 20px;
    border-bottom: 2px solid rgba(249, 115, 22, 0.55);
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.25);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    width: 100%; box-sizing: border-box;
    animation: cmSlideDown 0.3s cubic-bezier(0.16, 1, 0.3, 1);
  }}
  #cm-lb-inner {{
    width: 100%; max-width: 1240px; margin: 0 auto;
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
  }}
  @keyframes cmSlideDown {{
    from {{ opacity: 0; transform: translateY(-100%); }}
    to {{ opacity: 1; transform: translateY(0); }}
  }}
  .cm-alert-left {{ display: flex; align-items: center; gap: 11px; min-width: 230px; }}
  .cm-fire-badge {{
    width: 38px; height: 38px; border-radius: 12px; flex-shrink: 0;
    background: linear-gradient(135deg, #ef4444, #f97316);
    display: flex; align-items: center; justify-content: center; font-size: 19px;
    box-shadow: 0 6px 16px rgba(239, 68, 68, 0.45);
    animation: cmGlow 2s infinite;
  }}
  @keyframes cmGlow {{
    0%, 100% {{ box-shadow: 0 6px 16px rgba(239, 68, 68, 0.45); }}
    50% {{ box-shadow: 0 6px 24px rgba(249, 115, 22, 0.78); }}
  }}
  .cm-alert-title {{
    font-size: 12px; font-weight: 800; letter-spacing: 0.4px; color: #fb923c;
    text-transform: uppercase; margin-bottom: 2px; display: flex; align-items: center; gap: 6px;
  }}
  .cm-live-chip {{
    background: rgba(239, 68, 68, 0.2); border: 1px solid rgba(248, 113, 113, 0.45);
    color: #fca5a5; font-size: 10px; padding: 1px 7px; border-radius: 999px; font-weight: 700;
  }}
  .cm-alert-sub {{ font-size: 12.5px; color: #cbd5e1; line-height: 1.35; }}
  #cm-lb-links {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }}
  .cm-portal-btn {{
    display: flex; flex-direction: column; justify-content: center; gap: 3px;
    text-decoration: none !important; color: #ffffff !important;
    padding: 9px 15px; border-radius: 13px;
    transition: transform 0.18s ease, box-shadow 0.18s ease, filter 0.18s ease;
    position: relative; overflow: hidden; min-width: 185px;
  }}
  .cm-portal-btn:hover {{ transform: translateY(-2px) scale(1.02); filter: brightness(1.08); }}
  .cm-portal-1 {{
    background: linear-gradient(135deg, #0ea5e9 0%, #2563eb 100%);
    box-shadow: 0 6px 18px rgba(37, 99, 235, 0.42); border: 1px solid rgba(125, 211, 252, 0.5);
  }}
  .cm-portal-2 {{
    background: linear-gradient(135deg, #8b5cf6 0%, #4f46e5 100%);
    box-shadow: 0 6px 18px rgba(124, 58, 237, 0.42); border: 1px solid rgba(196, 181, 253, 0.5);
  }}
  .cm-portal-top {{ display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; font-weight: 800; }}
  .cm-portal-name {{ display: inline-flex; align-items: center; gap: 6px; }}
  .cm-portal-dot {{ width: 7px; height: 7px; border-radius: 50%; background: #4ade80; box-shadow: 0 0 8px #4ade80; flex-shrink: 0; }}
  .cm-port-chip {{ background: rgba(255, 255, 255, 0.2); padding: 1px 8px; border-radius: 999px; font-size: 10.5px; font-weight: 800; color: #ffffff; }}
  .cm-portal-bottom {{ display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 11px; color: rgba(255, 255, 255, 0.88); font-weight: 500; }}
  .cm-go-arrow {{ font-weight: 800; color: #ffffff; transition: transform 0.15s ease; }}
  .cm-portal-btn:hover .cm-go-arrow {{ transform: translateX(3px); }}
  .cm-active-tag {{ background: rgba(34, 197, 94, 0.28); border: 1px solid rgba(74, 222, 128, 0.65); color: #dcfce7; padding: 0 7px; border-radius: 999px; font-size: 10px; font-weight: 700; }}
  #cm-lb-banner .cm-close {{
    background: rgba(255, 255, 255, 0.1); border: 1px solid rgba(255, 255, 255, 0.2);
    color: #cbd5e1; width: 28px; height: 28px; border-radius: 10px; cursor: pointer;
    font-weight: 700; font-size: 14px; flex-shrink: 0;
  }}
  #cm-lb-banner .cm-close:hover {{ background: rgba(239, 68, 68, 0.35); color: #fff; }}
  #cm-lb-pill {{
    position: fixed; bottom: 16px; left: 16px; z-index: 999998;
    background: rgba(15, 23, 42, 0.92); backdrop-filter: blur(10px);
    color: #e2e8f0; padding: 7px 14px; border-radius: 999px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 12px; border: 1px solid rgba(255, 255, 255, 0.16);
    box-shadow: 0 8px 20px rgba(0, 0, 0, 0.25); display: flex; align-items: center; gap: 7px;
  }}
  #cm-lb-dot {{ width: 8px; height: 8px; border-radius: 50%; background: {'#ef4444' if show_banner else '#22c55e'}; }}
  @media (max-width: 720px) {{
    #cm-lb-banner {{ padding: 10px 12px; gap: 10px; }}
    .cm-portal-btn {{ flex: 1 1 150px; min-width: 145px; }}
  }}
</style>
<div id="cm-lb-banner">
  <div id="cm-lb-inner">
    <div class="cm-alert-left">
      <div class="cm-fire-badge">🔥</div>
      <div>
        <div class="cm-alert-title">
          <span id="cm-lb-title">{init_title}</span>
          <span class="cm-live-chip">LIVE</span>
        </div>
        <div class="cm-alert-sub" id="cm-lb-text">{init_sub}</div>
      </div>
    </div>
    <div id="cm-lb-links">
      <a class="cm-portal-btn cm-portal-1" id="cm-backup-1" href="https://localhost:{node2_port}/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://localhost:{node2_port}');">
        <div class="cm-portal-top">
          <span class="cm-portal-name"><span class="cm-portal-dot"></span>Cổng Hỗ Trợ 1</span>
          <span class="cm-port-chip">:{node2_port}</span>
        </div>
        <div class="cm-portal-bottom">
          <span>localhost:{node2_port}</span>
          {active1_badge}
        </div>
      </a>
      <a class="cm-portal-btn cm-portal-2" id="cm-backup-2" href="https://localhost:{node3_port}/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://localhost:{node3_port}');">
        <div class="cm-portal-top">
          <span class="cm-portal-name"><span class="cm-portal-dot"></span>Cổng Hỗ Trợ 2</span>
          <span class="cm-port-chip">:{node3_port}</span>
        </div>
        <div class="cm-portal-bottom">
          <span>localhost:{node3_port}</span>
          {active2_badge}
        </div>
      </a>
      <button class="cm-close" onclick="document.getElementById('cm-lb-banner').style.display='none'" title="Ẩn thông báo">✕</button>
    </div>
  </div>
</div>
<div id="cm-lb-pill">
  <span id="cm-lb-dot"></span>
  <span id="cm-lb-pill-text">{pill_init}</span>
</div>
<script>
(function() {{
  let dismissed = false;
  const isOverflow = {'true' if is_overflow else 'false'};
  const isDirectMain = {'true' if is_direct_main else 'false'};
  const bannerEl = document.getElementById('cm-lb-banner');
  if (bannerEl && document.body && document.body.firstElementChild !== bannerEl) {{
    document.body.insertBefore(bannerEl, document.body.firstChild);
  }}
  const suffix = window.location.pathname + window.location.search;
  const b1 = document.getElementById('cm-backup-1');
  const b2 = document.getElementById('cm-backup-2');
  if (b1) b1.href = 'https://localhost:{node2_port}' + suffix;
  if (b2) b2.href = 'https://localhost:{node3_port}' + suffix;
  const closeBtn = document.querySelector('#cm-lb-banner .cm-close');
  if (closeBtn) closeBtn.addEventListener('click', () => {{ dismissed = true; }});
  async function checkLb() {{
    try {{
      const res = await fetch('/lb-stats', {{ cache: 'no-store' }});
      if (!res.ok) return;
      const st = await res.json();
      const banner = document.getElementById('cm-lb-banner');
      const titleEl = document.getElementById('cm-lb-title');
      const text = document.getElementById('cm-lb-text');
      const dot = document.getElementById('cm-lb-dot');
      const pill = document.getElementById('cm-lb-pill-text');
      if (pill && st.main_max_users) {{
        pill.innerHTML = 'Server: <b>{node_name}</b> • Web chính: <b>' + st.main_users + '/' + st.main_max_users + '</b> người | Support: <b>' + st.support_users + '</b>';
      }}
      const overloadedNow = st.is_overloaded || isOverflow || (isDirectMain && st.main_max_users && st.main_users >= st.main_max_users);
      if (overloadedNow) {{
        if (dot) dot.style.background = '#ef4444';
        if (banner && !dismissed) {{
          if (titleEl && st.main_max_users) {{
            titleEl.textContent = 'TRANG CHÍNH ĐÃ ĐẦY (' + st.main_users + '/' + st.main_max_users + ' NGƯỜI)';
          }}
          if (text) {{
            if (isOverflow) {{
              text.innerHTML = 'Đã chuyển bạn sang <b>{node_name}</b> (cổng {node_port}). Chuyển nhanh cổng hỗ trợ:';
            }} else {{
              text.innerHTML = 'Chọn cổng dự phòng bên cạnh để trải nghiệm mượt hơn (giữ 100% Giỏ hàng & Đăng nhập):';
            }}
          }}
          banner.style.display = 'flex';
        }}
      }} else {{
        if (dot) dot.style.background = '#22c55e';
        if (banner) banner.style.display = 'none';
        dismissed = false;
      }}
    }} catch(e) {{}}
  }}
  if (isDirectMain) checkLb();
  setInterval(checkLb, 1500);
}})();
</script>
"""


def build_backup_badge(node_name, node_port, lb_port=7443, peer_port=9444, peer_label="Cổng Hỗ Trợ 2"):
    """Build sleek floating dock pill when accessing a Support portal directly (9443/9444)."""
    return f"""
<style>
  #cm-backup-dock {{
    position: fixed; bottom: 16px; left: 16px; z-index: 999998;
    background: linear-gradient(135deg, rgba(15, 23, 42, 0.95), rgba(30, 58, 138, 0.95));
    backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
    color: #f8fafc; padding: 8px 12px 8px 15px; border-radius: 16px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 12.5px; font-weight: 600;
    box-shadow: 0 12px 28px rgba(15, 23, 42, 0.4);
    border: 1px solid rgba(96, 165, 250, 0.45);
    display: flex; flex-wrap: wrap; align-items: center; gap: 9px;
  }}
  .cm-dock-dot {{ width: 8px; height: 8px; border-radius: 50%; background: #38bdf8; box-shadow: 0 0 8px #38bdf8; flex-shrink: 0; }}
  .cm-dock-btn {{
    display: inline-flex; align-items: center; gap: 5px; padding: 6px 12px; border-radius: 10px;
    font-size: 11.5px; font-weight: 700; text-decoration: none !important; transition: transform 0.15s ease, filter 0.15s ease;
  }}
  .cm-dock-btn:hover {{ transform: translateY(-1.5px); filter: brightness(1.1); }}
  .cm-dock-peer {{ background: linear-gradient(135deg, #8b5cf6, #6366f1); color: #ffffff !important; box-shadow: 0 4px 12px rgba(139, 92, 246, 0.35); border: 1px solid rgba(196, 181, 253, 0.45); }}
  .cm-dock-lb {{ background: linear-gradient(135deg, #10b981, #059669); color: #ffffff !important; box-shadow: 0 4px 12px rgba(16, 185, 129, 0.38); border: 1px solid rgba(110, 231, 183, 0.45); }}
</style>
<div id="cm-backup-dock">
  <span class="cm-dock-dot"></span>
  <span>Cổng dự phòng: <b>{node_name}</b> (:{node_port})</span>
  <a class="cm-dock-btn cm-dock-peer" href="https://localhost:{peer_port}/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://localhost:{peer_port}');">🟣 {peer_label} (:{peer_port})</a>
  <a class="cm-dock-btn cm-dock-lb" id="cm-return-lb" href="https://localhost:{lb_port}/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://localhost:{lb_port}');">⚡ Về Cổng Chính (:{lb_port}) →</a>
</div>
"""


def inject_head_sync(html_text):
    """Insert head sync script right before </head> (or start of HTML if missing)."""
    idx = html_text.lower().find('</head>')
    snippet = get_head_sync_script()
    if idx != -1:
        return html_text[:idx] + snippet + html_text[idx:]
    return snippet + html_text


def inject_before_body_end(html_text, widget_html):
    """Insert overload/dock widget, Auth & Orders Modal, and sync toast right before </body>."""
    idx = html_text.lower().rfind('</body>')
    if idx == -1:
        return html_text
    return html_text[:idx] + widget_html + get_auth_modal_widget() + get_sync_toast_script() + html_text[idx:]
