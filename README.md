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
  - `run_ha_local.py` — Load Balancer HA (cổng `7443`) + 2 cổng Hỗ trợ dự phòng (`9443`, `9444`).
  - `ha_test.py` — Giám sát HA (`monitor`) & giả lập tải/tấn công (`stress`).
- `certs/` — Chứng chỉ SSL/TLS tự ký chuẩn UTF-8 phục vụ kiểm thử HTTPS.
- `demo_pages/` — Mã nguồn giao diện HTML của 3 phân hệ thương mại điện tử.

---

## 🚀 Hướng dẫn chạy thử nghiệm (Không cần tài khoản AWS / Visa)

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
| **HA Load Balancer & Support** | Tab 2 | `py scripts\run_ha_local.py` | `python3 scripts/run_ha_local.py` | `https://localhost:7443/` (và `9443`, `9444`) |
| **Giả lập Mạng Lõi & Cloud** | Tab 3 | `py scripts\run_cloud_emulator.py` | `python3 scripts/run_cloud_emulator.py` | `http://localhost:8090/` (và IP LAN Wi-Fi) |
| **Theo dõi HA (Monitor)** | Tab 4 | `py scripts\ha_test.py monitor` | `python3 scripts/ha_test.py monitor` | Dashboard Terminal |
| **Giả lập quá tải / tấn công** | Tab 5 | `py scripts\ha_test.py stress 20` | `python3 scripts/ha_test.py stress 20` | Kích hoạt ngưỡng >10 người & hiện 2 link Support |

Tab 1: py scripts\run_local_demo.py — Máy chủ Web Chính (Cổng 8443)
Làm gì:
 -Chạy trang web bán hàng chính (Node-1), xử lý cả 3 trang: Trang chủ (/), Sản phẩm (/products/), Thanh toán (/checkout/).
-Khi nào đụng tới: Khi muốn giả lập sập web chính để thử tính năng dự phòng HA, bạn sang Tab này bấm Ctrl + C tắt nó đi.

Tab 2: py scripts\run_ha_local.py — Bộ Cân Bằng Tải & 2 Cổng Dự Phòng (Cổng 7443, 9443, 9444)
Làm gì: Đây là "bộ não" quan trọng nhất của hệ thống:
-Mở cổng 7443 làm điểm vào duy nhất cho khách truy cập.
-Chạy ngầm sẵn 2 máy chủ dự phòng ở cổng 9443 (Support 1) và 9444 (Support 2).
-Tự kiểm tra sức khỏe mỗi 2 giây: Nếu Tab 1 bị sập hoặc quá 10 người, nó tự đẩy khách sang 9443/9444 và bật bảng thông báo đỏ trên web.

Tab 3: py scripts\run_cloud_emulator.py — Màn hình Giả lập Mạng Lõi & Cloud (Cổng 8090)
Làm gì: Mở giao diện Cloud Console (http://localhost:8090/) để:
-Vẽ sơ đồ mạng VPC (10.0.0.0/16), 2 Subnet, Load Balancer và 3 EC2 đọc từ code Terraform.
-Cho phép bấm kiểm thử tường lửa (Security Group) xem cổng nào được mở (443, 80), cổng nào bị chặn (22, vào thẳng EC2).
-In sẵn IP Wi-Fi thật để máy khác kết nối chung.

Tab 4: py scripts\ha_test.py monitor — Bảng Theo Dõi Trạng Thái HA
Làm gì: Hiện bảng thống kê trực tiếp trên Terminal để nhìn thấy:
-Có bao nhiêu người đang vào Web Chính (x/10 người) và Web Support.
-Máy chủ nào đang ONLINE (xanh) hay OFFLINE (đỏ).

tấn cong:py scripts\attack_max.py
