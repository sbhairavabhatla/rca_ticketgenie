import os
import chromadb
from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction
from dotenv import load_dotenv
from data_manager import load_original_dataset

load_dotenv()

CHROMA_PERSIST_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "chroma_db")
COLLECTION_NAME = "rca_tickets"

METADATA_FIELDS = [
    "Ticket #", "Area", "Status", "Root_Cause", "Resolution",
    "Pending_Reason", "Date_month_year", "Customer Complaint"
]

_client = None
_collection = None


def _get_embedding_function():
    return OpenAIEmbeddingFunction(
        api_key=os.getenv("OPENAI_API_KEY"),
        model_name="text-embedding-3-small"
    )


def init_collection():
    """Initialize ChromaDB client and get or create the collection."""
    global _client, _collection
    _client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
    _collection = _client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=_get_embedding_function(),
        metadata={"hnsw:space": "cosine"}
    )
    return _collection


def get_collection():
    """Get the current collection, initializing if needed."""
    global _collection
    if _collection is None:
        init_collection()
    return _collection


def ingest_csv():
    """Ingest the original dataset into ChromaDB. Skips if already populated."""
    collection = get_collection()

    if collection.count() > 0:
        print(f"ChromaDB already has {collection.count()} records. Skipping ingestion.")
        return

    df = load_original_dataset()
    print(f"Ingesting {len(df)} records into ChromaDB...")

    batch_size = 100
    for start in range(0, len(df), batch_size):
        end = min(start + batch_size, len(df))
        batch = df.iloc[start:end]

        documents = batch["Customer Complaint"].astype(str).tolist()
        ids = batch["Ticket #"].astype(str).tolist()

        metadatas = []
        for _, row in batch.iterrows():
            meta = {}
            for field in METADATA_FIELDS:
                val = row.get(field, "")
                meta[field] = str(val) if pd.notna(val) else ""
            metadatas.append(meta)

        collection.add(documents=documents, metadatas=metadatas, ids=ids)
        print(f"  Ingested {end}/{len(df)} records...")

    print(f"Ingestion complete. Total records: {collection.count()}")


def search(query_text: str, area: str = "ALL") -> dict:
    """Search ChromaDB for the top 20 most similar tickets.
    Two-step logic: if area-filtered best score < 0.60, fallback to global search.

    Returns a dict with keys: results (list of {similarity, metadata}), is_global_fallback (bool)
    """
    collection = get_collection()
    is_global_fallback = False

    def _run_query(where_filter=None):
        params = {"query_texts": [query_text], "n_results": 20}
        if where_filter:
            params["where"] = where_filter
        raw = collection.query(**params)
        if not raw["ids"] or not raw["ids"][0]:
            return []
        out = []
        for i in range(len(raw["ids"][0])):
            distance = raw["distances"][0][i]
            similarity = 1 - distance
            out.append({
                "similarity": round(similarity, 4),
                "metadata": raw["metadatas"][0][i],
            })
        return out

    # Step 1: area-filtered search (unless ALL)
    if area and area.upper() != "ALL":
        results = _run_query(where_filter={"Area": area.upper()})
        best = results[0]["similarity"] if results else 0.0
        if best < 0.60:
            # Step 2: fallback to global search
            results = _run_query()
            is_global_fallback = True
    else:
        results = _run_query()

    return {"results": results, "is_global_fallback": is_global_fallback}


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


# Need pandas for ingest_csv
import pandas as pd
