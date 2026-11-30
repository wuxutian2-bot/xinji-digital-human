"""Check the Option A configuration from the server working directory."""

import argparse
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from dotenv import load_dotenv
from loguru import logger
from pydantic import ValidationError
from yaml import YAMLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from open_llm_vtuber.config_manager import read_yaml, validate_config  # noqa: E402


def check_api_keys(value, path=""):
    if isinstance(value, dict):
        for name, child in value.items():
            field = f"{path}.{name}" if path else str(name)
            if name == "llm_api_key" and isinstance(child, str):
                if not child.strip() or re.search(r"\$\{[^}]*\}", child):
                    yield f"{field} must be set and fully expanded"
            yield from check_api_keys(child, field)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from check_api_keys(child, f"{path}[{index}]")


def is_https_origin(origin: str) -> bool:
    if not origin.startswith("https://") or "*" in origin or re.search(r"\s", origin):
        return False
    try:
        url = urlsplit(origin)
        return bool(
            url.hostname
            and url.username is None
            and not any(char in origin[8:] for char in "/?#\\")
            and (url.port is None or url.port > 0)
        )
    except ValueError:
        return False


def is_local_http(endpoint: str) -> bool:
    try:
        url = urlsplit(endpoint)
        return url.scheme == "http" and url.hostname == "127.0.0.1"
    except ValueError:
        return False


def check_production(config):
    system = config.system_config
    character = config.character_config
    health = character.agent_config.agent_settings.mental_health_agent
    if system.host != "127.0.0.1":
        yield "system_config.host must be 127.0.0.1"
    if not system.allowed_origins or not all(map(is_https_origin, system.allowed_origins)):
        yield "system_config.allowed_origins must list explicit HTTPS origins"
    if (
        character.agent_config.conversation_agent_choice != "mental_health_agent"
        or health is None
        or not health.memory.enabled
        or health.memory.mode != "multi_user"
    ):
        yield "The mental health agent must have enabled multi_user memory"
    if health is not None:
        if not is_local_http(health.dialogue.base_url):
            yield "The primary dialogue service must use HTTP on 127.0.0.1"
        if health.estimator != "onnx":
            yield "The state estimator must use local ONNX"
        model_dir = Path(health.estimator_model_dir)
        weights = model_dir / "model_fp32.onnx"
        if health.estimator_quantized and (model_dir / "model_int8.onnx").is_file():
            weights = model_dir / "model_int8.onnx"
        for path in (weights, model_dir / "model_config.json", model_dir / "vocab.txt"):
            if not path.is_file():
                yield f"RBT6 artifact missing: {path}"

    tts = character.tts_config
    breeze = tts.breeze_tts
    if tts.tts_model != "breeze_tts" or breeze is None:
        yield "The production TTS engine must use Breeze"
    else:
        if breeze.voices_dir is not None:
            yield "breeze_tts.voices_dir must be null"
        if breeze.stream_chunks:
            yield "breeze_tts.stream_chunks must be false for audio fallback"
        if not is_local_http(breeze.base_url):
            yield "The Breeze service must use HTTP on 127.0.0.1"
    if character.tts_preprocessor_config.translator_config.translate_audio:
        yield "Production translation must be disabled"

    asr = character.asr_config
    sense_voice = asr.sherpa_onnx_asr
    if (
        not asr.enabled
        or asr.asr_model != "sherpa_onnx_asr"
        or sense_voice is None
        or sense_voice.model_type != "sense_voice"
    ):
        yield "The production ASR engine must use SenseVoice"
    else:
        for field in ("sense_voice", "tokens"):
            path = Path(getattr(sense_voice, field))
            if not path.is_file():
                yield f"SenseVoice {field} artifact missing: {path}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("conf.prod.yaml"))
    args = parser.parse_args()

    # The shared YAML helpers log raw inputs on failure. Keep those out of
    # console and systemd output, including when interpolated YAML is malformed.
    logger.remove()
    load_dotenv(args.config.resolve().with_name(".env"), interpolate=False)
    try:
        data = read_yaml(str(args.config))
        config = validate_config(data)
    except ValidationError as exc:
        for error in exc.errors(include_url=False, include_context=False, include_input=False):
            field = ".".join(map(str, error["loc"])) or "configuration"
            print(f"ERROR: {field}: {error['type']}", file=sys.stderr)
        return 1
    except (OSError, TypeError, YAMLError):
        print("ERROR: could not read a valid YAML configuration", file=sys.stderr)
        return 1

    errors = [*check_api_keys(data), *check_production(config)]
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    if errors:
        return 1
    print("Production configuration OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
