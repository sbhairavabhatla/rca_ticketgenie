import os
import re
import chromadb
from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction
from dotenv import load_dotenv
from rank_bm25 import BM25Okapi

load_dotenv()

CHROMA_PERSIST_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "chroma_db")
COLLECTION_NAME = "rca_tickets"
RESOLVED_STATUSES = ["Closed", "Solved"]

METADATA_FIELDS = [
    "Ticket #", "Area", "Status", "Root_Cause", "Resolution",
    "Pending_Reason", "Date_month_year", "Customer Complaint"
]

_client = None
_collection = None

# BM25 in-memory index (built from the original dataset at startup)
_bm25_index = None
_bm25_corpus = []  # list of {"id", "area", "metadata"}


def _tokenize(text: str) -> list:
    """Simple lowercase word tokenizer for BM25."""
    return re.findall(r'\w+', text.lower())


def _get_embedding_function():
    return OpenAIEmbeddingFunction(
        api_key=os.getenv("OPENAI_API_KEY"),
        model_name="text-embedding-3-small"
    )


def _init_bm25():
    """Build in-memory BM25 index from resolved tickets already in ChromaDB.
    ChromaDB is the single source of truth — it contains both CSV-ingested
    and Jira-synced tickets, so the BM25 index stays in sync with it.
    """
    global _bm25_index, _bm25_corpus
    try:
        if _collection is None:
            print("[BM25] Collection not ready yet, skipping index build.")
            return

        # Pull all resolved tickets from ChromaDB
        result = _collection.get(
            where={"Status": {"$in": RESOLVED_STATUSES}},
            include=["documents", "metadatas"],
        )

        ids = result.get("ids") or []
        documents = result.get("documents") or []
        metadatas = result.get("metadatas") or []

        if not ids:
            print("[BM25] No resolved tickets in ChromaDB yet — index will be built after sync.")
            _bm25_index = None
            _bm25_corpus = []
            return

        _bm25_corpus = []
        tokenized_docs = []
        for doc_id, complaint, meta in zip(ids, documents, metadatas):
            tokens = _tokenize(complaint or "")
            _bm25_corpus.append({
                "id": doc_id,
                "area": str(meta.get("Area", "") or "").upper(),
                "metadata": meta,
            })
            tokenized_docs.append(tokens)

        _bm25_index = BM25Okapi(tokenized_docs)
        print(f"[BM25] Index built from ChromaDB with {len(_bm25_corpus)} resolved tickets.")
    except Exception as e:
        print(f"[WARN] BM25 init failed: {e}. Keyword search disabled.")
        _bm25_index = None
        _bm25_corpus = []


def rebuild_bm25():
    """Public: rebuild the BM25 index from current ChromaDB content.
    Call this after any bulk sync (Jira full/incremental sync) to keep
    keyword search aligned with the latest ChromaDB state.
    """
    _init_bm25()


def init_collection():
    """Initialize ChromaDB client, collection, and BM25 index."""
    global _client, _collection
    _client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
    _collection = _client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=_get_embedding_function(),
        metadata={"hnsw:space": "cosine"}
    )
    _init_bm25()
    return _collection


def get_collection():
    """Get the current collection, initializing if needed."""
    global _collection
    if _collection is None:
        init_collection()
    return _collection


def search(query_text: str, area: str = "ALL") -> list:
    """Hybrid search: semantic (ChromaDB cosine) + keyword (BM25), merged via weighted RRF.
    Returns top 6 results as list of {similarity, rrf_score, metadata}.
    """
    semantic_results = _semantic_search(query_text, area, n=20)
    bm25_results = _bm25_search(query_text, area, n=20)

    print(f"[HYBRID] Semantic hits: {len(semantic_results)}, BM25 hits: {len(bm25_results)}")

    merged = _reciprocal_rank_fusion(semantic_results, bm25_results)
    return merged[:6]


def _semantic_search(query_text: str, area: str, n: int = 20) -> list:
    """ChromaDB cosine similarity search. Returns list of {id, similarity, metadata}."""
    collection = get_collection()

    status_filter = {"Status": {"$in": RESOLVED_STATUSES}}
    where = (
        {"$and": [status_filter, {"Area": area.upper()}]}
        if area and area.upper() != "ALL"
        else status_filter
    )

    results = collection.query(
        query_texts=[query_text],
        n_results=n,
        where=where,
    )

    if not results["ids"] or not results["ids"][0]:
        return []

    out = []
    for i, doc_id in enumerate(results["ids"][0]):
        distance = results["distances"][0][i]
        out.append({
            "id": doc_id,
            "similarity": round(1 - distance, 4),
            "metadata": results["metadatas"][0][i],
        })
    return out


def _bm25_search(query_text: str, area: str, n: int = 20) -> list:
    """BM25 keyword search over in-memory corpus. Returns list of {id, bm25_score, metadata}."""
    if _bm25_index is None or not _bm25_corpus:
        return []

    tokens = _tokenize(query_text)
    scores = _bm25_index.get_scores(tokens)

    area_filter = area.upper() if area and area.upper() != "ALL" else None
    scored = []
    for i, score in enumerate(scores):
        entry = _bm25_corpus[i]
        if area_filter and entry["area"] != area_filter:
            continue
        if score > 0:
            scored.append({
                "id": entry["id"],
                "bm25_score": float(score),
                "metadata": entry["metadata"],
            })

    scored.sort(key=lambda x: x["bm25_score"], reverse=True)
    return scored[:n]


def _reciprocal_rank_fusion(
    semantic: list,
    keyword: list,
    k: int = 60,
    semantic_weight: float = 0.6,
    keyword_weight: float = 0.4,
) -> list:
    """Merge semantic and BM25 results using weighted Reciprocal Rank Fusion (RRF).
    score(d) = semantic_weight * 1/(k+rank_s) + keyword_weight * 1/(k+rank_k)
    """
    rrf_scores: dict = {}
    id_to_meta: dict = {}
    id_to_similarity: dict = {}

    for rank, item in enumerate(semantic, start=1):
        doc_id = item["id"]
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + semantic_weight / (k + rank)
        id_to_meta[doc_id] = item["metadata"]
        id_to_similarity[doc_id] = item["similarity"]

    for rank, item in enumerate(keyword, start=1):
        doc_id = item["id"]
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + keyword_weight / (k + rank)
        if doc_id not in id_to_meta:
            id_to_meta[doc_id] = item["metadata"]
            id_to_similarity[doc_id] = 0.0  # BM25-only hit, no semantic score

    merged = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)
    return [
        {
            "similarity": id_to_similarity[doc_id],
            "rrf_score": round(rrf_score, 6),
            "metadata": id_to_meta[doc_id],
        }
        for doc_id, rrf_score in merged
    ]


def add_single(ticket_data: dict):
    """Add a single new ticket to ChromaDB."""
    collection = get_collection()

    meta = {}
    for field in METADATA_FIELDS:
        val = ticket_data.get(field, "")
        meta[field] = str(val) if val else ""

    collection.add(
        documents=[str(ticket_data.get("Customer Complaint", ""))],
        metadatas=[meta],
        ids=[str(ticket_data.get("Ticket #", ""))],
    )


def clear_collection():
    """Delete all records and recreate the collection."""
    global _client, _collection
    if _client is None:
        init_collection()
    _client.delete_collection(name=COLLECTION_NAME)
    _collection = _client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=_get_embedding_function(),
        metadata={"hnsw:space": "cosine"}
    )
    print(f"Collection '{COLLECTION_NAME}' cleared.")
    return _collection


def upsert_batch(ids: list, documents: list, metadatas: list):
    """Upsert a batch of records into ChromaDB."""
    collection = get_collection()
    collection.upsert(documents=documents, metadatas=metadatas, ids=ids)


def delete_by_id(doc_id: str):
    """Delete a single record from ChromaDB by its ID."""
    collection = get_collection()
    collection.delete(ids=[doc_id])


def get_all_metadata() -> dict:
    """Get all document IDs with their metadata. Returns {id: metadata_dict}."""
    collection = get_collection()
    count = collection.count()
    if count == 0:
        return {}
    result = collection.get(include=["metadatas"])
    return dict(zip(result["ids"], result["metadatas"]))


