# MCP tool contracts

> File này được sinh từ code (`python -m cuong_agent.tools_catalog`). Không sửa tay.

Tổng số tool định nghĩa: **24**

## `count_registrations`

- Modes: staff
- Description: Đếm lượt đăng ký deterministic theo ngày lịch (registerDateOnline).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "date": {
      "type": "string"
    },
    "from_time": {
      "type": "string"
    },
    "to_time": {
      "type": "string"
    }
  },
  "required": [
    "date"
  ]
}
```

## `get_call_status`

- Modes: driver
- Description: Trạng thái gọi cân / gọi máng (biển và/hoặc 4 số cuối SĐT).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "plate": {
      "type": "string"
    },
    "phoneLast4": {
      "type": "string"
    }
  }
}
```

## `get_counts_by_stage`

- Modes: staff
- Description: Đếm số xe theo từng board/stage hiện tại.
- JSON schema:

```json
{
  "type": "object",
  "properties": {}
}
```

## `get_driver_inspection`

- Modes: driver
- Description: Đăng kiểm xe tài xế (biển và/hoặc 4 số cuối SĐT).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "plate": {
      "type": "string"
    },
    "phoneLast4": {
      "type": "string"
    }
  }
}
```

## `get_inspections_expiring`

- Modes: staff
- Description: Đăng kiểm sắp hết hạn trong N ngày (mặc định 7).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "days": {
      "type": "integer"
    }
  }
}
```

## `get_lookup`

- Modes: staff
- Description: Nhãn trạng thái theo type (VD VEHICLE_STATUS, LOAD_TYPE).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "lookup_type": {
      "type": "string"
    }
  },
  "required": [
    "lookup_type"
  ]
}
```

## `get_my_vehicle`

- Modes: driver
- Description: Xe của tài xế: biển số và/hoặc 4 số cuối SĐT (ít nhất một). Không lộ SĐT đầy đủ.
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "plate": {
      "type": "string"
    },
    "phoneLast4": {
      "type": "string"
    }
  }
}
```

## `get_obd_daily`

- Modes: staff
- Description: Danh sách OBD / kế hoạch giao hàng theo ngày (date=YYYY-MM-DD).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "date": {
      "type": "string"
    }
  }
}
```

## `get_queue_position`

- Modes: driver
- Description: Vị trí hàng đợi của xe tài xế (biển và/hoặc 4 số cuối SĐT).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "plate": {
      "type": "string"
    },
    "phoneLast4": {
      "type": "string"
    }
  }
}
```

## `get_registration_rules`

- Modes: driver
- Description: Quy tắc đăng ký công khai: khóa biển, rate-limit, giờ reset đợt.
- JSON schema:

```json
{
  "type": "object",
  "properties": {}
}
```

## `get_stats_summary`

- Modes: staff
- Description: Tổng hợp ngày: tổng xe, hoàn tất, chưa xong, countsByStage. date=YYYY-MM-DD.
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "date": {
      "type": "string"
    }
  }
}
```

## `get_trough_weights`

- Modes: staff
- Description: Lịch sử cân máng theo vehicle id (trọng lượng máng, kg).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "vehicle_id": {
      "type": "integer"
    }
  },
  "required": [
    "vehicle_id"
  ]
}
```

## `get_troughs_board`

- Modes: staff
- Description: Board máng hiện tại (xe theo máng 1-9).
- JSON schema:

```json
{
  "type": "object",
  "properties": {}
}
```

## `get_vehicle`

- Modes: driver, staff
- Description: Chi tiết một xe theo id CMS (cân, OBD, duyệt cân, ghi chú).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "vehicle_id": {
      "type": "integer"
    }
  },
  "required": [
    "vehicle_id"
  ]
}
```

## `get_vehicle_audio`

- Modes: driver, staff
- Description: Link audio gọi cân / gọi máng theo biển hoặc vehicle id.
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "plate": {
      "type": "string"
    },
    "date": {
      "type": "string"
    },
    "vehicle_id": {
      "type": "integer"
    }
  }
}
```

## `get_vehicle_by_plate`

- Modes: driver, staff
- Description: Tra cứu xe theo biển số (ưu tiên board hôm nay).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "plate": {
      "type": "string"
    },
    "page": {
      "type": "integer"
    },
    "pageSize": {
      "type": "integer"
    }
  },
  "required": [
    "plate"
  ]
}
```

## `get_vehicle_weights`

- Modes: staff
- Description: Trọng lượng chi tiết theo vehicle id: WeighInKg, WeighOutKg, NetWeightKg,
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "vehicle_id": {
      "type": "integer"
    }
  },
  "required": [
    "vehicle_id"
  ]
}
```

## `get_weighing_exceptions`

- Modes: staff
- Description: Xe có ngoại lệ / cần duyệt cân trong ngày (date=YYYY-MM-DD).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "date": {
      "type": "string"
    }
  }
}
```

## `list_lookup_types`

- Modes: staff
- Description: Danh sách loại AllCode lookup được phép.
- JSON schema:

```json
{
  "type": "object",
  "properties": {}
}
```

## `list_vehicles`

- Modes: driver, staff
- Description: Liệt kê / tìm xe trên các board CMS (stage, biển số, SĐT, ngày YYYY-MM-DD).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "plate": {
      "type": "string"
    },
    "phone": {
      "type": "string"
    },
    "stage": {
      "type": "string"
    },
    "loadType": {
      "type": "integer"
    },
    "vehicleStatus": {
      "type": "integer"
    },
    "date": {
      "type": "string"
    },
    "fromDate": {
      "type": "string"
    },
    "toDate": {
      "type": "string"
    },
    "page": {
      "type": "integer"
    },
    "pageSize": {
      "type": "integer"
    }
  }
}
```

## `list_vehicles_by_stage`

- Modes: staff
- Description: Liệt kê xe theo bước luồng: registered|factory|processing|call_scale|weighed_in|trough|weighed_out.
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "stage": {
      "type": "string"
    },
    "plate": {
      "type": "string"
    },
    "page": {
      "type": "integer"
    },
    "pageSize": {
      "type": "integer"
    }
  },
  "required": [
    "stage"
  ]
}
```

## `register_vehicle`

- Modes: staff+ENABLE_WRITE_TOOLS
- Description: Đăng ký xe mới vào CMS (ghi - cần duyệt). queueNumber = STT đăng ký (>0).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "plateNumber": {
      "type": "string"
    },
    "queueNumber": {
      "type": "integer"
    },
    "registrationTime": {
      "type": "string"
    },
    "phoneNumber": {
      "type": "string"
    },
    "customerName": {
      "type": "string"
    },
    "driverName": {
      "type": "string"
    },
    "vehicleLoad": {
      "type": "string"
    },
    "camp": {
      "type": "string"
    }
  },
  "required": [
    "plateNumber",
    "queueNumber"
  ]
}
```

## `update_vehicle_notes`

- Modes: staff+ENABLE_WRITE_TOOLS
- Description: Cập nhật ghi chú xe (ghi - cần duyệt). Chỉ field gửi lên mới ghi đè.
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "vehicle_id": {
      "type": "integer"
    },
    "protectNotes": {
      "type": "string"
    },
    "csNotes": {
      "type": "string"
    },
    "csInternalNotes": {
      "type": "string"
    },
    "note": {
      "type": "string"
    }
  },
  "required": [
    "vehicle_id"
  ]
}
```

## `update_vehicle_status`

- Modes: staff+ENABLE_WRITE_TOOLS
- Description: Cập nhật trạng thái xe theo trạm (ghi - cần duyệt).
- JSON schema:

```json
{
  "type": "object",
  "properties": {
    "vehicle_id": {
      "type": "integer"
    },
    "type": {
      "type": "integer"
    },
    "status": {
      "type": "integer"
    },
    "weight": {
      "type": "number"
    },
    "note": {
      "type": "string"
    }
  },
  "required": [
    "vehicle_id",
    "type",
    "status"
  ]
}
```
