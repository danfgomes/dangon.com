from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.auth import get_admin_user, get_current_user
from src.database import get_db
from src.models import Comment, Post, User
from src.rate_limit import SlidingWindowRateLimiter
from src.schemas.comment import CommentCreate, CommentResponse

router = APIRouter(
    prefix="/api/posts",
    tags=["comments"],
)

comment_rate_limiter = SlidingWindowRateLimiter(
    max_requests=10,
    window_seconds=300,
)


@router.get(
    "/{post_id}/comments",
    response_model=list[CommentResponse],
    status_code=status.HTTP_200_OK,
)
async def list_comments(
    post_id: int,
    db: AsyncSession = Depends(get_db),
):
    post_exists = (
        await db.execute(select(Post.id).where(Post.id == post_id))
    ).scalar_one_or_none()
    if not post_exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Post not found",
        )

    result = await db.execute(
        select(Comment)
        .options(selectinload(Comment.author))
        .where(Comment.post_id == post_id)
        .order_by(Comment.date_posted.desc(), Comment.id.desc())
    )
    return result.scalars().all()


@router.post(
    "/{post_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_comment(
    post_id: int,
    comment: CommentCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not current_user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email address before commenting.",
        )

    retry_after = comment_rate_limiter.check(f"comment:{current_user.id}")
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many comments in a short time. Please wait a moment.",
            headers={"Retry-After": str(retry_after)},
        )

    post_exists = (
        await db.execute(select(Post.id).where(Post.id == post_id))
    ).scalar_one_or_none()
    if not post_exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Post not found",
        )

    new_comment = Comment(
        post_id=post_id,
        author_id=current_user.id,
        content=comment.content,
    )
    db.add(new_comment)
    await db.commit()

    created = (
        await db.execute(
            select(Comment)
            .options(selectinload(Comment.author))
            .where(Comment.id == new_comment.id)
        )
    ).scalar_one()
    return created


@router.delete(
    "/{post_id}/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_comment(
    post_id: int,
    comment_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    comment = (
        await db.execute(
            select(Comment).where(
                Comment.id == comment_id,
                Comment.post_id == post_id,
            )
        )
    ).scalar_one_or_none()
    if not comment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Comment not found",
        )

    await db.delete(comment)
    await db.commit()
