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
INVENTORY_SEED_FILE = BASE_DIR / "data" / "inventory_seed.json"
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


def _load_inventory_seed():
    if INVENTORY_SEED_FILE.exists():
        try:
            raw = json.loads(INVENTORY_SEED_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                out = {}
                now_str = time.strftime("%d/%m/%Y %H:%M:%S")
                for row in raw:
                    name = str(row.get("name") or "").strip()
                    if not name:
                        continue
                    out[name] = {
                        "sku": str(row.get("sku") or ""),
                        "name": name,
                        "brand": str(row.get("brand") or ""),
                        "category": str(row.get("category") or ""),
                        "price": int(row.get("price") or 0),
                        "stock": int(row.get("stock") if row.get("stock") is not None else 20),
                        "sold": int(row.get("sold") or 0),
                        "updatedAt": now_str,
                    }
                return out
        except Exception:
            pass
    return {}


def _admin_seed_user():
    return {
        "id": "u_admin001",
        "name": "Quản trị viên CloudMart",
        "phone": "0999888777",
        "email": "admin@cloudmart.vn",
        "address": "Trung tâm vận hành AWS CloudMart",
        "role": "admin",
        "passwordHash": _hash_password("admin123", "admin2026"),
        "createdAt": "01/11/2026 08:00:00",
    }


def _default_store():
    demo_uid = "u_demo001"
    return {
        "users": [
            _admin_seed_user(),
            {
                "id": demo_uid,
                "name": "Nguyễn Minh Khôi",
                "phone": "0901234567",
                "email": "demo@cloudmart.vn",
                "address": "227 Nguyễn Văn Cừ, Q.5, TP.HCM",
                "role": "customer",
                "passwordHash": _hash_password("123456", "demo2026"),
                "createdAt": "2026-11-01 09:00:00",
            },
        ],
        "sessions": {},
        "inventory": _load_inventory_seed(),
        "inventoryUpdatedAt": int(time.time() * 1000),
        "overload_alerts": [],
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


def _normalize_store_locked(data):
    """Ensure schema upgrades (admin user, roles, 124-SKU inventory, overload_alerts)."""
    changed = False
    data.setdefault("users", [])
    data.setdefault("sessions", {})
    data.setdefault("orders", [])
    data.setdefault("inventory", {})
    data.setdefault("inventoryUpdatedAt", int(time.time() * 1000))
    data.setdefault("overload_alerts", [])

    has_admin = False
    for u in data["users"]:
        if "role" not in u:
            u["role"] = "admin" if u.get("email", "").lower() == "admin@cloudmart.vn" else "customer"
            changed = True
        if u.get("role") == "admin":
            has_admin = True
    if not has_admin:
        data["users"].insert(0, _admin_seed_user())
        changed = True

    seed_inv = _load_inventory_seed()
    inv = data["inventory"]
    if isinstance(inv, dict):
        for k, v in seed_inv.items():
            if k not in inv:
                inv[k] = v
                changed = True
    else:
        data["inventory"] = seed_inv
        changed = True
    return data, changed


def _read_store_locked():
    if not STORE_FILE.exists():
        data = _default_store()
        STORE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STORE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data
    try:
        data = json.loads(STORE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data, changed = _normalize_store_locked(data)
            if changed:
                _write_store_locked(data)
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
        "role": u.get("role", "customer"),
        "createdAt": u.get("createdAt", ""),
    }


def record_overload_alert(alert_type, title, message, main_cnt=0, main_max=10, supp_cnt=0, rps=0.0):
    """Push server overload/failover/recovery notifications exclusively for Admin inbox."""
    with _STORE_LOCK:
        store = _read_store_locked()
        alerts = store.setdefault("overload_alerts", [])
        alert_obj = {
            "id": f"alt_{secrets.token_hex(4)}",
            "type": str(alert_type or "OVERLOAD"),
            "title": str(title or "Cảnh báo hệ thống"),
            "message": str(message or ""),
            "main_users": int(main_cnt or 0),
            "main_max_users": int(main_max or 10),
            "support_users": int(supp_cnt or 0),
            "rps": round(float(rps or 0.0), 1),
            "time": time.strftime("%H:%M:%S %d/%m/%Y"),
            "read": True if alert_type == "RECOVER" else False,
        }
        alerts.insert(0, alert_obj)
        store["overload_alerts"] = alerts[:50]
        _write_store_locked(store)
        return alert_obj


def _require_admin(handler, raw_path=""):
    tok = _extract_token(handler)
    if not tok and raw_path:
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(raw_path).query)
        tok = (qs.get("token", [""])[0] or "").strip()
    if not tok:
        return None
    with _STORE_LOCK:
        store = _read_store_locked()
        uid = store["sessions"].get(tok)
        if not uid:
            return None
        user_obj = next((u for u in store["users"] if u.get("id") == uid), None)
        if user_obj and user_obj.get("role") == "admin":
            return _public_user(user_obj)
    return None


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
                "role": "customer",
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
        items = body.get("items") or []
        with _STORE_LOCK:
            store = _read_store_locked()
            inv = store.get("inventory", {})
            now_str = time.strftime("%d/%m/%Y %H:%M:%S")
            # Validate stock before deducting
            for it in items:
                iname = str(it.get("name") or "").strip()
                qty = max(1, int(it.get("qty") or 1))
                if iname in inv:
                    avail = int(inv[iname].get("stock") or 0)
                    if avail < qty:
                        _send_json(handler, 409, {
                            "ok": False,
                            "error": f'Sản phẩm "{iname}" chỉ còn {avail} máy trong kho (bạn đặt {qty})!',
                        })
                        return

            # Deduct inventory stock
            for it in items:
                iname = str(it.get("name") or "").strip()
                qty = max(1, int(it.get("qty") or 1))
                if iname in inv:
                    inv[iname]["stock"] = max(0, int(inv[iname].get("stock") or 0) - qty)
                    inv[iname]["sold"] = int(inv[iname].get("sold") or 0) + qty
                    inv[iname]["updatedAt"] = now_str

            uid = store["sessions"].get(tok) if tok else body.get("userId")
            order_record = {
                "code": code,
                "userId": uid or "",
                "name": str(body.get("name") or "").strip(),
                "phone": str(body.get("phone") or "").strip(),
                "address": str(body.get("address") or "").strip(),
                "method": str(body.get("method") or "VietQR").strip(),
                "items": items,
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
            store["inventoryUpdatedAt"] = int(time.time() * 1000)
            _write_store_locked(store)
        _send_json(handler, 200, {"ok": True, "order": order_record, "inventoryUpdatedAt": store["inventoryUpdatedAt"]})
        return

    _send_json(handler, 405, {"ok": False, "error": "Method not allowed"})


def _fetch_lb_stats_safe():
    try:
        import ssl
        import urllib.request
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with urllib.request.urlopen("https://127.0.0.1:7443/lb-stats", context=ctx, timeout=0.6) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return {}


def handle_inventory_public(handler, method):
    """Handle GET /api/inventory for continuous live storefront stock sync."""
    if method != "GET":
        _send_json(handler, 405, {"ok": False, "error": "Method not allowed"})
        return
    with _STORE_LOCK:
        store = _read_store_locked()
        inv = store.get("inventory", {})
        inv_ts = int(store.get("inventoryUpdatedAt") or 0)
    _send_json(handler, 200, {"ok": True, "updatedAt": inv_ts, "items": inv})


def handle_admin_request(handler, path_only, raw_path, method):
    """Handle Admin-only APIs (/api/admin/overview, /inventory, /orders/status, /alerts/read)."""
    admin_user = _require_admin(handler, raw_path)
    if not admin_user:
        _send_json(handler, 403, {"ok": False, "error": "Yêu cầu quyền Quản trị viên (Admin)."})
        return

    if path_only == "/api/admin/overview" and method == "GET":
        lb_stats = _fetch_lb_stats_safe()
        with _STORE_LOCK:
            store = _read_store_locked()
            inv_dict = store.get("inventory", {})
            inv_list = sorted(inv_dict.values(), key=lambda x: x.get("sku", ""))
            alerts = list(store.get("overload_alerts", []))
            orders = list(reversed(store.get("orders", [])))

        unread = sum(1 for a in alerts if not a.get("read"))
        total_units = sum(int(i.get("stock") or 0) for i in inv_list)
        low_cnt = sum(1 for i in inv_list if 0 < int(i.get("stock") or 0) <= 5)
        out_cnt = sum(1 for i in inv_list if int(i.get("stock") or 0) == 0)
        sold_units = sum(int(i.get("sold") or 0) for i in inv_list)
        _send_json(handler, 200, {
            "ok": True,
            "admin": admin_user,
            "lbStats": lb_stats,
            "alerts": alerts,
            "unreadAlerts": unread,
            "inventoryUpdatedAt": int(store.get("inventoryUpdatedAt") or 0),
            "kpi": {
                "totalSkus": len(inv_list),
                "totalStockUnits": total_units,
                "lowStockCount": low_cnt,
                "outOfStockCount": out_cnt,
                "totalSold": sold_units,
                "totalOrders": len(orders),
            },
            "inventory": inv_list,
            "orders": orders[:50],
        })
        return

    if path_only == "/api/admin/inventory" and method == "POST":
        body = _read_json_body(handler)
        action = str(body.get("action") or "").strip()
        now_str = time.strftime("%d/%m/%Y %H:%M:%S")
        with _STORE_LOCK:
            store = _read_store_locked()
            inv = store.get("inventory", {})
            if action == "restock_low":
                target_min = max(1, int(body.get("minStock") or 15))
                updated_cnt = 0
                for item in inv.values():
                    if int(item.get("stock") or 0) <= 5:
                        item["stock"] = target_min
                        item["updatedAt"] = now_str
                        updated_cnt += 1
                store["inventoryUpdatedAt"] = int(time.time() * 1000)
                _write_store_locked(store)
                _send_json(handler, 200, {"ok": True, "updated": updated_cnt, "inventoryUpdatedAt": store["inventoryUpdatedAt"]})
                return

            name = str(body.get("name") or "").strip()
            if name not in inv:
                _send_json(handler, 404, {"ok": False, "error": f'Không tìm thấy sản phẩm "{name}" trong kho.'})
                return
            if "delta" in body and body.get("delta") is not None:
                new_stock = max(0, int(inv[name].get("stock") or 0) + int(body.get("delta") or 0))
            else:
                new_stock = max(0, int(body.get("stock") if body.get("stock") is not None else inv[name].get("stock") or 0))
            inv[name]["stock"] = new_stock
            if "price" in body and body.get("price") is not None:
                inv[name]["price"] = max(0, int(body.get("price") or 0))
            inv[name]["updatedAt"] = now_str
            store["inventoryUpdatedAt"] = int(time.time() * 1000)
            _write_store_locked(store)
            _send_json(handler, 200, {"ok": True, "item": inv[name], "inventoryUpdatedAt": store["inventoryUpdatedAt"]})
        return

    if path_only == "/api/admin/orders/status" and method == "POST":
        body = _read_json_body(handler)
        code = str(body.get("code") or "").lstrip("#").upper()
        new_status = str(body.get("status") or "").strip()
        if not code or not new_status:
            _send_json(handler, 400, {"ok": False, "error": "Thiếu mã đơn hàng hoặc trạng thái mới."})
            return
        now_str = time.strftime("%d/%m/%Y %H:%M:%S")
        with _STORE_LOCK:
            store = _read_store_locked()
            inv = store.get("inventory", {})
            target = next((o for o in store["orders"] if str(o.get("code", "")).upper() == code), None)
            if not target:
                _send_json(handler, 404, {"ok": False, "error": f"Không tìm thấy đơn #{code}."})
                return
            old_cancelled = "hủy" in str(target.get("status", "")).lower()
            now_cancelled = "hủy" in new_status.lower()
            if not old_cancelled and now_cancelled:
                for it in (target.get("items") or []):
                    iname = str(it.get("name") or "").strip()
                    qty = max(1, int(it.get("qty") or 1))
                    if iname in inv:
                        inv[iname]["stock"] = int(inv[iname].get("stock") or 0) + qty
                        inv[iname]["sold"] = max(0, int(inv[iname].get("sold") or 0) - qty)
                        inv[iname]["updatedAt"] = now_str
            elif old_cancelled and not now_cancelled:
                for it in (target.get("items") or []):
                    iname = str(it.get("name") or "").strip()
                    qty = max(1, int(it.get("qty") or 1))
                    if iname in inv:
                        inv[iname]["stock"] = max(0, int(inv[iname].get("stock") or 0) - qty)
                        inv[iname]["sold"] = int(inv[iname].get("sold") or 0) + qty
                        inv[iname]["updatedAt"] = now_str
            target["status"] = new_status
            store["inventoryUpdatedAt"] = int(time.time() * 1000)
            _write_store_locked(store)
        _send_json(handler, 200, {"ok": True, "order": target, "inventoryUpdatedAt": store["inventoryUpdatedAt"]})
        return

    if path_only == "/api/admin/alerts/read" and method == "POST":
        body = _read_json_body(handler)
        action = str(body.get("action") or "read").strip()
        with _STORE_LOCK:
            store = _read_store_locked()
            if action == "clear":
                store["overload_alerts"] = []
            else:
                for a in store.get("overload_alerts", []):
                    a["read"] = True
            _write_store_locked(store)
        _send_json(handler, 200, {"ok": True})
        return

    _send_json(handler, 404, {"ok": False, "error": "Unknown admin endpoint"})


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
    if path_only == "/api/inventory":
        handle_inventory_public(handler, method)
        return True
    if path_only.startswith("/api/admin/"):
        handle_admin_request(handler, path_only, raw_path, method)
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

  window.__cmBuildSyncUrl = function(baseOrigin, customPath) {
    var payload = readLocalPayload();
    var path = (typeof customPath === 'string' && customPath) ? customPath : (window.location.pathname + window.location.search);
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
    """Login button & Admin modal removed from public storefront; Admin has dedicated local :6443."""
    return ""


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
    """Overload notifications are routed exclusively to the Admin account (:6443), never shown on storefront web pages."""
    return ""


def build_backup_badge(node_name, node_port, lb_port=7443, peer_port=9444, peer_label="Cổng Hỗ Trợ 2"):
    """Overload/backup status badges are routed to the Admin console (:6443), keeping storefront clean."""
    return ""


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
