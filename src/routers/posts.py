from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from image_utils import delete_post_image, process_post_image, upload_post_image
from src.auth import get_admin_user
from src.config import settings
from src.database import get_db
from src.html_sanitizer import sanitize_post_html
from src.models import Post, User
from src.schemas.post import (
    PaginatedPostsResponse,
    PostCreate,
    PostResponse,
    PostUpdate,
)

router = APIRouter(
    prefix="/api/posts",
    tags=["posts"],
)


@router.post("/", response_model=PostResponse, status_code=status.HTTP_201_CREATED)
async def create_post(
    title: Annotated[str, Form()],
    content: Annotated[str, Form()],
    category: Annotated[str, Form()],
    reading_time_min: Annotated[int | None, Form()] = None,
    image: Annotated[UploadFile | None, File()] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    sanitized_content = sanitize_post_html(content)
    if not sanitized_content:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="O conteúdo da publicação não pode ficar vazio.",
        )

    post_data = PostCreate(
        title=title.strip(),
        content=sanitized_content,
        category=category.strip(),
        reading_time_min=reading_time_min if reading_time_min is not None else 5,
    )

    image_filename = None
    if image and image.filename:
        try:
            image_bytes = await image.read(settings.max_upload_size_bytes + 1)
            if len(image_bytes) > settings.max_upload_size_bytes:
                max_size_mb = settings.max_upload_size_bytes // (1024 * 1024)
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"File too large. Maximum size is {max_size_mb}MB",
                )
            processed_bytes, image_filename = await run_in_threadpool(
                process_post_image, image_bytes
            )
            await upload_post_image(processed_bytes, image_filename)
        except (UnidentifiedImageError, Image.DecompressionBombError):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Arquivo inválido. Envie uma imagem válida.",
            )

    new_post = Post(
        **post_data.model_dump(),
        author_id=current_user.id,
        image_file=image_filename,
    )
    db.add(new_post)
    await db.commit()

    query = (
        select(Post).options(selectinload(Post.author)).where(Post.id == new_post.id)
    )
    result = await db.execute(query)
    return result.scalars().first()


@router.get("/", response_model=PaginatedPostsResponse, status_code=status.HTTP_200_OK)
async def list_posts_api(
    db: Annotated[AsyncSession, Depends(get_db)],
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 5,
):
    count_result = await db.execute(select(func.count()).select_from(Post))
    total = count_result.scalar() or 0

    posts_query = (
        select(Post)
        .options(selectinload(Post.author))
        .order_by(Post.id.desc())
        .limit(limit)
        .offset(skip)
    )

    result = await db.execute(posts_query)

    posts = result.scalars().all()

    has_more = skip + len(posts) < total

    return PaginatedPostsResponse(
        posts=[PostResponse.model_validate(post) for post in posts],
        total=total,
        skip=skip,
        limit=limit,
        has_more=has_more,
    )


@router.get("/{post_id}", response_model=PostResponse, status_code=status.HTTP_200_OK)
async def get_post_api(post_id: int, db: AsyncSession = Depends(get_db)):
    query = select(Post).options(selectinload(Post.author)).where(Post.id == post_id)
    result = await db.execute(query)
    post = result.scalars().first()

    if not post:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Post not found!"
        )

    return post


@router.patch("/{post_id}", response_model=PostResponse)
async def update_post(
    post_id: int,
    post_update: PostUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    query = select(Post).options(selectinload(Post.author)).where(Post.id == post_id)
    result = await db.execute(query)
    db_post = result.scalars().first()

    if not db_post:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Post not found"
        )

    if db_post.author_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to perform requested action",
        )

    update_data = post_update.model_dump(exclude_unset=True)
    if "content" in update_data and update_data["content"] is not None:
        sanitized_content = sanitize_post_html(update_data["content"])
        if not sanitized_content:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="O conteúdo da publicação não pode ficar vazio.",
            )
        update_data["content"] = sanitized_content
    for key, value in update_data.items():
        setattr(db_post, key, value)

    await db.commit()
    await db.refresh(db_post)

    return db_post


@router.delete("/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_post(
    post_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    query = select(Post).where(Post.id == post_id)
    result = await db.execute(query)
    db_post = result.scalars().first()

    if not db_post:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Post not found!"
        )

    if db_post.author_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to delete this post",
        )

    if db_post.image_file:
        await delete_post_image(db_post.image_file)

    await db.delete(db_post)
    await db.commit()
