"""
Separación inteligente de apellidos compuestos (hispanoamericanos/peruanos)
y generación de candidatos progresivos para búsquedas en el portal SBS.
"""
import re
import unicodedata

# Partículas que se unen a la palabra siguiente formando parte del mismo apellido o nombre
CONNECTOR_PARTICLES = {
    'DE', 'DEL', 'LA', 'LAS', 'LOS', 'EL',
    'DA', 'DAS', 'DO', 'DOS', 'DI', 'DU', 'DES', 'LE', 'LES',
    'Y', 'I', 'E', 'VDA', 'VIUDA'
}

# Prefijos de apellidos/nombres compuestos que no van solos sin su sustantivo
PREFIX_PARTICLES = {
    'SAN', 'SANTA', 'SANTO', 'MC', 'MAC', 'VAN', 'VON', 'VANDER',
    'ST', 'SAINT', 'AL'
}

ALL_PARTICLES = CONNECTOR_PARTICLES | PREFIX_PARTICLES

# Partículas que NO pueden quedar colgando al final de un candidato de primer nombre en SBS
TRAILING_NAME_PARTICLES = CONNECTOR_PARTICLES | {
    'SAN', 'SANTA', 'SANTO', 'MC', 'MAC', 'VAN', 'VON', 'SAINT'
}

# Prefijos de régimen SPP en SIGA
_SPP_MARKERS = ('INTEGRA', 'PRIMA', 'PROFUTURO', 'HABITAT', '25897', 'E-AFP', 'E-CM', 'SPP')


def _normalize_token(word):
    """Normaliza una palabra a mayúsculas sin tildes ni puntuación para comparar partículas."""
    s = unicodedata.normalize('NFD', str(word or '').strip().upper())
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^A-ZÑ]', '', s)


def _preprocess_tokens(text):
    """Normaliza variantes como 'VDA.DE' o 'SAINT- PERE' antes de separar palabras."""
    if not text:
        return []
    s = str(text).strip()
    # Separar VDA.DE -> VDA. DE
    s = re.sub(r'\b(VDA\.?)\s*(DE)\b', r'\1 \2', s, flags=re.IGNORECASE)
    # Normalizar guiones con espacio alrededor (ej. "SAINT- PERE" -> "SAINT PERE")
    s = re.sub(r'\s*-\s+', ' ', s)
    s = re.sub(r'\s+-\s*', ' ', s)
    return [w for w in s.split() if w]


def has_name_particles(nombres_str):
    """Indica si el nombre contiene partículas típicas de nombres compuestos (ej. MARIA DEL SOCORRO)."""
    tokens = _preprocess_tokens(nombres_str)
    if len(tokens) < 2:
        return False
    return any(_normalize_token(t) in TRAILING_NAME_PARTICLES for t in tokens)


def split_apellidos_inteligente(apellidos_str):
    """
    Separa una cadena con ambos apellidos juntos (ej. 'DE LA CRUZ VARGAS' o
    'PARRA DE LA PUENTE' o 'GOMEZ SANCHEZ SOTO') en (ape_paterno, ape_materno, is_ambiguous).

    - is_ambiguous=True cuando hay >=3 palabras y la frontera entre paterno y materno
      no puede deducirse de forma inequívoca por partículas (ej. 'GOMEZ SANCHEZ SOTO'
      o 'PONCE DE LEON VARGAS'), para habilitar reintento alternativo en SBS si falla.
    """
    words = _preprocess_tokens(apellidos_str)
    n = len(words)
    if n == 0:
        return '', '', False
    if n == 1:
        return words[0], '', False
    if n == 2:
        return words[0], words[1], False

    norm = [_normalize_token(w) for w in words]

    # 1. Caso: el apellido paterno empieza con partículas (ej. DE LA CRUZ VARGAS, DEL AGUILA TORRES, SANTA CRUZ PEREZ)
    if norm[0] in ALL_PARTICLES:
        idx = 0
        while idx < n - 1 and norm[idx] in ALL_PARTICLES:
            idx += 1
        # Consumir el sustantivo que cierra el prefijo
        end_pat = idx + 1
        if end_pat < n:
            ape_pat = ' '.join(words[:end_pat])
            ape_mat = ' '.join(words[end_pat:])
            # Si aún quedan >2 palabras en materno sin partículas claras, marcar ambiguo
            rem_norm = norm[end_pat:]
            ambiguous = len(rem_norm) >= 2 and not any(t in ALL_PARTICLES for t in rem_norm)
            return ape_pat, ape_mat, ambiguous

    # 2. Caso: conector interno después de la 1ª palabra (ej. PONCE DE LEON VARGAS vs PARRA DE LA PUENTE)
    if norm[1] in {'DE', 'DEL', 'DA', 'DO', 'DOS', 'DI', 'Y', 'VDA', 'VIUDA'}:
        # Si es "AP1 VDA. DE AP3 ..." o "AP1 DE AP3" al final, todo desde pos 1 es materno/casada
        if norm[1] in {'VDA', 'VIUDA'}:
            return words[0], ' '.join(words[1:]), False

        # Contar cuántas palabras abarca el grupo conector desde pos 1 (ej. DE LA PUENTE = 3 palabras)
        j = 1
        while j < n - 1 and norm[j] in ALL_PARTICLES:
            j += 1
        group_end = j + 1  # incluye el sustantivo después del conector

        if group_end == n:
            # Ej: PARRA DE LA PUENTE -> pat="PARRA", mat="DE LA PUENTE"
            return words[0], ' '.join(words[1:]), False
        else:
            # Ej: PONCE DE LEON VARGAS -> podría ser ("PONCE DE LEON", "VARGAS") o ("PONCE", "DE LEON VARGAS")
            return ' '.join(words[:group_end]), ' '.join(words[group_end:]), True

    # 3. Caso: el materno comienza con prefijo compuesto o tiene partícula interna en pos >= 2
    # Ej: AGUILAR SANTA CRUZ, AGUILAR PONCE DE LEON, ABAD OVALLE DE AGUILAR
    if any(t in ALL_PARTICLES for t in norm[1:]):
        return words[0], ' '.join(words[1:]), False

    # 4. Caso: 3 o más palabras sin ninguna partícula (ej. GOMEZ SANCHEZ SOTO, ACTIS CAPORALE FLORES)
    # Por defecto en Perú suele ser 1 palabra paterno + compuesto materno o compuesto paterno + 1 materno:
    # devolvemos el corte 1 | resto como primario y marcamos ambiguo=True para probar resto | 1 en SBS.
    return words[0], ' '.join(words[1:]), True


def build_surname_candidates(ape_pat, ape_mat, apellidos_raw='', is_ambiguous=False, allow_married_fallback=False):
    """
    Construye lista ordenada y sin duplicados de tuplas (ape_paterno, ape_materno)
    a intentar en SBS si la búsqueda principal no arroja resultados.
    """
    candidates = []

    def _add(p, m):
        p_c = (p or '').strip()
        m_c = (m or '').strip()
        if p_c and (p_c, m_c) not in candidates:
            candidates.append((p_c, m_c))

    _add(ape_pat, ape_mat)

    if is_ambiguous and apellidos_raw:
        words = _preprocess_tokens(apellidos_raw)
        n = len(words)
        if n >= 3:
            # Probar corte alternativo: (primeras 2 palabras, resto) y (primeras n-1, última)
            _add(' '.join(words[:2]), ' '.join(words[2:]))
            _add(' '.join(words[:-1]), words[-1])
            _add(words[0], ' '.join(words[1:]))

    # Fallback para apellidos de casada/viudez (ej. "OVALLE DE AGUILAR" -> "OVALLE")
    if allow_married_fallback and ape_mat:
        mat_words = _preprocess_tokens(ape_mat)
        if len(mat_words) >= 3:
            norm_m = [_normalize_token(w) for w in mat_words]
            for idx in range(1, len(norm_m) - 1):
                if norm_m[idx] in {'VDA', 'VIUDA', 'DE'}:
                    base_mat = ' '.join(mat_words[:idx]).strip()
                    if base_mat:
                        _add(ape_pat, base_mat)
                    break

    return candidates


def build_name_candidates(nombres_str, primer_nombre_hint='', allow_escalation=True):
    """
    Genera la secuencia de valores para el campo 'Primer Nombre' en SBS
    (dejando siempre 'Segundo Nombre' vacío, porque es opcional en el portal).

    - Comienza por la primera palabra (o el primer_nombre_hint si ya fue verificado antes).
    - Si allow_escalation=True, agrega progresivamente 1ª+2ª, 1ª+2ª+3ª...
      evitando cortar a mitad de una partícula (ej. 'MARIA DEL SOCORRO' -> ['MARIA', 'MARIA DEL SOCORRO']).
    """
    words = _preprocess_tokens(nombres_str)
    hint = (primer_nombre_hint or '').strip()

    if not words:
        return [hint] if hint else ['']

    # Construir candidatos progresivos válidos sin partículas colgantes
    progressive = []
    for k in range(1, len(words) + 1):
        prefix = words[:k]
        last_norm = _normalize_token(prefix[-1])
        # Si termina en partícula y aún quedan más palabras, saltar este corte incompleto
        if k < len(words) and last_norm in TRAILING_NAME_PARTICLES:
            continue
        cand = ' '.join(prefix)
        if cand not in progressive:
            progressive.append(cand)

    if not progressive:
        progressive = [' '.join(words)]

    # Ordenar: si hay un hint distinto del primer candidato (ej. verificado previamente), probarlo primero
    ordered = []
    if hint and hint.upper() != progressive[0].upper():
        ordered.append(hint)
    for c in progressive:
        if all(c.upper() != x.upper() for x in ordered):
            ordered.append(c)

    if not allow_escalation:
        return ordered[:1]

    return ordered


def should_escalate_name_search(mode=None, previsiona_siga='', regimen_siga='', cuspp_siga='', nombres=''):
    """
    Decide si ante un 'No se encontraron resultados' en SBS conviene reintentar
    con combinaciones progresivas de nombres (1ª+2ª, 1ª+2ª+3ª).

    - En Altas y Consulta Simple: siempre True (lotes pequeños o sin régimen previo).
    - En PEA: True si el nombre tiene partículas compuestas (ej. MARIA DEL SOCORRO)
      o si SIGA indica afiliación SPP/AFP o registra un CUSPP válido; False para
      trabajadores declarados SNP/ONP sin CUSPP y nombre simple, evitando duplicar
      consultas en miles de personas que genuinamente no figuran en SBS.
    """
    mode_norm = (mode or '').strip().lower()
    if mode_norm != 'pea':
        return True

    if has_name_particles(nombres):
        return True

    combined = f"{previsiona_siga or ''} {regimen_siga or ''}".upper()
    if any(m in combined for m in _SPP_MARKERS):
        return True

    raw_cuspp = re.sub(r'[^A-Za-z0-9]', '', str(cuspp_siga or '').strip())
    if len(raw_cuspp) == 12 and not re.match(r'^(.)\1{11}$', raw_cuspp, re.IGNORECASE):
        return True

    return False
