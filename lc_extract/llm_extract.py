"""Turn OCR / PDF text (or the page itself) into a validated schema with Claude."""
import base64
import os
from pathlib import Path
from typing import Optional

from .schemas import SCHEMAS

DEFAULT_MODEL = "claude-opus-5-5"

# USD per million tokens (input, output), list prices; check current pricing before relying on these
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}

SYSTEM = (
    "You extract fields from trade-finance documents (letters of credit under UCP 600, "
    "commercial invoices, bills of lading) for a bank's document checking team. "
    "Copy values exactly as printed; do not correct spelling or reformat names. "
    "Convert dates to YYYY-MM-DD and amounts to plain numbers. "
    "If a field is absent, illegible or ambiguous, leave it null and add its name to "
    "unreadable_fields. Never guess or infer a value that is not on the page."
)

_client = None
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
NO_KEY_MSG = ("No Claude API key found. Open the .env file in the project folder, paste your key "
              "after ANTHROPIC_API_KEY= and save, then extract again (no restart needed).")


def load_env_file() -> None:
    """Copy KEY=value lines from the project's .env into the environment (not overriding)."""
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if sep and key and not key.startswith("#") and value and not os.environ.get(key):
            os.environ[key] = value


def has_credentials() -> bool:
    load_env_file()
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def client():
    global _client
    if _client is None:
        if not has_credentials():
            raise RuntimeError(NO_KEY_MSG)
        import anthropic  # imported here so MT700-only runs need no SDK

        _client = anthropic.Anthropic()
    return _client


def _file_block(path: Path) -> dict:
    data = base64.standard_b64encode(path.read_bytes()).decode("utf-8")
    ext = path.suffix.lower()
    if ext == ".pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}}
    media = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(ext)
    if media is None:
        raise ValueError(f"Vision mode needs PDF, PNG, JPEG or WebP, not {ext}")
    return {"type": "image", "source": {"type": "base64", "media_type": media, "data": data}}


def extract(doc_type: str, text: Optional[str] = None, file: Optional[Path] = None,
            model: str = DEFAULT_MODEL, effort: str = "low") -> tuple[dict, dict]:
    """Return (fields, usage). Give `text` (OCR output) or `file` (vision mode)."""
    schema = SCHEMAS[doc_type]
    content = []
    if file is not None:
        content.append(_file_block(file))
        content.append({"type": "text", "text": f"Extract the {doc_type} fields from this document."})
    else:
        content.append({"type": "text", "text": f"OCR text of a {doc_type} document:\n\n<document>\n{text}\n</document>"})

    kwargs = dict(
        model=model,
        max_tokens=16000,
        system=SYSTEM,
        messages=[{"role": "user", "content": content}],
        output_format=schema,
        output_config={"effort": effort},
    )
    if not model.startswith("claude-haiku"):
        # On a safety decline, the API re-runs the request on a fallback model in the same call
        kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")

    response = client().beta.messages.parse(**kwargs)
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Model declined: {response.stop_details}")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Output was cut off at max_tokens")

    u = response.usage
    price_in, price_out = PRICES.get(model, (0.0, 0.0))
    usage = {
        "model": response.model,
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cost_usd": round((u.input_tokens * price_in + u.output_tokens * price_out) / 1_000_000, 6),
    }
    return response.parsed_output.model_dump(), usage
