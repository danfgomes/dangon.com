import os

os.environ["DATABASE_URL"] = (
    "postgresql+asyncpg://app_user:app_password@localhost:5433/app_db_testing"
)
os.environ["S3_BUCKET_NAME"] = "test-bucket"
os.environ["SECRET_KEY"] = "test-secret-key-for-testing-only"

os.environ["S3_ACCESS_KEY_ID"] = "testing"
os.environ["S3_SECRET_ACCESS_KEY"] = "testing"
os.environ["S3_REGION"] = "us-east-2"

os.environ["AWS_ACCESS_KEY_ID"] = "testing"
os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
os.environ["AWS_DEFAULT_REGION"] = "us-east-2"

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, patch

import boto3
import pytest
from httpx import ASGITransport, AsyncClient
from moto import mock_aws
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from src.database import Base, get_db
from src.main import app
from src.models import User
from src.routers.comments import comment_rate_limiter
from src.routers.users import email_rate_limiter, profile_picture_rate_limiter

pytest_plugins = ["anyio"]


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="session")
def test_engine():
    engine = create_async_engine(
        os.environ["DATABASE_URL"],
        poolclass=NullPool,
    )
    return engine


@pytest.fixture(scope="session")
async def setup_database(test_engine):
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await test_engine.dispose()


@pytest.fixture
async def db_session(
    test_engine,
    setup_database,
) -> AsyncGenerator[AsyncSession]:
    conn = await test_engine.connect()
    trans = await conn.begin()

    test_async_session = async_sessionmaker(
        bind=conn,
        class_=AsyncSession,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )

    async with test_async_session() as session:
        try:
            yield session
        finally:
            await session.close()
            await trans.rollback()
            await conn.close()


@pytest.fixture
def mocked_aws():
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-2")
        s3.create_bucket(
            Bucket=os.environ["S3_BUCKET_NAME"],
            CreateBucketConfiguration={"LocationConstraint": "us-east-2"},
        )
        yield s3


@pytest.fixture(autouse=True)
def reset_rate_limiters():
    profile_picture_rate_limiter.reset()
    email_rate_limiter.reset()
    comment_rate_limiter.reset()
    yield
    profile_picture_rate_limiter.reset()
    email_rate_limiter.reset()
    comment_rate_limiter.reset()


@pytest.fixture(autouse=True)
def mock_verification_email():
    with patch(
        "src.routers.users.send_verification_email",
        new_callable=AsyncMock,
    ) as mock_send:
        yield mock_send


@pytest.fixture
async def client(
    db_session: AsyncSession,
    mocked_aws,
) -> AsyncGenerator[AsyncClient]:

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as ac:
        yield ac

    app.dependency_overrides.clear()


async def create_test_user(
    client: AsyncClient,
    username: str = "testuser",
    email: str = "test@example.com",
    password: str = "testpassword123",
    verified: bool = True,
) -> dict:
    with patch(
        "src.routers.users.send_verification_email",
        new_callable=AsyncMock,
    ) as mock_send:
        response = await client.post(
            "/api/users/create",
            json={
                "username": username,
                "email": email,
                "password": password,
            },
        )
    assert response.status_code == 202, f"Failed to start registration: {response.text}"

    if not verified:
        return response.json()

    code = mock_send.call_args.kwargs["code"]
    verify_resp = await client.post(
        "/api/users/verify-email",
        json={"email": email, "code": code},
    )
    assert verify_resp.status_code == 200, (
        f"Failed to verify test user: {verify_resp.text}"
    )
    return verify_resp.json()["user"]


async def login_user(
    client: AsyncClient,
    email: str = "test@example.com",
    password: str = "testpassword123",
) -> str:
    response = await client.post(
        "/api/users/token",
        data={
            "username": email,
            "password": password,
        },
    )
    assert response.status_code == 200, f"Failed to login: {response.text}"
    return response.json()["access_token"]


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def create_admin_user(
    client: AsyncClient,
    db_session: AsyncSession,
    username: str = "adminuser",
    email: str = "admin@example.com",
    password: str = "adminpassword123",
) -> dict:
    user = await create_test_user(
        client, username=username, email=email, password=password
    )
    await db_session.execute(
        update(User).where(User.id == user["id"]).values(role="admin")
    )
    await db_session.commit()
    return user
