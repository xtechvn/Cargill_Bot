"""Pydantic models khớp contract `/api/chatbot` (docs/chatbot-api.md)."""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

FlowStage = Literal[
    "registered",
    "factory",
    "processing",
    "call_scale",
    "weighed_in",
    "trough",
    "weighed_out",
    "all",
]


class ApiEnvelope[T](BaseModel):
    success: bool
    code: str = "OK"
    message: str | None = None
    data: T | None = None


class PagedResult[T](BaseModel):
    items: list[T] = Field(default_factory=list)
    page: int = 1
    pageSize: int = 20
    totalCount: int = 0
    totalPages: int = 0


class VehicleSummary(BaseModel):
    id: int
    recordNumber: int | None = None
    loadingOrder: int | None = None
    displayStt: int | None = None
    vehicleNumber: str
    customerName: str | None = None
    driverName: str | None = None
    phoneNumber: str | None = None
    vehicleStatus: int | None = None
    vehicleStatusName: str | None = None
    flowStage: str | None = None
    flowStageLabel: str | None = None
    # CMS ChatbotVehicleSummaryDto.RegisterDateOnline - naive = giờ local VN
    registerDateOnline: datetime | None = None
    vehicleArrivalDate: datetime | None = None


class ObdAttachment(BaseModel):
    """OBD gắn xe - parse tolerant."""

    model_config = {"extra": "allow"}

    delivery: int | str | None = None
    netWeight: float | None = None
    totalWeight: float | None = None
    material: str | None = None
    shipToParty: str | None = None
    shipToPartyName: str | None = None


class WeighApproval(BaseModel):
    """Kết quả duyệt cân - parse tolerant."""

    model_config = {"extra": "allow"}

    status: str | None = None  # OK | PM REVIEWED | Thiếu hàng | …
    tareDiff: float | None = None
    allowedDiff: float | None = None
    goodsType: int | None = None


class VehicleDetail(VehicleSummary):
    """Chi tiết - field bổ sung tùy CMS; giữ linh hoạt."""

    model_config = {"extra": "allow"}

    protectNotes: str | None = None
    csNotes: str | None = None
    csInternalNotes: str | None = None
    note: str | None = None
    weightIn: float | None = None
    weightOut: float | None = None
    vehicleWeightIn: float | None = None
    vehicleWeightOut: float | None = None
    obdAttachments: list[ObdAttachment] | list[dict[str, Any]] | None = None
    obdList: list[ObdAttachment] | list[dict[str, Any]] | None = None
    obdNetWeightTotal: float | None = None
    netWeightKg: float | None = None
    troughWeights: list[dict[str, Any]] | None = None
    weighApproval: WeighApproval | dict[str, Any] | None = None
    weightApproveStatus: str | None = None


class DriverVehicleView(BaseModel):
    """GET driver/my-vehicle - không lộ xe khác."""

    model_config = {"extra": "allow"}

    found: bool = True
    vehicleNumber: str | None = None
    recordNumber: int | None = None
    loadingOrder: int | None = None
    queueNumber: int | None = None
    flowStage: str | None = None
    flowStageLabel: str | None = None
    currentStage: str | None = None
    currentStageLabelVi: str | None = None
    driverName: str | None = None
    customerName: str | None = None
    registrationTime: datetime | None = None


class DriverAmbiguousMatch(BaseModel):
    """HTTP 409 AMBIGUOUS - phoneLast4 trùng nhiều biển (PR #4)."""

    model_config = {"extra": "allow"}

    matchStatus: Literal["ambiguous"] = "ambiguous"
    matchCount: int
    maskedPlates: list[str] = Field(default_factory=list)
    plates: list[str] = Field(default_factory=list)
    phones: list[str] = Field(default_factory=list)
    messageVi: str


class VehicleAudioTrip(BaseModel):
    """Một chuyến trong GET .../audio."""

    model_config = {"extra": "allow"}

    vehicleInspectionId: int | None = None
    registerDate: datetime | str | None = None
    scaleAudioUrl: str | None = None
    troughAudioUrl: str | None = None
    troughNo: int | str | None = None
    troughNumberAudioUrl: str | None = None
    scaleAudioReachable: bool | None = None
    troughAudioReachable: bool | None = None
    troughNumberAudioReachable: bool | None = None


class VehicleAudioHistoryItem(BaseModel):
    model_config = {"extra": "allow"}

    url: str | None = None
    kind: Literal["scale", "trough"] | str | None = None
    sourceInspectionId: int | None = None
    createdAt: datetime | str | None = None
    reachable: bool | None = None


class VehicleAudioResponse(BaseModel):
    """GET /vehicles/audio hoặc /vehicles/{id}/audio."""

    model_config = {"extra": "allow"}

    plate: str | None = None
    trips: list[VehicleAudioTrip] = Field(default_factory=list)
    history: list[VehicleAudioHistoryItem] = Field(default_factory=list)
    latest: dict[str, Any] = Field(default_factory=dict)
    messageVi: str | None = None


class QueuePosition(BaseModel):
    model_config = {"extra": "allow"}

    found: bool = True
    position: int | None = None
    loadingOrder: int | None = None
    totalAhead: int | None = None
    flowStage: str | None = None


class CallStatus(BaseModel):
    model_config = {"extra": "allow"}

    found: bool = True
    calledToScale: bool | None = None
    calledToTrough: bool | None = None
    troughType: int | None = None
    message: str | None = None


class DriverInspection(BaseModel):
    model_config = {"extra": "allow"}

    found: bool = True
    plateNumber: str | None = None
    status: int | None = None  # 1-4
    statusLabel: str | None = None
    expiryDate: Date | str | None = None
    daysRemaining: int | None = None


class RegistrationRules(BaseModel):
    model_config = {"extra": "allow"}

    site: str | None = "BINH_DUONG"
    plateLockMinutes: int | None = 15
    rateLimitPerMinute: int | None = 20
    timeReset: str | None = None
    notes: str | None = None


class TroughBoardItem(BaseModel):
    model_config = {"extra": "allow"}

    troughType: int | None = None
    troughLabel: str | None = None
    vehicleId: int | None = None
    vehicleNumber: str | None = None
    troughStatus: int | None = None
    troughStatusLabel: str | None = None


class WeighingException(BaseModel):
    model_config = {"extra": "allow"}

    vehicleId: int | None = None
    vehicleNumber: str | None = None
    approvalStatus: str | None = None
    tareDiff: float | None = None
    date: Date | str | None = None


class InspectionExpiring(BaseModel):
    model_config = {"extra": "allow"}

    plateNumber: str | None = None
    expiryDate: Date | str | None = None
    daysRemaining: int | None = None
    status: int | None = None
    statusLabel: str | None = None


class ObdDailyRow(BaseModel):
    model_config = {"extra": "allow"}

    delivery: int | str | None = None
    netWeight: float | None = None
    totalWeight: float | None = None
    material: str | None = None
    loadingDate: Date | str | None = None
    version: int | None = None
    vehicleNumber: str | None = None


class TroughWeight(BaseModel):
    model_config = {"extra": "allow"}

    id: int | None = None
    vehicleId: int | None = None
    weight: float | None = None
    troughCode: str | None = None
    createdAt: datetime | None = None


class CountsByStage(BaseModel):
    registered: int = 0
    factory: int = 0
    processing: int = 0
    call_scale: int = 0
    weighed_in: int = 0
    trough: int = 0
    weighed_out: int = 0


class StatsSummary(BaseModel):
    model_config = {"extra": "allow"}

    fromDate: datetime | str | None = None
    toDate: datetime | str | None = None
    totalCar: int = 0
    totalCarCompleted: int = 0
    totalCarUnfinished: int = 0
    totalCarArriving16h: int = 0
    totalCarMultipleTrough: int = 0
    totalWeightTroughType: float = 0
    totalWeightNotCompleted: float = 0
    avgTimePerCompletedCarHour: float = 0
    countsByStage: CountsByStage | dict[str, int] = Field(default_factory=CountsByStage)


class LookupItem(BaseModel):
    codeValue: int
    description: str
    type: str


class RegisterVehicleRequest(BaseModel):
    plateNumber: str = Field(min_length=1, max_length=20)
    queueNumber: int = Field(gt=0)
    registrationTime: datetime | None = None
    phoneNumber: str | None = None
    customerName: str | None = None
    driverName: str | None = None
    vehicleLoad: str | None = None
    camp: str | None = None


class RegisterVehicleResult(BaseModel):
    model_config = {"extra": "allow"}

    id: int
    alreadyExists: bool = False
    flowStage: str | None = None


class UpdateStatusRequest(BaseModel):
    type: int
    status: int
    weight: float = 0
    note: str | None = None


class UpdateNotesRequest(BaseModel):
    protectNotes: str | None = None
    csNotes: str | None = None
    csInternalNotes: str | None = None
    note: str | None = None


class ListVehiclesParams(BaseModel):
    plate: str | None = None
    phone: str | None = None
    stage: str | None = None
    loadType: int | None = None
    vehicleStatus: int | None = None
    date: Date | None = None
    fromDate: Date | None = None
    toDate: Date | None = None
    page: int = 1
    pageSize: int = 20


def envelope_to_dict(raw: dict[str, Any]) -> dict[str, Any]:
    return dict(raw)
