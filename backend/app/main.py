from __future__ import annotations

from pathlib import Path
from typing import Any
import json
import re

from fastapi import FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.db import get_conn
from app.health_text import region_health_note

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="AirMap", version="1.0")


def _norm_name(s: str) -> str:
    s = (s or "").strip().lower().replace("ё", "е")
    s = re.sub(r"\s+", " ", s)
    return s


def _load_name_to_code() -> dict[str, str]:
    p = STATIC_DIR / "region_code_map.json"
    if not p.exists():
        return {}

    try:
        raw = json.loads(p.read_text("utf-8"))
    except Exception:
        return {}

    name_to_code = {}
    if isinstance(raw, dict):
        if isinstance(raw.get("name_to_code"), dict):
            name_to_code = raw["name_to_code"]
        else:
            name_to_code = raw

    out: dict[str, str] = {}
    if isinstance(name_to_code, dict):
        for name, code in name_to_code.items():
            if not isinstance(name, str) or not name.strip():
                continue
            if code is None:
                continue
            out[_norm_name(name)] = str(code).strip().upper()
    return out


NAME_TO_CODE = _load_name_to_code()


def _fix_region_code(row: dict) -> dict:
    code = str(row.get("region_code") or "").strip().upper()
    if code.startswith("RU-") and len(code) >= 4:
        row["region_code"] = code
        return row

    name = _norm_name(str(row.get("region_name") or ""))
    mapped = NAME_TO_CODE.get(name)
    if mapped:
        row["region_code"] = mapped
    return row


def _rows_to_dicts(cur: Any, rows: Any) -> list[dict]:
    if rows is None:
        return []
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        return rows
    if isinstance(rows, list) and rows and isinstance(rows[0], (tuple, list)):
        cols = [d[0] for d in (cur.description or [])]
        return [dict(zip(cols, r)) for r in rows]
    return list(rows) if isinstance(rows, (list, tuple)) else []


@app.get("/api/regions")
def api_regions():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            sql_full = """
                SELECT
                    region_code,
                    region_name,
                    emissions_tons,
                    pollution_index,
                    dominant_pollutant,
                    dominant_pollutant_tons,
                    top_municipality,
                    top_municipality_emissions_tons,
                    rank_by_emissions,
                    health_title,
                    health_text
                FROM region_stats_2020
                ORDER BY rank_by_emissions ASC
            """
            sql_basic = """
                SELECT
                    region_code,
                    region_name,
                    emissions_tons,
                    pollution_index,
                    dominant_pollutant,
                    dominant_pollutant_tons,
                    top_municipality,
                    top_municipality_emissions_tons,
                    rank_by_emissions
                FROM region_stats_2020
                ORDER BY rank_by_emissions ASC
            """
            try:
                cur.execute(sql_full)
                rows = cur.fetchall()
            except Exception:
                cur.execute(sql_basic)
                rows = cur.fetchall()

            data = _rows_to_dicts(cur, rows)

            for row in data:
                if isinstance(row, dict):
                    _fix_region_code(row)
                    note = region_health_note(
                        row.get("pollution_index", 0),
                        row.get("dominant_pollutant", ""),
                        row.get("top_municipality", ""),
                    )
                    row["health_title"] = note.title
                    row["health_text"] = note.text

            return JSONResponse(content=jsonable_encoder(data))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@app.get("/api/search")
def api_search(q: str = Query(..., min_length=1, max_length=60)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            sql = """
                SELECT region_code, region_name
                FROM region_stats_2020
                WHERE LOWER(region_name) LIKE LOWER(%s)
                ORDER BY region_name ASC
                LIMIT 12
            """
            cur.execute(sql, (f"%{q.strip()}%",))
            rows = cur.fetchall()
            data = _rows_to_dicts(cur, rows)
            for row in data:
                if isinstance(row, dict):
                    _fix_region_code(row)
            return JSONResponse(content=jsonable_encoder(data))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="frontend")
