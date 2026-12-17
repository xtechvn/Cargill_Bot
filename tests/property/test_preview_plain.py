"""Property: stripped previews never contain Markdown markers."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from cuong_agent.conversations.plain_text import is_clean_preview, strip_markdown_plain

_MDISH = st.sampled_from(
    [
        "**bold**",
        "*i*",
        "__b__",
        "# Head",
        "- item",
        "`code`",
        "[x](http://y)",
        "![a](http://z)",
        "plain",
        "Xe **30G**",
        "| Biển số | Giờ |",
        "| --- | --- |",
        "| 30E45333 | 08:00 |",
        "**Hôm nay: 2 lượt**",
    ]
)


def _assert_no_md_markers(out: str) -> None:
    assert is_clean_preview(out)
    for bad in ("|", "---", "*", "#", "`"):
        assert bad not in out
    assert "](" not in out
    assert not out.lstrip().startswith("- ")


@given(st.lists(_MDISH, min_size=1, max_size=12).map(lambda xs: " ".join(xs)))
@settings(max_examples=40, deadline=None)
def test_preview_never_keeps_md_markers(raw: str) -> None:
    out = strip_markdown_plain(raw, max_chars=120)
    _assert_no_md_markers(out)


@given(
    st.lists(
        st.sampled_from(
            [
                "**Hôm nay (15/12/2026): 3 lượt đăng ký, 3 xe khác nhau**",
                "",
                "| Biển số | Giờ đăng ký | Bước |",
                "| --- | --- | --- |",
                "| 30E45333 | 08:00:00 | Đã vào nhà máy |",
                "| 61C12345 | 09:00:00 | Đã cân ra |",
                "_Tính theo giờ đăng ký_",
            ]
        ),
        min_size=3,
        max_size=8,
    ).map(lambda xs: "\n".join(xs))
)
@settings(max_examples=30, deadline=None)
def test_table_previews_never_keep_pipes(raw: str) -> None:
    out = strip_markdown_plain(raw, max_chars=120)
    _assert_no_md_markers(out)
