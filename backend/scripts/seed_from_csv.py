from __future__ import annotations

import csv
import json
import os
import re
from pathlib import Path

import pymysql


def mysql_conn():
    host = os.getenv("MYSQL_HOST", "127.0.0.1")
    port = int(os.getenv("MYSQL_PORT", "3306"))
    user = os.getenv("MYSQL_USER", "root")
    password = os.getenv("MYSQL_PASSWORD", "")
    db = os.getenv("MYSQL_DB", "airmap")
    return pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=db,
        charset="utf8mb4",
        autocommit=False,
    )


def _parse_number(x) -> float:
    if x is None:
        return 0.0
    s = str(x).strip()
    if not s:
        return 0.0
    s = s.replace("\u00a0", " ")
    s = s.replace(" ", "")
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def _canon(s: str) -> str:
    """
    Стабильный идентификатор по названию региона:
    - нижний регистр
    - ё -> е
    - убрать слова типа "край/область/республика/АО"
    - убрать всё кроме букв/цифр
    """
    s = (s or "").strip().lower()
    s = s.replace("ё", "е").replace("—", "-").replace("–", "-")

    stop_words = [
        "республика",
        "область",
        "край",
        "автономный",
        "округ",
        "авт",
        "ао",
        "город",
        "г",
        "федерального",
        "значения",
    ]
    for w in stop_words:
        s = re.sub(rf"\b{w}\b", " ", s)

    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"[^a-zа-я0-9]+", "", s)
    return s


def load_region_code_map(path: Path) -> dict[str, str]:
    """
    Пытается прочитать region_code_map.json.
    Возвращает mapping: region_name -> region_code

    Поддерживает:
      A) {"01":"Республика ...", ...}
      B) {"01":{"name":"..."}, ...}
      C) GeoJSON FeatureCollection (features -> properties)
      D) list[dict] (редкий случай) — тоже попытаемся вытащить name/code

    Если ничего не получилось — вернёт пустой dict (и это ок).
    """
    try:
        raw = json.loads(path.read_text("utf-8"))
    except Exception:
        return {}

    name_to_code: dict[str, str] = {}

    # Специальный формат проекта: {"name_to_code": {...}, "code_to_name": {...}}
    if isinstance(raw, dict) and isinstance(raw.get("name_to_code"), dict):
        # Уже то, что нам нужно: region_name -> region_code
        return {str(k).strip(): str(v).strip() for k, v in raw["name_to_code"].items() if k and v}

    # GeoJSON
    if isinstance(raw, dict) and isinstance(raw.get("features"), list):
        for feat in raw["features"]:
            if not isinstance(feat, dict):
                continue
            props = feat.get("properties") or {}
            if not isinstance(props, dict):
                continue

            name = (
                props.get("name")
                or props.get("region")
                or props.get("title")
                or props.get("region_name")
                or props.get("NAME_1")
                or props.get("NAME")
            )
            code = (
                props.get("region_code")
                or props.get("code")
                or props.get("id")
                or props.get("ISO_3166_2")
                or props.get("iso")
            )
            if isinstance(name, str) and name.strip() and code is not None:
                name_to_code[name.strip()] = str(code).strip()

        return name_to_code

    # dict code -> name / dict
    if isinstance(raw, dict):
        for code, val in raw.items():
            if isinstance(val, dict):
                name = (
                    val.get("name")
                    or val.get("region")
                    or val.get("title")
                    or val.get("region_name")
                    or val.get("NAME_1")
                    or val.get("NAME")
                )
            else:
                name = val

            if isinstance(name, str) and name.strip():
                name_to_code[name.strip()] = str(code).strip()

        return name_to_code

    # list[dict]
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("region") or item.get("title")
            code = item.get("code") or item.get("id") or item.get("region_code")
            if isinstance(name, str) and name.strip() and code is not None:
                name_to_code[name.strip()] = str(code).strip()

    return name_to_code


def main():
    base_dir = Path(__file__).resolve().parent
    csv_path = base_dir / "final_environment_index_2020.csv"
    map_path = base_dir / "region_code_map.json"
    if not map_path.exists():
        map_path = base_dir.parent / "app" / "static" / "region_code_map.json"

    if not csv_path.exists():
        raise FileNotFoundError(f"Не найден CSV: {csv_path}")
    if not map_path.exists():
        print(f"WARNING: region_code_map.json не найден: {map_path} — будут сгенерированы region_code")
        name_to_code = {}
    else:
        name_to_code = load_region_code_map(map_path)

    # читаем CSV
    raw_rows: list[dict[str, str]] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            raw_rows.append(r)

    if not raw_rows:
        raise RuntimeError("CSV пустой или не читается")

    # ранги по выбросам
    emissions_list = []
    for r in raw_rows:
        region_name = (r.get("Регион") or "").strip()
        emissions = _parse_number(r.get("Выбросы региона, тонн") or "0")
        if region_name:
            emissions_list.append((region_name, emissions))

    emissions_sorted = sorted(emissions_list, key=lambda t: t[1], reverse=True)
    rank_map: dict[str, int] = {}
    for i, (region_name, _) in enumerate(emissions_sorted, start=1):
        if region_name and region_name not in rank_map:
            rank_map[region_name] = i

    # подготовка вставки
    rows = []
    for r in raw_rows:
        region_name = (r.get("Регион") or "").strip()
        if not region_name:
            continue

        # 1) если есть маппинг — используем его, иначе генерим code из названия
        region_code = name_to_code.get(region_name)
        if not region_code:
            # fallback: стабильный code из названия
            region_code = _canon(region_name)

        emissions_tons = _parse_number(r.get("Выбросы региона, тонн") or "0")
        pollution_index = _parse_number(r.get("Индекс (0-100)") or "0")

        dominant_pollutant = (r.get("Доминирующее вещество") or "").strip()
        dominant_pollutant_tons = _parse_number(r.get("Выбросы доминирующего вещества, тонн") or "0")

        top_municipality = (r.get("Муниципалитет-лидер") or "").strip()
        top_municipality_emissions_tons = _parse_number(r.get("Выбросы в муниципалитете, тонн") or "0")

        rank_by_emissions = int(rank_map.get(region_name, 9999))

        rows.append(
            (
                str(region_code),
                region_name,
                float(emissions_tons),
                float(pollution_index),
                dominant_pollutant,
                float(dominant_pollutant_tons),
                top_municipality,
                float(top_municipality_emissions_tons),
                rank_by_emissions,
            )
        )

    # запись в MySQL
    conn = mysql_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM region_stats_2020")
            cur.executemany(
                """
                INSERT INTO region_stats_2020
                (region_code, region_name, emissions_tons, pollution_index,
                 dominant_pollutant, dominant_pollutant_tons,
                 top_municipality, top_municipality_emissions_tons,
                 rank_by_emissions)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                rows,
            )
        conn.commit()
        print(f"OK: загружено строк: {len(rows)}")
        if not name_to_code:
            print("INFO: region_code сгенерированы автоматически из названий регионов (fallback).")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
