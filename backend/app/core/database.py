# Centralized MongoDB connection handling
"""Database utilities for MongoDB connection.

All repository classes should import ``get_collection`` from this module
instead of instantiating their own ``MongoClient``. This guarantees a
single client per process, consistent configuration, and explicit failure
when MongoDB is unreachable in normal operation.
"""

import logging
import re
from typing import Optional

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.errors import OperationFailure, ServerSelectionTimeoutError

from app.core.config import settings

logger = logging.getLogger(__name__)

# Module-level cache for the client instance
_client: Optional[MongoClient] = None


def _redact_uri(uri: str) -> str:
    """Mask username and password in a MongoDB connection URI for safe logging."""
    return re.sub(r"://([^:@/]+):([^@/]+)@", "://***:***@", uri)


def _create_client() -> MongoClient:
    """Create a new ``MongoClient`` according to environment settings."""
    effective_uri = (settings.MONGODB_URI or "").strip()
    if not effective_uri:
        raise RuntimeError("MONGODB_URI is not configured.")

    if "<db_password>" in effective_uri or "<password>" in effective_uri:
        logger.warning(
            "MongoDB URI contains placeholder credentials. Using local MongoDB "
            "mongodb://localhost:27017."
        )
        effective_uri = "mongodb://localhost:27017"

    is_atlas = "mongodb+srv://" in effective_uri or "mongodb.net" in effective_uri
    timeout_ms = 10000 if is_atlas else 3000

    client_kwargs = {
        "serverSelectionTimeoutMS": timeout_ms,
        "connectTimeoutMS": timeout_ms,
        "socketTimeoutMS": timeout_ms,
    }

    try:
        import certifi

        tls_ca = certifi.where()
    except Exception:
        tls_ca = None
    if tls_ca and is_atlas:
        client_kwargs["tlsCAFile"] = tls_ca

    try:
        client = MongoClient(effective_uri, **client_kwargs)
        client.admin.command("ping")
        safe_uri = _redact_uri(effective_uri)
        uri_display = safe_uri[:60] + "..." if len(safe_uri) > 60 else safe_uri
        logger.info(f"[MONGODB] Connected successfully to: {uri_display}")
        return client
    except OperationFailure as auth_err:
        logger.error(f"[MONGODB] Authentication failed (code={auth_err.code}): {auth_err}")
        raise RuntimeError(
            "MongoDB Atlas authentication failed. Verify the database username, "
            "password (URL-encoded if it contains special characters), and user permissions "
            "in MongoDB Atlas Database Access and backend/.env."
        ) from auth_err
    except ServerSelectionTimeoutError as net_err:
        logger.error(f"[MONGODB] Server selection/network timeout: {net_err}")
        raise RuntimeError(
            "Could not reach MongoDB server within timeout. Check network connectivity, "
            "cluster hostname, and MongoDB Atlas Network Access (IP Allowlist)."
        ) from net_err
    except Exception as primary_err:
        logger.error(f"[MONGODB] Connection failed: {primary_err}")
        raise RuntimeError(f"Database connection error: {primary_err}") from primary_err


def get_client() -> MongoClient:
    """Return a cached ``MongoClient`` instance, creating it on first use."""
    global _client
    if _client is None:
        _client = _create_client()
    return _client


def get_collection(collection_name: str) -> Collection:
    """Return the requested MongoDB collection and ensure required indexes."""
    client = get_client()
    db = client[settings.MONGODB_DATABASE]
    collection = db[collection_name]
    if collection_name == settings.MONGODB_COLLECTION:
        collection.create_index("parse_id", unique=True, sparse=True)
        collection.create_index("created_at")
    elif collection_name == settings.MONGODB_REGISTRATIONS_COLLECTION:
        collection.create_index("registration_id", unique=True)
        collection.create_index("expires_at", expireAfterSeconds=0)
    return collection
