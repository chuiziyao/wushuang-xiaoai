"""页面路由：服务端渲染（Jinja2），交互走 /api JSON 接口。"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import APP_NAME, __version__
from ..llm.providers import PRESETS
from ..music.platforms import platform_overviews
from ..utils.timefmt import fmt_ts
from .auth import (
    COOKIE_NAME,
    create_session,
    is_admin,
    verify_password,
)

TEMPLATES_DIR = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
# 存储为 UTC，页面按 WUSHUANG_TZ（默认 Asia/Shanghai）显示
templates.env.filters["localtime"] = fmt_ts

# 账号/登录状态码 → 中文（expired 统一显示为"登录失效"）
STATUS_ZH = {
    "ok": "正常",
    "expired": "登录失效",
    "verification_required": "待安全验证",
    "logged_out": "未登录",
    "unknown": "未知",
}
templates.env.filters["zhstatus"] = lambda s: STATUS_ZH.get(s, s)


def _is_frame(request: Request) -> bool:
    """是否处于外壳 iframe 内：显式 ?frame=1 优先（不依赖浏览器 Sec-Fetch-Dest 头）。"""
    return (request.query_params.get("frame") == "1"
            or request.headers.get("sec-fetch-dest", "").lower() == "iframe")


def _frame_url(request: Request, path: str) -> str:
    return path + ("?frame=1" if _is_frame(request) else "")


def _render(request: Request, name: str, active: str, status_code: int = 200, **extra):
    settings = getattr(request.app.state, "settings", None)
    frame = _is_frame(request)
    ctx = {
        "request": request,
        "app_name": APP_NAME,
        "version": __version__,
        "active": active,
        "desktop": bool(getattr(settings, "desktop", False)),
        "frame": frame,
        **extra,
    }
    # 外壳架构：顶层返回 shell(持久导航+后台播放器+iframe)；iframe 内返回纯内容页。
    if frame:
        return templates.TemplateResponse(request, name, ctx, status_code=status_code)
    inner = request.url.path
    inner += ("?" + request.url.query + "&frame=1") if request.url.query else "?frame=1"
    shell_ctx = {
        "request": request,
        "app_name": APP_NAME,
        "version": __version__,
        "active": active,
        "desktop": bool(getattr(settings, "desktop", False)),
        "inner_src": inner,
    }
    return templates.TemplateResponse(request, "shell.html", shell_ctx,
                                      status_code=status_code)


def build_pages_router() -> APIRouter:
    router = APIRouter()

    @router.get("/login", response_class=HTMLResponse)
    async def login_page(request: Request):
        if await is_admin(request):
            return RedirectResponse("/", status_code=303)
        return _render(request, "login.html", "login", error="")

    @router.post("/login")
    async def login_submit(request: Request, password: str = Form(...)):
        storage = request.app.state.storage
        if not await verify_password(storage, password):
            return _render(request, "login.html", "login",
                           status_code=401, error="密码错误")
        token = await create_session(storage)
        resp = RedirectResponse(_frame_url(request, "/"), status_code=303)
        resp.set_cookie(
            COOKIE_NAME, token, httponly=True, samesite="lax", max_age=7 * 86400
        )
        return resp

    @router.get("/logout")
    async def logout(request: Request):
        token = request.cookies.get(COOKIE_NAME)
        if token:
            await request.app.state.storage.delete_session(token)
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(COOKIE_NAME)
        return resp

    async def _guard(request: Request):
        if not await is_admin(request):
            return RedirectResponse(_frame_url(request, "/login"), status_code=303)
        return None

    async def _music_platforms(request: Request) -> list[dict]:
        st = request.app.state
        if st.settings.desktop:
            return []  # 桌面版无音乐平台登录/同步
        accounts = await st.storage.list_music_accounts()
        return platform_overviews(accounts, set(st.clients))

    @router.get("/", response_class=HTMLResponse)
    async def dashboard(request: Request):
        if (r := await _guard(request)) is not None:
            return r
        storage = request.app.state.storage
        manager = request.app.state.manager
        music = request.app.state.music
        devices = await storage.list_devices()
        for d in devices:
            d["now_playing"] = music.now_playing(d["did"])
            d["running"] = d["did"] in request.app.state.dispatcher.running_devices()
        return _render(
            request, "dashboard.html", "dashboard",
            devices=devices,
            xiaomi=await manager.status(),
            netease=await storage.get_music_account("netease") or {},
            providers=await storage.list_providers(),
            tracks=await storage.count_tracks(),
            chats=await storage.recent_chat_logs(limit=8),
            syncs=await storage.recent_sync_logs(limit=5),
            music_platforms=await _music_platforms(request),
            speaker_base_url=request.app.state.settings.speaker_base_url(),
        )

    @router.get("/accounts", response_class=HTMLResponse)
    async def accounts(request: Request):
        if (r := await _guard(request)) is not None:
            return r
        storage = request.app.state.storage
        providers = [
            {**p, "has_key": bool(p["api_key_enc"]), "api_key_enc": ""}
            for p in await storage.list_providers()
        ]
        return _render(
            request, "accounts.html", "accounts",
            xiaomi=await request.app.state.manager.status(),
            netease=await storage.get_music_account("netease") or {},
            music_platforms=await _music_platforms(request),
            providers=providers,
            presets=PRESETS,
        )

    @router.get("/devices", response_class=HTMLResponse)
    async def devices_page(request: Request):
        if (r := await _guard(request)) is not None:
            return r
        storage = request.app.state.storage
        devices = await storage.list_devices()
        running = request.app.state.dispatcher.running_devices()
        for d in devices:
            d["running"] = d["did"] in running
        return _render(request, "devices.html", "devices", devices=devices)

    @router.get("/music", response_class=HTMLResponse)
    async def music_page(request: Request):
        if (r := await _guard(request)) is not None:
            return r
        storage = request.app.state.storage
        settings = request.app.state.settings
        from ..music.library import display_folder
        devices = [d for d in await storage.list_devices() if d["enabled"]]
        counts = await storage.playlist_track_counts()
        pls = await storage.list_playlists()
        for p in pls:
            p["count"] = counts.get(p["id"], 0)
            p["folder_display"] = display_folder(
                settings.music_dir, settings.music_host_dir, p.get("folder") or "")
        features = {
            "llm": (await storage.get_setting("feature_llm", "true")) == "true",
            "music": (await storage.get_setting("feature_music", "true")) == "true",
        }
        return _render(
            request, "music.html", "music",
            devices=devices, playlists=pls, features=features,
            tracks=await storage.count_tracks(),
            music_dir=str(settings.music_dir),
            music_host_dir=settings.music_host_dir or str(settings.music_dir),
        )

    # 旧的音乐/曲库/在线音源/播放页统一并入「音乐」单页（保留路由重定向，兼容旧 APK/书签）
    @router.get("/library")
    async def library_page(request: Request):
        return RedirectResponse(_frame_url(request, "/music"), status_code=303)

    @router.get("/online")
    async def online_page(request: Request):
        return RedirectResponse(_frame_url(request, "/music"), status_code=303)

    @router.get("/player")
    async def player_page(request: Request):
        return RedirectResponse(_frame_url(request, "/music"), status_code=303)

    @router.get("/chat", response_class=HTMLResponse)
    async def chat_page(request: Request):
        if (r := await _guard(request)) is not None:
            return r
        storage = request.app.state.storage
        return _render(
            request, "chat.html", "chat",
            chats=await storage.recent_chat_logs(limit=100),
            devices=await storage.list_devices(),
        )

    @router.get("/settings", response_class=HTMLResponse)
    async def settings_page(request: Request):
        if (r := await _guard(request)) is not None:
            return r
        storage = request.app.state.storage
        settings = await storage.all_settings()
        settings.pop("admin_hash", None)
        settings.pop("admin_salt", None)
        bootstrap = request.app.state.settings
        return _render(
            request, "settings.html", "settings",
            runtime=settings,
            public_url=bootstrap.public_url,
            speaker_base_url=bootstrap.speaker_base_url(),
            ncm_api_url=bootstrap.ncm_api_url,
            kugou_api_url=bootstrap.kugou_api_url,
            qq_api_url=bootstrap.qq_api_url,
            qishui_api_url=bootstrap.qishui_api_url,
            music_dir=str(bootstrap.music_dir),
            port=bootstrap.port,
        )

    return router
