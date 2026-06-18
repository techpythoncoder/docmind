"""
Langfuse v4 observability.

v4 API (OTel-based) — two patterns:

1. Context manager (for regular async functions):
     with langfuse.start_as_current_observation(name="step", as_type="span") as span:
         span.update(output={...})

2. Manual start/end (for async generators where yield breaks context managers):
     obs = langfuse.start_observation(name="step", as_type="generation")
     try:
         ...work...
         obs.update(output=..., usage_details={...})
     finally:
         obs.end()

Nesting works automatically — inner observations become children of the
outermost active observation via OTel context propagation.
"""
from langfuse import Langfuse

from src.core.config import settings

langfuse = Langfuse(
    public_key=settings.LANGFUSE_PUBLIC_KEY,
    secret_key=settings.LANGFUSE_SECRET_KEY,
    host=settings.LANGFUSE_HOST,
)
