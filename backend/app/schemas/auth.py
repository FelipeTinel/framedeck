"""Pydantic schemas for authentication and user responses."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserBriefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    display_name: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    display_name: str
    is_system_admin: bool
    created_at: datetime


class BootstrapRequest(BaseModel):
    email: EmailStr
    display_name: Annotated[str, Field(min_length=2, max_length=80)]
    password: Annotated[str, Field(min_length=10, max_length=128)]


class RegisterWithInviteRequest(BaseModel):
    invite_token: Annotated[str, Field(min_length=1, max_length=256)]
    email: EmailStr
    display_name: Annotated[str, Field(min_length=2, max_length=80)]
    password: Annotated[str, Field(min_length=10, max_length=128)]


class LoginRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]


class AuthSessionResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = 900
    user: UserOut


class ResetLinkResponse(BaseModel):
    reset_url: str
    expires_at: datetime


class ResetPasswordRequest(BaseModel):
    token: Annotated[str, Field(min_length=1, max_length=256)]
    new_password: Annotated[str, Field(min_length=10, max_length=128)]
