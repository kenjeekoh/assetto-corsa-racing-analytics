import json
import hashlib
from pathlib import Path
from datetime import datetime
import pandas as pd


# ============================================================
# CONFIG
# ============================================================
BASE_DASHBOARD_DIR = Path(
    r"C:\Users\Kenjee\Desktop\Racing\Assetto Corsa Session Analytics Dashboard"
)

SESSION_DATA_DIR = BASE_DASHBOARD_DIR / "Session Data"
MASTER_DATA_DIR = BASE_DASHBOARD_DIR / "Master Data"


# ============================================================
# HELPERS
# ============================================================
def ensure_directories():
    SESSION_DATA_DIR.mkdir(parents=True, exist_ok=True)
    MASTER_DATA_DIR.mkdir(parents=True, exist_ok=True)


def safe_get(d, key, default=None):
    return d.get(key, default) if isinstance(d, dict) else default


def parse_ini_like_text(raw_text: str) -> dict:
    """
    Parse simple INI-like text blocks such as __raceIni and __quickDrive
    into a flattened dictionary.
    """
    if not raw_text or not isinstance(raw_text, str):
        return {}

    parsed = {}
    current_section = None

    for line in raw_text.splitlines():
        line = line.strip()

        if not line or line.startswith(";"):
            continue

        if line.startswith("[") and line.endswith("]"):
            current_section = line[1:-1].strip().lower()
            continue

        if "=" in line:
            key, value = line.split("=", 1)
            key = key.strip().lower()
            value = value.strip()

            if current_section:
                parsed[f"{current_section}_{key}"] = value
            else:
                parsed[key] = value

    return parsed


def get_file_timestamp(json_file: Path) -> datetime:
    """
    Use file modified time as the session datetime.
    """
    return datetime.fromtimestamp(json_file.stat().st_mtime)


def build_session_id(session_dt: datetime, track_code: str, car_code: str, source_path: Path) -> str:
    """
    Create a stable unique session ID using datetime + track + car + file hash.
    This helps support multiple sessions per day and avoids collisions.
    """
    raw = f"{session_dt.isoformat()}|{track_code}|{car_code}|{source_path.name}|{source_path.stat().st_size}"
    short_hash = hashlib.md5(raw.encode("utf-8")).hexdigest()[:8]
    return f"{session_dt.strftime('%Y%m%d_%H%M%S')}_{track_code}_{car_code}_{short_hash}"


def append_to_master(df: pd.DataFrame, master_path: Path, key_col: str):
    """
    Append to a master CSV while preventing duplicate rows by key_col.
    """
    if master_path.exists():
        existing = pd.read_csv(master_path)

        all_cols = list(dict.fromkeys(list(existing.columns) + list(df.columns)))
        existing = existing.reindex(columns=all_cols)
        df = df.reindex(columns=all_cols)

        combined = pd.concat([existing, df], ignore_index=True)
        combined = combined.drop_duplicates(subset=[key_col], keep="first")
    else:
        combined = df.copy()

    combined.to_csv(master_path, index=False)


def validate_required_data(track_code, car_code, sessions):
    if not track_code:
        raise ValueError("Missing 'track' in JSON.")
    if not car_code:
        raise ValueError("Missing car code in JSON.")
    if not sessions or not isinstance(sessions, list):
        raise ValueError("Missing or invalid 'sessions' array in JSON.")


# ============================================================
# MAIN ETL LOGIC
# ============================================================
def process_ac_json(json_path: str):
    ensure_directories()

    json_file = Path(json_path)

    if not json_file.exists():
        raise FileNotFoundError(f"File not found: {json_file}")

    if json_file.suffix.lower() != ".json":
        raise ValueError("Input file must be a .json file.")

    with open(json_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Try to get the true session timestamp from __quickDrive first
    quick_drive_raw_json = safe_get(data, "__quickDrive", "{}")

    try:
        quick_drive_json = json.loads(quick_drive_raw_json)
        dtv_string = quick_drive_json.get("dtv")
    except Exception:
        dtv_string = None

    session_dt = get_file_timestamp(json_file)

    session_date_folder = f"{session_dt.strftime('%m-%d-%Y')} Sessions"
    session_time_prefix = session_dt.strftime("%H-%M-%S")

    track_code = safe_get(data, "track")

    players = safe_get(data, "players", [])
    player_0 = players[0] if players and isinstance(players, list) else {}

    player_name = safe_get(player_0, "name")
    car_code = safe_get(player_0, "car")

    sessions = safe_get(data, "sessions", [])

    validate_required_data(track_code, car_code, sessions)

    session_0 = sessions[0]
    laps = safe_get(session_0, "laps", [])
    best_laps = safe_get(session_0, "bestLaps", [])

    session_name = safe_get(session_0, "name")
    session_type = safe_get(session_0, "type")

    best_lap_time_ms = None
    best_lap_number = None
    if best_laps and isinstance(best_laps, list):
        best_lap_entry = best_laps[0]
        best_lap_time_ms = safe_get(best_lap_entry, "time")
        best_lap_number = safe_get(best_lap_entry, "lap")

    session_id = build_session_id(session_dt, track_code, car_code, json_file)

    race_ini = parse_ini_like_text(safe_get(data, "__raceIni", ""))
    quick_drive = parse_ini_like_text(safe_get(data, "__quickDrive", ""))

    sessions_df = pd.DataFrame([{
        "session_id": session_id,
        "source_json_file": str(json_file),
        "source_file_name": json_file.name,
        "session_date": session_dt.date(),
        "session_time": session_dt.strftime("%H:%M:%S"),
        "session_datetime": session_dt,
        "session_year": session_dt.year,
        "session_month": session_dt.month,
        "session_day": session_dt.day,
        "session_weekday": session_dt.strftime("%A"),
        "track_code": track_code,
        "car_code": car_code,
        "driver_name": player_name,
        "session_name": session_name,
        "session_type": session_type,
        "best_lap_time_ms": best_lap_time_ms,
        "best_lap_number": best_lap_number,
        "lap_count": len(laps)
    }])

    lap_rows = []
    lap_sector_rows = []

    for lap in laps:
        lap_number = safe_get(lap, "lap")
        lap_time_ms = safe_get(lap, "time")
        cuts = safe_get(lap, "cuts", 0)
        tyre = safe_get(lap, "tyre")
        sectors = safe_get(lap, "sectors", [])

        is_valid_lap = 1 if (cuts == 0 and lap_time_ms is not None and lap_time_ms > 0) else 0

        lap_id = f"{session_id}_lap_{lap_number}"
        is_best_lap = 1 if lap_number == best_lap_number else 0

        lap_rows.append({
            "lap_id": lap_id,
            "session_id": session_id,
            "lap_number": lap_number,
            "lap_time_ms": lap_time_ms if lap_time_ms is not None and lap_time_ms > 0 else None,
            "cuts": cuts,
            "tyre": tyre,
            "sector_count": len(sectors) if isinstance(sectors, list) else 0,
            "is_valid_lap": is_valid_lap,
            "is_best_lap": is_best_lap
        })

        if isinstance(sectors, list):
            for idx, sector_time in enumerate(sectors, start=1):
                lap_sector_rows.append({
                    "lap_sector_id": f"{lap_id}_sector_{idx}",
                    "lap_id": lap_id,
                    "session_id": session_id,
                    "lap_number": lap_number,
                    "sector_number": idx,
                    "sector_time_ms": sector_time
                })

    laps_df = pd.DataFrame(lap_rows)
    lap_sectors_df = pd.DataFrame(lap_sector_rows)

    session_config_row = {
        "session_id": session_id,
        **race_ini,
        **quick_drive
    }
    session_config_df = pd.DataFrame([session_config_row])

    daily_folder = SESSION_DATA_DIR / session_date_folder
    daily_folder.mkdir(parents=True, exist_ok=True)

    file_prefix = f"{session_time_prefix} Session"

    session_csv_path = daily_folder / f"{file_prefix} Sessions.csv"
    laps_csv_path = daily_folder / f"{file_prefix} Laps.csv"
    sectors_csv_path = daily_folder / f"{file_prefix} LapSectors.csv"
    config_csv_path = daily_folder / f"{file_prefix} SessionConfig.csv"

    sessions_df.to_csv(session_csv_path, index=False)
    laps_df.to_csv(laps_csv_path, index=False)
    lap_sectors_df.to_csv(sectors_csv_path, index=False)
    session_config_df.to_csv(config_csv_path, index=False)

    append_to_master(
        sessions_df,
        MASTER_DATA_DIR / "master_sessions.csv",
        key_col="session_id"
    )

    append_to_master(
        laps_df,
        MASTER_DATA_DIR / "master_laps.csv",
        key_col="lap_id"
    )

    append_to_master(
        lap_sectors_df,
        MASTER_DATA_DIR / "master_lapsectors.csv",
        key_col="lap_sector_id"
    )

    append_to_master(
        session_config_df,
        MASTER_DATA_DIR / "master_sessionconfig.csv",
        key_col="session_id"
    )

    return {
        "session_id": session_id,
        "session_folder": str(daily_folder),
        "session_files": [
            str(session_csv_path),
            str(laps_csv_path),
            str(sectors_csv_path),
            str(config_csv_path)
        ],
        "master_files": [
            str(MASTER_DATA_DIR / "master_sessions.csv"),
            str(MASTER_DATA_DIR / "master_laps.csv"),
            str(MASTER_DATA_DIR / "master_lapsectors.csv"),
            str(MASTER_DATA_DIR / "master_sessionconfig.csv")
        ]
    }


def remove_rows_by_session_id(csv_path: Path, session_id: str):
    if not csv_path.exists():
        return 0

    df = pd.read_csv(csv_path)

    if "session_id" not in df.columns:
        return 0

    before_count = len(df)
    df = df[df["session_id"] != session_id]
    after_count = len(df)

    df.to_csv(csv_path, index=False)
    return before_count - after_count


def delete_session_data(session_id: str):
    deleted_counts = {}

    deleted_counts["master_sessions"] = remove_rows_by_session_id(
        MASTER_DATA_DIR / "master_sessions.csv",
        session_id
    )

    deleted_counts["master_laps"] = remove_rows_by_session_id(
        MASTER_DATA_DIR / "master_laps.csv",
        session_id
    )

    deleted_counts["master_lapsectors"] = remove_rows_by_session_id(
        MASTER_DATA_DIR / "master_lapsectors.csv",
        session_id
    )

    deleted_counts["master_sessionconfig"] = remove_rows_by_session_id(
        MASTER_DATA_DIR / "master_sessionconfig.csv",
        session_id
    )

    return deleted_counts


def show_menu():
    print("\n" + "=" * 60)
    print("Welcome to the Assetto Corsa Session Data ETL Tool!")
    print("=" * 60)
    print("Menu:")
    print("1. Run ETL and ingest new session data")
    print("2. Delete existing session data")
    print("3. Exit")


def main():
    ensure_directories()

    while True:
        show_menu()
        choice = input("\nEnter your choice (1/2/3): ").strip()

        if choice == "1":
            json_path = input("\nEnter path for session lap data upload: ").strip().strip('"')

            try:
                result = process_ac_json(json_path)

                print("\nETL complete.")
                print(f"Session ID: {result['session_id']}")
                print(f"Session folder: {result['session_folder']}")

                print("\nPer-session files created:")
                for file in result["session_files"]:
                    print(f"  - {file}")

                print("\nMaster files updated:")
                for file in result["master_files"]:
                    print(f"  - {file}")

            except Exception as e:
                print(f"\nERROR: {e}")

        elif choice == "2":
            session_id = input("\nEnter the session_id to delete: ").strip()

            confirm = input(
                f'Are you sure you want to delete session "{session_id}" from the master data? (Y/N): '
            ).strip().lower()

            if confirm == "y":
                try:
                    deleted_counts = delete_session_data(session_id)

                    print("\nDelete complete.")
                    print("Rows removed:")
                    for table_name, count in deleted_counts.items():
                        print(f"  - {table_name}: {count}")

                except Exception as e:
                    print(f"\nERROR: {e}")
            else:
                print("\nDelete cancelled.")

        elif choice == "3":
            print("\nExiting tool. Goodbye.")
            break

        else:
            print("\nInvalid selection. Please enter 1, 2, or 3.")

        input("\nPress Enter to return to the menu...")


if __name__ == "__main__":
    main()