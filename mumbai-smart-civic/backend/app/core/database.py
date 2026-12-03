import logging
from typing import Optional

from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, GEOSPHERE
from pymongo.errors import ConfigurationError, OperationFailure, ServerSelectionTimeoutError

from app.core.config import settings

LOGGER = logging.getLogger(__name__)

_client: Optional[AsyncIOMotorClient] = None
_database: Optional[AsyncIOMotorDatabase] = None


def _enable_public_dns_fallback() -> None:
    """Use public DNS servers for SRV lookups when the local router DNS times out."""
    try:
        import dns.resolver

        resolver = dns.resolver.Resolver(configure=False)
        resolver.nameservers = ["8.8.8.8", "1.1.1.1"]
        resolver.timeout = 5.0
        resolver.lifetime = 10.0
        dns.resolver.default_resolver = resolver
    except Exception as exc:
        LOGGER.warning("Could not configure public DNS fallback: %s", exc)


async def _attempt_connect() -> None:
    global _client, _database
    _client = AsyncIOMotorClient(
        settings.mongodb_url,
        serverSelectionTimeoutMS=15000,
        connectTimeoutMS=15000,
    )
    _database = _client[settings.mongodb_db_name]
    try:
        await _client.admin.command("ping")
    except Exception:
        _client.close()
        _client = None
        _database = None
        raise


async def connect_to_mongo() -> None:
    try:
        await _attempt_connect()
    except (ConfigurationError, ServerSelectionTimeoutError) as exc:
        if settings.mongodb_url.startswith("mongodb+srv://"):
            LOGGER.warning("Primary MongoDB connection failed (%s); retrying with public DNS fallback", exc)
            _enable_public_dns_fallback()
            await _attempt_connect()
        else:
            raise


async def close_mongo_connection() -> None:
    global _client, _database
    if _client is not None:
        _client.close()
    _client = None
    _database = None


def get_database() -> AsyncIOMotorDatabase:
    if _database is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not connected",
        )
    return _database


async def init_indexes() -> None:
    if _database is None:
        return
    db = _database

    await db["users"].create_index([("email", ASCENDING)], unique=True)
    await db["complaints"].create_index([("location", GEOSPHERE)])
    await db["complaints"].create_index([("created_at", ASCENDING)])
    await db["complaints"].create_index([("user_id", ASCENDING), ("created_at", ASCENDING)])
    await db["complaints"].create_index([("department", ASCENDING)])
    await db["complaints"].create_index([("status", ASCENDING)])
    await db["complaints"].create_index([("assigned_ngo_id", ASCENDING)])
    await db["complaints"].create_index([("upvotes_count", ASCENDING), ("created_at", ASCENDING)])
    await db["announcements"].create_index([("created_at", ASCENDING)])
    await db["blockchain_ledger"].create_index("complaint_id", unique=True, sparse=True)
    await db["blockchain_ledger"].create_index("index")
    try:
        await db["blockchain_ledger"].create_index(
            [("chain_type", ASCENDING), ("index", ASCENDING)],
            unique=True,
            sparse=True,
        )
    except OperationFailure as exc:
        # Older deployments may already have the same index without sparse=True.
        # That index is still usable for audit-chain uniqueness, so startup should continue.
        if getattr(exc, "code", None) != 86:
            raise
    await db["blockchain_ledger"].create_index([("chain_type", ASCENDING), ("timestamp", ASCENDING)])
    await db["blockchain_ledger"].create_index([("chain_type", ASCENDING), ("data.issue_id", ASCENDING)])
    await db["ngo_requests"].create_index([("issue_id", ASCENDING)])
    await db["ngo_requests"].create_index([("ngo_id", ASCENDING)])
    try:
        await db["ngo_requests"].create_index([("issue_id", ASCENDING), ("ngo_id", ASCENDING)])
    except OperationFailure as exc:
        if getattr(exc, "code", None) != 86:
            raise
    await db["whatsapp_sessions"].create_index([("phone_number", ASCENDING)], unique=True)
    await db["whatsapp_sessions"].create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)
