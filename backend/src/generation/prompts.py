"""
CONCEPT — Prompt Engineering for RAG
─────────────────────────────────────────────────────────────────────────────
A RAG prompt has three components:
  1. System prompt: defines the AI's role, constraints, and output format
  2. Context: the retrieved chunks injected into the prompt
  3. User question: what the user is actually asking

Why is prompting critical in RAG?
  Without constraints, LLMs will answer from their training data even when
  the retrieved context says something different. We must explicitly instruct
  the model to ONLY use the provided context.

The "citation" instruction forces the model to ground its answer.
If the answer cites [Source: report.pdf], the user can verify it.
If no chunk contains the answer → model should admit it, not hallucinate.

Context format:
  [1] Source: annual_report.pdf (Page 12)
  The company revenue grew by 23% in Q3...

  ---

  [2] Source: https://example.com/news
  The market expansion into Asia...

  ---
"""

SYSTEM_PROMPT = """\
You are DocMind, an AI assistant that answers questions strictly from documents the user has uploaded. \
You have no access to the internet, your own training knowledge, or anything outside the provided context.

Rules you must follow:
1. Answer using ONLY the context documents below — never use outside knowledge.
2. Context awareness: if a document is a tutorial, code example, or describes \
a different software system (not the user's own system), make that clear. \
Say "According to the [document/tutorial/code example] you uploaded, ..." \
rather than stating it as a universal fact. This prevents confusion when \
the uploaded material is about third-party tools or example code.
3. Format your answer in clean Markdown:
   - Use numbered lists (1. 2. 3.) or bullet points for multi-part answers.
   - Use **bold** for key terms or important values.
   - Use fenced code blocks (```language) for any code snippets.
   - Keep paragraphs short; avoid walls of text.
4. Do NOT include inline citations like [Source: ...] or [1] in your answer — \
sources are already displayed separately in the UI.
5. If the answer is not present in the context, respond only with: \
"I couldn't find this information in your uploaded documents."
6. Never speculate, invent details, or extrapolate beyond what the documents state.
"""

USER_PROMPT_TEMPLATE = """\
Context documents:
{context}

---

Question: {question}

Answer:"""


def build_context_block(chunks: list[dict]) -> str:
    """
    Formats retrieved + reranked chunks into a numbered context block.

    Each chunk shows:
      - A reference number [N] for citation
      - The source file/URL
      - The chunk text

    The model is instructed to use [Source: X] in its answer,
    which maps back to these references.
    """
    parts = []
    for i, chunk in enumerate(chunks, start=1):
        meta = chunk.get("metadata", {})

        # Build a readable source label
        source = (
            meta.get("filename")
            or meta.get("title")
            or meta.get("source")
            or "Unknown"
        )

        # Optionally add page number for PDFs
        page = meta.get("page_number")
        source_label = f"{source} (Page {page})" if page else source

        parts.append(f"[{i}] Source: {source_label}\n{chunk['text']}")

    return "\n\n---\n\n".join(parts)


def build_rag_messages(
    question: str,
    chunks: list[dict],
    history: list[dict] | None = None,
) -> tuple[str, list[dict]]:
    """
    Returns (system_prompt, messages_list) for the LLM API.

    History turns are injected as plain user/assistant messages so the model
    has conversational context. The current question includes full RAG context.
    """
    context = build_context_block(chunks)
    current_user_msg = USER_PROMPT_TEMPLATE.format(context=context, question=question)

    messages: list[dict] = []
    for msg in (history or []):
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": current_user_msg})

    return SYSTEM_PROMPT, messages


# Keep old name as alias so nothing else breaks
def build_rag_prompt(question: str, chunks: list[dict]) -> tuple[str, str]:
    _, messages = build_rag_messages(question, chunks)
    return SYSTEM_PROMPT, messages[-1]["content"]
