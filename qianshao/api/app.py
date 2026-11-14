from urllib.parse import quote, urlsplit

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .. import db
from ..config import get_settings
from ..services import auth, taxonomy_store
from .admin import router as admin_router
from .ask import router as ask_router
from .auth_routes import router as auth_router
from .decisions import router as decision_router
from .knowledge import router as knowledge_router
from .registration import router as registration_router
from .routes import router

FRONT_PAGES = {"/", "/index.html"}
ADMIN_PAGES = {"/admin", "/admin/", "/admin/index.html"}
STAFF_ONLY = {"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _user_from_cookie(request: Request):
    token = request.cookies.get(auth.SESSION_COOKIE)
    if not token:
        return None
    with db.SessionLocal() as session:
        user = auth.resolve(session, token)
        return (user.id, user.role) if user else None


def create_app() -> FastAPI:
    settings = get_settings()
    db.init_db()
    with db.SessionLocal() as session:
        auth.bootstrap_admin(session)
        taxonomy_store.ensure_fresh(session)
    app = FastAPI(title="GUARD API", version="0.2.0", description="GUARD 项目巡检、国别洞察和机会雷达")

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if request.url.path == "/api/auth/registration-requests":
            return JSONResponse({"detail": "请检查申请信息，密码至少 8 位，用户名仅支持字母、数字、点、下划线和连字符。"},
                                status_code=422)
        return await request_validation_exception_handler(request, exc)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path, method = request.url.path, request.method
        # CSRF：改数据的接口必须带自定义头。浏览器跨站请求带不了自定义头（会触发预检而被拒）
        if path.startswith("/api/") and method not in SAFE_METHODS and request.headers.get("x-qs") != "1":
            return JSONResponse({"detail": "缺少请求头 X-QS"}, status_code=403)
        if path in FRONT_PAGES or path in ADMIN_PAGES or path in STAFF_ONLY:
            who = _user_from_cookie(request)
            if who is None:
                target = "/admin/" if path in ADMIN_PAGES else ("/" if path in FRONT_PAGES else path)
                return RedirectResponse(f"/login?next={quote(target)}", status_code=302)
            if (path in ADMIN_PAGES or path in STAFF_ONLY) and auth.ROLE_RANK.get(who[1], 0) < auth.ROLE_RANK["operator"]:
                return RedirectResponse("/", status_code=302)
        response = await call_next(request)
        # 前端不经构建、文件名不带版本号；不加这个头，浏览器会按启发式缓存继续用旧的 JS / CSS
        if path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        else:
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"ok": True}

    @app.get("/login", include_in_schema=False)
    def login_page(request: Request, next: str = "/"):
        if _user_from_cookie(request):
            target = "/"
            if next.startswith("/") and not next.startswith("//") and "\\" not in next:
                if urlsplit(next).path in FRONT_PAGES | ADMIN_PAGES | STAFF_ONLY:
                    target = next
            return RedirectResponse(target, status_code=302)
        return FileResponse(settings.web_dir / "login.html")

    @app.get("/about", include_in_schema=False)
    def about_page():
        return FileResponse(settings.web_dir / "about.html")

    app.include_router(auth_router)
    app.include_router(registration_router)
    app.include_router(decision_router)
    app.include_router(ask_router)
    app.include_router(knowledge_router)
    app.include_router(router)
    app.include_router(admin_router)
    app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app
