# AI Agent Room Desktop 1.0

Ứng dụng Windows 10/11 quản lý dự án, tác vụ và quy trình phối hợp ChatGPT, Claude, Codex, Gemini. Dữ liệu ứng dụng nằm trong PostgreSQL riêng; không chuyển ngầm sang SQLite. Claude/Gemini/ChatGPT dùng bàn giao prompt thủ công. Codex CLI chỉ chạy phân tích trong sandbox `read-only` mặc định; thay đổi mã cần phê duyệt trong ứng dụng, repository sạch và branch mới.

## Cài đặt trên Windows

1. Cài Python 3.11+, Git và PostgreSQL 15+ (khuyến nghị 17).
2. Tạo database `ai_agent_room` và tài khoản `ai_agent_user` không có quyền superuser. Ví dụ trong `psql` dưới tài khoản quản trị:

   ```sql
   CREATE ROLE ai_agent_user LOGIN PASSWORD 'choose-a-strong-password';
   CREATE DATABASE ai_agent_room OWNER ai_agent_user;
   ```

3. Trong PowerShell khởi chạy ứng dụng, đặt `$env:AI_AGENT_ROOM_DB_PASSWORD` thành mật khẩu tài khoản này. Không ghi mật khẩu vào mã nguồn hoặc kho Git. Các tùy chọn máy chủ, cổng, database và tài khoản có thể sửa trong **Cài đặt**.
4. Chạy `setup_windows.bat`, rồi `run_windows.bat`. Trong **Cài đặt**, chọn **Lưu & kiểm tra kết nối**, tiếp theo chọn **Chạy migration**. Sau khi migration hoàn tất, kiểm tra trang **Tổng quan**.

   Nếu mở EXE, dùng nút migration tương tự. Khi PostgreSQL chưa sẵn sàng, ứng dụng vẫn mở và hiển thị trạng thái Offline.

5. Trong **Cài đặt**, chọn **Thư mục workspace** là thư mục cha chứa các repository dự án. Ứng dụng chỉ cho phép kiểm tra hoặc thực thi repository nằm trong thư mục này.

## Xây dựng và kiểm thử

- `test_windows.bat`: chạy unit tests và Qt offscreen. Integration test PostgreSQL cần biến `AI_AGENT_ROOM_TEST_DATABASE_URL` trỏ tới **database riêng có tên kết thúc `_test`**; không dùng database sản xuất.
- `build_exe_windows.bat`: tạo `dist/AI-Agent-Room/AI-Agent-Room.exe` bằng PyInstaller `onedir`. Migration scripts và `alembic.ini` được đóng gói.
- Có thể chạy `alembic upgrade head` từ source thay cho nút migration. Cần đặt mật khẩu trong môi trường.

## Quy trình sử dụng

1. Trong **Dự án**, tạo dự án và khai báo thư mục repository cục bộ cùng URL nếu có. Có thể tìm dự án bằng mã, tên hoặc URL.
2. Trong **Công việc**, tạo task bằng cách chọn tên dự án, nhập mã, tiêu đề, mô tả và mức ưu tiên. Chuyển lần lượt qua lập kế hoạch, chờ duyệt, thực hiện, kiểm thử, Gemini đánh giá, nghiệm thu và hoàn thành.
3. Trong **Phòng AI**, chọn công việc và tác nhân. Với Claude/Gemini/ChatGPT, tạo bàn giao để sao chép prompt, mở trang chính thức và dán phản hồi trở lại. Ứng dụng không tự đọc phiên đăng nhập trình duyệt.
4. Với Codex, nút **Chạy Codex chỉ đọc** dùng cho phân tích. Để sửa mã, trong **Phê duyệt** tạo yêu cầu, xem đầy đủ phạm vi và prompt, nhập tên người phê duyệt rồi quyết định. Sau đó chọn **Thực thi đã duyệt**. Ứng dụng tạo branch `agent-room/...`, ghi audit, lưu kết quả và hiển thị diff. Clone GitHub cũng cần yêu cầu phê duyệt. Không tự push hoặc merge.
5. Chọn công việc trong bảng **Công việc** để đính kèm tệp kết quả kiểm thử. Chỉ đánh dấu hoàn thành sau khi có file test đã lưu kèm SHA-256 và nhập ghi chú nghiệm thu. Kết quả và lịch sử được lưu trong PostgreSQL.

## Giao diện

- Giao diện tiếng Việt có các trang Tổng quan, Dự án, Công việc, Phòng AI, Repository, Phê duyệt, Nhật ký và Cài đặt.
- Các bảng có ô tìm kiếm/lọc; danh sách liên quan chọn theo mã và tên thay vì nhập ID.
- Trang Tổng quan hiển thị số lượng dự án, công việc theo trạng thái và hướng dẫn khi PostgreSQL chưa kết nối hoặc chưa chạy migration.
- Hỗ trợ giao diện tối và sáng trong Cài đặt. Kiểm tra Git, Codex và khả năng kết nối website bằng nút **Kiểm tra công cụ**.

## Dữ liệu và bảo mật

- Cấu hình không nhạy cảm và logs nằm trong `%LOCALAPPDATA%/AI-Agent-Room`.
- Mật khẩu được đọc từ `AI_AGENT_ROOM_DB_PASSWORD`; logs lọc chuỗi mật khẩu/token thường gặp. Không đưa secrets vào prompt.
- Cơ chế sandbox phụ thuộc vào phiên bản Codex CLI thực tế. Ứng dụng kiểm tra tùy chọn `exec --sandbox` trước khi chạy và từ chối khi CLI không hỗ trợ.
- Trạng thái Online/Offline của các website là kiểm tra khả năng kết nối TCP tới cổng 443, không xác nhận đăng nhập hay tình trạng dịch vụ.
- Các lệnh Git trong ứng dụng là cố định; trang **Repository** chỉ đọc khi kiểm tra. Lệnh ghi duy nhất tự tạo branch cho một lần thực thi đã phê duyệt.

## Giới hạn kiểm chứng của bản dựng này

Ứng dụng cần tài khoản PostgreSQL hợp lệ để thực hiện migration và kiểm thử tích hợp. Xem [báo cáo giai đoạn](docs/PHASE_REPORT.md) và [TASK-001](docs/TASK-001.md) để biết bằng chứng thực tế và các tiêu chí còn `NOT VERIFIED`.

