#!/usr/bin/env python3
"""
==============================================================================
CÔNG CỤ GIẢ LẬP TẤN CÔNG ĐỒNG LOẠT (1 LƯỢT ĐẠT MAX NGƯỜI)
==============================================================================
Tách riêng hoàn toàn khỏi `ha_test.py monitor` để:
- Bình thường khi bật monitor hoặc Cloud Console, số người KHÔNG bị tự nhảy.
- Chỉ khi chạy file này, hệ thống mới bắn 1 lượt đồng loạt đủ/vượt ngưỡng tối đa
  (mặc định 20 người cùng lúc -> 10/10 Web Chính + 10 người tràn sang Support).

Cách dùng:
  Windows (cùng máy):        py scripts\attack_max.py
  Windows (tùy chỉnh số):    py scripts\attack_max.py 30
  Windows (từ Máy 2):        py scripts\attack_max.py --host 10.151.171.166
  macOS:                     python3 scripts/attack_max.py [--host IP]
==============================================================================
"""

import argparse
import json
import ssl
import sys
import threading
import time
import urllib.request


def make_ssl_context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def run_burst_attack(host="localhost", port=7443, users=20):
    base_url = f"https://{host}:{port}"
    ctx = make_ssl_context()
    counts = {}
    errors = 0
    latencies = []
    lock = threading.Lock()
    batch_id = int(time.time() * 1000)

    print("=" * 68)
    print(f"⚡ ĐANG BẮN GIẢ LẬP 1 LƯỢT {users} NGƯỜI DÙNG ĐỒNG THỜI")
    print(f"🎯 Mục tiêu: {base_url}/")
    print("=" * 68)

    def send_user(idx):
        nonlocal errors
        uid = f"attack-{batch_id}-{idx}"
        req = urllib.request.Request(
            f"{base_url}/",
            headers={
                "X-Test-User": uid,
                "User-Agent": f"CloudMart-LoadBurst/{idx}",
            },
        )
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=5) as resp:
                resp.read()
                ms = int((time.time() - t0) * 1000)
                node = resp.headers.get("X-LB-Node", resp.headers.get("X-Served-By", "unknown"))
                with lock:
                    counts[node] = counts.get(node, 0) + 1
                    latencies.append(ms)
        except Exception:
            with lock:
                errors += 1

    threads = [threading.Thread(target=send_user, args=(i + 1,)) for i in range(users)]
    t_start = time.time()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.time() - t_start

    total_ok = sum(counts.values())
    print(f"\n📊 KẾT QUẢ BẮN 1 LƯỢT ({elapsed:.2f}s):")
    print(f"   • Thành công: {total_ok}/{users} | Thất bại: {errors}")
    if latencies:
        print(f"   • Độ trễ trung bình: {round(sum(latencies) / len(latencies))} ms")
    print("\n🔀 PHÂN PHỐI LƯU LƯỢNG QUA LOAD BALANCER:")
    for node, cnt in sorted(counts.items()):
        pct = round(cnt / max(total_ok, 1) * 100)
        print(f"   • {node:<24}: {cnt:>3} người ({pct}%)")

    # Đọc trạng thái mới nhất từ /lb-stats
    try:
        with urllib.request.urlopen(f"{base_url}/lb-stats", context=ctx, timeout=3) as r:
            stats = json.loads(r.read().decode("utf-8"))
        m_u = stats.get("main_users", 0)
        m_max = stats.get("main_max_users", 10)
        s_u = stats.get("support_users", 0)
        print("-" * 68)
        print(f"🚨 TRẠNG THÁI WEB CHÍNH: {m_u}/{m_max} NGƯỜI | WEB SUPPORT: {s_u} NGƯỜI")
        if m_u >= m_max:
            print("🔥 ĐÃ ĐẠT NGƯỠNG TỐI ĐA! Thanh đỏ & 2 link Support đã bật trên web:")
            print(f"   👉 Cổng Hỗ Trợ 1: https://{host}:9443/")
            print(f"   👉 Cổng Hỗ Trợ 2: https://{host}:9444/")
    except Exception:
        pass
    print("=" * 68)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Giả lập tấn công 1 lượt đạt max người trên CloudMart LB")
    parser.add_argument("users", nargs="?", type=int, default=20, help="Số lượng người gửi 1 lượt (mặc định: 20)")
    parser.add_argument("--host", default="localhost", help="IP máy chạy Load Balancer (mặc định: localhost)")
    parser.add_argument("--port", type=int, default=7443, help="Cổng Load Balancer (mặc định: 7443)")
    args = parser.parse_args()

    run_burst_attack(host=args.host, port=args.port, users=args.users)
