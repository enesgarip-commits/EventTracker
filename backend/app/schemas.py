"""Pydantic schemas: the shape of JSON going in and out of the API.

FastAPI validates every request against these classes and answers
422 Unprocessable Entity when a field is missing or has the wrong type.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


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
