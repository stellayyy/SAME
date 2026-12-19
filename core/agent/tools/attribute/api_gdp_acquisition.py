"""Archive data returned by the World Bank and Eurostat GDP adapters."""

from __future__ import annotations

import csv
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from ..datasets import build_dataset_envelope
from .adapters import eurostat, worldbank


ADAPTERS_BY_ID = {
    worldbank.PROVIDER_ID: worldbank,
    eurostat.PROVIDER_ID: eurostat,
}


def archive_gdp(project: Path, query, candidates, previous, reader=None):
    from client_bridge import ProjectStore, source_id, source_payload, write_json

    store = ProjectStore(project, cleanup_on_open=False)
    metadata_dir = project / "data" / "metadata"
    completed = {row["candidate_id"]: row for row in previous if row["status"] == "success"}
    downloads = []

    for candidate in candidates:
        provider = candidate["id"]
        adapter = ADAPTERS_BY_ID.get(provider)
        if adapter is None:
            downloads.append({"candidate_id": provider, "portal": candidate.get("portal", ""),
                              "title": candidate.get("title", ""), "status": "error",
                              "message": f"未注册 GDP 来源适配器：{provider}"})
            continue

        cached = completed.get(provider)
        if cached:
            path = Path(cached["data"]["path"])
            if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == cached["sha256"]:
                downloads.append(cached)
                continue

        portal = candidate["portal"]
        record = {"candidate_id": provider, "portal": portal, "title": candidate["title"]}
        try:
            rows = adapter.fetch(query, reader)
        except (OSError, ValueError, TypeError, KeyError) as error:
            downloads.append({**record, "status": "error", "message": str(error)[:350]})
            continue

        stem = f"gdp_{provider}_{query['year']}_{'_'.join(sorted(query['countries']))}"
        with TemporaryDirectory(dir=project / ".runtime") as temporary:
            target = Path(temporary) / f"{stem}.csv"
            with target.open("w", encoding="utf-8-sig", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(["country_year", "country_code", "country", "year", "gdp_eur", "source_status"])
                for row in sorted(rows, key=lambda item: item["country_code"]):
                    code, year = row["country_code"], row["year"]
                    writer.writerow([f"{code}-{year}", code, row["country"], year,
                                     row["gdp_eur"], row["status_flag"]])
            source = store.import_source(str(target))
        source.source = portal
        store._persist()
        path = Path(source.path)
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        metadata_path = metadata_dir / f"{path.stem}.json"
        if not metadata_path.is_file():
            write_json(metadata_path, {
                "source": portal,
                "indicator_code": candidate["product_id"],
                "definition": candidate["description"],
                "unit": "EUR, current prices",
                "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "relative_path": path.relative_to(project).as_posix(),
                "sha256": checksum,
                "observations": rows,
                "internal_dataset": build_dataset_envelope(
                    "attribute", "attribute.gdp", candidate["title"],
                    dataset_id=source_id(source),
                    source={"provider_id": provider, "provider_name": portal,
                            "dataset_name": candidate["title"],
                            "source_url": candidate["source_urls"][0] if candidate.get("source_urls") else None,
                            "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                    temporal={"observation_start": str(query["year"]),
                              "observation_end": str(query["year"]),
                              "time_reference": "observation", "publication_date": None},
                    spatial={"unit_level": "国家级", "unit_system": "ISO 3166-1 alpha-3", "crs": None},
                    storage={"original_path": None, "normalized_path": path.relative_to(project).as_posix(),
                             "format": "JSON API → CSV", "checksum": checksum},
                    normalization={"status": "validated", "steps": ["API 维度校验", "单位换算", "字段映射"],
                                   "warnings": []},
                    definition={"indicator": "gdp", "gdp_type": "总量", "price_basis": "现价",
                                "currency": "EUR", "unit": "EUR", "spatial_key": "country_code",
                                "observation_key": ["country_code", "year"], "value_field": "gdp_eur"}),
            })
        downloads.append({**record, "status": "success", "data": source_payload(source),
                          "bytes": path.stat().st_size, "sha256": checksum,
                          "metadataPath": str(metadata_path)})

    return downloads
