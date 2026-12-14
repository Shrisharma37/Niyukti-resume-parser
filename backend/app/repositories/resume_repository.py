"""MongoDB persistence repository for resumes using PyMongo."""
import logging
from typing import Any, Dict, List, Optional
from datetime import datetime, timezone
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import settings

logger = logging.getLogger(__name__)


class ResumeRepositoryError(Exception):
    """Custom exception for database errors."""
    pass


class ResumeRepository:
    def __init__(self, uri: Optional[str] = None, db_name: Optional[str] = None):
        self.uri = uri or settings.MONGODB_URI
        self.db_name = db_name or settings.MONGODB_DATABASE
        self._client: Optional[MongoClient] = None
        self._db = None
        self._collection: Optional[Collection] = None

    def get_collection(self) -> Collection:
        """Use centralized database connection to obtain the resumes collection."""
        from app.core.database import get_collection as get_db_collection
        return get_db_collection(settings.MONGODB_COLLECTION)

    def save_parsed_resume(
        self,
        parse_id: str,
        data: Dict[str, Any],
        filename: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Persist a parsed resume document idempotently by parse_id.

        Repeated calls with the same ``parse_id`` resolve to the same MongoDB
        document without creating duplicates.
        """
        if not parse_id or not parse_id.strip():
            raise ResumeRepositoryError("parse_id is required for persistence.")

        try:
            coll = self.get_collection()
            now_iso = datetime.now(timezone.utc).isoformat()
            doc_to_insert = {
                "parse_id": parse_id.strip(),
                "data": data,
                "filename": filename or "resume.pdf",
                "created_at": now_iso,
            }

            result = coll.update_one(
                {"parse_id": parse_id.strip()},
                {"$setOnInsert": doc_to_insert},
                upsert=True,
            )
            if not result.acknowledged:
                raise ResumeRepositoryError("MongoDB write was not acknowledged by the server.")

            if result.upserted_id is not None:
                doc_id = str(result.upserted_id)
                already_saved = False
                logger.info(f"[MONGODB_SAVE] Inserted resume document ID={doc_id} parse_id={parse_id}")
            else:
                existing = coll.find_one({"parse_id": parse_id.strip()}, {"_id": 1})
                if not existing:
                    raise ResumeRepositoryError("Failed to verify persisted resume document.")
                doc_id = str(existing["_id"])
                already_saved = True
                logger.info(f"[MONGODB_SAVE] Idempotent hit for parse_id={parse_id} ID={doc_id}")

            return {
                "document_id": doc_id,
                "parse_id": parse_id.strip(),
                "already_saved": already_saved,
            }
        except DuplicateKeyError:
            existing = self.get_collection().find_one({"parse_id": parse_id.strip()}, {"_id": 1})
            if existing:
                return {
                    "document_id": str(existing["_id"]),
                    "parse_id": parse_id.strip(),
                    "already_saved": True,
                }
            raise ResumeRepositoryError("Duplicate parse_id conflict during save.")
        except ResumeRepositoryError:
            raise
        except PyMongoError as e:
            logger.error(f"Failed to persist resume document into MongoDB: {str(e)}")
            raise ResumeRepositoryError(f"Database persistence failed: {str(e)}")
        except Exception as e:
            logger.error(f"Unexpected error persisting resume: {str(e)}")
            raise ResumeRepositoryError(f"Database connection or persistence error: {str(e)}")

    def get_resume_by_id(self, document_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a stored resume by MongoDB ObjectID."""
        from bson import ObjectId
        try:
            coll = self.get_collection()
            doc = coll.find_one({"_id": ObjectId(document_id)})
            if doc:
                doc["_id"] = str(doc["_id"])
            return doc
        except Exception as e:
            logger.error(f"Error fetching resume document {document_id}: {str(e)}")
            return None

    def get_resume_by_parse_id(self, parse_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a stored resume by its unique parse_id."""
        try:
            coll = self.get_collection()
            doc = coll.find_one({"parse_id": parse_id})
            if doc:
                doc["_id"] = str(doc["_id"])
            return doc
        except Exception as e:
            logger.error(f"Error fetching resume by parse_id {parse_id}: {str(e)}")
            return None

    def list_resumes(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieve a list of saved resume records, newest first."""
        try:
            coll = self.get_collection()
            cursor = coll.find().sort("created_at", -1).limit(limit)
            items = []
            for doc in cursor:
                doc_id = str(doc.get("_id", ""))
                payload = doc.get("data") if isinstance(doc.get("data"), dict) else doc
                profile = payload.get("profile", {}) or {}
                contact = profile.get("contact", {}) or {}
                tech_skills = payload.get("technical_skills", {}) or {}
                skills_list = tech_skills.get("skills") or tech_skills.get("technologies") or []

                created_at = doc.get("created_at")
                created_at_str = created_at.isoformat() if isinstance(created_at, datetime) else str(created_at or "")

                projects_val = payload.get("projects")
                if isinstance(projects_val, dict):
                    projects_count = len(projects_val.get("skills") or [])
                elif isinstance(projects_val, list):
                    projects_count = len(projects_val)
                else:
                    projects_count = 0

                items.append({
                    "id": doc_id,
                    "parse_id": doc.get("parse_id"),
                    "filename": doc.get("filename") or "resume.pdf",
                    "created_at": created_at_str,
                    "candidate_name": profile.get("full_name"),
                    "candidate_email": contact.get("email") or profile.get("email"),
                    "skills_count": len(skills_list),
                    "projects_count": projects_count,
                })
            return items
        except Exception as e:
            logger.error(f"Error listing saved resumes: {str(e)}")
            return []

    def delete_resume(self, document_id: str) -> bool:
        """Delete a saved resume by its MongoDB ObjectID."""
        from bson import ObjectId
        from bson.errors import InvalidId
        try:
            coll = self.get_collection()
            try:
                oid = ObjectId(document_id)
            except (InvalidId, TypeError):
                logger.warning(f"Invalid document_id format for deletion: {document_id}")
                return False

            result = coll.delete_one({"_id": oid})
            return result.deleted_count > 0
        except Exception as e:
            logger.error(f"Error deleting resume {document_id}: {str(e)}")
            return False
