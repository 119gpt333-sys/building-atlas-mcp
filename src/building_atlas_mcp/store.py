"""User-owned SQLite snapshot and investigation storage (no legal decisions)."""
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid


class ConflictError(ValueError):
    """An investigation has changed since the caller read it."""


class NotFoundError(ValueError):
    """The requested local record does not exist."""


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "atlas.sqlite3"
        connection = self._connect()
        try:
            with connection:
                connection.execute('''CREATE TABLE IF NOT EXISTS snapshots (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT NOT NULL UNIQUE, digest TEXT NOT NULL UNIQUE,
                    bundle TEXT NOT NULL, summary TEXT NOT NULL)''')
                connection.execute('''CREATE TABLE IF NOT EXISTS cases (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,
                    snapshot_id TEXT NOT NULL REFERENCES snapshots(id), body TEXT NOT NULL)''')
                connection.execute('''CREATE TABLE IF NOT EXISTS audit (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL REFERENCES cases(id),
                    body TEXT NOT NULL)''')
        finally:
            connection.close()

    def import_fire_pack(self, pack):
        from .fire import validate_pack
        if not isinstance(pack,dict) or not isinstance(pack.get('snapshot_id'),str):
            raise ValueError('Fire pack snapshot_id required')
        snapshot = self.get_snapshot(pack['snapshot_id'])
        pack = validate_pack(pack,snapshot,pack['snapshot_id'])
        if pack['source_sha256'] != snapshot['source_sha256'] or pack['building_pk'] not in self._building_pks(snapshot):
            raise ValueError('Fire pack source/PK mismatch')
        c = self._connect()
        try:
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fire_packs'").fetchone():
                backup_path = self.root / ('atlas.pre-fire-'+uuid.uuid4().hex+'.sqlite3')
                backup = sqlite3.connect(backup_path)
                try:
                    c.backup(backup)
                finally:
                    backup.close()
            with c:
                c.execute('BEGIN IMMEDIATE')
                c.execute('CREATE TABLE IF NOT EXISTS fire_packs (snapshot_id TEXT NOT NULL REFERENCES snapshots(id), building_pk TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(snapshot_id,building_pk,revision))')
                previous = c.execute('SELECT MAX(revision) FROM fire_packs WHERE snapshot_id=? AND building_pk=?', (pack['snapshot_id'],pack['building_pk'])).fetchone()[0] or 0
                if type(pack['revision']) is not int or pack['revision'] != previous + 1:
                    raise ConflictError('Fire pack revision conflict')
                c.execute('INSERT INTO fire_packs VALUES(?,?,?,?)', (pack['snapshot_id'],pack['building_pk'],pack['revision'],self._json(pack)))
            return json.loads(self._json(pack))
        finally:
            c.close()

    def get_fire_pack(self, snapshot_id, building_pk):
        c = self._connect()
        try:
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fire_packs'").fetchone():
                return None
            row = c.execute('SELECT body FROM fire_packs WHERE snapshot_id=? AND building_pk=? ORDER BY revision DESC LIMIT 1',(snapshot_id,building_pk)).fetchone()
            return json.loads(row[0]) if row else None
        finally:
            c.close()

    @staticmethod
    def _now(connection):
        return connection.execute("SELECT strftime('%Y-%m-%dT%H:%M:%fZ','now')").fetchone()[0]

    def create_case(self, snapshot_id: str, building_pk: str, title: str, checks: list[dict]) -> dict:
        if not isinstance(title, str) or not title.strip() or len(title) > 500:
            raise ValueError("title must contain 1 to 500 characters")
        if not isinstance(checks, list) or len(checks) > 500:
            raise ValueError("checks must be a list of at most 500 items")
        ids = []
        for item in checks:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
                raise ValueError("Each check requires a nonempty string id")
            ids.append(item["id"])
        if len(set(ids)) != len(ids):
            raise ValueError("Check ids must be unique")
        snapshot = self.get_snapshot(snapshot_id)
        if building_pk not in self._building_pks(snapshot):
            raise NotFoundError("Building not found in snapshot")
        normalized = json.loads(self._json(checks))
        for item in normalized:
            item.update(reviewed=False, installation="unknown", performance="unknown", note="")
        connection = self._connect()
        try:
            with connection:
                now = self._now(connection)
                case_id = str(uuid.uuid4())
                case = {"id": case_id, "case_id": case_id, "snapshot_id": snapshot_id,
                        "building_pk": building_pk, "title": title, "revision": 0,
                        "created_at": now, "updated_at": now, "checks": normalized}
                connection.execute("INSERT INTO cases(id,snapshot_id,body) VALUES(?,?,?)",
                                   (case_id, snapshot_id, self._json(case)))
                event = {"operation": "create_case", "timestamp": now, "revision": 0}
                connection.execute("INSERT INTO audit(case_id,body) VALUES(?,?)", (case_id, self._json(event)))
                case["history"] = [event]
                return case
        finally:
            connection.close()

    @staticmethod
    def _read_case(connection, case_id):
        row = connection.execute("SELECT body FROM cases WHERE id=?", (case_id,)).fetchone()
        if row is None:
            raise NotFoundError("Case not found")
        case = json.loads(row[0])
        case["history"] = [json.loads(r[0]) for r in connection.execute(
            "SELECT body FROM (SELECT seq,body FROM audit WHERE case_id=? ORDER BY seq DESC LIMIT 100) ORDER BY seq",
            (case_id,))]
        return case

    def get_case(self, case_id: str) -> dict:
        connection = self._connect()
        try:
            with connection:
                connection.execute("BEGIN")
                return self._read_case(connection, case_id)
        finally:
            connection.close()

    def update_check(self, case_id: str, item_id: str, expected_revision: int, patch: dict) -> dict:
        if not isinstance(patch, dict) or not patch or set(patch) - {"reviewed", "installation", "performance", "note"}:
            raise ValueError("Patch must contain only editable check fields")
        if "reviewed" in patch and type(patch["reviewed"]) is not bool:
            raise ValueError("reviewed must be boolean")
        for key, allowed in (("installation", ("unknown", "present", "absent")),
                             ("performance", ("unknown", "not_tested", "normal", "fault"))):
            if key in patch and (not isinstance(patch[key], str) or patch[key] not in allowed):
                raise ValueError("Invalid " + key)
        if "note" in patch and (not isinstance(patch["note"], str) or len(patch["note"]) > 12000):
            raise ValueError("note must be text of at most 12000 characters")
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("expected_revision must be a nonnegative integer")
        connection = self._connect()
        try:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                case = self._read_case(connection, case_id)
                if case["revision"] != expected_revision:
                    raise ConflictError("Case revision conflict; reload before updating")
                item = next((item for item in case["checks"] if item["id"] == item_id), None)
                if item is None:
                    raise NotFoundError("Check item not found")
                before = {key: item[key] for key in patch}
                item.update(patch)
                case["revision"] += 1
                case["updated_at"] = self._now(connection)
                del case["history"]
                connection.execute("UPDATE cases SET body=? WHERE id=?", (self._json(case), case_id))
                event = {"operation": "update_check", "timestamp": case["updated_at"],
                         "revision": case["revision"], "item_id": item_id, "patch": patch, "before": before}
                connection.execute("INSERT INTO audit(case_id,body) VALUES(?,?)", (case_id, self._json(event)))
                return self._read_case(connection, case_id)
        finally:
            connection.close()

    def counts(self) -> dict:
        connection = self._connect()
        try:
            return {"snapshots": connection.execute("SELECT count(*) FROM snapshots").fetchone()[0],
                    "cases": connection.execute("SELECT count(*) FROM cases").fetchone()[0]}
        finally:
            connection.close()

    @staticmethod
    def _validate_limit(limit):
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("limit must be an integer between 1 and 500")

    def list_cases(self, limit: int = 50) -> list[dict]:
        self._validate_limit(limit)
        connection = self._connect()
        try:
            with connection:
                cases = [json.loads(row[0]) for row in connection.execute(
                    "SELECT body FROM cases ORDER BY seq DESC LIMIT ?", (limit,))]
                return [{k: v for k, v in case.items() if k != "checks"} for case in cases]
        finally:
            connection.close()

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.execute("PRAGMA busy_timeout=10000")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    @staticmethod
    def _json(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

    @staticmethod
    def _building_pks(bundle):
        if "sources" in bundle:
            return [row["관리건축물대장PK"] for source in bundle["sources"]
                    if source["type"] == "표제부" for row in source["rows"]]
        return [building["building_pk"] for building in bundle["buildings"]]

    def import_snapshot(self, bundle: dict) -> dict:
        encoded = self._json(bundle)
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        snapshot_id = str(uuid.uuid4())
        summary = {"id": snapshot_id, "snapshot_id": snapshot_id,
                   "source_sha256": bundle["source_sha256"],
                   "address": bundle.get("resolved_address") or bundle.get("address") or bundle.get("input_address", ""),
                   "queried_at": bundle["queried_at"], "building_count": len(self._building_pks(bundle))}
        connection = self._connect()
        try:
            with connection:
                connection.execute("INSERT OR IGNORE INTO snapshots(id,digest,bundle,summary) VALUES(?,?,?,?)",
                                   (snapshot_id, digest, encoded, self._json(summary)))
                row = connection.execute("SELECT summary FROM snapshots WHERE digest=?", (digest,)).fetchone()
                return json.loads(row[0])
        finally:
            connection.close()

    def list_snapshots(self, limit: int = 50) -> list[dict]:
        self._validate_limit(limit)
        connection = self._connect()
        try:
            with connection:
                return [json.loads(row[0]) for row in connection.execute(
                    "SELECT summary FROM snapshots ORDER BY seq DESC LIMIT ?", (limit,))]
        finally:
            connection.close()

    def get_snapshot(self, snapshot_id: str) -> dict:
        connection = self._connect()
        try:
            with connection:
                row = connection.execute("SELECT bundle FROM snapshots WHERE id=?", (snapshot_id,)).fetchone()
                if row is None:
                    raise NotFoundError("Snapshot not found")
                return json.loads(row[0])
        finally:
            connection.close()
