"""
This file holds the only two data-access tools that the LLM is allowed to use.

The important design idea is that the model does NOT read files directly.
Instead, the backend exposes small Python functions, and the agent loop decides
when to call them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


# This file lives inside the backend folder, so the data folder is nearby.
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CUSTOMERS_FILE = DATA_DIR / "customers.json"
POLICY_FILE = DATA_DIR / "policy.txt"


def _load_json_file(path: Path) -> Any:
    """Read a JSON file and return the parsed Python object."""
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def _normalize_order_id(order_id: str) -> str:
    """
    Make order IDs easier to compare.

    The sample data stores numeric IDs like ``1001`` while the UI examples use
    prefixed forms like ``R1001``. We normalize both to the same lookup key.
    """
    cleaned = re.sub(r"[^A-Z0-9]+", "", str(order_id).strip().upper())

    # Prefer the trailing numeric portion when one exists so R1001 and 1001
    # both resolve to the same stored record.
    match = re.search(r"(\d+)$", cleaned)
    if match:
        return match.group(1)

    return cleaned


def _extract_customer_summary(customer: dict[str, Any]) -> dict[str, Any]:
    """
    Pull out a few human-friendly customer fields if they exist.

    Different datasets may use slightly different key names, so we look for
    several common options.
    """
    summary: dict[str, Any] = {}

    for key in ["customer_id", "id", "name", "customer_name", "email"]:
        if key in customer:
            summary[key] = customer[key]

    return summary


def _walk_for_order(
    node: Any,
    order_id: str,
    current_customer: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """
    Recursively search through the JSON structure until we find the order.

    The real customer file may be a list of customers, a dict containing a list
    of customers, or some similar nested structure. This helper keeps the code
    flexible without being complicated.
    """
    if isinstance(node, dict):
        # If this dict looks like a customer record, keep a small summary.
        updated_customer = current_customer
        if any(key in node for key in ["customer_id", "customer_name", "name", "email"]):
            updated_customer = _extract_customer_summary(node)

        # If this dict itself is the order, we are done.
        if "order_id" in node and _normalize_order_id(node["order_id"]) == order_id:
            return node, updated_customer

        # Otherwise, keep searching inside the nested values.
        for value in node.values():
            found_order, found_customer = _walk_for_order(value, order_id, updated_customer)
            if found_order is not None:
                return found_order, found_customer

    elif isinstance(node, list):
        for item in node:
            found_order, found_customer = _walk_for_order(item, order_id, current_customer)
            if found_order is not None:
                return found_order, found_customer

    return None, None


def lookup_order(order_id: str) -> dict[str, Any]:
    """
    Find one order in customers.json.

    The model only sees the returned JSON object, not the raw file itself.
    """
    if not CUSTOMERS_FILE.exists():
        return {
            "found": False,
            "error": f"Missing file: {CUSTOMERS_FILE}",
        }

    raw_order_id = str(order_id).strip()
    cleaned_order_id = _normalize_order_id(order_id)
    data = _load_json_file(CUSTOMERS_FILE)
    order, customer = _walk_for_order(data, cleaned_order_id)

    if order is None:
        return {
            "found": False,
            "requested_order_id": raw_order_id,
            "order_id": cleaned_order_id,
            "error": "Order not found in customers.json.",
        }

    return {
        "found": True,
        "requested_order_id": raw_order_id,
        "order_id": cleaned_order_id,
        "customer": customer or {},
        "order": order,
    }


def get_policy() -> dict[str, Any]:
    """
    Read the refund policy text.

    The policy is stored in a plain text file so it is easy to inspect and edit.
    """
    if not POLICY_FILE.exists():
        return {
            "found": False,
            "error": f"Missing file: {POLICY_FILE}",
        }

    with POLICY_FILE.open("r", encoding="utf-8") as file:
        policy_text = file.read()

    return {
        "found": True,
        "policy_text": policy_text,
        "source": str(POLICY_FILE),
    }
