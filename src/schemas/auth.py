from typing import TypedDict

from pydantic import BaseModel, EmailStr, Field, model_validator


class Token(BaseModel):
    access_token: str
    token_type: str


# /posts/create_post_posts_create_post


class TokenPayload(TypedDict):
    sub: str
    role: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr = Field(max_length=120)


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


class RegistrationPendingResponse(BaseModel):
    message: str
    email: EmailStr


class VerifyEmailRequest(BaseModel):
    token: str | None = None
    email: EmailStr | None = Field(default=None, max_length=150)
    code: str | None = Field(default=None, pattern=r"^\d{6}$")

    @model_validator(mode="after")
    def validate_token_or_code(self) -> "VerifyEmailRequest":
        has_token = bool(self.token and self.token.strip())
        has_code = bool(self.email and self.code)
        if not has_token and not has_code:
            raise ValueError(
                "Provide either a verification token or both email and 6-digit code."
            )
        return self


class ResendVerificationRequest(BaseModel):
    email: EmailStr = Field(max_length=150)
