"""MongoDB repository for temporary student registration records."""
from datetime import datetime
import logging
from typing import Any, Dict, Optional

from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import settings
from app.core.database import get_collection as get_db_collection

logger = logging.getLogger(__name__)


class RegistrationRepositoryError(Exception):
    """Raised when reading or writing student registrations in MongoDB fails."""


class StudentRegistrationRepository:
    """Repository managing temporary `student_registrations` documents."""

    def get_collection(self) -> Collection:
        """Obtain the `student_registrations` collection via centralized DB client."""
        return get_db_collection(settings.MONGODB_REGISTRATIONS_COLLECTION)

    def create_registration(
        self,
        registration_id: str,
        student_details: Dict[str, Any],
        created_at: datetime,
        expires_at: datetime,
    ) -> Dict[str, Any]:
        """Store a temporary student registration document with TTL expiration."""
        if not registration_id or not registration_id.strip():
            raise RegistrationRepositoryError("registration_id is required.")

        doc = {
            "registration_id": registration_id.strip(),
            "student_details": student_details,
            "created_at": created_at,
            "expires_at": expires_at,
        }

        try:
            coll = self.get_collection()
            result = coll.insert_one(doc)
            if not result.acknowledged:
                raise RegistrationRepositoryError(
                    "MongoDB insert for student registration was not acknowledged."
                )
            logger.info(
                "[REGISTRATION_SAVE] Stored temporary registration_id=%s expires_at=%s",
                registration_id[:8] + "...",
                expires_at.isoformat(),
            )
            return {
                "document_id": str(result.inserted_id),
                "registration_id": registration_id.strip(),
            }
        except DuplicateKeyError as exc:
            logger.error("[REGISTRATION_SAVE] Duplicate registration_id generated.")
            raise RegistrationRepositoryError("Duplicate registration ID collision.") from exc
        except RegistrationRepositoryError:
            raise
        except PyMongoError as exc:
            logger.error("[REGISTRATION_SAVE] MongoDB error: %s", str(exc))
            raise RegistrationRepositoryError(f"Database persistence failed: {exc}") from exc
        except Exception as exc:
            logger.error("[REGISTRATION_SAVE] Unexpected database error: %s", str(exc))
            raise RegistrationRepositoryError(f"Database connection error: {exc}") from exc

    def get_by_registration_id(self, registration_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a temporary registration record by `registration_id`."""
        if not registration_id or not registration_id.strip():
            return None

        try:
            coll = self.get_collection()
            doc = coll.find_one({"registration_id": registration_id.strip()})
            if doc and "_id" in doc:
                doc["_id"] = str(doc["_id"])
            return doc
        except PyMongoError as exc:
            logger.error("[REGISTRATION_LOOKUP] MongoDB error: %s", str(exc))
            raise RegistrationRepositoryError(f"Database lookup failed: {exc}") from exc
        except Exception as exc:
            logger.error("[REGISTRATION_LOOKUP] Unexpected database error: %s", str(exc))
            raise RegistrationRepositoryError(f"Database connection error: {exc}") from exc
