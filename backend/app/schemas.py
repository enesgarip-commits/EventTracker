"""Pydantic schemas: the shape of JSON going in and out of the API.

FastAPI validates every request against these classes and answers
422 Unprocessable Entity when a field is missing or has the wrong type.
"""

from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from app.models import Membership, Role


class SignupIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    sms_opt_in: bool | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: EmailStr
    sms_opt_in: bool
    created_at: datetime
    # The phone number is never returned to other users (NFR-4); the
    # owner sees only whether SMS is on.


class GroupIn(BaseModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]


class JoinIn(BaseModel):
    """FR-7: join with a passcode or an invite token, never both."""

    passcode: (
        Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True)] | None
    ) = None
    invite_token: str | None = None

    @model_validator(mode="after")
    def exactly_one_code(self) -> "JoinIn":
        if (self.passcode is None) == (self.invite_token is None):
            raise ValueError("Send either a passcode or an invite token")
        return self


class GroupOut(BaseModel):
    id: int
    name: str
    created_at: datetime
    role: Role
    muted: bool
    passcode: str | None
    invite_token: str | None

    @classmethod
    def from_membership(cls, membership: Membership) -> "GroupOut":
        """FR-6: only organizers see the passcode and invite token."""
        group = membership.group
        organizer = membership.role == Role.ORGANIZER
        return cls(
            id=group.id,
            name=group.name,
            created_at=group.created_at,
            role=membership.role,
            muted=membership.muted,
            passcode=group.passcode if organizer else None,
            invite_token=group.invite_token if organizer else None,
        )


class MemberOut(BaseModel):
    """A group member as organizers see them; no email or phone (NFR-4)."""

    user_id: int
    name: str
    role: Role
    joined_at: datetime

    @classmethod
    def from_membership(cls, membership: Membership) -> "MemberOut":
        return cls(
            user_id=membership.user_id,
            name=membership.user.name,
            role=membership.role,
            joined_at=membership.joined_at,
        )


class RoleIn(BaseModel):
    role: Role


class MembershipIn(BaseModel):
    """FR-10: mute or unmute alerts from one group."""

    muted: bool
