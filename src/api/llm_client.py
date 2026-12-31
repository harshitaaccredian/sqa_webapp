"""
Shared OpenRouter / OpenAI client singleton.

Avoids per-call client instantiation which causes:
- TCP connection churn and redundant TLS handshakes on every request (~200-500ms overhead).
- Socket leaks and OS file descriptor exhaustion under high concurrency.
- Inability to reuse HTTP keep-alive connections.

The OpenAI client is completely thread-safe. A single pooled instance is shared
across all background workers and requests.
"""

import os
import threading
from typing import Optional
import httpx
from openai import OpenAI

_client: Optional[OpenAI] = None
_client_lock = threading.Lock()


def get_openrouter_client() -> OpenAI:
    """Return the shared, thread-safe OpenRouter OpenAI client."""
    global _client
    if _client is not None:
        return _client

    with _client_lock:
        if _client is not None:
            return _client

        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise RuntimeError("OPENROUTER_API_KEY is not set. Add it to your .env file.")

        # Configure an httpx client with connection pooling and keep-alive
        # capable of handling 20+ concurrent calls without socket starvation.
        http_client = httpx.Client(
            limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
            timeout=httpx.Timeout(180.0, connect=20.0),
        )

        _client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            http_client=http_client,
            default_headers={
                "HTTP-Referer": "https://accredian.com",
                "X-Title": "Accredian Call Quality Agent",
            },
        )
        return _client
