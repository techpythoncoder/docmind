"""
LLM generation with Groq (Llama 3.3-70B) + Langfuse v4 tracing.

Groq provides a free OpenAI-compatible API.
Model: llama-3.3-70b-versatile — free, 14,400 req/day, very fast.

generate_answer  → standard, uses context manager (start_as_current_observation)
stream_answer    → async generator, uses manual start/end (start_observation)
"""
from typing import AsyncIterator

from groq import AsyncGroq
from loguru import logger

from src.core.config import settings
from src.core.observability import langfuse
from src.generation.prompts import build_rag_messages

_client = AsyncGroq(api_key=settings.GROQ_API_KEY)


async def generate_answer(
    question: str,
    chunks: list[dict],
    history: list[dict] | None = None,
) -> str:
    """Standard RAG generation with optional chat history."""
    system_prompt, messages = build_rag_messages(question, chunks, history)

    with langfuse.start_as_current_observation(
        name="groq-generation",
        as_type="generation",
        model=settings.GROQ_MODEL,
        input=messages,
        metadata={"chunks_used": len(chunks), "history_turns": len(history or []) // 2},
    ) as gen:
        response = await _client.chat.completions.create(
            model=settings.GROQ_MODEL,
            max_tokens=settings.MAX_TOKENS,
            messages=[{"role": "system", "content": system_prompt}, *messages],
        )
        answer = response.choices[0].message.content

        gen.update(
            output=answer,
            usage_details={
                "input": response.usage.prompt_tokens,
                "output": response.usage.completion_tokens,
            },
        )

    logger.info(
        f"Generated answer | "
        f"input_tokens={response.usage.prompt_tokens} | "
        f"output_tokens={response.usage.completion_tokens}"
    )
    return answer


async def stream_answer(
    question: str,
    chunks: list[dict],
    history: list[dict] | None = None,
) -> AsyncIterator[str]:
    """Streaming RAG generation with optional chat history."""
    system_prompt, messages = build_rag_messages(question, chunks, history)

    obs = langfuse.start_observation(
        name="groq-stream",
        as_type="generation",
        model=settings.GROQ_MODEL,
        input=messages,
    )

    full_response: list[str] = []
    input_tokens = 0
    output_tokens = 0

    try:
        stream = await _client.chat.completions.create(
            model=settings.GROQ_MODEL,
            max_tokens=settings.MAX_TOKENS,
            messages=[{"role": "system", "content": system_prompt}, *messages],
            stream=True,
        )

        async for chunk in stream:
            delta = chunk.choices[0].delta.content or ""
            if delta:
                full_response.append(delta)
                yield delta
            if chunk.usage:
                input_tokens = chunk.usage.prompt_tokens
                output_tokens = chunk.usage.completion_tokens

        obs.update(
            output="".join(full_response),
            usage_details={"input": input_tokens, "output": output_tokens},
        )
        logger.info(f"Streaming complete | question='{question[:60]}'")
    finally:
        obs.end()
