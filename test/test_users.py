from io import BytesIO
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import PendingUserRegistration, User
from test.conftest import auth_header, create_test_user, login_user


@pytest.mark.anyio
async def test_create_user_pending_until_verified(
    client: AsyncClient, db_session: AsyncSession
):
    with patch(
        "src.routers.users.send_verification_email",
        new_callable=AsyncMock,
    ) as mock_send:
        response = await client.post(
            "/api/users/create",
            json={
                "username": "neymar",
                "email": "ney21@gmail.com",
                "password": "newsenha123",
            },
        )

    assert response.status_code == 202
    data = response.json()
    assert data["email"] == "ney21@gmail.com"
    assert "password" not in data
    assert "password_hash" not in data

    # User must NOT exist in users table before verifying
    user_in_db = (
        await db_session.execute(select(User).where(User.email == "ney21@gmail.com"))
    ).scalar_one_or_none()
    assert user_in_db is None

    # Pending registration exists
    pending = (
        await db_session.execute(
            select(PendingUserRegistration).where(
                PendingUserRegistration.email == "ney21@gmail.com"
            )
        )
    ).scalar_one_or_none()
    assert pending is not None

    # Both 6-digit code and link token were sent
    mock_send.assert_awaited_once()
    call_kwargs = mock_send.call_args.kwargs
    assert call_kwargs["to_email"] == "ney21@gmail.com"
    assert call_kwargs["username"] == "neymar"
    assert len(call_kwargs["code"]) == 6
    assert call_kwargs["code"].isdigit()
    assert len(call_kwargs["token"]) > 20


@pytest.mark.anyio
async def test_email_verification_by_code_and_login_guard(
    client: AsyncClient, db_session: AsyncSession
):
    with patch(
        "src.routers.users.send_verification_email",
        new_callable=AsyncMock,
    ) as mock_send:
        create_resp = await client.post(
            "/api/users/create",
            json={
                "username": "verifyme",
                "email": "verifyme@example.com",
                "password": "testpassword123",
            },
        )
        assert create_resp.status_code == 202
        call_kwargs = mock_send.call_args.kwargs
        verification_code = call_kwargs["code"]
        verification_token = call_kwargs["token"]

    # Login blocked before verification (403 with right password, 401 with wrong password)
    token_resp = await client.post(
        "/api/users/token",
        data={"username": "verifyme@example.com", "password": "testpassword123"},
    )
    assert token_resp.status_code == 403
    assert (
        token_resp.json()["detail"]
        == "Please verify your email address before logging in."
    )

    wrong_pw_resp = await client.post(
        "/api/users/token",
        data={"username": "verifyme@example.com", "password": "wrongpassword"},
    )
    assert wrong_pw_resp.status_code == 401

    form_login_resp = await client.post(
        "/api/users/login",
        data={"email": "verifyme@example.com", "password": "testpassword123"},
    )
    assert form_login_resp.status_code == 403

    # Invalid code format fails validation (422)
    malformed_resp = await client.post(
        "/api/users/verify-email",
        json={"email": "verifyme@example.com", "code": "abc"},
    )
    assert malformed_resp.status_code == 422

    # Wrong 6-digit code fails (400) and does not create user
    wrong_code = "000000" if verification_code != "000000" else "999999"
    invalid_resp = await client.post(
        "/api/users/verify-email",
        json={"email": "verifyme@example.com", "code": wrong_code},
    )
    assert invalid_resp.status_code == 400
    assert (
        await db_session.execute(
            select(User).where(User.email == "verifyme@example.com")
        )
    ).scalar_one_or_none() is None

    # Valid 6-digit code verifies and creates user in database
    verify_resp = await client.post(
        "/api/users/verify-email",
        json={"email": "verifyme@example.com", "code": verification_code},
    )
    assert verify_resp.status_code == 200
    created_user = verify_resp.json()["user"]
    assert created_user["email"] == "verifyme@example.com"
    assert created_user["username"] == "verifyme"
    assert created_user["is_verified"] is True
    assert "id" in created_user
    assert "password" not in created_user

    # Code and token cannot be reused
    reuse_code_resp = await client.post(
        "/api/users/verify-email",
        json={"email": "verifyme@example.com", "code": verification_code},
    )
    assert reuse_code_resp.status_code == 400

    reuse_token_resp = await client.post(
        "/api/users/verify-email",
        json={"token": verification_token},
    )
    assert reuse_token_resp.status_code == 400

    # Now login succeeds
    access_token = await login_user(
        client,
        email="verifyme@example.com",
        password="testpassword123",
    )
    me_resp = await client.get("/api/users/me", headers=auth_header(access_token))
    assert me_resp.status_code == 200
    assert me_resp.json()["is_verified"] is True


@pytest.mark.anyio
async def test_email_verification_by_link_token(client: AsyncClient):
    with patch(
        "src.routers.users.send_verification_email",
        new_callable=AsyncMock,
    ) as mock_send:
        create_resp = await client.post(
            "/api/users/create",
            json={
                "username": "linkuser",
                "email": "linkuser@example.com",
                "password": "testpassword123",
            },
        )
        assert create_resp.status_code == 202
        verification_token = mock_send.call_args.kwargs["token"]
        verification_code = mock_send.call_args.kwargs["code"]

    verify_resp = await client.post(
        "/api/users/verify-email",
        json={"token": verification_token},
    )
    assert verify_resp.status_code == 200
    assert verify_resp.json()["user"]["email"] == "linkuser@example.com"
    assert verify_resp.json()["user"]["is_verified"] is True

    # Code is invalidated after link verification
    reuse_resp = await client.post(
        "/api/users/verify-email",
        json={"email": "linkuser@example.com", "code": verification_code},
    )
    assert reuse_resp.status_code == 400

    access_token = await login_user(
        client,
        email="linkuser@example.com",
        password="testpassword123",
    )
    assert access_token


@pytest.mark.anyio
async def test_verification_code_max_attempts(client: AsyncClient):
    with patch(
        "src.routers.users.send_verification_email",
        new_callable=AsyncMock,
    ) as mock_send:
        await client.post(
            "/api/users/create",
            json={
                "username": "bruteuser",
                "email": "brute@example.com",
                "password": "testpassword123",
            },
        )
        valid_code = mock_send.call_args.kwargs["code"]

    wrong_code = "111111" if valid_code != "111111" else "222222"
    for attempt in range(3):
        resp = await client.post(
            "/api/users/verify-email",
            json={"email": "brute@example.com", "code": wrong_code},
        )
        assert resp.status_code == 400
        if attempt == 2:
            assert "Too many invalid attempts" in resp.json()["detail"]

    # Even the valid code no longer works once max attempts were reached
    valid_after_lock = await client.post(
        "/api/users/verify-email",
        json={"email": "brute@example.com", "code": valid_code},
    )
    assert valid_after_lock.status_code == 400


@pytest.mark.anyio
async def test_resend_verification_rate_limit(client: AsyncClient):
    email = "ratelimit@example.com"
    await client.post(
        "/api/users/create",
        json={
            "username": "ratelimituser",
            "email": email,
            "password": "testpassword123",
        },
    )

    # 2nd and 3rd email requests succeed (total 3 within window)
    for _ in range(2):
        resp = await client.post(
            "/api/users/resend-verification",
            json={"email": email},
        )
        assert resp.status_code == 202

    # 4th request is rate limited to protect email quota
    blocked = await client.post(
        "/api/users/resend-verification",
        json={"email": email},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


@pytest.mark.anyio
async def test_resend_verification_email(client: AsyncClient):
    with patch(
        "src.routers.users.send_verification_email",
        new_callable=AsyncMock,
    ) as mock_initial:
        await client.post(
            "/api/users/create",
            json={
                "username": "resenduser",
                "email": "resend@example.com",
                "password": "testpassword123",
            },
        )
        old_token = mock_initial.call_args.kwargs["token"]
        old_code = mock_initial.call_args.kwargs["code"]

    with patch(
        "src.routers.users.send_verification_email",
        new_callable=AsyncMock,
    ) as mock_resend:
        resend_resp = await client.post(
            "/api/users/resend-verification",
            json={"email": "resend@example.com"},
        )
        assert resend_resp.status_code == 202
        mock_resend.assert_awaited_once()
        new_token = mock_resend.call_args.kwargs["token"]
        new_code = mock_resend.call_args.kwargs["code"]

    # Old token was invalidated
    old_token_resp = await client.post(
        "/api/users/verify-email", json={"token": old_token}
    )
    assert old_token_resp.status_code == 400

    if old_code != new_code:
        old_code_resp = await client.post(
            "/api/users/verify-email",
            json={"email": "resend@example.com", "code": old_code},
        )
        assert old_code_resp.status_code == 400

    # New code works
    new_resp = await client.post(
        "/api/users/verify-email",
        json={"email": "resend@example.com", "code": new_code},
    )
    assert new_resp.status_code == 200
    assert new_token != old_token

    # Resending for already verified or nonexistent email returns 202 and sends nothing
    with patch(
        "src.routers.users.send_verification_email",
        new_callable=AsyncMock,
    ) as mock_noop:
        verified_resp = await client.post(
            "/api/users/resend-verification",
            json={"email": "resend@example.com"},
        )
        nonexistent_resp = await client.post(
            "/api/users/resend-verification",
            json={"email": "doesnotexist@example.com"},
        )
        assert verified_resp.status_code == 202
        assert nonexistent_resp.status_code == 202
        mock_noop.assert_not_awaited()


@pytest.mark.anyio
async def test_create_user_duplicate_email_or_username(client: AsyncClient):
    await create_test_user(client)

    duplicate_email_response = await client.post(
        "/api/users/create",
        json={
            "username": "outro_usuario",
            "password": "new12345",
            "email": "TEST@EXAMPLE.COM",
        },
    )
    assert duplicate_email_response.status_code == 400
    assert (
        duplicate_email_response.json()["detail"]
        == "Email or username already registered"
    )

    duplicate_username_response = await client.post(
        "/api/users/create",
        json={
            "username": "TestUser",
            "password": "new12345",
            "email": "outro@example.com",
        },
    )
    assert duplicate_username_response.status_code == 400
    assert (
        duplicate_username_response.json()["detail"]
        == "Email or username already registered"
    )


@pytest.mark.anyio
async def test_login_token_success_and_invalid(client: AsyncClient):
    await create_test_user(client)

    valid_response = await client.post(
        "/api/users/token",
        data={"username": "test@example.com", "password": "testpassword123"},
    )
    assert valid_response.status_code == 200
    token_data = valid_response.json()
    assert "access_token" in token_data
    assert token_data["token_type"] == "bearer"

    invalid_response = await client.post(
        "/api/users/token",
        data={"username": "test@example.com", "password": "senha_incorreta"},
    )
    assert invalid_response.status_code == 401
    assert invalid_response.json()["detail"] == "Incorrect email or password"


@pytest.mark.anyio
async def test_login_form_sets_cookie_and_redirects(client: AsyncClient):
    await create_test_user(client)

    valid_response = await client.post(
        "/api/users/login",
        data={"email": "test@example.com", "password": "testpassword123"},
    )
    assert valid_response.status_code == 302
    assert valid_response.headers["location"] == "/"
    assert "access_token" in valid_response.cookies

    invalid_response = await client.post(
        "/api/users/login",
        data={"email": "test@example.com", "password": "wrongpassword"},
    )
    assert invalid_response.status_code == 401
    assert invalid_response.json()["detail"] == "Incorrect email or password"


@pytest.mark.anyio
async def test_get_current_user_me(client: AsyncClient):
    user = await create_test_user(client)
    token = await login_user(client)

    unauthorized_response = await client.get("/api/users/me")
    assert unauthorized_response.status_code == 401

    authorized_response = await client.get(
        "/api/users/me",
        headers=auth_header(token),
    )
    assert authorized_response.status_code == 200
    data = authorized_response.json()
    assert data["id"] == user["id"]
    assert data["email"] == user["email"]
    assert "password" not in data


@pytest.mark.anyio
async def test_forgot_password_sends_email(client: AsyncClient):
    await create_test_user(client)

    with patch(
        "src.routers.users.send_password_reset_email",
        new_callable=AsyncMock,
    ) as mock_send:
        response = await client.post(
            "/api/users/forgot-password",
            json={"email": "test@example.com"},
        )

        assert response.status_code == 202
        mock_send.assert_awaited_once()
        call_kwargs = mock_send.call_args.kwargs
        assert call_kwargs["to_email"] == "test@example.com"
        assert call_kwargs["username"] == "testuser"
        assert "token" in call_kwargs


@pytest.mark.anyio
async def test_forgot_password_nonexistent_email_returns_202(client: AsyncClient):
    with patch(
        "src.routers.users.send_password_reset_email",
        new_callable=AsyncMock,
    ) as mock_send:
        response = await client.post(
            "/api/users/forgot-password",
            json={"email": "naoexiste@example.com"},
        )

        assert response.status_code == 202
        mock_send.assert_not_awaited()


@pytest.mark.anyio
async def test_reset_password_flow_and_invalid_token(client: AsyncClient):
    await create_test_user(client)

    invalid_response = await client.post(
        "/api/users/reset-password",
        json={"token": "token_invalido_123", "new_password": "novasenha123"},
    )
    assert invalid_response.status_code == 400
    assert invalid_response.json()["detail"] == "Invalid or expired reset token"

    with patch(
        "src.routers.users.send_password_reset_email",
        new_callable=AsyncMock,
    ) as mock_send:
        await client.post(
            "/api/users/forgot-password",
            json={"email": "test@example.com"},
        )
        reset_token = mock_send.call_args.kwargs["token"]

    reset_response = await client.post(
        "/api/users/reset-password",
        json={"token": reset_token, "new_password": "novasenha123"},
    )
    assert reset_response.status_code == 200

    new_token = await login_user(
        client,
        email="test@example.com",
        password="novasenha123",
    )
    assert new_token is not None


@pytest.mark.anyio
async def test_change_password_success_and_wrong_current(client: AsyncClient):
    await create_test_user(client)
    token = await login_user(client)
    headers = auth_header(token)

    wrong_response = await client.patch(
        "/api/users/me/password",
        json={
            "current_password": "senha_atual_errada",
            "new_password": "novasenha456",
        },
        headers=headers,
    )
    assert wrong_response.status_code == 400
    assert wrong_response.json()["detail"] == "Current password is incorrect"

    ok_response = await client.patch(
        "/api/users/me/password",
        json={
            "current_password": "testpassword123",
            "new_password": "novasenha456",
        },
        headers=headers,
    )
    assert ok_response.status_code == 200

    new_token = await login_user(
        client,
        email="test@example.com",
        password="novasenha456",
    )
    assert new_token is not None


@pytest.mark.anyio
async def test_update_user_own_and_forbidden_other(client: AsyncClient):
    user1 = await create_test_user(client)
    user2 = await create_test_user(
        client, username="otheruser", email="other@example.com"
    )
    token1 = await login_user(client)
    headers1 = auth_header(token1)

    forbidden_response = await client.patch(
        f"/api/users/{user2['id']}",
        json={"username": "hackedname"},
        headers=headers1,
    )
    assert forbidden_response.status_code == 403

    own_response = await client.patch(
        f"/api/users/{user1['id']}",
        json={"username": "updateduser"},
        headers=headers1,
    )
    assert own_response.status_code == 200
    assert own_response.json()["username"] == "updateduser"
    assert own_response.json()["is_verified"] is True

    with patch(
        "src.routers.users.send_verification_email",
        new_callable=AsyncMock,
    ) as mock_send:
        email_update_response = await client.patch(
            f"/api/users/{user1['id']}",
            json={"email": "newemail@example.com"},
            headers=headers1,
        )
        assert email_update_response.status_code == 200
        assert email_update_response.json()["email"] == "newemail@example.com"
        assert email_update_response.json()["is_verified"] is False
        mock_send.assert_awaited_once()
        assert mock_send.call_args.kwargs["to_email"] == "newemail@example.com"
        new_email_code = mock_send.call_args.kwargs["code"]
        assert len(new_email_code) == 6
        assert new_email_code.isdigit()

    verify_new_email = await client.post(
        "/api/users/verify-email",
        json={"email": "newemail@example.com", "code": new_email_code},
    )
    assert verify_new_email.status_code == 200
    assert verify_new_email.json()["user"]["is_verified"] is True


@pytest.mark.anyio
async def test_get_user_by_id_own_and_forbidden(client: AsyncClient):
    user1 = await create_test_user(client)
    user2 = await create_test_user(
        client, username="otheruser", email="other@example.com"
    )
    token1 = await login_user(client)
    headers1 = auth_header(token1)

    forbidden_response = await client.get(
        f"/api/users/{user2['id']}",
        headers=headers1,
    )
    assert forbidden_response.status_code == 403

    own_response = await client.get(
        f"/api/users/{user1['id']}",
        headers=headers1,
    )
    assert own_response.status_code == 200
    assert own_response.json()["id"] == user1["id"]
    assert "email" not in own_response.json()


@pytest.mark.anyio
async def test_delete_own_account(client: AsyncClient):
    await create_test_user(client)
    token = await login_user(client)
    headers = auth_header(token)

    delete_response = await client.delete("/api/users/me", headers=headers)
    assert delete_response.status_code == 204

    me_response = await client.get("/api/users/me", headers=headers)
    assert me_response.status_code == 401


@pytest.mark.anyio
async def test_upload_profile_picture_success_invalid_and_forbidden(
    client: AsyncClient, mocked_aws
):
    user1 = await create_test_user(client)
    user2 = await create_test_user(
        client, username="otheruser", email="other@example.com"
    )
    token1 = await login_user(client)
    headers1 = auth_header(token1)

    buf = BytesIO()
    Image.new("RGB", (100, 100), color="green").save(buf, format="PNG")
    buf.seek(0)

    # Tentativa em conta de outro usuário
    forbidden_response = await client.patch(
        f"/api/users/{user2['id']}/picture",
        files={"file": ("avatar.png", buf, "image/png")},
        headers=headers1,
    )
    assert forbidden_response.status_code == 403

    # Arquivo inválido (não é imagem)
    invalid_response = await client.patch(
        f"/api/users/{user1['id']}/picture",
        files={"file": ("fake.txt", BytesIO(b"conteudo invalido"), "text/plain")},
        headers=headers1,
    )
    assert invalid_response.status_code == 400

    # Upload válido
    buf.seek(0)
    ok_response = await client.patch(
        f"/api/users/{user1['id']}/picture",
        files={"file": ("avatar.png", buf, "image/png")},
        headers=headers1,
    )
    assert ok_response.status_code == 200
    data = ok_response.json()
    assert data["image_file"] is not None

    s3_objects = mocked_aws.list_objects_v2(Bucket="test-bucket")
    assert "Contents" in s3_objects
    assert len(s3_objects["Contents"]) == 1
    assert s3_objects["Contents"][0]["Key"].endswith(data["image_file"])


@pytest.mark.anyio
async def test_delete_profile_picture(client: AsyncClient, mocked_aws):
    user = await create_test_user(client)
    token = await login_user(client)
    headers = auth_header(token)

    not_found_response = await client.delete(
        f"/api/users/{user['id']}/picture",
        headers=headers,
    )
    assert not_found_response.status_code == 404

    buf = BytesIO()
    Image.new("RGB", (100, 100), color="red").save(buf, format="PNG")
    buf.seek(0)
    await client.patch(
        f"/api/users/{user['id']}/picture",
        files={"file": ("avatar.png", buf, "image/png")},
        headers=headers,
    )

    # Remove a foto -> 200 e limpa do S3
    delete_response = await client.delete(
        f"/api/users/{user['id']}/picture",
        headers=headers,
    )
    assert delete_response.status_code == 200
    assert delete_response.json()["image_file"] is None

    s3_objects = mocked_aws.list_objects_v2(Bucket="test-bucket")
    assert s3_objects.get("Contents", []) == []


@pytest.mark.anyio
async def test_profile_picture_upload_rate_limit(client: AsyncClient, mocked_aws):
    user = await create_test_user(
        client, username="piclimit", email="piclimit@example.com"
    )
    token = await login_user(client, email="piclimit@example.com")
    headers = auth_header(token)

    for color in ("red", "green", "blue"):
        buf = BytesIO()
        Image.new("RGB", (100, 100), color=color).save(buf, format="PNG")
        buf.seek(0)
        resp = await client.patch(
            f"/api/users/{user['id']}/picture",
            files={"file": (f"{color}.png", buf, "image/png")},
            headers=headers,
        )
        assert resp.status_code == 200

    # Only the latest image remains in S3 (old ones deleted on swap)
    s3_objects = mocked_aws.list_objects_v2(Bucket="test-bucket")
    assert len(s3_objects.get("Contents", [])) == 1

    # 4th upload within the hour is blocked
    buf = BytesIO()
    Image.new("RGB", (100, 100), color="yellow").save(buf, format="PNG")
    buf.seek(0)
    blocked = await client.patch(
        f"/api/users/{user['id']}/picture",
        files={"file": ("yellow.png", buf, "image/png")},
        headers=headers,
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
