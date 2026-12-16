from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from .user import UserPublic


class PostBase(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1, max_length=15000)
    category: str = Field(min_length=1, max_length=50)


class PostCreate(PostBase):
    reading_time_min: int = Field(default=5, ge=1, le=120)


class PostUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    content: str | None = Field(default=None, min_length=1, max_length=15000)


class PostResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    content: str
    date_posted: datetime
    author_id: int
    image_file: str | None = None
    image_path: str | None = None
    author: UserPublic | None


class PaginatedPostsResponse(BaseModel):
    posts: list[PostResponse]
    total: int
    skip: int
    limit: int
    has_more: bool
