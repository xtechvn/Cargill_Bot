"""Playwright e2e: stream, markdown, error banner, driver form, axe contrast, screenshots."""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from langchain_core.messages import AIMessage

from cuong_agent.api.app import create_app
from cuong_agent.config import Settings
from cuong_agent.graph.builder import AgentRuntime, build_agent_graph
from cuong_agent.modes import ChatMode
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel, tool_call
from cuong_agent.testing.inprocess_cms import build_cms_registry

pytest.importorskip("playwright.sync_api")

ARTIFACTS = Path("/opt/cursor/artifacts")
AXE_JS = Path(__file__).parent / "vendor" / "axe.min.js"
MARKDOWN_ANSWER = """Chào anh Cường!

**Xe 30G57371** đang ở bước **Đã vào nhà máy**.

Xe đang chờ gọi cân.

| Hạng mục | Thông tin |
| --- | --- |
| Biển số | 30G57371 |
| Bước hiện tại | Đã vào nhà máy |
| Vị trí hàng đợi | 3 |
| Máng | A1 |
"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _runtime(
    tmp_path: Path,
    scripts: list[object],
    mode: ChatMode,
    *,
    stream_delay_s: float = 0.0,
    stream_split_markers: list[str] | None = None,
) -> AgentRuntime:
    registry, _ = build_cms_registry(mode=mode, enable_write_tools=False)
    model = ScriptedChatModel(
        scripts=scripts,
        stream_delay_s=stream_delay_s,
        stream_split_markers=stream_split_markers or [],
    )
    settings = Settings(
        chat_mode=mode.value,
        enable_write_tools=False,
        chat_timeout_s=30,
        llm_timeout_s=10,
    )
    graph = build_agent_graph(
        model,
        registry,
        AuditLogger(tmp_path / "a.jsonl"),
        build_memory_checkpointer(),
        chat_mode=mode,
    )
    return AgentRuntime(
        graph=graph,
        registry=registry,
        audit=AuditLogger(tmp_path / "b.jsonl"),
        settings=settings,
        chat_mode=mode,
    )


def _serve(app: object) -> Iterator[str]:
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            import urllib.request

            urllib.request.urlopen(base + "/api/health", timeout=0.2)
            break
        except Exception:
            time.sleep(0.05)
    yield base
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def staff_server(tmp_path: Path) -> Iterator[str]:
    leak = [
        {
            "type": "text",
            "text": MARKDOWN_ANSWER,
            "extras": {"signature": "sig_should_never_show"},
        }
    ]
    rt = _runtime(
        tmp_path,
        [
            tool_call("get_vehicle_by_plate", {"plate": "30G57371"}, call_id="e2e1"),
            AIMessage(content=leak),
        ],
        ChatMode.STAFF,
    )
    yield from _serve(create_app(runtime=rt, settings=rt.settings))


@pytest.fixture
def slow_staff_server(tmp_path: Path) -> Iterator[str]:
    rt = _runtime(
        tmp_path,
        [
            tool_call("get_vehicle_by_plate", {"plate": "30G57371"}, call_id="slow1"),
            MARKDOWN_ANSWER,
        ],
        ChatMode.STAFF,
        stream_delay_s=0.12,
    )
    yield from _serve(create_app(runtime=rt, settings=rt.settings))


@pytest.fixture
def driver_server(tmp_path: Path) -> Iterator[str]:
    rt = _runtime(
        tmp_path,
        ["Xe của bạn đang ở bước **Đã vào nhà máy**, chờ ở máng A2."],
        ChatMode.DRIVER,
    )
    yield from _serve(create_app(runtime=rt, settings=rt.settings))


@pytest.fixture
def error_server(tmp_path: Path) -> Iterator[str]:
    class Boom(ScriptedChatModel):
        async def _agenerate(self, *a: object, **k: object) -> object:  # type: ignore[override]
            raise RuntimeError("INVALID_ARGUMENT: boom")

        async def _astream(self, *a: object, **k: object):  # type: ignore[override]
            raise RuntimeError("INVALID_ARGUMENT: boom")
            yield  # pragma: no cover

    registry, _ = build_cms_registry()
    model = Boom(scripts=[])
    settings = Settings(enable_write_tools=False, chat_timeout_s=10)
    graph = build_agent_graph(
        model, registry, AuditLogger(tmp_path / "a.jsonl"), build_memory_checkpointer()
    )
    rt = AgentRuntime(
        graph=graph,
        registry=registry,
        audit=AuditLogger(tmp_path / "b.jsonl"),
        settings=settings,
        chat_mode=ChatMode.STAFF,
    )
    yield from _serve(create_app(runtime=rt, settings=settings))


def _browser():
    from playwright.sync_api import sync_playwright

    return sync_playwright()


def _skip_if_browser_missing(exc: BaseException) -> None:
    """Skip rõ ràng khi Chromium/Edge chưa cài (playwright install)."""
    msg = str(exc).lower()
    if any(
        n in msg
        for n in (
            "executable doesn't exist",
            "has not been downloaded",
            "has not been installed",
            "playwright install",
            "browser is not installed",
        )
    ):
        pytest.skip(
            "Chromium/Playwright browser chưa cài — chạy: "
            "python -m playwright install chromium"
        )


def _new_page(
    p: object,
    *,
    width: int,
    height: int,
    color_scheme: str,
    channel: str | None = None,
):
    launch_kwargs: dict[str, object] = {"headless": True}
    if channel:
        launch_kwargs["channel"] = channel
    try:
        browser = p.chromium.launch(**launch_kwargs)
    except Exception as exc:
        _skip_if_browser_missing(exc)
        raise
    context = browser.new_context(
        viewport={"width": width, "height": height},
        color_scheme=color_scheme,  # type: ignore[arg-type]
        locale="vi-VN",
        timezone_id="Asia/Ho_Chi_Minh",
    )
    page = context.new_page()
    page.emulate_media(color_scheme=color_scheme)  # type: ignore[arg-type]
    return browser, page


def _wait_settled(page: object) -> None:
    page.wait_for_function(
        """() => {
          const el = document.querySelector('.msg.assistant');
          return el && !el.classList.contains('streaming');
        }""",
        timeout=20000,
    )
    page.evaluate("() => document.fonts && document.fonts.ready")
    page.wait_for_timeout(400)


def _run_axe_contrast(page: object) -> None:
    page.add_script_tag(path=str(AXE_JS))
    result = page.evaluate(
        """async () => {
          const r = await axe.run(document, { runOnly: { type: 'rule', values: ['color-contrast'] } });
          return { violations: r.violations.map(v => ({
            id: v.id,
            impact: v.impact,
            nodes: v.nodes.slice(0, 8).map(n => n.html),
          })) };
        }"""
    )
    if result["violations"]:
        pytest.fail("axe color-contrast: " + json.dumps(result, ensure_ascii=False)[:2000])


def test_stream_markdown_axe_and_screenshots(staff_server: str) -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with _browser() as p:
        browser, page = _new_page(p, width=1280, height=800, color_scheme="light")
        page.goto(staff_server + "/", wait_until="networkidle")
        assert page.locator("#modeBadge").inner_text() == "Nhân viên"
        assert page.get_by_role("button", name="Hội thoại mới").count() == 1
        page.fill("#input", "Tra cứu biển số xe 30G57371")
        page.click("#send")
        page.wait_for_selector(".msg.assistant .md", timeout=15000)
        _wait_settled(page)
        body = page.locator(".msg.assistant .md").inner_text()
        assert "30G57371" in body
        assert "Đã vào nhà máy" in body or "B5" in body or "Máng" in body
        assert "factory" not in body.lower()
        assert "trough" not in body.lower()
        assert "sig_" not in body
        assert "Cột" not in body
        html = page.locator(".msg.assistant .md").inner_html()
        assert "<strong>" in html or "<b>" in html
        assert page.locator(".step-summary").is_visible()
        assert page.locator("[data-testid=step-live]").is_hidden()
        summary = page.locator(".step-summary").inner_text()
        assert "bước" in summary.lower()
        assert page.locator(".steps").is_hidden()
        _run_axe_contrast(page)
        page.screenshot(path=str(ARTIFACTS / "ui-desktop-light.png"), full_page=True)
        page.emulate_media(color_scheme="dark")
        page.wait_for_timeout(200)
        _run_axe_contrast(page)
        page.screenshot(path=str(ARTIFACTS / "ui-desktop-dark.png"), full_page=True)
        page.locator(".step-summary").click()
        assert page.locator(".steps").is_visible()
        opened = page.locator(".steps").inner_text()
        assert opened.count("Đang hiểu câu hỏi") <= 1
        browser.close()


def test_mobile_viewport_screenshot(staff_server: str) -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with _browser() as p:
        browser, page = _new_page(p, width=390, height=844, color_scheme="light")
        page.goto(staff_server + "/", wait_until="networkidle")
        assert page.locator("#btnNewChat").get_attribute("aria-label") == "Hội thoại mới"
        page.click(".chip >> nth=0")
        page.wait_for_selector(".msg.user", timeout=10000)
        _wait_settled(page)
        page.screenshot(path=str(ARTIFACTS / "ui-mobile-light.png"), full_page=True)
        page.emulate_media(color_scheme="dark")
        page.wait_for_timeout(200)
        page.screenshot(path=str(ARTIFACTS / "ui-mobile-dark.png"), full_page=True)
        browser.close()


def test_mid_stream_screenshot(slow_staff_server: str) -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with _browser() as p:
        browser, page = _new_page(p, width=1280, height=800, color_scheme="light")
        page.goto(slow_staff_server + "/", wait_until="networkidle")
        page.fill("#input", "Xe 30G57371 đang ở đâu?")
        page.click("#send")
        page.wait_for_selector("[data-testid=step-live]:not([hidden])", timeout=10000)
        page.wait_for_timeout(250)
        page.screenshot(path=str(ARTIFACTS / "ui-mid-stream.png"), full_page=True)
        live = page.locator("[data-testid=step-live]")
        assert live.is_visible()
        assert page.locator(".spinner").count() >= 1
        browser.close()


def test_error_banner_retry(error_server: str) -> None:
    with _browser() as p:
        browser, page = _new_page(p, width=1024, height=768, color_scheme="light")
        page.goto(error_server + "/", wait_until="networkidle")
        page.fill("#input", "xin chao")
        page.click("#send")
        page.wait_for_selector("#errorBanner:not([hidden])", timeout=15000)
        text = page.locator("#errorText").inner_text()
        assert text
        assert "Traceback" not in text
        assert "INVALID_ARGUMENT" not in text
        assert page.locator("#btnRetry").is_visible()
        browser.close()


def test_driver_form(driver_server: str) -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with _browser() as p:
        browser, page = _new_page(p, width=390, height=844, color_scheme="light")
        page.goto(driver_server + "/", wait_until="networkidle")
        assert page.locator("#modeBadge").inner_text() == "Tài xế"
        assert page.locator("#driverForm").is_visible()
        # Chỉ biển số - không bắt buộc SĐT
        page.fill("#driverPlate", "61C12345")
        page.click("#driverForm button[type=submit]")
        _wait_settled(page)
        body = page.locator(".msg.assistant .md").inner_text()
        assert "61C12345" in body
        assert "bước" in body.lower() or "Đã cân" in body or "nhà máy" in body.lower()
        assert "factory" not in body.lower()
        assert "weighed_in" not in body.lower()
        page.screenshot(path=str(ARTIFACTS / "ui-driver-mobile.png"), full_page=True)
        browser.close()


def _long_list_markdown(n: int = 30) -> str:
    lines = [
        "**12 lượt đăng ký, 11 xe khác nhau** (demo dài để kiểm scroll).",
        "",
        "| Biển số | Giờ đăng ký | Bước |",
        "| --- | --- | --- |",
    ]
    for i in range(1, n + 1):
        lines.append(f"| 51C{i:05d} | {8 + (i % 8):02d}:{i % 60:02d} 12/12 | Đã đăng ký |")
    lines.append("")
    lines.append(f"Dòng cuối: **ITEM-{n:02d}-LAST**")
    return "\n".join(lines)


@pytest.fixture
def long_list_server(tmp_path: Path) -> Iterator[str]:
    rt = _runtime(tmp_path, [_long_list_markdown(30)], ChatMode.STAFF)
    yield from _serve(create_app(runtime=rt, settings=rt.settings))


def _assert_last_item_above_composer(page: object) -> None:
    page.wait_for_selector("text=ITEM-30-LAST", timeout=20000)
    _wait_settled(page)
    ok = page.evaluate(
        """() => {
          const shell = document.getElementById('shell');
          const form = document.getElementById('form');
          const last = Array.from(document.querySelectorAll('.msg.assistant .md'))
            .pop();
          if (!shell || !form || !last) return false;
          // scroll to bottom hard
          shell.scrollTop = shell.scrollHeight;
          const lastRect = last.getBoundingClientRect();
          // find the last table row / marker text node parent
          const marker = Array.from(last.querySelectorAll('*'))
            .find(el => (el.textContent || '').includes('ITEM-30-LAST'));
          const target = marker || last;
          const r = target.getBoundingClientRect();
          const fr = form.getBoundingClientRect();
          return r.bottom <= fr.top - 2 && r.top >= 0;
        }"""
    )
    if not ok:
        # Retry once after hard scroll (layout settle)
        page.evaluate(
            """() => {
              const shell = document.getElementById('shell');
              if (shell) shell.scrollTop = shell.scrollHeight;
            }"""
        )
        page.wait_for_timeout(150)
        ok = page.evaluate(
            """() => {
              const form = document.getElementById('form');
              const last = Array.from(document.querySelectorAll('.msg.assistant .md')).pop();
              if (!form || !last) return false;
              const marker = Array.from(last.querySelectorAll('*'))
                .find(el => (el.textContent || '').includes('ITEM-30-LAST'));
              const r = (marker || last).getBoundingClientRect();
              const fr = form.getBoundingClientRect();
              return r.bottom <= fr.top + 4;
            }"""
        )
    assert ok, "Last list item must be fully visible above the sticky composer"


def test_long_list_scroll_desktop(long_list_server: str) -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with _browser() as p:
        browser, page = _new_page(p, width=1280, height=800, color_scheme="light")
        page.goto(long_list_server + "/", wait_until="networkidle")
        page.fill("#input", "In bảng ITEM-30-LAST")
        page.click("#send")
        _assert_last_item_above_composer(page)
        page.screenshot(path=str(ARTIFACTS / "ui-long-list-desktop.png"), full_page=True)
        browser.close()


def test_long_list_scroll_mobile(long_list_server: str) -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with _browser() as p:
        browser, page = _new_page(p, width=390, height=844, color_scheme="light")
        page.goto(long_list_server + "/", wait_until="networkidle")
        page.fill("#input", "In bảng ITEM-30-LAST")
        page.click("#send")
        _assert_last_item_above_composer(page)
        page.screenshot(path=str(ARTIFACTS / "ui-long-list-mobile.png"), full_page=True)
        browser.close()


def _registration_list_md(n: int) -> str:
    lines = [
        f"**{n} lượt đăng ký, {n} xe khác nhau**",
        "",
        "| Biển số | Giờ đăng ký | Bước |",
        "| --- | --- | --- |",
    ]
    for i in range(1, n + 1):
        lines.append(f"| 51C{i:05d} | {11 + (i % 4):02d}:{(i * 7) % 60:02d} 12/12 | Đã đăng ký |")
    lines.append("")
    lines.append(f"ROW-{n:02d}-END")
    return "\n".join(lines)


@pytest.fixture
def chunked_list_12_server(tmp_path: Path) -> Iterator[str]:
    md = _registration_list_md(12)
    # Split inside markdown table markers / list-ish boundaries
    rt = _runtime(
        tmp_path,
        [md],
        ChatMode.STAFF,
        stream_delay_s=0.01,
        stream_split_markers=["| 51C", "\n\n", "**"],
    )
    yield from _serve(create_app(runtime=rt, settings=rt.settings))


@pytest.fixture
def chunked_list_30_server(tmp_path: Path) -> Iterator[str]:
    md = _registration_list_md(30)
    rt = _runtime(
        tmp_path,
        [md],
        ChatMode.STAFF,
        stream_delay_s=0.005,
        stream_split_markers=["| 51C", "| ---", "\n"],
    )
    yield from _serve(create_app(runtime=rt, settings=rt.settings))


def _assert_list_settled(page: object, *, n: int) -> None:
    page.wait_for_selector(f"text=ROW-{n:02d}-END", timeout=25000)
    _wait_settled(page)
    body = page.locator(".msg.assistant .md").inner_text()
    assert f"ROW-{n:02d}-END" in body
    # All plate rows present
    for i in range(1, n + 1):
        assert f"51C{i:05d}" in body
    # No spinner / Stop / streaming leftovers
    assert page.locator("[data-testid=step-live]").is_hidden()
    assert page.locator("#btnStop").is_hidden()
    assert page.locator(".msg.assistant.streaming").count() == 0
    # No stray truncated ordinal artifact alone without row
    assert "Đang tổng hợp câu trả lời" not in body


@pytest.mark.parametrize("channel", [None, "msedge"], ids=["chromium", "msedge"])
def test_chunked_stream_list_12_settles(chunked_list_12_server: str, channel: str | None) -> None:
    with _browser() as p:
        try:
            browser, page = _new_page(
                p, width=1280, height=800, color_scheme="light", channel=channel
            )
        except Exception as exc:
            if channel == "msedge":
                pytest.skip(f"msedge channel unavailable: {exc}")
            raise
        page.goto(chunked_list_12_server + "/", wait_until="networkidle")
        page.fill("#input", "Liệt kê 12 dòng")
        page.click("#send")
        _assert_list_settled(page, n=12)
        browser.close()


@pytest.mark.parametrize("channel", [None, "msedge"], ids=["chromium", "msedge"])
def test_chunked_stream_list_30_settles(chunked_list_30_server: str, channel: str | None) -> None:
    with _browser() as p:
        try:
            browser, page = _new_page(
                p, width=1280, height=800, color_scheme="light", channel=channel
            )
        except Exception as exc:
            if channel == "msedge":
                pytest.skip(f"msedge channel unavailable: {exc}")
            raise
        page.goto(chunked_list_30_server + "/", wait_until="networkidle")
        page.fill("#input", "Liệt kê 30 dòng")
        page.click("#send")
        _assert_list_settled(page, n=30)
        browser.close()
