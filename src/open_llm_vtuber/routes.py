import asyncio
import os
import json
from dataclasses import dataclass, field
from uuid import uuid4
from datetime import datetime
from fastapi import APIRouter, WebSocket, UploadFile, File, Response
from starlette.responses import JSONResponse
from starlette.websockets import WebSocketDisconnect, WebSocketState
from loguru import logger
from .asr.audio_input import MAX_UPLOAD_BYTES, decode_wav
from .service_context import ServiceContext
from .websocket_handler import WebSocketHandler
from .proxy_handler import ProxyHandler
from .auth.routes import extract_token_from_websocket, get_memory_mode


@dataclass
class _ClientConnection:
    user_id: str | None
    task: asyncio.Task
    stopped: asyncio.Event = field(default_factory=asyncio.Event)
    stopping: bool = False


class ClientConnections:
    """Active client sockets, including those still initializing."""

    def __init__(self):
        self.sockets: dict[WebSocket, _ClientConnection] = {}

    def count(self) -> int:
        return len(self.sockets)

    async def disconnect_user(self, user_id: str) -> None:
        connections = [connection for connection in self.sockets.values() if connection.user_id == user_id]
        for connection in connections:
            if not connection.stopping:
                connection.stopping = True
                connection.task.cancel()
        await asyncio.gather(*(connection.stopped.wait() for connection in connections))


def init_client_ws_route(
    default_context_cache: ServiceContext, auth_service=None, connections: ClientConnections | None = None,
) -> APIRouter:
    """
    Create and return API routes for handling the `/client-ws` WebSocket connections.

    Args:
        default_context_cache: Default service context cache for new sessions.

    Returns:
        APIRouter: Configured router with WebSocket endpoint.
    """

    router = APIRouter()
    ws_handler = WebSocketHandler(default_context_cache)
    connections = connections or ClientConnections()

    @router.websocket("/client-ws")
    async def websocket_endpoint(websocket: WebSocket):
        """WebSocket endpoint for client connections"""
        user = None
        if get_memory_mode(default_context_cache) == "multi_user":
            user = (
                auth_service.get_user_by_token(extract_token_from_websocket(websocket))
                if auth_service
                else None
            )
            if user is None:
                await websocket.close(code=4401, reason="Authentication required")
                return
        client_uid = str(uuid4())
        connection = _ClientConnection(user.id if user else None, asyncio.current_task())
        connections.sockets[websocket] = connection
        try:
            await websocket.accept()
            await ws_handler.handle_new_connection(
                websocket,
                client_uid,
                user_id=user.id if user else None,
                user_display_name=user.display_name if user else None,
            )
            await ws_handler.handle_websocket_communication(websocket, client_uid)
        except WebSocketDisconnect:
            pass
        except asyncio.CancelledError:
            if not connection.stopping:
                raise
            if websocket.application_state != WebSocketState.DISCONNECTED:
                try:
                    await websocket.close(code=4401, reason="Session revoked")
                except (OSError, RuntimeError, WebSocketDisconnect):
                    pass
        except Exception as e:
            logger.error(f"Error in WebSocket connection: {e}")
            raise
        finally:
            connection.stopping = True
            try:
                await ws_handler.handle_disconnect(client_uid)
            finally:
                connections.sockets.pop(websocket, None)
                connection.stopped.set()

    return router


def init_proxy_route(server_url: str) -> APIRouter:
    """
    Create and return API routes for handling proxy connections.

    Args:
        server_url: The WebSocket URL of the actual server

    Returns:
        APIRouter: Configured router with proxy WebSocket endpoint
    """
    router = APIRouter()
    proxy_handler = ProxyHandler(server_url)

    @router.websocket("/proxy-ws")
    async def proxy_endpoint(websocket: WebSocket):
        """WebSocket endpoint for proxy connections"""
        try:
            await proxy_handler.handle_client_connection(websocket)
        except Exception as e:
            logger.error(f"Error in proxy connection: {e}")
            raise

    return router


def init_webtool_routes(default_context_cache: ServiceContext) -> APIRouter:
    """
    Create and return API routes for handling web tool interactions.

    Args:
        default_context_cache: Default service context cache for new sessions.

    Returns:
        APIRouter: Configured router with WebSocket endpoint.
    """

    router = APIRouter()

    @router.get("/web-tool")
    async def web_tool_redirect():
        """Redirect /web-tool to /web_tool/index.html"""
        return Response(status_code=302, headers={"Location": "/web-tool/index.html"})

    @router.get("/web_tool")
    async def web_tool_redirect_alt():
        """Redirect /web_tool to /web_tool/index.html"""
        return Response(status_code=302, headers={"Location": "/web-tool/index.html"})

    @router.get("/live2d-models/info")
    async def get_live2d_folder_info():
        """Get information about available Live2D models"""
        live2d_dir = "live2d-models"
        if not os.path.exists(live2d_dir):
            return JSONResponse(
                {"error": "Live2D models directory not found"}, status_code=404
            )

        valid_characters = []
        supported_extensions = [".png", ".jpg", ".jpeg"]

        for entry in os.scandir(live2d_dir):
            if entry.is_dir():
                folder_name = entry.name.replace("\\", "/")
                model3_file = os.path.join(
                    live2d_dir, folder_name, f"{folder_name}.model3.json"
                ).replace("\\", "/")

                if os.path.isfile(model3_file):
                    # Find avatar file if it exists
                    avatar_file = None
                    for ext in supported_extensions:
                        avatar_path = os.path.join(
                            live2d_dir, folder_name, f"{folder_name}{ext}"
                        )
                        if os.path.isfile(avatar_path):
                            avatar_file = avatar_path.replace("\\", "/")
                            break

                    valid_characters.append(
                        {
                            "name": folder_name,
                            "avatar": avatar_file,
                            "model_path": model3_file,
                        }
                    )
        return JSONResponse(
            {
                "type": "live2d-models/info",
                "count": len(valid_characters),
                "characters": valid_characters,
            }
        )

    @router.post("/asr")
    async def transcribe_audio(file: UploadFile = File(...)):
        """
        Endpoint for transcribing audio using the ASR engine
        """
        logger.info(f"Received audio file for transcription: {file.filename}")

        if default_context_cache.asr_engine is None:
            return Response(
                content=json.dumps(
                    {"error": "Speech input is disabled. Please use text input."}
                ),
                status_code=503,
                media_type="application/json",
            )

        try:
            contents = await file.read(MAX_UPLOAD_BYTES + 1)
            audio_array = decode_wav(
                contents, default_context_cache.asr_engine.SAMPLE_RATE
            )

            text = await default_context_cache.asr_engine.async_transcribe_np(
                audio_array
            )
            if not text or not text.strip():
                raise ValueError(
                    "No speech recognized. Please try again or use text input."
                )
            text = text.strip()
            logger.info("Audio transcription completed.")
            return {"text": text}

        except ValueError as e:
            logger.error(f"Audio format error: {e}")
            return Response(
                content=json.dumps({"error": str(e)}),
                status_code=400,
                media_type="application/json",
            )
        except Exception as e:
            logger.error(f"Error during transcription: {e}")
            return Response(
                content=json.dumps(
                    {"error": "Internal server error during transcription"}
                ),
                status_code=500,
                media_type="application/json",
            )

    @router.websocket("/tts-ws")
    async def tts_endpoint(websocket: WebSocket):
        """WebSocket endpoint for TTS generation"""
        await websocket.accept()
        logger.info("TTS WebSocket connection established")

        try:
            while True:
                data = await websocket.receive_json()
                text = data.get("text")
                if not text:
                    continue

                logger.info(f"Received text for TTS: {text}")

                # Split text into sentences
                sentences = [s.strip() for s in text.split(".") if s.strip()]

                try:
                    # Generate and send audio for each sentence
                    for sentence in sentences:
                        sentence = sentence + "."  # Add back the period
                        file_name = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{str(uuid4())[:8]}"
                        audio_path = (
                            await default_context_cache.tts_engine.async_generate_audio(
                                text=sentence, file_name_no_ext=file_name
                            )
                        )
                        logger.info(
                            f"Generated audio for sentence: {sentence} at: {audio_path}"
                        )

                        await websocket.send_json(
                            {
                                "status": "partial",
                                "audioPath": audio_path,
                                "text": sentence,
                            }
                        )

                    # Send completion signal
                    await websocket.send_json({"status": "complete"})

                except Exception as e:
                    logger.error(f"Error generating TTS: {e}")
                    await websocket.send_json({"status": "error", "message": str(e)})

        except WebSocketDisconnect:
            logger.info("TTS WebSocket client disconnected")
        except Exception as e:
            logger.error(f"Error in TTS WebSocket connection: {e}")
            await websocket.close()

    return router
