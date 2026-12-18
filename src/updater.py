"""
Módulo de Actualización Automática para Verificación Previsional (MPFN)
Permite consultar GitHub Releases para detectar nuevas versiones y reemplazar
de forma atómica y desatendida el ejecutable .exe en Windows.
"""
import os
import sys
import json
import time
import re
import glob
import base64
import shutil
import urllib.request
import urllib.error
import subprocess
import threading
try:
    from paths import is_frozen
except ImportError:
    from src.paths import is_frozen

CURRENT_VERSION = "1.0.23"
GITHUB_REPO = "Ministerio-Publico-RN/verificacion-sistema-pension"


def parse_version(v_str):
    """Convierte un string de versión (ej: 'v1.2.3' o '1.0.0') a tupla de enteros."""
    if not v_str:
        return (0, 0, 0)
    cleaned = re.sub(r'^[vV]', '', str(v_str).strip())
    parts = []
    for p in cleaned.split('.'):
        num = re.sub(r'\D', '', p)
        parts.append(int(num) if num else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def check_for_updates():
    """
    Consulta la API de GitHub Releases para obtener la última versión disponible.
    Compara con CURRENT_VERSION.
    """
    url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    headers = {
        'User-Agent': 'MPFN-Verificacion-Previsional-Updater',
        'Accept': 'application/vnd.github.v3+json'
    }

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            if resp.status != 200:
                return {
                    'has_update': False,
                    'current_version': CURRENT_VERSION,
                    'latest_version': CURRENT_VERSION,
                    'error': f"HTTP {resp.status}"
                }
            data = json.loads(resp.read().decode('utf-8'))
    except Exception as e:
        return {
            'has_update': False,
            'current_version': CURRENT_VERSION,
            'latest_version': CURRENT_VERSION,
            'error': str(e)
        }

    latest_tag = data.get('tag_name', '')
    latest_version = parse_version(latest_tag)
    curr_version = parse_version(CURRENT_VERSION)

    has_update = latest_version > curr_version

    exe_asset = None
    assets = data.get('assets', [])
    for asset in assets:
        name = asset.get('name', '')
        if name.endswith('.exe'):
            exe_asset = asset
            break

    download_url = exe_asset.get('browser_download_url') if exe_asset else None
    size_mb = round(exe_asset.get('size', 0) / (1024 * 1024), 1) if exe_asset else 0

    return {
        'has_update': has_update,
        'current_version': CURRENT_VERSION,
        'latest_version': latest_tag.lstrip('vV') or CURRENT_VERSION,
        'release_name': data.get('name', latest_tag),
        'release_notes': data.get('body', ''),
        'download_url': download_url,
        'asset_name': exe_asset.get('name') if exe_asset else None,
        'size_mb': size_mb,
        'published_at': data.get('published_at', ''),
        'html_url': data.get('html_url', f"https://github.com/{GITHUB_REPO}/releases")
    }


def apply_update(download_url=None):
    """
    Descarga la nueva versión del .exe a un archivo temporal (.update) y lo valida.
    No mata el proceso inmediatamente para permitir que el usuario vea la confirmación.
    """
    if not is_frozen():
        return {
            'success': False,
            'message': 'La actualización automática solo está disponible ejecutando la aplicación desde el archivo .exe compilado. En entorno de desarrollo utilice git pull.'
        }

    if not download_url:
        check_res = check_for_updates()
        download_url = check_res.get('download_url')
        if not download_url:
            return {
                'success': False,
                'message': 'No se encontró un archivo .exe en el último release de GitHub para descargar.'
            }

    exe_path = os.path.abspath(sys.executable)
    exe_dir = os.path.dirname(exe_path)
    exe_name = os.path.basename(exe_path)
    temp_new_exe = os.path.join(exe_dir, f"{exe_name}.update")

    try:
        req = urllib.request.Request(
            download_url,
            headers={'User-Agent': 'MPFN-Verificacion-Previsional-Updater'}
        )
        with urllib.request.urlopen(req, timeout=180) as resp, open(temp_new_exe, 'wb') as out_file:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out_file.write(chunk)
    except Exception as e:
        if os.path.exists(temp_new_exe):
            try:
                os.remove(temp_new_exe)
            except Exception:
                pass
        return {
            'success': False,
            'message': f"Error al descargar la actualización: {str(e)}"
        }

    try:
        downloaded_size = os.path.getsize(temp_new_exe)
        if downloaded_size < 5 * 1024 * 1024:
            os.remove(temp_new_exe)
            return {
                'success': False,
                'message': 'El archivo descargado está incompleto o dañado.'
            }
        with open(temp_new_exe, 'rb') as f:
            magic = f.read(2)
        if magic != b'MZ':
            os.remove(temp_new_exe)
            return {
                'success': False,
                'message': 'El archivo descargado no es un ejecutable válido de Windows.'
            }
    except Exception as e:
        return {'success': False, 'message': f"Error al validar archivo descargado: {e}"}

    return {
        'success': True,
        'message': 'Actualización descargada con éxito. Listo para aplicar y reiniciar.'
    }


def _clean_pyinstaller_env():
    """
    Construye una copia del entorno limpia de variables internas de PyInstaller
    (_PYI_*, _MEI*, PYTHONHOME, PYTHONPATH, TCL_LIBRARY, TK_LIBRARY).
    Sin esta limpieza, relanzar un --onefile desde un proceso hijo hereda
    _PYI_PARENT_PROCESS_LEVEL / _PYI_ARCHIVE_FILE y falla al arrancar la nueva versión.
    """
    env = os.environ.copy()
    drop_prefixes = ('_PYI_', '_MEI')
    drop_exact = {'PYTHONHOME', 'PYTHONPATH', 'TCL_LIBRARY', 'TK_LIBRARY'}
    for k in list(env.keys()):
        ku = k.upper()
        if ku in drop_exact or ku.startswith(drop_prefixes):
            env.pop(k, None)
    return env


def _get_powershell_path():
    ps = shutil.which('powershell.exe') or shutil.which('powershell')
    if ps:
        return ps
    sys_root = os.environ.get('SystemRoot', r'C:\Windows')
    default_ps = os.path.join(sys_root, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    return default_ps if os.path.exists(default_ps) else None


def _ps_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def _append_updater_log(log_path, message):
    try:
        ts = time.strftime('%Y-%m-%d %H:%M:%S')
        with open(log_path, 'a', encoding='utf-8', errors='replace') as f:
            f.write(f"[{ts}] {message}\n")
    except Exception:
        pass


def cleanup_old_update_files(exe_dir, exe_name):
    """Elimina silenciosamente restos de actualizaciones previas (.old, .bat temporales)."""
    patterns = [
        os.path.join(exe_dir, f"{exe_name}.old*"),
        os.path.join(exe_dir, "_updater_swap.bat"),
        os.path.join(exe_dir, "_startup_swap.bat"),
    ]
    for pattern in patterns:
        for path in glob.glob(pattern):
            try:
                os.remove(path)
            except Exception:
                pass


def _swap_executable_in_place(exe_path, temp_new_exe, log_path):
    """
    Reemplaza el ejecutable de forma atómica EN CALIENTE desde Python.
    En Windows NTFS no se puede eliminar un .exe en ejecución, pero SÍ se puede
    renombrar (.exe -> .exe.old) y mover de inmediato .exe.update -> .exe
    mientras el proceso actual sigue vivo. Así el nuevo binario queda instalado
    al 100% antes incluso de cerrar la aplicación.
    """
    if not os.path.exists(temp_new_exe):
        raise FileNotFoundError("No se encontró el archivo de actualización descargado (.update).")
    if os.path.getsize(temp_new_exe) < 5 * 1024 * 1024:
        raise ValueError("El archivo .update está incompleto.")
    with open(temp_new_exe, 'rb') as f:
        if f.read(2) != b'MZ':
            raise ValueError("El archivo .update no tiene cabecera válida de ejecutable Windows.")

    old_exe_path = f"{exe_path}.old"
    if os.path.exists(old_exe_path):
        try:
            os.remove(old_exe_path)
        except Exception:
            old_exe_path = f"{exe_path}.old.{int(time.time())}"

    _append_updater_log(log_path, f"Renombrando ejecutable actual -> {os.path.basename(old_exe_path)}")
    os.replace(exe_path, old_exe_path)
    try:
        _append_updater_log(log_path, f"Promoviendo {os.path.basename(temp_new_exe)} -> {os.path.basename(exe_path)}")
        os.replace(temp_new_exe, exe_path)
    except Exception as move_err:
        # Rollback inmediato para nunca dejar al usuario sin .exe
        _append_updater_log(log_path, f"Error al mover .update -> .exe ({move_err}); revirtiendo rollback...")
        try:
            os.replace(old_exe_path, exe_path)
        except Exception:
            pass
        raise move_err

    _append_updater_log(log_path, "Reemplazo atómico en disco completado con éxito.")
    return old_exe_path


def _spawn_post_exit_helper(exe_path, old_exe_path, log_path, relaunch=False):
    """
    Lanza un proceso auxiliar independiente (sin flags incompatibles ni variables
    de PyInstaller) que espera a que terminen tanto el proceso Python como el
    bootloader padre de PyInstaller, elimina el .exe.old y, si relaunch=True,
    inicia la nueva versión del ejecutable en una ventana limpia.
    """
    exe_dir = os.path.dirname(exe_path)
    pids = [os.getpid()]
    try:
        ppid = os.getppid()
        if ppid and ppid != pids[0]:
            pids.append(ppid)
    except Exception:
        pass

    clean_env = _clean_pyinstaller_env()
    # NO combinar DETACHED_PROCESS con CREATE_NO_WINDOW (son mutuamente excluyentes en Win32)
    base_flags = 0
    if hasattr(subprocess, 'CREATE_NEW_PROCESS_GROUP'):
        base_flags |= subprocess.CREATE_NEW_PROCESS_GROUP
    if hasattr(subprocess, 'CREATE_NO_WINDOW'):
        base_flags |= subprocess.CREATE_NO_WINDOW
    breakaway = getattr(subprocess, 'CREATE_BREAKAWAY_FROM_JOB', 0x01000000)

    ps_cmd = _get_powershell_path()
    if ps_cmd:
        pids_ps = ",".join(str(p) for p in pids)
        relaunch_ps = (
            f"Start-Process -FilePath {_ps_quote(exe_path)} -WorkingDirectory {_ps_quote(exe_dir)}; "
            f"Add-Content -LiteralPath {_ps_quote(log_path)} -Value ('[' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '] Nueva version iniciada.') -ErrorAction SilentlyContinue"
            if relaunch else ""
        )
        ps_script = (
            f"$oldPids = @({pids_ps}); "
            "for ($i = 0; $i -lt 40; $i++) { "
            "  $alive = $false; "
            "  foreach ($p in $oldPids) { if ($p -gt 0 -and (Get-Process -Id $p -ErrorAction SilentlyContinue)) { $alive = $true } }; "
            "  if (-not $alive) { break }; "
            "  Start-Sleep -Milliseconds 500 "
            "}; "
            "Start-Sleep -Milliseconds 600; "
            f"for ($j = 0; $j -lt 10; $j++) {{ "
            f"  if (-not (Test-Path -LiteralPath {_ps_quote(old_exe_path)})) {{ break }}; "
            f"  Remove-Item -LiteralPath {_ps_quote(old_exe_path)} -Force -ErrorAction SilentlyContinue; "
            "  Start-Sleep -Milliseconds 400 "
            "}; "
            + relaunch_ps
        )
        encoded = base64.b64encode(ps_script.encode('utf-16le')).decode('ascii')
        cmd = [ps_cmd, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', encoded]
    else:
        # Fallback ultra simple si PowerShell no existiera (rutas embebidas, sin argumentos con espacios en cmd /c)
        bat_path = os.path.join(exe_dir, "_updater_swap.bat")
        relaunch_line = f'start "" /D "{exe_dir}" "{exe_path}"\r\n' if relaunch else ''
        bat_content = (
            "@echo off\r\n"
            "ping 127.0.0.1 -n 4 >nul\r\n"
            f'del /f /q "{old_exe_path}" >nul 2>&1\r\n'
            f"{relaunch_line}"
            '(goto) 2>nul & del "%~f0"\r\n'
        )
        with open(bat_path, 'w', encoding='latin-1', errors='replace') as f:
            f.write(bat_content)
        comspec = os.environ.get('COMSPEC', r'C:\Windows\System32\cmd.exe')
        cmd = [comspec, '/c', bat_path]

    # Intentar primero con CREATE_BREAKAWAY_FROM_JOB (evita que un Job Object del padre mate al helper)
    for flags in (base_flags | breakaway, base_flags):
        try:
            subprocess.Popen(
                cmd,
                cwd=exe_dir,
                env=clean_env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
                close_fds=True
            )
            return True
        except OSError:
            continue
    return False


def check_and_apply_pending_update_on_startup():
    """
    1. Limpia archivos residuales (.exe.old, scripts temporales) de actualizaciones previas.
    2. Si existe un archivo .exe.update pendiente (ej. de una versión anterior), aplica
       el reemplazo atómico en Python y relanza la nueva versión limpiamente.
    """
    if not is_frozen():
        return False

    exe_path = os.path.abspath(sys.executable)
    exe_dir = os.path.dirname(exe_path)
    exe_name = os.path.basename(exe_path)
    temp_new_exe = os.path.join(exe_dir, f"{exe_name}.update")
    log_path = os.path.join(exe_dir, "updater.log")

    # Siempre limpiar residuos de actualizaciones ya aplicadas
    cleanup_old_update_files(exe_dir, exe_name)

    if not os.path.exists(temp_new_exe):
        return False

    try:
        if os.path.getsize(temp_new_exe) < 5 * 1024 * 1024:
            os.remove(temp_new_exe)
            return False
    except Exception:
        return False

    print("===========================================================")
    print(" [ACTUALIZACIÓN PENDIENTE DETECTADA]")
    print(" Se encontró una versión descargada lista para instalar.")
    print(" Aplicando actualización y reiniciando el sistema...")
    print("===========================================================")

    try:
        old_exe_path = _swap_executable_in_place(exe_path, temp_new_exe, log_path)
        _spawn_post_exit_helper(exe_path, old_exe_path, log_path, relaunch=True)
        time.sleep(0.3)
        os._exit(0)
    except Exception as e:
        _append_updater_log(log_path, f"[STARTUP] Error aplicando actualización pendiente: {e}")
        sys.stderr.write(f"[UPDATER] Error en startup auto-swap: {e}\n")
        return False


def finalize_and_exit(relaunch=False):
    """
    Aplica el reemplazo atómico del ejecutable descargado (.exe -> .exe.old y
    .exe.update -> .exe) ANTES de cerrar la aplicación, lanza el helper limpio
    de limpieza/reinicio y finaliza el proceso actual.
    """
    if not is_frozen():
        return {'success': False, 'message': 'Solo disponible en ejecutable compilado.'}

    exe_path = os.path.abspath(sys.executable)
    exe_dir = os.path.dirname(exe_path)
    exe_name = os.path.basename(exe_path)
    temp_new_exe = os.path.join(exe_dir, f"{exe_name}.update")
    log_path = os.path.join(exe_dir, "updater.log")

    if not os.path.exists(temp_new_exe):
        return {'success': False, 'message': 'No se encontró el archivo de actualización descargado.'}

    try:
        old_exe_path = _swap_executable_in_place(exe_path, temp_new_exe, log_path)
    except Exception as e:
        _append_updater_log(log_path, f"[FINALIZE] Error en reemplazo atómico: {e}")
        return {'success': False, 'message': f"No se pudo reemplazar el ejecutable: {str(e)}"}

    try:
        _spawn_post_exit_helper(exe_path, old_exe_path, log_path, relaunch=bool(relaunch))
    except Exception as e:
        _append_updater_log(log_path, f"[FINALIZE] Advertencia al lanzar helper post-salida: {e}")
        sys.stderr.write(f"[UPDATER] Advertencia al lanzar helper: {e}\n")

    # Dar tiempo a que la respuesta HTTP llegue al navegador antes de terminar el proceso
    def _delayed_exit():
        time.sleep(0.6)
        os._exit(0)

    threading.Thread(target=_delayed_exit, daemon=True).start()

    return {
        'success': True,
        'message': 'Ejecutable actualizado correctamente. Reiniciando aplicación...' if relaunch else 'Ejecutable actualizado correctamente. La aplicación se cerrará.'
    }

