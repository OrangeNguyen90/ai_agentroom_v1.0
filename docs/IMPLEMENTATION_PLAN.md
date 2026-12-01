# Kế hoạch tổ chức thực hiện và nghiệm thu

Áp dụng cho AI Agent Room Desktop 1.0, cập nhật ngày 26/11/2026. Tài liệu xác định cách tổ chức triển khai; trạng thái một hạng mục chỉ được đánh dấu đạt khi có bằng chứng tương ứng. Xem [hướng dẫn sử dụng](USER_GUIDE.md) để thực hiện thao tác cụ thể.

## 1. Mục tiêu và phạm vi

Đưa ứng dụng vào sử dụng có kiểm soát trên Windows: người mới biết bắt đầu ở đâu, tạo được dự án/task, bàn giao và xem lại kết quả AI, duyệt đúng phạm vi trước khi sửa mã, lưu bằng chứng và nghiệm thu có truy vết.

Phạm vi hiện tại: desktop một môi trường cục bộ, PostgreSQL riêng, AI web bàn giao thủ công, Codex CLI chỉ đọc hoặc ghi có duyệt, Git inspection/clone, lưu hồ sơ và xuất báo cáo. Không đưa tự động push/merge/deploy, đăng nhập nhiều người hay điều khiển phiên AI web vào tiêu chí đã hoàn thành.

## 2. Vai trò và trách nhiệm

Một người có thể kiêm nhiệm trong thử nghiệm, nhưng biên bản cần ghi rõ ai đóng vai nào.

| Vai trò | Trách nhiệm | Đầu ra phải giao |
| --- | --- | --- |
| Chủ yêu cầu | Xác định vấn đề, mục tiêu và tiêu chí chấp nhận. | Mô tả task rõ phạm vi/đầu ra. |
| Điều phối | Chia việc, phân công, giữ ngữ cảnh, theo dõi trạng thái. | Task có người phụ trách; lịch sử bàn giao đầy đủ. |
| Vận hành Windows/DB | Chuẩn bị Python/Git/PostgreSQL/workspace, migration và backup. | Biên bản cài đặt, kết nối, sao lưu/restore. |
| Người thực hiện | Phân tích hoặc chạy thay đổi đã duyệt, đọc output/diff. | Báo cáo hoặc mã trên nhánh riêng; phần chưa kiểm chứng. |
| Người phê duyệt | Đọc prompt/phạm vi/commit/nhánh và chấp thuận/từ chối. | Reviewer và quyết định có ghi chú khi cần. |
| Người kiểm thử | Chạy kiểm tra tái lập được, phân biệt pass/fail/skip. | Tệp bằng chứng thực tế kèm môi trường/lệnh/kết quả. |
| Người đánh giá độc lập | Dùng Gemini để kiểm tra lập luận, lỗi và rủi ro còn lại. | Phản hồi được lưu vào task; đề xuất xử lý. |
| Người nghiệm thu | Đối chiếu mục tiêu với bằng chứng và quyết định kết thúc. | Ghi chú nghiệm thu, giới hạn và task phát sinh. |

Tên người duyệt và phụ trách hiện là dữ liệu tự nhập/lựa chọn. Ứng dụng chưa xác thực danh tính hoặc cưỡng chế tách người duyệt khỏi người thực hiện; nhóm tự quản lý quy định này.

## 3. Trình tự triển khai

| Chặng | Công việc | Điều kiện sang chặng sau |
| --- | --- | --- |
| 1. Chuẩn bị môi trường | Cài thư viện, tạo DB/tài khoản riêng, cấu hình workspace và công cụ. | Khởi động được; DB đúng tên/user, migration thành công. |
| 2. Làm quen giao diện | Mở Hướng dẫn, Tổng quan, tạo dự án/task mẫu, tìm/lọc và xem chi tiết. | Người dùng tự tìm được bước tiếp theo, không cần nhớ ID. |
| 3. Thử luồng chỉ đọc | Bàn giao web/Codex, lưu phản hồi, review không sửa mã, đính kèm test. | Kết quả/lịch sử đúng task; có nghiệm thu phân tích. |
| 4. Thử luồng ghi có duyệt | Repository thử sạch, yêu cầu/duyệt, runner tạo nhánh, xem diff/test. | Không ghi khi chưa duyệt; HEAD/scope/branch được đối chiếu. |
| 5. Vận hành dữ liệu | Đóng/mở kiểm tra persistence, backup DB/artifacts, restore DB mới. | Mở được task và bằng chứng sau restore; checksum khớp. |
| 6. Bàn giao | Chạy source/EXE, hướng dẫn người dùng, ghi giới hạn và công việc tiếp. | Checklist có người ký, bằng chứng và ngày thực hiện. |

Không đặt lịch cố định khi chưa biết nguồn lực. Điều phối viên ước lượng thời gian từng chặng, ghi người phụ trách/ngày dự kiến và cập nhật khi hoàn thành hoặc vướng điều kiện ngoài môi trường.

## 4. Bộ hồ sơ cho mỗi task

| Hồ sơ | Nội dung tối thiểu | Nơi lưu |
| --- | --- | --- |
| Yêu cầu | Mục tiêu, phạm vi, đầu vào, đầu ra, tiêu chí, phụ trách. | Task trong PostgreSQL. |
| Kế hoạch | Phương án, bước test và tác động dự kiến. | Mô tả, prompt/phản hồi hoặc tài liệu được dẫn chiếu. |
| Bàn giao AI | Đúng mã task, prompt, phản hồi, giới hạn kiểm chứng. | Lịch sử lần chạy. |
| Phê duyệt (khi ghi) | Prompt/scope/repository/commit/branch/reviewer/quyết định. | Approval và audit. |
| Kết quả thực hiện | Output, Git status/diff; test độc lập sau khi chạy. | Lần chạy, snapshot và tệp báo cáo. |
| Bằng chứng test | Thời điểm, môi trường, lệnh/bước, mong đợi/thực tế, pass/fail/skip. | Artifact tối đa 10 MB/tệp + metadata SHA-256. |
| Đánh giá/nghiệm thu | Phản hồi Gemini, tiêu chí đạt, rủi ro còn lại, quyết định. | Run Gemini và ghi chú nghiệm thu. |
| Bản giao nộp | Báo cáo Markdown và các tệp được phép gửi. | Nơi người dùng chọn khi xuất; không thay thế backup. |

Lưu ý: báo cáo có thể ghi nhận kết quả chưa kiểm chứng. Không dùng nhãn Hoàn thành để che một tiêu chí bắt buộc chưa đạt.

## 5. Checklist nghiệm thu

Với từng hàng, ghi **ĐẠT / KHÔNG ĐẠT / CHƯA KIỂM CHỨNG / KHÔNG ÁP DỤNG**, người thực hiện, ngày, môi trường và đường dẫn bằng chứng. Những ô dưới đây là việc cần kiểm tra, không phải tuyên bố đã kiểm tra.

### Môi trường và dữ liệu

- [ ] Setup chạy trên Python 3.11+ và khởi động source không lỗi.
- [ ] Không có DB/password: vẫn mở Cài đặt/Hướng dẫn, hiển thị trạng thái có ích.
- [ ] Tài khoản DB không có SUPERUSER; kết nối đúng database riêng.
- [ ] Migration trên PostgreSQL thật thành công và chạy lại không lỗi.
- [ ] Tạo/sửa dự án, tạo/sửa/phân công task; đóng/mở vẫn còn dữ liệu.
- [ ] PostgreSQL integration tests chạy trên DB _test riêng; ghi số pass/fail/skip.
- [ ] Không có mật khẩu/token trong settings, báo cáo hoặc nội dung sẽ bàn giao.

### Giao diện và khả năng sử dụng

- [ ] Người dùng mới làm theo Hướng dẫn đến task đầu tiên được.
- [ ] Tổng quan hiển thị đúng tiến độ và dẫn đến việc cần làm.
- [ ] Tạo task chọn theo mã/tên dự án, có kiểm tra trường bắt buộc/trùng mã.
- [ ] Tìm kiếm/lọc trạng thái/dự án cho kết quả đúng; làm mới không đổi task đang thao tác.
- [ ] Từ task mở Phòng AI đúng task; prompt mẫu đọc được và chỉnh được trước khi bàn giao.
- [ ] Xem lại prompt/phản hồi, chi tiết task, artifact và audit đúng ngữ cảnh.
- [ ] Cửa sổ ở độ phân giải sử dụng thực tế vẫn đọc được nội dung và bấm được hành động.
- [ ] Giao diện sáng/tối đều đọc rõ; nội dung dài cuộn được.
- [ ] Thao tác nền có trạng thái và không gây gửi/chạy trùng khi bấm lặp.

### Luồng phân tích chỉ đọc

- [ ] Bàn giao ChatGPT/Claude/Gemini: tạo run, sao chép prompt, mở web, dán phản hồi đúng run.
- [ ] Không thể lưu phản hồi rỗng hoặc ghi đè run đã hoàn tất qua nút lưu phản hồi.
- [ ] Codex thật hỗ trợ exec --sandbox; phân tích chỉ đọc trên repository thử.
- [ ] Chờ duyệt → Đang kiểm thử chỉ khi có kết quả manual/read-only hoàn tất và ghi chú review.
- [ ] TASK-001 không thể chạy sửa mã, nhưng có thể nghiệm thu báo cáo theo luồng chỉ đọc.
- [ ] Người kiểm thử phân biệt nội dung AI suy luận với điều đã được kiểm chứng thực tế.

### Luồng có ghi và Git

- [ ] Không chạy được request chưa duyệt, đã từ chối hoặc đã dùng.
- [ ] Phê duyệt yêu cầu có đủ prompt/scope/path/URL/commit/nhánh và reviewer.
- [ ] Thay đổi HEAD/path sau duyệt bị chặn; repository bẩn bị chặn.
- [ ] Repository ngoài workspace bị chặn.
- [ ] Run hợp lệ tạo nhánh mới đúng yêu cầu; không tự push/merge/deploy.
- [ ] Xem được output/diff và tệp mới; test được chạy sau thay đổi.
- [ ] Hủy/time-out/lỗi để lại trạng thái có thể truy vết; kiểm tra Git thủ công trước chạy lại.
- [ ] Clone GitHub công khai qua duyệt; từ chối URL/đích không phù hợp.
- [ ] Clone/thực thi thất bại không làm request đã dùng trở thành có thể tái sử dụng.

### Kết quả và nghiệm thu

- [ ] Đính kèm tệp ≤ 10 MB; bản sao tồn tại và SHA-256 khớp.
- [ ] Không thể hoàn thành khi thiếu tệp test/ghi chú hoặc bằng chứng bị sửa/mất.
- [ ] Đánh giá Gemini được thực hiện và lưu, có giải quyết ý kiến quan trọng.
- [ ] Hoàn thành chỉ từ Chờ nghiệm thu, có quyết định và giới hạn rõ ràng.
- [ ] Báo cáo Markdown xuất ra đọc được, đúng task, không chứa thông tin cấm chia sẻ.
- [ ] Nhật ký phản ánh các sự kiện chính và quyết định đã ghi.

### Bản dựng và khôi phục

- [ ] Build tạo thư mục onedir đầy đủ Alembic/migration; EXE mở được.
- [ ] Thử kết nối, migration, CRUD/persistence và luồng chính trên EXE.
- [ ] Backup gồm DB + artifacts + repository + settings cần thiết.
- [ ] Restore vào DB mới và mở được hồ sơ/tệp bằng chứng, checksum khớp.
- [ ] Biên bản liệt kê thao tác đã kiểm chứng, lỗi còn lại và người chịu trách nhiệm xử lý.

## 6. Mẫu biên bản nghiệm thu

~~~text
Phiên bản ứng dụng / commit:
Ngày, người vận hành, người nghiệm thu:
Windows / Python / PostgreSQL / Git / Codex:
Database thử nghiệm (không ghi mật khẩu):
Workspace / repository / branch / commit:
Checklist: mục nào ĐẠT / KHÔNG ĐẠT / CHƯA KIỂM CHỨNG / KHÔNG ÁP DỤNG:
Lệnh/bước kiểm tra, kết quả, số pass/fail/skip:
Tệp/log/screenshot được phép lưu, SHA-256 khi phù hợp:
Lỗi/giới hạn còn lại và ảnh hưởng:
Quyết định: đủ điều kiện dùng thử / cần sửa / chưa nghiệm thu:
Người phụ trách và task tiếp theo:
~~~

## 7. Ưu tiên phát triển sau đợt này

Các mục sau là đề xuất, chưa là tính năng đã bàn giao:

1. **Khôi phục run dở dang:** đối chiếu trạng thái DB với tiến trình sau crash, hướng dẫn tiếp tục/hủy rõ ràng.
2. **Backup/restore và di chuyển máy có hỗ trợ:** kiểm tra file/checksum, ánh xạ đường dẫn artifacts và diễn tập tự động.
3. **Phân quyền thực sự:** nếu có nhiều người, thêm xác thực/reviewer identity, quy định tách vai trò và quản lý quyền DB/OS.
4. **Chính sách theo loại task:** phân biệt task phân tích/sửa mã, bằng chứng và điều kiện review theo loại.
5. **Kiểm chứng môi trường thực tế:** PostgreSQL/CLI/EXE trong CI hoặc môi trường nghiệm thu có dữ liệu và quyền được cấp.
6. **Quản lý đầu ra lớn:** xoay vòng log, thời hạn lưu, cảnh báo dung lượng và xuất gói kết quả có manifest/checksum.

Không đưa tính năng đề xuất vào trang quảng bá như đã có. Khi thực hiện, tạo task riêng với tiêu chí và bằng chứng.

## 8. Hồ sơ lịch sử

Giữ nguyên [báo cáo giai đoạn 19/11/2026](PHASE_REPORT.md) và [TASK-001](TASK-001.md). Bổ sung biên bản mới khi kiểm chứng thêm; không thay các mục NOT VERIFIED cũ thành đã đạt bằng suy luận từ kiểm thử khác.
