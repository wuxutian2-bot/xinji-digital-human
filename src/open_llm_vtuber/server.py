"""
Open-LLM-VTuber Server
========================
This module contains the WebSocket server for Open-LLM-VTuber, which handles
the WebSocket connections, serves static files, and manages the web tool.
It uses FastAPI for the server and Starlette for static file serving.
"""

import os
import shutil

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import Response
from starlette.staticfiles import StaticFiles as StarletteStaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .routes import ClientConnections, init_client_ws_route, init_webtool_routes, init_proxy_route
from .service_context import ServiceContext
from .config_manager.utils import Config
from .local_profile_boundary import LocalProfileBoundaryMiddleware
from .mental_health.product_routes import init_product_routes
from .mental_health.voice_preferences import VoicePreferences
from .auth import AuthService
from .auth.admin_routes import AdminNoStoreMiddleware, init_admin_routes
from .auth.routes import UserStoreProvider, init_auth_routes


# Create a custom StaticFiles class that adds CORS headers
class CORSStaticFiles(StarletteStaticFiles):
    """
    Static files handler that adds CORS headers to all responses.
    Needed because Starlette StaticFiles might bypass standard middleware.
    """

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)

        # Add CORS headers to all responses
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "*"

        if path.endswith(".js"):
            response.headers["Content-Type"] = "application/javascript"

        return response


class SPAStaticFiles(CORSStaticFiles):
    """Serve index.html for client-side routes such as /login or /insights."""

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            last_segment = path.rsplit("/", 1)[-1]
            if (
                exc.status_code == 404
                and scope.get("method") in {"GET", "HEAD"}
                and not path.startswith("api/")
                and "." not in last_segment
            ):
                return await super().get_response("index.html", scope)
            raise


class AvatarStaticFiles(CORSStaticFiles):
    """
    Avatar files handler with security restrictions and CORS headers
    """

    async def get_response(self, path: str, scope):
        allowed_extensions = (".jpg", ".jpeg", ".png", ".gif", ".svg")
        if not any(path.lower().endswith(ext) for ext in allowed_extensions):
            return Response("Forbidden file type", status_code=403)
        response = await super().get_response(path, scope)
        return response


class WebSocketServer:
    """
    API server for Open-LLM-VTuber. This contains the websocket endpoint for the client, hosts the web tool, and serves static files.

    Creates and configures a FastAPI app, registers all routes
    (WebSocket, web tools, proxy) and mounts static assets with CORS.

    Args:
        config (Config): Application configuration containing system settings.
        default_context_cache (ServiceContext, optional):
            Pre‑initialized service context for sessions' service context to reference to.
            **If omitted, `initialize()` method needs to be called to load service context.**

    Notes:
        - If default_context_cache is omitted, call `await initialize()` to load service context cache.
        - Use `clean_cache()` to clear and recreate the local cache directory.
    """

    def __init__(self, config: Config, default_context_cache: ServiceContext = None):
        self.app = FastAPI(title="Open-LLM-VTuber Server")  # Added title for clarity
        self.config = config
        self.default_context_cache = (
            default_context_cache or ServiceContext()
        )  # Use provided context or initialize a new empty one waiting to be loaded
        # It will be populated during the initialize method call

        mental_health = (
            config.character_config.agent_config.agent_settings.mental_health_agent
        )
        multi_user = bool(
            mental_health
            and mental_health.memory.enabled
            and mental_health.memory.mode == "multi_user"
        )

        # Add global CORS middleware
        if multi_user:
            # Credentialed requests need explicit origins, never "*".
            allowed = config.system_config.allowed_origins
            self.app.add_middleware(
                CORSMiddleware,
                allow_origins=allowed,
                allow_origin_regex=None
                if allowed
                else r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$",
                allow_credentials=True,
                allow_methods=["*"],
                allow_headers=["*"],
            )
        else:
            self.app.add_middleware(
                CORSMiddleware,
                allow_origins=["*"],
                allow_credentials=True,
                allow_methods=["*"],
                allow_headers=["*"],
            )

        if (
            mental_health
            and mental_health.memory.enabled
            and mental_health.memory.mode == "local_user"
        ):
            # Added last so it wraps CORS, HTTP routes, assets and WebSockets.
            self.app.add_middleware(
                LocalProfileBoundaryMiddleware, port=config.system_config.port
            )

        # Include routes, passing the context instance
        # The context will be populated during the initialize step
        self.auth_service = AuthService(
            config.system_config.auth_db_path,
            session_ttl_seconds=config.system_config.session_ttl_seconds,
        )
        self.app.add_middleware(AdminNoStoreMiddleware)
        connections = ClientConnections()
        voices = VoicePreferences()
        stores = UserStoreProvider(self.default_context_cache)
        self.app.include_router(
            init_auth_routes(
                self.default_context_cache,
                self.auth_service,
                voices=voices,
                stores=stores,
                disconnect_user=connections.disconnect_user,
            )
        )
        self.app.include_router(
            init_admin_routes(
                self.default_context_cache,
                self.auth_service,
                voices=voices,
                stores=stores,
                connection_count=connections.count,
                disconnect_user=connections.disconnect_user,
            )
        )
        self.app.include_router(
            init_client_ws_route(
                default_context_cache=self.default_context_cache,
                auth_service=self.auth_service,
                connections=connections,
            ),
        )
        self.app.include_router(
            init_webtool_routes(default_context_cache=self.default_context_cache),
        )
        self.app.include_router(
            init_product_routes(
                self.default_context_cache,
                auth_service=self.auth_service,
                voices=voices,
                stores=stores,
            )
        )

        # Initialize and include proxy routes if proxy is enabled
        system_config = config.system_config
        if hasattr(system_config, "enable_proxy") and system_config.enable_proxy:
            # Construct the server URL for the proxy
            host = system_config.host
            port = system_config.port
            server_url = f"ws://{host}:{port}/client-ws"
            self.app.include_router(
                init_proxy_route(server_url=server_url),
            )

        # Mount cache directory first (to ensure audio file access)
        if not os.path.exists("cache"):
            os.makedirs("cache")
        self.app.mount(
            "/cache",
            CORSStaticFiles(directory="cache"),
            name="cache",
        )

        # Mount static files with CORS-enabled handlers
        self.app.mount(
            "/live2d-models",
            CORSStaticFiles(directory="live2d-models"),
            name="live2d-models",
        )
        self.app.mount(
            "/bg",
            CORSStaticFiles(directory="backgrounds"),
            name="backgrounds",
        )
        self.app.mount(
            "/avatars",
            AvatarStaticFiles(directory="avatars"),
            name="avatars",
        )

        # Mount web tool directory separately from frontend
        if os.path.isdir("web_tool"):
            self.app.mount(
                "/web-tool",
                CORSStaticFiles(directory="web_tool", html=True),
                name="web_tool",
            )

        # Mount main frontend last (as catch-all)
        self.app.mount(
            "/",
            SPAStaticFiles(directory=config.system_config.frontend_dir, html=True),
            name="frontend",
        )

    async def initialize(self):
        """Asynchronously load the service context from config.
        Calling this function is needed if default_context_cache was not provided to the constructor."""
        await self.default_context_cache.load_from_config(self.config)

    @staticmethod
    def clean_cache():
        """Clean the cache directory by removing and recreating it."""
        cache_dir = "cache"
        if os.path.exists(cache_dir):
            shutil.rmtree(cache_dir)
            os.makedirs(cache_dir)
