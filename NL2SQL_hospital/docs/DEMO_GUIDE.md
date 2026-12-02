# Hướng dẫn demo hệ thống NL2SQL bệnh viện

Tài liệu này dùng để demo nhanh hệ thống sau các nhóm fix A, B, C và D.

## 1. Chuẩn bị trước khi demo

### Bước 1: Cài thư viện

```powershell
python -m pip install -r requirements.txt
```

### Bước 2: Chạy MySQL bằng Docker

```powershell
docker compose -f docker-compose.mysql.yml up -d
```

Nếu cần tạo lại database từ đầu:

```powershell
docker compose -f docker-compose.mysql.yml down -v
docker rm -f hospital-mysql
docker compose -f docker-compose.mysql.yml up -d
```

### Bước 3: Kiểm tra Ollama

```powershell
ollama list
```

Tên model phải khớp với `configs/model_config.json`.

### Bước 4: Chạy giao diện

```powershell
streamlit run streamlit_app.py
```

## 2. Tài khoản nên dùng khi demo

Tài khoản được lấy từ bảng `tai_khoan` trong MySQL. Mật khẩu mặc định của dữ liệu khởi tạo: `123456`.

| Tài khoản | Nên dùng để demo |
|---|---|
| `admin` | Demo toàn bộ khả năng truy vấn dữ liệu và trang quản lý tài khoản |
| `BS001` | Demo phân quyền bác sĩ, dữ liệu bị giới hạn theo bác sĩ `BS001` |
| `NV004` hoặc `NV007` | Demo vai trò lễ tân/thu ngân và chức năng tạo hồ sơ/tài khoản bệnh nhân |
| `NV003` hoặc `NV013` | Demo vai trò nhân viên xét nghiệm/cận lâm sàng |
| `NV001` | Demo vai trò điều dưỡng |
| `BN0001` | Demo bệnh nhân chỉ xem dữ liệu cá nhân của mình |

## 3. Câu hỏi demo cho tài khoản admin

```text
Bệnh nhân nào còn nợ viện phí?
```

Mục tiêu kiểm tra:

- Hệ thống dùng nghiệp vụ `hoa_don.so_tien_con_lai > 0`.
- Câu trả lời không còn dạng debug “10 dòng đầu”.
- Bảng hiển thị tên cột thân thiện.

```text
Dịch vụ nào không được bảo hiểm chi trả?
```

Mục tiêu kiểm tra:

- Câu hỏi danh mục chỉ dùng bảng dịch vụ.
- Cột boolean hiển thị Có/Không.

```text
Dịch vụ phát sinh nào không được bảo hiểm chi trả?
```

Mục tiêu kiểm tra:

- Câu hỏi phát sinh có thể dùng chi tiết hóa đơn/dịch vụ phát sinh.
- Không lẫn với câu hỏi danh mục dịch vụ.

```text
Thuốc nào còn tồn kho dưới 50?
```

Mục tiêu kiểm tra:

- Trả về mã thuốc, tên thuốc, số lượng tồn, ngưỡng cảnh báo.

```text
Bệnh nhân nào có huyết áp cao?
```

Mục tiêu kiểm tra:

- Hệ thống truy vấn bảng sinh hiệu.

```text
Thống kê số lượt đặt lịch theo kênh đặt lịch
```

Mục tiêu kiểm tra:

- Câu hỏi thống kê trả kết quả ngắn gọn, bảng nếu cần.

## 4. Câu hỏi demo cho tài khoản patient

Đăng nhập bằng:

```text
BN0001 / 123456
```

Câu hỏi gợi ý:

```text
Thông tin phiếu khám của tôi
```

```text
Đơn thuốc của tôi gồm những gì?
```

```text
Hóa đơn của tôi còn phải trả bao nhiêu?
```

Mục tiêu kiểm tra:

- SQL phải bị giới hạn theo bệnh nhân đăng nhập `BN0001`.
- Bệnh nhân không được xem dữ liệu của người khác.
- Nếu câu hỏi vượt quyền, hệ thống phải báo không có quyền thay vì trả dữ liệu.

## 5. Câu hỏi demo cho tài khoản doctor

Đăng nhập bằng:

```text
BS001 / 123456
```

Câu hỏi gợi ý:

```text
Danh sách phiếu khám của tôi
```

```text
Bệnh nhân nào do tôi khám có huyết áp cao?
```

```text
Tôi đã kê những đơn thuốc nào?
```

Mục tiêu kiểm tra:

- Dữ liệu nghiệp vụ bị giới hạn theo bác sĩ `BS001`.
- Nếu truy vấn bảng chi tiết, SQL cần join qua bảng cha có điều kiện lọc theo bác sĩ.

## 6. Kiểm tra trang admin giám sát NL2SQL

Đăng nhập bằng tài khoản admin, sau đó kiểm tra các trang:

- **Tổng quan hệ thống**: số tài khoản, số lượt truy vấn, số truy vấn thành công/lỗi, thời gian xử lý trung bình và cấu hình mô hình.
- **Giám sát truy vấn**: lịch sử câu hỏi trong `artifacts_online/run_log.jsonl`, gồm người hỏi, vai trò, trạng thái, số dòng, thời gian chạy và nguồn SQL.
- **Log / Artifact**: chọn một `run_id` để xem SQL, query spec, schema scope, prompt, execution attempts, result và answer.

## 7. Kiểm tra artifact sau demo

Sau mỗi câu hỏi qua Streamlit, xem thư mục:

```text
artifacts_online/runs/{run_id}/
```

Các file quan trọng:

| File | Ý nghĩa |
|---|---|
| `question.txt` | Câu hỏi gốc |
| `rewritten_question.txt` | Câu hỏi sau bước chuẩn hóa |
| `user_context.json` | Người dùng/role hiện tại |
| `query_spec.json` | Ý định/rule nghiệp vụ nếu nhận diện được |
| `schema_scope.json` | Các bảng/cột được đưa vào prompt |
| `prompt.txt` | Prompt sinh SQL |
| `sql.sql` | SQL cuối cùng |
| `result.csv` | Dữ liệu trả về |
| `answer.txt` | Câu trả lời tóm tắt |

Log tổng hợp:

```text
artifacts_online/run_log.jsonl
```

## 8. Cách xử lý khi demo lỗi

Nếu lỗi kết nối MySQL:

```powershell
docker ps -a
docker logs hospital-mysql --tail 80
```

Nếu lỗi Ollama/model:

```powershell
ollama list
```

Kiểm tra lại `configs/model_config.json`.

Nếu SQL sinh sai hoặc không đúng phạm vi:

1. Đăng nhập admin và mở trang **Log / Artifact**.
2. Chọn `run_id` của câu hỏi cần kiểm tra.
3. Xem `schema_scope.json`.
4. Xem `prompt.txt`.
5. Xem `generation_attempts.json`.
6. Xem `execution_attempts.json`.
7. Không sửa cứng theo một câu hỏi duy nhất; nếu là nghiệp vụ chắc chắn, thêm rule vào `core/query_spec_utils.py` và cấu hình liên quan.
