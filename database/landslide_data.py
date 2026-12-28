"""Import supplied landslide CSVs and build approximate state-level map features."""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parent.parent / "datasets" / "landslide"

STATE_REFERENCE_POINTS = {
    "Arunachal Pradesh": (27.0844, 93.6053),
    "Assam": (26.1445, 91.7362),
    "Manipur": (24.8170, 93.9368),
    "Meghalaya": (25.5788, 91.8933),
    "Mizoram": (23.7271, 92.7176),
    "Nagaland": (25.6751, 94.1086),
    "Sikkim": (27.3389, 88.6065),
    "Tripura": (23.8315, 91.2868),
}

MAP_SOURCE_FILES = {
    "landslide_data_1.csv",
    "landslide_data_5.csv",
    "landslide_data_6.csv",
    "landslide_data_7.csv",
}

HEADER_SIGNATURES = {
    "landslide_data_1.csv": {"state", "important affected districts/regions by landslide"},
    "landslide_data_2.csv": {"parameter", "unit", "importance in landslide prediction"},
    "landslide_data_3.csv": {"vwc (m³/m³)", "suggested application status"},
    "landslide_data_4.csv": {"soil temperature", "condition", "landslide relevance"},
    "landslide_data_5.csv": {"date", "state", "district", "location / road"},
    "landslide_data_6.csv": {"no.", "state", "main affected districts / regions"},
    "landslide_data_7.csv": {"date / period", "state", "district / affected region"},
    "landslide_data_8.csv": {"no.", "cracks", "description", "image link"},
}

ROAD_IMPACT_FIELDS = {
    "road blocked / affected",
    "roads / transport impact",
    "common rainfall-related impacts",
}


def _read_records(path: Path) -> list[tuple[int, dict[str, str]]]:
    signature = HEADER_SIGNATURES.get(path.name)
    if signature is None:
        return []
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.reader(source))

    header_index = next(
        (
            index
            for index, row in enumerate(rows)
            if signature.issubset({cell.strip().lower() for cell in row})
            or (
                path.name == "landslide_data_3.csv"
                and len(row) >= 2
                and row[0].strip().lower().startswith("vwc (")
                and row[1].strip().lower() == "suggested application status"
            )
        ),
        None,
    )
    if header_index is None:
        raise ValueError(f"Could not find the expected CSV header in {path.name}")

    headers = [cell.strip() for cell in rows[header_index]]
    records = []
    for line_number, values in enumerate(rows[header_index + 1 :], start=header_index + 2):
        if not any(value.strip() for value in values):
            continue
        record = {
            header: values[index].strip() if index < len(values) else ""
            for index, header in enumerate(headers)
            if header
        }
        records.append((line_number, record))
    return records


def _state(record: dict[str, str]) -> str | None:
    source_state = record.get("State", "").strip()
    return source_state if source_state in STATE_REFERENCE_POINTS else None


def _has_historical_road_impact(data: dict[str, str]) -> bool:
    for field, value in data.items():
        if field.strip().casefold() not in ROAD_IMPACT_FIELDS:
            continue
        text = value.strip().casefold()
        if not text or any(
            phrase in text
            for phrase in ("not specified", "not reported", "not available", "unknown", "no road", "no impact")
        ):
            continue
        if any(
            term in text
            for term in ("road", "transport", "block", "closure", "disrupt", "connectivity")
        ):
            return True
    return False


def build_reference_records(data_dir: Path = DATA_DIR) -> list[dict]:
    """Read each supplied CSV row; only region-specific rows receive map coordinates."""
    reference_records = []
    for path in sorted(data_dir.glob("*.csv")):
        for line_number, data in _read_records(path):
            state = _state(data)
            latitude = longitude = None
            precision = None
            if state and path.name in MAP_SOURCE_FILES:
                latitude, longitude = STATE_REFERENCE_POINTS[state]
                precision = "state-reference"
            district = next(
                (
                    value
                    for key, value in data.items()
                    if "district" in key.lower() or "affected districts" in key.lower()
                ),
                None,
            )
            reference_records.append(
                {
                    "source_file": path.name,
                    "row_number": line_number,
                    "data": data,
                    "state": state,
                    "district": district or None,
                    "latitude": latitude,
                    "longitude": longitude,
                    "location_precision": precision,
                }
            )
    return reference_records


def build_landslide_signs(data_dir: Path = DATA_DIR) -> list[dict]:
    """Build the normalized crack-sign records from the signs reference CSV."""
    records = _read_records(data_dir / "landslide_data_8.csv")
    signs = []
    for _, record in records:
        try:
            sign_id = int(record["No."])
        except (KeyError, ValueError) as exc:
            raise ValueError("Invalid sign number in landslide_data_8.csv") from exc
        signs.append(
            {
                "id": sign_id,
                "crack": record["Cracks"],
                "description": record["Description"],
                "image_url": record.get("image link") or None,
            }
        )
    return signs


def build_history_geojson(records: list[dict]) -> dict:
    """Group approximate map points by state and keep the source rows for popups."""
    grouped = defaultdict(list)
    for record in records:
        state = record.get("state")
        latitude = record.get("latitude")
        longitude = record.get("longitude")
        if (
            not state
            or record.get("location_precision") != "state-reference"
            or state not in STATE_REFERENCE_POINTS
            or latitude is None
            or longitude is None
        ):
            continue
        grouped[state].append(
            {
                "source_file": record["source_file"],
                "row_number": record.get("row_number"),
                "data": record.get("data") or {},
            }
        )

    features = []
    for state, state_records in sorted(grouped.items()):
        latitude, longitude = STATE_REFERENCE_POINTS[state]
        road_disruption_count = sum(
            _has_historical_road_impact(record["data"]) for record in state_records
        )
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [longitude, latitude]},
                "properties": {
                    "state": state,
                    "location_precision": (
                        "Approximate state reference; not the event location or blocked road"
                    ),
                    "record_count": len(state_records),
                    "road_disruption_count": road_disruption_count,
                    "records": state_records,
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}
