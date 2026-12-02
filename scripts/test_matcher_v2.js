// Strict product search & CSKH matching prototype

function normalizeText(str) {
    return (str || '').toLowerCase()
        .replace(/fold\s*([0-9]+)/g, 'fold$1')
        .replace(/flip\s*([0-9]+)/g, 'flip$1')
        .replace(/s\s*([0-9]+)\s*\+/g, 's$1+')
        .replace(/s\s*([0-9]+)\s*plus/g, 's$1+')
        .replace(/s\s*([0-9]+)/g, 's$1')
        .replace(/gt\s*([0-9]+)/g, 'gt$1')
        .replace(/xm\s*([0-9]+)/g, 'xm$1')
        .replace(/note\s*([0-9]+)/g, 'note$1')
        .replace(/\s+/g, ' ')
        .trim();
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
    var fillerRe = /(^|\s)(giá|bao nhiêu|báo giá|bao nhieu|cho hỏi|chi tiết|thông tin|tư vấn|giới thiệu|muốn biết|cần biết|hỏi về|cho xem|xem|thế nào|như thế nào|ra sao|bao tiền|tiền|của|về|này|giúp|nhé|nha|ạ|với|mua|đặt|mình|tôi|cho em|cho anh|cho chị|shop ơi|ad ơi|mẫu|sản phẩm|tìm hiểu|cần|muốn|thường)(?=\s|$)/gi;
    var cleanQ = lowerQ;
    for (var pass = 0; pass < 3; pass++) {
        cleanQ = cleanQ.replace(fillerRe, ' ');
    }
    cleanQ = cleanQ.replace(/\b(máy|chiếc|con)\b(?=\s+(iphone|samsung|galaxy|sony|dell|asus|oppo|huawei|realme|macbook|ipad|rog|xps|fold|flip))/gi, ' ');
    cleanQ = cleanQ.replace(/\s+/g, ' ').trim();

    if (!cleanQ) return { mode: 'none' };

    for (var j = 0; j < catalog.length; j++) {
        if (cleanQ === catalog[j].name.toLowerCase()) {
            return { mode: 'exact', product: catalog[j] };
        }
    }

    var normQ = normalizeText(cleanQ);

    // 1. Kiểm tra từ khóa mơ hồ / chung chung (VD: "max", "pro max", "pro", "ultra", "14", "12", "iphone", "samsung"...)
    var genericAmbiguous = new Set([
        'max', 'pro max', 'promax', 'pro', 'ultra', 'plus', 'air', 'mini', 'fe', 'se', 'lite',
        'fold', 'flip', 'watch', 'buds', 'airpods', 'ipad', 'macbook', 'iphone', 'samsung',
        'galaxy', 'sony', 'dell', 'asus', 'oppo', 'huawei', 'realme', 'tai nghe', 'loa',
        'laptop', 'đồng hồ', 'máy tính bảng', 'điện thoại', 'màn hình',
        '18', '17', '16', '15', '14', '13', '12', '11', '25', '24', '23', '9', '8', '7', '6', '5'
    ]);

    if (genericAmbiguous.has(normQ)) {
        var candidates = catalog.filter(function(p) {
            var identity = normalizeText(p.brand + ' ' + p.name + ' ' + (p.category || ''));
            if (normQ === 'pro max' || normQ === 'promax') {
                return identity.includes('pro max') || identity.includes('promax');
            }
            if (normQ.length <= 3 && /^[0-9]+$/.test(normQ)) {
                return new RegExp('\\b' + normQ + '\\b').test(identity) || identity.includes('s' + normQ) || identity.includes('fold' + normQ) || identity.includes('flip' + normQ) || identity.includes('gt' + normQ);
            }
            return new RegExp('(^|\\s|[^a-z0-9])' + normQ.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '($|\\s|[^a-z0-9])').test(identity) || identity.includes(normQ);
        });
        if (candidates.length === 1) {
            return { mode: 'exact', product: candidates[0] };
        }
        if (candidates.length > 1) {
            return { mode: 'clarify', label: cleanQ, candidates: candidates.slice(0, 8) };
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
    var hasPro = !hasProMax && /\bpro\b/.test(normQ);
    var hasPlus = /\bplus\b/.test(normQ) || normQ.includes('+');
    var hasUltra = /\bultra\b/.test(normQ);
    var hasFE = /\bfe\b/.test(normQ);
    var hasSE = normQ.includes('special edition') || normQ.includes('fold se') || /\bse\b/.test(normQ);
    var hasAir = /\bair\b/.test(normQ);

    var scored = [];

    catalog.forEach(function(prod) {
        if (targetBrand && prod.brand !== targetBrand) return;

        var t = prod.name.toLowerCase();
        var cat = (prod.category || '').toLowerCase();
        var normT = normalizeText(t);
        var score = 0;

        if (targetBrand && prod.brand === targetBrand) score += 1000;

        // Cô lập sub-family (Pura vs Mate, Reno vs Find, XPS vs Alienware, Fold vs S...)
        for (var s = 0; s < subFamilies.length; s++) {
            var sf = subFamilies[s];
            if (normQ.includes(sf)) {
                if (normT.includes(sf) || normalizeText(cat).includes(sf)) score += 5000;
                else score -= 8000;
            }
        }

        if (normT.includes(normQ)) {
            score += 4000 + normQ.length * 30;
        }

        // Kiểm tra số thế hệ
        var genNumbers = ['18', '17', '16', '15', '14', '13', '12', '11', '25', '24', '23', '9', '8', '7', '6', '5', '4', '3', '2', '1'];
        genNumbers.forEach(function(num) {
            var re = new RegExp('\\b' + num + '\\b');
            var inQ = re.test(normQ) || normQ.includes('s' + num) || normQ.includes('fold' + num) || normQ.includes('flip' + num) || normQ.includes('gt' + num) || normQ.includes('m' + num);
            var inT = re.test(normT) || normT.includes('s' + num) || normT.includes('fold' + num) || normT.includes('flip' + num) || normT.includes('gt' + num) || normT.includes('m' + num);
            if (inQ && inT) score += 3000;
            else if (inQ && !inT) score -= 5000;
        });

        var tHasProMax = normT.includes('pro max') || normT.includes('promax');
        var tHasPro = !tHasProMax && /\bpro\b/.test(normT);
        var tHasPlus = /\bplus\b/.test(normT) || normT.includes('+');
        var tHasUltra = /\bultra\b/.test(normT);
        var tHasFE = /\bfe\b/.test(normT);
        var tHasSE = normT.includes('special edition') || /\bse\b/.test(normT);
        var tHasAir = /\bair\b/.test(normT);

        if (hasProMax) { score += tHasProMax ? 4500 : -6000; } else if (tHasProMax) { score -= 1800; }
        if (hasPro) { score += tHasPro ? 3500 : -4500; } else if (tHasPro) { score -= 1500; }
        if (hasUltra) { score += tHasUltra ? 4000 : -5000; } else if (tHasUltra) { score -= 2000; }
        if (hasPlus) { score += tHasPlus ? 4000 : -5000; } else if (tHasPlus) { score -= 2000; }
        if (hasFE) { score += tHasFE ? 4000 : -5000; } else if (tHasFE) { score -= 2000; }
        if (hasSE) { score += tHasSE ? 4500 : -4500; } else if (tHasSE) { score -= 1500; }
        if (hasAir) { score += tHasAir ? 4000 : -5000; } else if (tHasAir) { score -= 2000; }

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

        // Token matching (chỉ khớp Brand + Name + Category, KHÔNG khớp specs/promo để tránh nhiễm chéo!)
        var tokens = normQ.split(/\s+/);
        tokens.forEach(function(tok) {
            if (tok.length >= 2) {
                if (normT.includes(tok)) score += 400 * tok.length;
                else if (normalizeText(cat).includes(tok)) score += 150 * tok.length;
            }
        });

        if (score > 100) {
            scored.push({ prod: prod, score: score });
        }
    });

    if (scored.length === 0) return { mode: 'none' };
    scored.sort(function(a, b) { return b.score - a.score; });

    // Nếu 2 ứng viên đầu điểm bằng nhau hoặc suýt soát trong khi người dùng không gõ đủ hậu tố (VD: "iphone 18" -> có 18 Pro Max & 18 Fold Duo), hỏi xác nhận cho chắc chắn!
    if (scored.length >= 2 && (scored[0].score - scored[1].score) <= 600) {
        var topTie = scored.filter(function(item) { return (scored[0].score - item.score) <= 600; }).slice(0, 6);
        return { mode: 'clarify', label: cleanQ, candidates: topTie.map(function(x) { return x.prod; }) };
    }

    return { mode: 'exact', product: scored[0].prod };
}
