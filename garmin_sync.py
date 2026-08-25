#!/usr/bin/env python3
"""
garmin_sync.py
--------------
Descarga actividades nuevas desde Garmin Connect y las envía al
endpoint /api/fit/upload del backend de tzone.

Flujo:
  1. Login con python-garminconnect (tokens persistentes, auto-refresh)
  2. Obtiene actividades de las últimas N horas
  3. Para cada actividad nueva (no procesada antes): descarga el .fit
  4. Hace POST multipart a /api/fit/upload con el archivo + athleteId
  5. Guarda el garmin activity_id en un archivo local para no repetir

Uso:
  python garmin_sync.py                 # sincroniza últimas 24h
  python garmin_sync.py --hours 48      # sincroniza últimas 48h
  python garmin_sync.py --once          # corre una vez y sale
"""

import argparse
import io
import json
import logging
import os
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from garminconnect import Garmin

# ─── Configuración ────────────────────────────────────────────────────────────

TZONE_API_URL   = os.environ.get("TZONE_API_URL", "http://localhost:5000").rstrip("/")
TZONE_API_KEY   = os.environ.get("TZONE_API_KEY", "")          # si tu backend usa auth interna
GARMIN_EMAIL    = os.environ.get("GARMIN_EMAIL", "")
GARMIN_PASSWORD = os.environ.get("GARMIN_PASSWORD", "")

# athleteId por defecto (si todos los FIT van al mismo atleta).
# Si cada atleta tiene su propia cuenta Garmin, mapear aquí: {"garmin_user_id": "tzone_athlete_id"}
ATHLETE_ID      = os.environ.get("TZONE_ATHLETE_ID", "")

# Directorio para tokens OAuth y registro de actividades ya procesadas
DATA_DIR        = Path(os.environ.get("GARMIN_DATA_DIR", Path.home() / ".garmin-tzone"))
TOKENS_DIR      = DATA_DIR / "tokens"
PROCESSED_FILE  = DATA_DIR / "processed_activities.json"

POLL_INTERVAL_SECONDS = int(os.environ.get("POLL_INTERVAL", "300"))  # 5 min por defecto

# ─── Logging ──────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("garmin-sync")

# ─── Estado local ─────────────────────────────────────────────────────────────

def load_processed() -> set:
    """Carga el set de garmin activity_ids ya procesados."""
    if PROCESSED_FILE.exists():
        with open(PROCESSED_FILE) as f:
            return set(json.load(f))
    return set()


def save_processed(processed: set):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(PROCESSED_FILE, "w") as f:
        json.dump(list(processed), f)


# ─── Garmin Connect ───────────────────────────────────────────────────────────

def get_garmin_client() -> Garmin:
    """Crea o reutiliza el cliente Garmin con tokens persistentes."""
    TOKENS_DIR.mkdir(parents=True, exist_ok=True)

    client = Garmin(
        email=GARMIN_EMAIL,
        password=GARMIN_PASSWORD,
        is_cn=False,


    )

    token_file = TOKENS_DIR / "oauth2_token.json"
    if token_file.exists():
        log.info("Cargando tokens existentes desde %s", token_file)
        client.login(str(TOKENS_DIR))
    else:
        log.info("Primera vez — iniciando sesión con usuario/contraseña...")
        client.login()
        client.garth.dump(str(TOKENS_DIR.parent))
        log.info("Tokens guardados en %s", TOKENS_DIR)

    return client


def prompt_mfa() -> str:
    """Solicita el código MFA por consola (solo en primera ejecución)."""
    return input("Ingresa el código MFA de Garmin: ")


def fetch_recent_activities(client: Garmin, hours: int) -> list:
    """Retorna actividades de las últimas N horas."""
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    start_str = since.strftime("%Y-%m-%d")
    end_str   = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    log.info("Buscando actividades desde %s hasta %s...", start_str, end_str)
    activities = client.get_activities_by_date(start_str, end_str)
    log.info("  → %d actividades encontradas", len(activities))
    return activities


def download_fit(client: Garmin, activity_id: int) -> bytes:
    """Descarga el archivo .fit de una actividad (viene como zip)."""
    log.info("  Descargando FIT para activity_id=%s...", activity_id)
    zip_data = client.download_activity(
        activity_id,
        dl_fmt=client.ActivityDownloadFormat.ORIGINAL,
    )

    # Garmin devuelve un ZIP con el .fit adentro
    with zipfile.ZipFile(io.BytesIO(zip_data)) as z:
        fit_names = [n for n in z.namelist() if n.endswith(".fit")]
        if not fit_names:
            raise ValueError(f"No se encontró archivo .fit en el ZIP de activity {activity_id}")
        fit_bytes = z.read(fit_names[0])
        log.info("  → Extraído %s (%d bytes)", fit_names[0], len(fit_bytes))
        return fit_bytes, fit_names[0]


# ─── tzone upload ─────────────────────────────────────────────────────────────

def upload_to_tzone(fit_bytes: bytes, filename: str, athlete_id: str, activity: dict) -> bool:
    """
    Hace POST multipart a /api/fit/upload.
    Verifica duplicado antes de subir usando garminActivityId.
    """
    url = f"{TZONE_API_URL}/api/fit/upload"
    garmin_activity_id = str(activity.get("activityId", ""))

    headers = {}
    if TZONE_API_KEY:
        headers["x-api-key"] = TZONE_API_KEY

    # ✅ Anti-duplicado: verificar si ya existe en tzone antes de subir
    if garmin_activity_id:
        try:
            check_url = f"{TZONE_API_URL}/api/fit/check-garmin/{garmin_activity_id}"
            check_resp = requests.get(check_url, headers=headers, timeout=10)
            if check_resp.status_code == 200:
                existing = check_resp.json()
                log.info("  ⏭️ Actividad %s ya existe en tzone (fileId: %s), omitiendo.",
                         garmin_activity_id, existing.get("fileId"))
                return True  # consideramos éxito, no es un error
        except requests.RequestException as e:
            log.warning("  ⚠️ No se pudo verificar duplicado: %s", e)

    files = {
        "file": (filename, fit_bytes, "application/octet-stream"),
    }

    data = {
        "userId": athlete_id,
        "source": "garmin-sync",
        "garminActivityId": garmin_activity_id,
        "activityName": activity.get("activityName", ""),
        "activityType": activity.get("activityType", {}).get("typeKey", ""),
    }

    log.info("  Subiendo a tzone: %s", url)
    try:
        resp = requests.post(url, headers=headers, files=files, data=data, timeout=60)
        if resp.status_code == 409:
            log.info("  ⏭️ Actividad ya procesada (HTTP 409), omitiendo.")
            return True
        if resp.ok:
            log.info("  ✅ Subido correctamente (HTTP %d)", resp.status_code)
            try:
                file_id = resp.json().get("fileId")
            except Exception:
                file_id = None

            if file_id:
                sync_url = f"{TZONE_API_URL}/api/fit/sync-activity/{file_id}"
                try:
                    sync_resp = requests.post(
                        sync_url,
                        headers={**headers, "Content-Type": "application/json"},
                        json={"userId": athlete_id},
                        timeout=30
                    )
                    if sync_resp.ok:
                        log.info("  ✅ Actividad sincronizada en calendario (HTTP %d)", sync_resp.status_code)
                    else:
                        log.warning("  ⚠️ sync-activity HTTP %d: %s", sync_resp.status_code, sync_resp.text[:200])
                except requests.RequestException as e:
                    log.warning("  ⚠️ Error en sync-activity: %s", e)
            else:
                log.warning("  ⚠️ No se obtuvo fileId, omitiendo sync-activity")
            return True
        else:
            log.error("  ❌ Error HTTP %d: %s", resp.status_code, resp.text[:300])
            return False
    except requests.RequestException as e:
        log.error("  ❌ Error de red: %s", e)
        return False


# ─── Ciclo principal ───────────────────────────────────────────────────────────

def sync_once(client: Garmin, hours: int, processed: set) -> set:
    """Ejecuta una ronda de sincronización. Retorna el set actualizado."""
    activities = fetch_recent_activities(client, hours)

    for activity in activities:
        activity_id = activity.get("activityId")
        if not activity_id:
            continue

        if str(activity_id) in processed:
            log.debug("Actividad %s ya procesada, omitiendo.", activity_id)
            continue

        activity_name = activity.get("activityName", "sin nombre")
        activity_type = activity.get("activityType", {}).get("typeKey", "unknown")
        log.info("Nueva actividad: [%s] %s (id=%s)", activity_type, activity_name, activity_id)

        try:
            fit_bytes, filename = download_fit(client, activity_id)
            success = upload_to_tzone(fit_bytes, filename, ATHLETE_ID, activity)
            if success:
                processed.add(str(activity_id))
                save_processed(processed)
        except Exception as e:
            log.error("Error procesando actividad %s: %s", activity_id, e)

    return processed


def main():
    parser = argparse.ArgumentParser(description="Sincroniza actividades Garmin → tzone")
    parser.add_argument("--hours",  type=int, default=24, help="Ventana de horas a buscar (default: 24)")
    parser.add_argument("--once",   action="store_true",  help="Ejecutar una sola vez y salir")
    parser.add_argument("--debug",  action="store_true",  help="Modo debug")
    args = parser.parse_args()

    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)

    # Validaciones
    missing = [v for v in ["GARMIN_EMAIL", "GARMIN_PASSWORD", "TZONE_ATHLETE_ID"]
               if not os.environ.get(v)]
    if missing:
        log.error("Faltan variables de entorno: %s", ", ".join(missing))
        log.error("Crea un archivo .env y ejecuta: source .env && python garmin_sync.py")
        exit(1)

    log.info("=== Garmin → tzone sync iniciado ===")
    log.info("API tzone : %s", TZONE_API_URL)
    log.info("Atleta ID : %s", ATHLETE_ID)
    log.info("Ventana   : últimas %d horas", args.hours)
    log.info("Modo      : %s", "una vez" if args.once else f"cada {POLL_INTERVAL_SECONDS}s")

    client = get_garmin_client()
    processed = load_processed()

    if args.once:
        sync_once(client, args.hours, processed)
        return

    # Loop continuo
    while True:
        try:
            processed = sync_once(client, args.hours, processed)
        except Exception as e:
            log.error("Error en ciclo de sync: %s", e)

        log.info("Próxima sincronización en %d segundos...", POLL_INTERVAL_SECONDS)
        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
