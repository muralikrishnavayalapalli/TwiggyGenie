from typing import Literal

from pydantic import BaseModel, EmailStr, Field

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    city: str = Field(min_length=2, max_length=80)
    diet: Diet = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, ge=1, le=100000)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ProfileUpdate(BaseModel):
    city: str | None = Field(default=None, min_length=2, max_length=80)
    diet: Diet | None = None
    allergens: list[str] | None = None
    budget: int | None = Field(default=None, ge=1, le=100000)
    address: str | None = Field(default=None, max_length=300)
    address_lat: float | None = Field(default=None, ge=-90, le=90)
    address_lng: float | None = Field(default=None, ge=-180, le=180)


class EvalTokenRequest(BaseModel):
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=2, max_length=80)
    budget: int = Field(default=500, ge=1, le=100000)


class CartItemRequest(BaseModel):
    dish_id: str = Field(min_length=5, max_length=8)
    quantity: int = Field(default=1, ge=1, le=99)


class QuantityUpdate(BaseModel):
    quantity: int = Field(ge=1, le=99)


class SearchFilters(BaseModel):
    city: str | None = None
    cuisine: str | None = None
    diet: Diet | None = None
    max_price: int | None = Field(default=None, ge=0)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    max_eta_minutes: int | None = Field(default=None, ge=1, le=300)
    query: str | None = None
