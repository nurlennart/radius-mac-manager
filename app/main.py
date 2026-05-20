import csv
import io
import logging
import os
import secrets

from fastapi import Depends, FastAPI, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles

from database import get_db
from models import (
    MACCreate,
    MACResponse,
    MACUpdate,
    BulkMacList,
    BulkSsidUpdate,
    BulkImportRequest,
    SsidCreate,
    SsidRename,
    _normalize,
)
import oui as oui_db

AUTH_USER = os.getenv("AUTH_USERNAME", "admin")
AUTH_PASS = os.getenv("AUTH_PASSWORD", "changeme")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("radius")

app = FastAPI(title="RADIUS MAC Management", version="1.0.0")
security = HTTPBasic()


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )


def verify(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    ok_user = secrets.compare_digest(credentials.username.encode(), AUTH_USER.encode())
    ok_pass = secrets.compare_digest(credentials.password.encode(), AUTH_PASS.encode())
    if not (ok_user and ok_pass):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


def _fetch_ssids(db, mac: str) -> list[str]:
    db.execute("SELECT ssid FROM mac_ssid WHERE mac = %s ORDER BY ssid", (mac,))
    return [r["ssid"] for r in db.fetchall()]


def _validate_ssids(db, ssids: list[str]) -> None:
    if not ssids:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "At least one SSID must be selected")
    db.execute("SELECT name FROM ssids")
    valid = {r["name"] for r in db.fetchall()}
    unknown = [s for s in ssids if s not in valid]
    if unknown:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown SSIDs: {', '.join(unknown)}")


def _set_mac_ssids(db, mac: str, ssids: list[str]) -> None:
    db.execute("DELETE FROM mac_ssid WHERE mac = %s", (mac,))
    for ssid in ssids:
        db.execute("INSERT INTO mac_ssid (mac, ssid) VALUES (%s, %s)", (mac, ssid))


def _merge_mac_ssids(db, mac: str, new_ssids: list[str]) -> list[str]:
    existing = set(_fetch_ssids(db, mac))
    merged = sorted(existing | set(new_ssids))
    _set_mac_ssids(db, mac, merged)
    return merged


@app.on_event("startup")
async def startup() -> None:
    oui_db.load_oui()


# ── Favicon ───────────────────────────────────────────────────────────────────

@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse("static/favicon.svg", media_type="image/svg+xml")


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/api/health", tags=["System"])
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/me", tags=["System"])
def me(user: str = Depends(verify)) -> dict:
    return {"username": user}


# ── OUI Lookup ────────────────────────────────────────────────────────────────

@app.get("/api/oui/{mac}", tags=["System"])
def get_oui(mac: str, _: str = Depends(verify)) -> dict:
    return {"vendor": oui_db.lookup(mac)}


# ── SSIDs ─────────────────────────────────────────────────────────────────────

@app.get("/api/ssids", tags=["SSIDs"])
def list_ssids(user: str = Depends(verify)) -> list:
    with get_db() as db:
        db.execute("SELECT name, description FROM ssids ORDER BY name")
        return db.fetchall()


@app.post("/api/ssids", status_code=201, tags=["SSIDs"])
def add_ssid(data: SsidCreate, user: str = Depends(verify)) -> dict:
    with get_db() as db:
        db.execute("SELECT 1 FROM ssids WHERE name = %s", (data.name,))
        if db.fetchone():
            raise HTTPException(status.HTTP_409_CONFLICT, "SSID already exists")
        db.execute(
            "INSERT INTO ssids (name, description) VALUES (%s, %s)",
            (data.name, data.description),
        )
    return {"name": data.name, "description": data.description}


@app.patch("/api/ssids/{ssid_name}", tags=["SSIDs"])
def rename_ssid(ssid_name: str, data: SsidRename, user: str = Depends(verify)) -> dict:
    new_name = data.name
    if new_name == ssid_name:
        return {"name": new_name}
    with get_db() as db:
        db.execute("SELECT 1 FROM ssids WHERE name = %s", (ssid_name,))
        if not db.fetchone():
            raise HTTPException(status.HTTP_404_NOT_FOUND, "SSID not found")
        db.execute("SELECT 1 FROM ssids WHERE name = %s", (new_name,))
        if db.fetchone():
            raise HTTPException(status.HTTP_409_CONFLICT, "Name already taken")
        db.execute("UPDATE ssids SET name = %s WHERE name = %s", (new_name, ssid_name))
        db.execute("UPDATE mac_ssid SET ssid = %s WHERE ssid = %s", (new_name, ssid_name))
    return {"name": new_name}


@app.delete("/api/ssids/{ssid_name}", status_code=204, tags=["SSIDs"])
def delete_ssid(ssid_name: str, user: str = Depends(verify)):
    with get_db() as db:
        db.execute("SELECT 1 FROM ssids WHERE name = %s", (ssid_name,))
        if not db.fetchone():
            raise HTTPException(status.HTTP_404_NOT_FOUND, "SSID not found")
        db.execute("DELETE FROM mac_ssid WHERE ssid = %s", (ssid_name,))
        db.execute("DELETE FROM ssids WHERE name = %s", (ssid_name,))
    return Response(status_code=204)


# ── MACs ──────────────────────────────────────────────────────────────────────

@app.get("/api/macs", response_model=list[MACResponse], tags=["MACs"])
def list_macs(user: str = Depends(verify)) -> list:
    with get_db() as db:
        db.execute(
            """
            SELECT r.username AS mac,
                   m.label, m.device_type, m.added_by, m.added_at, m.last_seen, m.comment
            FROM   radcheck r
            LEFT JOIN mac_metadata m ON r.username = m.mac
            WHERE  r.attribute = 'Auth-Type' AND r.op = ':=' AND r.value = 'Accept'
            ORDER BY m.added_at DESC
            """
        )
        rows = db.fetchall()
        result = []
        for r in rows:
            ssids = _fetch_ssids(db, r["mac"])
            result.append({**r, "ssids": ssids, "vendor": oui_db.lookup(r["mac"])})
    return result


@app.post("/api/macs", response_model=MACResponse, tags=["MACs"])
def add_mac(data: MACCreate, response: Response, user: str = Depends(verify)) -> dict:
    mac = data.mac
    with get_db() as db:
        _validate_ssids(db, data.ssids)

        db.execute("SELECT 1 FROM radcheck WHERE username = %s", (mac,))
        exists = db.fetchone() is not None

        if exists:
            # MAC already registered — just merge the SSIDs
            merged = _merge_mac_ssids(db, mac, data.ssids)
            db.execute(
                "INSERT INTO audit_log (action, mac, performed_by, details) VALUES ('UPDATE', %s, %s, %s)",
                (mac, user, f"SSIDs merged: {', '.join(data.ssids)}"),
            )
            db.execute(
                "SELECT mac, label, device_type, added_by, added_at, last_seen, comment FROM mac_metadata WHERE mac = %s",
                (mac,),
            )
            row = db.fetchone()
            response.status_code = status.HTTP_200_OK
            return {**row, "ssids": merged}

        db.execute(
            "INSERT INTO radcheck (username, attribute, op, value) VALUES (%s, 'Auth-Type', ':=', 'Accept')",
            (mac,),
        )
        db.execute(
            "INSERT INTO mac_metadata (mac, label, device_type, added_by, comment) VALUES (%s, %s, %s, %s, %s)",
            (mac, data.label, data.device_type, user, data.comment),
        )
        _set_mac_ssids(db, mac, data.ssids)
        db.execute(
            "INSERT INTO audit_log (action, mac, performed_by, details) VALUES ('ADD', %s, %s, %s)",
            (mac, user, f"Label: {data.label}, SSIDs: {', '.join(data.ssids)}"),
        )
        db.execute("SELECT added_at FROM mac_metadata WHERE mac = %s", (mac,))
        added_at = db.fetchone()["added_at"]

    response.status_code = status.HTTP_201_CREATED
    return {
        "mac": mac,
        "label": data.label,
        "device_type": data.device_type,
        "added_by": user,
        "added_at": added_at,
        "comment": data.comment,
        "ssids": data.ssids,
    }


@app.get("/api/macs/{mac}", response_model=MACResponse, tags=["MACs"])
def get_mac(mac: str, user: str = Depends(verify)) -> dict:
    try:
        mac = _normalize(mac)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))

    with get_db() as db:
        db.execute(
            """
            SELECT r.username AS mac,
                   m.label, m.device_type, m.added_by, m.added_at, m.last_seen, m.comment
            FROM   radcheck r
            LEFT JOIN mac_metadata m ON r.username = m.mac
            WHERE  r.username = %s AND r.attribute = 'Auth-Type'
            """,
            (mac,),
        )
        row = db.fetchone()
        if not row:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "MAC address not found")
        ssids = _fetch_ssids(db, mac)

    return {**row, "ssids": ssids}


@app.put("/api/macs/{mac}", response_model=MACResponse, tags=["MACs"])
def update_mac(mac: str, data: MACUpdate, user: str = Depends(verify)) -> dict:
    try:
        mac = _normalize(mac)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))

    with get_db() as db:
        db.execute("SELECT 1 FROM mac_metadata WHERE mac = %s", (mac,))
        if not db.fetchone():
            raise HTTPException(status.HTTP_404_NOT_FOUND, "MAC address not found")

        if data.ssids is not None:
            _validate_ssids(db, data.ssids)

        db.execute(
            "UPDATE mac_metadata SET label = %s, device_type = %s, comment = %s WHERE mac = %s",
            (data.label, data.device_type, data.comment, mac),
        )
        if data.ssids is not None:
            _set_mac_ssids(db, mac, data.ssids)

        db.execute(
            "INSERT INTO audit_log (action, mac, performed_by, details) VALUES ('UPDATE', %s, %s, %s)",
            (mac, user, f"Label: {data.label}"),
        )
        db.execute(
            "SELECT mac, label, device_type, added_by, added_at, last_seen, comment FROM mac_metadata WHERE mac = %s",
            (mac,),
        )
        row = db.fetchone()
        ssids = _fetch_ssids(db, mac)

    return {**row, "ssids": ssids}


@app.post("/api/macs/bulk-delete", tags=["MACs"])
def bulk_delete_macs(data: BulkMacList, user: str = Depends(verify)) -> dict:
    deleted = 0
    with get_db() as db:
        for raw in data.macs:
            try:
                mac = _normalize(raw)
            except ValueError:
                continue
            db.execute("SELECT 1 FROM radcheck WHERE username = %s", (mac,))
            if not db.fetchone():
                continue
            db.execute("DELETE FROM mac_ssid WHERE mac = %s", (mac,))
            db.execute("DELETE FROM radcheck WHERE username = %s", (mac,))
            db.execute("DELETE FROM mac_metadata WHERE mac = %s", (mac,))
            db.execute(
                "INSERT INTO audit_log (action, mac, performed_by, details) VALUES ('DELETE', %s, %s, 'Bulk delete')",
                (mac, user),
            )
            deleted += 1
    logger.info("Bulk deleted %d MAC(s) by %s", deleted, user)
    return {"deleted": deleted}


@app.post("/api/macs/bulk-ssids", tags=["MACs"])
def bulk_update_ssids(data: BulkSsidUpdate, user: str = Depends(verify)) -> dict:
    with get_db() as db:
        _validate_ssids(db, data.ssids)
        updated = 0
        for raw in data.macs:
            try:
                mac = _normalize(raw)
            except ValueError:
                continue
            db.execute("SELECT 1 FROM radcheck WHERE username = %s", (mac,))
            if not db.fetchone():
                continue
            _set_mac_ssids(db, mac, data.ssids)
            db.execute(
                "INSERT INTO audit_log (action, mac, performed_by, details) VALUES ('UPDATE', %s, %s, %s)",
                (mac, user, f"Bulk SSID update: {', '.join(data.ssids)}"),
            )
            updated += 1
    logger.info("Bulk SSID update for %d MAC(s) by %s", updated, user)
    return {"updated": updated}


@app.delete("/api/macs/{mac}", status_code=204, tags=["MACs"])
def delete_mac(mac: str, user: str = Depends(verify)) -> Response:
    try:
        mac = _normalize(mac)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))

    with get_db() as db:
        db.execute("SELECT 1 FROM radcheck WHERE username = %s", (mac,))
        if not db.fetchone():
            raise HTTPException(status.HTTP_404_NOT_FOUND, "MAC address not found")

        db.execute("DELETE FROM mac_ssid WHERE mac = %s", (mac,))
        db.execute("DELETE FROM radcheck WHERE username = %s", (mac,))
        db.execute("DELETE FROM mac_metadata WHERE mac = %s", (mac,))
        db.execute(
            "INSERT INTO audit_log (action, mac, performed_by, details) VALUES ('DELETE', %s, %s, 'Manual delete')",
            (mac, user),
        )

    return Response(status_code=204)


# ── Bulk Text Import ──────────────────────────────────────────────────────────

@app.post("/api/import/bulk", tags=["System"])
def import_bulk(data: BulkImportRequest, user: str = Depends(verify)) -> dict:
    added, updated, errors = 0, 0, []

    with get_db() as db:
        db.execute("SELECT name FROM ssids")
        all_ssids = [r["name"] for r in db.fetchall()]
        target_ssids = data.ssids if data.ssids else all_ssids

        for i, raw_line in enumerate(data.text.splitlines(), start=1):
            parts = raw_line.strip().split(None, 1)
            if not parts:
                continue
            raw_mac = parts[0]
            label = parts[1].strip() if len(parts) > 1 else None

            try:
                mac = _normalize(raw_mac)
            except ValueError:
                errors.append(f"Line {i}: invalid MAC '{raw_mac}'")
                continue

            db.execute("SELECT 1 FROM radcheck WHERE username = %s", (mac,))
            if db.fetchone():
                merged = _merge_mac_ssids(db, mac, target_ssids)
                db.execute(
                    "INSERT INTO audit_log (action, mac, performed_by, details) VALUES ('UPDATE', %s, %s, %s)",
                    (mac, user, f"Bulk import SSIDs merged: {', '.join(merged)}"),
                )
                updated += 1
                continue

            db.execute(
                "INSERT INTO radcheck (username, attribute, op, value) VALUES (%s, 'Auth-Type', ':=', 'Accept')",
                (mac,),
            )
            db.execute(
                "INSERT INTO mac_metadata (mac, label, device_type, added_by, comment) VALUES (%s, %s, NULL, %s, NULL)",
                (mac, label or mac, user),
            )
            _set_mac_ssids(db, mac, target_ssids)
            db.execute(
                "INSERT INTO audit_log (action, mac, performed_by, details) VALUES ('ADD', %s, %s, %s)",
                (mac, user, f"Bulk import, Label: {label or mac}"),
            )
            added += 1

    logger.info("Bulk import by %s: %d added, %d updated, %d errors", user, added, updated, len(errors))
    return {"added": added, "updated": updated, "errors": errors}


# ── Audit Log ─────────────────────────────────────────────────────────────────

@app.get("/api/audit", tags=["System"])
def get_audit(user: str = Depends(verify)) -> list:
    with get_db() as db:
        db.execute("SELECT * FROM audit_log ORDER BY timestamp DESC LIMIT 200")
        return db.fetchall()


# ── Export ────────────────────────────────────────────────────────────────────

@app.get("/api/export/csv", tags=["System"])
def export_csv(user: str = Depends(verify)) -> StreamingResponse:
    with get_db() as db:
        db.execute(
            """
            SELECT r.username AS mac,
                   m.label, m.device_type, m.added_by, m.added_at, m.last_seen, m.comment
            FROM   radcheck r
            LEFT JOIN mac_metadata m ON r.username = m.mac
            WHERE  r.attribute = 'Auth-Type' AND r.op = ':=' AND r.value = 'Accept'
            ORDER BY m.added_at DESC
            """
        )
        rows = db.fetchall()
        mac_ssids = {}
        for r in rows:
            mac_ssids[r["mac"]] = ", ".join(_fetch_ssids(db, r["mac"]))

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["MAC", "Label", "Device Type", "SSIDs", "Added By", "Date", "Comment"])
    for r in rows:
        writer.writerow([r["mac"], r["label"], r["device_type"], mac_ssids.get(r["mac"], ""),
                         r["added_by"], r["added_at"], r["comment"]])

    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8-sig")),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=mac-addresses.csv"},
    )


# ── Bulk Import CSV ───────────────────────────────────────────────────────────

@app.post("/api/import/csv", tags=["System"])
async def import_csv(file: UploadFile, user: str = Depends(verify)) -> dict:
    content = await file.read()
    text = content.decode("utf-8-sig").strip()
    reader = csv.DictReader(io.StringIO(text))

    added, updated, errors = 0, 0, []

    with get_db() as db:
        db.execute("SELECT name FROM ssids")
        all_ssids = [r["name"] for r in db.fetchall()]

        for i, row in enumerate(reader, start=2):
            raw_mac = (row.get("MAC") or row.get("mac") or "").strip()
            label = (row.get("Label") or row.get("label") or "").strip() or raw_mac
            device_type = (row.get("Device Type") or row.get("device_type") or "").strip() or None
            comment = (row.get("Comment") or row.get("comment") or "").strip() or None

            try:
                mac = _normalize(raw_mac)
            except ValueError:
                errors.append(f"Line {i}: invalid MAC '{raw_mac}'")
                continue

            db.execute("SELECT 1 FROM radcheck WHERE username = %s", (mac,))
            if db.fetchone():
                _merge_mac_ssids(db, mac, all_ssids)
                db.execute(
                    "INSERT INTO audit_log (action, mac, performed_by, details) VALUES ('UPDATE', %s, %s, 'CSV import SSIDs merged')",
                    (mac, user),
                )
                updated += 1
                continue

            db.execute(
                "INSERT INTO radcheck (username, attribute, op, value) VALUES (%s, 'Auth-Type', ':=', 'Accept')",
                (mac,),
            )
            db.execute(
                "INSERT INTO mac_metadata (mac, label, device_type, added_by, comment) VALUES (%s, %s, %s, %s, %s)",
                (mac, label, device_type, user, comment),
            )
            _set_mac_ssids(db, mac, all_ssids)
            db.execute(
                "INSERT INTO audit_log (action, mac, performed_by, details) VALUES ('IMPORT', %s, %s, %s)",
                (mac, user, f"CSV import: {label}"),
            )
            added += 1

    logger.info("CSV import by %s: %d added, %d updated, %d errors", user, added, updated, len(errors))
    return {"added": added, "updated": updated, "errors": errors}


# ── Static Frontend ────────────────────────────────────────────────────────────

app.mount("/", StaticFiles(directory="static", html=True), name="static")
