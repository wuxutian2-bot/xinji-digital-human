"""Offline speech with a bounded, isolated process per utterance."""

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from .tts_interface import TTSInterface


# Initialize and run COM on the same thread. A stuck driver can be killed
# without occupying the shared executor used by psychological memory.
WORKER = """
import json, sys
import pyttsx3
request = json.loads(sys.stdin.buffer.read().decode('utf-8'))
engine = pyttsx3.init()
if request['voice_name']:
    for voice in engine.getProperty('voices'):
        if request['voice_name'].casefold() in (voice.name + ' ' + voice.id).casefold():
            engine.setProperty('voice', voice.id)
            break
    else:
        raise RuntimeError('Requested offline voice is not installed')
engine.save_to_file(request['text'], request['path'])
engine.runAndWait()
engine.stop()
"""


class TTSEngine(TTSInterface):
    def __init__(self, *, voice_name=None, timeout=20.0):
        if not 0 < timeout < float("inf"):
            raise ValueError("Offline speech timeout must be finite and positive")
        self.voice_name = voice_name
        self.timeout = timeout
        self._gate = asyncio.Semaphore(1)

    def _request(self, text, file_name_no_ext):
        path = Path(
            self.generate_cache_file_name(file_name_no_ext or uuid4().hex, "wav")
        ).resolve()
        request = json.dumps(
            {"text": text, "path": str(path), "voice_name": self.voice_name},
            ensure_ascii=False,
        ).encode("utf-8")
        return path, request

    @staticmethod
    def _validate(path):
        if not path.is_file() or path.stat().st_size <= 44:
            raise RuntimeError("Offline speech returned no audio")
        return str(path)

    async def async_generate_audio(self, text, file_name_no_ext=None):
        path, request = self._request(text, file_name_no_ext)
        process = None
        try:
            async with self._gate:
                try:
                    process = await asyncio.create_subprocess_exec(
                        sys.executable,
                        "-c",
                        WORKER,
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.DEVNULL,
                        stderr=asyncio.subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW
                        if os.name == "nt"
                        else 0,
                    )
                    await asyncio.wait_for(
                        process.communicate(request), timeout=self.timeout
                    )
                    if process.returncode:
                        raise RuntimeError("Offline speech worker failed")
                    return self._validate(path)
                finally:
                    # Reap the child before releasing the next utterance,
                    # including when the user interrupts generation.
                    if process is not None and process.returncode is None:
                        try:
                            process.kill()
                        except ProcessLookupError:
                            pass
                        await process.wait()
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    def generate_audio(self, text, file_name_no_ext=None):
        path, request = self._request(text, file_name_no_ext)
        try:
            subprocess.run(
                [sys.executable, "-c", WORKER],
                input=request,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=self.timeout,
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            return self._validate(path)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
