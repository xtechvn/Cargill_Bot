"""Property: normalize_message_content không bao giờ lộ block/signature ra client."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from cuong_agent.api.schemas import ChatReply
from cuong_agent.api.serialize import sse_token_text
from cuong_agent.messages_text import normalize_message_content

_LEAK_NEEDLES = (
    "'type':",
    '"type":',
    "thought_signature",
    "thoughtSignature",
    "'signature'",
    '"signature"',
    "'extras'",
    '"extras"',
    "sig_",
)

_block = st.fixed_dictionaries(
    {
        "type": st.sampled_from(["text", "thinking", "thought", "reasoning"]),
        "text": st.text(min_size=0, max_size=40),
    },
    optional={
        "thought_signature": st.just("sig_prop_leak"),
        "extras": st.just({"signature": "sig_prop_extras"}),
        "thinking": st.text(max_size=20),
    },
)

_payload = st.one_of(
    st.text(max_size=80),
    st.lists(_block, max_size=6),
    st.dictionaries(
        st.sampled_from(["type", "text", "content", "extras"]),
        st.one_of(st.text(max_size=30), st.just("text"), st.just({"signature": "sig_d"})),
        max_size=4,
    ),
    st.builds(
        lambda blocks: str(blocks),
        st.lists(_block, min_size=1, max_size=4),
    ),
    st.builds(
        lambda blocks: repr(blocks),
        st.lists(
            st.just(
                {
                    "type": "text",
                    "text": "Xin chào",
                    "extras": {"signature": "sig_repr"},
                }
            ),
            min_size=1,
            max_size=2,
        ),
    ),
    st.none(),
    st.integers(),
)


def _assert_safe(out: str) -> None:
    assert isinstance(out, str)
    for needle in _LEAK_NEEDLES:
        assert needle not in out, f"leaked {needle!r} in {out!r}"


@given(_payload)
@settings(max_examples=80, deadline=None)
def test_normalize_never_leaks_markers(payload: object) -> None:
    out = normalize_message_content(payload)
    _assert_safe(out)
    reply = ChatReply(role="assistant", text=payload)  # type: ignore[arg-type]
    _assert_safe(reply.text)
    _assert_safe(sse_token_text(payload))
