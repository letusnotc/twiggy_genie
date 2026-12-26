import re
import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, model_validator

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]

# City centres double as the default delivery point until real geocoding exists.
CITY_CENTERS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}
_CITY_ALIASES = {
    "bangalore": "Bengaluru",
    "bombay": "Mumbai",
    "new delhi": "Delhi",
    "madras": "Chennai",
    "poona": "Pune",
}
_DIET_ALIASES = {
    "vegetarian": "veg",
    "non-veg": "nonveg",
    "non_veg": "nonveg",
    "non veg": "nonveg",
    "nonvegetarian": "nonveg",
    "egg": "eggetarian",
}
# Dataset vocabulary: dairy, gluten, soy, peanut, tree_nut, egg, shellfish.
# Ambiguous words map to every allergen they might mean: over-blocking is the safe side.
_ALLERGEN_ALIASES: dict[str, tuple[str, ...]] = {
    "peanuts": ("peanut",),
    "groundnut": ("peanut",),
    "nut": ("peanut", "tree_nut"),
    "nuts": ("peanut", "tree_nut"),
    "tree nut": ("tree_nut",),
    "tree nuts": ("tree_nut",),
    "tree_nuts": ("tree_nut",),
    "milk": ("dairy",),
    "lactose": ("dairy",),
    "wheat": ("gluten",),
    "eggs": ("egg",),
    "soya": ("soy",),
    "shrimp": ("shellfish",),
    "prawn": ("shellfish",),
    "prawns": ("shellfish",),
    "crab": ("shellfish",),
    "lobster": ("shellfish",),
}


def normalize_city(v: object) -> object:
    if not isinstance(v, str):
        return v
    key = v.strip().lower()
    for city in CITY_CENTERS:
        if city.lower() == key:
            return city
    return _CITY_ALIASES.get(key, v.strip())


def normalize_diet(v: object) -> object:
    if not isinstance(v, str):
        return v
    key = v.strip().lower()
    return _DIET_ALIASES.get(key, key)


def normalize_allergens(v: object) -> object:
    if not isinstance(v, list):
        return v
    out: set[str] = set()
    for item in v:
        if not isinstance(item, str):
            return v  # let pydantic report the type error
        key = item.strip().lower()
        if key:
            out.update(_ALLERGEN_ALIASES.get(key, (key.replace(" ", "_"),)))
    return sorted(out)


CityName = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
City = Annotated[CityName, BeforeValidator(normalize_city)]
DietIn = Annotated[Diet, BeforeValidator(normalize_diet)]
# The only allergens the dataset tags dishes with; anything else could never be checked.
Allergen = Literal["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]
Allergens = Annotated[list[Allergen], BeforeValidator(normalize_allergens), Field(max_length=7)]
Budget = Annotated[int, Field(ge=0, le=100_000)]


# Places outside our six cities that people often type into an address. shortcut: a word
# list, not geocoding; replace when real address lookup exists.
_UNSERVED_PLACES = {
    "noida", "gurgaon", "gurugram", "ghaziabad", "faridabad", "kolkata", "calcutta",
    "ahmedabad", "jaipur", "lucknow", "chandigarh", "kochi", "cochin", "indore", "bhopal",
    "nagpur", "surat", "patna", "goa", "mysuru", "mysore", "coimbatore", "visakhapatnam",
    "vizag", "bhubaneswar", "kanpur", "vadodara",
}  # fmt: skip


def address_city_conflict(address: str, city: str) -> str | None:
    """The place an address names if it isn't the chosen city (we deliver within the city)."""
    text = address.lower()
    names = {c.lower(): c for c in CITY_CENTERS} | _CITY_ALIASES
    for place, canonical in names.items():
        if canonical != city and re.search(rf"\b{re.escape(place)}\b", text):
            return canonical
    for place in sorted(_UNSERVED_PLACES):
        if re.search(rf"\b{place}\b", text):
            return place.title()
    return None


def check_address(address: str, city: str) -> None:
    if place := address_city_conflict(address, city):
        raise ValueError(
            f"the address looks like it's in {place}, but the city is {city}: Twiggy delivers "
            "only within the chosen city"
        )


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field("", max_length=100)
    diet: DietIn
    allergens: Allergens = []
    city: City
    budget: Budget = 500
    address: str = Field("", max_length=300)

    @model_validator(mode="after")
    def _address_in_city(self) -> Self:
        check_address(self.address, self.city)
        return self


class SignupIn(ProfileIn):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(None, max_length=100)
    diet: DietIn | None = None
    allergens: Allergens | None = None
    city: City | None = None
    budget: Budget | None = None
    address: str | None = Field(None, max_length=300)


class EvalProfileIn(BaseModel):
    """Contract used by the graders' automated tests."""

    diet: DietIn
    allergens: Allergens = []
    city: City = "Bengaluru"
    budget: Budget = 500


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str | None
    name: str
    diet: Diet
    allergens: list[str]
    budget: int
    address: str
    city: str


class ProfileOut(BaseModel):
    """What AI clients see over MCP: what ordering needs, not who the user is."""

    model_config = ConfigDict(from_attributes=True)

    diet: Diet
    allergens: list[str]
    city: str
    budget: int
    address: str


class DeleteAccountIn(BaseModel):
    password: str = Field(max_length=128)


class TokenOut(BaseModel):
    token: str
    expires_at: datetime


class SessionOut(TokenOut):
    user: UserOut


class EvalTokenOut(BaseModel):
    token: str
