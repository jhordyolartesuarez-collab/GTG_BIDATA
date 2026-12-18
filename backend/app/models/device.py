from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

EstadoDispositivo = Literal["PENDIENTE", "APROBADO", "RECHAZADO", "VENCIDO", "REVOCADO"]


class DevicePublic(BaseModel):
    """Vista de un dispositivo para la pantalla de administración.

    Solo información útil para que una persona lo reconozca. NUNCA incluye el
    token (ni siquiera su hash): el identificador que se expone es
    `device_id`, que sirve para actuar sobre él pero no para autenticarse.
    """

    device_id: str
    nombre: Optional[str] = None
    estado: EstadoDispositivo
    es_principal: bool
    tipo: Optional[str] = None
    navegador: Optional[str] = None
    sistema_operativo: Optional[str] = None
    #: IP registrada para auditoría. Aproximada: detrás de Tailscale Funnel es
    #: la del proxy, no la del operador.
    ip: Optional[str] = None
    solicitado_at: str
    resuelto_at: Optional[str] = None
    resuelto_por: Optional[str] = None
    expira_at: Optional[str] = None
    ultimo_acceso_at: Optional[str] = None
    #: true si este es el dispositivo desde el que se está mirando la lista.
    es_este_dispositivo: bool = False
    #: Usuario que lo marcó como «Es mi celular» (confirma sus ingresos ahí).
    celular_de: Optional[str] = None


class DeviceListResponse(BaseModel):
    dispositivos: list[DevicePublic] = Field(default_factory=list)
    pendientes: int = 0
    hay_principal: bool = False


class DeviceEventPublic(BaseModel):
    evento: str
    actor: Optional[str] = None
    detalle: Optional[str] = None
    timestamp: str


class RenameDeviceRequest(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)


class DeviceRecoveryRequest(BaseModel):
    """Alta del primer celular principal y recuperación posterior. Exige
    credenciales válidas ADEMÁS del código: el código por sí solo no basta."""

    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1)
    codigo: str = Field(min_length=1, max_length=64)
    nombre: Optional[str] = Field(default=None, max_length=80)


class DeviceStatus(BaseModel):
    """Lo que ve un dispositivo sobre sí mismo tras intentar iniciar sesión."""

    estado: EstadoDispositivo
    mensaje: str
    es_principal: bool = False
