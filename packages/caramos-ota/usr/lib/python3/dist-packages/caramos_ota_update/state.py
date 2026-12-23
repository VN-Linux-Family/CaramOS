"""Transaction state helpers for the CaramOS OTA migration runner."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from caramos_ota.logging_utils import current_log_file, now_iso
from caramos_ota.state import add_transaction, load_state, save_state, update_transaction_status


def start_transaction(*, target_version: str, migration_ids: list[str]) -> str:
    """Create one resumable migration transaction."""

    transaction_id = uuid4().hex
    state = load_state()
    add_transaction(
        state,
        {
            "id": transaction_id,
            "status": "running",
            "target_version": target_version,
            "planned_migrations": migration_ids,
            "completed_migrations": [],
            "current_migration": None,
            "started_at": now_iso(),
            "log": str(current_log_file() or ""),
        },
    )
    return transaction_id


def _selected_transaction(state: dict[str, Any], transaction_id: str) -> dict[str, Any]:
    for transaction in state.get("transactions", []):
        if isinstance(transaction, dict) and transaction.get("id") == transaction_id:
            return transaction
    raise RuntimeError(f"transaction not found: {transaction_id}")


def mark_migration_running(*, transaction_id: str, migration_id: str) -> None:
    state = load_state()
    transaction = _selected_transaction(state, transaction_id)
    transaction["current_migration"] = migration_id
    state["transaction"] = transaction
    save_state(state)


def mark_migration_complete(*, transaction_id: str, migration_id: str) -> None:
    state = load_state()
    transaction = _selected_transaction(state, transaction_id)
    completed = transaction.setdefault("completed_migrations", [])
    if migration_id not in completed:
        completed.append(migration_id)
    transaction["current_migration"] = None
    state["transaction"] = transaction
    save_state(state)


def mark_transaction_success(*, transaction_id: str, installed_version: str) -> None:
    state = load_state()
    transaction = _selected_transaction(state, transaction_id)
    transaction["installed_version"] = installed_version
    update_transaction_status(state, transaction_id, "success", now_iso())


def mark_transaction_stopped(*, transaction_id: str, message: str) -> None:
    """Stopped between two migrations, at a time limit or because only one was asked for: those that ran stay done,
    the others run next time."""

    state = load_state()
    transaction = _selected_transaction(state, transaction_id)
    transaction["current_migration"] = None
    transaction["message"] = message
    update_transaction_status(state, transaction_id, "stopped", now_iso())


def mark_transaction_pending(*, transaction_id: str, pending: list[dict[str, str]]) -> None:
    """The plan ended, but these migrations wait (id, reason, detail; caramos_ota_update.pending) and run again with
    the next update. caramos_ota.auto_update.pending_reason reads why.

    A wait can last weeks, with a check each day: when the transaction before this one waited with the same plan, this
    one replaces it (nothing was done in it, or the plans would differ) and keeps its "waiting_since": when this
    plan was first found waiting. The step may have waited longer: the first check that met it mostly had other steps to
    run too, so its plan was another one, and its transaction stays as the entry before this one.
    """

    state = load_state()
    transaction = _selected_transaction(state, transaction_id)
    transaction["current_migration"] = None
    transaction["pending"] = pending
    transaction["waiting_since"] = transaction.get("started_at")
    transactions = state["transactions"]
    index = transactions.index(transaction)
    before = transactions[index - 1] if index else None
    if (isinstance(before, dict) and before.get("status") == "pending"
            and all(before.get(key) == transaction.get(key) for key in ("target_version", "planned_migrations"))):
        transaction["waiting_since"] = before.get("waiting_since")
        del transactions[index - 1]
    update_transaction_status(state, transaction_id, "pending", now_iso())


def mark_transaction_failed(*, transaction_id: str, migration_id: str, message: str) -> None:
    state = load_state()
    transaction = _selected_transaction(state, transaction_id)
    transaction["current_migration"] = migration_id
    transaction["message"] = message
    transaction["failed_at"] = now_iso()
    transaction["status"] = "failed"
    state["transaction"] = transaction
    save_state(state)
