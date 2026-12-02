"""
Shared cross-origin state sync & modern overload portal UI helpers for CloudMart local servers.

Ensures Cart (cloudmart_cart), Wishlist (cloudmart_wishlist), and cart-cleared flags
seamlessly follow the user when navigating between Main (8443), Load Balancer (7443),
and Support backup links (9443, 9444).
"""


def get_head_sync_script():
    """Return a synchronous <head> script that imports #cm_state before DOMContentLoaded."""
    return """
<!-- CloudMart Cross-Port Cart & Wishlist Sync (runs before DOMContentLoaded) -->
<script>
(function() {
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
  window.__cmBuildSyncUrl = function(baseOrigin) {
    var payload = {};
    try {
      var rawCart = localStorage.getItem('cloudmart_cart');
      if (rawCart !== null) payload.cart = JSON.parse(rawCart);
      var cleared = localStorage.getItem('cloudmart_cart_user_cleared');
      if (cleared !== null) payload.cleared = cleared;
      var rawWl = localStorage.getItem('cloudmart_wishlist');
      if (rawWl !== null) payload.wishlist = JSON.parse(rawWl);
    } catch (e) {}
    var path = window.location.pathname + window.location.search;
    var existingHash = (window.location.hash || '').replace(/[#&]?cm_state=[^&]+/, '').replace(/^&/, '');
    var encoded = window.__cmEncodeState(payload);
    var finalHash = existingHash
      ? ('#' + existingHash.replace(/^#/, '') + '&cm_state=' + encoded)
      : ('#cm_state=' + encoded);
    return baseOrigin + path + finalHash;
  };
  try {
    var h = window.location.hash || '';
    var m = h.match(/[#&]?cm_state=([^&]+)/);
    if (m && m[1]) {
      var payload = window.__cmDecodeState(m[1]);
      if (payload && typeof payload === 'object') {
        if (Array.isArray(payload.cart)) {
          localStorage.setItem('cloudmart_cart', JSON.stringify(payload.cart));
          if (payload.cart.length === 0) {
            localStorage.setItem('cloudmart_cart_user_cleared', 'true');
          } else {
            localStorage.removeItem('cloudmart_cart_user_cleared');
          }
        } else if (payload.cleared === 'true') {
          localStorage.setItem('cloudmart_cart', '[]');
          localStorage.setItem('cloudmart_cart_user_cleared', 'true');
        }
        if (Array.isArray(payload.wishlist)) {
          localStorage.setItem('cloudmart_wishlist', JSON.stringify(payload.wishlist));
        }
        sessionStorage.setItem('cm_synced_toast', String((payload.cart || []).length) + '|' + String((payload.wishlist || []).length));
      }
      var cleanHash = h.replace(/(^#|&)cm_state=[^&]+/, '').replace(/^&/, '#');
      if (cleanHash === '#') cleanHash = '';
      history.replaceState(null, '', window.location.pathname + window.location.search + cleanHash);
    }
  } catch (e) {}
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
    toast.style.cssText = 'position:fixed;bottom:62px;left:16px;z-index:999999;background:linear-gradient(135deg,#065f46,#059669);color:#fff;padding:10px 16px;border-radius:12px;font-family:-apple-system,sans-serif;font-size:12.5px;font-weight:700;box-shadow:0 10px 28px rgba(5,150,105,0.35);border:1px solid rgba(255,255,255,0.25);display:flex;align-items:center;gap:8px;transition:opacity 0.4s ease;';
    toast.innerHTML = '<span>✅</span><span>Đã đồng bộ trọn vẹn <b>' + cartCount + '</b> sản phẩm giỏ hàng & <b>' + wlCount + '</b> yêu thích sang link mới!</span>';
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
        init_sub = f"Hệ thống đã tự động chuyển bạn sang <b>{node_name}</b> (cổng {node_port}). Đổi nhanh cổng hỗ trợ:"
    elif show_banner:
        init_title = f"TRANG CHÍNH ĐÃ ĐẦY ({main_cnt}/{main_max} NGƯỜI)"
        init_sub = "Chọn ngay 1 trong 2 cổng thông tin dự phòng bên dưới (giữ nguyên 100% Giỏ hàng & Yêu thích):"
    else:
        init_title = "TRANG CHÍNH ĐÃ ĐẦY"
        init_sub = "Chọn ngay 1 trong 2 cổng thông tin dự phòng bên dưới:"

    active1_badge = '<span class="cm-active-tag">✓ Đang ở đây</span>' if node_port == node2_port else '<span class="cm-go-arrow">Truy cập →</span>'
    active2_badge = '<span class="cm-active-tag">✓ Đang ở đây</span>' if node_port == node3_port else '<span class="cm-go-arrow">Truy cập →</span>'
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
    box-shadow: 0 20px 45px rgba(0, 0, 0, 0.42), 0 0 0 1px rgba(249, 115, 22, 0.45), 0 0 24px rgba(234, 88, 12, 0.25);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    max-width: 96vw; width: max-content;
    animation: cmSlideDown 0.35s cubic-bezier(0.16, 1, 0.3, 1);
  }}
  @keyframes cmSlideDown {{
    from {{ opacity: 0; transform: translate(-50%, -18px); }}
    to {{ opacity: 1; transform: translate(-50%, 0); }}
  }}
  .cm-alert-left {{
    display: flex; align-items: center; gap: 11px; min-width: 240px;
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
    display: flex; flex-wrap: wrap; align-items: center; gap: 9px;
  }}
  .cm-portal-btn {{
    display: flex; flex-direction: column; justify-content: center; gap: 2px;
    text-decoration: none !important; color: #ffffff !important;
    padding: 8px 14px; border-radius: 12px;
    transition: transform 0.18s ease, box-shadow 0.18s ease, filter 0.18s ease;
    position: relative; overflow: hidden; min-width: 178px;
  }}
  .cm-portal-btn:hover {{
    transform: translateY(-2px) scale(1.015);
    filter: brightness(1.08);
  }}
  .cm-portal-1 {{
    background: linear-gradient(135deg, #0284c7 0%, #2563eb 100%);
    box-shadow: 0 6px 18px rgba(37, 99, 235, 0.38);
    border: 1px solid rgba(125, 211, 252, 0.45);
  }}
  .cm-portal-2 {{
    background: linear-gradient(135deg, #7c3aed 0%, #4f46e5 100%);
    box-shadow: 0 6px 18px rgba(124, 58, 237, 0.38);
    border: 1px solid rgba(196, 181, 253, 0.45);
  }}
  .cm-portal-top {{
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    font-size: 12.5px; font-weight: 800; letter-spacing: 0.1px;
  }}
  .cm-portal-name {{
    display: inline-flex; align-items: center; gap: 6px;
  }}
  .cm-portal-dot {{
    width: 7px; height: 7px; border-radius: 50%; background: #4ade80;
    box-shadow: 0 0 8px #4ade80; flex-shrink: 0;
  }}
  .cm-port-chip {{
    background: rgba(255, 255, 255, 0.18); padding: 1px 7px; border-radius: 999px;
    font-size: 10.5px; font-weight: 700; color: #f8fafc;
  }}
  .cm-portal-bottom {{
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    font-size: 11px; color: rgba(255, 255, 255, 0.85); font-weight: 500;
  }}
  .cm-go-arrow {{
    font-weight: 700; color: #ffffff; transition: transform 0.15s ease;
  }}
  .cm-portal-btn:hover .cm-go-arrow {{ transform: translateX(2px); }}
  .cm-active-tag {{
    background: rgba(34, 197, 94, 0.25); border: 1px solid rgba(74, 222, 128, 0.6);
    color: #bbf7d0; padding: 0 6px; border-radius: 999px; font-size: 10px; font-weight: 700;
  }}
  #cm-lb-banner .cm-close {{
    background: rgba(255, 255, 255, 0.1); border: 1px solid rgba(255, 255, 255, 0.18);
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
    .cm-portal-btn {{ flex: 1 1 145px; min-width: 140px; }}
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
              text.innerHTML = 'Bạn đã được chuyển sang <b>{node_name}</b> (cổng {node_port}). Đổi nhanh cổng hỗ trợ bên cạnh:';
            }} else {{
              text.innerHTML = 'Chọn ngay 1 trong 2 cổng thông tin dự phòng (giữ nguyên 100% Giỏ hàng & Yêu thích):';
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
    background: linear-gradient(135deg, rgba(15, 23, 42, 0.94), rgba(30, 58, 138, 0.94));
    backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
    color: #f8fafc; padding: 7px 10px 7px 14px; border-radius: 999px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 12px; font-weight: 600;
    box-shadow: 0 10px 26px rgba(15, 23, 42, 0.35);
    border: 1px solid rgba(96, 165, 250, 0.45);
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
  }}
  .cm-dock-dot {{
    width: 8px; height: 8px; border-radius: 50%; background: #38bdf8;
    box-shadow: 0 0 8px #38bdf8; flex-shrink: 0;
  }}
  .cm-dock-btn {{
    display: inline-flex; align-items: center; gap: 4px;
    padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 700;
    text-decoration: none !important; transition: transform 0.15s ease, filter 0.15s ease;
  }}
  .cm-dock-btn:hover {{ transform: translateY(-1px); filter: brightness(1.1); }}
  .cm-dock-peer {{
    background: rgba(139, 92, 246, 0.25); color: #ddd6fe !important;
    border: 1px solid rgba(167, 139, 250, 0.45);
  }}
  .cm-dock-lb {{
    background: linear-gradient(135deg, #10b981, #059669); color: #ffffff !important;
    box-shadow: 0 3px 10px rgba(16, 185, 129, 0.35);
  }}
</style>
<div id="cm-backup-dock">
  <span class="cm-dock-dot"></span>
  <span>Cổng dự phòng: <b>{node_name}</b> (:{node_port})</span>
  <a class="cm-dock-btn cm-dock-peer" href="https://localhost:{peer_port}/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://localhost:{peer_port}');">{peer_label} (:{peer_port})</a>
  <a class="cm-dock-btn cm-dock-lb" id="cm-return-lb" href="https://localhost:{lb_port}/" onclick="if(window.__cmBuildSyncUrl) this.href=window.__cmBuildSyncUrl('https://localhost:{lb_port}');">⚡ Về Cổng Chính →</a>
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
    """Insert widget HTML right before </body>."""
    idx = html_text.lower().rfind('</body>')
    if idx == -1:
        return html_text
    return html_text[:idx] + widget_html + get_sync_toast_script() + html_text[idx:]
