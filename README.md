# garmin-sync → tzone

Servicio que descarga automáticamente actividades nuevas desde Garmin Connect
y las envía al backend de tzone vía `/api/fit/upload`, eliminando la carga manual.

## Arquitectura

```
[Reloj Garmin] → sync → [Garmin Connect]
                               ↓  (cada 5 min)
                        [garmin_sync.py]
                               ↓  POST multipart
                        [tzone /api/fit/upload]
                               ↓
                        [procesamiento FIT existente]
```

## Instalación en el servidor (Linux)

```bash
# 1. Clonar / copiar los archivos al servidor
mkdir -p /home/tzone/garmin-sync
cd /home/tzone/garmin-sync

# 2. Crear entorno virtual
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 3. Configurar variables
cp .env.example .env
nano .env   # completar GARMIN_EMAIL, GARMIN_PASSWORD, TZONE_ATHLETE_ID, etc.

# 4. Primera ejecución (para generar los tokens OAuth)
#    Si Garmin pide MFA, lo ingresás por consola esta primera vez.
#    Después los tokens se reutilizan automáticamente.
source .env && python garmin_sync.py --once --hours 48

# 5. Instalar como servicio systemd
sudo cp garmin-tzone-sync.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable garmin-tzone-sync
sudo systemctl start garmin-tzone-sync

# Ver logs en tiempo real
sudo journalctl -u garmin-tzone-sync -f
```

## Variables de entorno

| Variable          | Requerida | Descripción                                              |
|-------------------|-----------|----------------------------------------------------------|
| GARMIN_EMAIL      | ✅        | Email de la cuenta Garmin Connect                        |
| GARMIN_PASSWORD   | ✅        | Contraseña Garmin Connect                                |
| TZONE_ATHLETE_ID  | ✅        | ID del atleta en tzone al que se asignan los FIT         |
| TZONE_API_URL     | ✅        | URL base del backend (prod: https://tzone-web-backend-1-2ev5.onrender.com) |
| TZONE_API_KEY     | ❌        | API key interna si el endpoint lo requiere               |
| POLL_INTERVAL     | ❌        | Segundos entre chequeos (default: 300)                   |
| GARMIN_DATA_DIR   | ❌        | Donde guardar tokens y registro (default: ~/.garmin-tzone) |

## Comandos útiles

```bash
# Sync manual, últimas 24h
python garmin_sync.py --once

# Sync manual, últimas 72h (útil para recuperar actividades perdidas)
python garmin_sync.py --once --hours 72

# Correr en modo loop (igual que el servicio)
python garmin_sync.py

# Ver actividades ya procesadas
cat ~/.garmin-tzone/processed_activities.json

# Resetear (reprocesar todo)
rm ~/.garmin-tzone/processed_activities.json
```

## Múltiples atletas

Si varios atletas tienen su propia cuenta Garmin, correr una instancia por atleta:

```bash
GARMIN_EMAIL=atleta1@mail.com TZONE_ATHLETE_ID=id1 python garmin_sync.py --once
GARMIN_EMAIL=atleta2@mail.com TZONE_ATHLETE_ID=id2 python garmin_sync.py --once
```

O crear múltiples servicios systemd con distintos `EnvironmentFile`.

## GitHub Actions

El workflow incluido queda como ejecución manual (`workflow_dispatch`).
No queda programado por defecto porque Garmin Connect puede requerir MFA y
los runners de GitHub Actions no conservan tokens locales entre ejecuciones.

Para ejecutarlo manualmente desde Actions, configurar estos secrets:

| Secret            | Descripción                                      |
|-------------------|--------------------------------------------------|
| GARMIN_EMAIL      | Email Garmin Connect                             |
| GARMIN_PASSWORD   | Contraseña Garmin Connect                        |
| TZONE_ATHLETE_ID  | ID del atleta en tzone                           |
| TZONE_API_URL     | https://tzone-web-backend-1-2ev5.onrender.com    |
| TZONE_API_KEY     | API key interna si el backend la exige           |

Para sincronización continua en producción, se recomienda `systemd` en un
servidor controlado, porque ahí sí se mantienen tokens OAuth persistentes en
`GARMIN_DATA_DIR`.

## Notas importantes

- `garth` está **deprecado**. Este servicio usa `python-garminconnect` (cyberjunky)
  que ya implementa el nuevo flujo DI OAuth de Garmin.
- Los tokens se auto-renuevan. Solo necesitás ingresar usuario/contraseña
  (y MFA si aplica) la **primera vez**.
- Si Garmin cambia su API de nuevo, actualizar con `pip install --upgrade garminconnect`.
