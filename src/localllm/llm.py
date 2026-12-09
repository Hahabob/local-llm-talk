"""Thin wrapper around the local Ollama server: ask for JSON that matches a schema."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from typing import TypeVar

import ollama
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

load_dotenv()

T = TypeVar("T", bound=BaseModel)


class FriendlyError(Exception):
    """An error whose message is written for a non-developer and is shown as-is."""


class OllamaUnavailable(FriendlyError):
    def __init__(self) -> None:
        super().__init__("Ollama isn't running — open the Ollama app and try again.")


def _chat(**kwargs):
    try:
        try:
            return ollama.chat(**kwargs, think=False)
        except ollama.ResponseError as err:
            if "think" not in str(err).lower():
                raise
            return ollama.chat(**kwargs)  # model can't turn thinking off; let it think
    except ConnectionError:
        raise OllamaUnavailable() from None


def ask_json(prompt: str, schema: type[T], *, system: str | None = None, model: str | None = None) -> T:
    """Ask the local model for an answer shaped like `schema`. Retries once on a malformed answer."""
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    kwargs = dict(
        model=model or os.environ["OLLAMA_MODEL"],
        messages=messages,
        format=schema.model_json_schema(),
        options={"num_ctx": int(os.getenv("OLLAMA_NUM_CTX") or 8192), "temperature": 0},
    )
    last_error: Exception | None = None
    for _ in range(2):
        response = _chat(**kwargs)
        try:
            return schema.model_validate_json(response.message.content)
        except ValidationError as err:
            last_error = err
    raise ValueError(f"The model's answer didn't match the expected format: {last_error}")


def friendly_main(fn: Callable[[], None]) -> None:
    """Run a command-line entry point; show known errors as one plain line instead of a traceback."""
    try:
        fn()
    except (FriendlyError, ValueError) as err:
        print(err, file=sys.stderr)
        sys.exit(1)
