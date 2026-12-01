# AI Agent Room Desktop 1.0

Ứng dụng Windows 10/11 giúp quản lý dự án, công việc và việc phối hợp ChatGPT, Claude, Codex, Gemini trong một quy trình có người duyệt và bằng chứng nghiệm thu. Giao diện tiếng Việt; dữ liệu nghiệp vụ lưu trong PostgreSQL riêng, không tự chuyển sang SQLite.

**Bắt đầu tại [Hướng dẫn sử dụng](docs/USER_GUIDE.md).** Tài liệu bao gồm cài đặt Windows/PostgreSQL, ví dụ từ tạo dự án đến nghiệm thu, xử lý lỗi và sao lưu/khôi phục. [Kế hoạch tổ chức thực hiện](docs/IMPLEMENTATION_PLAN.md) xác định vai trò, đầu ra và tiêu chí kiểm tra.

## Những việc ứng dụng hỗ trợ

- Quản lý dự án và repository cục bộ; tạo, sửa, phân công, tìm kiếm và lọc công việc.
- Tổng quan tiến độ, công việc gần đây, chi tiết công việc và bước tiếp theo.
- Soạn prompt từ ngữ cảnh công việc; bàn giao thủ công cho ChatGPT, Claude hoặc Gemini; lưu và xem lại prompt/phản hồi.
- Phân tích repository bằng Codex CLI với sandbox `read-only`.
- Thực thi Codex có phê duyệt trên repository sạch và nhánh mới; clone repository GitHub công khai qua yêu cầu duyệt.
- Lưu kết quả kiểm thử kèm SHA-256, ghi chú nghiệm thu, lịch sử AI và nhật ký thao tác; xuất báo cáo công việc Markdown.
- Hướng dẫn trong ứng dụng; giao diện sáng/tối và chẩn đoán kết nối/công cụ.

Các dịch vụ AI web dùng thao tác sao chép/dán do người dùng thực hiện. Ứng dụng không đọc phiên đăng nhập trình duyệt, không tự gửi prompt và không tự push, merge hay deploy. Việc phân công và nhập tên người duyệt phục vụ tổ chức và truy vết; đây chưa phải hệ thống đăng nhập/phân quyền nhiều người.

## Cài đặt nhanh trên Windows

1. Cài Python 3.11 trở lên, Git và PostgreSQL 15 trở lên (khuyến nghị 17). Từ PowerShell, mở thư mục dự án rồi chạy:

   ```powershell
   .\setup_windows.bat
   ```

   Script dùng `py -3`; nếu có nhiều Python, kiểm tra Python được chọn đáp ứng yêu cầu. Có thể tạo môi trường bằng phiên bản cụ thể theo [hướng dẫn chi tiết](docs/USER_GUIDE.md#2-cài-đặt-trên-windows).

2. Trong `psql` bằng tài khoản quản trị PostgreSQL, tạo tài khoản ứng dụng không có quyền superuser và database riêng:

   ```sql
   CREATE ROLE ai_agent_user LOGIN;
   \password ai_agent_user
   CREATE DATABASE ai_agent_room OWNER ai_agent_user;
   ```

3. Cấp mật khẩu cho tiến trình ứng dụng trong cùng cửa sổ PowerShell, rồi khởi chạy:

   ```powershell
   $dbCredential = Get-Credential -UserName 'ai_agent_user' -Message 'Mật khẩu PostgreSQL của ứng dụng'
   $env:AI_AGENT_ROOM_DB_PASSWORD = $dbCredential.GetNetworkCredential().Password
   .\run_windows.bat
   ```

   Không ghi mật khẩu vào mã nguồn, prompt hoặc Git. Khi đóng ứng dụng, có thể xóa biến của cửa sổ PowerShell bằng `Remove-Item Env:AI_AGENT_ROOM_DB_PASSWORD`.

4. Trong **Cài đặt**, nhập host `127.0.0.1`, port `5432`, database `ai_agent_room`, user `ai_agent_user`; chọn **Lưu & kiểm tra kết nối**, tiếp theo **Chạy migration**. Đợi hoàn tất và kiểm tra **Tổng quan**.
5. Chọn **Thư mục workspace** là thư mục cha chứa repository, ví dụ `E:\AgentWorkspace`. Chỉ repository nằm trong workspace mới được kiểm tra/thực thi.
6. Tạo dự án, tạo công việc và dùng **Hướng dẫn** trong ứng dụng để tiếp tục.

Khi chưa kết nối PostgreSQL hoặc chưa migration, ứng dụng vẫn mở để cấu hình nhưng dữ liệu nghiệp vụ chưa sẵn sàng. Với bản EXE, cần mở EXE từ môi trường đã có mật khẩu và giữ nguyên cả thư mục đóng gói.

## Hai luồng làm việc

| Mục đích | Cách thực hiện |
| --- | --- |
| Phân tích, lập kế hoạch, đánh giá | Tạo công việc → Lập kế hoạch → bàn giao AI web hoặc Codex chỉ đọc → Chờ duyệt → Đang kiểm thử sau khi có phản hồi đã lưu và ghi chú rà soát → Gemini đánh giá → Chờ nghiệm thu → Hoàn thành. |
| Thay đổi mã | Tạo công việc → Lập kế hoạch → Chờ duyệt → tạo và duyệt yêu cầu thực thi → **Thực thi đã duyệt** → Đang kiểm thử → Gemini đánh giá → Chờ nghiệm thu → Hoàn thành. |

Nút **Thực thi đã duyệt** tự chuyển công việc sang Đang thực hiện và tạo nhánh `agent-room/task-<id>-approval-<id>`. Không chuyển thủ công sang Đang thực hiện trước khi dùng runner. Yêu cầu đã dùng không thể chạy lại; đổi repository/HEAD cần yêu cầu mới. Mã `TASK-001` được giữ ở chế độ phân tích chỉ đọc.

Để hoàn thành, cần đính kèm tệp kết quả kiểm thử thực tế (tối đa 10 MB), giữ tệp lưu còn nguyên SHA-256 và nhập ghi chú nghiệm thu. Báo cáo xuất từ ứng dụng hỗ trợ đọc và bàn giao; tự xuất báo cáo không thay thế việc kiểm thử hay đính kèm bằng chứng. Xem [ví dụ đầy đủ](docs/USER_GUIDE.md#5-ví-dụ-a-phân-tích-repository-chỉ-đọc).

## Kiểm thử và đóng gói

- [test_windows.bat](test_windows.bat): chạy pytest, bao gồm Qt offscreen. Unit tests dùng database cô lập; không chứng minh PostgreSQL thật đã hoạt động.
- Kiểm thử tích hợp PostgreSQL cần `AI_AGENT_ROOM_TEST_DATABASE_URL` trỏ tới **database riêng có tên kết thúc `_test`**. Xem [thiết lập kiểm thử](docs/USER_GUIDE.md#10-kiểm-thử-và-đóng-gói).
- [build_exe_windows.bat](build_exe_windows.bat): tạo `dist/AI-Agent-Room/AI-Agent-Room.exe` bằng PyInstaller `onedir`; đóng gói cấu hình Alembic và migration.
- Từ source, có thể chạy `.venv\Scripts\alembic.exe upgrade head` thay nút migration sau khi đã cấu hình đúng kết nối.

Không dùng database đang vận hành để chạy bộ kiểm thử tích hợp.

## Dữ liệu và giới hạn

- PostgreSQL lưu dự án, công việc, lần chạy AI, phê duyệt, snapshot Git, metadata tệp kết quả và audit.
- Cấu hình không nhạy cảm mặc định ở `%LOCALAPPDATA%\AI-Agent-Room\settings.json`; logs ở thư mục `logs`; bản sao tệp bằng chứng ở `artifacts`. **Sao lưu PostgreSQL phải đi kèm thư mục artifacts** vì database lưu đường dẫn tệp, không lưu nội dung tệp.
- Mật khẩu kết nối đọc từ `AI_AGENT_ROOM_DB_PASSWORD`. Bộ lọc logs che một số mẫu thông tin nhạy cảm thông dụng; người dùng vẫn cần rà soát dữ liệu trước khi chia sẻ.
- Codex cần CLI được cài/đăng nhập riêng và hỗ trợ `exec --sandbox`; ứng dụng kiểm tra khả năng này trước khi chạy. Hiệu lực sandbox còn phụ thuộc phiên bản CLI và môi trường thực tế.
- Online/Offline của website chỉ phản ánh kết nối TCP cổng 443, không xác nhận đăng nhập hay tình trạng toàn bộ dịch vụ.
- Dừng tác vụ không tự hoàn tác tệp đã ghi. Sau lỗi, hủy hoặc sự cố, kiểm tra Git và nhật ký trước khi quyết định chạy lại.
- Các hoạt động mạng, PostgreSQL thật, Codex thật và thao tác trên EXE cần được nghiệm thu trong môi trường sử dụng. Xem [checklist nghiệm thu](docs/IMPLEMENTATION_PLAN.md#5-checklist-nghiệm-thu).

[Báo cáo giai đoạn ngày 19/11/2026](docs/PHASE_REPORT.md) và [báo cáo TASK-001](docs/TASK-001.md) là bằng chứng lịch sử, giữ nguyên phạm vi kiểm chứng tại thời điểm lập. Tài liệu mới không biến các mục `NOT VERIFIED` trong báo cáo cũ thành đã đạt.

