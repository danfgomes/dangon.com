import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from test.conftest import auth_header, create_admin_user, create_test_user, login_user


async def _create_sample_post(
    client: AsyncClient,
    db_session: AsyncSession,
) -> tuple[int, dict, str]:
    admin = await create_admin_user(
        client,
        db_session,
        username="comment_admin",
        email="comment_admin@example.com",
        password="adminpassword123",
    )
    admin_token = await login_user(
        client,
        email=admin["email"],
        password="adminpassword123",
    )
    resp = await client.post(
        "/api/posts/",
        data={
            "title": "Artigo com Comentários",
            "content": "Conteúdo do artigo de teste",
            "category": "Backend",
        },
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"], admin, admin_token


@pytest.mark.anyio
async def test_comments_anonymous_can_read_but_cannot_create_or_delete(
    client: AsyncClient, db_session: AsyncSession
):
    post_id, _, _ = await _create_sample_post(client, db_session)

    list_resp = await client.get(f"/api/posts/{post_id}/comments")
    assert list_resp.status_code == 200
    assert list_resp.json() == []

    create_resp = await client.post(
        f"/api/posts/{post_id}/comments",
        json={"content": "Tentativa sem login"},
    )
    assert create_resp.status_code == 401

    delete_resp = await client.delete(f"/api/posts/{post_id}/comments/1")
    assert delete_resp.status_code == 401


@pytest.mark.anyio
async def test_regular_user_can_comment_but_only_admin_can_delete(
    client: AsyncClient, db_session: AsyncSession
):
    post_id, _, admin_token = await _create_sample_post(client, db_session)

    user = await create_test_user(
        client,
        username="leitor",
        email="leitor@example.com",
        password="userpassword123",
    )
    user_token = await login_user(
        client,
        email=user["email"],
        password="userpassword123",
    )

    # Regular logged-in user can create comment
    create_resp = await client.post(
        f"/api/posts/{post_id}/comments",
        json={"content": "  Excelente artigo!  "},
        headers=auth_header(user_token),
    )
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    assert created["content"] == "Excelente artigo!"
    assert created["post_id"] == post_id
    assert created["author"]["username"] == "leitor"
    assert "date_posted" in created
    comment_id = created["id"]

    # Comment appears in public list
    list_resp = await client.get(f"/api/posts/{post_id}/comments")
    assert list_resp.status_code == 200
    comments = list_resp.json()
    assert len(comments) == 1
    assert comments[0]["id"] == comment_id

    # Regular user CANNOT delete even their own comment
    user_delete_resp = await client.delete(
        f"/api/posts/{post_id}/comments/{comment_id}",
        headers=auth_header(user_token),
    )
    assert user_delete_resp.status_code == 403

    # Admin CAN delete any comment
    admin_delete_resp = await client.delete(
        f"/api/posts/{post_id}/comments/{comment_id}",
        headers=auth_header(admin_token),
    )
    assert admin_delete_resp.status_code == 204

    # Comment is gone from the list
    after_delete = await client.get(f"/api/posts/{post_id}/comments")
    assert after_delete.status_code == 200
    assert after_delete.json() == []


@pytest.mark.anyio
async def test_comments_validation_and_not_found(
    client: AsyncClient, db_session: AsyncSession
):
    post_id, _, admin_token = await _create_sample_post(client, db_session)
    headers = auth_header(admin_token)

    blank_resp = await client.post(
        f"/api/posts/{post_id}/comments",
        json={"content": "    "},
        headers=headers,
    )
    assert blank_resp.status_code == 422

    missing_post_list = await client.get("/api/posts/99999/comments")
    assert missing_post_list.status_code == 404

    missing_post_create = await client.post(
        "/api/posts/99999/comments",
        json={"content": "Post nao existe"},
        headers=headers,
    )
    assert missing_post_create.status_code == 404

    missing_comment_delete = await client.delete(
        f"/api/posts/{post_id}/comments/99999",
        headers=headers,
    )
    assert missing_comment_delete.status_code == 404
