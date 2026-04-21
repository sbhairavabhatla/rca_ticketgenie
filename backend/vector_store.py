import os
import chromadb
from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction
from dotenv import load_dotenv
from data_manager import load_original_dataset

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


def search(query_text: str, area: str = "ALL") -> list:
    """Search ChromaDB for the top 6 most similar resolved tickets.
    If an area is specified, search only within that area.

    Returns a list of dicts, each with keys: similarity, metadata
    """
    collection = get_collection()

    query_params = {
        "query_texts": [query_text],
        "n_results": 6,
    }

    status_filter = {"Status": {"$in": RESOLVED_STATUSES}}
    if area and area.upper() != "ALL":
        query_params["where"] = {
            "$and": [
                status_filter,
                {"Area": area.upper()},
            ]
        }
    else:
        query_params["where"] = status_filter

    results = collection.query(**query_params)

    if not results["ids"] or not results["ids"][0]:
        return []

    top_results = []
    for i in range(len(results["ids"][0])):
        distance = results["distances"][0][i]
        similarity = 1 - distance
        top_results.append({
            "similarity": round(similarity, 4),
            "metadata": results["metadatas"][0][i],
        })

    return top_results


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


# Need pandas for ingest_csv
import pandas as pd
