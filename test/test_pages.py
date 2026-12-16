import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from test.conftest import auth_header, create_admin_user, login_user


@pytest.mark.anyio
@pytest.mark.parametrize(
    "url",
    [
        "/",
        "/posts",
        "/posts/new",
        "/create-account",
        "/forgot-password",
        "/account",
        "/account/password",
    ],
)
async def test_static_pages_render_ok(client: AsyncClient, url: str):
    response = await client.get(url)
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


@pytest.mark.anyio
async def test_reset_password_page_sets_referrer_policy(client: AsyncClient):
    response = await client.get("/reset-password")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert response.headers.get("referrer-policy") == "no-referrer"


@pytest.mark.anyio
async def test_verify_email_page_sets_referrer_policy(client: AsyncClient):
    response = await client.get("/verify-email")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert response.headers.get("referrer-policy") == "no-referrer"


@pytest.mark.anyio
@pytest.mark.parametrize("docs_path", ["/docs", "/redoc", "/openapi.json"])
async def test_docs_disabled_in_production(client: AsyncClient, docs_path: str):
    response = await client.get(docs_path)
    assert response.status_code == 404


@pytest.mark.anyio
async def test_post_pages_with_data_and_not_found(
    client: AsyncClient, db_session: AsyncSession
):
    admin = await create_admin_user(
        client,
        db_session,
        username="admin_pages",
        email="admin_pages@example.com",
        password="adminpassword123",
    )
    token = await login_user(
        client,
        email=admin["email"],
        password="adminpassword123",
    )

    create_resp = await client.post(
        "/api/posts/",
        data={
            "title": "Post Renderizado no HTML",
            "content": "Conteudo completo do artigo",
            "category": "Tech",
        },
        headers=auth_header(token),
    )
    assert create_resp.status_code == 201
    post_id = create_resp.json()["id"]

    home_resp = await client.get("/")
    assert home_resp.status_code == 200
    assert "Post Renderizado no HTML" in home_resp.text

    #
    list_resp = await client.get("/posts")
    assert list_resp.status_code == 200
    assert "Post Renderizado no HTML" in list_resp.text

    detail_resp = await client.get(f"/posts/{post_id}")
    assert detail_resp.status_code == 200
    assert "Post Renderizado no HTML" in detail_resp.text
    assert "Conteudo completo do artigo" in detail_resp.text

    not_found_resp = await client.get("/posts/99999")
    assert not_found_resp.status_code == 404
