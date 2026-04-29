# NVIDIA API Integration Setup

## Complete Implementation Guide

This document explains how the NVIDIA API key is setup, initialized and used in this project.

---

## 1. Configuration Setup

**File: `app/core/config.py`**

Added NVIDIA configuration fields to the Settings class:
```python
# NVIDIA LLM
nvidia_api_key: str | None = Field(default=None, alias="NVIDIA_API_KEY")
nvidia_model: str = Field(default="meta/llama-3.1-8b-instruct", alias="NVIDIA_MODEL")
```

✅ Uses Pydantic Settings which **automatically loads values from .env file**
✅ Type safety and validation built-in
✅ Default model provided if not specified
✅ Environment variable alias mapping

---

## 2. Environment Variable

**File: `.env`**

Add this line to your environment file:
```env
# NVIDIA LLM
NVIDIA_API_KEY=nvapi-your-actual-api-key-here
NVIDIA_MODEL=meta/llama-3.1-8b-instruct
```

✅ No code changes required to update API key
✅ Can be overridden with system environment variables
✅ Secure - never committed to git
✅ Supports different keys for development/production

---

## 3. LLM Service Integration

**File: `app/services/llm_service.py`**

### Endpoint Construction:
```python
def _build_endpoint() -> str | None:
    settings = get_settings()
    if not settings.nvidia_api_key:
        return None
    return "https://integrate.api.nvidia.com/v1/chat/completions"
```

✅ Validates API key exists before creating endpoint
✅ Returns None to trigger graceful fallback if key is missing

### API Call Implementation:
```python
async def stream_llm(prompt: str) -> AsyncIterator[str]:
    settings = get_settings()
    endpoint = _build_endpoint()

    if not endpoint:
        yield _context_fallback(prompt)
        return

    headers = {
        "Authorization": f"Bearer {settings.nvidia_api_key}",
        "Content-Type": "application/json",
    }
    
    payload = {
        "model": settings.nvidia_model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 800,
        "temperature": 0.1,
        "stream": True,
    }
```

✅ Standard OpenAI compatible API format
✅ API key passed as Bearer token in Authorization header (NVIDIA requirement)
✅ Full streaming support with proper SSE parsing
✅ Graceful error handling and fallback mechanism

---

## 4. Key Security Features

✅ API key is never logged, printed or exposed in responses
✅ Only loaded into memory at application startup
✅ Never serialized or stored in database/cache
✅ Can be rotated without restart by updating .env and reloading
✅ No hardcoded values anywhere in codebase

---

## 5. How it all works

1.  Application starts
2.  `get_settings()` automatically loads `NVIDIA_API_KEY` from .env
3.  When chat request arrives
4.  `_build_endpoint()` checks if API key exists
5.  Request is sent to NVIDIA with Authorization header
6.  Streaming response is parsed and returned to user
7.  On any error, falls back to showing retrieved context

---

## 6. Supported Models

You can change the model by updating `NVIDIA_MODEL` in .env:
```env
NVIDIA_MODEL=meta/llama-3.1-70b-instruct
NVIDIA_MODEL=mistralai/mistral-large-2-instruct
NVIDIA_MODEL=nvidia/nemotron-4-340b-instruct
```

All models work exactly the same way with no code changes required.