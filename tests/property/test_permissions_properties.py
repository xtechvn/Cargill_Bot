"""Property-based tests cho classifier và approval logic."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from cuong_agent.config import ToolAccessLevel
from cuong_agent.permissions.classifier import classify_tool
from cuong_agent.permissions.gate import ApprovalGate, WriteWithoutApprovalError
from cuong_agent.permissions.models import Approve

tool_names = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters="_"),
    min_size=1,
    max_size=32,
).filter(lambda s: s.isidentifier() or s.replace("_", "a").isalnum())


@given(name=tool_names)
def test_unknown_tool_always_requires_approval(name: str) -> None:
    d = classify_tool(name, {})
    assert d.access == "requires_approval"


@given(name=tool_names)
def test_explicit_read_only_never_requires_by_default(name: str) -> None:
    d = classify_tool(name, {name: ToolAccessLevel.READ_ONLY})
    assert d.access == "read_only"


@given(name=tool_names, title=st.text(min_size=1, max_size=40))
def test_write_never_executes_without_approval_event(name: str, title: str) -> None:
    gate = ApprovalGate(
        __import__(
            "cuong_agent.permissions.classifier", fromlist=["PermissionClassifier"]
        ).PermissionClassifier({name: ToolAccessLevel.REQUIRES_APPROVAL})
    )
    raised = False
    try:
        gate.assert_may_execute(name)
    except WriteWithoutApprovalError:
        raised = True
    assert raised

    pending = gate.register_pending(name, {"title": title})
    gate.apply_decision(Approve(request_id=pending.request_id))
    args = gate.assert_may_execute(name, request_id=pending.request_id)
    assert args == {"title": title}


@given(name=tool_names)
def test_auto_approve_allows_without_request_id(name: str) -> None:
    from cuong_agent.permissions.classifier import PermissionClassifier

    gate = ApprovalGate(
        PermissionClassifier({name: ToolAccessLevel.REQUIRES_APPROVAL}),
        auto_approve=True,
    )
    assert gate.assert_may_execute(name) is None
