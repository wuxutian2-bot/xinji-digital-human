import asyncio
import json
import re
import uuid
from dataclasses import replace
from datetime import datetime
from typing import List, Optional, Dict
from loguru import logger

from ..agent.output_types import DisplayText, Actions
from ..live2d_model import Live2dModel
from ..tts.tts_interface import TTSInterface
from ..tts.voice_controls import resolve_voice_controls
from ..utils.stream_audio import prepare_audio_payload
from .types import WebSocketSend


class TTSTaskManager:
    """Manages TTS tasks and ensures ordered delivery to frontend while allowing parallel TTS generation"""

    def __init__(self) -> None:
        self.task_list: List[asyncio.Task] = []
        self._lock = asyncio.Lock()
        # Queue to store ordered payloads
        self._payload_queue: asyncio.Queue[Dict] = asyncio.Queue()
        # Task to handle sending payloads in order
        self._sender_task: Optional[asyncio.Task] = None
        # Counter for maintaining order
        self._sequence_counter = 0
        self._next_sequence_to_send = 0

    async def speak(
        self,
        tts_text: str,
        display_text: DisplayText,
        actions: Optional[Actions],
        live2d_model: Live2dModel,
        tts_engine: TTSInterface,
        websocket_send: WebSocketSend,
    ) -> None:
        """
        Queue a TTS task while maintaining order of delivery.

        Args:
            tts_text: Text to synthesize
            display_text: Text to display in UI
            actions: Live2D model actions
            live2d_model: Live2D model instance
            tts_engine: TTS engine instance
            websocket_send: WebSocket send function
        """
        if (
            getattr(tts_engine, "text_only", False)
            or len(re.sub(r'[\s.,!?，。！？\'"』」）】\s]+', "", tts_text)) == 0
        ):
            logger.debug("Empty TTS text, sending silent display payload")
            # Get current sequence number for silent payload
            current_sequence = self._sequence_counter
            self._sequence_counter += 1

            # Start sender task if not running
            if not self._sender_task or self._sender_task.done():
                self._sender_task = asyncio.create_task(
                    self._process_payload_queue(websocket_send)
                )

            await self._send_silent_payload(display_text, actions, current_sequence)
            return

        logger.debug("Queuing TTS task: length={}", len(tts_text))

        # Get current sequence number
        current_sequence = self._sequence_counter
        self._sequence_counter += 1

        # Start sender task if not running
        if not self._sender_task or self._sender_task.done():
            self._sender_task = asyncio.create_task(
                self._process_payload_queue(websocket_send)
            )

        # Create and queue the TTS task
        task = asyncio.create_task(
            self._process_tts(
                tts_text=tts_text,
                display_text=display_text,
                actions=actions,
                live2d_model=live2d_model,
                tts_engine=tts_engine,
                sequence_number=current_sequence,
            )
        )
        self.task_list.append(task)

    async def _process_payload_queue(self, websocket_send: WebSocketSend) -> None:
        """
        Process and send payloads in correct order.
        Runs continuously until all payloads are processed.
        """
        buffered_payloads: Dict[tuple[int, int], tuple[Dict, bool]] = {}
        next_chunk = 0

        while True:
            try:
                item = await self._payload_queue.get()
                if len(item) == 2:
                    payload, sequence_number = item
                    chunk_index, is_last = 0, True
                else:
                    payload, sequence_number, chunk_index, is_last = item
                buffered_payloads[(sequence_number, chunk_index)] = (payload, is_last)

                while (self._next_sequence_to_send, next_chunk) in buffered_payloads:
                    next_payload, done_seq = buffered_payloads.pop(
                        (self._next_sequence_to_send, next_chunk)
                    )
                    await websocket_send(json.dumps(next_payload))
                    if done_seq:
                        self._next_sequence_to_send += 1
                        next_chunk = 0
                    else:
                        next_chunk += 1

                self._payload_queue.task_done()

            except asyncio.CancelledError:
                break

    async def _send_silent_payload(
        self,
        display_text: DisplayText,
        actions: Optional[Actions],
        sequence_number: int,
    ) -> None:
        """Queue a silent audio payload"""
        audio_payload = prepare_audio_payload(
            audio_path=None,
            display_text=display_text,
            actions=actions,
        )
        await self._payload_queue.put((audio_payload, sequence_number))

    async def _process_tts(
        self,
        tts_text: str,
        display_text: DisplayText,
        actions: Optional[Actions],
        live2d_model: Live2dModel,
        tts_engine: TTSInterface,
        sequence_number: int,
    ) -> None:
        """Process TTS generation and queue the result for ordered delivery"""
        audio_file_path = None
        streamed_any = False
        pending_chunk = None
        last_sent_idx = -1
        try:
            controls = resolve_voice_controls(tts_engine, actions)
            if actions is not None:
                actions = replace(actions, voice_applied=controls)
            if getattr(tts_engine, "stream_chunks", False) and hasattr(
                tts_engine, "async_stream_wav_chunks"
            ):
                async for chunk_index, wav_bytes in tts_engine.async_stream_wav_chunks(
                    tts_text,
                    speed=controls["speed"],
                    style=controls["style"],
                    energy=controls["energy"],
                    voice_id=controls.get("voice_id"),
                    instruction=controls.get("instruction"),
                ):
                    if pending_chunk is not None:
                        prev_idx, prev_path = pending_chunk
                        pending_chunk = None
                        try:
                            payload = prepare_audio_payload(
                                audio_path=prev_path,
                                display_text=display_text if prev_idx == 0 else DisplayText(text="", name=display_text.name, avatar=display_text.avatar),
                                actions=actions if prev_idx == 0 else None,
                            )
                            await self._payload_queue.put(
                                (payload, sequence_number, prev_idx, False)
                            )
                            last_sent_idx = prev_idx
                            streamed_any = True
                        finally:
                            tts_engine.remove_file(prev_path)
                    chunk_path = tts_engine._save(
                        wav_bytes,
                        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{str(uuid.uuid4())[:8]}_c{chunk_index}",
                    )
                    pending_chunk = (chunk_index, chunk_path)
                if pending_chunk is not None:
                    last_idx, last_path = pending_chunk
                    pending_chunk = None
                    try:
                        try:
                            payload = prepare_audio_payload(
                                audio_path=last_path,
                                display_text=display_text if last_idx == 0 else DisplayText(text="", name=display_text.name, avatar=display_text.avatar),
                                actions=actions if last_idx == 0 else None,
                            )
                        except ValueError:
                            if not streamed_any:
                                raise
                            payload = prepare_audio_payload(
                                audio_path=None,
                                display_text=DisplayText(text="", name=display_text.name, avatar=display_text.avatar),
                                actions=None,
                            )
                        await self._payload_queue.put(
                            (payload, sequence_number, last_idx, True)
                        )
                        last_sent_idx = last_idx
                        streamed_any = True
                    finally:
                        tts_engine.remove_file(last_path)
                    return
                raise RuntimeError("TTS stream returned no audio")
            audio_file_path = await self._generate_audio(
                tts_engine,
                tts_text,
                controls["speed"],
                style=controls["style"],
                energy=controls["energy"],
                voice_id=controls.get("voice_id"),
                instruction=controls.get("instruction"),
            )
            if not audio_file_path:
                raise RuntimeError("TTS returned no audio")
            payload = prepare_audio_payload(
                audio_path=audio_file_path,
                display_text=display_text,
                actions=actions,
            )
            # Queue the payload with its sequence number
            await self._payload_queue.put((payload, sequence_number))

        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"Error preparing audio payload: {e}")
            if pending_chunk is not None:
                _, leftover_path = pending_chunk
                pending_chunk = None
                tts_engine.remove_file(leftover_path)
            if not streamed_any:
                payload = prepare_audio_payload(
                    audio_path=None,
                    display_text=display_text,
                    actions=actions,
                )
                payload["tts_error"] = True
                await self._payload_queue.put((payload, sequence_number))
            else:
                payload = prepare_audio_payload(
                    audio_path=None,
                    display_text=DisplayText(text="", name=display_text.name, avatar=display_text.avatar),
                    actions=None,
                )
                payload["tts_error"] = True
                await self._payload_queue.put(
                    (payload, sequence_number, last_sent_idx + 1, True)
                )

        finally:
            if audio_file_path:
                tts_engine.remove_file(audio_file_path)
                logger.debug("Audio cache file cleaned.")

    async def _generate_audio(
        self,
        tts_engine: TTSInterface,
        text: str,
        speed: float = 1.0,
        *,
        style=None,
        energy=None,
        voice_id=None,
        instruction=None,
    ) -> str:
        """Generate audio file from text"""
        logger.debug("Generating audio: length={}", len(text))
        return await tts_engine.async_generate_audio_with_options(
            text=text,
            speed=speed,
            style=style,
            energy=energy,
            voice_id=voice_id,
            instruction=instruction,
            file_name_no_ext=f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{str(uuid.uuid4())[:8]}",
        )

    @property
    def has_payloads(self) -> bool:
        return self._sequence_counter > 0

    async def wait_for_completion(self) -> None:
        """Wait for synthesis AND ordered WebSocket delivery, including silence."""
        if self.task_list:
            await asyncio.gather(*self.task_list)
        if not self._sender_task:
            return
        drained = asyncio.create_task(self._payload_queue.join())
        try:
            done, _ = await asyncio.wait(
                {drained, self._sender_task}, return_when=asyncio.FIRST_COMPLETED
            )
            if self._sender_task in done:
                # Surface send errors instead of waiting forever for queue.join().
                await self._sender_task
                raise RuntimeError("Audio sender stopped before delivery completed")
            await drained
        finally:
            if not drained.done():
                drained.cancel()

    def clear(self) -> None:
        """Clear all pending tasks and reset state"""
        for task in self.task_list:
            task.cancel()
        self.task_list.clear()
        if self._sender_task:
            self._sender_task.cancel()
            self._sender_task = None
        self._sequence_counter = 0
        self._next_sequence_to_send = 0
        # Create a new queue to clear any pending items
        self._payload_queue = asyncio.Queue()
