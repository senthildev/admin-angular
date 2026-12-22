from __future__ import annotations

from typing import Literal

from pydantic import EmailStr, Field, field_validator

from app.schemas.common import ApiModel

Gender = Literal["male", "female", "non_binary", "other", "prefer_not_to_say", ""]
Status = Literal["active", "inactive", "suspended"]
#: Usernames: any characters except "@" (a login with "@" is read as an email) and "/" (usernames are
#: document IDs). Stored lower-case; sign-in is case-insensitive.
USERNAME_MAX = 50
USERNAME_RULE = "A username can't contain @ or /."


def username_problem(v: str) -> str | None:
    """Why `v` (already stripped and lower-cased) can't be a username, or None if it can."""
    if not v:
        return "Enter a username."
    if len(v) > USERNAME_MAX:
        return f"Usernames can be at most {USERNAME_MAX} characters."
    if "@" in v or "/" in v:
        return USERNAME_RULE
    if v in (".", "..") or (v.startswith("__") and v.endswith("__")):
        return "Choose a different username."
    return None
PHONE = r"^\+?[0-9 ()-]{6,24}$"


class UserCreate(ApiModel):
    displayName: str = Field(min_length=1, max_length=100)
    email: EmailStr
    username: str = Field("", max_length=USERNAME_MAX)
    phone: str = Field("", max_length=30)
    gender: Gender = ""
    role: str = Field("user", max_length=40)
    status: Status = "active"
    #: Optional: when empty the user gets a password-reset email to set their own.
    password: str = Field("", max_length=128)

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        v = v.strip().lower()
        if v and (problem := username_problem(v)):
            raise ValueError(problem)
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        import re
        if v and not re.match(PHONE, v):
            raise ValueError("Enter a valid phone number.")
        return v


class UserUpdate(ApiModel):
    displayName: str | None = Field(None, min_length=1, max_length=100)
    email: EmailStr | None = None
    username: str | None = Field(None, max_length=USERNAME_MAX)
    phone: str | None = Field(None, max_length=30)
    gender: Gender | None = None
    photoURL: str | None = Field(None, max_length=1000)
    address: str | None = Field(None, max_length=300)
    state: str | None = Field(None, max_length=100)
    postalCode: str | None = Field(None, max_length=20)
    country: str | None = Field(None, max_length=100)
    language: str | None = Field(None, max_length=10)
    timezone: str | None = Field(None, max_length=60)

    _u = field_validator("username")(UserCreate._username.__func__)  # type: ignore[attr-defined]
    _p = field_validator("phone")(UserCreate._phone.__func__)  # type: ignore[attr-defined]


class StatusIn(ApiModel):
    status: Status


class RoleAssignIn(ApiModel):
    role: str = Field(min_length=1, max_length=40)


class BulkIn(ApiModel):
    action: Literal["activate", "deactivate", "assign_role", "delete"]
    ids: list[str] = Field(min_length=1, max_length=100)
    role: str = Field("", max_length=40)


class NotifyIn(ApiModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field("", max_length=500)


class RoleCreate(ApiModel):
    id: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=1, max_length=60)
    description: str = Field("", max_length=300)
    permissions: list[str] = Field(default_factory=list, max_length=200)
    rank: int = Field(10, ge=1, le=99)


class RoleUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=60)
    description: str | None = Field(None, max_length=300)
    permissions: list[str] | None = Field(None, max_length=200)
    rank: int | None = Field(None, ge=1, le=99)
