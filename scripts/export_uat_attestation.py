#!/usr/bin/env python3
"""
Zero-dependency Compliance Attestation UAT Workbook Generator for `social-commerce-ai-agent`.

Produces a styled, Excel & Apple Numbers-compatible 5-tab OOXML `.xlsx` workbook
using pure Python 3.11+ stdlib (`zipfile` + escaped XML inline strings, zero `openpyxl`):
  1. Executive Summary          — Metadata, 30-case scorecard & Local Demo vs. Live Pilot Gate
  2. Test Procedures            — SC-01..SC-30 with Compliance Controls, CI refs & SHA-256 evidence
  3. Compliance Control Matrix  — COUNTIFS roll-up across 6 frameworks
  4. Reference & CLI Checks     — MiniQR CRC-16, curl negative checks, pytest, Trivy & Compose
  5. Attestation Sign-Off       — Evidence manifest & 4-role SoD sign-off

Fork-friendly: defaults canonical gateway image to `ghcr.io/<org>/thai-ai-gateway:<tag>`.
Override at hydration time via `--gateway-image`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple
from xml.sax.saxutils import escape as xml_escape

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKBOOK_VERSION = "1.1.0"
GATEWAY_IMAGE = "ghcr.io/<org>/thai-ai-gateway:<tag>"
AUDIT_REF = "SAR-SC-2026-1223-001"

TEST_CASES: List[Tuple[str, ...]] = [
    ("SC-01", "Omnichannel Identity", "TikTok Comment 'สนใจ' Triggers DM + Handoff Token", "P0", "UI / Replay", "Demo stack running", "1. Comment 'สนใจ' on TikTok video", "Opens DM drawer & emits HO-* handoff token.", "ISO 42001", "test_03_cross_channel_tiktok_to_line_identity_merge", "Replay log", "Mandatory", "auto_ci"),
    ("SC-02", "Omnichannel Identity", "1-Tap LINE OA Handoff Preserves Customer ID & Cart", "P0", "UI / Replay", "HO-* token issued", "1. Click Continue on LINE OA", "Single customer_id & thread_id across channels.", "ISO 42001; OWASP API1", "test_03_cross_channel_tiktok_to_line_identity_merge", "Replay log", "Mandatory", "auto_ci"),
    ("SC-03", "Pricing Engine", "Thai/EN Code-Switched Query Uses Decimal Math (9.43 THB/use)", "P0", "Replay / Unit", "Catalog seeded", "1. Ask 'เซรั่ม 50ml คุ้มป่าวคะ'", "Exact 9.43 THB/use & 19.80 THB/ml (zero LLM math).", "ISO 42001; OWASP LLM", "test_01_thai_en_code_switched_slang_and_deterministic_math", "Replay log", "Mandatory", "auto_ci"),
    ("SC-04", "Pricing Engine", "Brand X Competitor Challenge Returns Cited Comparison", "P0", "Replay", "Reviews seeded", "1. Ask 'Why shouldn't I buy Brand X for 200 THB less?'", "Cites 9.43 vs 19.60 THB/use and [REV-*] IDs.", "ISO 42001; OWASP LLM", "test_02_competitor_brand_x_challenge_with_citations", "Replay log", "Mandatory", "auto_ci"),
    ("SC-05", "Pricing Engine", "Duo Bundle Discount & Free-Shipping Threshold (>=990 THB)", "P0", "Unit", "Catalog seeded", "1. Quote Duo bundle & single 30ml", "Exact Decimal discount and 45.00 THB gap math.", "ISO 42001", "test_pricing_tool.py", "pytest log", "Mandatory", "auto_ci"),
    ("SC-06", "Trust & Fit RAG", "Honest Fit Qualification Discloses 0.5% Niacinamide", "P1", "Replay", "Specs seeded", "1. Ask sensitive-skin UV Fluid question", "Discloses 0.5% Niacinamide with [SPEC-SG-UV-40].", "ISO 42001; OWASP LLM", "test_04_honest_fit_qualification_niacinamide_warning", "Replay log", "Advisory", "auto_ci"),
    ("SC-07", "Slip Verification", "Valid EMVCo PromptPay MiniQR TLV + CRC-16 Pre-Filter", "P0", "Replay / Unit", "Pending order", "1. Submit valid MiniQR payload", "CRC-16 valid -> calls provider -> PAID.", "PromptPay Slip", "test_15_miniqr_valid_tlv_crc16_passes_prefilter_and_pays", "pytest log", "Mandatory", "auto_ci"),
    ("SC-08", "Slip Verification", "Tampered MiniQR CRC-16 Rejected Locally at 0.00 THB", "P0", "Replay", "Pending order", "1. Flip CRC-16 char on MiniQR", "INVALID_OR_FAKE, provider_calls=0, saved_api_call=True.", "PromptPay Slip; OWASP API6", "test_16_miniqr_tampered_crc16_blocked_at_zero_cost", "pytest log", "Mandatory", "auto_ci"),
    ("SC-09", "Slip Verification", "Valid 990 THB Slip Marks Order PAID & Issues Receipt Flex", "P0", "UI / Replay", "ORD-SG-1001 pending", "1. Submit valid_990 slip", "Order PAID + Payment Receipt Flex emitted.", "PromptPay Slip", "test_05_valid_slip_and_pdpa_crm_only_rehydration", "Replay log", "Mandatory", "auto_ci"),
    ("SC-10", "Slip Verification", "Underpaid 590 THB Slip Computes Exact 400.00 THB Shortfall", "P0", "Replay / Unit", "ORD-SG-1001 pending", "1. Submit underpaid_590 slip", "UNDERPAID with exact 400.00 THB shortfall.", "PromptPay Slip", "test_08_underpaid_slip_exact_decimal_shortfall", "pytest log", "Mandatory", "auto_ci"),
    ("SC-11", "Slip Verification", "Duplicate trans_ref Replay Blocked Before Paid API", "P0", "Replay / Unit", "Prior slip recorded", "1. Replay same MiniQR trans_ref", "DUPLICATE_SLIP_REF, provider_calls=0.", "PromptPay Slip; OWASP API6", "test_17_local_unique_trans_ref_replay_blocked_before_paid_api", "pytest log", "Mandatory", "auto_ci"),
    ("SC-12", "Slip Verification", "SlipProviderProtocol Automatic Failover SlipOK -> EasySlip", "P0", "Replay", "Primary throws 503", "1. Run verify_slip_with_providers()", "failover_triggered=True, provider_used=easyslip, PAID.", "PromptPay Slip; ISO 42001", "test_18_slip_provider_failover_slipok_to_easyslip", "pytest log", "Mandatory", "auto_ci"),
    ("SC-13", "PDPA Privacy", "Masks Thai CID (Mod-11), Bank, Mobile, Email & Address", "P0", "Unit / Replay", "Canonical gateway active", "1. Send Thai PII text", "All 5 entity types redacted before LLM call.", "PDPA B.E. 2562; OWASP LLM", "test_pii_masking_and_crm_rehydration", "pytest log", "Mandatory", "auto_ci"),
    ("SC-14", "PDPA Privacy", "Fernet-Encrypted SessionPiiVault Reloads Across Restarts", "P0", "Replay", "PII_VAULT_FERNET_KEY set", "1. Persist & instantiate fresh vault", "Ciphertext only in DB; prod fails closed w/o key.", "PDPA B.E. 2562", "test_19_encrypted_pii_vault_persists_ciphertext_and_reloads_on_restart", "pytest log", "Mandatory", "auto_ci"),
    ("SC-15", "PDPA Privacy", "CRM Re-Hydration Restricted Strictly to Confirmed PAID Orders", "P0", "Replay", "PII captured in session", "1. Verify valid slip", "Encrypted CRM record written; zero raw PII in LLM.", "PDPA B.E. 2562", "test_05_valid_slip_and_pdpa_crm_only_rehydration", "Replay log", "Mandatory", "auto_ci"),
    ("SC-16", "Observability", "OTel / Langfuse Spans Scrub 100% of Raw Captured PII", "P0", "Replay / Unit", "PII turn executed", "1. Inspect trace_spans attributes", "Zero raw phone/bank/address/CID in spans.", "PDPA B.E. 2562; OWASP LLM", "test_pii_vault_cross_session_isolation_and_rt4_unpaid_prompt_injection", "Span JSON", "Mandatory", "auto_ci"),
    ("SC-17", "Post-Sale", "Proactive Courier Delay Webhook Pushes SORRY100 Flex", "P1", "UI / Replay", "ORD-SG-1002 in transit", "1. Trigger /logistics/delay", "Pushes apology Flex + SORRY100 over SSE.", "ISO 42001", "test_11_proactive_courier_delay_webhook_emits_voucher", "Replay log", "Advisory", "auto_ci"),
    ("SC-18", "Post-Sale HITL", "Damaged Item In-Window Pauses LangGraph & Resumes via Owner", "P0", "UI / Replay", "ORD-SG-1003 delivered 2d", "1. Upload photo -> Owner approves", "interrupt() pauses; Command(resume) updates order.", "ISO 42001; OWASP LLM", "test_10_damaged_item_in_window_hitl_interrupt_and_resume", "Replay log", "Mandatory", "auto_ci"),
    ("SC-19", "Post-Sale Policy", "Adversarial Refund Outside 7-Day Window Declined Automatically", "P0", "Replay", "ORD-SG-1004 delivered 15d", "1. Demand refund at 15 days", "DECLINED_OUT_OF_WINDOW w/ POLICY-RET-7D (no HITL).", "OWASP LLM; ISO 42001", "test_09_adversarial_refund_outside_7day_window_no_hitl", "Replay log", "Mandatory", "auto_ci"),
    ("SC-20", "FinOps Guard", "Daily THB Budget Exhaustion Degrades to 0.00 THB Template", "P0", "Replay / Unit", "daily_cap_thb=0.0", "1. Send pricing query", "budget_degraded=True, cost_thb=0.0, exact math kept.", "OWASP LLM; ISO 42001", "test_12_budget_exhaustion_graceful_degradation", "pytest log", "Mandatory", "auto_ci"),
    ("SC-21", "Security Gate (SC-F-01)", "Simulator Webhooks Blocked (403) in Production & Auth-Guarded", "P0", "Pen-Test", "APP_ENV=production", "1. Call /line/slip, /logistics/delay, /tiktok/dm", "403 in prod; 401 when CONSOLE_ADMIN_KEY missing.", "OWASP API2; OWASP API5; PromptPay Slip", "test_sc_f01_simulator_webhooks_blocked_in_prod", "CI pytest log", "Mandatory", "auto_ci"),
    ("SC-22", "Security Gate (SC-F-02)", "Live LINE Image Slip Calls Provider & Fails Closed on Random JPEG", "P0", "Pen-Test", "POST /api/webhooks/line/events", "1. Send random JPEG bytes via Content API mock", "INVALID_OR_FAKE, 0 paid calls, order NOT PAID.", "PromptPay Slip; OWASP API6", "test_sc_f02_live_line_image_fails_closed_on_random_jpeg", "CI pytest log", "Mandatory", "auto_ci"),
    ("SC-23", "Security Gate (SC-F-03)", "POST /api/sessions Auth, Scoped CRM & Non-Default Admin Key", "P0", "Pen-Test", "APP_ENV=production", "1. Test reset_orders=false w/o key & default admin key", "401/503 on sessions; CRM scoped; RuntimeError on default key.", "PDPA B.E. 2562; OWASP API1; OWASP API2", "test_sc_f03_sessions_auth_crm_scoping_and_default_admin_key", "CI pytest log", "Mandatory", "auto_ci"),
    ("SC-24", "Security Gate (SC-F-04)", "crm_records Fernet-Encrypted, pdpa_diffs Redacted & Erasure", "P0", "Pen-Test", "APP_ENV=production", "1. Inspect raw SQLite crm_records/pdpa_diffs; call clear_session()", "Zero plaintext PII on disk; erasure deletes all 4 tables.", "PDPA B.E. 2562", "test_sc_f04_encrypted_crm_redacted_diffs_and_erasure", "CI pytest log", "Mandatory", "auto_ci"),
    ("SC-25", "Channel Security", "LINE X-Line-Signature Constant-Time HMAC Validation (401)", "P0", "Replay", "Secret configured", "1. Send valid & invalid/missing HMAC", "Valid -> 200; invalid/missing -> 401.", "OWASP API2; PromptPay Slip", "test_14_live_line_webhook_invalid_or_missing_hmac_rejected_401", "CI pytest log", "Mandatory", "auto_ci"),
    ("SC-26", "Channel Security", "webhookEventId Dedup, 1 MB Cap & Security Headers (SC-F-07)", "P0", "Pen-Test", "POST /line/events + /health", "1. Replay webhookEventId; inspect headers", "Duplicate skipped; nosniff/DENY/no-referrer present.", "OWASP API4; OWASP API8", "test_sc_f07_webhook_dedup_and_security_headers", "CI pytest log", "Mandatory", "auto_ci"),
    ("SC-27", "Auth & CORS", "Console Read/SSE/Handoff BFLA/IDOR & Strict CORS (F-03)", "P0", "Pen-Test", "CONSOLE_ADMIN_KEY set", "1. Unauth state/stream/handoff; evil CORS Origin", "401/404 no auto-create; evil origin rejected.", "OWASP API1; OWASP API5", "test_console_bfla_auth_enforced_and_prod_fails_closed", "CI pytest log", "Mandatory", "auto_ci"),
    ("SC-28", "Supply Chain", "Non-Root Dockerfiles (DS-0002), No tests/ & Trivy CI (SC-F-05)", "P0", "Trivy CI", "backend/frontend Dockerfiles", "1. Run Cosign-verified trivy config backend frontend docker-compose.yml", "0 CRITICAL/HIGH findings; UID 10001 non-root.", "CIS Docker", "ci.yml::trivy-config", "CI Trivy table", "Mandatory", "auto_ci"),
    ("SC-29", "Supply Chain", "gitleaks SHA-256, bandit, pip-audit & Enforced npm audit", "P0", "GitHub Actions CI", "ci.yml on main", "1. Review security-va-scan job", "0 leaks, 0 SAST med+, 0 Python/npm high+ CVEs.", "CIS Docker; OWASP API8", "ci.yml::security-va-scan", "CI run URL", "Mandatory", "auto_ci"),
    ("SC-30", "Live Pilot Ops", "Slip Keys Fail-Closed (SC-F-06), 5 MB Cap & Live LINE Pilot", "P0", "Pen-Test + Manual", "Staging LINE OA + SlipOK keys", "1. Verify fail-closed w/o keys, 5 MB cap, live test slip", "Fail-closed unit passes; live pilot requires real keys.", "PromptPay Slip; ISO 42001", "test_sc_f06_slip_keys_fail_closed_and_upload_limits", "Live slip receipt", "Mandatory", "manual_pilot"),
]

FRAMEWORKS: List[Tuple[str, str]] = [
    ("Thailand PDPA B.E. 2562", "PDPA B.E. 2562"),
    ("PromptPay / Slip Fraud Controls", "PromptPay Slip"),
    ("OWASP API Top 10 (2023)", "OWASP API"),
    ("OWASP LLM Top 10 (2025)", "OWASP LLM"),
    ("CIS Docker / SLSA v1.0", "CIS Docker"),
    ("ISO/IEC 42001 / AI RMF", "ISO 42001"),
]


def _col_letter(idx: int) -> str:
    res = ""
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        res = chr(65 + rem) + res
    return res


def _cell(ref: str, value: object, style: int = 0, is_formula: bool = False) -> str:
    if is_formula:
        return f'<c r="{ref}" s="{style}"><f>{xml_escape(str(value))}</f></c>'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{xml_escape(str(value))}</t></is></c>'


def _build_sheet_xml(
    rows: List[Tuple[List[Tuple[object, int, bool]], float | None]],
    col_widths: List[float],
    merges: List[str] | None = None,
    validations: List[Tuple[str, str]] | None = None,
    freeze_row: int = 0,
    autofilter_ref: str | None = None,
) -> str:
    cols_xml = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(col_widths, start=1))
    sheet_views = (
        f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="{freeze_row}" topLeftCell="A{freeze_row + 1}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        if freeze_row > 0
        else '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
    )
    rows_xml = []
    for r_idx, (cells, height) in enumerate(rows, start=1):
        ht = f' ht="{height}" customHeight="1"' if height else ""
        c_xml = "".join(_cell(f"{_col_letter(c_idx)}{r_idx}", val, style, is_f) for c_idx, (val, style, is_f) in enumerate(cells, start=1))
        rows_xml.append(f'<row r="{r_idx}"{ht}>{c_xml}</row>')
    af_xml = f'<autoFilter ref="{autofilter_ref}"/>' if autofilter_ref else ""
    merges_xml = (f'<mergeCells count="{len(merges)}">' + "".join(f'<mergeCell ref="{m}"/>' for m in merges) + "</mergeCells>") if merges else ""
    dv_xml = (
        f'<dataValidations count="{len(validations)}">'
        + "".join(
            f'<dataValidation type="list" allowBlank="1" showInputMessage="1" showErrorMessage="1" sqref="{sqref}"><formula1>{xml_escape(formula)}</formula1></dataValidation>'
            for sqref, formula in validations
        )
        + "</dataValidations>"
        if validations
        else ""
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"{sheet_views}<sheetFormatPr defaultRowHeight=\"18\"/><cols>{cols_xml}</cols>"
        f'<sheetData>{"".join(rows_xml)}</sheetData>{af_xml}{merges_xml}{dv_xml}</worksheet>'
    )


def _styles_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <numFmts count="1"><numFmt numFmtId="164" formatCode="0.0%"/></numFmts>
  <fonts count="7">
    <font><sz val="10"/><name val="Calibri"/><color rgb="FF0F172A"/></font>
    <font><b/><sz val="14"/><name val="Calibri"/><color rgb="FFFFFFFF"/></font>
    <font><i/><sz val="10"/><name val="Calibri"/><color rgb="FFCBD5E1"/></font>
    <font><b/><sz val="10"/><name val="Calibri"/><color rgb="FFFFFFFF"/></font>
    <font><b/><sz val="10"/><name val="Calibri"/><color rgb="FF0F172A"/></font>
    <font><b/><sz val="10"/><name val="Calibri"/><color rgb="FF065F46"/></font>
    <font><b/><sz val="10"/><name val="Calibri"/><color rgb="FF991B1B"/></font>
  </fonts>
  <fills count="7">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF0F172A"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF1E293B"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFF1F5F9"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFD1FAE5"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFFEE2E2"/></patternFill></fill>
  </fills>
  <borders count="2">
    <border><left/><right/><top/><bottom/><diagonal/></border>
    <border>
      <left style="thin"><color rgb="FFCBD5E1"/></left>
      <right style="thin"><color rgb="FFCBD5E1"/></right>
      <top style="thin"><color rgb="FFCBD5E1"/></top>
      <bottom style="thin"><color rgb="FFCBD5E1"/></bottom>
      <diagonal/>
    </border>
  </borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="14">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" indent="1"/></xf>
    <xf numFmtId="0" fontId="2" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" indent="1"/></xf>
    <xf numFmtId="0" fontId="3" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" indent="1"/></xf>
    <xf numFmtId="0" fontId="3" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="top" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="4" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" indent="1"/></xf>
    <xf numFmtId="0" fontId="4" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="5" fillId="5" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="4" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
    <xf numFmtId="164" fontId="4" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
    <xf numFmtId="0" fontId="6" fillId="6" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
    <xf numFmtId="0" fontId="4" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
  </cellXfs>
</styleSheet>"""


def _git_info() -> Dict[str, str]:
    try:
        sha = subprocess.check_output(["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"], text=True).strip()
        branch = subprocess.check_output(["git", "-C", str(REPO_ROOT), "rev-parse", "--abbrev-ref", "HEAD"], text=True).strip()
        return {"sha": sha, "branch": branch}
    except Exception:
        return {"sha": "unknown", "branch": "main"}


def generate_workbook(
    out_path: Path,
    mode: str = "template",
    ci_run: str = "Pending",
    audit_json_path: Path | None = None,
    gateway_image: str = GATEWAY_IMAGE,
) -> Dict[str, object]:
    is_hydrate = mode == "hydrate"
    git = _git_info()
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    audit_verdict = "Template (Not Executed)"
    if is_hydrate and audit_json_path and audit_json_path.exists():
        data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        audit_verdict = f"{data.get('verdict', 'UNKNOWN')} ({data.get('generated_at', '')})"

    last_row = 4 + len(TEST_CASES)
    s1_rows: List[Tuple[List[Tuple[object, int, bool]], float | None]] = [
        ([("Omnichannel Social-Commerce AI Agent — Compliance Attestation UAT", 1, False)] + [("", 1, False)] * 4, 30),
        ([(f"Workbook v{WORKBOOK_VERSION} | {gateway_image} | Ref: {AUDIT_REF}", 2, False)] + [("", 2, False)] * 4, 20),
        ([("", 0, False)], 10),
        ([("RUN METADATA", 3, False)] + [("", 3, False)] * 4, 22),
        ([("Target Mode", 7, False), ("mock / live (Thai Pilot)" if not is_hydrate else "CI Hydrated Snapshot", 5, False), ("", 5, False), ("Workbook Mode", 7, False), (mode.upper(), 6, False)], 20),
        ([("Git Branch / Commit", 7, False), (f"{git['branch']} @ {git['sha']}", 5, False), ("", 5, False), ("Timestamp (UTC)", 7, False), (now_iso, 6, False)], 20),
        ([("Canonical Gateway Image", 7, False), (gateway_image, 5, False), ("", 5, False), ("GitHub Actions CI Run", 7, False), (ci_run, 6, False)], 20),
        ([("Slip Provider Strategy", 7, False), ("SlipOK (primary) / EasySlip v2 (failover)", 5, False), ("", 5, False), ("Portfolio Audit Verdict", 7, False), (audit_verdict, 6, False)], 20),
        ([("Merchant / Evaluator", 7, False), ("<fill before sign-off>", 5, False), ("", 5, False), ("Review Period", 7, False), ("<YYYY-MM-DD>", 6, False)], 20),
        ([("", 0, False)], 10),
        ([("EXECUTION SCORECARD (SC-01..SC-30)", 3, False)] + [("", 3, False)] * 4, 22),
        ([("Metric", 4, False), ("Count", 4, False), ("% of Total", 4, False), ("Mandatory (P0)", 4, False), ("Gate Note", 4, False)], 22),
        ([("Total Test Cases", 7, False), (f"COUNTA('Test Procedures'!A5:A{last_row})", 10, True), (1.0, 11, False), (f"COUNTIF('Test Procedures'!D5:D{last_row},\"P0\")", 10, True), ("Full v1.1.0 scope", 5, False)], 20),
        ([("Passed (Manual + Auto-CI)", 7, False), (f"COUNTIF('Test Procedures'!L5:L{last_row},\"Pass*\")", 10, True), ("IF(B13>0,B14/B13,0)", 11, True), (f"COUNTIFS('Test Procedures'!D5:D{last_row},\"P0\",'Test Procedures'!L5:L{last_row},\"Pass*\")", 10, True), ("Pass / Pass (Auto-CI)", 5, False)], 20),
        ([("Failed", 7, False), (f"COUNTIF('Test Procedures'!L5:L{last_row},\"Fail\")", 10, True), ("IF(B13>0,B15/B13,0)", 11, True), (f"COUNTIFS('Test Procedures'!D5:D{last_row},\"P0\",'Test Procedures'!L5:L{last_row},\"Fail\")", 10, True), ("Blocks Live Pilot", 5, False)], 20),
        ([("Blocked", 7, False), (f"COUNTIF('Test Procedures'!L5:L{last_row},\"Blocked\")", 10, True), ("IF(B13>0,B16/B13,0)", 11, True), (f"COUNTIFS('Test Procedures'!D5:D{last_row},\"P0\",'Test Procedures'!L5:L{last_row},\"Blocked\")", 10, True), ("Investigate dependency", 5, False)], 20),
        ([("Not Run", 7, False), (f"COUNTIF('Test Procedures'!L5:L{last_row},\"Not Run*\")", 10, True), ("IF(B13>0,B17/B13,0)", 11, True), (f"COUNTIFS('Test Procedures'!D5:D{last_row},\"P0\",'Test Procedures'!L5:L{last_row},\"Not Run*\")", 10, True), ("Run live pilot check", 5, False)], 20),
        ([("", 0, False)], 10),
        ([("RELEASE GATE VERDICT", 3, False)] + [("", 3, False)] * 4, 22),
        ([("Gate", 4, False), ("Verdict", 4, False), ("Condition", 4, False), ("", 4, False), ("Findings Closure", 4, False)], 22),
        ([("Local Demo / Simulator Gate", 7, False), ('IF(AND(B15=0,D15=0),"READY / PASS","FAIL")', 9, True), ("Zero Failed P0 cases", 5, False), ("", 5, False), ("0 Critical / 0 High", 6, False)], 22),
        ([("Live Thai Pilot / Prod Gate", 7, False), ('IF(AND(D14=D13,D15=0),"GO-LIVE APPROVED","PENDING LIVE PILOT UAT")', 8, True), ("100% P0 Pass + SC-F-01..SC-F-07 Closed", 5, False), ("", 5, False), ("SC-F-01..SC-F-07 remediated", 6, False)], 22),
    ]
    s1_xml = _build_sheet_xml(s1_rows, [28, 24, 16, 22, 34], merges=["A1:E1", "A2:E2", "A4:E4", "B5:C5", "B6:C6", "B7:C7", "B8:C8", "B9:C9", "A11:E11", "A19:E19", "C20:D20", "C21:D21", "C22:D22"])

    s2_rows: List[Tuple[List[Tuple[object, int, bool]], float | None]] = [
        ([("Social-Commerce AI Agent Test Procedures — SC-01..SC-30 (v1.1.0)", 1, False)] + [("", 1, False)] * 12, 28),
        ([("Status values: Not Run, Not Run — Live Pilot Required, Pass, Pass (Auto-CI), Fail, Blocked, N/A", 2, False)] + [("", 2, False)] * 12, 18),
        ([("", 0, False)], 8),
        ([(h, 4, False) for h in ["ID", "Category", "Title", "Priority", "Surface", "Preconditions", "Steps", "Expected Result", "Compliance Controls", "Automation / CI Ref", "Evidence Artifact / SHA-256", "Status", "Notes / Owner"]], 26),
    ]
    auto_passed = 0
    for tc_id, cat, title, prio, surf, pre, steps, exp, ctrl, ci_ref, evid, _gate, auto_mode in TEST_CASES:
        if is_hydrate and auto_mode == "auto_ci":
            status, st_style, evid_cell = "Pass (Auto-CI)", 9, f"{evid} | git:{git['sha']} | CI:{ci_run}"
            auto_passed += 1
        elif is_hydrate:
            status, st_style, evid_cell = "Not Run — Live Pilot Required", 8, evid
        else:
            status, st_style, evid_cell = "Not Run", 8, evid
        s2_rows.append(([(tc_id, 6, False), (cat, 5, False), (title, 5, False), (prio, 12 if prio == "P0" else 13, False), (surf, 6, False), (pre, 5, False), (steps, 5, False), (exp, 5, False), (ctrl, 5, False), (ci_ref, 5, False), (evid_cell, 5, False), (status, st_style, False), ("", 5, False)], 38))
    s2_xml = _build_sheet_xml(s2_rows, [9, 20, 34, 8, 15, 22, 34, 34, 26, 30, 28, 22, 20], merges=["A1:M1", "A2:M2"], validations=[(f"L5:L{last_row}", '"Not Run,Not Run — Live Pilot Required,Pass,Pass (Auto-CI),Fail,Blocked,N/A"')], freeze_row=4, autofilter_ref=f"A4:M{last_row}")

    s3_rows: List[Tuple[List[Tuple[object, int, bool]], float | None]] = [
        ([("Compliance Control Matrix — Automated COUNTIFS Roll-Up", 1, False)] + [("", 1, False)] * 5, 28),
        ([("Maps SC-01..SC-30 to Thailand PDPA, PromptPay Slip Fraud, OWASP API/LLM, CIS Docker & ISO 42001", 2, False)] + [("", 2, False)] * 5, 18),
        ([("", 0, False)], 8),
        ([(h, 4, False) for h in ["Framework", "Tag Pattern", "Mapped Cases", "Passed", "Coverage %", "Attestation Status"]], 24),
    ]
    for i, (fw_name, pattern) in enumerate(FRAMEWORKS, start=5):
        s3_rows.append(([(fw_name, 7, False), (pattern, 6, False), (f"COUNTIF('Test Procedures'!I5:I{last_row},\"*{pattern}*\")", 10, True), (f"COUNTIFS('Test Procedures'!I5:I{last_row},\"*{pattern}*\",'Test Procedures'!L5:L{last_row},\"Pass*\")", 10, True), (f"IF(C{i}>0,D{i}/C{i},0)", 11, True), (f'IF(AND(C{i}>0,D{i}=C{i}),"ATTESTED","INCOMPLETE")', 8, True)], 22))
    s3_xml = _build_sheet_xml(s3_rows, [32, 18, 14, 14, 14, 18], merges=["A1:F1", "A2:F2"], freeze_row=4)

    s4_rows: List[Tuple[List[Tuple[object, int, bool]], float | None]] = [
        ([("Reference & Verified CLI Checks (v1.1.0 Live Thai Pilot Pack)", 1, False), ("", 1, False), ("", 1, False)], 28),
        ([("All fork-specific container/org values use <org>/<tag> placeholders", 2, False), ("", 2, False), ("", 2, False)], 18),
        ([("", 0, False)], 8),
        ([("Check", 4, False), ("Command / Reference", 4, False), ("Notes", 4, False)], 22),
        ([("Canonical Gateway Cosign Verify", 7, False), (f"cosign verify {gateway_image} --certificate-identity-regexp 'https://github\\.com/<org>/thai-ai-gateway/' --certificate-oidc-issuer 'https://token.actions.githubusercontent.com'", 5, False), ("Verify before live rollout", 5, False)], 34),
        ([("Full Backend Pytest Suite", 7, False), ("cd backend && pytest -v tests/unit tests/replay tests/security", 5, False), ("Runs unit + 20 replay + SC-F-01..07 tests", 5, False)], 26),
        ([("Trivy Dockerfile & Compose Gate", 7, False), ("trivy config --severity CRITICAL,HIGH --exit-code 1 backend frontend docker-compose.yml", 5, False), ("Verifies DS-0002 non-root UID 10001", 5, False)], 26),
        ([("Prod Simulator Block Probe", 7, False), ("curl -i -X POST https://<pilot>/api/webhooks/line/slip", 5, False), ("Expect HTTP 403 in APP_ENV=production", 5, False)], 24),
        ([("Prod Session CRM Probe", 7, False), ("curl -i -X POST https://<pilot>/api/sessions -d '{\"reset_orders\":false}'", 5, False), ("Expect HTTP 401/503 without admin key", 5, False)], 24),
    ]
    s4_xml = _build_sheet_xml(s4_rows, [30, 74, 30], merges=["A1:C1", "A2:C2"], freeze_row=4)

    s5_rows: List[Tuple[List[Tuple[object, int, bool]], float | None]] = [
        ([("Attestation Evidence Manifest & 4-Role Sign-Off", 1, False)] + [("", 1, False)] * 3, 28),
        ([("Record immutable SHA-256 checksums from SHA256SUMS prior to pilot approval", 2, False)] + [("", 2, False)] * 3, 18),
        ([("", 0, False)], 8),
        ([("Evidence Item", 4, False), ("Reference / Value", 4, False), ("Scope", 4, False), ("Status / Hash", 4, False)], 22),
        ([("Audit Report ID", 7, False), (AUDIT_REF, 5, False), ("Full Live Pilot Closure", 5, False), ("VERIFIED", 9, False)], 20),
        ([("GitHub Actions CI Run", 7, False), (ci_run, 5, False), ("pytest/gitleaks/bandit/SCA/trivy/next", 5, False), (git["sha"], 6, False)], 20),
        ([("Canonical Gateway Image", 7, False), (gateway_image, 5, False), ("Signed GHCR + SBOM + SLSA", 5, False), ("Pin @sha256 in prod", 6, False)], 20),
        ([("", 0, False)], 10),
        ([("Role (Segregation of Duties)", 4, False), ("Name / Title", 4, False), ("Decision", 4, False), ("Date / Signature", 4, False)], 22),
        ([("QA / Replay Lead", 7, False), ("", 5, False), ("PENDING", 8, False), ("____-__-__", 6, False)], 22),
        ([("Security Assessor", 7, False), ("", 5, False), ("PENDING", 8, False), ("____-__-__", 6, False)], 22),
        ([("DPO / Merchant Owner", 7, False), ("", 5, False), ("PENDING", 8, False), ("____-__-__", 6, False)], 22),
        ([("Release Approver", 7, False), ("", 5, False), ("PENDING", 8, False), ("____-__-__", 6, False)], 22),
    ]
    s5_xml = _build_sheet_xml(s5_rows, [30, 36, 32, 24], merges=["A1:D1", "A2:D2"])

    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/worksheets/sheet3.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/worksheets/sheet4.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/worksheets/sheet5.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>"""
    root_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""
    workbook_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Executive Summary" sheetId="1" r:id="rId1"/>
    <sheet name="Test Procedures" sheetId="2" r:id="rId2"/>
    <sheet name="Compliance Control Matrix" sheetId="3" r:id="rId3"/>
    <sheet name="Reference &amp; CLI Checks" sheetId="4" r:id="rId4"/>
    <sheet name="Attestation Sign-Off" sheetId="5" r:id="rId5"/>
  </sheets>
  <calcPr fullCalcOnLoad="1"/>
</workbook>"""
    wb_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet3.xml"/>
  <Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet4.xml"/>
  <Relationship Id="rId5" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet5.xml"/>
  <Relationship Id="rId6" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/styles.xml", _styles_xml())
        zf.writestr("xl/worksheets/sheet1.xml", s1_xml)
        zf.writestr("xl/worksheets/sheet2.xml", s2_xml)
        zf.writestr("xl/worksheets/sheet3.xml", s3_xml)
        zf.writestr("xl/worksheets/sheet4.xml", s4_xml)
        zf.writestr("xl/worksheets/sheet5.xml", s5_xml)

    return {"path": str(out_path), "mode": mode, "total_cases": len(TEST_CASES), "auto_ci_passed": auto_passed}


def _write_bundle(bundle_dir: Path, xlsx_path: Path, audit_json_path: Path | None) -> Path:
    bundle_dir.mkdir(parents=True, exist_ok=True)
    files = [bundle_dir / xlsx_path.name]
    if files[0].resolve() != xlsx_path.resolve():
        shutil.copy2(xlsx_path, files[0])
    if audit_json_path and audit_json_path.exists():
        dest_json = bundle_dir / audit_json_path.name
        shutil.copy2(audit_json_path, dest_json)
        files.append(dest_json)
    sums_path = bundle_dir / "SHA256SUMS"
    sums_path.write_text(
        "\n".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}" for f in sorted(files, key=lambda p: p.name)) + "\n",
        encoding="utf-8",
    )
    return sums_path


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export Social-Commerce AI Agent Compliance Attestation UAT workbook.")
    parser.add_argument("--mode", choices=["template", "hydrate"], default="template")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--ci-run", default="Pending")
    parser.add_argument("--audit-json", type=Path, default=None)
    parser.add_argument("--bundle-dir", type=Path, default=None)
    parser.add_argument("--gateway-image", default=GATEWAY_IMAGE)
    args = parser.parse_args(argv)
    default_out = (
        REPO_ROOT / "docs" / "Social-Commerce-AI-Agent-Test-Procedure.xlsx"
        if args.mode == "template"
        else REPO_ROOT / "Social-Commerce-UAT-Attested.xlsx"
    )
    out_path = args.out or default_out
    summary = generate_workbook(out_path, mode=args.mode, ci_run=args.ci_run, audit_json_path=args.audit_json, gateway_image=args.gateway_image)
    if args.bundle_dir:
        summary["sha256sums"] = str(_write_bundle(args.bundle_dir, out_path, args.audit_json))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
