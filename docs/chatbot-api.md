
# Chatbot API Contract (WEB.CMS)

HTTP API dành cho chatbot LangGraph / MCP tools — đọc và (có duyệt) ghi dữ liệu luồng xe Cargill Bình Dương.

**Base path:** `/api/chatbot`  
**Swagger UI:** `/swagger/chatbot` (tắt bằng `ChatbotApi:EnableSwagger=false`)  
**OpenAPI JSON:** `/swagger/chatbot/swagger.json`

> Tài liệu này dùng để sinh MCP tools phía Python. Mọi response đều theo envelope dưới đây.

---

## 1. Auth

| Thành phần | Giá trị |
|---|---|
| Header | `X-Api-Key` (đổi được qua `ChatbotApi:HeaderName`) |
| Config section | `ChatbotApi` trong `appsettings.json` (xem `WEB.CMS/appsettings.Chatbot.example.json`) |
| Cookie CMS | **Không** dùng — `[AllowAnonymous]` + API key riêng |

### Config keys

| Key | Ý nghĩa |
|---|---|
| `ChatbotApi:HeaderName` | Tên header (mặc định `X-Api-Key`) |
| `ChatbotApi:EnableSwagger` | Bật Swagger UI (mặc định `true`) |
| `ChatbotApi:DefaultPageSize` | Page size mặc định (`20`) |
| `ChatbotApi:MaxPageSize` | Giới hạn page size (`100`) |
| `ChatbotApi:Keys[]:Name` | Tên key (audit log) |
| `ChatbotApi:Keys[]:Key` | Secret — **không hardcode trong code** |
| `ChatbotApi:Keys[]:Permissions` | `["read"]` hoặc `["read","write"]` |
| `ChatbotApi:Keys[]:IsEnabled` | Bật/tắt key |

- Key chỉ có `read` → **403** khi gọi endpoint write.
- Key có `write` → được cả read lẫn write.
- Sai/thiếu key → **401**.
- Chưa cấu hình `Keys` → **401** `AUTH_NOT_CONFIGURED`.

### Envelope chung

```json
{
  "success": true,
  "code": "OK",
  "message": null,
  "data": { }
}
```

Lỗi:

```json
{
  "success": false,
  "code": "VALIDATION_ERROR",
  "message": "PlateNumber tối đa 20 ký tự",
  "data": null
}
```

### Phân trang (`data` khi list)

```json
{
  "items": [ ],
  "page": 1,
  "pageSize": 20,
  "totalCount": 42,
  "totalPages": 3
}
```

---

## 2. Flow stages (đọc)

| `stage` | Ý nghĩa | Board CMS |
|---|---|---|
| `registered` | Đăng ký online, chờ đến NM | Danh sách đăng ký |
| `factory` | B1 bảo vệ / đến NM | CartoFactory |
| `processing` | B2 CS phân loại | ProcessingIsLoading |
| `call_scale` | B3 gọi cân | CallTheScale |
| `weighed_in` | B4 cân đầu vào | WeighedInput |
| `trough` | B5 máng | CarCallList |
| `weighed_out` | B6 cân ra | ListVehicles |
| `all` | Gộp các board (dedupe theo Id) | — |

---

## 3. Endpoints — READ

### 3.1 `GET /api/chatbot/vehicles`

Tìm / liệt kê xe.

| Query | Type | Mô tả |
|---|---|---|
| `plate` | string | Biển số (partial, normalize) |
| `phone` | string | SĐT chứa chuỗi |
| `stage` | string | Xem bảng stage; mặc định `all` nếu không truyền date |
| `loadType` | int? | 0 xanh / 1 thường / 2 đỏ |
| `vehicleStatus` | int? | 0 đến NM / 1 blank / 2 rác |
| `date` | date | Ngày nghiệp vụ (dùng SP synthetic) |
| `fromDate`, `toDate` | date | Khoảng ngày (tối đa 31 ngày) |
| `page`, `pageSize` | int | Phân trang (pageSize ≤ MaxPageSize) |

**Permission:** read

**Sample**

```http
GET /api/chatbot/vehicles?stage=factory&page=1&pageSize=20
X-Api-Key: <read-or-write-key>
```

```json
{
  "success": true,
  "code": "OK",
  "data": {
    "items": [
      {
        "id": 1234,
        "recordNumber": 15,
        "loadingOrder": 3,
        "displayStt": 3,
        "vehicleNumber": "61C12345",
        "customerName": "CÔNG TY ABC",
        "driverName": "NGUYỄN VĂN A",
        "phoneNumber": "0901234567",
        "vehicleStatus": 0,
        "vehicleStatusName": "Đã đến NM",
        "flowStage": "factory",
        "flowStageLabel": "B1 — Đến nhà máy / bảo vệ"
      }
    ],
    "page": 1,
    "pageSize": 20,
    "totalCount": 1,
    "totalPages": 1
  }
}
```

---

### 3.2 `GET /api/chatbot/vehicles/{id}`

Chi tiết xe (cân, OBD, ghi chú, timestamps).

**Permission:** read  
**404** nếu không có.

```http
GET /api/chatbot/vehicles/1234
X-Api-Key: <key>
```

---

### 3.3 `GET /api/chatbot/vehicles/by-plate/{plate}`

Tra cứu theo biển số: ưu tiên board hôm nay, fallback synthetic 7 ngày.

| Query | Default |
|---|---|
| `page` | 1 |
| `pageSize` | 20 |

**Permission:** read

```http
GET /api/chatbot/vehicles/by-plate/61C12345
X-Api-Key: <key>
```

---

### 3.4 `GET /api/chatbot/vehicles/stage/{stage}`

Alias tiện cho MCP: list theo stage.

```http
GET /api/chatbot/vehicles/stage/processing?plate=61C
X-Api-Key: <key>
```

**Permission:** read

---

### 3.5 `GET /api/chatbot/vehicles/{id}/trough-weights`

Lịch sử cân máng (`TroughWeight`).

**Permission:** read

---

### 3.5b `GET /api/chatbot/vehicles/audio`

Link audio gọi cân / gọi máng theo biển (và lọc ngày tùy chọn).

| Query | Mô tả |
|---|---|
| `plate` | Biển số (bắt buộc nếu không dùng `{id}`) |
| `date` | `YYYY-MM-DD` tùy chọn |
| `top` | Số chuyến tối đa (tùy chọn) |
| `checkReachable` | Nên luôn `true` — CMS kiểm tra URL mở được |

**Permission:** read

**Errors:** `400 VALIDATION_ERROR`, `404 NOT_FOUND` (`messageVi` trong `data` hoặc `message`).

**Sample response `data`**

```json
{
  "plate": "50H75528",
  "trips": [
    {
      "vehicleInspectionId": 8263,
      "registerDate": "2026-11-12T08:28:00",
      "scaleAudioUrl": "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/audio8263_50h75528_28.mp3",
      "troughAudioUrl": "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/audio8263_50h75528_28_mang.mp3",
      "troughNo": 3,
      "troughNumberAudioUrl": "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/audio8263_50h75528_28_mangso.mp3",
      "scaleAudioReachable": true,
      "troughAudioReachable": true
    }
  ],
  "history": [
    {
      "url": "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/audio8263_50h75528_28.mp3",
      "kind": "scale",
      "sourceInspectionId": 8263,
      "createdAt": "2026-11-12T08:28:00",
      "reachable": true
    }
  ],
  "latest": {
    "scaleAudioUrl": "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/audio8263_50h75528_28.mp3",
    "troughAudioUrl": "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/audio8263_50h75528_28_mang.mp3"
  },
  "messageVi": null
}
```

Reachable có thể nằm cạnh URL (`{ "url", "reachable" }`) hoặc field `*Reachable` — client chấp nhận cả hai.

### 3.5c `GET /api/chatbot/vehicles/{id}/audio`

Cùng shape với 3.5b, theo `vehicleInspectionId`.

```
GET /api/chatbot/vehicles/8690/audio?checkReachable=true
```

**Permission:** read

MCP tool: `get_vehicle_audio(plate?, date?, vehicle_id?)` — luôn `checkReachable=true`.

---

### 3.6 `GET /api/chatbot/stats/summary`

Tổng hợp ngày (SP `SP_CountTotalVehicleInspectionSynthetic`) + `countsByStage` board hiện tại.

| Query | Mô tả |
|---|---|
| `date` | Mặc định hôm nay |

**Permission:** read

**Sample response `data`**

```json
{
  "fromDate": "2026-12-13T00:00:00",
  "toDate": "2026-12-13T00:00:00",
  "totalCar": 120,
  "totalCarCompleted": 80,
  "totalCarUnfinished": 40,
  "totalCarArriving16h": 5,
  "totalCarMultipleTrough": 3,
  "totalWeightTroughType": 1500.5,
  "totalWeightNotCompleted": 200.0,
  "avgTimePerCompletedCarHour": 1.2,
  "countsByStage": {
    "registered": 10,
    "factory": 8,
    "processing": 12,
    "call_scale": 5,
    "weighed_in": 4,
    "trough": 6,
    "weighed_out": 3
  }
}
```

Dùng cho câu hỏi: *"hôm nay có bao nhiêu xe đang chờ"* → xem `countsByStage.registered` / `factory` / `totalCarUnfinished`.

---

### 3.7 `GET /api/chatbot/stats/counts-by-stage`

Chỉ đếm theo board hiện tại.

**Permission:** read

---

### 3.8 `GET /api/chatbot/lookups`

Danh sách AllCode type được phép.

**Permission:** read

---

### 3.9 `GET /api/chatbot/lookups/{type}`

Nhãn trạng thái (VD `VEHICLE_STATUS`, `LOAD_TYPE`, …).

**Permission:** read  
**400** nếu type không trong whitelist.

```http
GET /api/chatbot/lookups/VEHICLE_STATUS
X-Api-Key: <key>
```

```json
{
  "success": true,
  "code": "OK",
  "data": [
    { "codeValue": 0, "description": "Đã đến NM", "type": "VEHICLE_STATUS" },
    { "codeValue": 1, "description": "Blank", "type": "VEHICLE_STATUS" },
    { "codeValue": 2, "description": "Rác", "type": "VEHICLE_STATUS" }
  ]
}
```

---

## 4. Endpoints — WRITE

Mọi write đều ghi audit: key name, thời điểm, payload, kết quả (ILogger + Telegram `LogHelper`).

### 4.1 `POST /api/chatbot/vehicles/register`

Đăng ký xe — cùng `RegistrationImportService.ImportIfNotExistsAsync` với n8n (chống trùng STT + biển trong 12h).

**Permission:** write

**Body**

```json
{
  "plateNumber": "61C12345",
  "queueNumber": 42,
  "registrationTime": "2026-12-13T08:30:00+07:00",
  "phoneNumber": "0901234567",
  "customerName": "CÔNG TY ABC",
  "driverName": "NGUYỄN VĂN A",
  "vehicleLoad": "20",
  "camp": ""
}
```

| Field | Bắt buộc | Ghi chú |
|---|---|---|
| `plateNumber` | Có | ≤ 20 |
| `queueNumber` | Có | > 0 (STT đăng ký) |
| `registrationTime` | Không | Mặc định `DateTime.Now` |
| còn lại | Không | |

**Response codes:** `INSERTED` | `DUPLICATE` | `VALIDATION_ERROR` | `SQL_INSERT_FAILED`

```json
{
  "success": true,
  "code": "INSERTED",
  "message": "Đăng ký xe thành công",
  "data": { "id": 1234, "alreadyExists": false, "flowStage": "registered" }
}
```

---

### 4.2 `POST /api/chatbot/vehicles/{id}/status`

Cập nhật trạng thái — **cùng rule** `CarController.UpdateStatus` cho các type được phép.

**Permission:** write

**Body**

```json
{
  "type": 1,
  "status": 0,
  "weight": 0,
  "note": "Xe đến cổng 1"
}
```

| `type` | Station | Field cập nhật | `status` thường dùng |
|---|---|---|---|
| **1** | B1 bảo vệ | `VehicleStatus` (+ `VehicleArrivalDate`, gán `LoadingOrder` khi đến NM) | `0` đến NM, `1` blank, `2` rác |
| **2** | B2 phân loại | `LoadType` (+ Rank map) | `0` xanh, `1` thường, `2` đỏ |
| **8** | B2 hoàn tất TC | `LoadingStatus` | `0` đã HTTC, `1` blank |
| **3** | B3 gọi cân | `VehicleWeighingType` | `0` đã vào cân, `1` blank |
| **9** | B4 cân vào | `VehicleWeighedstatus` | `0` đã cân xong, `1` blank |
| **7** | B6 cân ra | `VehicleWeighingStatus` | `0` đã cân ra, `1` quay lại KT, `2` blank |

**Không hỗ trợ qua chatbot:** type **4 / 6** (chọn máng / thao tác máng) — dùng UI CMS (rule một xe / máng phức tạp).

Guards giống UI (ví dụ type 1 bị chặn nếu đã HTTC; type 3 bị chặn nếu đã cân đầu vào…).

```http
POST /api/chatbot/vehicles/1234/status
X-Api-Key: <write-key>
Content-Type: application/json

{ "type": 1, "status": 0, "note": "Đã check giấy tờ" }
```

---

### 4.3 `PATCH /api/chatbot/vehicles/{id}/notes`

Cập nhật ghi chú (chỉ field gửi lên mới ghi đè).

**Permission:** write

```json
{
  "protectNotes": "Ghi chú bảo vệ",
  "csNotes": "Ghi chú CS",
  "csInternalNotes": "Nội bộ",
  "note": "Ghi chú chung"
}
```

Cần ≥ 1 field.

---

## 5. HTTP status & code

| HTTP | `code` (thường gặp) | Ý nghĩa |
|---|---|---|
| 200 | `OK`, `INSERTED`, `DUPLICATE`, `UPDATED` | Thành công |
| 400 | `VALIDATION_ERROR`, `BUSINESS_RULE`, `INVALID_TYPE` | Sai input / rule nghiệp vụ |
| 401 | `UNAUTHORIZED`, `AUTH_NOT_CONFIGURED` | Sai/thiếu key |
| 403 | `FORBIDDEN` | Key không có quyền write |
| 404 | `NOT_FOUND` | Không có xe |
| 500 | `SERVER_ERROR`, `SQL_INSERT_FAILED`, `UPDATE_FAILED` | Lỗi hệ thống |

---

## 6. Gợi ý map MCP tools (Python)

| Tool name | Method + route | R/W |
|---|---|---|
| `list_vehicles` | `GET /api/chatbot/vehicles` | read |
| `get_vehicle` | `GET /api/chatbot/vehicles/{id}` | read |
| `get_vehicle_by_plate` | `GET /api/chatbot/vehicles/by-plate/{plate}` | read |
| `list_vehicles_by_stage` | `GET /api/chatbot/vehicles/stage/{stage}` | read |
| `get_trough_weights` | `GET /api/chatbot/vehicles/{id}/trough-weights` | read |
| `get_vehicle_audio` | `GET /api/chatbot/vehicles/audio` hoặc `GET /api/chatbot/vehicles/{id}/audio` | read |
| `get_stats_summary` | `GET /api/chatbot/stats/summary` | read |
| `get_counts_by_stage` | `GET /api/chatbot/stats/counts-by-stage` | read |
| `list_lookup_types` | `GET /api/chatbot/lookups` | read |
| `get_lookup` | `GET /api/chatbot/lookups/{type}` | read |
| `register_vehicle` | `POST /api/chatbot/vehicles/register` | write |
| `update_vehicle_status` | `POST /api/chatbot/vehicles/{id}/status` | write |
| `update_vehicle_notes` | `PATCH /api/chatbot/vehicles/{id}/notes` | write |

Write tools nên yêu cầu **user duyệt tường minh** trước khi gọi.

---

## 7. Quyết định / hạn chế cần biết

1. **STT (`queueNumber`)** khi đăng ký qua chatbot: caller phải cấp — API không tự cấp số Redis như FE `registerV2`. Có thể tích hợp cấp số sau nếu cần.
2. **Thao tác máng (B5 type 4/6)** cố ý không expose — tránh xung đột một xe / một máng.
3. **Phân trang** của list board: SP hiện tại không OFFSET; API paginate in-memory sau khi lấy board (đủ cho quy mô nhà máy / ngày).
4. **Cân số (VehicleWeightIn/Out, multi-SKU)** chưa có endpoint ghi riêng — đọc có trong detail; ghi cân vẫn qua UI cân.
5. Key chatbot **tách** khỏi `RegistrationConsumer:ApiKey` (n8n).


