from io import BytesIO
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from PIL import Image

from test.conftest import auth_header, create_test_user, login_user


@pytest.mark.anyio
async def test_create_user_success(client: AsyncClient):
    response = await client.post(
        "/api/users/create",
        json={
            "username": "neymar",
            "email": "ney21@gmail.com",
            "password": "newsenha123",
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["username"] == "neymar"
    assert data["email"] == "ney21@gmail.com"
    assert "id" in data
    assert "password" not in data
    assert "password_hash" not in data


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

    # Sem foto cadastrada -> 404
    not_found_response = await client.delete(
        f"/api/users/{user['id']}/picture",
        headers=headers,
    )
    assert not_found_response.status_code == 404

    # Envia uma foto primeiro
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
