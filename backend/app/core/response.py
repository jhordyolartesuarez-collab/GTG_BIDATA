"""Envoltorio de respuesta consistente para toda la API (sección 24 del encargo).

success/data/errors/warnings/metadata/request_id en todas las respuestas,
tanto en éxito (ver success_response) como en error (ver exceptions -> main.py).
"""
from __future__ import annotations

import uuid
from typing import Any, Generic, Optional, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ApiError(BaseModel):
    codigo: str
    mensaje: str


class ApiResponse(BaseModel, Generic[T]):
    success: bool
    data: Optional[T] = None
    errors: list[ApiError] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    request_id: str = Field(default_factory=lambda: uuid.uuid4().hex)


def success_response(
    data: Any, warnings: Optional[list[str]] = None, metadata: Optional[dict[str, Any]] = None
) -> dict[str, Any]:
    return ApiResponse(
        success=True, data=data, warnings=warnings or [], metadata=metadata or {}
    ).model_dump(mode="json")


def error_response(codigo: str, mensaje: str, request_id: Optional[str] = None) -> dict[str, Any]:
    payload = ApiResponse(success=False, errors=[ApiError(codigo=codigo, mensaje=mensaje)])
    if request_id:
        payload.request_id = request_id
    return payload.model_dump(mode="json")
