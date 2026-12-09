import os
import re
import shutil

BASE_DIR = "/Users/huynhnhathoa/.gemini/antigravity/scratch/Teraform-web"
PROD_HTML = os.path.join(BASE_DIR, "demo_pages/products/index.html")
NESTED_HTML = os.path.join(BASE_DIR, "demo_pages/products/products/index.html")

with open(PROD_HTML, "r", encoding="utf-8") as f:
    content = f.read()

# 1. Add CSS for custom price inputs, quick price bar, and empty state
price_css = """
        .price-custom-row { display: flex; align-items: center; gap: 0.4rem; margin-top: 0.65rem; }
        .price-custom-input { width: 100%; padding: 0.42rem 0.55rem; border: 1.5px solid #cbd5e1; border-radius: 8px; font-size: 0.8rem; font-weight: 600; outline: none; min-width: 0; }
        .price-custom-input:focus { border-color: var(--primary); }
        .btn-price-apply { background: var(--primary); color: #fff; border: none; padding: 0.45rem 0.7rem; border-radius: 8px; font-weight: 700; font-size: 0.78rem; cursor: pointer; white-space: nowrap; }
        .btn-price-apply:hover { background: var(--primary-hover); }
        .price-count { margin-left: auto; font-size: 0.74rem; color: #64748b; font-weight: 600; background: #f1f5f9; padding: 1px 7px; border-radius: 999px; }
        .price-nav-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; background: #ffffff; border: 1px solid var(--border); border-radius: 14px; padding: 0.75rem 1.15rem; box-shadow: var(--shadow-sm); }
        .price-nav-pill { background: #f8fafc; color: #334155; border: 1.5px solid #e2e8f0; padding: 0.42rem 0.9rem; border-radius: 999px; font-size: 0.8rem; font-weight: 700; cursor: pointer; transition: 0.18s; }
        .price-nav-pill:hover { border-color: #10b981; color: #059669; background: #ecfdf5; }
        .price-nav-pill.active { background: linear-gradient(135deg, #10b981, #059669); color: #ffffff; border-color: #059669; box-shadow: 0 4px 12px rgba(16, 185, 129, 0.28); }
        .empty-filter-state { display: none; flex-direction: column; align-items: center; justify-content: center; text-align: center; background: #ffffff; border: 2px dashed #cbd5e1; border-radius: 18px; padding: 3rem 1.5rem; gap: 0.75rem; }
        #globalSortedGrid.hidden { display: none !important; }
"""

if ".price-custom-row" not in content:
    content = content.replace(
        ".sort-select { padding: 0.5rem 1rem;",
        price_css + "\n        .sort-select { padding: 0.5rem 1rem;",
        1,
    )
    print("Added CSS for price filter and empty state!")

# 2. Replace Khoảng Giá filter-group with enhanced preset + custom min/max inputs
old_price_group_re = re.compile(
    r'<div class="filter-group">\s*<div class="filter-group-title">Khoảng Giá</div>[\s\S]*?</div>',
    re.MULTILINE,
)

new_price_group = '''<div class="filter-group">
                <div class="filter-group-title">Khoảng Giá</div>
                <label class="filter-option"><input type="radio" name="priceRange" value="all" checked onchange="selectPricePreset('all')"> <span>Tất cả mức giá</span><span class="price-count" data-prange="all">124</span></label>
                <label class="filter-option"><input type="radio" name="priceRange" value="under10" onchange="selectPricePreset('under10')"> <span>Dưới 10 triệu</span><span class="price-count" data-prange="under10">0</span></label>
                <label class="filter-option"><input type="radio" name="priceRange" value="10to20" onchange="selectPricePreset('10to20')"> <span>Từ 10 - 20 triệu</span><span class="price-count" data-prange="10to20">0</span></label>
                <label class="filter-option"><input type="radio" name="priceRange" value="20to35" onchange="selectPricePreset('20to35')"> <span>Từ 20 - 35 triệu</span><span class="price-count" data-prange="20to35">0</span></label>
                <label class="filter-option"><input type="radio" name="priceRange" value="over35" onchange="selectPricePreset('over35')"> <span>Trên 35 triệu</span><span class="price-count" data-prange="over35">0</span></label>
                <div class="price-custom-row">
                    <input type="number" min="0" step="1" id="priceMinInput" class="price-custom-input" placeholder="Từ (tr)" onkeydown="if(event.key==='Enter') applyCustomPriceFilter()">
                    <span style="color:#94a3b8;font-weight:700;">–</span>
                    <input type="number" min="0" step="1" id="priceMaxInput" class="price-custom-input" placeholder="Đến (tr)" onkeydown="if(event.key==='Enter') applyCustomPriceFilter()">
                    <button type="button" class="btn-price-apply" onclick="applyCustomPriceFilter()">Lọc</button>
                </div>
            </div>'''

if old_price_group_re.search(content):
    content = old_price_group_re.sub(new_price_group, content, count=1)
    print("Replaced Khoảng Giá group with live counts + custom min/max inputs!")
else:
    print("ERROR: Could not find Khoảng Giá group!")

# 3. Insert Quick Price Nav Bar + #globalSortedGrid + #emptyFilterState after .brand-nav-bar
brand_nav_end = '''                    <button type="button" class="brand-nav-pill" onclick="selectBrandTab('Realme', this)">🟡 Celmi / Realme (11)</button>
                </div>
            </div>'''

quick_price_and_containers = brand_nav_end + '''

            <!-- Quick Price Navigation Bar -->
            <div class="price-nav-bar">
                <span class="brand-nav-label">💰 Lọc nhanh theo giá:</span>
                <button type="button" class="price-nav-pill active" data-prange="all" onclick="selectPricePreset('all')">Tất cả giá</button>
                <button type="button" class="price-nav-pill" data-prange="under10" onclick="selectPricePreset('under10')">Dưới 10 triệu</button>
                <button type="button" class="price-nav-pill" data-prange="10to20" onclick="selectPricePreset('10to20')">10 - 20 triệu</button>
                <button type="button" class="price-nav-pill" data-prange="20to35" onclick="selectPricePreset('20to35')">20 - 35 triệu</button>
                <button type="button" class="price-nav-pill" data-prange="over35" onclick="selectPricePreset('over35')">Trên 35 triệu</button>
            </div>

            <!-- Global Sorted Grid (used when sorting by price across ALL brands) -->
            <div id="globalSortedGrid" class="product-grid hidden"></div>

            <!-- Empty Filter State -->
            <div id="emptyFilterState" class="empty-filter-state">
                <div style="font-size: 2.8rem;">🔍</div>
                <h3 style="margin: 0; font-size: 1.15rem; color: #0f172a; font-weight: 800;">Không tìm thấy sản phẩm nào phù hợp</h3>
                <p style="margin: 0; font-size: 0.9rem; color: #64748b;">Thử nới rộng khoảng giá hoặc đặt lại bộ lọc để xem toàn bộ 124 sản phẩm chính hãng.</p>
                <button type="button" onclick="resetFilters()" style="margin-top: 0.5rem; background: var(--primary); color: #fff; border: none; padding: 0.7rem 1.4rem; border-radius: 10px; font-weight: 700; cursor: pointer;">🔄 Đặt lại bộ lọc</button>
            </div>'''

if 'id="globalSortedGrid"' not in content and brand_nav_end in content:
    content = content.replace(brand_nav_end, quick_price_and_containers, 1)
    print("Added Quick Price Bar, #globalSortedGrid, and #emptyFilterState!")
else:
    print("WARNING: brand_nav_end not matched or already added!")

# 4. Replace filtering/sorting JS engine cleanly
old_js_re = re.compile(
    r"function selectBrandTab\(brand, btn\)\s*\{[\s\S]*?function resetFilters\(\)\s*\{[\s\S]*?filterProducts\(\);\s*\}",
    re.MULTILINE,
)

new_js_engine = '''var __customPriceActive = false;
        var __customMinPrice = null;
        var __customMaxPrice = null;

        function initCardOriginIndexes() {
            document.querySelectorAll('.brand-section').forEach(function(section) {
                var brand = section.getAttribute('data-brand');
                var grid = section.querySelector('.product-grid');
                if (!grid) return;
                var cards = grid.querySelectorAll('.product-card');
                cards.forEach(function(card, idx) {
                    if (!card.hasAttribute('data-orig-brand')) {
                        card.setAttribute('data-orig-brand', brand);
                        card.setAttribute('data-orig-idx', String(idx));
                    }
                });
            });
        }

        function updatePriceBucketCounts() {
            var allCards = Array.prototype.slice.call(document.querySelectorAll('.product-card'));
            var counts = { all: allCards.length, under10: 0, '10to20': 0, '20to35': 0, over35: 0 };
            allCards.forEach(function(card) {
                var p = getCardPriceNumber(card);
                if (p < 10000000) counts.under10++;
                else if (p <= 20000000) counts['10to20']++;
                else if (p <= 35000000) counts['20to35']++;
                else counts.over35++;
            });
            document.querySelectorAll('.price-count[data-prange]').forEach(function(el) {
                var key = el.getAttribute('data-prange');
                if (counts[key] !== undefined) el.innerText = counts[key];
            });
        }

        function syncBrandTabPills(selectedBrands) {
            var allChecked = (selectedBrands.length === document.querySelectorAll('.brand-cb').length);
            document.querySelectorAll('.brand-nav-pill').forEach(function(pill) {
                var oc = pill.getAttribute('onclick') || '';
                if (allChecked) {
                    if (oc.includes("'all'")) pill.classList.add('active');
                    else pill.classList.remove('active');
                } else if (selectedBrands.length === 1 && oc.includes("'" + selectedBrands[0] + "'")) {
                    pill.classList.add('active');
                } else {
                    pill.classList.remove('active');
                }
            });
        }

        function selectBrandTab(brand, btn) {
            document.querySelectorAll('.brand-nav-pill').forEach(function(p) { p.classList.remove('active'); });
            if (btn) btn.classList.add('active');

            var checkboxes = document.querySelectorAll('.brand-cb');
            if (brand === 'all') {
                checkboxes.forEach(function(cb) { cb.checked = true; });
            } else {
                checkboxes.forEach(function(cb) {
                    cb.checked = (cb.value === brand);
                });
            }
            filterProducts();

            if (brand !== 'all') {
                var sortEl = document.getElementById('sortSelect');
                var targetSec = (sortEl && sortEl.value !== 'featured')
                    ? document.getElementById('globalSortedGrid')
                    : document.getElementById('brand-' + brand.toLowerCase());
                if (targetSec) {
                    targetSec.scrollIntoView({ behavior: 'smooth', block: 'start' });
                }
            }
        }

        function getCardPriceNumber(card) {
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
            if (__customPriceActive) {
                if (__customMinPrice !== null && price < __customMinPrice) return false;
                if (__customMaxPrice !== null && price > __customMaxPrice) return false;
                return true;
            }
            if (!rangeVal || rangeVal === 'all') return true;
            if (rangeVal === 'under10') return price < 10000000;
            if (rangeVal === '10to20') return price >= 10000000 && price <= 20000000;
            if (rangeVal === '20to35') return price > 20000000 && price <= 35000000;
            if (rangeVal === 'over35') return price > 35000000;
            // Backward compat if any caller passes old range names
            if (rangeVal === '10to25') return price >= 10000000 && price <= 25000000;
            if (rangeVal === '25to40') return price > 25000000 && price <= 40000000;
            if (rangeVal === 'over40') return price > 40000000;
            return true;
        }

        function selectPricePreset(rangeVal) {
            __customPriceActive = false;
            __customMinPrice = null;
            __customMaxPrice = null;
            var minInp = document.getElementById('priceMinInput');
            var maxInp = document.getElementById('priceMaxInput');
            if (minInp) minInp.value = '';
            if (maxInp) maxInp.value = '';

            var radio = document.querySelector('input[name="priceRange"][value="' + rangeVal + '"]');
            if (radio) radio.checked = true;

            document.querySelectorAll('.price-nav-pill').forEach(function(pill) {
                if (pill.getAttribute('data-prange') === rangeVal) pill.classList.add('active');
                else pill.classList.remove('active');
            });

            filterProducts();
        }

        function applyCustomPriceFilter() {
            var minInp = document.getElementById('priceMinInput');
            var maxInp = document.getElementById('priceMaxInput');
            var minVal = minInp && minInp.value.trim() !== '' ? parseFloat(minInp.value) : null;
            var maxVal = maxInp && maxInp.value.trim() !== '' ? parseFloat(maxInp.value) : null;

            if (minVal === null && maxVal === null) {
                selectPricePreset('all');
                return;
            }
            if (minVal !== null && maxVal !== null && minVal > maxVal) {
                var tmp = minVal;
                minVal = maxVal;
                maxVal = tmp;
                if (minInp) minInp.value = minVal;
                if (maxInp) maxInp.value = maxVal;
            }

            __customPriceActive = true;
            __customMinPrice = (minVal !== null && !isNaN(minVal)) ? minVal * 1000000 : null;
            __customMaxPrice = (maxVal !== null && !isNaN(maxVal)) ? maxVal * 1000000 : null;

            document.querySelectorAll('input[name="priceRange"]').forEach(function(r) { r.checked = false; });
            document.querySelectorAll('.price-nav-pill').forEach(function(p) { p.classList.remove('active'); });
            filterProducts();
        }

        function restoreCardsToBrandSections() {
            initCardOriginIndexes();
            var sectionsMap = {};
            document.querySelectorAll('.brand-section').forEach(function(sec) {
                var b = sec.getAttribute('data-brand');
                var g = sec.querySelector('.product-grid');
                if (b && g) sectionsMap[b] = g;
            });

            var allCards = Array.prototype.slice.call(document.querySelectorAll('.product-card'));
            allCards.sort(function(a, b) {
                return (parseInt(a.getAttribute('data-orig-idx') || '0', 10)) - (parseInt(b.getAttribute('data-orig-idx') || '0', 10));
            });

            allCards.forEach(function(card) {
                var b = card.getAttribute('data-orig-brand') || card.getAttribute('data-brand');
                if (sectionsMap[b] && card.parentElement !== sectionsMap[b]) {
                    sectionsMap[b].appendChild(card);
                }
            });
        }

        function sortProducts(mode) {
            filterProducts();
        }

        function filterProducts() {
            initCardOriginIndexes();

            var selectedBrands = [];
            document.querySelectorAll('.brand-cb').forEach(function(cb) {
                if (cb.checked) selectedBrands.push(cb.value);
            });
            syncBrandTabPills(selectedBrands);

            var selectedCats = [];
            document.querySelectorAll('.cat-cb').forEach(function(cb) {
                if (cb.checked) selectedCats.push(cb.value);
            });

            var priceRadio = document.querySelector('input[name="priceRange"]:checked');
            var priceRange = priceRadio ? priceRadio.value : 'all';

            var searchEl = document.getElementById('searchInput');
            var rawKw = searchEl ? searchEl.value.trim() : '';

            var sortEl = document.getElementById('sortSelect');
            var sortMode = sortEl ? sortEl.value : 'featured';

            var allCards = Array.prototype.slice.call(document.querySelectorAll('.product-card'));
            var matchingCards = [];
            var brandVisibleMap = {};
            var brandTotalMap = {};

            allCards.forEach(function(card) {
                var brand = card.getAttribute('data-orig-brand') || card.getAttribute('data-brand');
                brandTotalMap[brand] = (brandTotalMap[brand] || 0) + 1;

                var brandOk = selectedBrands.includes(brand);
                var catOk = selectedCats.length > 0 && selectedCats.includes(getCardDeviceCategory(card));
                var priceOk = cardMatchesPriceRange(getCardPriceNumber(card), priceRange);
                var searchOk = rawKw ? cardMatchesSearch(card, rawKw) : true;

                if (brandOk && catOk && priceOk && searchOk) {
                    card.style.display = 'flex';
                    matchingCards.push(card);
                    brandVisibleMap[brand] = (brandVisibleMap[brand] || 0) + 1;
                } else {
                    card.style.display = 'none';
                }
            });

            var sortedGrid = document.getElementById('globalSortedGrid');
            var emptyState = document.getElementById('emptyFilterState');

            if (sortMode === 'asc' || sortMode === 'desc') {
                // Global sort across ALL brands in #globalSortedGrid
                document.querySelectorAll('.brand-section').forEach(function(sec) {
                    sec.style.display = 'none';
                });
                matchingCards.sort(function(a, b) {
                    return (sortMode === 'desc')
                        ? (getCardPriceNumber(b) - getCardPriceNumber(a))
                        : (getCardPriceNumber(a) - getCardPriceNumber(b));
                });
                if (sortedGrid) {
                    sortedGrid.innerHTML = '';
                    matchingCards.forEach(function(card) {
                        sortedGrid.appendChild(card);
                    });
                    sortedGrid.classList.toggle('hidden', matchingCards.length === 0);
                }
            } else {
                if (sortedGrid) {
                    sortedGrid.classList.add('hidden');
                }
                restoreCardsToBrandSections();
                document.querySelectorAll('.brand-section').forEach(function(sec) {
                    var b = sec.getAttribute('data-brand');
                    var vis = brandVisibleMap[b] || 0;
                    var tot = brandTotalMap[b] || 0;
                    var badge = sec.querySelector('.brand-count-badge');
                    if (badge) {
                        badge.innerText = (vis === tot) ? (tot + ' sản phẩm') : (vis + ' / ' + tot + ' sản phẩm');
                    }
                    sec.style.display = (vis > 0) ? 'flex' : 'none';
                });
            }

            if (emptyState) {
                emptyState.style.display = matchingCards.length === 0 ? 'flex' : 'none';
            }

            var cntEl = document.getElementById('productCount');
            if (cntEl) cntEl.innerText = matchingCards.length;
        }

        function resetFilters() {
            __customPriceActive = false;
            __customMinPrice = null;
            __customMaxPrice = null;
            var minInp = document.getElementById('priceMinInput');
            var maxInp = document.getElementById('priceMaxInput');
            if (minInp) minInp.value = '';
            if (maxInp) maxInp.value = '';

            document.querySelectorAll('.brand-cb').forEach(function(cb) { cb.checked = true; });
            document.querySelectorAll('.cat-cb').forEach(function(cb) { cb.checked = true; });
            var allPrice = document.querySelector('input[name="priceRange"][value="all"]');
            if (allPrice) allPrice.checked = true;
            document.querySelectorAll('.price-nav-pill').forEach(function(pill) {
                if (pill.getAttribute('data-prange') === 'all') pill.classList.add('active');
                else pill.classList.remove('active');
            });

            var sortEl = document.getElementById('sortSelect');
            if (sortEl) sortEl.value = 'featured';

            var searchEl = document.getElementById('searchInput');
            if (searchEl) searchEl.value = '';

            document.querySelectorAll('.brand-nav-pill').forEach(function(p, idx) {
                if (idx === 0) p.classList.add('active'); else p.classList.remove('active');
            });

            filterProducts();
        }'''

if old_js_re.search(content):
    content = old_js_re.sub(lambda _: new_js_engine, content, count=1)
    print("Replaced filtering & global price sorting JS engine cleanly!")
else:
    print("ERROR: Could not match old_js_re!")

# 5. Call initCardOriginIndexes() and updatePriceBucketCounts() on DOMContentLoaded
if "updatePriceBucketCounts();" not in content:
    content = content.replace(
        "updateWishlistBadges();",
        "initCardOriginIndexes();\n            updatePriceBucketCounts();\n            updateWishlistBadges();",
        1,
    )
    print("Added initCardOriginIndexes + updatePriceBucketCounts on DOMContentLoaded!")

with open(PROD_HTML, "w", encoding="utf-8") as f:
    f.write(content)

shutil.copy2(PROD_HTML, NESTED_HTML)
print("Synced products/index.html and products/products/index.html!")
