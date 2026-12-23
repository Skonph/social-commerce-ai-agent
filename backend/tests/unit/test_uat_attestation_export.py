"""Validate zero-dependency OOXML UAT attestation workbook exporter (`SC-01`..`SC-30`)."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load_exporter():
    path = ROOT / "scripts" / "export_uat_attestation.py"
    spec = importlib.util.spec_from_file_location("sc_uat_exporter_test", str(path))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_template_workbook_valid_ooxml_5_tabs_30_cases() -> None:
    xlsx_path = ROOT / "docs" / "Social-Commerce-AI-Agent-Test-Procedure.xlsx"
    assert xlsx_path.exists()
    with zipfile.ZipFile(xlsx_path, "r") as zf:
        for req in (
            "[Content_Types].xml",
            "xl/workbook.xml",
            "xl/styles.xml",
            "xl/worksheets/sheet1.xml",
            "xl/worksheets/sheet2.xml",
            "xl/worksheets/sheet3.xml",
            "xl/worksheets/sheet4.xml",
            "xl/worksheets/sheet5.xml",
        ):
            assert req in zf.namelist()
            ET.fromstring(zf.read(req))
        s2_root = ET.fromstring(zf.read("xl/worksheets/sheet2.xml"))
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        statuses = [
            "".join(c.itertext())
            for c in s2_root.findall(".//m:c", ns)
            if c.attrib.get("r", "").startswith("L") and int(c.attrib["r"][1:]) >= 5
        ]
        assert len(statuses) == 30
        assert all(s == "Not Run" for s in statuses)
        for name in zf.namelist():
            if name.endswith(".xml"):
                txt = zf.read(name).decode("utf-8")
                assert "ghcr.io/skonph/" not in txt
                assert "github.com/Skonph/" not in txt


def test_hydrate_mode_and_sha256_bundle() -> None:
    exp = _load_exporter()
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        audit_json = tmp / "portfolio_audit_report.json"
        audit_json.write_text(json.dumps({"verdict": "PASS", "generated_at": "2026-12-23T06:00:00Z"}), encoding="utf-8")
        out_xlsx = tmp / "Social-Commerce-UAT-Attested.xlsx"
        bundle = tmp / "bundle"
        rc = exp.main([
            "--mode", "hydrate",
            "--out", str(out_xlsx),
            "--ci-run", "51300000001",
            "--audit-json", str(audit_json),
            "--bundle-dir", str(bundle),
        ])
        assert rc == 0
        assert out_xlsx.exists()
        assert (bundle / "SHA256SUMS").exists()
        with zipfile.ZipFile(out_xlsx, "r") as zf:
            s2_xml = zf.read("xl/worksheets/sheet2.xml").decode("utf-8")
            assert "Pass (Auto-CI)" in s2_xml
            assert "Not Run — Live Pilot Required" in s2_xml
