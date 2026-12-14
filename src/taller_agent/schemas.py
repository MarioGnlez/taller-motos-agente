"""Modelos de datos del presupuesto y de los resultados de las herramientas."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field


class Estado(StrEnum):
    PENDIENTE_REVISION = "pendiente_revision"
    NO_VERIFICADO = "no_verificado"
    APROBADO = "aprobado"
    EDITADO = "editado"
    RECHAZADO = "rechazado"


class TipoPeticion(StrEnum):
    MANTENIMIENTO = "mantenimiento"
    AVERIA = "averia"
    CONSULTA_PIEZA = "consulta_pieza"
    COMBINADA = "combinada"
    FUERA_DE_ALCANCE = "fuera_de_alcance"


class Moto(BaseModel):
    marca: str
    modelo: str
    anio: int | None = None
    km: int | None = None


class LineaPresupuesto(BaseModel):
    """Una pieza (precio_unitario y cantidad) o una operacion (horas de mano de obra)."""

    descripcion: str
    ref: str | None = None
    cantidad: int = Field(default=1, ge=1)
    precio_unitario: Decimal = Decimal("0")
    horas: Decimal = Decimal("0")


class Totales(BaseModel):
    subtotal: Decimal
    iva: Decimal
    total: Decimal


class Presupuesto(BaseModel):
    cliente: str | None = None
    moto: Moto
    tipo_peticion: TipoPeticion
    lineas: list[LineaPresupuesto] = Field(default_factory=list)
    subtotal: Decimal = Decimal("0")
    iva: Decimal = Decimal("0")
    total: Decimal = Decimal("0")
    observaciones: list[str] = Field(default_factory=list)
    requiere_revision_presencial: bool = True
    fuentes: list[str] = Field(default_factory=list)
    estado: Estado = Estado.PENDIENTE_REVISION


class FragmentoManual(BaseModel):
    texto: str
    fuente: str
    modelo: str
    seccion: str


class ResultadoManual(BaseModel):
    fragmentos: list[FragmentoManual]
    mensaje: str = ""


class Pieza(BaseModel):
    ref: str
    descripcion: str
    categoria: str
    modelos_compatibles: list[str]
    precio_sin_iva: Decimal
    stock: int


class ResultadoCatalogo(BaseModel):
    modelo: str | None
    piezas: list[Pieza]
    mensaje: str = ""


class ResultadoTiempo(BaseModel):
    operacion: str
    modelo: str | None
    horas: Decimal | None
    especifico: bool = False
    mensaje: str = ""


class BorradorGuardado(BaseModel):
    ruta_json: Path
    ruta_markdown: Path
    creado: datetime


class DatosPeticion(BaseModel):
    marca: str | None = None
    modelo: str | None = None
    modelo_canonico: str | None = None
    anio: int | None = None
    km: int | None = None


class IntervaloMantenimiento(BaseModel):
    modelo: str
    km: int
    intervalo: str | None
    operaciones: list[str] = Field(default_factory=list)
    no_necesarias: list[str] = Field(default_factory=list)
    notas: list[str] = Field(default_factory=list)
    fuente: str | None = None
    mensaje: str = ""


class PiezaPedida(BaseModel):
    ref: str
    cantidad: int = Field(default=1, ge=1)


class ResultadoAlternativas(BaseModel):
    ref: str
    modelo: str | None
    alternativas: list[Pieza]
    mensaje: str = ""


class ResultadoArmado(BaseModel):
    modelo: str | None
    lineas: list[LineaPresupuesto]
    totales: Totales
    observaciones: list[str] = Field(default_factory=list)
