"""Idempotently import the supplied CSV reference records into Supabase."""

from __future__ import annotations

try:
    from .. import core
    from .landslide_data import build_landslide_signs, build_reference_records
    from .supabase_client import client
except ImportError:
    import core
    from database.landslide_data import build_landslide_signs, build_reference_records
    from database.supabase_client import client


def main() -> None:
    core.require_supabase()
    records = build_reference_records()
    if not records:
        raise RuntimeError("No records were found in datasets/landslide")
    signs = build_landslide_signs()

    imported = 0
    supabase = client()
    for start in range(0, len(records), 100):
        batch = records[start : start + 100]
        supabase.table("landslide_reference_records").upsert(
            batch, on_conflict="source_file,row_number"
        ).execute()
        imported += len(batch)
    for start in range(0, len(signs), 100):
        supabase.table("landslide_signs").upsert(signs[start : start + 100]).execute()
    print(f"Imported {imported} CSV reference records and {len(signs)} landslide signs into Supabase.")


if __name__ == "__main__":
    main()
