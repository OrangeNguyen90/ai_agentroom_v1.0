# TASK-001 — Kiểm tra read-only luồng CFTC/Open Interest

Ngày kiểm tra: 2026-11-19. Repository: `https://github.com/OrangeNguyen90/global_futures_oi` (xác nhận origin của bản sao cục bộ `E:/Project/global_futures_oi`). Branch `main`, HEAD `3741380a85716de3df2c767124d00f4c2f014801`. Working tree có nhiều file đã sửa và chưa được theo dõi; bằng chứng dưới đây phản ánh cả phần chưa commit. Không sửa repository.

## Đường dữ liệu có trong mã

1. `cot/services.py` định nghĩa `CFTCClient.fetch` (API CFTC JSON), `normalize_row`, `sync_dataset`; `sync_dataset` dùng transaction và `update_or_create` cho `COTReport`/`COTPosition`.
2. `cot/file_import.py` đọc XLS/TXT, nhận dạng report type, chuẩn hóa dòng và `save_parsed_files` ghi report cùng position. `ingestion/file_import.py` có đường CSV/XLS/XLSX qua `CFTCFileConnector` và `ingestion/service.py` lưu `COTObservation`.
3. `cot/management/commands/crawl_cftc.py` thu snapshot CME static ra file; tùy chọn `--sync-dashboard` gọi đường đồng bộ ở `cot/snapshot_sync.py` để lưu `COTReport`/`COTPosition`.
4. `cot/models.py` định nghĩa `DataSource`, `SyncRun`, `COTReport`, `COTPosition`. `cot/migrations/` có migration ban đầu và cập nhật schema; `ingestion/migrations/` chứa schema nhập dữ liệu và ràng buộc lịch sử.
5. `cot/views.py` đọc `COTReport`, gọi `cot/analytics.py` cho bảng/biến động/ranking và render `templates/cot/dashboard.html`, `templates/cot/analytics.html`.

## Bằng chứng và giới hạn

- **Có bằng chứng mã nguồn:** API client, parser file, chuẩn hóa, Django models, migrations, thao tác ORM PostgreSQL qua cấu hình Django, dashboard/analytics và unit tests trong `cot/tests.py`, `cot/test_snapshot_sync.py`.
- **Có bằng chứng chạy thành công:** `python -B manage.py check` trả về 0 lỗi. `USE_SQLITE=1 python -B manage.py test` chạy 74 tests và đạt 74/74 trên SQLite test database. Log lỗi `temporary CFTC outage` là tình huống lỗi giả lập có chủ đích trong test; toàn bộ suite vẫn đạt. Các test chứng minh luồng fixture, parser, ORM và view theo điều kiện test, không chứng minh CFTC API hoặc PostgreSQL thật.
- **Chưa có bằng chứng:** dữ liệu CFTC trực tuyến còn truy cập được, migration áp dụng được trên PostgreSQL đang dùng, dashboard hiển thị dữ liệu thực đúng tại thời điểm này.
- **Rủi ro:** `config/settings.py` có mật khẩu PostgreSQL mặc định hard-code; cần loại bỏ trước khi triển khai. Repository có working tree bẩn khiến HEAD không đủ để tái lập hiện trạng. Có nhiều đường nhập CFTC (`cot` và `ingestion`) nên cần đối chiếu nguồn và lịch sử để tránh kết luận sai về dữ liệu đã xuất bản. Cấu hình cho phép SQLite theo cờ test, vì vậy cần xác nhận database thực tế trước khi tuyên bố kiểm thử PostgreSQL.

## Ba kiểm tra tiếp theo

1. Trên bản sao sạch và database test riêng, chạy migrations/check và Django tests bằng interpreter `.venv`; ghi số pass/fail và schema version.
2. Với fixture CFTC XLS/TXT và JSON đã biết, so sánh đầu ra `cot` với `ingestion`, kiểm tra khử trùng lặp, ngày công bố và khóa liên kết.
3. Trong môi trường thử nghiệm có quyền truy cập CFTC, chạy một lần collector giới hạn; kiểm tra report/position lưu PostgreSQL và giá trị hiển thị trên dashboard theo cùng report date.

Ưu tiên: loại bỏ mật khẩu mặc định trong cấu hình; sau đó tái lập test trên bản sao sạch và kiểm chứng một đường dữ liệu đầu-cuối có provenance rõ ràng.

