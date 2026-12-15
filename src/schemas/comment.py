from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .user import UserPublic


class CommentCreate(BaseModel):
    content: str = Field(min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def strip_and_validate_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("O comentário não pode estar vazio.")
        return cleaned


class CommentUpdate(CommentCreate):
    pass


class CommentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    post_id: int
    content: str
    date_posted: datetime
    author: UserPublic | None
