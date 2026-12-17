"""Unit tests cho classifier và approval gate."""

from __future__ import annotations

import pytest

from cuong_agent.config import ToolAccessLevel
from cuong_agent.permissions.classifier import PermissionClassifier, classify_tool
from cuong_agent.permissions.gate import ApprovalGate, WriteWithoutApprovalError
from cuong_agent.permissions.models import ApprovalEdit, ApprovalReject, Approve


def test_default_requires_approval() -> None:
    d = classify_tool("create_article")
    assert d.access == "requires_approval"


def test_explicit_read_only() -> None:
    d = classify_tool(
        "list_articles",
        {"list_articles": ToolAccessLevel.READ_ONLY},
    )
    assert d.access == "read_only"


def test_write_without_approval_raises() -> None:
    gate = ApprovalGate(PermissionClassifier({"create_article": ToolAccessLevel.REQUIRES_APPROVAL}))
    with pytest.raises(WriteWithoutApprovalError):
        gate.assert_may_execute("create_article")


def test_approve_then_execute() -> None:
    gate = ApprovalGate(PermissionClassifier({"create_article": ToolAccessLevel.REQUIRES_APPROVAL}))
    pending = gate.register_pending("create_article", {"title": "A", "slug": "a"})
    gate.apply_decision(Approve(request_id=pending.request_id))
    args = gate.assert_may_execute("create_article", request_id=pending.request_id)
    assert args == {"title": "A", "slug": "a"}
    gate.mark_executed(pending.request_id)


def test_edit_replaces_arguments() -> None:
    gate = ApprovalGate(PermissionClassifier({"create_article": ToolAccessLevel.REQUIRES_APPROVAL}))
    pending = gate.register_pending("create_article", {"title": "A", "slug": "a"})
    gate.apply_decision(
        ApprovalEdit(
            request_id=pending.request_id,
            arguments={"title": "B", "slug": "b"},
        )
    )
    args = gate.assert_may_execute("create_article", request_id=pending.request_id)
    assert args == {"title": "B", "slug": "b"}


def test_reject_blocks_execute() -> None:
    gate = ApprovalGate(PermissionClassifier({"create_article": ToolAccessLevel.REQUIRES_APPROVAL}))
    pending = gate.register_pending("create_article", {"title": "A", "slug": "a"})
    gate.apply_decision(ApprovalReject(request_id=pending.request_id))
    with pytest.raises(WriteWithoutApprovalError):
        gate.assert_may_execute("create_article", request_id=pending.request_id)


def test_auto_approve_skips_interrupt() -> None:
    gate = ApprovalGate(
        PermissionClassifier({"create_article": ToolAccessLevel.REQUIRES_APPROVAL}),
        auto_approve=True,
    )
    assert gate.needs_interrupt("create_article") is False
    assert gate.assert_may_execute("create_article") is None


def test_read_only_no_interrupt() -> None:
    gate = ApprovalGate(PermissionClassifier({"list_articles": ToolAccessLevel.READ_ONLY}))
    assert gate.needs_interrupt("list_articles") is False


def test_approval_one_shot() -> None:
    gate = ApprovalGate(PermissionClassifier({"create_article": ToolAccessLevel.REQUIRES_APPROVAL}))
    pending = gate.register_pending("create_article", {"title": "A", "slug": "a"})
    gate.apply_decision(Approve(request_id=pending.request_id))
    gate.assert_may_execute("create_article", request_id=pending.request_id)
    with pytest.raises(WriteWithoutApprovalError):
        gate.assert_may_execute("create_article", request_id=pending.request_id)
