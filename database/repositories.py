"""Small PostgREST repository helpers for the Supabase backend."""
from __future__ import annotations

from .supabase_client import client


def rows(table, *, filters=None, order=None, limit=None, columns="*", descending=True):
    request = client().table(table).select(columns)
    for key, value in (filters or {}).items():
        request = request.eq(key, value)
    if order:
        request = request.order(order, desc=descending)
    if limit:
        request = request.limit(limit)
    return request.execute().data or []


def one(table, *, filters, columns="*"):
    result = rows(table, filters=filters, columns=columns, limit=1)
    return result[0] if result else None


def insert(table, values):
    result = client().table(table).insert(values).execute().data or []
    return result[0] if result else None


def update(table, values, *, filters):
    request = client().table(table).update(values)
    for key, value in filters.items():
        request = request.eq(key, value)
    return request.execute().data or []


def delete(table, *, filters):
    request = client().table(table).delete()
    for key, value in filters.items():
        request = request.eq(key, value)
    return request.execute().data or []


def upsert(table, values, *, on_conflict=None):
    request = client().table(table).upsert(values, on_conflict=on_conflict) if on_conflict else client().table(table).upsert(values)
    result = request.execute().data or []
    return result[0] if result else None
