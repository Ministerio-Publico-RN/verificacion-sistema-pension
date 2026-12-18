"""
Conector modular para la base de datos PostgreSQL 'mpfn_maestras'.
Utiliza pg8000 (100% Python puro, sin binarios nativos, compatible con PyInstaller).

Resolución de credenciales (en orden de prioridad):
  1. Variables de entorno MAESTRAS_DB_* (o DB_*).
  2. Archivo externo '.env' o 'maestras_config.json' junto al .exe / raíz del proyecto.
  3. Archivo 'src/maestras_runtime.json' empaquetado en tiempo de build dentro del .exe.

Si no hay configuración o no hay conectividad de red, todas las funciones degradan
de forma segura sin bloquear la carga ni la consulta SBS.
"""
import os
import json
import sys

try:
    from paths import data_path, resource_path
except ImportError:
    from src.paths import data_path, resource_path

_CONFIG_CACHE = None
_CONFIG_LOADED = False


def _parse_dotenv(filepath):
    """Lee pares KEY=VALUE simples de un archivo .env sin dependencias externas."""
    env = {}
    if not os.path.exists(filepath):
        return env
    try:
        with open(filepath, 'r', encoding='utf-8-sig', errors='ignore') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, _, v = line.partition('=')
                k = k.strip()
                v = v.strip()
                if len(v) >= 2 and ((v[0] == '"' and v[-1] == '"') or (v[0] == "'" and v[-1] == "'")):
                    v = v[1:-1]
                env[k] = v
    except Exception:
        pass
    return env


def _load_json_file(filepath):
    if not os.path.exists(filepath):
        return {}
    try:
        with open(filepath, 'r', encoding='utf-8-sig') as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_maestras_config():
    """Carga y cachea los parámetros de conexión a mpfn_maestras."""
    global _CONFIG_CACHE, _CONFIG_LOADED
    if _CONFIG_LOADED:
        return _CONFIG_CACHE

    # Base desde archivo empaquetado en build (si existe dentro del .exe)
    bundled = _load_json_file(resource_path('src', 'maestras_runtime.json'))
    # Sobrescritura externa junto al .exe / raíz del proyecto
    ext_json = _load_json_file(data_path('maestras_config.json'))
    ext_env = _parse_dotenv(data_path('.env'))

    def _pick(env_key, json_key, fallback_env_key=None, default=''):
        val = os.environ.get(env_key)
        if val:
            return val
        if fallback_env_key and os.environ.get(fallback_env_key):
            return os.environ.get(fallback_env_key)
        if ext_env.get(env_key):
            return ext_env[env_key]
        if fallback_env_key and ext_env.get(fallback_env_key):
            return ext_env[fallback_env_key]
        if ext_json.get(json_key):
            return str(ext_json[json_key])
        if bundled.get(json_key):
            return str(bundled[json_key])
        return default

    host = _pick('MAESTRAS_DB_HOST', 'host', 'DB_HOST', '')
    port_raw = _pick('MAESTRAS_DB_PORT', 'port', 'DB_PORT', '5432')
    database = _pick('MAESTRAS_DB_DATABASE', 'database', None, 'mpfn_maestras')
    user = _pick('MAESTRAS_DB_USERNAME', 'user', 'DB_USERNAME', '')
    password = _pick('MAESTRAS_DB_PASSWORD', 'password', 'DB_PASSWORD', '')

    try:
        port = int(port_raw)
    except ValueError:
        port = 5432

    if host and user and database:
        _CONFIG_CACHE = {
            'host': host,
            'port': port,
            'database': database,
            'user': user,
            'password': password,
            'timeout': 6
        }
    else:
        _CONFIG_CACHE = None

    _CONFIG_LOADED = True
    return _CONFIG_CACHE


def _connect():
    cfg = get_maestras_config()
    if not cfg:
        return None
    try:
        import pg8000
    except ImportError:
        sys.stderr.write("[mpfn_maestras] Módulo pg8000 no disponible; se usará separación local.\n")
        return None

    return pg8000.connect(
        host=cfg['host'],
        port=cfg['port'],
        database=cfg['database'],
        user=cfg['user'],
        password=cfg['password'],
        timeout=cfg['timeout']
    )


def _normalize_dni(dni):
    s = str(dni or '').strip()
    if s.isdigit() and len(s) < 8:
        return s.zfill(8)
    return s


def lookup_trabajadores_by_dnis(dnis):
    """
    Consulta en una sola query (lote) los apellidos y nombres separados desde
    mpfn_maestras.trabajadores para una lista de DNIs.

    Retorna {dni_8dig: {'ape_paterno': ..., 'ape_materno': ..., 'nombres': ...}}.
    Si la BD no está configurada o no responde, devuelve {} sin interrumpir el flujo.
    """
    clean_dnis = sorted({_normalize_dni(d) for d in (dnis or []) if d})
    if not clean_dnis:
        return {}

    conn = None
    try:
        conn = _connect()
        if conn is None:
            return {}

        cur = conn.cursor()
        # También incluir variantes sin ceros a la izquierda por si hubiera registros antiguos
        query_dnis = list({d for d in clean_dnis} | {d.lstrip('0') for d in clean_dnis if d.startswith('0')})
        cur.execute(
            """
            SELECT dni, ape_pat_pe, ape_mat_pe, nom_emp_pe, desc_cort_regimen
            FROM trabajadores
            WHERE dni = ANY(%s)
            """,
            (query_dnis,)
        )

        result = {}
        for row in cur.fetchall():
            dni_val = _normalize_dni(row[0])
            pat = (row[1] or '').strip()
            mat = (row[2] or '').strip()
            nom = (row[3] or '').strip()
            reg_lab = (row[4] or '').strip()
            if dni_val and (pat or mat or reg_lab):
                result[dni_val] = {
                    'ape_paterno': pat,
                    'ape_materno': mat,
                    'nombres': nom,
                    'regimen_laboral': reg_lab
                }
        return result
    except Exception as e:
        sys.stderr.write(f"[mpfn_maestras] No se pudo consultar trabajadores en lote: {e}\n")
        return {}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def update_trabajador_nombres(dni, ape_paterno, ape_materno, nombres=None):
    """
    Actualiza ape_pat_pe, ape_mat_pe (y nom_emp_pe completo solo si estaba vacío)
    en mpfn_maestras.trabajadores tras una consulta exitosa en SBS.

    - Nunca inserta filas incompletas ni trunca nom_emp_pe a un solo nombre.
    - Solo ejecuta UPDATE si el DNI existe y algún campo difiere o estaba vacío.
    - Retorna True si actualizó al menos una fila, False en caso contrario.
    """
    dni_norm = _normalize_dni(dni)
    pat = (ape_paterno or '').strip().upper()
    mat = (ape_materno or '').strip().upper()
    nom = (nombres or '').strip().upper()

    if not dni_norm or not pat:
        return False

    conn = None
    try:
        conn = _connect()
        if conn is None:
            return False

        cur = conn.cursor()
        # Buscar coincidencia exacta o sin cero inicial
        candidates = [dni_norm]
        if dni_norm.startswith('0'):
            candidates.append(dni_norm.lstrip('0'))

        cur.execute(
            """
            UPDATE trabajadores
            SET
                ape_pat_pe = %s,
                ape_mat_pe = %s,
                nom_emp_pe = CASE
                    WHEN COALESCE(TRIM(nom_emp_pe), '') = '' AND %s <> '' THEN %s
                    ELSE nom_emp_pe
                END,
                updated_at = NOW()
            WHERE dni = ANY(%s)
              AND (
                  COALESCE(UPPER(TRIM(ape_pat_pe)), '') <> %s
                  OR COALESCE(UPPER(TRIM(ape_mat_pe)), '') <> %s
                  OR (COALESCE(TRIM(nom_emp_pe), '') = '' AND %s <> '')
              )
            """,
            (pat, mat, nom, nom, candidates, pat, mat, nom)
        )
        updated = cur.rowcount > 0
        conn.commit()
        if updated:
            print(f"[mpfn_maestras] Actualizado DNI {dni_norm}: ape_pat_pe='{pat}', ape_mat_pe='{mat}'")
        return updated
    except Exception as e:
        sys.stderr.write(f"[mpfn_maestras] No se pudo actualizar DNI {dni_norm}: {e}\n")
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
