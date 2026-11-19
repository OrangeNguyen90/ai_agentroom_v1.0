# AI Agent Room Desktop 1.0

Ứng dụng Windows 10/11 quản lý dự án, tác vụ và quy trình phối hợp ChatGPT, Claude, Codex, Gemini. Dữ liệu ứng dụng nằm trong PostgreSQL riêng; không chuyển ngầm sang SQLite. Claude/Gemini/ChatGPT dùng bàn giao prompt thủ công. Codex CLI chỉ chạy phân tích trong sandbox `read-only` mặc định; thay đổi mã cần phê duyệt trong ứng dụng, repository sạch và branch mới.

## Cài đặt trên Windows

1. Cài Python 3.11+, Git và PostgreSQL 15+ (khuyến nghị 17).
2. Tạo database `ai_agent_room` và tài khoản `ai_agent_user` không có quyền superuser. Ví dụ trong `psql` dưới tài khoản quản trị:

   ```sql
   CREATE ROLE ai_agent_user LOGIN PASSWORD 'choose-a-strong-password';
   CREATE DATABASE ai_agent_room OWNER ai_agent_user;
   ```

3. Trong PowerShell khởi chạy ứng dụng, đặt `$env:AI_AGENT_ROOM_DB_PASSWORD` thành mật khẩu tài khoản này. Không ghi mật khẩu vào mã nguồn hoặc kho Git. Các tùy chọn host, port, tên database và user có thể sửa trong Settings.
4. Chạy `setup_windows.bat`, rồi `run_windows.bat`. Trong Settings, chọn **Save and test connection**, tiếp theo **Run database migrations**. Sau khi khởi động lại, kiểm tra Dashboard.

   Nếu mở EXE, dùng nút migration tương tự. Khi PostgreSQL chưa sẵn sàng, ứng dụng vẫn mở và hiển thị trạng thái Offline.

5. Trong Settings, chọn Workspace Directory là thư mục cha chứa các repository dự án. Project Manager chỉ cho phép kiểm tra hoặc thực thi repository nằm trong thư mục này.

## Xây dựng và kiểm thử

- `test_windows.bat`: chạy unit tests và Qt offscreen. Integration test PostgreSQL cần biến `AI_AGENT_ROOM_TEST_DATABASE_URL` trỏ tới **database riêng có tên kết thúc `_test`**; không dùng database sản xuất.
- `build_exe_windows.bat`: tạo `dist/AI-Agent-Room/AI-Agent-Room.exe` bằng PyInstaller `onedir`. Migration scripts và `alembic.ini` được đóng gói.
- Có thể chạy `alembic upgrade head` từ source thay cho nút migration. Cần đặt mật khẩu trong môi trường.

## Quy trình sử dụng

1. Tạo project, khai báo thư mục repository cục bộ và URL nếu có.
2. Tạo task. Chuyển lần lượt qua planning, human review, execution, testing, Gemini review, human acceptance và completed.
3. Với Claude/Gemini/ChatGPT, tạo handoff, sao chép prompt, mở trang chính thức và dán kết quả trở lại. Ứng dụng không tự đọc phiên đăng nhập trình duyệt.
4. Với Codex, nút read-only cho phép phân tích. Để sửa mã, tạo yêu cầu trong Approval Center, xem scope và prompt, phê duyệt bằng tên người duyệt, rồi chọn Execute approved. Ứng dụng tạo branch `agent-room/...`, ghi audit, lưu kết quả và hiển thị diff. Clone GitHub cũng cần yêu cầu phê duyệt. Không tự push hoặc merge.
5. Đính kèm file kết quả test ở Task Manager. Chỉ đánh dấu Completed sau khi có file test đã lưu kèm SHA-256 và nhập ghi chú nghiệm thu. Kết quả và lịch sử được lưu trong PostgreSQL.

## Dữ liệu và bảo mật

- Cấu hình không nhạy cảm và logs nằm trong `%LOCALAPPDATA%/AI-Agent-Room`.
- Mật khẩu được đọc từ `AI_AGENT_ROOM_DB_PASSWORD`; logs lọc chuỗi mật khẩu/token thường gặp. Không đưa secrets vào prompt.
- Cơ chế sandbox phụ thuộc vào phiên bản Codex CLI thực tế. Ứng dụng kiểm tra tùy chọn `exec --sandbox` trước khi chạy và từ chối khi CLI không hỗ trợ.
- Trạng thái Online/Offline của các website là kiểm tra khả năng kết nối TCP tới cổng 443, không xác nhận đăng nhập hay tình trạng dịch vụ.
- Các lệnh Git trong ứng dụng là cố định; Git Inspector chỉ đọc. Lệnh ghi duy nhất tự tạo branch cho một execution đã phê duyệt.

## Giới hạn kiểm chứng của bản dựng này

Ứng dụng cần tài khoản PostgreSQL hợp lệ để thực hiện migration và kiểm thử tích hợp. Xem [báo cáo giai đoạn](docs/PHASE_REPORT.md) và [TASK-001](docs/TASK-001.md) để biết bằng chứng thực tế và các tiêu chí còn `NOT VERIFIED`.

