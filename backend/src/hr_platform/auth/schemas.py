from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from hr_platform.settings import is_demo_mode


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: SecretStr = Field(min_length=1, max_length=1024)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class HRUserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    is_admin: bool


class AuthResponse(BaseModel):
    user: HRUserRead
    csrf_token: str
    demo_mode: bool = Field(default_factory=is_demo_mode)
