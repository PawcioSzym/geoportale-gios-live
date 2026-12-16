"""
Główny punkt uruchomienia pipeline'u GIOŚ Live -> CSV / ArcGIS Online.

Przykłady użycia:
  1) Wygenerowanie startowych plików CSV (do pierwszego wgrania do ArcGIS Online):
     python scripts/run_pipeline.py --local-only

  2) Pełna synchronizacja z ArcGIS Online (lokalnie z .env lub w GitHub Actions):
     python scripts/run_pipeline.py --sync-agol

  3) Jednorazowa przebudowa warstwy historii od zera:
     python scripts/run_pipeline.py --sync-agol --rebuild-history
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Dodaj katalog scripts/ do sys.path niezależnie od katalogu roboczego
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from gios_etl import fetch_gios_dataset, save_csvs  # noqa: E402
from sync_agol import sync_dataset_to_agol  # noqa: E402


def load_dotenv_if_present(env_path: Path) -> None:
    """Prosty parser .env bez zewnętrznych bibliotek (nie nadpisuje już ustawionych zmiennych)."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Pipeline GIOŚ API v1 -> ArcGIS Online")
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="Tylko pobierz dane z GIOŚ i zapisz CSV w folderze data/ (bez wysyłania do AGOL).",
    )
    parser.add_argument(
        "--sync-agol",
        action="store_true",
        help="Po pobraniu danych zaktualizuj warstwy w ArcGIS Online.",
    )
    parser.add_argument(
        "--rebuild-history",
        action="store_true",
        help="Wyczyść i odbuduj warstwę historii od zera zamiast dopisywać przyrostowo.",
    )
    parser.add_argument(
        "--voivodeship",
        default=None,
        help="Województwo do filtrowania stacji (domyślnie MAŁOPOLSKIE lub GIOS_VOIVODESHIP).",
    )
    parser.add_argument(
        "--all-stations",
        action="store_true",
        help="Uwzględnij też stacje bez pełnego kompletu PM10 + PM2.5 + NO2.",
    )
    parser.add_argument(
        "--out-dir",
        default=str(PROJECT_ROOT / "data"),
        help="Folder zapisu plików CSV (domyślnie ./data).",
    )
    return parser.parse_args()


def main() -> int:
    load_dotenv_if_present(PROJECT_ROOT / ".env")
    args = parse_args()

    voiv = args.voivodeship or os.getenv("GIOS_VOIVODESHIP", "MAŁOPOLSKIE")
    only_complete_env = os.getenv("GIOS_ONLY_COMPLETE", "true").lower() not in ("0", "false", "no")
    only_complete = False if args.all_stations else only_complete_env

    print(f"[1/3] Pobieranie danych z API GIOŚ v1 (województwo={voiv}, only_complete={only_complete})...")
    dataset = fetch_gios_dataset(voivodeship=voiv, only_complete=only_complete)
    print(
        f"      Pobrano {len(dataset.stations_live)} stacji oraz {len(dataset.history_rows)} "
        f"wierszy historii (stan na {dataset.fetched_at_utc.strftime('%Y-%m-%d %H:%M UTC')})."
    )

    if len(dataset.stations_live) < 5:
        print(
            f"OSTRZEŻENIE: Znaleziono tylko {len(dataset.stations_live)} stacji (wymagane min. 5)!",
            file=sys.stderr,
        )

    out_dir = Path(args.out_dir)
    st_path, hist_path = save_csvs(dataset, out_dir)
    print(f"[2/3] Zapisano pliki CSV:\n      - {st_path}\n      - {hist_path}")

    for s in dataset.stations_live:
        print(
            f"      * {s['station_name']:<38} | "
            f"PM10 24h={str(s['pm10_24h']):>6} | "
            f"PM2.5 24h={str(s['pm25_24h']):>6} | "
            f"NO2 24h={str(s['no2_24h']):>6} | "
            f"AQI={s['aqi_label']}"
        )

    should_sync = args.sync_agol and not args.local_only
    if not should_sync:
        print("[3/3] Tryb lokalny zakończony (pominięto synchronizację z ArcGIS Online).")
        return 0

    stations_url = os.getenv("AGOL_STATIONS_LAYER_URL", "").strip()
    history_url = os.getenv("AGOL_HISTORY_LAYER_URL", "").strip() or None
    if not stations_url:
        print(
            "BŁĄD: Brak zmiennej AGOL_STATIONS_LAYER_URL. Wgraj najpierw data/stacje_live.csv "
            "do ArcGIS Online i wpisz URL warstwy (/FeatureServer/0) w .env lub GitHub Secrets.",
            file=sys.stderr,
        )
        return 2

    print("[3/3] Synchronizacja z ArcGIS Online REST API...")
    result = sync_dataset_to_agol(
        dataset=dataset,
        stations_layer_url=stations_url,
        history_layer_url=history_url,
        rebuild_history=args.rebuild_history,
    )
    print(f"      Sukces! Podsumowanie: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
