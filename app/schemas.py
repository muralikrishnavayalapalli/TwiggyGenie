from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints, field_validator

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}


def normalise_allergens(values: list[str]) -> list[str]:
    result = []
    for value in values:
        name = value.strip().lower().replace(" ", "_").replace("-", "_")
        aliases = {
            "tree_nuts": "tree_nut",
            "peanuts": "peanut",
            "eggs": "egg",
            "shellfishes": "shellfish",
        }
        name = aliases.get(name, name)
        if name not in ALLERGENS:
            raise ValueError(f"Unknown allergen: {value}")
        if name not in result:
            result.append(name)
    return result


Allergens = Annotated[list[str], AfterValidator(normalise_allergens)]


City = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    city: City
    diet: Diet = "veg"
    allergens: Allergens = Field(default_factory=list)
    budget: int = Field(default=500, ge=1, le=100000)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ProfileUpdate(BaseModel):
    city: City | None = None
    diet: Diet | None = None
    allergens: Allergens | None = None
    budget: int | None = Field(default=None, ge=1, le=100000)
    address: str | None = Field(default=None, max_length=300)
    address_lat: float | None = Field(default=None, ge=-90, le=90)
    address_lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("city", "diet", "allergens", "budget")
    @classmethod
    def reject_null(cls, value):
        """These fields can be left out, but they cannot be cleared."""
        if value is None:
            raise ValueError("must not be null")
        return value


class EvalTokenRequest(BaseModel):
    diet: Diet
    allergens: Allergens = Field(default_factory=list)
    city: City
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
    min_spice_level: int | None = Field(default=None, ge=0, le=5)
    max_spice_level: int | None = Field(default=None, ge=0, le=5)


class PreviewOrderRequest(BaseModel):
    approve_budget: bool = False
    approve_high_value: bool = False


class PlaceOrderRequest(BaseModel):
    confirmation_id: str | None = Field(default=None, min_length=36, max_length=36)
