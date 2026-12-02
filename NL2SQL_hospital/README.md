# NL2SQL Hospital - Hệ thống tra cứu dữ liệu bệnh viện bằng tiếng Việt

Dự án mô phỏng hệ thống tra cứu thông tin Bệnh viện Đa khoa Trí Đức bằng ngôn ngữ tự nhiên. Người dùng nhập câu hỏi tiếng Việt trên giao diện Streamlit, hệ thống xử lý qua pipeline NL2SQL, sinh câu SQL phù hợp, truy vấn MySQL và trả kết quả dưới dạng câu trả lời ngắn gọn kèm bảng dữ liệu khi cần.

## Trạng thái hiện tại

Phiên bản hiện tại đã có:

- Cơ sở dữ liệu MySQL chạy bằng Docker, database `hospital_nl2sql`.
- Giao diện web Streamlit cho người dùng nhập câu hỏi tiếng Việt.
- Pipeline NL2SQL gồm các bước: rewrite câu hỏi, lập kế hoạch truy vấn, chọn schema, build prompt, sinh SQL, thực thi SQL và tóm tắt kết quả.
- Rule nghiệp vụ và `safe_sql` cho một số câu hỏi quan trọng để hạn chế lỗi sinh SQL.
- Kiểm tra SQL an toàn: chỉ cho phép truy vấn đọc dữ liệu, chặn DML/DDL.
- Kiểm tra SQL theo `schema_scope` để hạn chế việc dùng bảng/cột ngoài phạm vi đã chọn.
- Đăng nhập bằng tài khoản trong bảng `tai_khoan` của MySQL và phân quyền theo vai trò.
- Artifact tách theo từng lần chạy ở `artifacts_online/runs/{run_id}` khi dùng Streamlit.
- Test tự động cho một số thành phần quan trọng.

Dự án **không dùng Milvus, không dùng embedding/vector search**. Hệ thống hiện dùng MySQL + rule-based routing + Ollama local cho bước sinh SQL/tóm tắt khi cần.

## Cấu trúc thư mục chính

```text
NL2SQL_hospital/
├── assets/                  # CSS cho giao diện Streamlit
├── configs/                 # Cấu hình DB, model, rule, prompt, phân quyền
├── core/                    # Module lõi: DB, schema, SQL guard, auth, access control
├── docs/                    # Tài liệu mô tả pipeline, schema, demo
├── mysql-init/              # Script tạo schema và seed data MySQL
├── offline/                 # Pipeline trích xuất/enrich schema từ MySQL
├── online/                  # Pipeline xử lý câu hỏi NL2SQL
├── scripts/                 # Script chạy test/regression
├── tests/                   # Unit test
├── ui/                      # Formatter và style helper cho Streamlit
├── docker-compose.mysql.yml # Docker MySQL
├── run_offline_pipeline.py  # Chạy offline pipeline
├── run_online_pipeline.py   # Chạy online pipeline bằng CLI
└── streamlit_app.py         # Giao diện web Streamlit
```

## Yêu cầu môi trường

Cần có:

- Python 3.10+.
- Docker Desktop hoặc Docker Engine.
- Ollama nếu muốn chạy đầy đủ bước sinh SQL bằng mô hình ngôn ngữ.
- MySQL Workbench hoặc DBeaver nếu muốn xem/vẽ ERD trực quan.

Cài thư viện Python:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

`requirements.txt` hiện đã bao gồm Streamlit. Nếu cần cài riêng giao diện, có thể chạy thêm:

```powershell
python -m pip install -r requirements_streamlit.txt
```

## Khởi động MySQL bằng Docker

Tạo lại database từ đầu:

```powershell
docker compose -f docker-compose.mysql.yml down -v
docker rm -f hospital-mysql
docker compose -f docker-compose.mysql.yml up -d
```

Kiểm tra container:

```powershell
docker ps -a
docker logs hospital-mysql --tail 80
```

Thông tin kết nối MySQL theo source hiện tại:

```text
Host: 127.0.0.1
Port: 3307
Database: hospital_nl2sql
User: app_user
Password: app123456
Root password: root123456
Charset: utf8mb4
```

Lưu ý: MySQL trong container dùng cổng `3306`, nhưng được map ra máy thật qua cổng `3307`. Vì vậy khi kết nối bằng MySQL Workbench/DBeaver từ máy host, dùng `127.0.0.1:3307`.

## Kiểm tra dữ liệu mẫu

Vào MySQL bằng Docker:

```powershell
docker exec -it hospital-mysql mysql --default-character-set=utf8mb4 -uroot -proot123456 hospital_nl2sql
```

Trong MySQL có thể chạy:

```sql
SOURCE /docker-entrypoint-initdb.d/03_check_counts.sql;
SOURCE /docker-entrypoint-initdb.d/04_check_relationships.sql;
```

Hoặc chạy trực tiếp từ PowerShell:

```powershell
Get-Content .\mysql-init\03_check_counts.sql | docker exec -i hospital-mysql mysql --default-character-set=utf8mb4 -uroot -proot123456 hospital_nl2sql
Get-Content .\mysql-init\04_check_relationships.sql | docker exec -i hospital-mysql mysql --default-character-set=utf8mb4 -uroot -proot123456 hospital_nl2sql
```

## Chạy offline pipeline

Offline pipeline dùng để đọc schema từ MySQL và tạo tài liệu schema cho pipeline online.

```powershell
python run_offline_pipeline.py
```

Hoặc chạy từng bước:

```powershell
python -m offline.extract_schema_raw
python -m offline.enrich_schema_and_docs
```

Kết quả chính:

```text
artifacts_offline/schema_raw.json
artifacts_offline/schema_docs.json
```

## Cấu hình Ollama

Kiểm tra file:

```text
configs/model_config.json
```

Ví dụ cấu hình hiện tại:

```json
{
  "provider": "ollama",
  "ollama_base_url": "http://127.0.0.1:11434",
  "ollama_model": "qwen2.5-coder:7b-instruct",
  "temperature": 0.0
}
```

Nếu máy dùng model khác, sửa `ollama_model` cho đúng với tên model trong Ollama. Có thể kiểm tra bằng:

```powershell
ollama list
```

Ví dụ kéo model:

```powershell
ollama pull qwen2.5-coder:7b-instruct
```

## Chạy giao diện Streamlit

Sau khi MySQL đã chạy và Ollama sẵn sàng, chạy:

```powershell
streamlit run streamlit_app.py
```

Mở đường dẫn Streamlit hiển thị trong terminal. Người dùng cần đăng nhập trước khi đặt câu hỏi.

### Tài khoản đăng nhập

Tài khoản đăng nhập được khởi tạo trong bảng `tai_khoan` của MySQL. Mật khẩu mặc định của dữ liệu khởi tạo là `123456`, nhưng trong CSDL giá trị được lưu ở dạng hash PBKDF2-SHA256.

| Tên đăng nhập | Vai trò | Ghi chú |
|---|---|---|
| `admin` | Quản trị viên | Toàn quyền đọc dữ liệu phục vụ quản trị/kiểm thử |
| `BS001` ... `BS024` | Bác sĩ | Liên kết tương ứng với hồ sơ bác sĩ trong bảng `bac_si` |
| `NV001` ... `NV022` | Nhân viên bệnh viện | Vai trò được gán theo chức vụ trong bảng `nhan_vien` |
| `BN0001` ... `BN0030` | Bệnh nhân | Chỉ xem dữ liệu cá nhân theo mã bệnh nhân tương ứng |

Hệ thống không còn dùng `configs/demo_users.json` làm nguồn đăng nhập. Khi MySQL chưa chạy hoặc chưa khởi tạo bảng `tai_khoan`, người dùng sẽ không đăng nhập được.

## Chạy online pipeline bằng CLI

CLI hữu ích khi debug pipeline không qua Streamlit. Mặc định CLI dùng context `system_cli` với quyền `admin` để giữ tương thích cách chạy cũ.

Chạy đầy đủ pipeline:

```powershell
python run_online_pipeline.py --question "Bệnh nhân nào còn nợ viện phí?"
```

Chỉ kiểm tra routing/schema/prompt, chưa gọi Ollama và chưa chạy SQL:

```powershell
python run_online_pipeline.py --question "Bệnh nhân nào còn nợ viện phí?" --skip-generate
```

Một số câu hỏi demo:

```powershell
python run_online_pipeline.py --question "Thuốc nào còn tồn kho dưới 50?"
python run_online_pipeline.py --question "Dịch vụ nào không được bảo hiểm chi trả?"
python run_online_pipeline.py --question "Dịch vụ phát sinh nào không được bảo hiểm chi trả?"
python run_online_pipeline.py --question "Bệnh nhân nào còn nợ viện phí?"
python run_online_pipeline.py --question "Bảo hiểm từ chối chi trả những hóa đơn nào?"
python run_online_pipeline.py --question "Bệnh nhân nào có huyết áp cao?"
python run_online_pipeline.py --question "Thống kê số lượt đặt lịch theo kênh đặt lịch"
```

## Artifact và log xử lý

Khi chạy qua Streamlit, mỗi câu hỏi tạo một thư mục riêng:

```text
artifacts_online/runs/{run_id}/
├── question.txt
├── user_context.json
├── rewritten_question.txt
├── query_spec.json
├── advanced_filters.json
├── retrieval_context.json
├── schema_scope.json
├── prompt.txt
├── sql_raw.txt
├── sql.sql
├── generation_attempts.json
├── execution_attempts.json
├── result.csv
└── answer.txt
```

Log tổng hợp được ghi ở:

```text
artifacts_online/run_log.jsonl
```

Khi chạy bằng CLI, các artifact vẫn có thể ghi theo đường dẫn trong `configs/artifact_files.json` ở thư mục `artifacts_online/` để thuận tiện kiểm tra kỹ thuật.

## Trang quản trị giám sát NL2SQL

Tài khoản admin có các trang quản trị chính thức trong giao diện Streamlit:

- **Tổng quan hệ thống**: xem thống kê tài khoản, số lượt truy vấn, số truy vấn thành công/lỗi, thời gian xử lý trung bình và cấu hình mô hình.
- **Giám sát truy vấn**: đọc `artifacts_online/run_log.jsonl` để theo dõi người hỏi, vai trò, câu hỏi, trạng thái, số dòng, thời gian chạy và nguồn SQL.
- **Log / Artifact**: chọn từng `run_id` để xem các artifact phục vụ kiểm thử như `sql.sql`, `prompt.txt`, `query_spec.json`, `schema_scope.json`, `execution_attempts.json`, `result.csv` và `answer.txt`.

Các thông tin kỹ thuật nhạy cảm như SQL/prompt/schema scope chỉ được đưa vào trang admin chính thức, không hiển thị trong giao diện tra cứu của người dùng thông thường.

## Chạy test tự động

Chạy toàn bộ unit test:

```powershell
python -m unittest discover -s tests -v
```

Hoặc dùng script regression:

```powershell
python scripts/run_regression_tests.py
```

Các test hiện tập trung vào:

- SQL scope validator.
- Phân quyền và row-level guard.
- Một số safe SQL/rule quan trọng không vượt quá schema scope.

## Ghi chú về phân quyền

Phân quyền hiện được cấu hình trong:

```text
configs/role_permissions.json
```

Cơ chế bảo vệ gồm ba lớp:

1. Lọc schema theo vai trò trước khi đưa vào prompt.
2. Ghi ràng buộc phân quyền vào prompt để định hướng LLM.
3. Kiểm tra và bổ sung điều kiện row-level ở tầng SQL trước khi thực thi.

Ví dụ bệnh nhân đăng nhập sẽ bị giới hạn theo `ma_benh_nhan`; bác sĩ bị giới hạn theo `ma_bac_si` khi truy vấn dữ liệu nghiệp vụ liên quan.

## Tạo ERD/sơ đồ quan hệ bảng

MySQL Server không tự xuất ảnh ERD, nhưng có thể dùng công cụ quản trị để reverse engineer database đang chạy trong Docker.

Với MySQL Workbench:

1. Tạo connection tới `127.0.0.1:3307`, user `app_user`, password `app123456`.
2. Chọn menu `Database -> Reverse Engineer`.
3. Chọn schema `hospital_nl2sql`.
4. Sắp xếp lại bảng nếu cần.
5. Xuất ảnh bằng `File -> Export -> Export as PNG/PDF`.

Có thể dùng DBeaver với thông tin kết nối tương tự và chọn chức năng ER Diagram/View Diagram.

## Giới hạn hiện tại

- Đăng nhập/phân quyền lấy tài khoản từ bảng `tai_khoan` trong MySQL; phiên bản hiện tại vẫn là mức demo cục bộ, chưa có các cơ chế bảo mật sản xuất như OTP, audit log đầy đủ hoặc khóa tài khoản tự động.
- Chưa có hội thoại theo ngữ cảnh phức tạp kiểu “người đó”, “lần khám đó” dựa trên nhiều lượt chat trước.
- Hệ thống không thay thế bác sĩ hoặc nhân viên chuyên môn; chỉ hỗ trợ tra cứu/tổng hợp dữ liệu trong CSDL mẫu.
- Chất lượng SQL phụ thuộc một phần vào model Ollama và prompt, dù đã có rule, SQL guard và scope validation.

## Tài liệu bổ sung

- `docs/SCHEMA_HOSPITAL.md`: mô tả nhóm bảng và dữ liệu mẫu.
- `docs/OFFLINE_PIPELINE.md`: mô tả pipeline offline.
- `docs/DEMO_GUIDE.md`: hướng dẫn demo, câu hỏi mẫu, cách kiểm tra artifact.
- `FIX_NOTES_v2.md`, `FIX_NOTES_GROUP_B.md`, `FIX_NOTES_GROUP_C_D.md`, `FIX_NOTES_GROUP_E.md`: ghi chú các nhóm chỉnh sửa.
