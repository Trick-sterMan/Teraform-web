import os, re, shutil

BASE_DIR = '/Users/huynhnhathoa/.gemini/antigravity/scratch/Teraform-web'
PROD_HTML = os.path.join(BASE_DIR, 'demo_pages/products/index.html')
NESTED_HTML = os.path.join(BASE_DIR, 'demo_pages/products/products/index.html')
FRONT_HTML = os.path.join(BASE_DIR, 'demo_pages/frontend/index.html')

with open(PROD_HTML, 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Replace searchFilter and handleSearchInput so search NEVER leaks into card-promo or third-party component specs
old_search_filter_re = re.compile(
    r'function searchFilter\(\)\s*\{[\s\S]*?document\.getElementById\(\'productCount\'\)\.innerText = visibleCount;\s*\}',
    re.MULTILINE
)

new_search_filter = '''function normalizeSearchStr(str) {
            return (str || '').toLowerCase()
                .replace(/fold\\s*([0-9]+)/g, 'fold$1')
                .replace(/flip\\s*([0-9]+)/g, 'flip$1')
                .replace(/s\\s*([0-9]+)\\s*\\+/g, 's$1+')
                .replace(/s\\s*([0-9]+)\\s*plus/g, 's$1+')
                .replace(/s\\s*([0-9]+)/g, 's$1')
                .replace(/gt\\s*([0-9]+)/g, 'gt$1')
                .replace(/xm\\s*([0-9]+)/g, 'xm$1')
                .replace(/note\\s*([0-9]+)/g, 'note$1')
                .replace(/\\s+/g, ' ')
                .trim();
        }

        function cardMatchesSearch(card, rawKw) {
            var kw = normalizeSearchStr(rawKw);
            if (!kw) return true;
            var brand = card.getAttribute('data-brand') || '';
            var nameEl = card.querySelector('.product-name');
            var catEl = card.querySelector('.product-category');
            var name = nameEl ? nameEl.innerText : '';
            var cat = catEl ? catEl.innerText : '';
            var haystack = normalizeSearchStr(brand + ' ' + name + ' ' + cat);
            var tokens = kw.split(/\\s+/);
            for (var i = 0; i < tokens.length; i++) {
                if (tokens[i] && !haystack.includes(tokens[i])) {
                    return false;
                }
            }
            return true;
        }

        function searchFilter() {
            var rawKw = document.getElementById('searchInput').value.trim();
            if (!rawKw) {
                filterProducts();
                return;
            }
            var visibleCount = 0;

            document.querySelectorAll('.brand-section').forEach(function(section) {
                var cardsInSection = section.querySelectorAll('.product-card');
                var visibleInBrand = 0;

                cardsInSection.forEach(function(card) {
                    if (cardMatchesSearch(card, rawKw)) {
                        card.style.display = 'flex';
                        visibleInBrand++;
                        visibleCount++;
                    } else {
                        card.style.display = 'none';
                    }
                });

                if (visibleInBrand > 0) {
                    section.style.display = 'flex';
                } else {
                    section.style.display = 'none';
                }
            });

            document.getElementById('productCount').innerText = visibleCount;
        }'''

if old_search_filter_re.search(content):
    content = old_search_filter_re.sub(lambda _: new_search_filter, content, count=1)
    print('Updated searchFilter cleanly!')
else:
    print('ERROR: searchFilter not matched!')

old_handle_search_re = re.compile(
    r'function handleSearchInput\(input\)\s*\{[\s\S]*?drop\.innerHTML = html;\s*drop\.style\.display = \'block\';\s*\}',
    re.MULTILINE
)

new_handle_search = '''function handleSearchInput(input) {
            searchFilter();
            var rawKw = input.value.trim();
            var kw = normalizeSearchStr(rawKw);
            var drop = document.getElementById('searchDropdown');
            if (!kw) {
                drop.style.display = 'none';
                return;
            }

            var cards = document.querySelectorAll('.product-card');
            var matches = [];
            cards.forEach(function(card) {
                if (cardMatchesSearch(card, rawKw)) {
                    var nameEl = card.querySelector('.product-name');
                    var name = nameEl ? nameEl.innerText.trim() : '';
                    var priceEl = card.querySelector('.current-price');
                    var price = priceEl ? priceEl.innerText.trim() : '';
                    var imgEl = card.querySelector('.product-img');
                    var img = imgEl ? imgEl.getAttribute('src') : '';
                    var normName = normalizeSearchStr(name);
                    var rank = (normName === kw) ? 0 : (normName.startsWith(kw) ? 1 : (normName.includes(kw) ? 2 : 3));
                    matches.push({ name: name, price: price, img: img, card: card, rank: rank, len: name.length });
                }
            });

            matches.sort(function(a, b) {
                if (a.rank !== b.rank) return a.rank - b.rank;
                return a.len - b.len;
            });
            matches = matches.slice(0, 6);

            if (matches.length === 0) {
                drop.innerHTML = '<div style="padding: 12px 16px; font-size: 0.85rem; color: #64748b;">Không tìm thấy sản phẩm phù hợp với "' + rawKw.replace(/</g, '&lt;') + '"</div>';
                drop.style.display = 'block';
                return;
            }

            var html = '';
            matches.forEach(function(m) {
                html += '<div class="search-drop-item" onclick="selectSearchMatch(this)">' +
                    '<div class="search-drop-thumb"><img src="' + m.img + '" alt="' + m.name.replace(/"/g, '&quot;') + '"></div>' +
                    '<div class="search-drop-info">' +
                        '<div class="search-drop-title">' + m.name + '</div>' +
                        '<div class="search-drop-price">' + m.price + '</div>' +
                    '</div>' +
                    '<span style="font-size: 0.75rem; color: #059669; font-weight: 700;">Xem →</span>' +
                '</div>';
            });

            drop.innerHTML = html;
            drop.style.display = 'block';
        }'''

if old_handle_search_re.search(content):
    content = old_handle_search_re.sub(lambda _: new_handle_search, content, count=1)
    print('Updated handleSearchInput cleanly!')
else:
    print('ERROR: handleSearchInput not matched!')

# 2. Update DOMContentLoaded near updateWishlistBadges to also support ?brand=, ?q=, and ?ask=
old_dom_ready = '''document.addEventListener('DOMContentLoaded', function() {
            updateWishlistBadges();
            setupQuickViewAskPrice();
            setTimeout(populateChatDropdownAndCskhPriceTable, 300);
        });'''

new_dom_ready = '''document.addEventListener('DOMContentLoaded', function() {
            updateWishlistBadges();
            setupQuickViewAskPrice();
            setTimeout(populateChatDropdownAndCskhPriceTable, 300);

            var params = new URLSearchParams(window.location.search);
            var brandParam = params.get('brand');
            var qParam = params.get('q');
            var askParam = params.get('ask');

            if (brandParam) {
                var targetBrand = brandParam.trim().toLowerCase();
                var matchedPill = null;
                document.querySelectorAll('.brand-nav-pill').forEach(function(pill) {
                    var oc = (pill.getAttribute('onclick') || '').toLowerCase();
                    if (oc.includes("'" + targetBrand + "'")) matchedPill = pill;
                    pill.classList.remove('active');
                });
                if (matchedPill) matchedPill.classList.add('active');
                document.querySelectorAll('.brand-cb').forEach(function(cb) {
                    cb.checked = (cb.value.toLowerCase() === targetBrand);
                });
                filterProducts();
                var sec = document.getElementById('brand-' + targetBrand);
                if (sec) {
                    setTimeout(function() { sec.scrollIntoView({ behavior: 'smooth', block: 'start' }); }, 150);
                }
            } else if (qParam) {
                var sInput = document.getElementById('searchInput');
                if (sInput) {
                    sInput.value = qParam;
                    searchFilter();
                }
            }

            if (askParam) {
                setTimeout(function() {
                    var win = document.getElementById('chatWindow');
                    if (win && !win.classList.contains('active')) win.classList.add('active');
                    sendQuickChat(askParam);
                }, 250);
            }
        });'''

if old_dom_ready in content:
    content = content.replace(old_dom_ready, new_dom_ready)
    print('Added URL query params (?brand=, ?q=, ?ask=) handling!')
else:
    print('WARNING: old_dom_ready not found!')

# 3. Update chat header to add Clear Chat button and update consult/ask functions + strict resolver
old_chat_header = '<button type="button" class="chat-header-close" onclick="toggleChatWindow()">✕</button>'
new_chat_header = '''<div style="display:flex;align-items:center;gap:6px;">
                <button type="button" class="chat-header-close" onclick="clearChatHistory()" title="Xóa lịch sử chat" style="font-size:0.75rem;padding:4px 8px;width:auto;border-radius:8px;">🗑️ Mới</button>
                <button type="button" class="chat-header-close" onclick="toggleChatWindow()">✕</button>
            </div>'''
if old_chat_header in content and 'clearChatHistory' not in content:
    content = content.replace(old_chat_header, new_chat_header)
    print('Added clearChatHistory button to chat header!')

# Update handleChatSelectPrice to pass exact product name
content = content.replace(
    "generateBotReply('giá ' + val);",
    "generateBotReply('giá ' + val, val);"
)
# Update setupQuickViewAskPrice & askPriceInChat to pass exact product name
content = content.replace(
    "generateBotReply('giá ' + name);",
    "generateBotReply('giá ' + name, name);"
)

# Replace consultProduct + findExactProductMatch + generateBotReply block
start_idx = content.find('// Bấm nút Tư vấn chi tiết trên thẻ sản phẩm')
if start_idx == -1:
    start_idx = content.find('function consultProduct(')
end_idx = content.find('function setupQuickViewAskPrice()')

new_cskh_engine = '''// Làm mới khung chat
        function clearChatHistory() {
            var box = document.getElementById('chatMessages');
            if (!box) return;
            box.innerHTML = '<div class="chat-msg bot">' +
                '👋 Xin chào quý khách! Em là Trợ lý tư vấn sản phẩm CloudMart. Quý khách cần tìm hiểu mẫu nào, hãy nhập tên sản phẩm hoặc bấm nút <strong>"💬 Tư vấn chi tiết mẫu này"</strong> trên thẻ máy để em tư vấn đúng mẫu đó cho mình nhé!' +
                '<div class="chat-quick-pills">' +
                    '<span class="chat-pill" onclick="selectClarifiedProduct(\\'iPhone 18 Pro Max\\')">🍏 iPhone 18 Pro Max</span>' +
                    '<span class="chat-pill" onclick="selectClarifiedProduct(\\'Samsung Galaxy S25 Ultra 5G AI\\')">🌌 Galaxy S25 Ultra</span>' +
                    '<span class="chat-pill" onclick="sendQuickChat(\\'Chính sách bảo hành và 1 đổi 1\\')">🛡️ Bảo hành 1 đổi 1</span>' +
                    '<span class="chat-pill" onclick="sendQuickChat(\\'Hướng dẫn trả góp 0% qua thẻ\\')">💳 Trả góp 0%</span>' +
                '</div>' +
            '</div>';
        }

        // Bấm nút Tư vấn chi tiết trên thẻ sản phẩm
        function consultProduct(btn) {
            var card = btn.closest('.product-card');
            if (!card) return;
            var nameEl = card.querySelector('.product-name');
            var name = nameEl ? nameEl.innerText.trim() : '';
            if (!name) return;

            var win = document.getElementById('chatWindow');
            if (win && !win.classList.contains('active')) win.classList.add('active');

            appendUserMessage('Mình muốn tìm hiểu tư vấn chi tiết về mẫu ' + name);
            generateBotReply('tư vấn ' + name, name);
        }

        function selectClarifiedProduct(exactName) {
            appendUserMessage('Cho mình xem chi tiết mẫu ' + exactName);
            generateBotReply(exactName, exactName);
        }

        function resolveProductQuery(query, catalog, exactProductName) {
            if (!catalog || catalog.length === 0) return { mode: 'none' };

            // 0. Exact product bypass (từ nút "Tư vấn chi tiết mẫu này", dropdown, QuickView, hoặc pill chọn máy)
            if (exactProductName) {
                for (var k = 0; k < catalog.length; k++) {
                    if (catalog[k].name === exactProductName || catalog[k].name.toLowerCase() === exactProductName.toLowerCase()) {
                        return { mode: 'exact', product: catalog[k] };
                    }
                }
            }

            if (!query) return { mode: 'none' };
            var rawQ = query.trim();
            var lowerQ = rawQ.toLowerCase();

            for (var i = 0; i < catalog.length; i++) {
                if (rawQ === catalog[i].name || lowerQ === catalog[i].name.toLowerCase()) {
                    return { mode: 'exact', product: catalog[i] };
                }
            }

            // Làm sạch từ đệm tiếng Việt (có ranh giới từ rõ ràng)
            var fillerRe = /(^|\\s)(giá|bao nhiêu|báo giá|bao nhieu|cho hỏi|chi tiết|thông tin|tư vấn|giới thiệu|muốn biết|cần biết|hỏi về|cho xem|xem|thế nào|như thế nào|ra sao|bao tiền|tiền|của|về|này|giúp|nhé|nha|ạ|với|mua|đặt|mình|tôi|cho em|cho anh|cho chị|shop ơi|ad ơi|mẫu|sản phẩm|tìm hiểu|cần|muốn|thường)(?=\\s|$)/gi;
            var cleanQ = lowerQ;
            for (var pass = 0; pass < 3; pass++) {
                cleanQ = cleanQ.replace(fillerRe, ' ');
            }
            cleanQ = cleanQ.replace(/\\b(máy|chiếc|con)\\b(?=\\s+(iphone|samsung|galaxy|sony|dell|asus|oppo|huawei|realme|macbook|ipad|rog|xps|fold|flip))/gi, ' ');
            cleanQ = cleanQ.replace(/\\s+/g, ' ').trim();

            if (!cleanQ) return { mode: 'none' };

            for (var j = 0; j < catalog.length; j++) {
                if (cleanQ === catalog[j].name.toLowerCase()) {
                    return { mode: 'exact', product: catalog[j] };
                }
            }

            var normQ = normalizeSearchStr(cleanQ);

            // 1. Kiểm tra từ khóa mơ hồ / chung chung (VD: "max", "pro max", "pro", "ultra", "14", "12", "iphone", "samsung"...)
            var genericAmbiguous = [
                'max', 'pro max', 'promax', 'pro', 'ultra', 'plus', 'air', 'mini', 'fe', 'se', 'lite',
                'fold', 'flip', 'watch', 'buds', 'airpods', 'ipad', 'macbook', 'iphone', 'samsung',
                'galaxy', 'sony', 'dell', 'asus', 'oppo', 'huawei', 'realme', 'tai nghe', 'loa',
                'laptop', 'đồng hồ', 'máy tính bảng', 'điện thoại', 'màn hình',
                '18', '17', '16', '15', '14', '13', '12', '11', '25', '24', '23', '9', '8', '7', '6', '5'
            ];

            if (genericAmbiguous.indexOf(normQ) !== -1) {
                var candidates = catalog.filter(function(p) {
                    var identity = normalizeSearchStr(p.brand + ' ' + p.name + ' ' + (p.category || ''));
                    if (normQ === 'pro max' || normQ === 'promax') {
                        return identity.includes('pro max') || identity.includes('promax');
                    }
                    if (normQ.length <= 3 && /^[0-9]+$/.test(normQ)) {
                        return new RegExp('\\\\b' + normQ + '\\\\b').test(identity) || identity.includes('s' + normQ) || identity.includes('fold' + normQ) || identity.includes('flip' + normQ) || identity.includes('gt' + normQ);
                    }
                    var escaped = normQ.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&');
                    return new RegExp('(^|\\\\s|[^a-z0-9])' + escaped + '($|\\\\s|[^a-z0-9])').test(identity) || identity.includes(normQ);
                });
                if (candidates.length === 1) {
                    return { mode: 'exact', product: candidates[0] };
                }
                if (candidates.length > 1) {
                    return { mode: 'clarify', label: cleanQ, candidates: candidates.slice(0, 10) };
                }
            }

            // 2. Nhận diện hãng để cô lập 100%
            var targetBrand = null;
            if (normQ.includes('apple') || normQ.includes('iphone') || normQ.includes('macbook') || normQ.includes('ipad') || normQ.includes('airpods') || normQ.includes('imac')) {
                targetBrand = 'Apple';
            } else if (normQ.includes('samsung') || normQ.includes('galaxy') || normQ.includes('z fold') || normQ.includes('z flip') || normQ.includes('fold5') || normQ.includes('fold6') || normQ.includes('flip6')) {
                targetBrand = 'Samsung';
            } else if (normQ.includes('sony') || normQ.includes('playstation') || normQ.includes('ps5') || normQ.includes('xperia') || normQ.includes('dualsense') || normQ.includes('bravia')) {
                targetBrand = 'Sony';
            } else if (normQ.includes('dell') || normQ.includes('alienware') || normQ.includes('xps')) {
                targetBrand = 'Dell';
            } else if (normQ.includes('asus') || normQ.includes('rog') || normQ.includes('tuf') || normQ.includes('zenbook') || normQ.includes('zephyrus')) {
                targetBrand = 'ASUS';
            } else if (normQ.includes('oppo') || normQ.includes('reno') || normQ.includes('find x') || normQ.includes('find n')) {
                targetBrand = 'OPPO';
            } else if (normQ.includes('huawei') || normQ.includes('mate') || normQ.includes('pura') || normQ.includes('matepad')) {
                targetBrand = 'Huawei';
            } else if (normQ.includes('realme') || normQ.includes('celmi')) {
                targetBrand = 'Realme';
            }

            var subFamilies = [
                'pura', 'mate', 'xperia', 'playstation', 'ps5', 'dualsense',
                'reno', 'find', 'zenbook', 'zephyrus', 'tuf', 'rog phone', 'rog',
                'xps', 'alienware', 'latitude', 'inspiron',
                'macbook air', 'macbook pro', 'macbook', 'ipad', 'airpods', 'apple watch',
                'fold', 'flip', 'ring', 'tab', 'watch', 'buds'
            ];

            var hasProMax = normQ.includes('pro max') || normQ.includes('promax');
            var hasPro = !hasProMax && /\\bpro\\b/.test(normQ);
            var hasPlus = /\\bplus\\b/.test(normQ) || normQ.includes('+');
            var hasUltra = /\\bultra\\b/.test(normQ);
            var hasFE = /\\bfe\\b/.test(normQ);
            var hasSE = normQ.includes('special edition') || normQ.includes('fold se') || /\\bse\\b/.test(normQ);
            var hasAir = /\\bair\\b/.test(normQ);
            var hasFold = normQ.includes('fold') || normQ.includes('gập');

            var scored = [];

            catalog.forEach(function(prod) {
                if (targetBrand && prod.brand !== targetBrand) return;

                var t = prod.name.toLowerCase();
                var cat = (prod.category || '').toLowerCase();
                var normT = normalizeSearchStr(t);
                var score = 0;

                if (targetBrand && prod.brand === targetBrand) score += 1000;

                // Cô lập sub-family (Pura vs Mate, Reno vs Find, XPS vs Alienware, Fold vs S...)
                for (var s = 0; s < subFamilies.length; s++) {
                    var sf = subFamilies[s];
                    if (normQ.includes(sf)) {
                        if (normT.includes(sf) || normalizeSearchStr(cat).includes(sf)) score += 5000;
                        else score -= 8000;
                    }
                }

                if (normT.includes(normQ)) {
                    score += 4000 + normQ.length * 30;
                }

                // Kiểm tra số thế hệ
                var genNumbers = ['18', '17', '16', '15', '14', '13', '12', '11', '25', '24', '23', '9', '8', '7', '6', '5', '4', '3', '2', '1'];
                genNumbers.forEach(function(num) {
                    var re = new RegExp('\\\\b' + num + '\\\\b');
                    var inQ = re.test(normQ) || normQ.includes('s' + num) || normQ.includes('fold' + num) || normQ.includes('flip' + num) || normQ.includes('gt' + num) || normQ.includes('m' + num);
                    var inT = re.test(normT) || normT.includes('s' + num) || normT.includes('fold' + num) || normT.includes('flip' + num) || normT.includes('gt' + num) || normT.includes('m' + num);
                    if (inQ && inT) score += 3000;
                    else if (inQ && !inT) score -= 5000;
                });

                var tHasProMax = normT.includes('pro max') || normT.includes('promax');
                var tHasPro = !tHasProMax && /\\bpro\\b/.test(normT);
                var tHasPlus = /\\bplus\\b/.test(normT) || normT.includes('+');
                var tHasUltra = /\\bultra\\b/.test(normT);
                var tHasFE = /\\bfe\\b/.test(normT);
                var tHasSE = normT.includes('special edition') || /\\bse\\b/.test(normT);
                var tHasAir = /\\bair\\b/.test(normT);
                var tHasFold = normT.includes('fold');

                if (hasProMax) { score += tHasProMax ? 4500 : -6000; } else if (tHasProMax) { score -= 1800; }
                if (hasPro) { score += tHasPro ? 3500 : -4500; } else if (tHasPro) { score -= 1500; }
                if (hasUltra) { score += tHasUltra ? 4000 : -5000; } else if (tHasUltra) { score -= 2000; }
                if (hasPlus) { score += tHasPlus ? 4000 : -5000; } else if (tHasPlus) { score -= 2000; }
                if (hasFE) { score += tHasFE ? 4000 : -5000; } else if (tHasFE) { score -= 2000; }
                if (hasSE) { score += tHasSE ? 4500 : -4500; } else if (tHasSE) { score -= 1500; }
                if (hasAir) { score += tHasAir ? 4000 : -5000; } else if (tHasAir) { score -= 2000; }
                if (!hasFold && tHasFold) { score -= 1800; }

                // Danh mục thiết bị
                var isHeadphone = normQ.includes('tai nghe') || normQ.includes('headphone') || normQ.includes('earphone') || normQ.includes('buds') || normQ.includes('airpods') || normQ.includes('xm5');
                if (isHeadphone) {
                    if (t.includes('tai nghe') || t.includes('buds') || t.includes('airpods') || t.includes('xm5') || cat.includes('tai nghe')) score += 3000;
                    else score -= 4500;
                }

                var isLaptop = normQ.includes('laptop') || normQ.includes('macbook') || normQ.includes('xps') || normQ.includes('zenbook') || normQ.includes('tuf');
                if (isLaptop) {
                    if (t.includes('macbook') || t.includes('xps') || t.includes('zenbook') || t.includes('laptop') || cat.includes('laptop')) score += 3000;
                    else score -= 4500;
                }

                var isTablet = normQ.includes('ipad') || normQ.includes('máy tính bảng') || normQ.includes('tab') || normQ.includes('matepad');
                if (isTablet) {
                    if (t.includes('ipad') || t.includes('tab') || t.includes('matepad') || cat.includes('máy tính bảng') || cat.includes('tablet')) score += 3000;
                    else score -= 4500;
                }

                var isWatch = normQ.includes('đồng hồ') || normQ.includes('watch');
                if (isWatch) {
                    if (t.includes('watch') || cat.includes('đồng hồ')) score += 3000;
                    else score -= 4500;
                }

                // Token matching (chỉ khớp Brand + Name + Category, KHÔNG khớp specs/promo)
                var tokens = normQ.split(/\\s+/);
                tokens.forEach(function(tok) {
                    if (tok.length >= 2) {
                        if (normT.includes(tok)) score += 400 * tok.length;
                        else if (normalizeSearchStr(cat).includes(tok)) score += 150 * tok.length;
                    }
                });

                if (score > 100) {
                    scored.push({ prod: prod, score: score });
                }
            });

            if (scored.length === 0) return { mode: 'none' };
            scored.sort(function(a, b) { return b.score - a.score; });

            if (scored.length >= 2 && (scored[0].score - scored[1].score) <= 600) {
                var topTie = scored.filter(function(item) { return (scored[0].score - item.score) <= 600; }).slice(0, 8);
                return { mode: 'clarify', label: cleanQ, candidates: topTie.map(function(x) { return x.prod; }) };
            }

            return { mode: 'exact', product: scored[0].prod };
        }

        function generateBotReply(q, exactProductName) {
            var lower = (q || '').toLowerCase();
            var catalog = getCatalogProductsData();

            setTimeout(function() {
                // 1. Tìm sản phẩm theo yêu cầu
                var res = resolveProductQuery(q, catalog, exactProductName);

                if (res.mode === 'exact' && res.product) {
                    var replyText = 'Dạ em xin gửi tới quý khách thông tin giới thiệu và tư vấn chi tiết về đúng mẫu <strong>' + res.product.name + '</strong> chính hãng phân phối tại CloudMart ạ:';
                    replyText += createPriceCardHTML(res.product);
                    appendBotMessage(replyText);
                    return;
                }

                if (res.mode === 'clarify' && res.candidates && res.candidates.length > 0) {
                    var clarifyHtml = 'Dạ từ khóa <strong>"' + (res.label || q).replace(/</g, '&lt;') + '"</strong> có nhiều phiên bản khác nhau. Quý khách muốn tìm hiểu <strong>đúng mẫu nào</strong> dưới đây để em tư vấn riêng mẫu đó ạ?';
                    clarifyHtml += '<div class="chat-quick-pills" style="margin-top:8px;">';
                    res.candidates.forEach(function(item) {
                        var safeName = item.name.replace(/'/g, "\\\\'");
                        clarifyHtml += '<span class="chat-pill" onclick="selectClarifiedProduct(\\'' + safeName + '\\')">' + item.name + '</span>';
                    });
                    clarifyHtml += '</div>';
                    appendBotMessage(clarifyHtml);
                    return;
                }

                // 2. Các câu hỏi chính sách thông thường nếu khách không hỏi đích danh máy
                if (lower.includes('bảo hành') || lower.includes('1 đổi 1') || lower.includes('đổi trả')) {
                    appendBotMessage('🛡️ <strong>Chính sách Bảo Hành & 1 Đổi 1:</strong><br>• Cam kết 100% hàng phân phối chính hãng (VN/A, Samsung Vina, Sony, Dell, ASUS).<br>• Đổi mới 1-1 trong 30 ngày nếu phát sinh lỗi phần cứng.<br>• Bảo hành 12 - 24 tháng tại trung tâm ủy quyền toàn quốc, hỗ trợ miễn phí lấy máy tận nhà!<br><button type="button" onclick="openCskhModal()" style="background: #ecfdf5; border: 1px solid #059669; color: #059669; font-weight: 700; padding: 4px 8px; border-radius: 6px; cursor: pointer; margin-top: 4px;">Xem chi tiết chính sách</button>');
                } else if (lower.includes('trả góp') || lower.includes('thẻ tín dụng') || lower.includes('lãi suất')) {
                    appendBotMessage('💳 <strong>Chính sách Trả Góp 0%:</strong><br>• Áp dụng cho thẻ tín dụng liên kết hơn 25 ngân hàng (VCB, MB, Techcombank, VPBank...).<br>• Kỳ hạn linh hoạt 3, 6, 9, 12 tháng.<br>• Không cần chứng minh thu nhập, kích hoạt ngay tại trang Thanh toán!');
                } else if (lower.includes('giao hàng') || lower.includes('ship') || lower.includes('vận chuyển') || lower.includes('đồng kiểm')) {
                    appendBotMessage('🚚 <strong>Chính sách Giao Hàng & Đồng Kiểm:</strong><br>• Giao siêu tốc trong 2H tại nội thành TP.HCM & Hà Nội.<br>• Khách hàng được <strong>mở hộp đồng kiểm</strong> tem seal máy và phụ kiện trước khi thanh toán.<br>• Miễn phí giao hàng toàn quốc!');
                } else if (lower.includes('vietqr') || lower.includes('giảm 500k') || lower.includes('voucher') || lower.includes('khuyến mãi')) {
                    appendBotMessage('⚡ <strong>Ưu đãi VietQR 24/7:</strong><br>• Giảm ngay 500.000₫ khi quét mã VietQR Napas 247 qua App ngân hàng.<br>• Nhập mã voucher <code>CLOUDMART10</code> tại trang thanh toán để được giảm thêm 1.500.000₫!');
                } else {
                    appendBotMessage('Dạ em chưa tìm thấy mẫu sản phẩm khớp chính xác với yêu cầu trên ạ. Quý khách vui lòng nhập tên đầy đủ của sản phẩm (ví dụ: <em>iPhone 18 Pro Max, Samsung S24 Ultra, Z Fold5, MacBook Pro 16...</em>) hoặc bấm nút <strong>"💬 Tư vấn chi tiết mẫu này"</strong> ngay trên thẻ máy để em tư vấn đúng mẫu đó cho quý khách nhé!');
                }
            }, 250);
        }'''

if start_idx != -1 and end_idx != -1:
    content = content[:start_idx] + new_cskh_engine + '\n\n        ' + content[end_idx:]
    print('Updated CSKH matching engine cleanly!')
else:
    print('ERROR: Could not locate consultProduct / setupQuickViewAskPrice bounds!')

with open(PROD_HTML, 'w', encoding='utf-8') as f:
    f.write(content)

shutil.copy2(PROD_HTML, NESTED_HTML)
print('Synchronized products/index.html and products/products/index.html!')

# 4. Update frontend/index.html search bar + count
if os.path.exists(FRONT_HTML):
    with open(FRONT_HTML, 'r', encoding='utf-8') as f:
        f_content = f.read()

    f_content = f_content.replace('Tra cứu đúng 114 sản phẩm', 'Tra cứu đúng 124 sản phẩm')
    old_f_search = '<input type="text" class="search-input" placeholder="Tìm kiếm iPhone 16, MacBook Pro M3, phụ kiện chính hãng...">'
    new_f_search = '<input type="text" class="search-input" id="homeSearchInput" placeholder="Tìm kiếm iPhone 16, MacBook Pro M3, phụ kiện chính hãng..." onkeydown="if(event.key===\'Enter\'){ var v=this.value.trim(); if(v) window.location.href=\'/products/?q=\'+encodeURIComponent(v); }">'
    if old_f_search in f_content:
        f_content = f_content.replace(old_f_search, new_f_search)
        print('Wired up homepage search bar!')

    with open(FRONT_HTML, 'w', encoding='utf-8') as f:
        f.write(f_content)
    print('Updated frontend/index.html!')
