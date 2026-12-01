"""Vietnamese workflow guidance and local, editable prompt templates."""
from __future__ import annotations

NEXT_STEPS = {
    "created": "Bổ sung mục tiêu, phạm vi, tiêu chí hoàn thành và người phụ trách; chuyển sang Lập kế hoạch.",
    "planning": "Dùng Claude để lập kế hoạch, lưu phản hồi trong Phòng AI rồi chuyển sang Chờ duyệt.",
    "human_review": "Sửa mã: tạo yêu cầu tại Phê duyệt, xem xét rồi chọn Thực thi đã duyệt. Chỉ phân tích: lưu phản hồi AI và chọn Kiểm thử kết quả phân tích với ghi chú duyệt.",
    "execution": "Theo dõi lượt chạy trong Phòng AI. Thực thi đã duyệt tự chuyển sang Kiểm thử khi thành công; cần kiểm tra lại mọi thay đổi.",
    "testing": "Chạy kiểm thử phù hợp, đính kèm tệp kết quả thật và ghi rõ giới hạn; chuyển sang Gemini đánh giá.",
    "gemini_review": "Bàn giao kết quả và bằng chứng cho Gemini, lưu phản hồi đánh giá độc lập; sau đó chuyển sang Chờ nghiệm thu.",
    "human_acceptance": "Đọc kết quả, kiểm tra bằng chứng và SHA-256; chọn Hoàn thành rồi nhập ghi chú nghiệm thu. Tệp bị mất hoặc thay đổi sẽ không được chấp nhận.",
    "paused": "Xác định lý do tạm dừng. Quay lại Lập kế hoạch hoặc Chờ duyệt để xin duyệt thực thi mới; chỉ tiếp tục kiểm thử/đánh giá khi đã có kết quả.",
    "failed": "Mở chi tiết lượt chạy và nhật ký để tìm lỗi; quay lại Lập kế hoạch hoặc Chờ duyệt trước khi thực thi lại.",
    "completed": "Đã nghiệm thu. Có thể xem lại kết quả, bằng chứng và xuất báo cáo; tạo công việc mới cho thay đổi tiếp theo.",
    "cancelled": "Đã hủy. Lịch sử được giữ lại; tạo công việc mới nếu cần tiếp tục với phạm vi mới.",
}

ROLE_INSTRUCTIONS = {
    "ChatGPT": "Làm rõ yêu cầu, câu hỏi còn thiếu, tiêu chí nghiệm thu và tổng hợp quyết định cần người dùng xác nhận.",
    "Claude": "Lập kế hoạch từng bước, liệt kê tệp dự kiến, phụ thuộc, rủi ro, kiểm thử và cách nghiệm thu. Chưa thực hiện thay đổi.",
    "Gemini": "Đánh giá độc lập kết quả và bằng chứng được cung cấp; phân loại lỗi, đối chiếu tiêu chí, nêu phần chưa kiểm chứng và đề xuất chấp nhận hoặc làm lại.",
    "Codex": "Chỉ đọc repository để phân tích. Nêu phát hiện kèm tệp/vị trí, bằng chứng, giải pháp và kiểm thử đề xuất. Không sửa tệp hay tạo commit.",
}


def build_prompt(task_code: str, title: str, description: str, project: str, agent: str) -> str:
    return (
        f"Công việc: {task_code} — {title}\nDự án: {project}\n\n"
        f"Mục tiêu, phạm vi và tiêu chí đã khai báo:\n{description.strip() or '(Cần bổ sung mô tả công việc)'}\n\n"
        f"Vai trò {agent}:\n{ROLE_INSTRUCTIONS.get(agent, ROLE_INSTRUCTIONS['ChatGPT'])}\n\n"
        "Bối cảnh và kết quả lượt trước:\n[Người dùng bổ sung kết quả liên quan; website AI không tự truy cập dữ liệu trong ứng dụng.]\n\n"
        "Yêu cầu đầu ra:\n1. Kết quả và bằng chứng đã kiểm tra.\n2. Các bước thực hiện hoặc phát hiện theo mức ưu tiên.\n"
        "3. Kiểm thử, giới hạn và phần CHƯA KIỂM CHỨNG.\n4. Quyết định cần người phụ trách xác nhận.\n\n"
        "Không đưa mật khẩu, token hoặc dữ liệu nhạy cảm vào phản hồi. Không tự push, merge hoặc triển khai."
    )


GUIDE_HTML = """
<h2>Bắt đầu với một công việc</h2>
<p><b>1. Chuẩn bị:</b> Python 3.11+, Git, PostgreSQL 15+. Trong <a href="page:7">Cài đặt</a>,
chọn workspace cha chứa repository, lưu và kiểm tra kết nối, rồi chạy migration.
Mật khẩu lấy từ AI_AGENT_ROOM_DB_PASSWORD trong môi trường khởi chạy.</p>
<p><b>2. Tạo dự án:</b> mở <a href="page:1">Dự án</a>, nhập mã duy nhất, tên, mục tiêu,
repository URL và thư mục cục bộ. Có thể tạo dự án chưa có repository để lập kế hoạch.</p>
<p><b>3. Tổ chức:</b> trong <a href="page:2">Công việc</a>, khai báo mã, tiêu đề, phạm vi,
tiêu chí hoàn thành, ưu tiên và người phụ trách. Chọn một dòng để thấy bước tiếp theo.</p>
<p><b>4. Phối hợp AI:</b> chọn <b>Mở Phòng AI</b> từ công việc. Chọn tác nhân rồi
<b>Tạo prompt mẫu</b>; đọc và bổ sung bối cảnh trước khi bàn giao. Prompt chỉ được sao chép
khi chọn tạo bàn giao. Mở website, tự dán prompt, sau đó dùng <b>Lưu phản hồi</b> cho đúng lượt chạy.</p>
<h2>Hai cách thực hiện</h2>
<p><b>Chỉ phân tích:</b> dùng bàn giao thủ công hoặc <b>Chạy Codex chỉ đọc</b>.
Tại Chờ duyệt, cần có lượt AI hoàn tất và phản hồi không rỗng; chọn <b>Kiểm thử kết quả phân tích</b>
và nhập ghi chú duyệt. TASK-001 chỉ dùng luồng này.</p>
<p><b>Sửa mã:</b> giữ công việc ở Chờ duyệt, mở <a href="page:5">Phê duyệt</a>, tạo yêu cầu
với phạm vi và prompt chính xác. Xem repository, commit gốc, nhánh và rủi ro; nhập tên người duyệt.
Chọn <b>Thực thi đã duyệt</b>. Repository phải sạch và còn đúng commit đã duyệt;
ứng dụng tạo nhánh agent-room/... riêng. Kết quả và lỗi nằm trong chi tiết lượt chạy.</p>
<h2>Kiểm thử và nghiệm thu</h2>
<p>Chạy kiểm thử phù hợp với thay đổi; trong Công việc chọn <b>Đính kèm kết quả test</b>.
Ứng dụng sao chép tệp và lưu SHA-256. Sau kiểm thử, chuyển sang Gemini đánh giá,
lưu nhận xét, rồi Chờ nghiệm thu. Chỉ Hoàn thành khi có tệp kiểm thử còn nguyên vẹn
và ghi chú nghiệm thu. Tệp đính kèm là bằng chứng do người dùng cung cấp;
ứng dụng không tự khẳng định test đã đạt.</p>
<p>Nhấp đúp công việc để xem mô tả, các lượt AI, bằng chứng và lịch sử.
<b>Xuất báo cáo</b> tạo bản Markdown để xem lại hoặc chia sẻ có chủ đích.</p>
<h2>Vai trò và trách nhiệm</h2>
<p><b>Người phụ trách:</b> xác định mục tiêu, bổ sung bối cảnh và tổ chức kiểm thử.<br>
<b>ChatGPT:</b> làm rõ yêu cầu, tổng hợp.<br><b>Claude:</b> lập kế hoạch và kiến trúc.<br>
<b>Codex:</b> phân tích hoặc thực thi đã duyệt.<br><b>Gemini:</b> đánh giá độc lập.<br>
<b>Người duyệt/nghiệm thu:</b> kiểm tra phạm vi, kết quả và quyết định cuối.
Tên người phụ trách/người duyệt là thông tin truy vết, không phải cơ chế đăng nhập hay phân quyền.</p>
<h2>Khi gặp vấn đề</h2>
<p><b>PostgreSQL ngoại tuyến:</b> kiểm tra dịch vụ, host, port, database, tài khoản,
biến mật khẩu và quyền; ứng dụng vẫn mở để sửa Cài đặt.<br>
<b>Cần migration:</b> lưu cấu hình, sao lưu dữ liệu hiện có rồi chọn Chạy migration.<br>
<b>Không thấy Git/Codex:</b> kiểm tra PATH hoặc nhập đường dẫn executable trong Cài đặt.
Git/Codex không bắt buộc cho bàn giao thủ công.<br>
<b>Thực thi bị chặn:</b> xem trạng thái task, phê duyệt chưa dùng, repository trong workspace,
working tree sạch và commit gốc. Nếu repository đã đổi, xin duyệt yêu cầu mới.<br>
<b>Lượt chạy lỗi:</b> xem chi tiết, xử lý nguyên nhân rồi quay về Chờ duyệt để duyệt lại;
không dùng lại yêu cầu đã sử dụng.</p>
<h2>Dữ liệu và sao lưu</h2>
<p>Dữ liệu nghiệp vụ nằm trong PostgreSQL. Cấu hình, logs và tệp bằng chứng nằm tại
%LOCALAPPDATA%/AI-Agent-Room. Sao lưu cả database và thư mục artifacts.
Không đưa secrets vào prompt/báo cáo. Trạng thái website chỉ phản ánh kết nối TCP 443,
không xác nhận đăng nhập hoặc khả năng phục vụ của AI.</p>
"""
