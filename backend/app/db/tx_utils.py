import asyncio
import inspect
from typing import Awaitable, Callable, TypeVar
from pymongo import AsyncMongoClient
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import PyMongoError

T = TypeVar("T")


class OptimisticConcurrencyError(Exception):
    """Raised when a bill's version changed concurrently during a transaction."""


def _has_label(exc: Exception, label: str) -> bool:
    return isinstance(exc, PyMongoError) and exc.has_error_label(label)


def _is_transient_tx_error(exc: Exception) -> bool:
    return isinstance(exc, OptimisticConcurrencyError) or _has_label(exc, "TransientTransactionError")


async def _maybe_await(res):
    if inspect.isawaitable(res):
        return await res
    return res


async def _commit_with_retry(
    session: AsyncClientSession,
    max_commit_retries: int = 3,
) -> None:
    """Retry commit_transaction() on the same session/transaction for UnknownTransactionCommitResult."""
    for attempt in range(max_commit_retries):
        try:
            await _maybe_await(session.commit_transaction())
            return
        except Exception as exc:
            if _has_label(exc, "UnknownTransactionCommitResult") and attempt < max_commit_retries - 1:
                await asyncio.sleep(0.05 * (2 ** attempt))
                continue
            raise


async def run_in_transaction(
    client: AsyncMongoClient,
    fn: Callable[[AsyncClientSession], Awaitable[T]],
    max_retries: int = 3,
) -> T:
    """
    Execute fn inside a MongoDB ACID transaction:
    - TransientTransactionError / OptimisticConcurrencyError: abort and retry full transaction.
    - UnknownTransactionCommitResult: retry commit_transaction() on the same session/transaction.
    """
    last_exc: Exception | None = None
    for attempt in range(max_retries):
        async with await client.start_session() as session:
            await _maybe_await(session.start_transaction())
            try:
                result = await fn(session)
            except Exception as exc:
                try:
                    await _maybe_await(session.abort_transaction())
                except Exception:
                    pass
                if _is_transient_tx_error(exc) and attempt < max_retries - 1:
                    last_exc = exc
                    await asyncio.sleep(0.05 * (2 ** attempt))
                    continue
                raise

            try:
                await _commit_with_retry(session, max_commit_retries=max_retries)
                return result
            except Exception as exc:
                if _is_transient_tx_error(exc) and attempt < max_retries - 1:
                    last_exc = exc
                    await asyncio.sleep(0.05 * (2 ** attempt))
                    continue
                raise

    assert last_exc is not None
    raise last_exc
