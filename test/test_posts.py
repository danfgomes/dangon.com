from io import BytesIO

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio.session import AsyncSession

from src.routers.users import login_for_access_token
from test.conftest import auth_header, create_admin_user, create_test_user, login_user


@pytest.mark.anyio
async def test_get_posts_empty(client: AsyncClient):
    response = await client.get("/api/posts/")

    assert response.status_code == 200
    data = response.json()
    assert data["posts"] == []
    assert data["total"] == 0
    assert data["has_more"] is False


@pytest.mark.anyio
async def test_get_post_not(client: AsyncClient):
    response = await client.get("/api/posts/9999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Post not found!"


@pytest.mark.anyio
async def test_create_post_success(client: AsyncClient, db_session: AsyncSession):

    admin = await create_admin_user(client, db_session)
    token = await login_user(client, email=admin["email"], password="adminpassword123")
    headers = auth_header(token)

    response = await client.post(
        "/api/posts/",
        data={"title": "Meu Post", "content": "conteudo", "category": "Backend"},
        headers=headers,
    )

    assert response.status_code == 201, response.text
    resposta = response.json()
    assert resposta["title"] == "Meu Post"
    assert resposta["content"] == "conteudo"
    assert resposta["author_id"] == admin["id"]
    assert resposta["image_file"] is None


@pytest.mark.anyio
async def test_create_post_forbidden_for_regular_user(
    client: AsyncClient, db_session: AsyncSession
):
    user = await create_test_user(client)

    token = await login_user(client, email=user["email"])
    headers = auth_header(token)

    response = await client.post(
        "/api/posts/",
        data={"title": "Post Bloqueado", "content": "newconte", "category": "Backend"},
        headers=headers,
    )

    assert response.status_code == 403


@pytest.mark.anyio
async def test_create_post_unauthorized(client: AsyncClient):

    response = await client.post(
        "api/posts/",
        data={"title": "Sem token", "content": "conteudo", "Category": "Backend"},
    )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_search_for_post_by_id(client: AsyncClient, db_session: AsyncSession):
    admin = await create_admin_user(client, db_session)
    token = await login_user(client, email=admin["email"], password="adminpassword123")

    create_response = await client.post(
        "api/posts/",
        data={"title": "newPost", "content": "conteudo", "category": "Backend"},
        headers=auth_header(token),
    )

    post_id = create_response.json()["id"]

    response = await client.get(f"/api/posts/{post_id}")

    assert response.status_code == 200
    assert response.json()["title"] == "newPost"
    assert response.json()["id"] == post_id


@pytest.mark.anyio
async def test_update_post_author(client: AsyncClient, db_session: AsyncSession):
    admin = await create_admin_user(client, db_session)
    token = await login_user(client, email=admin["email"], password="adminpassword123")
    headers = auth_header(token)

    create_post = await client.post(
        "/api/posts/",
        data={"title": "newPost", "content": "conteudo", "category": "Backend"},
        headers=headers,
    )

    post_id = create_post.json()["id"]

    update_post = await client.patch(
        f"/api/posts/{post_id}",
        json={
            "title": "newPostUpdate",
            "content": "conteudoUpdate",
            "category": "BackendUpdate",
        },
        headers=headers,
    )

    response = update_post

    assert response.status_code == 200
    assert update_post.json()["title"] == "newPostUpdate"
    assert update_post.json()["content"] == "conteudoUpdate"


@pytest.mark.anyio
async def test_author_has_permission__to_modify(
    client: AsyncClient, db_session: AsyncSession
):
    admin = await create_admin_user(client, db_session)
    token = await login_user(client, email=admin["email"], password="adminpassword123")
    headers = auth_header(token)

    create_post_admin = await client.post(
        "/api/posts/",
        data={
            "title": "postadmin",
            "content": "conteudo_do_post",
            "category": "Back-end",
        },
        headers=headers,
    )
    post_id = create_post_admin.json()["id"]

    user2 = await create_admin_user(
        client,
        db_session,
        username="admin2",
        email="admin2@example.com",
    )
    token2 = await login_user(client, email=user2["email"], password="adminpassword123")
    headers = auth_header(token2)

    update_post_user = await client.patch(
        f"/api/posts/{post_id}",
        json={
            "title": "postuser",
            "content": "conteudo_do_post",
            "category": "front-end",
        },
        headers=headers,
    )
    assert update_post_user.status_code == 403


@pytest.mark.anyio
async def test_delete_post_success(client: AsyncClient, db_session: AsyncSession):
    admin = await create_admin_user(client, db_session)
    token = await login_user(client, admin["email"], password="adminpassword123")
    headers = auth_header(token)

    create_post = await client.post(
        "/api/posts/",
        data={"title": "newPost", "content": "conteudoNew", "category": "Backend"},
        headers=headers,
    )

    post_id = create_post.json()["id"]

    response = await client.delete(f"/api/posts/{post_id}", headers=headers)

    assert response.status_code == 204
    get_response = await client.get(f"/api/posts/{post_id}")
    assert get_response.status_code == 404


@pytest.mark.anyio
async def test_delete_post_forbidden_other_author(
    client: AsyncClient, db_session: AsyncSession
):
    admin1 = await create_admin_user(client, db_session)
    token1 = await login_user(
        client, email=admin1["email"], password="adminpassword123"
    )
    headers1 = auth_header(token1)

    create_post = await client.post(
        "/api/posts/",
        data={
            "title": "Post Admin 1",
            "content": "conteudo_do_post",
            "category": "Backend",
        },
        headers=headers1,
    )
    post_id = create_post.json()["id"]

    admin2 = await create_admin_user(
        client,
        db_session,
        username="admin2",
        email="admin2@example.com",
    )
    token2 = await login_user(
        client, email=admin2["email"], password="adminpassword123"
    )
    headers2 = auth_header(token2)

    response = await client.delete(f"/api/posts/{post_id}", headers=headers2)

    assert response.status_code == 403


@pytest.mark.anyio
async def test_create_post_with_image(client: AsyncClient, db_session: AsyncSession):
    admin = await create_admin_user(client, db_session)
    token = await login_user(client, email=admin["email"], password="adminpassword123")
    headers = auth_header(token)

    buf = BytesIO()
    Image.new("RGB", (100, 100), color="blue").save(buf, format="PNG")
    buf.seek(0)

    response = await client.post(
        "/api/posts/",
        data={
            "title": "Post com Imagem",
            "content": "conteudo_com_capa",
            "category": "Backend",
        },
        files={"image": ("capa.png", buf, "image/png")},
        headers=headers,
    )

    assert response.status_code == 201, response.text
    assert response.json()["image_file"] is not None


@pytest.mark.anyio
async def test_create_post_preserves_rich_formatting_and_sanitizes_xss(
    client: AsyncClient, db_session: AsyncSession
):
    admin = await create_admin_user(client, db_session)
    token = await login_user(client, email=admin["email"], password="adminpassword123")
    headers = auth_header(token)

    raw_html = (
        "<h2>Introducao</h2>"
        "<p>Texto em <strong>negrito</strong>, <em>italico</em>, <u>sublinhado</u> e "
        '<a href="https://example.com" onclick="alert(1)">link</a>.</p>'
        "<blockquote>Citacao editorial</blockquote>"
        "<pre><code>name = a;\nage = B;</code></pre>"
        "<script>alert('xss')</script>"
        '<a href="javascript:alert(1)">link invalido</a>'
    )

    response = await client.post(
        "/api/posts/",
        data={
            "title": "Post Formatado",
            "content": raw_html,
            "category": "Technology, Back-end",
            "reading_time_min": "3",
        },
        headers=headers,
    )

    assert response.status_code == 201, response.text
    saved_content = response.json()["content"]
    assert "<h2>Introducao</h2>" in saved_content
    assert "<strong>negrito</strong>" in saved_content
    assert "<em>italico</em>" in saved_content
    assert "<u>sublinhado</u>" in saved_content
    assert "<blockquote>Citacao editorial</blockquote>" in saved_content
    assert "<pre><code>name = a;\nage = B;</code></pre>" in saved_content
    assert 'href="https://example.com"' in saved_content
    assert 'rel="noopener noreferrer"' in saved_content
    assert "<script>" not in saved_content
    assert "onclick" not in saved_content
    assert "javascript:" not in saved_content


@pytest.mark.anyio
async def test_create_post_rejects_empty_html_content(
    client: AsyncClient, db_session: AsyncSession
):
    admin = await create_admin_user(client, db_session)
    token = await login_user(client, email=admin["email"], password="adminpassword123")
    headers = auth_header(token)

    response = await client.post(
        "/api/posts/",
        data={
            "title": "Post Vazio",
            "content": "<p><br></p>",
            "category": "Geral",
        },
        headers=headers,
    )

    assert response.status_code == 422
