"""Prompt templates preserve user context and explain the current workflow."""
from __future__ import annotations

import pytest

from app.services.workflow import TRANSITIONS
from app.ui.guidance import NEXT_STEPS, build_prompt


@pytest.mark.parametrize(
    ("agent", "expected_instruction"),
    [
        ("ChatGPT", "Làm rõ yêu cầu"),
        ("Claude", "Chưa thực hiện thay đổi"),
        ("Gemini", "Đánh giá độc lập kết quả và bằng chứng"),
        ("Codex", "Không sửa tệp hay tạo commit"),
    ],
)
def test_prompt_preserves_vietnamese_context_and_assigns_role(agent, expected_instruction):
    description = "Phạm vi: trang tìm kiếm.\nNghiệm thu: tìm được mã ĐB-123, giữ nguyên dữ liệu."
    prompt = build_prompt("ĐB-123", "Sửa tìm kiếm tiếng Việt", description, "Điện Biên · cửa hàng", agent)
    assert "Công việc: ĐB-123 — Sửa tìm kiếm tiếng Việt" in prompt
    assert "Dự án: Điện Biên · cửa hàng" in prompt
    assert description in prompt
    assert f"Vai trò {agent}:" in prompt
    assert expected_instruction in prompt
    assert "Người dùng bổ sung kết quả liên quan" in prompt
    assert "website AI không tự truy cập dữ liệu" in prompt
    assert "CHƯA KIỂM CHỨNG" in prompt
    assert "Không tự push, merge hoặc triển khai" in prompt


def test_empty_description_requests_missing_task_details():
    prompt = build_prompt("TASK-002", "Phân tích", "", "Dự án mẫu", "Claude")
    assert "(Cần bổ sung mô tả công việc)" in prompt
    assert "Mục tiêu, phạm vi và tiêu chí đã khai báo" in prompt


def test_unknown_agent_uses_requirement_clarification_as_fallback():
    prompt = build_prompt("TASK-003", "Yêu cầu mới", "Mục tiêu còn thiếu", "Mẫu", "Custom assistant")
    assert "Vai trò Custom assistant:" in prompt
    assert "Làm rõ yêu cầu" in prompt
    assert "tiêu chí nghiệm thu" in prompt


def test_every_reachable_task_state_has_next_step_guidance():
    all_states = set(TRANSITIONS).union(*(targets for targets in TRANSITIONS.values()))
    assert set(NEXT_STEPS) == all_states
    assert all(instruction.strip() for instruction in NEXT_STEPS.values())


def test_guidance_explains_review_guards_and_terminal_states():
    assert "Chỉ phân tích" in NEXT_STEPS["human_review"]
    assert "ghi chú duyệt" in NEXT_STEPS["human_review"]
    assert "tệp kết quả thật" in NEXT_STEPS["testing"]
    assert "SHA-256" in NEXT_STEPS["human_acceptance"]
    assert "Tệp bị mất hoặc thay đổi" in NEXT_STEPS["human_acceptance"]
    assert "công việc mới" in NEXT_STEPS["completed"]
    assert "công việc mới" in NEXT_STEPS["cancelled"]
