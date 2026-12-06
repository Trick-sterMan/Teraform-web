#!/usr/bin/env python3
"""
==============================================================================
CLOUDMART — BỘ GIẢ LẬP HẠ TẦNG MẠNG LÕI & MÔI TRƯỜNG CLOUD (CORE INFRA EMULATOR)
Phụ trách: Phạm Đinh Gia Bảo (Thành viên 1)
Đề tài: Cân bằng tải dựa trên nội dung HTTPS với Terraform
==============================================================================
Chạy 100% không cần tài khoản AWS, không cần thẻ Visa, không cần Docker:
1. Đọc & phân tích trực tiếp cấu hình từ main.tf, targets.tf, security.tf, ha.tf.
2. Giả lập quy trình cấp phát hạ tầng AWS (VPC, Subnets Multi-AZ, IGW,
   Route Table, Security Groups, ALB, Target Groups, EC2).
3. Mở Cloud Network Console trên cổng 8090 (bind 0.0.0.0) để cả nhóm (Windows,
   macOS, điện thoại cùng Wi-Fi) truy cập và kiểm thử Firewall / Routing trực quan.

Cách chạy:
  Windows: py scripts\run_cloud_emulator.py
  macOS:   python3 scripts/run_cloud_emulator.py
  CLI giả lập apply: py scripts\run_cloud_emulator.py --apply
  Kiểm tra nhanh:    py scripts\run_cloud_emulator.py --check
==============================================================================
"""

import argparse
import http.server
import json
import os
import re
import socket
import socketserver
import ssl
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATE_FILE = BASE_DIR / "scripts" / "ssl" / "cloud_emulation_state.json"
CONSOLE_PORT = 8090


def get_lan_ip():
    """Tìm địa chỉ IPv4 mạng LAN để các máy Windows/Mac khác cùng Wi-Fi kết nối."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.5)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


def read_tf_text(filename):
    path = BASE_DIR / filename
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="ignore")


def parse_terraform_topology():
    """Phân tích thông số mạng lõi thực tế từ các file .tf trong dự án."""
    main_tf = read_tf_text("main.tf")
    targets_tf = read_tf_text("targets.tf")
    security_tf = read_tf_text("security.tf")
    ha_tf = read_tf_text("ha.tf")

    def find_first(pattern, text, default):
        m = re.search(pattern, text)
        return m.group(1) if m else default

    vpc_cidr = find_first(r'resource\s+"aws_vpc"\s+"main"[\s\S]*?cidr_block\s*=\s*"([^"]+)"', main_tf, "10.0.0.0/16")
    sub1_cidr = find_first(r'resource\s+"aws_subnet"\s+"public_1"[\s\S]*?cidr_block\s*=\s*"([^"]+)"', main_tf, "10.0.1.0/24")
    sub1_az = find_first(r'resource\s+"aws_subnet"\s+"public_1"[\s\S]*?availability_zone\s*=\s*"([^"]+)"', main_tf, "ap-southeast-1a")
    sub2_cidr = find_first(r'resource\s+"aws_subnet"\s+"public_2"[\s\S]*?cidr_block\s*=\s*"([^"]+)"', main_tf, "10.0.2.0/24")
    sub2_az = find_first(r'resource\s+"aws_subnet"\s+"public_2"[\s\S]*?availability_zone\s*=\s*"([^"]+)"', main_tf, "ap-southeast-1b")
    alb_name = find_first(r'resource\s+"aws_lb"\s+"ecommerce_lb"[\s\S]*?name\s*=\s*"([^"]+)"', main_tf, "ecommerce-content-lb")
    ssl_policy = find_first(r'ssl_policy\s*=\s*"([^"]+)"', security_tf, "ELBSecurityPolicy-TLS13-1-2-2021-06")
    ha_enabled = "aws_lb" in ha_tf and "backup_lb" in ha_tf

    return {
        "region": "ap-southeast-1 (Singapore)",
        "vpc": {
            "id": "vpc-0a1b2c3d4e5f00001",
            "name": "ecommerce-vpc",
            "cidr": vpc_cidr,
        },
        "igw": {
            "id": "igw-0a1b2c3d4e5f00002",
            "name": "ecommerce-igw",
            "route": "0.0.0.0/0 -> igw",
        },
        "subnets": [
            {"id": "subnet-01a", "name": "ecommerce-public-subnet-1", "cidr": sub1_cidr, "az": sub1_az},
            {"id": "subnet-02b", "name": "ecommerce-public-subnet-2", "cidr": sub2_cidr, "az": sub2_az},
        ],
        "security_groups": [
            {
                "id": "sg-lb-001",
                "name": "ecommerce-lb-sg",
                "ingress": ["TCP 80 (0.0.0.0/0)", "TCP 443 (0.0.0.0/0)"],
                "egress": ["ALL (0.0.0.0/0)"],
            },
            {
                "id": "sg-backend-002",
                "name": "ecommerce-backend-sg",
                "ingress": ["TCP 80 (Chỉ từ ecommerce-lb-sg)"],
                "egress": ["ALL (0.0.0.0/0)"],
            },
        ],
        "alb": {
            "name": alb_name,
            "dns": f"{alb_name}-local-emulation.ap-southeast-1.elb.amazonaws.com",
            "listeners": ["HTTP :80 -> Redirect 301 sang HTTPS :443", f"HTTPS :443 ({ssl_policy})"],
            "rules": [
                {"priority": 10, "paths": ["/products", "/products/*"], "target": "tg-products"},
                {"priority": 20, "paths": ["/checkout", "/checkout/*"], "target": "tg-checkout"},
                {"priority": "Default", "paths": ["/"], "target": "tg-frontend"},
            ],
        },
        "ec2_instances": [
            {"name": "ecommerce-frontend-server", "role": "Frontend (Trang chủ)", "subnet": sub1_az, "private_ip": "10.0.1.11", "tg": "tg-frontend", "local_port": 8443},
            {"name": "ecommerce-products-server", "role": "Products (Sản phẩm)", "subnet": sub1_az, "private_ip": "10.0.1.12", "tg": "tg-products", "local_port": 8443},
            {"name": "ecommerce-checkout-server", "role": "Checkout (Thanh toán)", "subnet": sub2_az, "private_ip": "10.0.2.21", "tg": "tg-checkout", "local_port": 8443},
            {"name": "ecommerce-backup-server", "role": "HA Backup Server", "subnet": sub2_az, "private_ip": "10.0.2.22", "tg": "tg-backup-ha", "local_port": 9443, "ha": ha_enabled},
        ],
        "has_targets": "tg_frontend" in targets_tf and "tg_products" in targets_tf and "tg_checkout" in targets_tf,
        "has_ha": ha_enabled,
    }


def evaluate_packet(source, destination, port, path):
    """Mô phỏng luật Security Group, Route Table và ALB Path-based Routing từ Terraform."""
    port = int(port)
    path = path.strip() or "/"
    if not path.startswith("/"):
        path = "/" + path

    # Kiểm tra tường lửa Security Group
    if destination == "ec2":
        if source == "internet":
            return {
                "allowed": False,
                "action": "DENY (Chặn bởi ecommerce-backend-sg)",
                "reason": "Security Group backend_sg chỉ cho phép TCP cổng 80 từ ecommerce-lb-sg, chặn mọi truy cập trực tiếp từ Internet (0.0.0.0/0).",
                "target_group": "N/A",
            }
        if source == "alb" and port == 80:
            tg = "tg-frontend (10.0.1.11)"
            if path == "/products" or path.startswith("/products/"):
                tg = "tg-products (10.0.1.12)"
            elif path == "/checkout" or path.startswith("/checkout/"):
                tg = "tg-checkout (10.0.2.21)"
            return {
                "allowed": True,
                "action": "ALLOW (Hợp lệ qua nội bộ VPC)",
                "reason": "ALB (ecommerce-lb-sg) được phép gửi HTTP cổng 80 tới Backend EC2.",
                "target_group": tg,
            }
        return {
            "allowed": False,
            "action": f"DENY (Port {port} không được mở)",
            "reason": "Backend EC2 chỉ mở duy nhất cổng 80 cho lưu lượng từ ALB.",
            "target_group": "N/A",
        }

    # Đích là ALB
    if destination == "alb":
        if port == 80:
            return {
                "allowed": True,
                "action": "ALLOW -> HTTP 301 REDIRECT sang HTTPS :443",
                "reason": "ecommerce-lb-sg mở cổng 80; Listener Rule Priority 1 (security.tf) ép chuyển hướng sang HTTPS.",
                "target_group": "Redirect -> https://<ALB>:443" + path,
            }
        if port == 443:
            if path == "/products" or path.startswith("/products/"):
                tg = "tg-products -> EC2 10.0.1.12 (AZ 1a)"
                rule = "Priority 10 (/products, /products/*)"
            elif path == "/checkout" or path.startswith("/checkout/"):
                tg = "tg-checkout -> EC2 10.0.2.21 (AZ 1b)"
                rule = "Priority 20 (/checkout, /checkout/*)"
            else:
                tg = "tg-frontend -> EC2 10.0.1.11 (AZ 1a)"
                rule = "Default Action (/)"
            return {
                "allowed": True,
                "action": f"ALLOW HTTPS TLS 1.3 -> {rule}",
                "reason": "ecommerce-lb-sg mở cổng 443; ALB giải mã SSL ACM và định tuyến theo đường dẫn.",
                "target_group": tg,
            }
        return {
            "allowed": False,
            "action": f"DENY (Bị tường lửa ecommerce-lb-sg chặn cổng {port})",
            "reason": "ecommerce-lb-sg chỉ mở 2 cổng: TCP 80 và TCP 443. Các cổng khác (SSH 22, MySQL 3306...) bị chặn.",
            "target_group": "N/A",
        }

    return {"allowed": False, "action": "INVALID", "reason": "Đích không hợp lệ", "target_group": "N/A"}


def simulate_terraform_apply(verbose=True):
    """Mô phỏng quá trình terraform apply dựng hạ tầng mạng lõi trên Cloud Emulator."""
    topo = parse_terraform_topology()
    steps = [
        ("aws_vpc.main", f"Creating VPC ({topo['vpc']['cidr']})...", topo["vpc"]["id"]),
        ("aws_internet_gateway.gw", "Creating Internet Gateway...", topo["igw"]["id"]),
        ("aws_subnet.public_1", f"Creating Public Subnet 1 ({topo['subnets'][0]['cidr']} @ {topo['subnets'][0]['az']})...", topo["subnets"][0]["id"]),
        ("aws_subnet.public_2", f"Creating Public Subnet 2 ({topo['subnets'][1]['cidr']} @ {topo['subnets'][1]['az']})...", topo["subnets"][1]["id"]),
        ("aws_route_table.public", "Creating Route Table (0.0.0.0/0 -> igw)...", "rtb-0a1b2c3d4e"),
        ("aws_security_group.lb_sg", "Creating ALB Security Group (Allow 80, 443)...", "sg-lb-001"),
        ("aws_security_group.backend_sg", "Creating Backend Security Group (Allow 80 from lb_sg)...", "sg-backend-002"),
        ("tls_self_signed_cert.ecommerce", "Generating RSA 2048-bit SSL Certificate...", "cert-acm-001"),
        ("aws_lb_target_group.tg_frontend", "Creating Target Group tg-frontend (Health check /)...", "tg-fe-arn"),
        ("aws_lb_target_group.tg_products", "Creating Target Group tg-products (Health check /products/)...", "tg-prod-arn"),
        ("aws_lb_target_group.tg_checkout", "Creating Target Group tg-checkout (Health check /checkout/)...", "tg-chk-arn"),
        ("aws_lb.ecommerce_lb", f"Provisioning ALB {topo['alb']['name']} across Multi-AZ...", "alb-ecommerce-001"),
        ("aws_lb_listener.https", "Attaching SSL Certificate to HTTPS :443 & Routing Rules...", "listener-443"),
        ("aws_instance.frontend", "Launching EC2 Frontend (10.0.1.11)...", "i-0fe00001"),
        ("aws_instance.products", "Launching EC2 Products (10.0.1.12)...", "i-0prod0002"),
        ("aws_instance.checkout", "Launching EC2 Checkout (10.0.2.21)...", "i-0chk00003"),
    ]

    logs = []
    if verbose:
        print("=" * 72)
        print("☁️  CLOUD EMULATOR — MÔ PHỎNG TERRAFORM APPLY (CORE INFRASTRUCTURE)")
        print("=" * 72)

    for res_name, msg, res_id in steps:
        line = f"  + {res_name:<35} | {msg} [{res_id}]"
        logs.append(line)
        if verbose:
            print(line)
            time.sleep(0.08)

    state = {
        "emulated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "mode": "Local Cloud Emulation (No AWS Visa Required)",
        "resources_provisioned": len(steps),
        "topology": topo,
        "logs": logs,
    }
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    if verbose:
        print("-" * 72)
        print(f"✅ Apply complete! Resources: {len(steps)} added (Emulated Cloud State saved).")
        print(f"🌐 ALB DNS (Emulated): https://{topo['alb']['dns']}/")
        print("=" * 72)
    return state


def probe_local_services():
    """Kiểm tra trạng thái thực tế của các cổng Local Cloud đang chạy."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    targets = [
        ("HA Load Balancer (Entry)", 7443, "https"),
        ("Node-1 Main (ALB Chính)", 8443, "https"),
        ("Node-2 Support 1 (Backup)", 9443, "https"),
        ("Node-3 Support 2 (Backup)", 9444, "https"),
    ]
    results = []
    for name, port, scheme in targets:
        url = f"{scheme}://127.0.0.1:{port}/"
        online = False
        latency_ms = None
        try:
            t0 = time.time()
            req = urllib.request.Request(url, method="HEAD")
            with urllib.request.urlopen(req, context=ctx, timeout=1.0) as resp:
                online = resp.status < 500
                latency_ms = round((time.time() - t0) * 1000, 1)
        except Exception:
            online = False
        results.append({
            "name": name,
            "port": port,
            "online": online,
            "latency_ms": latency_ms,
        })
    return results


def build_console_html(lan_ip, topo):
    topo_json = json.dumps(topo, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>CloudMart VPC & Core Infra Emulator | Gia Bảo</title>
  <style>
    :root {{
      --bg: #0b1120;
      --card: #111827;
      --border: #1e293b;
      --text: #f8fafc;
      --muted: #94a3b8;
      --blue: #38bdf8;
      --green: #22c55e;
      --red: #ef4444;
      --amber: #f59e0b;
      --purple: #a78bfa;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
    body {{ background: var(--bg); color: var(--text); padding: 24px; line-height: 1.5; }}
    .container {{ max-width: 1200px; margin: 0 auto; }}
    .header {{
      background: linear-gradient(135deg, #0f172a, #1e3a8a);
      border: 1px solid #2563eb66; border-radius: 18px; padding: 22px 26px;
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 16px;
      margin-bottom: 20px; box-shadow: 0 12px 30px rgba(0,0,0,0.35);
    }}
    .header h1 {{ font-size: 1.4rem; display: flex; align-items: center; gap: 10px; }}
    .header p {{ color: #cbd5e1; font-size: 0.9rem; margin-top: 4px; }}
    .pill {{
      background: rgba(34, 197, 94, 0.16); border: 1px solid rgba(34, 197, 94, 0.45);
      color: #86efac; padding: 6px 14px; border-radius: 999px; font-size: 0.8rem; font-weight: 700;
    }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 18px; margin-bottom: 20px; }}
    .card {{
      background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 20px;
      box-shadow: 0 6px 18px rgba(0,0,0,0.25);
    }}
    .card h2 {{ font-size: 1.05rem; margin-bottom: 14px; color: var(--blue); display: flex; align-items: center; gap: 8px; }}
    .vpc-box {{
      border: 2px dashed #38bdf8; border-radius: 14px; padding: 16px; background: rgba(56, 189, 248, 0.04);
    }}
    .vpc-label {{ font-size: 0.8rem; font-weight: 700; color: var(--blue); margin-bottom: 12px; display: flex; justify-content: space-between; }}
    .az-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }}
    .az-box {{
      border: 1px solid #334155; border-radius: 12px; padding: 12px; background: #0f172a;
    }}
    .az-title {{ font-size: 0.82rem; font-weight: 700; color: var(--purple); margin-bottom: 8px; }}
    .node-item {{
      background: #1e293b; border-radius: 8px; padding: 8px 10px; margin-top: 6px; font-size: 0.82rem;
      display: flex; justify-content: space-between; align-items: center;
    }}
    .badge {{ padding: 2px 8px; border-radius: 999px; font-size: 0.72rem; font-weight: 700; }}
    .ok {{ background: rgba(34,197,94,0.2); color: #4ade80; }}
    .off {{ background: rgba(239,68,68,0.2); color: #f87171; }}
    .btn {{
      background: #2563eb; color: #fff; border: none; padding: 9px 16px; border-radius: 10px;
      font-weight: 700; font-size: 0.85rem; cursor: pointer; transition: 0.15s; text-decoration: none; display: inline-block;
    }}
    .btn:hover {{ background: #1d4ed8; transform: translateY(-1px); }}
    .btn-green {{ background: #059669; }}
    .btn-green:hover {{ background: #047857; }}
    label {{ display: block; font-size: 0.8rem; color: var(--muted); margin: 10px 0 4px; }}
    select, input {{
      width: 100%; padding: 8px 10px; border-radius: 8px; border: 1px solid #334155;
      background: #0f172a; color: #fff; font-size: 0.85rem;
    }}
    .result-box {{
      margin-top: 12px; padding: 12px; border-radius: 10px; font-size: 0.84rem;
      border: 1px solid #334155; background: #0f172a;
    }}
    .lan-box {{
      background: #0f172a; border: 1px solid #334155; border-radius: 10px; padding: 10px 12px;
      margin-top: 8px; font-family: monospace; font-size: 0.84rem; display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap;
    }}
    .lan-box a {{ color: var(--blue); text-decoration: none; font-weight: 700; }}
    .lan-box a:hover {{ text-decoration: underline; }}
    pre {{
      background: #020617; color: #86efac; padding: 12px; border-radius: 10px; font-size: 0.78rem;
      overflow-x: auto; max-height: 220px; margin-top: 10px; border: 1px solid #1e293b;
    }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div>
        <h1>☁️ CloudMart — Core Infra & Cloud Emulator Console</h1>
        <p>Giả lập Hạ tầng Mạng lõi AWS (VPC, Multi-AZ Subnets, IGW, Security Groups, ALB) • Phụ trách: <b>Phạm Đinh Gia Bảo</b></p>
      </div>
      <div class="pill">● LOCAL CLOUD EMULATOR ACTIVE (0đ / NO VISA)</div>
    </div>

    <div class="grid">
      <div class="card" style="grid-column: span 2;">
        <h2>🌐 Sơ đồ Hạ tầng Mạng lõi (Đọc trực tiếp từ main.tf &amp; targets.tf)</h2>
        <div class="vpc-box">
          <div class="vpc-label">
            <span>VPC: {topo['vpc']['name']} ({topo['vpc']['cidr']}) • Region: {topo['region']}</span>
            <span>IGW: {topo['igw']['name']} ({topo['igw']['route']})</span>
          </div>
          <div style="background:#1e293b; padding:10px 14px; border-radius:10px; margin-bottom:12px; font-size:0.84rem; display:flex; flex-wrap:wrap; justify-content:space-between; gap:8px;">
            <div><b>🛡️ ALB:</b> {topo['alb']['name']} • SG: <code>ecommerce-lb-sg</code> (Mở TCP 80 → 301 HTTPS, TCP 443)</div>
            <div><b>🔒 SSL:</b> TLS 1.3 ACM Self-Signed</div>
          </div>
          <div class="az-grid">
            <div class="az-box">
              <div class="az-title">📍 Public Subnet 1 ({topo['subnets'][0]['cidr']}) — {topo['subnets'][0]['az']}</div>
              <div class="node-item"><span>🖥️ Frontend Server (<code>/</code>)</span><span><code>10.0.1.11</code></span></div>
              <div class="node-item"><span>🖥️ Products Server (<code>/products/*</code>)</span><span><code>10.0.1.12</code></span></div>
            </div>
            <div class="az-box">
              <div class="az-title">📍 Public Subnet 2 ({topo['subnets'][1]['cidr']}) — {topo['subnets'][1]['az']}</div>
              <div class="node-item"><span>🖥️ Checkout Server (<code>/checkout/*</code>)</span><span><code>10.0.2.21</code></span></div>
              <div class="node-item"><span>🛡️ HA Backup Server (Failover)</span><span><code>10.0.2.22</code></span></div>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <h2>📡 Kết nối Nhóm qua Mạng LAN (Win / Mac / ĐT)</h2>
        <p style="font-size:0.83rem; color:var(--muted);">Các thành viên cùng Wi-Fi truy cập trực tiếp qua IP LAN <b>{lan_ip}</b>:</p>
        <div class="lan-box">
          <span>Cloud Console:</span>
          <a href="http://{lan_ip}:{CONSOLE_PORT}/" target="_blank">http://{lan_ip}:{CONSOLE_PORT}/</a>
        </div>
        <div class="lan-box">
          <span>HA Load Balancer:</span>
          <a href="https://{lan_ip}:7443/" target="_blank">https://{lan_ip}:7443/</a>
        </div>
        <div class="lan-box">
          <span>Main Node (8443):</span>
          <a href="https://{lan_ip}:8443/" target="_blank">https://{lan_ip}:8443/</a>
        </div>
        <div class="lan-box">
          <span>Support 1 / 2:</span>
          <span><a href="https://{lan_ip}:9443/" target="_blank">:9443</a> | <a href="https://{lan_ip}:9444/" target="_blank">:9444</a></span>
        </div>
      </div>
    </div>

    <div class="grid">
      <div class="card">
        <h2>🛡️ Kiểm thử Tường lửa (Security Group) &amp; Định tuyến ALB</h2>
        <label>Nguồn gửi gói tin (Source)</label>
        <select id="pktSource">
          <option value="internet">Internet công cộng (0.0.0.0/0)</option>
          <option value="alb">Từ ALB (ecommerce-lb-sg)</option>
        </select>
        <label>Đích nhận (Destination)</label>
        <select id="pktDest">
          <option value="alb">Application Load Balancer (ALB)</option>
          <option value="ec2">Máy chủ Backend EC2 (Lớp trong)</option>
        </select>
        <label>Cổng (TCP Port)</label>
        <select id="pktPort">
          <option value="443">443 (HTTPS)</option>
          <option value="80">80 (HTTP)</option>
          <option value="22">22 (SSH)</option>
          <option value="3306">3306 (Database)</option>
        </select>
        <label>Đường dẫn URL (Path-based Routing)</label>
        <input id="pktPath" value="/products/" placeholder="/ hoặc /products/ hoặc /checkout/">
        <div style="margin-top:14px;">
          <button class="btn" onclick="testPacket()">⚡ Gửi Gói Tin Kiểm Thử</button>
        </div>
        <div class="result-box" id="pktResult">Chọn thông số và bấm nút để kiểm tra luật Security Group &amp; Target Group.</div>
      </div>

      <div class="card">
        <h2>🖥️ Trạng thái Dịch vụ Cloud Cục bộ (Live Probe)</h2>
        <div id="liveServices">Đang kiểm tra các cổng...</div>
        <hr style="border-color:#1e293b; margin:16px 0;">
        <h2>🚀 Giả lập Terraform Apply</h2>
        <button class="btn btn-green" onclick="runApply()">▶ Chạy Mô phỏng terraform apply</button>
        <pre id="applyLogs">Nhấn nút để chạy mô phỏng dựng VPC, Subnets, Security Groups, ALB...</pre>
      </div>
    </div>
  </div>

  <script>
    async function testPacket() {{
      const payload = {{
        source: document.getElementById('pktSource').value,
        destination: document.getElementById('pktDest').value,
        port: document.getElementById('pktPort').value,
        path: document.getElementById('pktPath').value
      }};
      const res = await fetch('/api/test-packet', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify(payload)
      }});
      const data = await res.json();
      const box = document.getElementById('pktResult');
      box.style.borderColor = data.allowed ? '#22c55e' : '#ef4444';
      box.innerHTML = `<div style="font-weight:800; color:${{data.allowed ? '#4ade80' : '#f87171'}}">${{data.action}}</div>` +
                      `<div style="margin-top:4px; color:#cbd5e1;">${{data.reason}}</div>` +
                      `<div style="margin-top:4px; color:#38bdf8;"><b>Đích xử lý:</b> ${{data.target_group}}</div>`;
    }}

    async function refreshStatus() {{
      try {{
        const res = await fetch('/api/cloud-status', {{ cache: 'no-store' }});
        const items = await res.json();
        document.getElementById('liveServices').innerHTML = items.map(s => `
          <div class="node-item">
            <span>${{s.name}} (:${{s.port}})</span>
            <span class="badge ${{s.online ? 'ok' : 'off'}}">${{s.online ? '● ONLINE ' + s.latency_ms + 'ms' : '● OFFLINE'}}</span>
          </div>
        `).join('');
      }} catch (e) {{}}
    }}

    async function runApply() {{
      const pre = document.getElementById('applyLogs');
      pre.textContent = '⏳ Đang chạy mô phỏng terraform apply...';
      const res = await fetch('/api/simulate-apply', {{ method: 'POST' }});
      const data = await res.json();
      pre.textContent = data.logs.join('\\n') + '\\n\\n✅ Apply complete! ' + data.resources_provisioned + ' resources provisioned.';
    }}

    refreshStatus();
    setInterval(refreshStatus, 2500);
  </script>
</body>
</html>"""


class CloudEmulatorHandler(http.server.BaseHTTPRequestHandler):
    lan_ip = "127.0.0.1"

    def log_message(self, format, *args):
        pass

    def _send_json(self, code, data):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/api/cloud-status":
            self._send_json(200, probe_local_services())
            return
        if self.path == "/api/topology":
            self._send_json(200, parse_terraform_topology())
            return

        topo = parse_terraform_topology()
        html = build_console_html(self.lan_ip, topo).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html)))
        self.end_headers()
        self.wfile.write(html)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {}

        if self.path == "/api/test-packet":
            result = evaluate_packet(
                body.get("source", "internet"),
                body.get("destination", "alb"),
                body.get("port", 443),
                body.get("path", "/"),
            )
            self._send_json(200, result)
            return

        if self.path == "/api/simulate-apply":
            state = simulate_terraform_apply(verbose=False)
            self._send_json(200, state)
            return

        self._send_json(404, {"error": "Not found"})


def run_console_server(port=CONSOLE_PORT):
    lan_ip = get_lan_ip()
    CloudEmulatorHandler.lan_ip = lan_ip
    topo = parse_terraform_topology()
    simulate_terraform_apply(verbose=True)

    print()
    print("=" * 72)
    print("🌐 CLOUD NETWORK CONSOLE & CỔNG KẾT NỐI ĐA MÁY TÍNH (WIN / MAC)")
    print("=" * 72)
    print(f"   👉 Trên máy bạn:        http://localhost:{port}/")
    print(f"   👉 Máy khác cùng Wi-Fi: http://{lan_ip}:{port}/")
    print("-" * 72)
    print("   🔗 Chia sẻ cho thành viên cùng mạng LAN test Web:")
    print(f"      • HA Load Balancer: https://{lan_ip}:7443/")
    print(f"      • Node Chính:       https://{lan_ip}:8443/")
    print(f"      • VPC / Subnets:    {topo['vpc']['cidr']} -> {topo['subnets'][0]['cidr']} & {topo['subnets'][1]['cidr']}")
    print("=" * 72)
    print("Nhấn Ctrl + C để dừng Cloud Emulator.")

    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("0.0.0.0", port), CloudEmulatorHandler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n🛑 Đã dừng Cloud Emulator.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CloudMart Core Infra & Cloud Emulator (Gia Bảo)")
    parser.add_argument("--apply", action="store_true", help="Chạy mô phỏng terraform apply rồi thoát")
    parser.add_argument("--check", action="store_true", help="Kiểm tra nhanh cấu trúc mạng & cổng dịch vụ")
    parser.add_argument("--port", type=int, default=CONSOLE_PORT, help="Cổng chạy Cloud Console (mặc định 8090)")
    args = parser.parse_args()

    if args.apply:
        simulate_terraform_apply(verbose=True)
    elif args.check:
        topo = parse_terraform_topology()
        print("VPC:", topo["vpc"]["cidr"], "| Subnets:", [s["cidr"] for s in topo["subnets"]])
        for s in probe_local_services():
            print(f"  - {s['name']} (:{s['port']}): {'ONLINE' if s['online'] else 'OFFLINE'}")
    else:
        run_console_server(port=args.port)
