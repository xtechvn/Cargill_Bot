"""Group conversations for the left nav: Hôm nay / Hôm qua / 7 ngày trước / Cũ hơn."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from cuong_agent.conversations.models import Conversation, ConversationListItem

GroupKey = Literal["today", "yesterday", "week", "older"]

GROUP_LABELS_VI: dict[GroupKey, str] = {
    "today": "Hôm nay",
    "yesterday": "Hôm qua",
    "week": "7 ngày trước",
    "older": "Cũ hơn",
}


def group_for_updated_at(
    updated_at: datetime, *, today: date | None = None, tz_name: str = "Asia/Ho_Chi_Minh"
) -> GroupKey:
    tz = ZoneInfo(tz_name)
    local = updated_at
    if updated_at.tzinfo is None:
        local = updated_at.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
    else:
        local = updated_at.astimezone(tz)
    day = local.date()
    base = today or datetime.now(tz).date()
    if day == base:
        return "today"
    if day == base - timedelta(days=1):
        return "yesterday"
    if day >= base - timedelta(days=7):
        return "week"
    return "older"


def to_list_item(
    conv: Conversation, *, today: date | None = None, tz_name: str = "Asia/Ho_Chi_Minh"
) -> ConversationListItem:
    return ConversationListItem(
        id=conv.id,
        title=conv.title,
        updated_at=conv.updated_at,
        created_at=conv.created_at,
        last_message_preview=conv.last_message_preview,
        message_count=conv.message_count,
        mode=conv.mode,
        group=group_for_updated_at(conv.updated_at, today=today, tz_name=tz_name),
    )
