from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VendorSpec:
    key: str
    display_name: str
    default_base_url: str
    capabilities: tuple[str, ...]
    openai_compatible: bool
    supports_model_list: bool
    supports_llm_stream: bool
    supports_tts_stream: bool
    supports_stt_stream: bool
    default_models: dict[str, str]
    voices: tuple[str, ...]
    tts_max_chars: int | None
    tts_response_format: str | None
    notes: str
    deprecated: bool = False


VENDORS: dict[str, VendorSpec] = {
    "groq": VendorSpec(
        key="groq",
        display_name="Groq",
        default_base_url="https://api.groq.com/openai/v1",
        capabilities=("llm", "summary", "stt", "tts"),
        openai_compatible=True,
        supports_model_list=True,
        supports_llm_stream=True,
        supports_tts_stream=False,
        supports_stt_stream=False,
        default_models={
            "llm": "llama-3.3-70b-versatile",
            "stt": "whisper-large-v3-turbo",
            "tts": "canopylabs/orpheus-v1-english",
        },
        voices=("autumn", "diana", "hannah", "austin", "daniel", "troy"),
        tts_max_chars=200,
        tts_response_format="wav",
        notes=(
            "OpenAI-compatible chat, Whisper transcription, and Orpheus speech. "
            "Whisper can auto-detect English and Tamil when the language field is omitted. "
            "Orpheus v1 English speaks English only. Tamil speech needs a separately configured hosted Tamil voice. "
            "Orpheus accepts at most 200 characters per request and returns a complete WAV file. "
            "The gateway splits longer answers and concatenates the WAV parts. "
            "Groq is not seeded as an embedding provider because embeddings are not part of the confirmed production capability set. "
            "Speech is not a live stream."
        ),
    ),
    "together": VendorSpec(
        key="together",
        display_name="Together AI",
        default_base_url="https://api.together.ai/v1",
        capabilities=("llm", "embedding"),
        openai_compatible=True,
        supports_model_list=True,
        supports_llm_stream=True,
        supports_tts_stream=False,
        supports_stt_stream=False,
        default_models={
            "llm": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
            "embedding": "BAAI/bge-base-en-v1.5",
        },
        voices=(),
        tts_max_chars=None,
        tts_response_format=None,
        notes=(
            "OpenAI-compatible chat and embeddings. Model ids change; use List models after saving a key. "
            "Speech endpoints are not assumed for this vendor."
        ),
    ),
    "huggingface": VendorSpec(
        key="huggingface",
        display_name="Hugging Face Inference Providers",
        default_base_url="https://router.huggingface.co/v1",
        capabilities=("llm", "summary", "embedding", "stt", "tts"),
        openai_compatible=True,
        supports_model_list=True,
        supports_llm_stream=True,
        supports_tts_stream=False,
        supports_stt_stream=False,
        default_models={
            "llm": "meta-llama/Llama-3.3-70B-Instruct",
            "embedding": "Qwen/Qwen3-Embedding-8B",
            "stt": "openai/whisper-large-v3",
            "tts": "hexgrad/Kokoro-82M",
        },
        voices=("af_heart",),
        tts_max_chars=None,
        tts_response_format="mp3",
        notes=(
            "Uses the Hugging Face router with an HF token. Chat, embeddings, transcription, and speech "
            "are OpenAI-compatible on this router, but a model must actually be served for the capability you select. "
            "Pin a provider with a model suffix such as :together or :fastest when you need a specific route. "
            "Kokoro voice af_heart is the documented default; enter another voice if your model card lists one. "
            "Audio endpoints return a complete file."
        ),
    ),
    "openrouter": VendorSpec(
        key="openrouter",
        display_name="OpenRouter",
        default_base_url="https://openrouter.ai/api/v1",
        capabilities=("llm", "summary", "embedding", "stt", "tts"),
        openai_compatible=True,
        supports_model_list=True,
        supports_llm_stream=True,
        supports_tts_stream=False,
        supports_stt_stream=False,
        default_models={
            "llm": "meta-llama/llama-3.3-70b-instruct",
            "embedding": "openai/text-embedding-3-small",
            "stt": "openai/whisper-large-v3",
            "tts": "hexgrad/kokoro-82m",
        },
        voices=(),
        tts_max_chars=None,
        tts_response_format="mp3",
        notes=(
            "One OpenAI-compatible base URL. Whether embeddings, transcription, or speech succeed depends on the model. "
            "Requests send HTTP-Referer and X-Title. Do not assume every model supports every modality. "
            "Audio calls, when the selected model supports them, use complete files."
        ),
    ),
    "fireworks": VendorSpec(
        key="fireworks",
        display_name="Fireworks AI",
        default_base_url="https://api.fireworks.ai/inference/v1",
        capabilities=("llm", "embedding"),
        openai_compatible=True,
        supports_model_list=True,
        supports_llm_stream=True,
        supports_tts_stream=False,
        supports_stt_stream=False,
        default_models={
            "llm": "accounts/fireworks/models/llama-v3p3-70b-instruct",
            "embedding": "nomic-ai/nomic-embed-text-v1.5",
        },
        voices=(),
        tts_max_chars=None,
        tts_response_format=None,
        notes=(
            "OpenAI-compatible chat and embeddings. Fireworks model ids are often account-scoped. "
            "Speech is not assumed for this vendor."
        ),
    ),
    "cloudflare": VendorSpec(
        key="cloudflare",
        display_name="Cloudflare Workers AI",
        default_base_url="https://api.cloudflare.com/client/v4",
        capabilities=("tts",),
        openai_compatible=False,
        supports_model_list=False,
        supports_llm_stream=False,
        supports_tts_stream=False,
        supports_stt_stream=False,
        default_models={"tts": "@cf/myshell-ai/melotts"},
        voices=(),
        tts_max_chars=None,
        tts_response_format="mp3",
        deprecated=True,
        notes=(
            "Text-to-speech uses POST /accounts/{account_id}/ai/run/{model}. "
            "This is not the OpenAI speech schema. Put the Cloudflare account id in extra settings. "
            "The seeded model @cf/myshell-ai/melotts was marked deprecated by Cloudflare on 2026-11-20. "
            "The adapter still calls it when you enable the provider, and it will surface the provider error if the model is unavailable. "
            "The response is a complete base64 MP3, not a live audio stream. Named voices are not part of this model."
        ),
    ),
    "openai_compatible": VendorSpec(
        key="openai_compatible",
        display_name="Other OpenAI-compatible host",
        default_base_url="",
        capabilities=("llm", "summary", "stt", "tts", "embedding"),
        openai_compatible=True,
        supports_model_list=True,
        supports_llm_stream=True,
        supports_tts_stream=False,
        supports_stt_stream=False,
        default_models={"llm": "", "stt": "", "tts": "", "embedding": ""},
        voices=(),
        tts_max_chars=None,
        tts_response_format=None,
        notes=(
            "For a hosted API that implements the OpenAI chat, embeddings, audio/transcriptions, or audio/speech schema. "
            "Choosing this vendor does not make a non-compatible API work. Set the base URL and model yourself. "
            "Set max input characters in extra settings when the speech model has a short limit."
        ),
    ),
}


def get_vendor(key: str) -> VendorSpec:
    try:
        return VENDORS[key]
    except KeyError as exc:
        raise ValueError(f"Unknown provider vendor '{key}'") from exc


def vendor_public() -> list[dict]:
    rows = []
    for spec in VENDORS.values():
        rows.append(
            {
                "key": spec.key,
                "display_name": spec.display_name,
                "default_base_url": spec.default_base_url,
                "capabilities": list(spec.capabilities),
                "openai_compatible": spec.openai_compatible,
                "supports_model_list": spec.supports_model_list,
                "supports_llm_stream": spec.supports_llm_stream,
                "supports_tts_stream": spec.supports_tts_stream,
                "supports_stt_stream": spec.supports_stt_stream,
                "default_models": spec.default_models,
                "voices": list(spec.voices),
                "tts_max_chars": spec.tts_max_chars,
                "deprecated": spec.deprecated,
                "notes": spec.notes,
            }
        )
    return rows
