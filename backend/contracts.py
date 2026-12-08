import re
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]

class StockItem(BaseModel):
    product_id: int = Field(gt=0, strict=True)
    quantity: int = Field(gt=0, le=100, strict=True)


class Reservation(BaseModel):
    reservation_key: str = Field(min_length=1, max_length=120)
    items: list[StockItem] = Field(min_length=1, max_length=50)


class ProductCreate(BaseModel):
    name: Text
    category: Text
    price: int = Field(gt=0, le=100000000, strict=True)
    stock: int = Field(ge=0, le=1000000, strict=True)
    image: str = Field(min_length=1, max_length=250)

    @field_validator("image")
    @classmethod
    def safe_image(cls, value):
        import re
        if not re.fullmatch(r"imagenes/[A-Za-z0-9 _./-]+\.(?:jpg|jpeg|png|webp)", value) or ".." in value:
            raise ValueError("Usa una imagen local dentro de imagenes/")
        return value


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=6, max_length=128)

    @field_validator("email")
    @classmethod
    def email_valid(cls, value):
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Correo no válido")
        return value


class RegisterRequest(Credentials):
    model_config = ConfigDict(extra="forbid")
    full_name: Text
    run: Annotated[str, StringConstraints(strip_whitespace=True, min_length=7, max_length=15)]
    address: Text

    @field_validator("run")
    @classmethod
    def run_valid(cls, value):
        if not re.fullmatch(r"[0-9.]+-[0-9kK]", value):
            raise ValueError("Formato RUN no válido")
        return value.upper()


class CreateOrderRequest(BaseModel):
    items: list[StockItem] = Field(min_length=1, max_length=50)

    @field_validator("items")
    @classmethod
    def distinct(cls, items):
        if len({i.product_id for i in items}) != len(items):
            raise ValueError("Agrupa las cantidades por producto")
        return items


class CancelOrderRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value):
        if len(value.strip()) < 5:
            raise ValueError("Motivo demasiado corto")
        return value.strip()


class PaymentRequest(BaseModel):
    order_id: int = Field(gt=0, strict=True)
    idempotency_key: str = Field(min_length=8, max_length=120, pattern=r"^[A-Za-z0-9_-]+$")


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=6, max_length=128)

