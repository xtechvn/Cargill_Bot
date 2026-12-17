# CMS date semantics (`GET /api/chatbot/vehicles`)

Evidence from `xtechvn/web_car_flow--chi-nhanh-binh-duong` (ChatbotApi + vehicle repo).

## TIME_RESET

- AllCode type `TIME_RESET` stores cut-off as `AllCode.UpdateTime`.
- Code defaults: **17:55** (`ChatbotBusinessDate.DefaultResetHour/Minute`). Ops may configure other values (e.g. historical **17:18** in changelog) — read live via `GET /api/chatbot/info/registration-rules` → `timeReset`.
- Board/driver SPs use window `(calendarDate + TIME_RESET − 1 day − 5 minutes) → (calendarDate + TIME_RESET)` via `ChatbotBusinessDate.CmsListWindow`.

## What `?date=X` does on vehicles list

Path: `ChatbotVehiclesController.Search` → `ChatbotVehicleQueryService.SearchCoreAsync` → `GetListVehicleInspectionSynthetic`.

When any of `date` / `fromDate` / `toDate` is set:

1. `from = FromDate ?? Date ?? ToDate`
2. `to = ToDate ?? Date ?? FromDate`
3. Repository rewrites **only** `ToDate` to `to.Date + TIME_RESET` (hour/minute from AllCode, else 17:55).
4. `FromDate` is passed as-is (typically **midnight** of the from-day).

So **`date=X` ≈ `[X 00:00, X + TIME_RESET]`**, not:

- pure calendar day `[X 00:00, X+1 00:00)`, nor
- full business window `CmsListWindow(X)`.

Registrations **after** TIME_RESET on calendar day X are **outside** `date=X`. They often appear only on **unfiltered** live boards (no date params) or under the **next** day’s window.

DTO comment calls `Date` “ngày nghiệp vụ”, but this vehicles path does **not** call `ChatbotBusinessDate.Resolve`.

## Chatbot mapping (this agent)

| User phrase | Chatbot behavior |
| --- | --- |
| hôm nay / hôm qua / dd-mm | Resolve to **calendar** `YYYY-MM-DD` |
| count / list registrations | Tool `count_registrations` fetches `fromDate=day&toDate=day+1` **and** merges unfiltered board, then filters `registerDateOnline` by **calendar day** in Python |
| Answer wording | States the resolved date (Hôm qua/Hôm nay/Ngày dd/mm/yyyy) and a plain footer: *Tính theo giờ đăng ký từ 00:00 đến 23:59 ngày …* — no API field names |

Owner expectation: “hôm nay” includes evening registrations the same calendar day (e.g. 21:14–22:40) even after TIME_RESET — calendar filter + wide fetch satisfies this without changing C#.

## Recommended CMS API change (do not implement here)

To support calendar-day queries natively:

1. Add `dateMode=calendar|cutoff` (default keep current cutoff behavior), **or**
2. Change synthetic SP/`GetListVehicleInspectionSynthetic` so `date=X` means `[X 00:00, X+1 00:00)` on `RegisterDateOnline`, **or**
3. Expose `CmsListWindow` explicitly as `businessDate=X`.

Until then, clients that need “all registrations with `RegisterDateOnline` on day X” must fetch a wider range (and/or live board) and filter in application code — as `count_registrations` does.
