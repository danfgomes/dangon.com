import os
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.config import settings
from src.database import get_db
from src.routers import comments as comments_router
from src.routers import pages as pages_router
from src.routers import posts as posts_router
from src.routers import users

docs_enabled = not settings.is_production

app = FastAPI(
    docs_url="/docs" if docs_enabled else None,
    redoc_url="/redoc" if docs_enabled else None,
    openapi_url="/openapi.json" if docs_enabled else None,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
MANIFEST_FILE = os.path.abspath(os.path.join(BASE_DIR, "..", "site.webmanifest"))

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

app.include_router(users.router)
app.include_router(posts_router.router)
app.include_router(comments_router.router)

app.include_router(pages_router.router)


@app.get("/health")
async def health_check(db: Annotated[AsyncSession, Depends(get_db)]):
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from exc
    return {"status": "healthy"}


@app.get("/site.webmanifest", include_in_schema=False)
def web_manifest():
    return FileResponse(MANIFEST_FILE, media_type="application/manifest+json")


def render_error_page(request: Request, status_code: int, message: str):
    return templates.TemplateResponse(
        request=request,
        name="error.html",
        context={
            "request": request,
            "status_code": status_code,
            "message": message,
        },
        status_code=status_code,
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    if request.url.path.startswith("/api"):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=exc.headers,
        )

    detail = (
        exc.detail
        if isinstance(exc.detail, str)
        else "Não foi possível concluir essa solicitação."
    )
    return render_error_page(request, exc.status_code, detail)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/api"):
        return JSONResponse(
            status_code=422, content={"detail": jsonable_encoder(exc.errors())}
        )

    return render_error_page(
        request,
        422,
        "Os dados enviados estão incompletos ou inválidos. Verifique e tente novamente.",
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    if request.url.path.startswith("/api"):
        return JSONResponse(
            status_code=500, content={"detail": "Internal Server Error"}
        )

    return render_error_page(
        request,
        500,
        "Aconteceu um erro inesperado. Tente novamente em instantes.",
    )
