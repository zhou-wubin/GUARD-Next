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
from .catalog import router as catalog_router
from .ask import router as ask_router
from .auth_routes import router as auth_router
from .decisions import router as decision_router
from .knowledge import router as knowledge_router
from .registration import router as registration_router
from .public import router as public_router
from .member import router as member_router, admin_router as memberships_router
from .editorial import router as editorial_router, admin_router as content_admin_router
from .client_services import router as services_router, admin_router as services_admin_router
from .client_projects import router as client_projects_router
from .entitlements import router as entitlements_router
from .workspace import router as workspace_router
from .routes import router
from .pages import page as html_page
from .parks import router as parks_router

FRONT_PAGES = {"/", "/index.html", "/team"}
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
        if path in ADMIN_PAGES or path in STAFF_ONLY:
            who = _user_from_cookie(request)
            if who is None:
                target = "/admin/" if path in ADMIN_PAGES else ("/" if path in FRONT_PAGES else path)
                return RedirectResponse(f"/login?next={quote(target)}", status_code=302)
            if (path in ADMIN_PAGES or path in STAFF_ONLY) and auth.ROLE_RANK.get(who[1], 0) < auth.ROLE_RANK["operator"]:
                return RedirectResponse("/", status_code=302)
        # 对外客户与内部项目协作权限分开；开通会员不授予内部数据访问权。
        if path.startswith("/api/") and not path.startswith(("/api/auth/", "/api/member/", "/api/public/")):
            who = _user_from_cookie(request)
            if who and who[1] == "client":
                return JSONResponse({"detail": "请前往客户中心"}, status_code=403)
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

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/index.html", methods=["GET", "HEAD"], include_in_schema=False)
    def home_page(request: Request):
        return html_page("about.html", headers={"Vary": "Cookie", "Cache-Control": "private, no-cache"})

    @app.api_route("/team", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/admin", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/admin/", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/admin/index.html", methods=["GET", "HEAD"], include_in_schema=False)
    def team_page(request: Request):
        # /admin remains an operator-only alias. Both URLs boot the same router.
        who = _user_from_cookie(request)
        if not who:
            return RedirectResponse("/login?next=/team", status_code=302)
        if who[1] == "client":
            return RedirectResponse("/member", status_code=302)
        return FileResponse(settings.web_dir / "index.html", headers={"Vary": "Cookie", "Cache-Control": "private, no-store"})

    @app.get("/login", include_in_schema=False)
    def login_page(request: Request, next: str = "/"):
        who = _user_from_cookie(request)
        if who:
            if who[1] == "client":
                target = next if next.startswith(("/member?", "/member#")) and "\\" not in next else "/member"
                return RedirectResponse(target, status_code=302)
            target = "/team"
            if next.startswith("/") and not next.startswith("//") and "\\" not in next:
                if urlsplit(next).path in FRONT_PAGES | ADMIN_PAGES | STAFF_ONLY | {"/member"}:
                    target = "/team" if next in ("/", "/index.html") else next
            return RedirectResponse(target, status_code=302)
        return html_page("login.html")

    @app.get("/about", include_in_schema=False)
    def about_page():
        return html_page("about.html")

    @app.get("/procurement", include_in_schema=False)
    def procurement_page():
        return html_page("procurement.html")

    @app.get("/parks", include_in_schema=False)
    @app.get("/parks/{park_id}", include_in_schema=False)
    def parks_page():
        return html_page("parks.html")

    @app.get("/member", include_in_schema=False)
    def member_page():
        return html_page("member.html")

    @app.get("/services", include_in_schema=False)
    def services_page():
        return html_page("services.html")

    @app.get("/investment", include_in_schema=False)
    @app.get("/risk", include_in_schema=False)
    @app.get("/guides", include_in_schema=False)
    @app.get("/research", include_in_schema=False)
    @app.get("/procedures", include_in_schema=False)
    @app.get("/training", include_in_schema=False)
    @app.get("/events", include_in_schema=False)
    @app.get("/library/{slug}", include_in_schema=False)
    def content_page():
        return html_page("catalog.html")

    @app.get("/about.html", include_in_schema=False)
    @app.get("/procurement.html", include_in_schema=False)
    @app.get("/member.html", include_in_schema=False)
    @app.get("/services.html", include_in_schema=False)
    @app.get("/catalog.html", include_in_schema=False)
    @app.get("/login.html", include_in_schema=False)
    def legacy_public_page(request: Request):
        target=request.url.path.removesuffix(".html")
        return RedirectResponse("/guides" if target=="/catalog" else target,status_code=302)

    app.include_router(member_router)
    app.include_router(entitlements_router)
    app.include_router(workspace_router)
    app.include_router(client_projects_router)
    app.include_router(services_router)
    app.include_router(services_admin_router)
    app.include_router(memberships_router)
    app.include_router(editorial_router)
    app.include_router(content_admin_router)
    app.include_router(auth_router)
    app.include_router(registration_router)
    app.include_router(public_router)
    app.include_router(parks_router)
    app.include_router(decision_router)
    app.include_router(ask_router)
    app.include_router(knowledge_router)
    app.include_router(router)
    app.include_router(catalog_router)
    app.include_router(admin_router)
    app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app
