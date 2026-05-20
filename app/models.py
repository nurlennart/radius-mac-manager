import re
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, field_validator


def _normalize(mac: str) -> str:
    clean = re.sub(r"[:\-.\s]", "", mac).lower()
    if len(clean) != 12 or not re.fullmatch(r"[0-9a-f]{12}", clean):
        raise ValueError(f"Invalid MAC address: '{mac}'")
    return clean


def _validate_length(value: Optional[str], field: str, max_len: int) -> Optional[str]:
    if value is None:
        return value
    stripped = value.strip()
    if len(stripped) > max_len:
        raise ValueError(f"{field} must not exceed {max_len} characters")
    return stripped or None


class MACCreate(BaseModel):
    mac: str
    label: str
    device_type: Optional[str] = None
    comment: Optional[str] = None
    ssids: List[str] = []

    @field_validator("mac")
    @classmethod
    def validate_mac(cls, v: str) -> str:
        return _normalize(v)

    @field_validator("label")
    @classmethod
    def validate_label(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Label must not be empty")
        if len(v) > 128:
            raise ValueError("Label must not exceed 128 characters")
        return v

    @field_validator("device_type")
    @classmethod
    def validate_device_type(cls, v: Optional[str]) -> Optional[str]:
        return _validate_length(v, "Device type", 64)

    @field_validator("comment")
    @classmethod
    def validate_comment(cls, v: Optional[str]) -> Optional[str]:
        return _validate_length(v, "Comment", 65535)

    @field_validator("ssids")
    @classmethod
    def validate_ssids(cls, v: List[str]) -> List[str]:
        for s in v:
            if len(s) > 64:
                raise ValueError(f"SSID '{s}' must not exceed 64 characters")
        return v


class MACUpdate(BaseModel):
    label: str
    device_type: Optional[str] = None
    comment: Optional[str] = None
    ssids: Optional[List[str]] = None

    @field_validator("label")
    @classmethod
    def validate_label(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Label must not be empty")
        if len(v) > 128:
            raise ValueError("Label must not exceed 128 characters")
        return v

    @field_validator("device_type")
    @classmethod
    def validate_device_type(cls, v: Optional[str]) -> Optional[str]:
        return _validate_length(v, "Device type", 64)

    @field_validator("comment")
    @classmethod
    def validate_comment(cls, v: Optional[str]) -> Optional[str]:
        return _validate_length(v, "Comment", 65535)

    @field_validator("ssids")
    @classmethod
    def validate_ssids(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is not None:
            for s in v:
                if len(s) > 64:
                    raise ValueError(f"SSID '{s}' must not exceed 64 characters")
        return v


class MACResponse(BaseModel):
    mac: str
    label: Optional[str]
    device_type: Optional[str]
    added_by: Optional[str]
    added_at: Optional[datetime] = None
    last_seen: Optional[datetime] = None
    comment: Optional[str]
    ssids: List[str] = []
    vendor: Optional[str] = None


class SsidCreate(BaseModel):
    name: str
    description: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name must not be empty")
        if len(v) > 64:
            raise ValueError("Name must not exceed 64 characters")
        return v


class SsidRename(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name must not be empty")
        if len(v) > 64:
            raise ValueError("Name must not exceed 64 characters")
        return v


class BulkMacList(BaseModel):
    macs: list[str]


class BulkSsidUpdate(BaseModel):
    macs: list[str]
    ssids: list[str]


class BulkImportRequest(BaseModel):
    text: str
    ssids: list[str] = []
