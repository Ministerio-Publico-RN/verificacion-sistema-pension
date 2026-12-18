"""
Generador de reportes Excel nativos (.xlsx) usando openpyxl.
Garantiza que campos identificadores (DNI, CUSPP, celular) se escriban
estrictamente como texto ('@') preservando los ceros iniciales.
"""
import io
import re
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

try:
    from siga_parser import split_regimen_previsional, normalize_regimen_laboral
except ImportError:
    from src.siga_parser import split_regimen_previsional, normalize_regimen_laboral

TEXT_COLUMN_KEYS = {'dni', 'cuspp', 'cuspp_sbs', 'celular'}


def format_dni_str(dni):
    """Normaliza el DNI a string preservando todos los ceros iniciales (8 dígitos para DNI estándar)."""
    if dni is None:
        return ''
    s = re.sub(r'\.0+$', '', str(dni).strip())
    if s.isdigit() and len(s) < 8:
        return s.zfill(8)
    return s


def _extract_names(w):
    ape_pat = (w.get('ape_paterno') or w.get('paterno') or '').strip()
    ape_mat = (w.get('ape_materno') or w.get('materno') or '').strip()
    nombres = (w.get('nombres') or '').strip()
    if not nombres and w.get('primer_nombre'):
        nombres = f"{w.get('primer_nombre') or ''} {w.get('segundo_nombre') or ''}".strip()

    if not ape_pat and not ape_mat and (w.get('apellidos_nombres') or w.get('nombre_completo')):
        full = str(w.get('apellidos_nombres') or w.get('nombre_completo')).strip()
        if ',' in full:
            apels, noms = full.split(',', 1)
            parts = apels.strip().split()
            ape_pat = parts[0] if parts else ''
            ape_mat = ' '.join(parts[1:]) if len(parts) > 1 else ''
            nombres = noms.strip()
        else:
            parts = full.split()
            if len(parts) >= 3:
                ape_pat, ape_mat, nombres = parts[0], parts[1], ' '.join(parts[2:])
            elif parts:
                ape_pat, nombres = parts[0], ' '.join(parts[1:])
    return ape_pat, ape_mat, nombres


def _resolve_regimen_previsional(w):
    raw = w.get('raw_data') if isinstance(w.get('raw_data'), dict) else {}
    pea_reg = w.get('regi_pens_codigo') or raw.get('REGI_PENS_') or raw.get('REGI_PENS') or raw.get('REGIPENS')
    if pea_reg:
        prev = w.get('previsional_siga') or ''
        if not prev:
            p = w.get('previsiona_siga') or ''
            if p and p not in ('19990', '20530', '25897', 'E-19990', 'E-AFP', 'E-CM', 'EXONERA', '05188'):
                prev = p
        return str(pea_reg), str(prev)

    if w.get('regimen_siga') is not None or w.get('previsional_siga') is not None:
        return str(w.get('regimen_siga') or ''), str(w.get('previsional_siga') or '')

    return split_regimen_previsional(w.get('previsiona_siga') or '')


def _resolve_regimen_laboral(w):
    raw = w.get('raw_data') if isinstance(w.get('raw_data'), dict) else {}
    candidate = (
        w.get('regimen_laboral')
        or raw.get('DESC_REGL_')
        or raw.get('REGIMEN_LABORAL')
        or raw.get('REGIMEN LABORAL')
        or raw.get('REG_LABORAL')
        or raw.get('REGI_LABO_')
        or raw.get('REGI_LABO')
        or raw.get('DESC_CORT_REGIMEN')
        or ''
    )
    return normalize_regimen_laboral(candidate, origen=w.get('origen_planilla'))


def _build_columns(mode, visible_columns):
    is_simple = mode == 'consulta_simple'
    if is_simple:
        return [
            ('dni', 'DNI', lambda w, idx: format_dni_str(w.get('dni'))),
            ('nombres', 'NOMBRES', lambda w, idx: _extract_names(w)[2]),
            ('ape_paterno', 'APELLIDO PATERNO', lambda w, idx: _extract_names(w)[0]),
            ('ape_materno', 'APELLIDO MATERNO', lambda w, idx: _extract_names(w)[1]),
            ('regimen_laboral', 'REGIMEN LABORAL', lambda w, idx: _resolve_regimen_laboral(w) or '-'),
            ('cuspp_sbs', 'CUSP (SBS)', lambda w, idx: str((w.get('sbs_resultado') or {}).get('cuspp') or '-')),
            ('afp_sbs', 'AFP (SBS)', lambda w, idx: str((w.get('sbs_resultado') or {}).get('afp') or ('NO REGISTRADO' if w.get('sbs_resultado') else 'SIN CONSULTAR'))),
            ('fec_afil_sbs', 'FECHA DE AFILIACIÓN (SBS)', lambda w, idx: str((w.get('sbs_resultado') or {}).get('fecha_afiliacion') or '-')),
            ('estado_sbs', 'ESTADO SBS', lambda w, idx: str(w.get('semaforo_texto') or w.get('semaforo') or '').replace('\n', ' ')),
        ]

    vis = visible_columns if isinstance(visible_columns, dict) else {}
    all_defs = [
        ('num', 'N°', lambda w, idx: w.get('num') if w.get('num') is not None else idx),
        ('dni', 'DNI', lambda w, idx: format_dni_str(w.get('dni'))),
        ('worker', 'APELLIDOS Y NOMBRES', lambda w, idx: str(w.get('apellidos_nombres') or w.get('nombre_completo') or '')),
        ('regimen_laboral', 'REGIMEN LABORAL', lambda w, idx: _resolve_regimen_laboral(w)),
        ('regimen', 'REGIMEN SIGA', lambda w, idx: _resolve_regimen_previsional(w)[0]),
        ('previsional', 'PREVISIONAL SIGA', lambda w, idx: _resolve_regimen_previsional(w)[1]),
        ('afiliacion', 'FECHA AFILIACION SIGA', lambda w, idx: str(w.get('afiliacion_siga') or '')),
        ('cuspp', 'CUSPP', lambda w, idx: str(w.get('cuspp_siga') or (w.get('sbs_resultado') or {}).get('cuspp') or '')),
        ('sbs', 'CONSULTA SBS', lambda w, idx: str((w.get('sbs_resultado') or {}).get('afp') or ('CONSULTADO' if w.get('sbs_resultado') else 'SIN CONSULTAR'))),
        ('semaforo', 'ESTADO VALIDACION', lambda w, idx: str(w.get('semaforo_texto') or w.get('semaforo') or 'PENDIENTE').replace('\n', ' ')),
        ('afpnet', 'CONSULTA AFPNET', lambda w, idx: str((w.get('afpnet_resultado') or {}).get('afp') or (w.get('afpnet_resultado') or {}).get('estado') or '-')),
        ('nacim', 'FECHA NACIMIENTO', lambda w, idx: str(w.get('fecha_nacimiento') or '')),
        ('cargo', 'CARGO / DEPENDENCIA', lambda w, idx: str(w.get('cargo') or '')),
        ('email', 'CORREO', lambda w, idx: str(w.get('email') or '')),
        ('celular', 'CELULAR', lambda w, idx: str(w.get('celular') or '')),
        ('origen', 'ORIGEN PLANILLA', lambda w, idx: str(w.get('origen_planilla') or '')),
    ]
    # Las columnas por defecto visibles si no vienen explícitamente en False;
    # las opcionales (email/celular/origen) solo si están explícitamente en True.
    optional_hidden = {'email', 'celular', 'origen'}
    active = []
    for col in all_defs:
        key = col[0]
        if key in optional_hidden:
            if vis.get(key) is True:
                active.append(col)
        else:
            if vis.get(key) is not False:
                active.append(col)
    return active


def generate_report_xlsx(workers, visible_columns=None, mode=None):
    """Genera un libro Excel .xlsx en memoria y devuelve sus bytes."""
    active_cols = _build_columns(mode, visible_columns)
    if not active_cols:
        raise ValueError("No hay columnas seleccionadas para exportar.")

    wb = Workbook()
    ws = wb.active
    ws.title = "Consulta Simple SBS" if mode == 'consulta_simple' else "Reporte Previsional"

    header_fill = PatternFill(start_color="0F1F38", end_color="0F1F38", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    body_font = Font(name="Calibri", size=10, color="1E293B")
    thin_side = Side(border_style="thin", color="D1D5DB")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    col_widths = [len(label) + 4 for _, label, _ in active_cols]

    # Cabecera
    for col_idx, (_, label, _) in enumerate(active_cols, start=1):
        cell = ws.cell(row=1, column=col_idx, value=label)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = cell_border
    ws.row_dimensions[1].height = 24

    # Filas de datos
    for row_idx, worker in enumerate(workers, start=2):
        is_zebra = (row_idx % 2 == 1)
        for col_idx, (key, _, getter) in enumerate(active_cols, start=1):
            val = getter(worker, row_idx - 1)
            if key in TEXT_COLUMN_KEYS:
                str_val = '' if val is None else str(val)
                cell = ws.cell(row=row_idx, column=col_idx)
                cell.value = str_val
                cell.data_type = 's'
                cell.number_format = '@'
                cell.alignment = Alignment(horizontal="center", vertical="center")
                display_len = len(str_val)
            elif key == 'num' and isinstance(val, int):
                cell = ws.cell(row=row_idx, column=col_idx, value=val)
                cell.alignment = Alignment(horizontal="center", vertical="center")
                display_len = len(str(val))
            else:
                str_val = '' if val is None else str(val)
                cell = ws.cell(row=row_idx, column=col_idx, value=str_val)
                cell.alignment = Alignment(horizontal="left", vertical="center")
                display_len = len(str_val)

            cell.font = body_font
            cell.border = cell_border
            if is_zebra:
                cell.fill = zebra_fill

            if display_len + 3 > col_widths[col_idx - 1]:
                col_widths[col_idx - 1] = min(display_len + 3, 52)

    # Ajuste de anchos, congelar encabezados y autofiltro
    for col_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = max(width, 10)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(active_cols))}{max(len(workers) + 1, 1)}"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
