"""Permit data-source interface.

New sources (HNL Build, other counties, recent-permit sync) implement ``PermitSource`` and
yield records in the canonical shape below; ingestion, classification, matching and the UI
work unchanged.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Iterator

CANONICAL_FIELDS = [
    "source_id", "objectid", "permit_no", "app_no", "external_id", "address_raw",
    "joblocation_raw", "jobaddress_raw", "tmk_raw", "proposeduse", "otherwork", "permit_type",
    "structurecode", "occupancy", "commercialresidential", "statusdescription", "statusid",
    "issuedate", "createddate", "completeddate", "solar_flag", "pv_flag", "electricalwork",
    "plumbingwork", "estimated_value", "contractor_name", "contractor_electrical",
]


class PermitSource(ABC):
    source_id: str
    label: str
    url: str

    @abstractmethod
    def download(self, dest: Path, log=print) -> Path: ...

    @abstractmethod
    def validate(self, path: Path, log=print) -> dict: ...

    @abstractmethod
    def iter_records(self, path: Path) -> Iterator[dict]: ...
