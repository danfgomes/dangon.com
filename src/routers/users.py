from datetime import UTC, datetime, timedelta
from typing import Annotated

from botocore.exceptions import ClientError
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import RedirectResponse
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.templating import Jinja2Templates
from PIL import Image, UnidentifiedImageError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from email_utils import send_password_reset_email, send_verification_email
from image_utils import (
    delete_profile_image,
    process_profile_image,
    upload_profile_image,
)
from src.auth import (
    authenticate_user,
    create_access_token,
    generate_reset_token,
    generate_verification_code,
    get_current_user,
    hash_password,
    hash_reset_token,
    hash_verification_code,
    verify_password,
    verify_verification_code,
)
from src.config import settings
from src.database import get_db
from src.rate_limit import SlidingWindowRateLimiter
from src.models.user import (
    EmailVerificationToken,
    PasswordResetToken,
    PendingUserRegistration,
    User,
)
from src.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    RegistrationPendingResponse,
    ResendVerificationRequest,
    ResetPasswordRequest,
    Token,
    VerifyEmailRequest,
)
from src.schemas.user import UserCreate, UserPrivate, UserPublic, UserUpdate

router = APIRouter(
    prefix="/api/users",
    tags=["users"],
)


templates = Jinja2Templates(directory="src/templates")

profile_picture_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.profile_picture_max_uploads,
    window_seconds=settings.profile_picture_window_seconds,
)
email_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.email_resend_max_requests,
    window_seconds=settings.email_resend_window_seconds,
)


def _enforce_rate_limit(
    limiter: SlidingWindowRateLimiter,
    key: str,
    detail: str,
) -> None:
    retry_after = limiter.check(key)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers={"Retry-After": str(retry_after)},
        )


async def _finalize_pending_registration(
    pending: PendingUserRegistration,
    db: AsyncSession,
) -> User:
    existing_result = await db.execute(
        select(User).where(
            (func.lower(User.username) == pending.username.lower())
            | (func.lower(User.email) == pending.email.lower())
        )
    )
    if existing_result.scalars().first():
        await db.delete(pending)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or username already registered",
        )

    db_user = User(
        username=pending.username,
        email=pending.email,
        password=pending.password_hash,
        is_verified=True,
    )
    db.add(db_user)
    await db.delete(pending)

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or username already registered",
        )

    await db.refresh(db_user)
    return db_user


async def _has_pending_registration_with_password(
    db: AsyncSession,
    email: str,
    password: str,
) -> bool:
    result = await db.execute(
        select(PendingUserRegistration).where(
            func.lower(PendingUserRegistration.email) == email.strip().lower(),
        )
    )
    pending = result.scalars().first()
    if not pending:
        return False
    return verify_password(password, pending.password_hash)


@router.post(
    "/create",
    response_model=RegistrationPendingResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_user(
    user_in: UserCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    normalized_email = user_in.email.strip().lower()

    query = select(User).where(
        (func.lower(User.username) == user_in.username.lower())
        | (func.lower(User.email) == normalized_email)
    )
    result = await db.execute(query)
    existing_user = result.scalars().first()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email or username already registered",
        )

    _enforce_rate_limit(
        email_rate_limiter,
        key=f"email:{normalized_email}",
        detail="Too many email requests. Please wait a few minutes before trying again.",
    )

    hashed_password = hash_password(user_in.password)

    await db.execute(
        delete(PendingUserRegistration).where(
            func.lower(PendingUserRegistration.email) == normalized_email,
        )
    )

    token = generate_reset_token()
    token_hash = hash_reset_token(token)
    code = generate_verification_code()
    code_hash = hash_verification_code(normalized_email, code)
    expires_at = datetime.now(UTC) + timedelta(
        minutes=settings.verification_code_expiration_minutes
    )

    pending_registration = PendingUserRegistration(
        username=user_in.username,
        email=normalized_email,
        password_hash=hashed_password,
        token_hash=token_hash,
        code_hash=code_hash,
        attempts=0,
        expires_at=expires_at,
    )
    db.add(pending_registration)
    await db.commit()

    background_tasks.add_task(
        send_verification_email,
        to_email=normalized_email,
        username=user_in.username,
        token=token,
        code=code,
    )
    return RegistrationPendingResponse(
        message="Verification code sent to your email. Please confirm to complete registration.",
        email=normalized_email,
    )


@router.post("/verify-email", status_code=status.HTTP_200_OK)
async def verify_email(
    request_data: VerifyEmailRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    now = datetime.now(UTC)
    invalid_detail = "Invalid or expired verification code or link"
    max_attempts_detail = (
        "Too many invalid attempts. Please request a new verification code."
    )

    if request_data.token and request_data.token.strip():
        token_hash = hash_reset_token(request_data.token.strip())

        pending_result = await db.execute(
            select(PendingUserRegistration).where(
                PendingUserRegistration.token_hash == token_hash,
            )
        )
        pending = pending_result.scalars().first()
        if pending:
            if pending.expires_at < now:
                await db.delete(pending)
                await db.commit()
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=invalid_detail,
                )

            db_user = await _finalize_pending_registration(pending, db)
            return {
                "message": "Email verified successfully. Your account has been created and you can now log in.",
                "user": UserPrivate.model_validate(db_user).model_dump(),
            }

        token_result = await db.execute(
            select(EmailVerificationToken).where(
                EmailVerificationToken.token_hash == token_hash,
            )
        )
        verification_token = token_result.scalars().first()
        if not verification_token:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=invalid_detail,
            )

        if verification_token.expires_at < now:
            await db.delete(verification_token)
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=invalid_detail,
            )

        user_result = await db.execute(
            select(User).where(User.id == verification_token.user_id)
        )
        user = user_result.scalars().first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=invalid_detail,
            )

        user.is_verified = True
        await db.execute(
            delete(EmailVerificationToken).where(
                EmailVerificationToken.user_id == user.id,
            )
        )
        await db.commit()
        await db.refresh(user)
        return {
            "message": "Email verified successfully. You can now log in.",
            "user": UserPrivate.model_validate(user).model_dump(),
        }

    # Code verification flow
    assert request_data.email is not None and request_data.code is not None
    normalized_email = request_data.email.strip().lower()
    code = request_data.code.strip()

    pending_result = await db.execute(
        select(PendingUserRegistration).where(
            func.lower(PendingUserRegistration.email) == normalized_email,
        )
    )
    pending = pending_result.scalars().first()
    if pending:
        if pending.expires_at < now:
            await db.delete(pending)
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=invalid_detail,
            )

        if pending.attempts >= settings.verification_max_attempts:
            await db.delete(pending)
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=max_attempts_detail,
            )

        if not verify_verification_code(pending.email, code, pending.code_hash):
            pending.attempts += 1
            if pending.attempts >= settings.verification_max_attempts:
                await db.delete(pending)
                await db.commit()
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=max_attempts_detail,
                )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=invalid_detail,
            )

        db_user = await _finalize_pending_registration(pending, db)
        return {
            "message": "Email verified successfully. Your account has been created and you can now log in.",
            "user": UserPrivate.model_validate(db_user).model_dump(),
        }

    user_result = await db.execute(
        select(User).where(
            func.lower(User.email) == normalized_email,
            User.is_verified.is_(False),
        )
    )
    user = user_result.scalars().first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=invalid_detail,
        )

    token_result = await db.execute(
        select(EmailVerificationToken)
        .where(EmailVerificationToken.user_id == user.id)
        .order_by(EmailVerificationToken.created_at.desc())
    )
    verification_token = token_result.scalars().first()
    if not verification_token or not verification_token.code_hash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=invalid_detail,
        )

    if verification_token.expires_at < now:
        await db.delete(verification_token)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=invalid_detail,
        )

    if verification_token.attempts >= settings.verification_max_attempts:
        await db.delete(verification_token)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=max_attempts_detail,
        )

    if not verify_verification_code(user.email, code, verification_token.code_hash):
        verification_token.attempts += 1
        if verification_token.attempts >= settings.verification_max_attempts:
            await db.delete(verification_token)
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=max_attempts_detail,
            )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=invalid_detail,
        )

    user.is_verified = True
    await db.execute(
        delete(EmailVerificationToken).where(
            EmailVerificationToken.user_id == user.id,
        )
    )
    await db.commit()
    await db.refresh(user)
    return {
        "message": "Email verified successfully. You can now log in.",
        "user": UserPrivate.model_validate(user).model_dump(),
    }


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED)
async def resend_verification_email(
    request_data: ResendVerificationRequest,
    background_tasks: BackgroundTasks,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    normalized_email = request_data.email.strip().lower()
    _enforce_rate_limit(
        email_rate_limiter,
        key=f"email:{normalized_email}",
        detail="Too many verification email requests. Please wait a few minutes before trying again.",
    )

    pending_result = await db.execute(
        select(PendingUserRegistration).where(
            func.lower(PendingUserRegistration.email) == normalized_email,
        )
    )
    pending = pending_result.scalars().first()

    if pending:
        token = generate_reset_token()
        code = generate_verification_code()
        pending.token_hash = hash_reset_token(token)
        pending.code_hash = hash_verification_code(pending.email, code)
        pending.attempts = 0
        pending.expires_at = datetime.now(UTC) + timedelta(
            minutes=settings.verification_code_expiration_minutes
        )
        pending.created_at = datetime.now(UTC)
        await db.commit()

        background_tasks.add_task(
            send_verification_email,
            to_email=pending.email,
            username=pending.username,
            token=token,
            code=code,
        )
    else:
        result = await db.execute(
            select(User).where(
                func.lower(User.email) == normalized_email,
            ),
        )
        user = result.scalars().first()

        if user and not user.is_verified:
            await db.execute(
                delete(EmailVerificationToken).where(
                    EmailVerificationToken.user_id == user.id,
                ),
            )

            token = generate_reset_token()
            code = generate_verification_code()
            token_hash = hash_reset_token(token)
            code_hash = hash_verification_code(user.email, code)
            expires_at = datetime.now(UTC) + timedelta(
                minutes=settings.verification_code_expiration_minutes
            )

            verification_token = EmailVerificationToken(
                user_id=user.id,
                token_hash=token_hash,
                code_hash=code_hash,
                attempts=0,
                expires_at=expires_at,
            )
            db.add(verification_token)
            await db.commit()

            background_tasks.add_task(
                send_verification_email,
                to_email=user.email,
                username=user.username,
                token=token,
                code=code,
            )

    return {
        "message": "If a pending verification exists for this email, a new verification code and link have been sent."
    }


@router.post("/login")
async def login_user(
    response: Response,
    email: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    user = await authenticate_user(db, email, password)
    if not user:
        if await _has_pending_registration_with_password(db, email, password):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Please verify your email address before logging in.",
            )
        raise HTTPException(status_code=401, detail="Incorrect email or password")

    if not user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email address before logging in.",
        )

    token = create_access_token(
        {"sub": str(user.id), "role": getattr(user, "role", "user")}
    )
    redirect = RedirectResponse(url="/", status_code=302)
    redirect.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
        path="/",
    )
    return redirect


@router.post("/token", response_model=Token)
async def login_for_access_token(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: AsyncSession = Depends(get_db),
):
    user = await authenticate_user(db, form_data.username, form_data.password)
    if not user:
        if await _has_pending_registration_with_password(
            db, form_data.username, form_data.password
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Please verify your email address before logging in.",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email address before logging in.",
        )

    role = getattr(user, "role", "user")
    access_token = create_access_token(data={"sub": str(user.id), "role": role})
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/me", response_model=UserPrivate)
async def get_current_user_in(current_user: User = Depends(get_current_user)):
    return current_user


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    request_data: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    normalized_email = request_data.email.strip().lower()
    _enforce_rate_limit(
        email_rate_limiter,
        key=f"email:{normalized_email}",
        detail="Too many password reset requests. Please wait a few minutes before trying again.",
    )

    result = await db.execute(
        select(User).where(
            func.lower(User.email) == normalized_email,
        ),
    )
    user = result.scalars().first()

    if user:
        await db.execute(
            delete(PasswordResetToken).where(
                PasswordResetToken.user_id == user.id,
            ),
        )

        token = generate_reset_token()
        token_hash = hash_reset_token(token)
        expires_at = datetime.now(UTC) + timedelta(
            minutes=settings.reset_token_expiration_minutes
        )

        reset_token = PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        db.add(reset_token)
        await db.commit()

        background_tasks.add_task(
            send_password_reset_email,
            to_email=user.email,
            username=user.username,
            token=token,
        )

    return {
        "message": "If an account exists with this email, you will receive password reset instructions."
    }


@router.post("/reset-password", status_code=status.HTTP_200_OK)
async def reset_password(
    request_data: ResetPasswordRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    token_hash = hash_reset_token(request_data.token)

    result = await db.execute(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == token_hash,
        ),
    )
    reset_token = result.scalars().first()

    if not reset_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token",
        )

    if reset_token.expires_at < datetime.now(UTC):
        await db.delete(reset_token)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token",
        )

    result = await db.execute(
        select(User).where(User.id == reset_token.user_id),
    )
    user = result.scalars().first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token",
        )

    user.password = hash_password(request_data.new_password)

    await db.execute(
        delete(PasswordResetToken).where(
            PasswordResetToken.user_id == user.id,
        ),
    )

    await db.commit()
    return {
        "message": "Password reset successfully. You can now log in with your new password."
    }


## change_password endpoint
@router.patch("/me/password", status_code=status.HTTP_200_OK)
async def change_password(
    password_data: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(password_data.current_password, current_user.password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    current_user.password = hash_password(password_data.new_password)

    await db.execute(
        delete(PasswordResetToken).where(
            PasswordResetToken.user_id == current_user.id,
        ),
    )

    await db.commit()
    return {"message": "Password changed successfully"}


## main.py template routes
@router.get("/forgot-password", include_in_schema=False)
async def forgot_password_page(request: Request):
    return templates.TemplateResponse(
        request,
        "forgot_password.html",
        {"title": "Forgot Password"},
    )


@router.patch("/{user_id}", response_model=UserPrivate)
async def update_user(
    user_id: int,
    user_update: UserUpdate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access blocked. The resource belongs to another account.",
        )

    update_data = user_update.model_dump(exclude_unset=True)

    email_changed = (
        "email" in update_data
        and update_data["email"].lower() != current_user.email.lower()
    )

    if "password" in update_data:
        update_data["password"] = hash_password(update_data["password"])

    for key, value in update_data.items():
        setattr(current_user, key, value)

    verification_token_plain: str | None = None
    verification_code_plain: str | None = None
    if email_changed:
        current_user.is_verified = False
        await db.execute(
            delete(EmailVerificationToken).where(
                EmailVerificationToken.user_id == current_user.id,
            ),
        )
        verification_token_plain = generate_reset_token()
        verification_code_plain = generate_verification_code()
        token_hash = hash_reset_token(verification_token_plain)
        code_hash = hash_verification_code(current_user.email, verification_code_plain)
        expires_at = datetime.now(UTC) + timedelta(
            minutes=settings.verification_code_expiration_minutes
        )
        db.add(
            EmailVerificationToken(
                user_id=current_user.id,
                token_hash=token_hash,
                code_hash=code_hash,
                attempts=0,
                expires_at=expires_at,
            )
        )

    try:
        db.add(current_user)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or username already registered",
        )

    await db.refresh(current_user)

    if email_changed and verification_token_plain and verification_code_plain:
        background_tasks.add_task(
            send_verification_email,
            to_email=current_user.email,
            username=current_user.username,
            token=verification_token_plain,
            code=verification_code_plain,
        )

    return current_user


@router.get("/{user_id}", response_model=UserPublic)
async def get_user(
    user_id: int,
    current_user: User = Depends(get_current_user),
):
    if current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access blocked. The resource belongs to another account.",
        )
    return current_user


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    old_filename = current_user.image_file

    await db.delete(current_user)
    await db.commit()

    if old_filename:
        await delete_profile_image(old_filename)


@router.patch("/{user_id}/picture", response_model=UserPrivate)
async def upload_profile_picture(
    user_id: int,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to update this user's picture",
        )

    _enforce_rate_limit(
        profile_picture_rate_limiter,
        key=f"profile_pic:{current_user.id}",
        detail="Too many profile picture changes. Please try again later.",
    )

    content = await file.read(settings.max_upload_size_bytes + 1)
    max_size_mb = settings.max_upload_size_bytes // (1024 * 1024)
    if len(content) > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File too large. Maximum size is {max_size_mb}MB",
        )

    try:
        processed_bytes, new_filename = await run_in_threadpool(
            process_profile_image, content
        )
    except (UnidentifiedImageError, Image.DecompressionBombError) as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image file. Please upload a valid image (JPEG, PNG, GIF, WebP).",
        ) from err
    # Upload to s3 (also runs in threadpool via async wrapper)
    try:
        await upload_profile_image(processed_bytes, new_filename)
    except ClientError as err:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload image. Please try again.",
        ) from err

    old_filename = current_user.image_file
    current_user.image_file = new_filename
    db.add(current_user)
    await db.commit()

    await db.refresh(current_user)

    if old_filename:
        await delete_profile_image(old_filename)

    return current_user


@router.delete("/{user_id}/picture", response_model=UserPrivate)
async def delete_user_picture(
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to delete this user's picture",
        )

    old_filename = current_user.image_file
    if old_filename is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User does not have an uploaded picture.",
        )

    current_user.image_file = None
    db.add(current_user)
    await db.commit()
    await db.refresh(current_user)

    await delete_profile_image(old_filename)
    return current_user
