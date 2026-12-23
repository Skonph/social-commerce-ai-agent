"""Thread-safe SQLite store (WAL mode) for sessions, unified customer IDs, CRM, slips, orders, reviews & trace spans."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..schemas.observability import BudgetStatus


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class CommerceSQLiteStore:
    def __init__(self, db_path: str, shop_id: str = "shop_siamglow", shop_name: str = "SiamGlow Studio (สยามโกลว์ สตูดิโอ)", daily_cap_thb: float = 50.0):
        self.db_path = db_path
        self.shop_id = shop_id
        self.shop_name = shop_name
        self.default_daily_cap_thb = daily_cap_thb
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._cipher: Any = None
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._init_schema()
            self._seed_defaults()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                customer_id TEXT NOT NULL,
                active_channel TEXT NOT NULL DEFAULT 'tiktok_dm',
                tiktok_handle TEXT,
                line_user_id TEXT,
                pending_handoff_token TEXT,
                active_sku_id TEXT DEFAULT 'SG-SERUM-50',
                cart_json TEXT NOT NULL DEFAULT '[]',
                hitl_status TEXT NOT NULL DEFAULT 'none',
                hitl_payload_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS handoff_tokens (
                token TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                customer_id TEXT NOT NULL,
                tiktok_handle TEXT NOT NULL,
                cart_json TEXT NOT NULL DEFAULT '[]',
                used INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                channel TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                flex_cards_json TEXT NOT NULL DEFAULT '[]',
                citations_json TEXT NOT NULL DEFAULT '[]',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                customer_id TEXT NOT NULL,
                sku_summary TEXT NOT NULL,
                total_thb TEXT NOT NULL,
                status TEXT NOT NULL,
                courier TEXT,
                tracking_no TEXT,
                tracking_stage TEXT,
                delivered_days_ago INTEGER,
                voucher_code TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS crm_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                customer_id TEXT NOT NULL,
                order_id TEXT NOT NULL,
                rehydrated_data_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS verified_slips (
                trans_ref TEXT PRIMARY KEY,
                order_id TEXT NOT NULL,
                customer_id TEXT NOT NULL,
                amount_thb TEXT NOT NULL,
                bank_name TEXT NOT NULL,
                receiver_name TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS return_cases (
                case_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                order_id TEXT NOT NULL,
                reason TEXT NOT NULL,
                photo_attached INTEGER NOT NULL DEFAULT 0,
                photo_ref TEXT,
                within_window INTEGER NOT NULL,
                status TEXT NOT NULL,
                owner_note TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reviews (
                review_id TEXT PRIMARY KEY,
                sku_id TEXT NOT NULL,
                buyer_label TEXT NOT NULL,
                verified_purchase INTEGER NOT NULL DEFAULT 1,
                rating INTEGER NOT NULL,
                skin_type TEXT,
                height_cm INTEGER,
                weight_kg INTEGER,
                durability_weeks INTEGER,
                sentiment TEXT NOT NULL,
                quote_th TEXT NOT NULL,
                quote_en TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS pdpa_diffs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                turn_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS trace_spans (
                span_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                trace_id TEXT NOT NULL,
                parent_span_id TEXT,
                name TEXT NOT NULL,
                status TEXT NOT NULL,
                start_ms REAL NOT NULL,
                duration_ms REAL NOT NULL,
                attributes_json TEXT NOT NULL,
                citations_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS shop_budget (
                shop_id TEXT PRIMARY KEY,
                shop_name TEXT NOT NULL,
                daily_cap_thb REAL NOT NULL,
                spent_today_thb REAL NOT NULL DEFAULT 0.0,
                turns_count INTEGER NOT NULL DEFAULT 0,
                degraded_turns_count INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS pii_vault_entries (
                session_id TEXT PRIMARY KEY,
                ciphertext TEXT NOT NULL,
                key_id TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS processed_webhook_events (
                event_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def _seed_defaults(self) -> None:
        now = utc_now_iso()
        cur = self._conn.execute("SELECT 1 FROM shop_budget WHERE shop_id = ?", (self.shop_id,))
        if not cur.fetchone():
            self._conn.execute(
                """
                INSERT INTO shop_budget (shop_id, shop_name, daily_cap_thb, spent_today_thb, turns_count, degraded_turns_count, updated_at)
                VALUES (?, ?, ?, 0.0, 0, 0, ?)
                """,
                (self.shop_id, self.shop_name, self.default_daily_cap_thb, now),
            )
        self._seed_demo_orders("cust_demo_nook", reset=False)
        self._seed_demo_reviews()
        self._conn.commit()

    def _seed_demo_orders(self, customer_id: str, reset: bool = False) -> None:
        now = utc_now_iso()
        demo_orders = [
            ("ORD-SG-1001", customer_id, "SiamGlow Hydra-Barrier Serum 50ml x1", "990.00", "AWAITING_PAYMENT", "Flash Express", None, "Pending Bank Slip Verification", None, None),
            ("ORD-SG-1002", customer_id, "SiamGlow Serum + Silky UV Duo Set", "1300.00", "IN_TRANSIT", "Flash Express", "TH0123456789A", "In transit at Bang Phli Sorting Hub", None, None),
            ("ORD-SG-1003", customer_id, "SiamGlow Hydra-Barrier Serum 50ml x1", "990.00", "DELIVERED", "Kerry Express", "KEX987654321", "Delivered 2 days ago (Within 7-day return window)", 2, None),
            ("ORD-SG-1004", customer_id, "SiamGlow UV Cooling Linen Overshirt (L)", "890.00", "DELIVERED", "Kerry Express", "KEX555000111", "Delivered 15 days ago (Outside 7-day return window)", 15, None),
        ]
        if reset:
            self._conn.execute("DELETE FROM verified_slips WHERE order_id IN ('ORD-SG-1001', 'ORD-SG-1002', 'ORD-SG-1003', 'ORD-SG-1004')")
            self._conn.execute("DELETE FROM return_cases WHERE order_id IN ('ORD-SG-1001', 'ORD-SG-1002', 'ORD-SG-1003', 'ORD-SG-1004')")
            for row in demo_orders:
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO orders (order_id, customer_id, sku_summary, total_thb, status, courier, tracking_no, tracking_stage, delivered_days_ago, voucher_code, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*row, now),
                )
        else:
            for row in demo_orders:
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO orders (order_id, customer_id, sku_summary, total_thb, status, courier, tracking_no, tracking_stage, delivered_days_ago, voucher_code, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*row, now),
                )

    def _seed_demo_reviews(self) -> None:
        cur = self._conn.execute("SELECT COUNT(*) FROM reviews")
        if cur.fetchone()[0] > 0:
            return
        now = utc_now_iso()
        rows = [
            ("REV-001", "SG-SERUM-50", "คุณมิ้นท์ @mint.bkk", 1, 5, "combination", 162, 52, 10, "positive", "ขวด 50ml ใช้เช้า-เย็นครบ 3 เดือนยังไม่หมด คุ้มกว่ายี่ห้อเดิมเยอะเลยค่ะ หน้าชุ่มชื้นไม่มัน", "50ml bottle lasted over 3 months AM/PM; way better value per use than my old serum."),
            ("REV-002", "SG-SERUM-50", "คุณต้น @ton_cnx", 1, 5, "sensitive", 174, 68, 8, "positive", "ผิวแพ้ง่ายใช้รอด ไม่มีน้ำหอม รอยแดงจางลงใน 2 สัปดาห์", "Safe for sensitive skin, fragrance-free; redness calmed within 2 weeks."),
            ("REV-003", "SG-SERUM-50", "คุณโบว์ @bow_kkc", 1, 4, "oily", 158, 49, 9, "positive", "ซึมไวดีมาก แต่ถ้าผิวมันมากตอนกลางวันใช้แค่ 2 หยดพอนะคะ จะได้ไม่เหนอะ", "Absorbs fast, though very oily skin should use just 2 drops in daytime."),
            ("REV-004", "SG-SERUM-50", "คุณเจ @jay_ryg", 1, 5, "dry", 178, 72, 11, "positive", "เทียบกับขวด 15ml แบรนด์ X ที่เคยซื้อ อันนี้ถูกกว่าเกือบเท่าตัวเมื่อคิดต่อครั้งที่ใช้", "Compared to Brand X 15ml I used to buy, this costs almost half per application."),
            ("REV-005", "SG-SERUM-30", "คุณฝ้าย @fai_skh", 1, 5, "normal", 160, 50, 6, "positive", "ขนาด 30ml พกขึ้นเครื่องสะดวก ใช้ได้ประมาณ 60 ครั้งตามที่แจ้งจริง", "30ml is travel-friendly and truly gives ~60 applications."),
            ("REV-006", "SG-SERUM-30", "คุณพีท @pete_bkk", 1, 4, "dry", 171, 65, 5, "neutral", "ขวด 30ml ใช้ดีแต่หมดเร็วกว่าที่คิด ถ้าใช้ประจำแนะนำขวด 50ml คุ้มกว่า", "Good formula, though regular users should upgrade to 50ml for lower cost/ml."),
            ("REV-007", "SG-UV-40", "คุณแนท @nat_pty", 1, 5, "oily", 165, 54, 7, "positive", "กันแดดเนื้อซิลกี้ไม่เป็นคราบขาว แต่งหน้าทับง่ายมากในอากาศร้อนไทย", "Silky finish with zero white cast even in Bangkok humidity."),
            ("REV-008", "SG-UV-40", "คุณเบล @bell_hd", 1, 4, "combination", 161, 51, 7, "positive", "คุมมันดี 6-7 ชม. แต่มีส่วนผสม niacinamide 0.5% คนแพ้ตัวนี้ควรเทสต์ก่อน", "Controls oil well; note it has 0.5% niacinamide so niacinamide-sensitive folks should patch test."),
            ("REV-009", "SG-LINEN-UV", "คุณเอก @ake_bkk", 1, 5, "normal", 178, 76, 16, "positive", "สูง 178 หนัก 76 ใส่ XL พอดีไหล่ ซักมา 12 รอบสียังไม่ซีด กันแดดขับมอเตอร์ไซค์ดีมาก", "178cm/76kg XL fits shoulders cleanly; held shape after 12 washes."),
            ("REV-010", "SG-LINEN-UV", "คุณแพร @pear_cnx", 1, 5, "sensitive", 164, 53, 14, "positive", "ใส่ M แบบโอเวอร์ไซส์ ระบายอากาศดี ผ้าลินินทอแน่นไม่คันผิว", "Size M fits relaxed, breathable dense linen weave with zero skin itch."),
            ("REV-011", "SG-LINEN-UV", "คุณภูมิ @poom_pkt", 1, 4, "normal", 173, 71, 12, "positive", "สูง 173 หนัก 71 ชอบทรงหลวมแนะนำ L ถ้าชอบพอดีตัวเอา M ได้ครับ", "At 173cm/71kg, pick L for relaxed drape or M for tailored fit."),
            ("REV-012", "SG-SERUM-50", "คุณกิ๊ฟ @gift_nb", 1, 5, "sensitive", 159, 48, 10, "positive", "ส่งไว แพ็คบับเบิ้ลหนาแน่น เช็คสลิปยืนยันใน LINE ทันที", "Fast shipping, sturdy bubble wrap, instant LINE slip confirmation."),
        ]
        for row in rows:
            self._conn.execute(
                """
                INSERT INTO reviews (review_id, sku_id, buyer_label, verified_purchase, rating, skin_type, height_cm, weight_kg, durability_weeks, sentiment, quote_th, quote_en, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*row, now),
            )

    def create_session(
        self,
        session_id: Optional[str] = None,
        customer_id: Optional[str] = None,
        channel: str = "tiktok_dm",
        tiktok_handle: str = "@nook_bkk",
        reset_orders: bool = True,
    ) -> Dict[str, Any]:
        with self._lock:
            sid = session_id or f"sess_{uuid.uuid4().hex[:10]}"
            cid = customer_id or "cust_demo_nook"
            now = utc_now_iso()
            if reset_orders:
                self._seed_demo_orders(cid, reset=True)
            self._conn.execute(
                """
                INSERT OR REPLACE INTO sessions (session_id, customer_id, active_channel, tiktok_handle, line_user_id, pending_handoff_token, active_sku_id, cart_json, hitl_status, hitl_payload_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, NULL, 'SG-SERUM-50', '[{"sku_id": "SG-SERUM-50", "quantity": 1}]', 'none', '{}', ?, ?)
                """,
                (sid, cid, channel, tiktok_handle, None, now, now),
            )
            self._conn.commit()
            return self.get_session(sid)  # type: ignore[return-value]

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
            if not row:
                return None
            data = dict(row)
            data["cart"] = json.loads(data.pop("cart_json") or "[]")
            data["hitl_payload"] = json.loads(data.pop("hitl_payload_json") or "{}")
            return data

    def ensure_session(self, session_id: Optional[str], channel: str = "tiktok_dm", tiktok_handle: Optional[str] = None, line_user_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            if session_id:
                existing = self.get_session(session_id)
                if existing:
                    updates = []
                    params: List[Any] = []
                    if channel:
                        updates.append("active_channel = ?")
                        params.append(channel)
                    if tiktok_handle and not existing.get("tiktok_handle"):
                        updates.append("tiktok_handle = ?")
                        params.append(tiktok_handle)
                    if line_user_id and not existing.get("line_user_id"):
                        updates.append("line_user_id = ?")
                        params.append(line_user_id)
                    if updates:
                        updates.append("updated_at = ?")
                        params.append(utc_now_iso())
                        params.append(session_id)
                        self._conn.execute(f"UPDATE sessions SET {', '.join(updates)} WHERE session_id = ?", params)  # nosec B608
                        self._conn.commit()
                    return self.get_session(session_id)  # type: ignore[return-value]
            created = self.create_session(session_id=session_id, channel=channel, tiktok_handle=tiktok_handle or "@nook_bkk", reset_orders=False)
            if line_user_id:
                self._conn.execute("UPDATE sessions SET line_user_id = ? WHERE session_id = ?", (line_user_id, created["session_id"]))
                self._conn.commit()
                return self.get_session(created["session_id"])  # type: ignore[return-value]
            return created

    def create_handoff_token(self, session_id: str) -> str:
        with self._lock:
            sess = self.get_session(session_id)
            if not sess:
                raise ValueError(f"Unknown session {session_id}")
            if sess.get("pending_handoff_token"):
                return str(sess["pending_handoff_token"])
            token = f"HO-{uuid.uuid4().hex[:8].upper()}"
            now = utc_now_iso()
            self._conn.execute(
                """
                INSERT INTO handoff_tokens (token, session_id, customer_id, tiktok_handle, cart_json, used, created_at)
                VALUES (?, ?, ?, ?, ?, 0, ?)
                """,
                (token, session_id, sess["customer_id"], sess.get("tiktok_handle") or "@nook_bkk", json.dumps(sess["cart"]), now),
            )
            self._conn.execute(
                "UPDATE sessions SET pending_handoff_token = ?, updated_at = ? WHERE session_id = ?",
                (token, now, session_id),
            )
            self._conn.commit()
            return token

    def execute_handoff(self, session_id: str, handoff_token: str, line_user_id: str) -> Dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM handoff_tokens WHERE token = ?", (handoff_token,)).fetchone()
            if not row:
                raise ValueError("Invalid handoff_token")
            target_sid = row["session_id"] if session_id == row["session_id"] or not session_id else session_id
            now = utc_now_iso()
            self._conn.execute("UPDATE handoff_tokens SET used = 1 WHERE token = ?", (handoff_token,))
            self._conn.execute(
                """
                UPDATE sessions SET active_channel = 'line_oa', line_user_id = ?, customer_id = ?, cart_json = ?, updated_at = ?
                WHERE session_id = ?
                """,
                (line_user_id, row["customer_id"], row["cart_json"], now, target_sid),
            )
            self._conn.commit()
            return self.get_session(target_sid)  # type: ignore[return-value]

    def update_session_fields(self, session_id: str, **fields: Any) -> None:
        if not fields:
            return
        with self._lock:
            allowed = {"active_channel", "tiktok_handle", "line_user_id", "active_sku_id", "hitl_status"}
            clauses = []
            params: List[Any] = []
            for k, v in fields.items():
                if k == "cart":
                    clauses.append("cart_json = ?")
                    params.append(json.dumps(v))
                elif k == "hitl_payload":
                    clauses.append("hitl_payload_json = ?")
                    params.append(json.dumps(v))
                elif k in allowed:
                    clauses.append(f"{k} = ?")
                    params.append(v)
            if not clauses:
                return
            clauses.append("updated_at = ?")
            params.append(utc_now_iso())
            params.append(session_id)
            self._conn.execute(f"UPDATE sessions SET {', '.join(clauses)} WHERE session_id = ?", params)  # nosec B608
            self._conn.commit()

    def append_message(
        self,
        session_id: str,
        channel: str,
        role: str,
        content: str,
        flex_cards: Optional[List[Dict[str, Any]]] = None,
        citations: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            now = utc_now_iso()
            cur = self._conn.execute(
                """
                INSERT INTO chat_messages (session_id, channel, role, content, flex_cards_json, citations_json, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    channel,
                    role,
                    content,
                    json.dumps(flex_cards or [], ensure_ascii=False),
                    json.dumps(citations or []),
                    json.dumps(metadata or {}, ensure_ascii=False),
                    now,
                ),
            )
            self._conn.commit()
            return {
                "id": cur.lastrowid,
                "session_id": session_id,
                "channel": channel,
                "role": role,
                "content": content,
                "flex_cards": flex_cards or [],
                "citations": citations or [],
                "metadata": metadata or {},
                "created_at": now,
            }

    def list_messages(self, session_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["flex_cards"] = json.loads(d.pop("flex_cards_json") or "[]")
                d["citations"] = json.loads(d.pop("citations_json") or "[]")
                d["metadata"] = json.loads(d.pop("metadata_json") or "{}")
                out.append(d)
            return out

    def get_order(self, order_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            return dict(row) if row else None

    def list_orders(self, customer_id: str = "cust_demo_nook") -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM orders WHERE customer_id = ? ORDER BY order_id ASC", (customer_id,)).fetchall()
            return [dict(r) for r in rows]

    def update_order(self, order_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
        with self._lock:
            allowed = {"status", "courier", "tracking_no", "tracking_stage", "delivered_days_ago", "voucher_code"}
            clauses = [f"{k} = ?" for k in fields if k in allowed]
            params = [fields[k] for k in fields if k in allowed]
            if clauses:
                clauses.append("updated_at = ?")
                params.append(utc_now_iso())
                params.append(order_id)
                self._conn.execute(f"UPDATE orders SET {', '.join(clauses)} WHERE order_id = ?", params)  # nosec B608
                self._conn.commit()
            return self.get_order(order_id)

    def has_slip_ref(self, trans_ref: str) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT 1 FROM verified_slips WHERE trans_ref = ?", (trans_ref,)).fetchone()
            return row is not None

    def record_verified_slip(self, trans_ref: str, order_id: str, customer_id: str, amount_thb: str, bank_name: str, receiver_name: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO verified_slips (trans_ref, order_id, customer_id, amount_thb, bank_name, receiver_name, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (trans_ref, order_id, customer_id, amount_thb, bank_name, receiver_name, utc_now_iso()),
            )
            self._conn.commit()

    def bind_cipher(self, cipher: Any) -> None:
        with self._lock:
            self._cipher = cipher

    def write_crm_record(self, session_id: str, customer_id: str, order_id: str, rehydrated_data: Dict[str, str]) -> int:
        with self._lock:
            raw_json = json.dumps(rehydrated_data, ensure_ascii=False)
            if self._cipher is not None:
                token = self._cipher.encrypt(raw_json.encode("utf-8")).decode("ascii")
                stored_payload = json.dumps({"enc": "fernet", "ciphertext": token})
            else:
                stored_payload = raw_json
            cur = self._conn.execute(
                """
                INSERT INTO crm_records (session_id, customer_id, order_id, rehydrated_data_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, customer_id, order_id, stored_payload, utc_now_iso()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_crm_records(
        self,
        order_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        with self._lock:
            clauses: List[str] = []
            params: List[Any] = []
            if order_id:
                clauses.append("order_id = ?")
                params.append(order_id)
            if session_id:
                clauses.append("session_id = ?")
                params.append(session_id)
            where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = self._conn.execute(
                f"SELECT * FROM crm_records{where} ORDER BY id DESC",  # nosec B608
                params,
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                parsed = json.loads(d.pop("rehydrated_data_json") or "{}")
                if isinstance(parsed, dict) and parsed.get("enc") == "fernet" and "ciphertext" in parsed:
                    if self._cipher is not None:
                        try:
                            dec = self._cipher.decrypt(str(parsed["ciphertext"]).encode("ascii"))
                            parsed = json.loads(dec.decode("utf-8"))
                        except Exception:
                            parsed = {"_encrypted": True}
                    else:
                        parsed = {"_encrypted": True}
                d["rehydrated_data"] = parsed
                out.append(d)
            return out

    def upsert_return_case(self, case_id: str, session_id: str, order_id: str, reason: str, photo_attached: bool, photo_ref: Optional[str], within_window: bool, status: str, owner_note: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            now = utc_now_iso()
            existing = self._conn.execute("SELECT * FROM return_cases WHERE case_id = ?", (case_id,)).fetchone()
            if existing:
                self._conn.execute(
                    """
                    UPDATE return_cases SET photo_attached = ?, photo_ref = COALESCE(?, photo_ref), status = ?, owner_note = COALESCE(?, owner_note), updated_at = ?
                    WHERE case_id = ?
                    """,
                    (int(photo_attached), photo_ref, status, owner_note, now, case_id),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO return_cases (case_id, session_id, order_id, reason, photo_attached, photo_ref, within_window, status, owner_note, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (case_id, session_id, order_id, reason, int(photo_attached), photo_ref, int(within_window), status, owner_note, now, now),
                )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM return_cases WHERE case_id = ?", (case_id,)).fetchone()
            return dict(row)  # type: ignore[arg-type]

    def get_return_case_for_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM return_cases WHERE session_id = ? ORDER BY created_at DESC LIMIT 1", (session_id,)).fetchone()
            return dict(row) if row else None

    def list_reviews(self, sku_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            if sku_id:
                rows = self._conn.execute("SELECT * FROM reviews WHERE sku_id = ? ORDER BY review_id ASC", (sku_id,)).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM reviews ORDER BY review_id ASC").fetchall()
            return [dict(r) for r in rows]

    def add_review(self, sku_id: str, buyer_label: str, rating: int, skin_type: Optional[str], height_cm: Optional[int], weight_kg: Optional[int], quote_th: str, quote_en: str) -> Dict[str, Any]:
        with self._lock:
            cnt = self._conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] + 1
            review_id = f"REV-{cnt:03d}"
            sentiment = "positive" if rating >= 4 else ("neutral" if rating == 3 else "negative")
            now = utc_now_iso()
            self._conn.execute(
                """
                INSERT INTO reviews (review_id, sku_id, buyer_label, verified_purchase, rating, skin_type, height_cm, weight_kg, durability_weeks, sentiment, quote_th, quote_en, created_at)
                VALUES (?, ?, ?, 1, ?, ?, ?, ?, 2, ?, ?, ?, ?)
                """,
                (review_id, sku_id, buyer_label, rating, skin_type, height_cm, weight_kg, sentiment, quote_th, quote_en, now),
            )
            self._conn.commit()
            return {"review_id": review_id, "sku_id": sku_id, "rating": rating, "sentiment": sentiment}

    def record_pdpa_diff(self, session_id: str, turn_id: str, payload: Dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO pdpa_diffs (session_id, turn_id, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (session_id, turn_id, json.dumps(payload, ensure_ascii=False), utc_now_iso()),
            )
            self._conn.commit()

    def list_pdpa_diffs(self, session_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT payload_json FROM pdpa_diffs WHERE session_id = ? ORDER BY id DESC LIMIT 20", (session_id,)).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]

    def record_trace_span(self, session_id: str, span: Dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO trace_spans (span_id, session_id, trace_id, parent_span_id, name, status, start_ms, duration_ms, attributes_json, citations_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    span["span_id"],
                    session_id,
                    span["trace_id"],
                    span.get("parent_span_id"),
                    span["name"],
                    span.get("status", "OK"),
                    float(span["start_ms"]),
                    float(span["duration_ms"]),
                    json.dumps(span.get("attributes", {}), ensure_ascii=False),
                    json.dumps(span.get("citations", [])),
                    utc_now_iso(),
                ),
            )
            self._conn.commit()

    def list_trace_spans(self, session_id: str, limit: int = 80) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM trace_spans WHERE session_id = ? ORDER BY start_ms ASC LIMIT ?",
                (session_id, limit),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["attributes"] = json.loads(d.pop("attributes_json") or "{}")
                d["citations"] = json.loads(d.pop("citations_json") or "[]")
                out.append(d)
            return out

    def get_budget_status(self) -> BudgetStatus:
        with self._lock:
            row = self._conn.execute("SELECT * FROM shop_budget WHERE shop_id = ?", (self.shop_id,)).fetchone()
            cap = float(row["daily_cap_thb"])
            spent = float(row["spent_today_thb"])
            remaining = max(0.0, round(cap - spent, 4))
            util = 100.0 if cap <= 0 else min(100.0, round((spent / cap) * 100.0, 2))
            degraded = cap <= 0 or spent >= cap
            return BudgetStatus(
                shop_id=row["shop_id"],
                shop_name=row["shop_name"],
                daily_cap_thb=round(cap, 2),
                spent_today_thb=round(spent, 4),
                remaining_thb=round(remaining, 4),
                utilization_pct=util,
                degraded=degraded,
                turns_count=int(row["turns_count"]),
                degraded_turns_count=int(row["degraded_turns_count"]),
            )

    def add_budget_spend(self, cost_thb: float, degraded: bool = False) -> BudgetStatus:
        with self._lock:
            self._conn.execute(
                """
                UPDATE shop_budget
                SET spent_today_thb = spent_today_thb + ?,
                    turns_count = turns_count + 1,
                    degraded_turns_count = degraded_turns_count + ?,
                    updated_at = ?
                WHERE shop_id = ?
                """,
                (max(0.0, float(cost_thb)), 1 if degraded else 0, utc_now_iso(), self.shop_id),
            )
            self._conn.commit()
            return self.get_budget_status()

    def update_budget_config(self, daily_cap_thb: Optional[float] = None, reset_spent: bool = False) -> BudgetStatus:
        with self._lock:
            if daily_cap_thb is not None:
                self._conn.execute(
                    "UPDATE shop_budget SET daily_cap_thb = ?, updated_at = ? WHERE shop_id = ?",
                    (max(0.0, float(daily_cap_thb)), utc_now_iso(), self.shop_id),
                )
            if reset_spent:
                self._conn.execute(
                    "UPDATE shop_budget SET spent_today_thb = 0.0, turns_count = 0, degraded_turns_count = 0, updated_at = ? WHERE shop_id = ?",
                    (utc_now_iso(), self.shop_id),
                )
            self._conn.commit()
            return self.get_budget_status()

    def save_pii_vault_entry(self, session_id: str, ciphertext: str, key_id: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO pii_vault_entries (session_id, ciphertext, key_id, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, ciphertext, key_id, utc_now_iso()),
            )
            self._conn.commit()

    def load_pii_vault_entry(self, session_id: str) -> Optional[Dict[str, str]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT session_id, ciphertext, key_id, updated_at FROM pii_vault_entries WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            return dict(row) if row else None

    def delete_pii_vault_entry(self, session_id: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM pii_vault_entries WHERE session_id = ?", (session_id,))
            self._conn.commit()

    def erase_session_pii(self, session_id: str) -> None:
        """PDPA right-to-erasure across vault, CRM, diffs, and message history for a session."""
        with self._lock:
            self._conn.execute("DELETE FROM pii_vault_entries WHERE session_id = ?", (session_id,))
            self._conn.execute("DELETE FROM crm_records WHERE session_id = ?", (session_id,))
            self._conn.execute("DELETE FROM pdpa_diffs WHERE session_id = ?", (session_id,))
            self._conn.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
            self._conn.commit()

    def mark_webhook_event_if_new(self, event_id: str) -> bool:
        """Idempotency guard for LINE webhookEventId redeliveries (SC-F-07)."""
        eid = (event_id or "").strip()
        if not eid:
            return True
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO processed_webhook_events (event_id, created_at) VALUES (?, ?)",
                (eid, utc_now_iso()),
            )
            self._conn.commit()
            return cur.rowcount > 0
