"""
Shared cross-origin state sync & overload banner helpers for CloudMart local servers.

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
    toast.style.cssText = 'position:fixed;bottom:56px;left:16px;z-index:999999;background:linear-gradient(135deg,#065f46,#059669);color:#fff;padding:10px 16px;border-radius:12px;font-family:-apple-system,sans-serif;font-size:12.5px;font-weight:700;box-shadow:0 10px 28px rgba(5,150,105,0.35);border:1px solid rgba(255,255,255,0.25);display:flex;align-items:center;gap:8px;transition:opacity 0.4s ease;';
    toast.innerHTML = '<span>✅</span><span>Đã đồng bộ trọn vẹn <b>' + cartCount + '</b> sản phẩm giỏ hàng & <b>' + wlCount + '</b> yêu thích sang link mới!</span>';
    document.body.appendChild(toast);
    setTimeout(function() { toast.style.opacity = '0'; setTimeout(function() { toast.remove(); }, 450); }, 4000);
  } catch (e) {}
})();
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
