"""
ETL dla nowego API GIOŚ v1 (https://api.gios.gov.pl/pjp-api/v1/rest/).

Co robi ten moduł:
1. Pobiera listę stacji pomiarowych dla wybranego województwa (domyślnie MAŁOPOLSKIE).
2. Dla każdej stacji wykrywa aktywne stanowiska AUTOMATYCZNE (1h) dla PM10, PM2.5 i NO2,
   świadomie pomijając stanowiska manualne, które w API live zwracają 0 rekordów.
3. Pobiera ostatnie ~67h pomiarów oraz oficjalny Polski Indeks Jakości Powietrza (AqIndex).
4. Wylicza średnie kroczące 24-godzinne (PM10_24h, PM25_24h, NO2_24h) dla każdej godziny
   oraz wskaźniki przekroczeń norm (UE/PL dla PM10=50 ug/m3, WHO 2021 dla PM2.5=15 ug/m3
   oraz NO2=25 ug/m3).
5. Generuje dwa czyste zestawy rekordów + opcjonalnie zapisuje pliki CSV gotowe do
   pierwszego wgrania do ArcGIS Online:
   - stacje_live.csv       (1 punkt = 1 stacja, najnowszy stan 1h + średnie 24h + AqIndex)
   - pomiary_historia.csv  (szereg czasowy w formacie tidy/long z record_key do deduplikacji)
"""

from __future__ import annotations

import csv
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

GIOS_API_BASE = "https://api.gios.gov.pl/pjp-api/v1/rest"
REQUIRED_PARAMS = ("PM10", "PM2.5", "NO2")

# Normy dobowe 24h [ug/m3]
NORM_PM10_24H = 50.0   # Norma dobowa UE / PL
NORM_PM25_24H = 15.0   # Rekomendacja dobowa WHO 2021 (dyrektywa UE 2024/2881: 25 ug/m3)
NORM_NO2_24H = 25.0    # Rekomendacja dobowa WHO 2021

# Oficjalna skala Polskiego Indeksu Jakości Powietrza GIOŚ (0-5)
AQI_FALLBACK_LABELS = {
    -1: "Brak danych",
    0: "Bardzo dobry",
    1: "Dobry",
    2: "Umiarkowany",
    3: "Dostateczny",
    4: "Zły",
    5: "Bardzo zły",
}


def _last_sunday(year: int, month: int) -> datetime:
    """Zwraca ostatnią niedzielę danego miesiąca (UTC) dla reguły DST w Polsce."""
    if month == 12:
        next_month = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
    else:
        next_month = datetime(year, month + 1, 1, tzinfo=timezone.utc)
    last_day = next_month - timedelta(days=1)
    offset = (last_day.weekday() + 1) % 7  # niedziela -> 0
    return last_day - timedelta(days=offset)


def warsaw_str_to_utc(dt_str: str | None) -> datetime | None:
    """
    Konwertuje lokalny czas z API GIOŚ ('YYYY-MM-DD HH:MM:SS', Europe/Warsaw)
    na obiekt datetime w UTC bez zewnętrznych zależności tzdata.
    """
    if not dt_str:
        return None
    naive = datetime.strptime(dt_str.strip(), "%Y-%m-%d %H:%M:%S")
    # Reguła UE DST: od ostatniej niedzieli marca 01:00 UTC do ostatniej niedzieli października 01:00 UTC
    dst_start = _last_sunday(naive.year, 3).replace(hour=1, minute=0, second=0)
    dst_end = _last_sunday(naive.year, 10).replace(hour=1, minute=0, second=0)
    naive_as_cet = naive.replace(tzinfo=timezone(timedelta(hours=1))).astimezone(timezone.utc)
    is_summer = dst_start <= naive_as_cet < dst_end
    tz = timezone(timedelta(hours=2 if is_summer else 1))
    return naive.replace(tzinfo=tz).astimezone(timezone.utc)


def dt_to_iso_utc(dt: datetime | None) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else ""


def dt_to_epoch_ms(dt: datetime | None) -> int | None:
    return int(dt.timestamp() * 1000) if dt else None


def safe_round(val: float | None, ndigits: int = 2) -> float | None:
    return round(float(val), ndigits) if val is not None else None


def calc_pct_norm(val: float | None, norm: float) -> float | None:
    if val is None or norm <= 0:
        return None
    return round((val / norm) * 100.0, 1)


def estimate_aqi_from_24h(pm10: float | None, pm25: float | None, no2: float | None) -> tuple[int, str]:
    """Awaryjna estymacja indeksu 0-5 na podstawie progów GIOŚ, gdy AqIndex zwróci null."""
    scores: list[int] = []
    if pm10 is not None:
        thresholds = [20, 50, 80, 110, 150]
        scores.append(sum(pm10 > t for t in thresholds))
    if pm25 is not None:
        thresholds = [13, 35, 55, 75, 110]
        scores.append(sum(pm25 > t for t in thresholds))
    if no2 is not None:
        thresholds = [40, 100, 150, 230, 400]
        scores.append(sum(no2 > t for t in thresholds))
    if not scores:
        return -1, AQI_FALLBACK_LABELS[-1]
    worst = max(scores)
    return worst, AQI_FALLBACK_LABELS[worst]


def _request_json(session: requests.Session, path: str, params: dict[str, Any] | None = None, retries: int = 3) -> dict[str, Any]:
    url = f"{GIOS_API_BASE}/{path.lstrip('/')}"
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, params=params, timeout=25)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(1.5 * attempt)
    raise RuntimeError(f"Błąd zapytania GIOŚ API ({url}): {last_err}") from last_err


def _fetch_all_stations(session: requests.Session) -> list[dict[str, Any]]:
    all_items: list[dict[str, Any]] = []
    page = 0
    while True:
        payload = _request_json(session, "station/findAll", {"size": 500, "page": page})
        items = payload.get("Lista stacji pomiarowych", [])
        all_items.extend(items)
        total_pages = int(payload.get("totalPages", 1) or 1)
        page += 1
        if page >= total_pages or not items:
            break
    return all_items


def _fetch_best_live_series(
    session: requests.Session,
    candidate_sensor_ids: list[int],
) -> tuple[int | None, dict[str, float]]:
    """
    Dla listy stanowisk o tym samym parametrze (np. 1 automatyczne + 1 manualne)
    wybiera stanowisko z największą liczbą niepustych bieżących odczytów.
    Zwraca: (wybrany_sensor_id, {data_str: wartosc_float}).
    """
    best_id: int | None = None
    best_series: dict[str, float] = {}
    for sensor_id in candidate_sensor_ids:
        try:
            payload = _request_json(session, f"data/getData/{sensor_id}", {"size": 100})
        except RuntimeError:
            # Stanowiska manualne/nieaktywne potrafią zwracać HTTP 400 w endpoincie live — pomijamy je
            continue
        rows = payload.get("Lista danych pomiarowych", [])
        series: dict[str, float] = {}
        for row in rows:
            dt_str = row.get("Data")
            val = row.get("Wartość")
            if dt_str and val is not None:
                try:
                    series[str(dt_str)] = float(val)
                except (TypeError, ValueError):
                    continue
        if len(series) > len(best_series):
            best_id = sensor_id
            best_series = series
    return best_id, best_series


def _rolling_24h_mean(
    series_by_dt: dict[datetime, float],
    target_dt: datetime,
    min_samples: int = 12,
) -> float | None:
    """
    Wylicza średnią kroczącą z ostatnich 24 godzin kończących się na target_dt
    (okno (target_dt - 24h, target_dt]). Wymaga min_samples pomiarów dla wiarygodności.
    """
    window_start = target_dt - timedelta(hours=24)
    vals = [v for dt, v in series_by_dt.items() if window_start < dt <= target_dt]
    if len(vals) < min_samples:
        return None
    return sum(vals) / len(vals)


@dataclass
class GiosDataset:
    stations_live: list[dict[str, Any]]
    history_rows: list[dict[str, Any]]
    fetched_at_utc: datetime


def fetch_gios_dataset(
    voivodeship: str = "MAŁOPOLSKIE",
    only_complete: bool = True,
    station_ids: list[int] | None = None,
) -> GiosDataset:
    """
    Pobiera i przetwarza bieżące dane GIOŚ dla wybranych stacji.
    Zwraca gotowe słowniki pod CSV i ArcGIS Online REST API.
    """
    fetched_at = datetime.now(timezone.utc)
    session = requests.Session()
    session.headers.update({"User-Agent": "AGH-Geoportale-GIOS-Dashboard/1.0"})

    all_stations = _fetch_all_stations(session)

    if station_ids:
        id_set = set(station_ids)
        selected = [s for s in all_stations if int(s.get("Identyfikator stacji", -1)) in id_set]
    else:
        target_v = voivodeship.strip().upper()
        selected = [
            s for s in all_stations
            if target_v in str(s.get("Województwo", "")).upper()
        ]

    stations_live: list[dict[str, Any]] = []
    history_rows: list[dict[str, Any]] = []

    for st in selected:
        sid = int(st["Identyfikator stacji"])
        sensors_payload = _request_json(session, f"station/sensors/{sid}", {"size": 50})
        sensors = sensors_payload.get("Lista stanowisk pomiarowych dla podanej stacji", [])

        candidates: dict[str, list[int]] = {p: [] for p in REQUIRED_PARAMS}
        for sn in sensors:
            code = str(sn.get("Wskaźnik - kod", "")).strip()
            if code in candidates:
                candidates[code].append(int(sn["Identyfikator stanowiska"]))

        if only_complete and any(not candidates[p] for p in REQUIRED_PARAMS):
            continue

        # Pobierz najlepsze (automatyczne) szeregi czasowe dla każdego z 3 parametrów
        param_series_dt: dict[str, dict[datetime, float]] = {}
        param_sensor_id: dict[str, int | None] = {}
        for param in REQUIRED_PARAMS:
            best_id, raw_series = _fetch_best_live_series(session, candidates[param])
            param_sensor_id[param] = best_id
            dt_map: dict[datetime, float] = {}
            for dt_str, val in raw_series.items():
                dt_utc = warsaw_str_to_utc(dt_str)
                if dt_utc is not None:
                    dt_map[dt_utc] = val
            param_series_dt[param] = dt_map

        if only_complete and any(len(param_series_dt[p]) == 0 for p in REQUIRED_PARAMS):
            continue

        # Pobierz oficjalny indeks jakości powietrza GIOŚ
        aqi_val: int | None = None
        aqi_label: str | None = None
        try:
            idx_payload = _request_json(session, f"aqindex/getIndex/{sid}")
            aq = idx_payload.get("AqIndex") or {}
            raw_aqi_val = aq.get("Wartość indeksu")
            raw_aqi_label = aq.get("Nazwa kategorii indeksu")
            if raw_aqi_val is not None:
                aqi_val = int(raw_aqi_val)
                aqi_label = str(raw_aqi_label or AQI_FALLBACK_LABELS.get(aqi_val, "Brak danych"))
        except Exception:
            pass

        # Wspólna oś czasu (wszystkie godziny obecne w dowolnym z 3 parametrów)
        all_dts = sorted(
            set().union(*(m.keys() for m in param_series_dt.values()))
        )
        if not all_dts:
            continue

        lat = float(st["WGS84 φ N"])
        lon = float(st["WGS84 λ E"])
        station_code = str(st.get("Kod stacji", "") or "")
        station_name = str(st.get("Nazwa stacji", "") or "")
        city = str(st.get("Nazwa miasta", "") or "")
        commune = str(st.get("Gmina", "") or "")
        district = str(st.get("Powiat", "") or "")
        voiv = str(st.get("Województwo", "") or "")
        street = str(st.get("Ulica", "") or "")

        # Generuj wiersze historii (z kroczącą średnią 24h wyliczoną na każdą godzinę)
        latest_record: dict[str, Any] | None = None
        for dt_utc in all_dts:
            pm10_1h = safe_round(param_series_dt["PM10"].get(dt_utc))
            pm25_1h = safe_round(param_series_dt["PM2.5"].get(dt_utc))
            no2_1h = safe_round(param_series_dt["NO2"].get(dt_utc))

            pm10_24h = safe_round(_rolling_24h_mean(param_series_dt["PM10"], dt_utc))
            pm25_24h = safe_round(_rolling_24h_mean(param_series_dt["PM2.5"], dt_utc))
            no2_24h = safe_round(_rolling_24h_mean(param_series_dt["NO2"], dt_utc))

            rec_key = f"{sid}_{dt_utc.strftime('%Y%m%d%H')}"
            row = {
                "record_key": rec_key,
                "station_id": sid,
                "station_code": station_code,
                "station_name": station_name,
                "city": city,
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "measured_at": dt_to_iso_utc(dt_utc),
                "measured_at_ms": dt_to_epoch_ms(dt_utc),
                "pm10_1h": pm10_1h,
                "pm25_1h": pm25_1h,
                "no2_1h": no2_1h,
                "pm10_24h": pm10_24h,
                "pm25_24h": pm25_24h,
                "no2_24h": no2_24h,
                "pm10_24h_pct": calc_pct_norm(pm10_24h, NORM_PM10_24H),
                "pm25_24h_pct": calc_pct_norm(pm25_24h, NORM_PM25_24H),
                "no2_24h_pct": calc_pct_norm(no2_24h, NORM_NO2_24H),
            }
            if pm10_24h is not None or pm25_24h is not None or no2_24h is not None:
                history_rows.append(row)
            latest_record = row

        assert latest_record is not None

        # Jeśli API nie zwróciło AqIndex, policz awaryjnie ze średnich 24h
        if aqi_val is None or aqi_label is None:
            aqi_val, aqi_label = estimate_aqi_from_24h(
                latest_record["pm10_24h"],
                latest_record["pm25_24h"],
                latest_record["no2_24h"],
            )

        pm10_exceeded = 1 if (latest_record["pm10_24h"] or 0) > NORM_PM10_24H else 0
        pm25_exceeded = 1 if (latest_record["pm25_24h"] or 0) > NORM_PM25_24H else 0
        no2_exceeded = 1 if (latest_record["no2_24h"] or 0) > NORM_NO2_24H else 0

        stations_live.append(
            {
                "station_id": sid,
                "station_code": station_code,
                "station_name": station_name,
                "city": city,
                "commune": commune,
                "district": district,
                "voivodeship": voiv,
                "street": street,
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "measured_at": latest_record["measured_at"],
                "measured_at_ms": latest_record["measured_at_ms"],
                "updated_at": dt_to_iso_utc(fetched_at),
                "updated_at_ms": dt_to_epoch_ms(fetched_at),
                "pm10_1h": latest_record["pm10_1h"],
                "pm25_1h": latest_record["pm25_1h"],
                "no2_1h": latest_record["no2_1h"],
                "pm10_24h": latest_record["pm10_24h"],
                "pm25_24h": latest_record["pm25_24h"],
                "no2_24h": latest_record["no2_24h"],
                "pm10_24h_pct": latest_record["pm10_24h_pct"],
                "pm25_24h_pct": latest_record["pm25_24h_pct"],
                "no2_24h_pct": latest_record["no2_24h_pct"],
                "pm10_exceeded": pm10_exceeded,
                "pm25_exceeded": pm25_exceeded,
                "no2_exceeded": no2_exceeded,
                "aqi_value": aqi_val,
                "aqi_label": aqi_label,
                "sensor_pm10": param_sensor_id["PM10"],
                "sensor_pm25": param_sensor_id["PM2.5"],
                "sensor_no2": param_sensor_id["NO2"],
            }
        )

    return GiosDataset(
        stations_live=stations_live,
        history_rows=history_rows,
        fetched_at_utc=fetched_at,
    )


STATIONS_CSV_FIELDS = [
    "station_id",
    "station_code",
    "station_name",
    "city",
    "commune",
    "district",
    "voivodeship",
    "street",
    "lon",
    "lat",
    "measured_at",
    "updated_at",
    "pm10_1h",
    "pm25_1h",
    "no2_1h",
    "pm10_24h",
    "pm25_24h",
    "no2_24h",
    "pm10_24h_pct",
    "pm25_24h_pct",
    "no2_24h_pct",
    "pm10_exceeded",
    "pm25_exceeded",
    "no2_exceeded",
    "aqi_value",
    "aqi_label",
    "sensor_pm10",
    "sensor_pm25",
    "sensor_no2",
]

HISTORY_CSV_FIELDS = [
    "record_key",
    "station_id",
    "station_code",
    "station_name",
    "city",
    "lon",
    "lat",
    "measured_at",
    "pm10_1h",
    "pm25_1h",
    "no2_1h",
    "pm10_24h",
    "pm25_24h",
    "no2_24h",
    "pm10_24h_pct",
    "pm25_24h_pct",
    "no2_24h_pct",
]


def save_csvs(dataset: GiosDataset, out_dir: Path) -> tuple[Path, Path]:
    """Zapisuje pliki CSV w UTF-8 z BOM (bezpieczne dla ArcGIS Online i Excela)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stations_path = out_dir / "stacje_live.csv"
    history_path = out_dir / "pomiary_historia.csv"

    with stations_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=STATIONS_CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(dataset.stations_live)

    with history_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=HISTORY_CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(dataset.history_rows)

    return stations_path, history_path
