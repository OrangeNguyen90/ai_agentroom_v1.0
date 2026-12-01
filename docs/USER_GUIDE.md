# Hướng dẫn sử dụng AI Agent Room Desktop

Dành cho người điều phối, người vận hành Windows và người nghiệm thu. Mục tiêu là lưu yêu cầu, kết quả AI, quyết định và bằng chứng trong một quy trình có thể kiểm tra lại. Xem [kế hoạch tổ chức thực hiện](IMPLEMENTATION_PLAN.md) để phân công và theo dõi nghiệm thu.

## 1. Hiểu đúng các thành phần

| Thành phần | Cách sử dụng |
| --- | --- |
| Dự án | Nhóm công việc có mục tiêu chung, có thể gắn URL và repository cục bộ. |
| Công việc | Đơn vị giao việc có mã duy nhất toàn ứng dụng, mục tiêu, ưu tiên, người phụ trách và trạng thái. |
| Lần chạy AI | Một prompt cùng phản hồi/trạng thái; một công việc có thể có nhiều lần chạy. |
| Phê duyệt | Quyết định cho một thao tác cụ thể, gồm phạm vi và dữ liệu lúc yêu cầu; không phải quyền sửa vô thời hạn. |
| Bằng chứng kiểm thử | Tệp thực tế được sao chép vào kho artifacts, lưu đường dẫn và SHA-256 trong PostgreSQL. |
| Nhật ký | Những sự kiện đã được dịch vụ ghi lại để truy vết. |
| Workspace | Thư mục cha giới hạn vị trí repository; không phải database. |

Vai trò đề xuất: ChatGPT làm rõ yêu cầu/tổng hợp; Claude lập kế hoạch/rà soát kiến trúc; Codex phân tích/thực hiện thay đổi đã duyệt; Gemini đánh giá độc lập; con người duyệt và nghiệm thu. Phân công không tự kích hoạt AI và không cấp quyền hệ điều hành.

## 2. Cài đặt trên Windows

### Chuẩn bị và cài thư viện

- Windows 10/11, Python 3.11+, Git và PostgreSQL 15+; khuyến nghị PostgreSQL 17.
- Quyền ghi vào thư mục ứng dụng, workspace và %LOCALAPPDATA%\AI-Agent-Room.
- Mạng để cài thư viện; tài khoản AI web khi bàn giao thủ công.
- Codex CLI là tùy chọn, cần cài và đăng nhập riêng theo [tài liệu CLI chính thức](https://developers.openai.com/codex/cli/). Ứng dụng không cài hay đăng nhập thay người dùng.

Mở PowerShell tại thư mục repository của ứng dụng, chạy [setup_windows.bat](../setup_windows.bat):

~~~powershell
.\setup_windows.bat
~~~

Script tạo môi trường .venv bằng py -3 rồi cài [requirements.txt](../requirements.txt). Nếu có nhiều Python, dùng py -0p để xem danh sách. Có thể thay bước setup bằng phiên bản cụ thể:

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
~~~

Đợi các lệnh thành công trước khi mở ứng dụng. Không cần kích hoạt môi trường vì script dùng đường dẫn interpreter trực tiếp.

### Tạo PostgreSQL riêng

Mở psql bằng tài khoản quản trị:

~~~powershell
psql -h 127.0.0.1 -p 5432 -U postgres -d postgres
~~~

Trong psql:

~~~sql
CREATE ROLE ai_agent_user LOGIN;
\password ai_agent_user
CREATE DATABASE ai_agent_room OWNER ai_agent_user;
~~~

Lệnh \password hỏi mật khẩu thay vì ghi trực tiếp trong SQL. Không cấp SUPERUSER cho tài khoản ứng dụng. Nếu tổ chức dùng schema/quyền riêng, quản trị viên cần cấp quyền tạo bảng/migration phù hợp.

Xác nhận tài khoản ứng dụng kết nối được:

~~~powershell
psql -h 127.0.0.1 -p 5432 -U ai_agent_user -d ai_agent_room -c "SELECT current_database(), current_user;"
~~~

Nếu psql không có trên PATH, dùng psql.exe trong thư mục bin của PostgreSQL đã cài, ví dụ C:\Program Files\PostgreSQL\17\bin\psql.exe.

### Cấp mật khẩu và khởi chạy

Trong cùng cửa sổ PowerShell sẽ mở ứng dụng:

~~~powershell
$dbCredential = Get-Credential -UserName 'ai_agent_user' -Message 'Mật khẩu PostgreSQL của ứng dụng'
$env:AI_AGENT_ROOM_DB_PASSWORD = $dbCredential.GetNetworkCredential().Password
.\run_windows.bat
~~~

Ứng dụng kế thừa biến từ tiến trình cha. Shortcut/cửa sổ khác có thể không nhận được mật khẩu của cửa sổ này. Không ghi mật khẩu vào Git, prompt hay báo cáo.

Sau khi đóng ứng dụng:

~~~powershell
Remove-Item Env:AI_AGENT_ROOM_DB_PASSWORD
Remove-Variable dbCredential
~~~

### Kết nối và migration

Trong **Cài đặt**, nhập:

| Trường | Giá trị ban đầu |
| --- | --- |
| Máy chủ PostgreSQL | 127.0.0.1 |
| Cổng | 5432 |
| Database | ai_agent_room |
| Tài khoản | ai_agent_user |
| Workspace | Thư mục cha chứa repository, ví dụ E:\AgentWorkspace |
| Git / Codex | Tên executable trên PATH hoặc đường dẫn đầy đủ theo máy |

Chọn **Lưu & kiểm tra kết nối**. Khi kết nối được nhưng chưa có schema, chọn **Chạy migration**, đợi hoàn tất và kiểm tra **Tổng quan**. Từ source có thể dùng:

~~~powershell
.\.venv\Scripts\alembic.exe upgrade head
~~~

Alembic đọc cùng cấu hình và biến mật khẩu của ứng dụng. Cấu hình đã lưu trong Cài đặt được ưu tiên hơn biến host/port/name/user. Không trỏ vào database của hệ thống khác rồi chạy migration.

Biến tùy chọn: AI_AGENT_ROOM_DB_HOST, AI_AGENT_ROOM_DB_PORT, AI_AGENT_ROOM_DB_NAME, AI_AGENT_ROOM_DB_USER. Mật khẩu là AI_AGENT_ROOM_DB_PASSWORD; giao diện không lưu mật khẩu vào settings.

### Sắp xếp workspace

~~~text
E:\AgentWorkspace\
  demo-store\       ← repository của dự án DEMO
  reporting-tool\   ← repository của dự án REPORT
~~~

Trong Cài đặt chọn E:\AgentWorkspace; trong dự án nhập repository cụ thể. Thư mục phải tồn tại khi kiểm tra/chạy Codex, nằm trong workspace và là Git repository có commit. Khai báo đường dẫn không tự tạo hay clone repository.

Với clone, nhập đích **chưa tồn tại**, có thư mục cha tồn tại trong workspace. Nếu hộp chọn thư mục chỉ cho chọn nơi đã có, chọn thư mục cha rồi nhập thêm tên thư mục mới.

### Dùng bản EXE

Chạy [build_exe_windows.bat](../build_exe_windows.bat) hoặc dùng thư mục bản dựng đã được bàn giao. Giữ toàn bộ thư mục AI-Agent-Room, không sao chép riêng EXE. Đặt mật khẩu trong PowerShell như trên, sau đó:

~~~powershell
& '.\dist\AI-Agent-Room\AI-Agent-Room.exe'
~~~

Kiểm tra migration và luồng thao tác trên chính EXE. Build thành công không chứng minh PostgreSQL hay Codex đã tích hợp thành công.

## 3. Tìm đúng chức năng

| Trang | Việc thường làm |
| --- | --- |
| Tổng quan | Xem PostgreSQL, tiến độ, công việc gần đây và lối vào nhanh. |
| Dự án | Tạo/sửa mã, tên, mục tiêu, URL và thư mục repository. |
| Công việc | Tạo/sửa, phân công, tìm/lọc, xem chi tiết/bước tiếp theo, đổi trạng thái, gắn tệp, xuất báo cáo. |
| Phòng AI | Chuẩn bị prompt, bàn giao web, lưu phản hồi, Codex chỉ đọc và xem lần chạy. |
| Repository | Xem branch, commit, working tree, diff và yêu cầu clone. |
| Phê duyệt | Tạo yêu cầu thực thi, đọc phạm vi, quyết định và chạy yêu cầu đã duyệt. |
| Nhật ký | Tìm/xem sự kiện và nội dung giúp truy vết. |
| Cài đặt | PostgreSQL, migration, workspace, công cụ và giao diện sáng/tối. |
| Hướng dẫn | Đọc các bước trong ứng dụng và chuyển tới trang cần thiết. |

Chọn hàng trước khi dùng nút tác động đến task/run/approval. Dùng tìm kiếm và bộ lọc để thu hẹp danh sách; xóa bộ lọc và **Làm mới** nếu không thấy mục vừa tạo. Đối chiếu mã task trước khi lưu phản hồi hoặc duyệt. Khi chưa có database, vẫn mở được Cài đặt/Hướng dẫn nhưng thao tác nghiệp vụ chưa sẵn sàng.

Phím tắt: **F1** mở Hướng dẫn, **F5** làm mới, **Ctrl+K** chuyển đến ô tìm kiếm phù hợp. Nhấp đúp task để mở **Chi tiết & kết quả**; nhấp đúp run để xem prompt/phản hồi. Phòng AI chỉ hiện tối đa 100 run gần nhất của task đang chọn; phần chi tiết task và báo cáo tổng hợp toàn bộ các run đã lưu của task.

## 4. Chuẩn bị một công việc rõ ràng

Ví dụ dự án DEMO, tên Kho mã thử nghiệm, repository E:\AgentWorkspace\demo-store. Mã task như DEMO-ANALYSIS-01 phải duy nhất trong **toàn ứng dụng**.

Mô tả đề xuất:

~~~text
Mục tiêu: người dùng hoàn tất được thao tác nào?
Phạm vi: repository/module nào được xem hoặc được sửa?
Đầu vào: yêu cầu, commit, lỗi tái hiện, tài liệu.
Đầu ra: báo cáo, thay đổi, test và bằng chứng.
Tiêu chí nghiệm thu: kết quả nào chứng minh mục tiêu đạt?
Giới hạn: tệp ngoài phạm vi, dữ liệu nhạy cảm, không push/merge.
Người phụ trách: ai làm, ai duyệt, ai nghiệm thu?
~~~

Phân công người/tác nhân chính trong hộp tạo/sửa; thao tác này không tự chạy AI. Chia việc lớn thành task có đầu ra kiểm chứng được; ghi phụ thuộc trong mô tả.

~~~text
Mới tạo → Lập kế hoạch → Chờ duyệt
                         ├─ kết quả chỉ đọc + ghi chú rà soát → Đang kiểm thử
                         └─ thực thi đã duyệt → Đang thực hiện → Đang kiểm thử
Đang kiểm thử → Gemini đánh giá → Chờ nghiệm thu → Hoàn thành
~~~

| Điểm chuyển | Điều kiện |
| --- | --- |
| Chờ duyệt → Đang kiểm thử | Có phản hồi AI thủ công hoặc Codex chỉ đọc hoàn tất đã lưu; có ghi chú rà soát cho luồng không sửa mã. |
| Chờ duyệt → Đang thực hiện | Dùng **Thực thi đã duyệt**; runner kiểm tra request, repository sạch, HEAD và nhánh. |
| Chờ nghiệm thu → Hoàn thành | Có tệp test đã lưu, đọc được, đúng SHA-256 và ghi chú nghiệm thu. |

Chỉ các bước hợp lệ mới được chọn. Hoàn thành/Đã hủy là trạng thái kết thúc; tạo task mới cho yêu cầu phát sinh. Tạm dừng/Thất bại cho tiếp tục qua những bước ứng dụng cho phép. Đổi trạng thái không chứng minh test đã đạt hay AI đã thực sự đánh giá.

## 5. Ví dụ A: phân tích repository chỉ đọc

1. Tạo dự án DEMO và khai báo đường dẫn. Trong **Repository**, chọn dự án → **Kiểm tra repository**; ghi nhận branch/commit và thay đổi chưa commit.
2. Tạo DEMO-ANALYSIS-01: Đánh giá luồng đăng nhập và đề xuất kiểm thử. Ghi mục tiêu, phạm vi, đầu ra và tiêu chí; phân công người phụ trách.
3. Chọn task → đổi **Mới tạo → Lập kế hoạch**. Mở **Phòng AI** từ task để giữ ngữ cảnh.
4. Tạo prompt mẫu từ công việc/tác nhân hoặc soạn riêng, đọc và sửa trước khi dùng:

   ~~~text
   Phân tích repository chỉ đọc, không sửa tệp hay chạy thao tác ghi.
   Xác định đường vào, kiểm tra quyền và nơi lưu phiên đăng nhập.
   Mỗi nhận định dẫn tới tệp/hàm, nêu đã kiểm chứng/chưa kiểm chứng.
   Đề xuất 3 kiểm thử ưu tiên và kết quả mong đợi.
   ~~~

5. Chọn một cách: AI web hoặc Codex CLI.

   - **AI web:** chọn ChatGPT/Claude/Gemini → **Sao chép prompt & tạo bàn giao** → **Mở website chính thức**; đăng nhập và dán prompt. Trở lại ứng dụng, chọn đúng lần bàn giao đang chờ → **Lưu phản hồi**.
   - **Codex:** kiểm tra CLI tại **Cài đặt → Kiểm tra công cụ**; chọn task/prompt → **Chạy Codex chỉ đọc**; đợi hoàn tất và xem prompt/phản hồi trong lịch sử.

6. Rà soát kết quả → **Lập kế hoạch → Chờ duyệt**. Trong **Đổi trạng thái**, chọn **Kiểm thử kết quả phân tích (không sửa mã)** và nhập ghi chú gồm kết quả đã xem, lý do không cần sửa mã. Task chuyển **Đang kiểm thử**. Cần kết quả AI đã lưu thành công; chỉ nhập prompt chưa tạo bằng chứng.
7. Kiểm thử các nhận định: đối chiếu tệp/hàm, chạy test phù hợp, ghi lệnh/môi trường/kết quả và phần chưa kiểm chứng. Lưu tệp báo cáo tối đa 10 MB.
8. Chọn task → **Đính kèm kết quả test**. Ứng dụng sao chép tệp vào artifacts và tính SHA-256.
9. Chuyển **Gemini đánh giá**; bàn giao mục tiêu/báo cáo/câu hỏi cho Gemini và lưu phản hồi. Nếu chưa dùng được Gemini, ghi rõ chưa kiểm chứng và chưa nghiệm thu như đã hoàn tất đánh giá.
10. Xử lý các vấn đề, chuyển **Chờ nghiệm thu**. Người nghiệm thu đối chiếu bằng chứng → **Hoàn thành**, nhập tiêu chí đã đạt, log/tệp tham chiếu và giới hạn còn lại.
11. Xuất báo cáo Markdown nếu cần bàn giao, đọc lại trước khi chia sẻ.

Mã TASK-001 được bảo vệ chỉ đọc. Dùng luồng phân tích này; không tạo yêu cầu sửa mã cho TASK-001. [Báo cáo lịch sử](TASK-001.md) không tự được nhập vào database của bản cài mới.

## 6. Ví dụ B: thay đổi mã có phê duyệt

Thực hành lần đầu trên repository thử nghiệm. Ví dụ DEMO-FIX-01: bổ sung kiểm tra đầu vào trống.

1. Tạo task với bước tái hiện, phạm vi tệp, tiêu chí test; lập kế hoạch và chuyển **Chờ duyệt**.
2. Kiểm tra Git: có commit HEAD, không còn tệp sửa/chưa theo dõi. Người phụ trách xử lý các thay đổi có sẵn bằng quy trình Git phù hợp.
3. Trong **Phê duyệt → Yêu cầu thực thi**, chọn task, nhập **Phạm vi thay đổi** và **Hướng dẫn chính xác cho Codex**. Yêu cầu lưu URL/đường dẫn/commit gốc/nhánh dự kiến.
4. Chọn yêu cầu → **Xem & quyết định**. Đọc đầy đủ payload; nhập tên chịu trách nhiệm, ghi chú điều kiện; **Phê duyệt** hoặc **Từ chối**.
5. Giữ task ở **Chờ duyệt**, chọn request **Đã duyệt** → **Thực thi đã duyệt**. Không chuyển thủ công sang Đang thực hiện trước bước này.
6. Runner kiểm tra lại request, task, Codex, workspace, repository sạch và HEAD. Nếu hợp lệ, request được dùng một lần, task vào Đang thực hiện, nhánh agent-room/task-<id>-approval-<id> được tạo và Codex chạy sandbox workspace-write.
7. CLI thành công đưa task sang **Đang kiểm thử**. Đọc output, diff và tệp mới; mã thoát 0 chưa đủ để nghiệm thu.
8. Chạy test phù hợp, đính kèm báo cáo, lưu Gemini đánh giá và nghiệm thu như ví dụ A.
9. Commit/push/pull request/merge/deploy theo quy trình bên ngoài ứng dụng sau rà soát; ứng dụng không tự làm.

Repository/HEAD/đường dẫn đổi sau duyệt thì tạo yêu cầu mới. Request Đã sử dụng không dùng lại, kể cả khi chạy thất bại. Dừng hoặc lỗi không hoàn tác nhánh/tệp.

Khi hủy một lần thực thi đã bắt đầu, task về **Tạm dừng** và run được ghi nhận hủy. Kiểm tra nhánh/working tree, xử lý các thay đổi phù hợp rồi chuyển task về **Chờ duyệt** để xin yêu cầu mới. Hủy trước khi bắt đầu không dùng request và không tạo nhánh. Khi lỗi thực thi, kiểm tra nguyên nhân trước khi chuyển từ Thất bại về Chờ duyệt; không chạy lại bằng request đã dùng.

Phạm vi trong prompt/approval là cơ sở cho người duyệt, không phải bộ lọc kỹ thuật giới hạn sửa đúng từng tệp. Sandbox workspace-write được yêu cầu từ CLI; vẫn cần đọc diff và kiểm thử.

### Clone GitHub

Tạo dự án với URL công khai dạng https://github.com/owner/repository và đích mới bên trong workspace; tạo task liên quan. Trong **Repository → Yêu cầu duyệt clone**, chọn task cùng dự án. Trong **Phê duyệt**, xem URL/đích, duyệt và **Thực thi đã duyệt**; kiểm tra branch/commit sau clone.

Chỉ hỗ trợ GitHub HTTPS công khai, không token/thông tin đăng nhập/query/fragment. Đích chưa tồn tại, cha đã tồn tại. Clone lỗi có thể để lại thư mục dở dang; kiểm tra trước khi chọn đích khác hoặc dọn có chủ đích.

## 7. Kết quả và nghiệm thu

Chi tiết task cho xem mô tả, phụ trách, trạng thái/bước tiếp theo, lần chạy, tệp và audit. Mở một lần chạy để đọc prompt/phản hồi; phản hồi thủ công chỉ lưu được khi run đang chờ.

**Đính kèm kết quả test** chọn tệp thực tế tối đa 10 MiB (10 × 1024 × 1024 byte; giao diện có thể ghi 10 MB). Bản sao ở %LOCALAPPDATA%\AI-Agent-Room\artifacts; PostgreSQL lưu đường dẫn và SHA-256. Cần ít nhất một tệp test xác minh được để nghiệm thu. Giữ nguyên bản sao; nếu sửa/xóa/di chuyển, chọn lại tệp gốc đáng tin cậy và đính kèm lại để phục hồi bản lưu.

Báo cáo kiểm thử cần:

- Mã task, branch/commit, thời điểm, người thực hiện.
- Môi trường và cấu hình không chứa mật khẩu.
- Lệnh/bước thao tác, mong đợi và kết quả thực tế.
- Số đạt/trượt/bỏ qua, lỗi tồn tại và phần chưa kiểm chứng.

Báo cáo Markdown xuất từ ứng dụng là bản tổng hợp tại thời điểm xuất. Không tự mang theo mọi tệp đính kèm hay mã nguồn, không tự trở thành bằng chứng test. Gửi thêm tệp được phép khi bàn giao; chưa có nhập ngược Markdown để khôi phục task.

**Gemini đánh giá** là trạng thái điều phối. Người dùng cần thật sự bàn giao, đọc và lưu phản hồi; chuyển trạng thái không thay thế đánh giá độc lập.

## 8. Sao lưu và khôi phục

### Nội dung phải sao lưu

1. Database PostgreSQL, bao gồm phiên bản migration.
2. Thư mục %LOCALAPPDATA%\AI-Agent-Room\artifacts.
3. Settings và logs (kể cả log_dir riêng nếu có).
4. Repository trong workspace, nhất là nhánh và thay đổi chưa commit.
5. Biên bản gồm phiên bản ứng dụng/PostgreSQL, thời điểm, tài khoản Windows, vị trí dữ liệu; lưu bí mật bằng công cụ riêng của tổ chức.

Đóng ứng dụng và dừng tác vụ trước khi chụp database/tệp để tránh lệch thời điểm. Database không chứa nội dung mọi tệp đính kèm hoặc mã repository.

### Tạo bản sao

Sửa đường dẫn công cụ/ổ sao lưu theo máy. pg_dump cần phiên bản tương thích với PostgreSQL máy chủ:

~~~powershell
$pgBin = 'C:\Program Files\PostgreSQL\17\bin'
$backupDir = Join-Path 'E:\AgentRoomBackups' (Get-Date -Format 'yyyyMMdd-HHmmss')
New-Item -ItemType Directory -Path $backupDir
& "$pgBin\pg_dump.exe" -h 127.0.0.1 -p 5432 -U ai_agent_user -d ai_agent_room -Fc -f "$backupDir\ai_agent_room.dump"
if ($LASTEXITCODE -ne 0) { throw 'pg_dump thất bại; chưa có bản sao hợp lệ.' }
Copy-Item -LiteralPath "$env:LOCALAPPDATA\AI-Agent-Room" -Destination "$backupDir\app-data" -Recurse
Get-FileHash -LiteralPath "$backupDir\ai_agent_room.dump" -Algorithm SHA256
& "$pgBin\pg_restore.exe" --list "$backupDir\ai_agent_room.dump"
if ($LASTEXITCODE -ne 0) { throw 'Không đọc được archive PostgreSQL.' }
~~~

Nhập mật khẩu khi được hỏi, không ghi trong lệnh. Sao lưu log_dir riêng và repository theo quy trình nhóm. Bảo vệ archive vì prompt/phản hồi/log có thể chứa thông tin dự án. Đọc được danh sách archive chưa chứng minh khôi phục thành công.

### Diễn tập khôi phục trên cùng máy

Dùng database **trống mới**, không ghi đè database vận hành. Trong psql bằng tài khoản quản trị:

~~~sql
CREATE DATABASE ai_agent_room_restore_test OWNER ai_agent_user;
~~~

Khôi phục; thay THOI-DIEM-DA-SAO-LUU bằng thư mục thực tế:

~~~powershell
$pgBin = 'C:\Program Files\PostgreSQL\17\bin'
$backupDir = 'E:\AgentRoomBackups\THOI-DIEM-DA-SAO-LUU'
& "$pgBin\pg_restore.exe" -h 127.0.0.1 -p 5432 -U ai_agent_user -d ai_agent_room_restore_test --no-owner --no-privileges --exit-on-error "$backupDir\ai_agent_room.dump"
if ($LASTEXITCODE -ne 0) { throw 'Khôi phục chưa thành công.' }
~~~

1. Đóng ứng dụng, giữ bản sao app-data hiện tại.
2. Đối chiếu artifacts với bản sao. Nếu phục hồi sau mất tệp, chép tệp về đúng đường dẫn cũ; không ghi đè nội dung khác khi chưa xác minh.
3. Mở ứng dụng; đổi database trong Cài đặt thành ai_agent_room_restore_test → **Lưu & kiểm tra kết nối**.
4. Kiểm tra số lượng dự án/task, prompt/phản hồi, approval, audit và mở tệp bằng chứng. Đối chiếu SHA-256 của ít nhất một tệp với metadata.
5. Đóng/mở lại, xác nhận persistence; ghi biên bản kết quả.
6. Đổi Cài đặt về database vận hành khi xong diễn tập.

Bản restore đã có migration trong archive. Chỉ nâng migration khi ứng dụng mới cần thêm schema và đã giữ bản sao gốc.

### Chuyển máy hoặc tài khoản Windows

Đường dẫn artifacts/repository trong database là tuyệt đối. Chép app-data sang máy mới không tự cập nhật chúng. Quản trị viên cần lập ánh xạ cũ/mới, phục hồi database thử nghiệm, sao chép tệp, điều chỉnh đường dẫn artifacts bằng quy trình dữ liệu được rà soát, sửa đường dẫn dự án trong UI, rồi kiểm tra checksum và repository.

Hiện chưa có trình di chuyển đường dẫn artifacts tự động. Chưa coi chuyển máy thành công nếu chỉ nhìn thấy danh sách task.

## 9. Xử lý sự cố

| Hiện tượng | Kiểm tra và xử lý |
| --- | --- |
| py không nhận diện/setup lỗi | Cài Python có Windows launcher/PATH; chọn 3.11+; đọc lỗi thư viện và chạy lại setup. |
| psql/pg_dump không nhận diện | Gọi đường dẫn đầy đủ trong bin PostgreSQL; không liên quan .venv. |
| PostgreSQL ngoại tuyến/connection refused | Kiểm tra service, host/port/tường lửa và thử psql đúng instance. |
| Authentication failed/thiếu password | Kiểm tra user/password; đặt biến trong đúng cửa sổ mở ứng dụng rồi khởi động lại. |
| Kết nối được nhưng thiếu migration/bảng | Xác nhận database; chạy migration bằng chủ database, đọc lỗi chi tiết. |
| Biến môi trường khác nhưng DB không đổi | Sửa trường đã lưu trong Cài đặt; settings ưu tiên hơn biến host/port/name/user. |
| Không tạo được dự án/task | Kiểm tra trường bắt buộc, mã trùng, dự án được chọn, kết nối và migration. |
| Không thấy task/sai ngữ cảnh | Xóa lọc/tìm kiếm, làm mới; chọn lại đúng mã trước thao tác. |
| Repository ngoài workspace/không tồn tại | Sửa workspace/đường dẫn, kiểm tra Git và repository đã có commit. |
| Codex không thấy/thiếu exec --sandbox | Kiểm tra công cụ; cấu hình executable/CLI phù hợp; đăng nhập ngoài ứng dụng. |
| Website Online nhưng AI không dùng được | Online chỉ là TCP 443; mở trình duyệt kiểm tra tài khoản/đăng nhập/mạng. |
| Không lưu được phản hồi | Chọn run thủ công đang chờ, phản hồi không rỗng; không chọn Codex/run đã xong. |
| Không duyệt được | Chọn request đang chờ, đọc chi tiết, nhập tên; quyết định đã ghi không quyết định lại. |
| Không chạy được approval | Task ở Chờ duyệt; request chưa dùng và đúng hành động; repository sạch, HEAD/URL/path khớp, không có run khác dùng repository. |
| TASK-001 không cho sửa | Dùng luồng chỉ đọc; tạo task khác cho thay đổi mã được duyệt. |
| Không hoàn thành được | Task ở Chờ nghiệm thu; có tệp test còn nguyên và ghi chú; đọc lỗi checksum/path. |
| Hủy/quá thời gian | Đợi tiến trình dừng, xem Git status/diff/branch/output/audit; không giả định đã hoàn tác. |
| Không đóng được khi có worker | Đợi thao tác nền dừng rồi đóng lại; ứng dụng có thể yêu cầu chờ. |
| Sau crash còn run đang chạy | Chưa khôi phục tự động mọi run; đối chiếu tiến trình/Git/audit trước yêu cầu mới. |

Logs mặc định ở %LOCALAPPDATA%\AI-Agent-Room\logs\app.log hoặc log_dir đã cấu hình. Khi báo lỗi, gửi phiên bản, mã task, thời điểm, thao tác và đoạn log đã rà soát; bỏ mật khẩu/token/dữ liệu nhạy cảm. Không xóa database/settings/artifacts như bước xử lý đầu tiên.

## 10. Kiểm thử và đóng gói

~~~powershell
.\test_windows.bat
~~~

Qt tests chạy offscreen theo cấu hình test. Unit tests có database SQLite cô lập; ứng dụng khi chạy vẫn dùng PostgreSQL. Kiểm thử PostgreSQL bỏ qua khi chưa có URL test riêng.

Tạo database bằng tài khoản quản trị:

~~~sql
CREATE DATABASE ai_agent_room_test OWNER ai_agent_user;
~~~

Trong PowerShell, đặt URL chỉ đến database kết thúc _test; ví dụ username thông thường ai_agent_user:

~~~powershell
$testCredential = Get-Credential -UserName 'ai_agent_user' -Message 'Mật khẩu database kiểm thử'
$testPassword = [uri]::EscapeDataString($testCredential.GetNetworkCredential().Password)
$env:AI_AGENT_ROOM_TEST_DATABASE_URL = "postgresql+psycopg://ai_agent_user:" + $testPassword + "@127.0.0.1:5432/ai_agent_room_test"
.\test_windows.bat
Remove-Item Env:AI_AGENT_ROOM_TEST_DATABASE_URL
Remove-Variable testPassword
Remove-Variable testCredential
~~~

Không in URL thật vào log. Nếu username có ký tự đặc biệt cũng cần mã hóa username. Bộ test từ chối database không phải PostgreSQL hoặc tên không kết thúc _test. Tài khoản cần quyền migration. Chỉ dùng DB riêng không chứa dữ liệu quan trọng, dù test có dọn dữ liệu do nó tạo.

Đóng gói bằng [build_exe_windows.bat](../build_exe_windows.bat), kiểm tra thư mục bản dựng và mở EXE để thử cấu hình/migration/persistence theo [checklist](IMPLEMENTATION_PLAN.md#5-checklist-nghiệm-thu). Ghi riêng kiểm thử source, EXE, PostgreSQL và Codex; một lệnh đã đạt không chứng minh tất cả môi trường đã đạt.

## 11. Vận hành hằng ngày

- Đầu ngày: PostgreSQL kết nối, workspace đúng, không còn tác vụ dở dang chưa xử lý.
- Trước giao việc: rõ mục tiêu/phạm vi/tiêu chí, người phụ trách và Git.
- Trước duyệt: đọc đầy đủ task/repository/commit/nhánh/prompt.
- Sau chạy: đọc kết quả/diff, test, lưu bằng chứng và đánh giá độc lập.
- Trước hoàn thành: đối chiếu tiêu chí, checksum, ghi chú và giới hạn.
- Theo lịch nhóm: sao lưu DB + artifacts + repository, diễn tập restore, kiểm tra log/dung lượng.

## 12. Giới hạn cần ghi trong biên bản

Không có đăng nhập/phân quyền tài khoản ứng dụng; reviewer là tên tự nhập. AI web cần thao tác người dùng. Sandbox do CLI thực thi; phạm vi trong approval không là bộ lọc ghi từng tệp. Hủy/lỗi không tự hoàn tác và chưa bảo đảm khôi phục mọi run dở dang. PostgreSQL và tệp phải sao lưu cùng nhau. Online không xác nhận đăng nhập, CLI thành công không chứng minh chất lượng, trạng thái workflow không thay thế bằng chứng.

[Báo cáo giai đoạn](PHASE_REPORT.md) và [TASK-001](TASK-001.md) là hồ sơ lịch sử; kết quả nghiệm thu mới cần ngày, môi trường và bằng chứng riêng.
