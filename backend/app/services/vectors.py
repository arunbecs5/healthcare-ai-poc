from __future__ import annotations

from typing import Any


class VectorStore:
    def __init__(self, url: str) -> None:
        self.url = url
        self._client: Any = None

    def client(self):
        if self._client is None:
            from qdrant_client import AsyncQdrantClient

            self._client = AsyncQdrantClient(url=self.url)
        return self._client

    async def ensure_collection(self, name: str, size: int) -> None:
        from qdrant_client.http import models as qmodels

        client = self.client()
        if await client.collection_exists(name):
            info = await client.get_collection(name)
            current = _vector_size(info)
            if current != size:
                raise RuntimeError(
                    f"Collection {name} stores {current}-dimensional vectors, and the embedding model returned {size}. "
                    "Use a model with the same dimension or re-index into a new collection."
                )
            return
        await client.create_collection(
            collection_name=name,
            vectors_config=qmodels.VectorParams(size=size, distance=qmodels.Distance.COSINE),
        )

    async def upsert(self, name: str, points: list[dict]) -> None:
        from qdrant_client.http import models as qmodels

        await self.client().upsert(
            collection_name=name,
            points=[
                qmodels.PointStruct(id=point["id"], vector=point["vector"], payload=point["payload"])
                for point in points
            ],
        )

    async def delete_document(self, name: str, document_id: str) -> None:
        from qdrant_client.http import models as qmodels

        if not await self.client().collection_exists(name):
            return
        await self.client().delete(
            collection_name=name,
            points_selector=qmodels.FilterSelector(
                filter=qmodels.Filter(
                    must=[qmodels.FieldCondition(key="document_id", match=qmodels.MatchValue(value=document_id))]
                )
            ),
        )

    async def search(self, name: str, vector: list[float], limit: int, document_ids: list[str] | None = None):
        from qdrant_client.http import models as qmodels

        query_filter = None
        if document_ids:
            query_filter = qmodels.Filter(
                must=[qmodels.FieldCondition(key="document_id", match=qmodels.MatchAny(any=document_ids))]
            )
        result = await self.client().query_points(
            collection_name=name,
            query=vector,
            limit=limit,
            with_payload=True,
            query_filter=query_filter,
        )
        return result.points

    async def collection_summary(self, name: str | None) -> dict:
        if not name:
            return {"name": None, "available": False, "points": None, "error": "No vector collection has been created."}
        try:
            client = self.client()
            if not await client.collection_exists(name):
                return {"name": name, "available": False, "points": None, "error": "The collection does not exist in Qdrant."}
            counted = await client.count(collection_name=name, exact=True)
            return {"name": name, "available": True, "points": counted.count, "error": None}
        except Exception as exc:
            return {"name": name, "available": False, "points": None, "error": str(exc)[:300]}


def _vector_size(info: Any) -> int:
    vectors = info.config.params.vectors
    if hasattr(vectors, "size"):
        return int(vectors.size)
    if isinstance(vectors, dict) and vectors:
        first = next(iter(vectors.values()))
        return int(first.size)
    raise RuntimeError("Qdrant did not report a vector size for the collection.")
