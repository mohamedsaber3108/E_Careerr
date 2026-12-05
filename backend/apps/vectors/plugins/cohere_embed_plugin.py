"""
Embedding plugin used by the vector service.

Since spec 01b the plugin holds no client and no key: every embedding call goes through the AI gateway
(apps/intelligence/gateway/embeddings.py), which picks the provider the admin chose (Bedrock Cohere by default),
checks the vector size, counts usage and applies budgets. The class name is kept so existing imports work.
"""
import structlog
from django.conf import settings

from .embedding_plugin import EmbeddingPlugin, EmbeddingRequest, EmbeddingResponse

logger = structlog.get_logger(__name__)


class CohereEmbedPlugin(EmbeddingPlugin):
    """Embeddings through the gateway (default route: Cohere Embed v3 on Bedrock)."""

    MODEL_DIMENSIONS = {
        "cohere.embed-english-v3": 1024,
        "cohere.embed-multilingual-v3": 1024,
    }

    MODEL_ALIASES = {
        "cohere-embed-v3": "cohere.embed-english-v3",
        "cohere-embed-multilingual": "cohere.embed-multilingual-v3",
    }

    def __init__(self):
        self.region = getattr(settings, "AWS_DEFAULT_REGION", "us-east-1")

    def generate(self, request: EmbeddingRequest) -> EmbeddingResponse:
        from apps.intelligence import gateway

        result = gateway.embed(request.texts, model=request.model, input_type=request.input_type,
                               feature="embeddings")
        logger.info("embed_success", model=result.model, provider=result.provider,
                    texts_count=len(request.texts), dimensions=result.dimensions)
        return EmbeddingResponse(
            embeddings=result.embeddings, model=result.model, dimensions=result.dimensions,
            tokens_used=result.tokens_used, cost_usd=result.cost_usd,
        )

    def get_dimensions(self, model: str) -> int:
        """Size of the stored vectors. The gateway refuses any other size."""
        from apps.intelligence.gateway.embeddings import expected_dimensions

        return expected_dimensions()

    def health_check(self) -> dict:
        try:
            response = self.generate(EmbeddingRequest(texts=["test"], model="cohere-embed-v3", input_type="search_query"))
            return {"healthy": True, "provider": "gateway", "dimensions": response.dimensions, "region": self.region}
        except Exception as e:
            return {"healthy": False, "provider": "gateway", "error": type(e).__name__, "region": self.region}
