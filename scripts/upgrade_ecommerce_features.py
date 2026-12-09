import os
import re
import shutil

BASE_DIR = "/Users/huynhnhathoa/.gemini/antigravity/scratch/Teraform-web"
PROD_HTML = os.path.join(BASE_DIR, "demo_pages/products/index.html")
NESTED_HTML = os.path.join(BASE_DIR, "demo_pages/products/products/index.html")
FRONT_HTML = os.path.join(BASE_DIR, "demo_pages/frontend/index.html")


def upgrade_products_page():
    with open(PROD_HTML, "r", encoding="utf-8") as f:
        content = f.read()

    # 1. Replace filter-sidebar checkboxes to include Category & Price Range filters
    old_sidebar_anchor = '''            <div class="filter-group">
                <div class="filter-group-title">Hình thức thanh toán hỗ trợ</div>'''
    new_filter_groups = '''            <div class="filter-group">
                <div class="filter-group-title">Loại Thiết Bị</div>
                <label class="filter-option"><input type="checkbox" class="cat-cb" value="phone" checked onchange="filterProducts()"> 📱 Điện thoại Smartphone</label>
                <label class="filter-option"><input type="checkbox" class="cat-cb" value="laptop" checked onchange="filterProducts()"> 💻 Laptop & MacBook</label>
                <label class="filter-option"><input type="checkbox" class="cat-cb" value="tablet" checked onchange="filterProducts()"> 📲 Máy tính bảng (iPad / Tab)</label>
                <label class="filter-option"><input type="checkbox" class="cat-cb" value="audio" checked onchange="filterProducts()"> 🎧 Tai nghe & Loa Bluetooth</label>
                <label class="filter-option"><input type="checkbox" class="cat-cb" value="watch_acc" checked onchange="filterProducts()"> ⌚ Đồng hồ, Gaming & Màn hình</label>
            </div>

            <div class="filter-group">
                <div class="filter-group-title">Khoảng Giá</div>
                <label class="filter-option"><input type="radio" name="priceRange" value="all" checked onchange="filterProducts()"> Tất cả mức giá</label>
                <label class="filter-option"><input type="radio" name="priceRange" value="under10" onchange="filterProducts()"> Dưới 10 triệu</label>
                <label class="filter-option"><input type="radio" name="priceRange" value="10to25" onchange="filterProducts()"> Từ 10 - 25 triệu</label>
                <label class="filter-option"><input type="radio" name="priceRange" value="25to40" onchange="filterProducts()"> Từ 25 - 40 triệu</label>
                <label class="filter-option"><input type="radio" name="priceRange" value="over40" onchange="filterProducts()"> Trên 40 triệu</label>
            </div>

            <div class="filter-group">
                <div class="filter-group-title">Hình thức thanh toán hỗ trợ</div>'''

    if 'class="cat-cb"' not in content and old_sidebar_anchor in content:
        content = content.replace(old_sidebar_anchor, new_filter_groups, 1)
        print("Added Category and Price Range filters to sidebar!")

    # 2. Update initial productCount to 124 and wire onchange on sort-select
    content = content.replace(
        '<strong id="productCount">114</strong>',
        '<strong id="productCount">124</strong>',
        1,
    )

    old_sort_select = '''                    <select class="sort-select">
                        <option>Bán chạy nhất</option>
                        <option>Giá: Từ cao đến thấp</option>
                        <option>Giá: Từ thấp đến cao</option>
                    </select>'''
    new_sort_select = '''                    <select class="sort-select" id="sortSelect" onchange="sortProducts(this.value)">
                        <option value="featured">Bán chạy nhất</option>
                        <option value="desc">Giá: Từ cao đến thấp</option>
                        <option value="asc">Giá: Từ thấp đến cao</option>
                    </select>'''
    if old_sort_select in content:
        content = content.replace(old_sort_select, new_sort_select, 1)
        print("Wired sortSelect onchange handler!")

    # 3. Update brand-nav-pills accurate counts (124 total)
    pill_updates = {
        "Tất cả (114)": "Tất cả (124)",
        "🍏 Apple (27)": "🍏 Apple (30)",
        "🌌 Samsung (21)": "🌌 Samsung (22)",
        "🎧 Sony (12)": "🎧 Sony (13)",
        "💻 Dell (11)": "💻 Dell (12)",
        "⚡ ASUS ROG (12)": "⚡ ASUS ROG (13)",
        "🟢 OPPO (11)": "🟢 OPPO (12)",
        "🔴 Huawei (10)": "🔴 Huawei (11)",
        "🟡 Celmi / Realme (10)": "🟡 Celmi / Realme (11)",
    }
    for old_txt, new_txt in pill_updates.items():
        content = content.replace(old_txt, new_txt)

    # Also update hero badge 114+ -> 124+
    content = content.replace("114+ siêu phẩm", "124 siêu phẩm")

    # 4. Upgrade filterProducts, resetFilters, searchFilter, and add sortProducts + classifyProductCard
    old_filter_block_re = re.compile(
        r"function filterProducts\(\)\s*\{[\s\S]*?document\.getElementById\('productCount'\)\.innerText = visibleCount;\s*\}",
        re.MULTILINE,
    )
    new_filter_block = '''function getCardPriceNumber(card) {
            var priceEl = card.querySelector('.current-price');
            if (!priceEl) return 0;
            return parseInt(priceEl.innerText.replace(/[^0-9]/g, ''), 10) || 0;
        }

        function getCardDeviceCategory(card) {
            var nameEl = card.querySelector('.product-name');
            var catEl = card.querySelector('.product-category');
            var tName = nameEl ? nameEl.innerText.toLowerCase() : '';
            var tCat = catEl ? catEl.innerText.toLowerCase() : '';

            if (
                tName.includes('tai nghe') || tName.includes('airpods') || tName.includes('buds') ||
                tName.includes('xm5') || tName.includes('ult wear') || tName.includes('ult field') ||
                tName.includes('freebuds') || tName.includes('enco') || tName.includes('wh-1000') ||
                tName.includes('wf-1000') || tName.includes('loa ')
            ) {
                return 'audio';
            }
            if (tName.includes('ipad') || tName.includes('tab ') || tName.includes('matepad') || tName.includes('pad 2') || tCat.includes('máy tính bảng')) {
                return 'tablet';
            }
            if (
                tName.includes('macbook') || tName.includes('xps') || tName.includes('zenbook') ||
                tName.includes('zephyrus') || tName.includes('tuf') || tName.includes('vivobook') ||
                tName.includes('alienware') || tName.includes('latitude') || tName.includes('inspiron') ||
                tName.includes('book4') || tCat.includes('laptop') || tCat.includes('ultrabook')
            ) {
                return 'laptop';
            }
            if (
                tName.includes('watch') || tName.includes('ring') || tName.includes('mac mini') ||
                tName.includes('imac') || tName.indexOf('màn hình') === 0 || tName.includes('playstation') ||
                tName.includes('ps5') || tName.includes('dualsense') || tName.includes('vr2') ||
                tName.includes('máy ảnh') || tName.includes('alpha') || tName.includes('zv-e10') ||
                tName.includes('ally x') || tName.includes('bàn phím') || tName.includes('azoth')
            ) {
                return 'watch_acc';
            }
            return 'phone';
        }

        function cardMatchesPriceRange(price, rangeVal) {
            if (!rangeVal || rangeVal === 'all') return true;
            if (rangeVal === 'under10') return price < 10000000;
            if (rangeVal === '10to25') return price >= 10000000 && price <= 25000000;
            if (rangeVal === '25to40') return price > 25000000 && price <= 40000000;
            if (rangeVal === 'over40') return price > 40000000;
            return true;
        }

        function sortProducts(mode) {
            document.querySelectorAll('.brand-section .product-grid').forEach(function(grid) {
                var cards = Array.prototype.slice.call(grid.querySelectorAll('.product-card'));
                cards.forEach(function(card, idx) {
                    if (!card.hasAttribute('data-orig-idx')) {
                        card.setAttribute('data-orig-idx', String(idx));
                    }
                });
                cards.sort(function(a, b) {
                    if (mode === 'desc') {
                        return getCardPriceNumber(b) - getCardPriceNumber(a);
                    }
                    if (mode === 'asc') {
                        return getCardPriceNumber(a) - getCardPriceNumber(b);
                    }
                    return parseInt(a.getAttribute('data-orig-idx'), 10) - parseInt(b.getAttribute('data-orig-idx'), 10);
                });
                cards.forEach(function(card) { grid.appendChild(card); });
            });
        }

        function filterProducts() {
            var selectedBrands = [];
            document.querySelectorAll('.brand-cb').forEach(function(cb) {
                if (cb.checked) selectedBrands.push(cb.value);
            });

            var selectedCats = [];
            document.querySelectorAll('.cat-cb').forEach(function(cb) {
                if (cb.checked) selectedCats.push(cb.value);
            });

            var priceRadio = document.querySelector('input[name="priceRange"]:checked');
            var priceRange = priceRadio ? priceRadio.value : 'all';

            var searchEl = document.getElementById('searchInput');
            var rawKw = searchEl ? searchEl.value.trim() : '';

            var visibleCount = 0;
            document.querySelectorAll('.brand-section').forEach(function(section) {
                var brand = section.getAttribute('data-brand');
                var brandMatch = rawKw ? true : selectedBrands.includes(brand);

                var cardsInSection = section.querySelectorAll('.product-card');
                var visibleInBrand = 0;

                cardsInSection.forEach(function(card) {
                    var catOk = selectedCats.length === 0 ? false : selectedCats.includes(getCardDeviceCategory(card));
                    var priceOk = cardMatchesPriceRange(getCardPriceNumber(card), priceRange);
                    var searchOk = rawKw ? cardMatchesSearch(card, rawKw) : true;

                    if (brandMatch && catOk && priceOk && searchOk) {
                        card.style.display = 'flex';
                        visibleInBrand++;
                        visibleCount++;
                    } else {
                        card.style.display = 'none';
                    }
                });

                section.style.display = (visibleInBrand > 0) ? 'flex' : 'none';
            });

            var cntEl = document.getElementById('productCount');
            if (cntEl) cntEl.innerText = visibleCount;
        }

        function resetFilters() {
            document.querySelectorAll('.brand-cb').forEach(function(cb) { cb.checked = true; });
            document.querySelectorAll('.cat-cb').forEach(function(cb) { cb.checked = true; });
            var allPrice = document.querySelector('input[name="priceRange"][value="all"]');
            if (allPrice) allPrice.checked = true;
            var sortEl = document.getElementById('sortSelect');
            if (sortEl) {
                sortEl.value = 'featured';
                sortProducts('featured');
            }
            var searchEl = document.getElementById('searchInput');
            if (searchEl) searchEl.value = '';
            document.querySelectorAll('.brand-nav-pill').forEach(function(p, idx) {
                if (idx === 0) p.classList.add('active'); else p.classList.remove('active');
            });
            filterProducts();
        }'''

    target_slice_re = re.compile(
        r"function filterProducts\(\)\s*\{[\s\S]*?function resetFilters\(\)\s*\{[\s\S]*?filterProducts\(\);\s*\}",
        re.MULTILINE,
    )
    if target_slice_re.search(content):
        content = target_slice_re.sub(lambda _: new_filter_block, content, count=1)
        print("Replaced filterProducts + resetFilters + added sortProducts!")
    else:
        print("ERROR: Could not replace filterProducts/resetFilters!")

    # Make searchFilter delegate to filterProducts() so category + price filters stay in sync
    old_search_filter_fn = re.compile(
        r"function searchFilter\(\)\s*\{[\s\S]*?document\.getElementById\('productCount'\)\.innerText = visibleCount;\s*\}",
        re.MULTILINE,
    )
    if old_search_filter_fn.search(content):
        content = old_search_filter_fn.sub(
            "function searchFilter() {\n            filterProducts();\n        }",
            content,
            count=1,
        )
        print("Unified searchFilter with filterProducts!")

    # Also update counts dynamically on DOMContentLoaded just in case new items are added later
    count_sync_hook = '''            // Tự đồng bộ chính xác tổng số thẻ sản phẩm và badge hãng
            var allCardsCount = document.querySelectorAll('.product-card').length;
            var pCnt = document.getElementById('productCount');
            if (pCnt) pCnt.innerText = allCardsCount;
            document.querySelectorAll('.brand-section').forEach(function(sec) {
                var b = sec.getAttribute('data-brand');
                var c = sec.querySelectorAll('.product-card').length;
                var badge = sec.querySelector('.brand-count-badge');
                if (badge) badge.innerText = c + ' sản phẩm';
                document.querySelectorAll('.brand-nav-pill').forEach(function(pill) {
                    var oc = pill.getAttribute('onclick') || '';
                    if (oc.includes("'all'")) {
                        pill.innerText = 'Tất cả (' + allCardsCount + ')';
                    } else if (oc.includes("'" + b + "'")) {
                        pill.innerText = pill.innerText.replace(/\\(\\d+\\)/, '(' + c + ')');
                    }
                });
            });'''

    if "Tự đồng bộ chính xác tổng số thẻ sản phẩm" not in content:
        content = content.replace(
            "updateWishlistBadges();",
            "updateWishlistBadges();\n" + count_sync_hook,
            1,
        )
        print("Added dynamic count sync hook on DOMContentLoaded!")

    with open(PROD_HTML, "w", encoding="utf-8") as f:
        f.write(content)
    shutil.copy2(PROD_HTML, NESTED_HTML)
    print("Synchronized products/index.html and products/products/index.html!")


def upgrade_frontend_page():
    with open(FRONT_HTML, "r", encoding="utf-8") as f:
        content = f.read()

    # 1. Add CSS for .card-actions, .btn-cart-mini, .btn-buy-now, and #homeToast
    extra_css = '''
        .card-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 0.55rem; margin-top: auto; }
        .btn-cart-mini { background: #ecfdf5; color: #059669; border: 1.5px solid #a7f3d0; padding: 0.65rem 0.5rem; border-radius: 10px; font-weight: 700; font-size: 0.85rem; cursor: pointer; transition: 0.2s; display: inline-flex; align-items: center; justify-content: center; gap: 4px; }
        .btn-cart-mini:hover { background: #d1fae5; border-color: #34d399; color: #047857; transform: translateY(-1px); }
        .btn-buy-now { background: var(--primary); color: white; border: none; padding: 0.65rem 0.5rem; border-radius: 10px; font-weight: 700; font-size: 0.85rem; cursor: pointer; transition: 0.2s; display: inline-flex; align-items: center; justify-content: center; gap: 4px; }
        .btn-buy-now:hover { background: var(--primary-hover); transform: translateY(-1px); }
        #homeToast { position: fixed; bottom: 24px; right: 24px; background: linear-gradient(135deg, #065f46, #059669); color: #fff; padding: 12px 18px; border-radius: 12px; font-weight: 700; font-size: 0.88rem; box-shadow: 0 12px 28px rgba(5, 150, 105, 0.35); z-index: 999999; display: none; align-items: center; gap: 8px; }
    '''
    if ".btn-cart-mini" not in content:
        content = content.replace(
            ".btn-add-cart:hover { background: var(--primary); color: white; border-color: var(--primary); }",
            ".btn-add-cart:hover { background: var(--primary); color: white; border-color: var(--primary); }" + extra_css,
            1,
        )
        print("Added quick cart button CSS to frontend/index.html!")

    # 2. Replace <a ... class="btn-add-cart">...</a> on product cards with 2-button quick cart actions
    action_buttons_html = '''<div class="card-actions">
                    <button type="button" class="btn-cart-mini" onclick="addToCartHome(this)">🛒 Thêm giỏ</button>
                    <button type="button" class="btn-buy-now" onclick="buyNowHome(this)">⚡ Mua ngay</button>
                </div>'''

    content, count_replaced = re.subn(
        r'<a href="/(?:products|checkout)/" class="btn-add-cart">[^<]*</a>',
        action_buttons_html,
        content,
    )
    print(f"Replaced {count_replaced} homepage product card CTAs with Thêm giỏ + Mua ngay!")

    # 3. Add toast element + addToCartHome / buyNowHome JS functions
    home_cart_js = '''
        function showHomeToast(msg) {
            var t = document.getElementById('homeToast');
            if (!t) {
                t = document.createElement('div');
                t.id = 'homeToast';
                document.body.appendChild(t);
            }
            t.innerHTML = '<span>✅</span><span>' + msg + '</span>';
            t.style.display = 'flex';
            clearTimeout(window.__homeToastTimer);
            window.__homeToastTimer = setTimeout(function() { t.style.display = 'none'; }, 2800);
        }

        function getHomeCart() {
            try {
                var raw = localStorage.getItem('cloudmart_cart');
                if (raw !== null) return JSON.parse(raw) || [];
            } catch (e) {}
            return [];
        }

        function saveHomeCart(cart) {
            localStorage.setItem('cloudmart_cart', JSON.stringify(cart));
            if (cart.length === 0) {
                localStorage.setItem('cloudmart_cart_user_cleared', 'true');
            } else {
                localStorage.removeItem('cloudmart_cart_user_cleared');
            }
            var totalQty = cart.reduce(function(acc, it) { return acc + (it.qty || 1); }, 0);
            document.querySelectorAll('.cart-badge').forEach(function(b) {
                b.innerText = totalQty;
                b.style.transform = 'scale(1.25)';
                setTimeout(function() { b.style.transform = 'scale(1)'; }, 200);
            });
        }

        function getHomeProductFromCard(btn) {
            var card = btn.closest('.product-card');
            if (!card) return null;
            var nameEl = card.querySelector('.product-name');
            var name = nameEl ? nameEl.innerText.trim() : 'Sản phẩm CloudMart';
            var priceEl = card.querySelector('.current-price');
            var price = priceEl ? (parseInt(priceEl.innerText.replace(/[^0-9]/g, ''), 10) || 10000000) : 10000000;
            var imgEl = card.querySelector('.product-img');
            var img = imgEl ? imgEl.getAttribute('src') : '/assets/macbook_pro_silver.jpg';
            var colorPill = card.querySelector('.variant-group[data-type="color"] .variant-pill.active');
            var color = colorPill ? colorPill.innerText.trim() : 'Tiêu chuẩn';
            var storagePill = card.querySelector('.variant-group[data-type="storage"] .variant-pill.active');
            var storage = storagePill ? storagePill.innerText.trim() : '';
            return {
                id: name.toLowerCase().replace(/[^a-z0-9]/g, '-') + '-' + color.toLowerCase().replace(/[^a-z0-9]/g, '-'),
                name: name,
                price: price,
                img: img,
                color: color,
                storage: storage,
                qty: 1
            };
        }

        function addToCartHome(btn) {
            var prod = getHomeProductFromCard(btn);
            if (!prod) return;
            var cart = getHomeCart();
            var existing = cart.find(function(item) {
                return item.name === prod.name && item.color === prod.color && (item.storage || '') === (prod.storage || '');
            });
            if (existing) {
                existing.qty = (existing.qty || 1) + 1;
            } else {
                cart.push(prod);
            }
            saveHomeCart(cart);
            showHomeToast('Đã thêm <strong>' + prod.name + '</strong>' + (prod.storage ? ' (' + prod.storage + ')' : '') + ' vào giỏ hàng!');
        }

        function buyNowHome(btn) {
            addToCartHome(btn);
            window.location.href = '/checkout/';
        }
'''

    if "function addToCartHome(" not in content:
        content = content.replace(
            "        function selectStorage(btn) {",
            home_cart_js + "\n        function selectStorage(btn) {",
            1,
        )
        print("Added addToCartHome & buyNowHome JS to frontend/index.html!")

    with open(FRONT_HTML, "w", encoding="utf-8") as f:
        f.write(content)
    print("Updated frontend/index.html!")


if __name__ == "__main__":
    upgrade_products_page()
    upgrade_frontend_page()
