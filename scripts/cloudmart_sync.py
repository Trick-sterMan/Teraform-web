"""
Shared cross-origin state sync & modern overload portal UI helpers for CloudMart local servers.

Provides two layers of seamless synchronization across Main (8443), Load Balancer (7443),
and Support backup links (9443, 9444):
1. Real-time server-side shared state (/api/shared-state backed by scripts/ssl/shared_cart_state.json)
   so adding/removing Cart or Wishlist items on ANY port automatically syncs to all other ports.
2. Synchronous <head> #cm_state hash transfer when clicking portal switch buttons, ensuring zero
   flicker before DOMContentLoaded.
"""

import json
import os
import threading
import time
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
STATE_FILE = BASE_DIR / "scripts" / "ssl" / "shared_cart_state.json"
_STATE_LOCK = threading.Lock()


def read_shared_state():
    """Read shared cart/wishlist state safely from disk."""
    with _STATE_LOCK:
        if not STATE_FILE.exists():
            return {"cart": None, "cleared": None, "wishlist": None, "updatedAt": 0}
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {"cart": None, "cleared": None, "wishlist": None, "updatedAt": 0}


def write_shared_state(payload):
    """Persist shared cart/wishlist state atomically if newer than current."""
    if not isinstance(payload, dict):
        return read_shared_state()
    with _STATE_LOCK:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        current = {"cart": None, "cleared": None, "wishlist": None, "updatedAt": 0}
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
        data = json.dumps(read_shared_state(), ensure_ascii=False).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Access-Control-Allow-Origin", "*")
        handler.end_headers()
        handler.wfile.write(data)
        return

    if method == "POST":
        length = int(handler.headers.get("Content-Length", "0") or 0)
        raw = handler.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = {}
        saved = write_shared_state(payload)
        data = json.dumps(saved, ensure_ascii=False).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Access-Control-Allow-Origin", "*")
        handler.end_headers()
        handler.wfile.write(data)


def get_head_sync_script():
    """Return a synchronous <head> script for hash import + automatic localStorage <-> /api/shared-state sync."""
    return """
<!-- CloudMart Cross-Port Cart & Wishlist Real-Time Sync -->
<script>
(function() {
  var origSetItem = Storage.prototype.setItem;
  var origRemoveItem = Storage.prototype.removeItem;
  var SYNC_KEYS = {
    cloudmart_cart: 1,
    cloudmart_cart_user_cleared: 1,
    cloudmart_wishlist: 1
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
        init_sub = "Chọn cổng dự phòng bên cạnh để trải nghiệm mượt hơn (giữ 100% Giỏ hàng):"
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
    position: fixed; top: 14px; left: 50%; transform: translateX(-50%);
    z-index: 999999; display: {init_display}; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 14px;
    background: linear-gradient(135deg, rgba(15, 23, 42, 0.96) 0%, rgba(30, 41, 59, 0.96) 100%);
    backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px);
    color: #f8fafc; padding: 12px 18px; border-radius: 18px;
    box-shadow: 0 20px 45px rgba(0, 0, 0, 0.42), 0 0 0 1px rgba(249, 115, 22, 0.48), 0 0 24px rgba(234, 88, 12, 0.25);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    max-width: 96vw; width: max-content;
    animation: cmSlideDown 0.35s cubic-bezier(0.16, 1, 0.3, 1);
  }}
  @keyframes cmSlideDown {{
    from {{ opacity: 0; transform: translate(-50%, -18px); }}
    to {{ opacity: 1; transform: translate(-50%, 0); }}
  }}
  .cm-alert-left {{
    display: flex; align-items: center; gap: 11px; min-width: 230px;
  }}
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
  .cm-alert-sub {{
    font-size: 12.5px; color: #cbd5e1; line-height: 1.35;
  }}
  #cm-lb-links {{
    display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
  }}
  .cm-portal-btn {{
    display: flex; flex-direction: column; justify-content: center; gap: 3px;
    text-decoration: none !important; color: #ffffff !important;
    padding: 9px 15px; border-radius: 13px;
    transition: transform 0.18s ease, box-shadow 0.18s ease, filter 0.18s ease;
    position: relative; overflow: hidden; min-width: 185px;
  }}
  .cm-portal-btn:hover {{
    transform: translateY(-2px) scale(1.02);
    filter: brightness(1.08);
  }}
  .cm-portal-1 {{
    background: linear-gradient(135deg, #0ea5e9 0%, #2563eb 100%);
    box-shadow: 0 6px 18px rgba(37, 99, 235, 0.42);
    border: 1px solid rgba(125, 211, 252, 0.5);
  }}
  .cm-portal-2 {{
    background: linear-gradient(135deg, #8b5cf6 0%, #4f46e5 100%);
    box-shadow: 0 6px 18px rgba(124, 58, 237, 0.42);
    border: 1px solid rgba(196, 181, 253, 0.5);
  }}
  .cm-portal-top {{
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    font-size: 13px; font-weight: 800; letter-spacing: 0.1px;
  }}
  .cm-portal-name {{
    display: inline-flex; align-items: center; gap: 6px;
  }}
  .cm-portal-dot {{
    width: 7px; height: 7px; border-radius: 50%; background: #4ade80;
    box-shadow: 0 0 8px #4ade80; flex-shrink: 0;
  }}
  .cm-port-chip {{
    background: rgba(255, 255, 255, 0.2); padding: 1px 8px; border-radius: 999px;
    font-size: 10.5px; font-weight: 800; color: #ffffff;
  }}
  .cm-portal-bottom {{
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    font-size: 11px; color: rgba(255, 255, 255, 0.88); font-weight: 500;
  }}
  .cm-go-arrow {{
    font-weight: 800; color: #ffffff; transition: transform 0.15s ease;
  }}
  .cm-portal-btn:hover .cm-go-arrow {{ transform: translateX(3px); }}
  .cm-active-tag {{
    background: rgba(34, 197, 94, 0.28); border: 1px solid rgba(74, 222, 128, 0.65);
    color: #dcfce7; padding: 0 7px; border-radius: 999px; font-size: 10px; font-weight: 700;
  }}
  #cm-lb-banner .cm-close {{
    background: rgba(255, 255, 255, 0.1); border: 1px solid rgba(255, 255, 255, 0.2);
    color: #cbd5e1; width: 28px; height: 28px; border-radius: 10px; cursor: pointer;
    font-weight: 700; font-size: 14px; flex-shrink: 0; transition: background 0.15s ease, color 0.15s ease;
  }}
  #cm-lb-banner .cm-close:hover {{ background: rgba(239, 68, 68, 0.35); color: #fff; }}
  #cm-lb-pill {{
    position: fixed; bottom: 16px; left: 16px; z-index: 999998;
    background: rgba(15, 23, 42, 0.92); backdrop-filter: blur(10px);
    color: #e2e8f0; padding: 7px 14px; border-radius: 999px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 12px; border: 1px solid rgba(255, 255, 255, 0.16);
    box-shadow: 0 8px 20px rgba(0, 0, 0, 0.25);
    display: flex; align-items: center; gap: 7px;
  }}
  #cm-lb-dot {{
    width: 8px; height: 8px; border-radius: 50%;
    background: {'#ef4444' if show_banner else '#22c55e'};
  }}
  @media (max-width: 720px) {{
    #cm-lb-banner {{ padding: 10px 12px; gap: 10px; }}
    .cm-portal-btn {{ flex: 1 1 150px; min-width: 145px; }}
  }}
</style>
<div id="cm-lb-banner">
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
    <a class="cm-portal-btn cm-portal-1" id="cm-backup-1" href="https://localhost:{node2_port}/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://' + (window.location.hostname || 'localhost') + ':{node2_port}');">
      <div class="cm-portal-top">
        <span class="cm-portal-name"><span class="cm-portal-dot"></span>Cổng Hỗ Trợ 1</span>
        <span class="cm-port-chip">:{node2_port}</span>
      </div>
      <div class="cm-portal-bottom">
        <span class="cm-host-label" data-port="{node2_port}">localhost:{node2_port}</span>
        {active1_badge}
      </div>
    </a>
    <a class="cm-portal-btn cm-portal-2" id="cm-backup-2" href="https://localhost:{node3_port}/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://' + (window.location.hostname || 'localhost') + ':{node3_port}');">
      <div class="cm-portal-top">
        <span class="cm-portal-name"><span class="cm-portal-dot"></span>Cổng Hỗ Trợ 2</span>
        <span class="cm-port-chip">:{node3_port}</span>
      </div>
      <div class="cm-portal-bottom">
        <span class="cm-host-label" data-port="{node3_port}">localhost:{node3_port}</span>
        {active2_badge}
      </div>
    </a>
  </div>
  <button class="cm-close" onclick="document.getElementById('cm-lb-banner').style.display='none'" title="Ẩn thông báo">✕</button>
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
  const suffix = window.location.pathname + window.location.search;
  const host = window.location.hostname || 'localhost';
  const b1 = document.getElementById('cm-backup-1');
  const b2 = document.getElementById('cm-backup-2');
  if (b1) b1.href = 'https://' + host + ':{node2_port}' + suffix;
  if (b2) b2.href = 'https://' + host + ':{node3_port}' + suffix;
  document.querySelectorAll('.cm-host-label').forEach(el => {{
    const p = el.getAttribute('data-port');
    if (p) el.textContent = host + ':' + p;
  }});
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
              text.innerHTML = 'Chọn cổng dự phòng bên cạnh để trải nghiệm mượt hơn (giữ 100% Giỏ hàng):';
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
  .cm-dock-dot {{
    width: 8px; height: 8px; border-radius: 50%; background: #38bdf8;
    box-shadow: 0 0 8px #38bdf8; flex-shrink: 0;
  }}
  .cm-dock-btn {{
    display: inline-flex; align-items: center; gap: 5px;
    padding: 6px 12px; border-radius: 10px; font-size: 11.5px; font-weight: 700;
    text-decoration: none !important; transition: transform 0.15s ease, filter 0.15s ease;
  }}
  .cm-dock-btn:hover {{ transform: translateY(-1.5px); filter: brightness(1.1); }}
  .cm-dock-peer {{
    background: linear-gradient(135deg, #8b5cf6, #6366f1); color: #ffffff !important;
    box-shadow: 0 4px 12px rgba(139, 92, 246, 0.35);
    border: 1px solid rgba(196, 181, 253, 0.45);
  }}
  .cm-dock-lb {{
    background: linear-gradient(135deg, #10b981, #059669); color: #ffffff !important;
    box-shadow: 0 4px 12px rgba(16, 185, 129, 0.38);
    border: 1px solid rgba(110, 231, 183, 0.45);
  }}
</style>
<div id="cm-backup-dock">
  <span class="cm-dock-dot"></span>
  <span>Cổng dự phòng: <b>{node_name}</b> (:{node_port})</span>
  <a class="cm-dock-btn cm-dock-peer" id="cm-dock-peer" href="https://localhost:{peer_port}/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://' + (window.location.hostname || 'localhost') + ':{peer_port}');">🟣 {peer_label} (:{peer_port})</a>
  <a class="cm-dock-btn cm-dock-lb" id="cm-return-lb" href="https://localhost:{lb_port}/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://' + (window.location.hostname || 'localhost') + ':{lb_port}');">⚡ Về Cổng Chính (:{lb_port}) →</a>
</div>
<script>
(function() {{
  var host = window.location.hostname || 'localhost';
  var suffix = window.location.pathname + window.location.search;
  var p = document.getElementById('cm-dock-peer');
  var r = document.getElementById('cm-return-lb');
  if (p) p.href = 'https://' + host + ':{peer_port}' + suffix;
  if (r) r.href = 'https://' + host + ':{lb_port}' + suffix;
}})();
</script>
"""


def inject_head_sync(html_text):
    """Insert head sync script right before </head> (or start of HTML if missing)."""
    idx = html_text.lower().find('</head>')
    snippet = get_head_sync_script()
    if idx != -1:
        return html_text[:idx] + snippet + html_text[idx:]
    return snippet + html_text


def inject_before_body_end(html_text, widget_html):
    """Insert widget HTML right before </body>."""
    idx = html_text.lower().rfind('</body>')
    if idx == -1:
        return html_text
    return html_text[:idx] + widget_html + get_sync_toast_script() + html_text[idx:]
