# 🛒 Đề tài: Cân bằng tải dựa trên nội dung HTTPS với Terraform (Web Bán Hàng)

Dự án nhóm triển khai kiến trúc Application Load Balancer (ALB) định tuyến lưu lượng theo đường dẫn URL (`/`, `/products/*`, `/checkout/*`) sử dụng Terraform và AWS, tích hợp cơ chế dự phòng Tính sẵn sàng cao (High Availability - HA), giả lập môi trường Cloud offline và kịch bản diễn tập sự cố (Chaos Testing / Đánh sập máy chủ).

---

## 👥 Phân công nhiệm vụ thành viên

### 1. Phạm Đinh Gia Bảo - Hạ tầng mạng lõi & Giả lập môi trường Cloud (Core Infra & Cloud Emulation)
* **Mục tiêu:** Dựng bộ khung hệ thống mạng và thiết lập môi trường giả lập Cloud offline (không tốn chi phí thuê AWS).
* **Nhiệm vụ:**
  - Quản lý kho chứa GitHub, tạo khung thư mục chung và cấu hình tương thích đa nền tảng (`.gitattributes` cho Windows và macOS).
  - Viết cấu hình mạng cơ bản (`VPC`, `Subnets`, `Security Groups` mở cổng 80/443) trong file `main.tf`.
  - Nghiên cứu và thiết lập giải pháp **Giả lập môi trường Cloud** (LocalStack / Docker / mạng cục bộ) để nhóm có thể chạy thử nghiệm `terraform apply` và kết nối nhiều máy tính cùng lúc mà không tốn chi phí thẻ tín dụng.

### 2. Ngô Khánh Hưng - Bảo mật HTTPS & Cơ chế Dự phòng HA (Security & High Availability)
* **Mục tiêu:** Đảm bảo an toàn thông tin với HTTPS và thiết kế cơ chế dự phòng Tính sẵn sàng cao (HA) khi Load Balancer gặp sự cố.
* **Nhiệm vụ:**
  - Viết code vào file `security.tf` cấu hình chứng chỉ `SSL/TLS` (RSA 2048-bit, AWS ACM / Self-signed) gắn vào cổng 443 của ALB, thiết lập quy tắc tự động chuyển hướng HTTP (301 Redirect) sang HTTPS.
  - Phụ trách nghiên cứu và triển khai giải pháp **Tính sẵn sàng cao (High Availability - HA)**: Cấu hình Load Balancer dự phòng (Secondary ALB) và cơ chế DNS Failover (Route 53) trong `ha.tf` để khi Load Balancer chính bị lỗi thì hệ thống vẫn duy trì kết nối cho người dùng.
  - Tổng hợp số liệu, xuất sơ đồ kiến trúc hạ tầng mạng, soạn thảo Báo cáo Word và Slide thuyết trình.

### 3. Huỳnh Nhật Hòa - Cụm máy chủ Backend & Giả lập Tấn công / Đánh sập máy chủ (Target Groups & Chaos Testing)
* **Mục tiêu:** Tạo cụm máy chủ đích nhận lưu lượng và xây dựng kịch bản mô phỏng sự cố/tấn công đánh sập máy chủ để thử thách độ bền hệ thống.
* **Nhiệm vụ:**
  - Viết code vào file `targets.tf` để khai báo 3 `Target Groups` (`tg_frontend`, `tg_products`, `tg_checkout`) và cấu hình Health Check.
  - Viết script khởi tạo (User Data / Nginx) cho 3 máy chủ backend mẫu trả về nội dung phân biệt (*"Trang chủ"*, *"Trang sản phẩm"*, *"Trang thanh toán"*).
  - Xây dựng công cụ và kịch bản **Giả lập tấn công / Mô phỏng sự cố (Chaos Testing / Fault Injection)**: Trực tiếp thực hiện các tình huống đánh sập đột ngột máy chủ Sản phẩm hoặc máy chủ Thanh toán để kiểm tra xem Load Balancer có tự động cô lập máy lỗi (Unhealthy) và giữ cho các dịch vụ còn lại hoạt động bình thường hay không.

---

## 📂 Cấu trúc thư mục dự án
- `main.tf` — [Phạm Đinh Gia Bảo] Cấu hình VPC, Subnets, ALB, Listener Rules và chế độ Cloud Emulator.
- `ha.tf` — [Ngô Khánh Hưng] Cấu hình Load Balancer dự phòng (Backup ALB), Route 53 Failover và Health Checks HA.
- `security.tf` — [Ngô Khánh Hưng] Cấu hình SSL/TLS, HTTPS Redirect và Listener Rules cổng 443.
- `targets.tf` — [Huỳnh Nhật Hòa] Cấu hình Target Groups, Health Checks và Backend EC2.
- `variables.tf` & `outputs.tf` — Khai báo biến dùng chung và xuất thông tin đầu ra.
- `docker-compose.yml` & `cloud_emulation.tfvars.example` — [Phạm Đinh Gia Bảo] Cấu hình LocalStack giả lập AWS bằng Docker.
- `scripts/` — Chứa kịch bản User Data cài Nginx và bộ công cụ giả lập chạy offline trên Windows & macOS:
  - `run_cloud_emulator.py` — Cloud Network Console (cổng `8090`), kiểm thử Security Group & chia sẻ LAN.
  - `run_local_demo.py` — Web Chính / ALB Chính (cổng `8443`).
  - `run_ha_local.py` — Load Balancer HA (cổng `7443`) + 2 cổng Hỗ trợ dự phòng (`9443`, `9444`) + Cổng điều khiển HA `/ha-admin`.
  - `run_admin_local.py` — Cổng Quản trị Admin riêng biệt (cổng `6443`): Quản lý kho 124 SKU, đơn hàng, cảnh báo quá tải & liên kết `/ha-admin`.
  - `admin_portal.py` — Hệ thống quản lý số người truy cập, ngưỡng quá tải và thêm cổng/máy local backup khác (`/ha-admin`).
  - `attack_max.py` — Công cụ giả lập bắn 1 lượt đồng loạt đạt max người.
  - `ha_test.py` — Giám sát HA (`monitor`) & giả lập tải (`stress`).
- `certs/` — Chứng chỉ SSL/TLS tự ký chuẩn UTF-8 phục vụ kiểm thử HTTPS (tự động dùng chung trên Windows & macOS).
- `demo_pages/` — Mã nguồn giao diện HTML của 3 phân hệ thương mại điện tử và trang Admin (`demo_pages/admin/`).

---

## 🚀 Hướng dẫn chạy thử nghiệm (Windows & macOS — Không cần AWS / Visa)

### 1. Kiểm tra cú pháp Terraform (chung cho cả Windows & macOS)
```bash
git pull origin main
terraform init -upgrade
terraform validate
```

### 2. Chạy trên Windows (`py`) hoặc macOS (`python3`)

Mở các tab Terminal trong VS Code tại thư mục dự án:

| Vai trò | Terminal | Lệnh Windows | Lệnh macOS | Cổng truy cập |
| :--- | :---: | :--- | :--- | :--- |
| **Web Chính (Main)** | Tab 1 | `py scripts\run_local_demo.py` | `python3 scripts/run_local_demo.py` | `https://localhost:8443/` |
| **HA Load Balancer & Backup** | Tab 2 | `py scripts\run_ha_local.py` | `python3 scripts/run_ha_local.py` | `https://localhost:7443/` (Backup: `9443`, `9444`) |
| **Admin Riêng (Kho & HA Control)** | Tab 3 | `py scripts\run_admin_local.py` | `python3 scripts/run_admin_local.py` | `https://localhost:6443/` & `/ha-admin` |
| **Giả lập Mạng Lõi & Cloud** | Tab 4 | `py scripts\run_cloud_emulator.py` | `python3 scripts/run_cloud_emulator.py` | `http://localhost:8090/` (và IP LAN Wi-Fi) |
| **Theo dõi HA (Monitor)** | Tab 5 | `py scripts\ha_test.py monitor` | `python3 scripts/ha_test.py monitor` | Dashboard Terminal |
| **Giả lập tấn công 1 lượt max người** | Tab 6 | `py scripts\attack_max.py` | `python3 scripts/attack_max.py` | Bắn 1 lượt 20 người (hoặc `attack_max.py 50 --host <IP>`) |

---

## 🛡️ Cách hoạt động của Tài khoản Admin & Quản lý Quá tải / Backup Local

Hệ thống Admin được thiết kế gồm **2 màn hình phối hợp nhịp nhàng** (hoạt động đồng bộ trên cả Windows và macOS):

### 1. Cổng Quản trị Kho & Cảnh báo Quá tải (`https://localhost:6443/`)
* **Tài khoản:** `admin@cloudmart.vn` | **Mật khẩu:** `admin123`
* Theo dõi tồn kho trực tiếp 124 sản phẩm (`data/inventory_seed.json`), cập nhật trạng thái đơn hàng và nhận cảnh báo khi Web Chính bị quá tải hoặc mất kết nối (giao diện khách hàng luôn sạch sẽ, không hiện banner lỗi).

### 2. Bảng Điều khiển Số người, Ngưỡng Quá tải & Backup Local (`https://localhost:7443/ha-admin` hoặc `https://localhost:6443/ha-admin`)
* **Tài khoản:** `admin` *(hoặc `admin@cloudmart.vn`)* | **Mật khẩu:** `admin123`
* **Theo dõi số người theo thời gian thực:** Hiển thị số người đang ở Web Chính (`main_users / main_max_users`), số người ở Local Backup, tốc độ `req/s` và danh sách từng phiên cùng thời gian còn lại (TTL).
* **Chỉnh ngưỡng quá tải trực tiếp (lưu vào `scripts/ssl/admin_config.json`):**
  * Thay đổi **Số người tối đa Web Chính (`main_max_users`, mặc định `10`)**, **Ngưỡng RPS (`5.0 req/s`)** và **Thời gian giữ phiên (`45s`)** mà không cần tắt server.
  * Khi lượng người vượt quá `main_max_users`, Load Balancer (`7443`) giữ nguyên khách cũ ở Web Chính và tự động chuyển khách mới sang các cổng/máy Local Backup.
* **Backup qua cổng hoặc máy Local khác (Windows ↔ macOS):**
  * **Ép chuyển Backup (`Force Backup`):** Bật để chủ động chuyển toàn bộ khách mới sang Local Backup khi bảo trì Web Chính.
  * **Thêm Local Backup Node mới:** Nhập tên, giao thức (`https`/`http`), IP/Host và Port (ví dụ cổng local khác hoặc IP máy Windows/macOS khác cùng mạng Wi-Fi như `10.151.171.200:8443`). Load Balancer tự kiểm tra sức khỏe (`HEAD /`) và chia tải sang node đó.
  * **Reset Phiên (`Reset Phiên (0)`):** Xóa toàn bộ phiên đang đếm về `0` ngay lập tức để diễn tập lại.
