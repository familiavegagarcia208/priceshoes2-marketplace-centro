import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path

# ==========================================
# CONFIGURACIÓN DE NEGOCIO (TIENDA CENTRO)
# ==========================================
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

RUTA_DB_LOCAL = Path(
    r"C:\Users\Vega\Documents\Proyecto Price Shoes\caja1-extractor-priceshoes\data\priceshoes_raw.db"
)
RUTA_IDS_MANUALES = DATA_DIR / "ids_manuales.txt"
RUTA_PRECIOS_MANUALES = DATA_DIR / "precios_manuales.json"
RUTA_TITULOS_MANUALES = DATA_DIR / "titulos_manuales.json"
RUTA_CATALOGO_ACTIVO = DATA_DIR / "catalogo_activo.json"
RUTA_TOP_30_JSON = DATA_DIR / "top_30_centro.json"
RUTA_TOP_30_CSV = DATA_DIR / "top_30_centro.csv"

FILTRO_TIENDA = "CENTRO"
MAX_AUTOMATICOS = 30

# Histéresis de stock (evita parpadeo en el catálogo)
ENTRADA_MIN_PIEZAS = 15
ENTRADA_MIN_TALLAS = 3
ENTRADA_MIN_POR_TALLA = 3

PERMANENCIA_MIN_PIEZAS = 8
PERMANENCIA_MIN_TALLAS = 2

# Candado flexible para IDs manuales y manual_vip de Caja 1 (acepta UNITALLA)
MANUAL_MIN_TALLAS = 1
MANUAL_MIN_POR_TALLA = 2

# Umbrales mínimos de rentabilidad para selección automática
MIN_GANANCIA_MXN = 100.0
MIN_MARGEN_PCT = 20.0

# Bonos de prioridad usando señales ya calculadas por Caja 1
BONO_MAS_VENDIDO = 40
BONO_NUEVO = 15

# Filtros defensivos contra anomalías en el scraping
MAX_STOCK_VALIDO = 10000
MAX_CAIDA_POR_EVENTO = 500

# Sal para ofuscación SHA-256 (en GitHub Actions vendrá de Secrets: PS2_ID_SALT)
SALT_LOCAL_FALLBACK = "ps2_centro_salt_local_cambiar_en_github"

ORDEN_ROPA = {
    "XXCH": 1, "XCH": 2, "XS": 2, "CH": 3, "S": 3,
    "M": 4, "G": 5, "L": 5, "XG": 6, "XL": 6,
    "XXG": 7, "XXL": 7, "XXXG": 8, "UNI": 99, "UNITALLA": 99,
}

PALABRAS_MINUSCULA = {"de", "del", "la", "las", "el", "los", "con", "sin", "para", "en", "y", "a"}

MARCAS_IGNORAR = {
    "PRICE SHOES", "PRICESHOES", "SIN MARCA", "GENERICA", "GENÉRICA", "N/A", "NONE", "NULL"
}

GENEROS_MAP = {
    "DAMA": "Dama",
    "MUJER": "Dama",
    "CABALLERO": "Caballero",
    "HOMBRE": "Caballero",
    "NIÑA": "Niña",
    "NINA": "Niña",
    "NIÑO": "Niño",
    "NINO": "Niño",
    "UNISEX": "Unisex",
    "BEBÉ": "Bebé",
    "BEBE": "Bebé",
    "JUVENIL": "Juvenil",
    "JUNIORS": "Juvenil",
    "JUNIOR": "Juvenil",
}

ESTILOS_CATEGORIA = {
    "ROPA ABRIGADORA": "de Invierno",
    "ROPA PARA DORMIR": "para Dormir",
    "DEPORTIVO": "Deportivo",
    "DEPORTIVA": "Deportiva",
    "URBANO": "Urbano",
    "CASUAL": "Casual",
    "VESTIR": "de Vestir",
    "FIESTA": "de Fiesta",
    "PLAYA": "de Playa",
    "LLUVIA": "Impermeable",
    "ESCOLAR": "Escolar",
    "CONFORT": "Confort",
}


def obtener_ruta_db() -> Path:
    env_path = os.getenv("PRICESHOES_DB_PATH")
    return Path(env_path) if env_path else RUTA_DB_LOCAL


def obtener_salt() -> str:
    salt = os.getenv("PS2_ID_SALT", "").strip()
    if not salt:
        print("[AVISO] Usando sal local por defecto. Configura PS2_ID_SALT en GitHub Secrets.")
        return SALT_LOCAL_FALLBACK
    return salt


def generar_codigo_interno(id_ps: str, salt: str) -> str:
    """Genera un código opaco e irreversible formato M-XXXX usando SHA-256 + sal."""
    digest = hashlib.sha256(f"{salt}:{id_ps}".encode("utf-8")).hexdigest().upper()
    return f"M-{digest[:4]}"


def _capitalizar_frase(texto: str) -> str:
    palabras = texto.lower().split()
    return " ".join(
        p if (i > 0 and p in PALABRAS_MINUSCULA) else p.capitalize()
        for i, p in enumerate(palabras)
    )


def _limpiar_duplicados_consecutivos(texto: str) -> str:
    """Elimina palabras o pares de palabras repetidos seguidos (ej. 'Pants Recto Pants Recto')."""
    texto = re.sub(r"\b(\w+\s+\w+)\s+\1\b", r"\1", texto, flags=re.IGNORECASE)
    texto = re.sub(r"\b(\w+)\s+\1\b", r"\1", texto, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", texto).strip()


def construir_titulo_seo(
    nombre_modelo: str,
    categoria_ps: str,
    tipo_producto: str,
    codigo_interno: str,
    marca: str = "",
    titulo_manual: str = "",
) -> str:
    """
    Construye un título comercial SEO limpio combinando modelo + marca + estilo + género + | M-XXXX.
    """
    if titulo_manual and titulo_manual.strip():
        return f"{titulo_manual.strip()} | {codigo_interno}"

    texto = (nombre_modelo or "").strip()
    texto = re.sub(r"\b\d{4,}\b", "", texto)
    texto = re.sub(r"[^a-zA-ZáéíóúÁÉÍÓÚñÑ0-9\s/-]", " ", texto)
    texto = _limpiar_duplicados_consecutivos(texto)

    if not texto and tipo_producto:
        texto = tipo_producto.strip()

    base = _capitalizar_frase(texto)
    base = re.sub(r"\b3d\b", "3D", base, flags=re.IGNORECASE)

    # Incluir marca/licencia real (bloqueando cualquier variante con "PRICE SHOES")
    marca_limpia = (marca or "").strip()
    marca_upper = marca_limpia.upper()
    marca_fmt = ""
    if (
        marca_limpia
        and marca_upper not in MARCAS_IGNORAR
        and "PRICE SHOES" not in marca_upper
        and "PRICESHOES" not in marca_upper
    ):
        if marca_limpia.lower() not in base.lower():
            marca_fmt = _capitalizar_frase(marca_limpia)

    cat_upper = (categoria_ps or "").upper()
    segmentos = [s.strip() for s in cat_upper.split(">") if s.strip()]

    estilo = ""
    for clave, valor in ESTILOS_CATEGORIA.items():
        if clave in segmentos and valor.lower() not in base.lower():
            estilo = valor
            break

    genero = ""
    for seg in segmentos:
        if seg in GENEROS_MAP:
            genero = GENEROS_MAP[seg]
            break

    partes = [base]
    if marca_fmt:
        partes.append(marca_fmt)
    if estilo:
        partes.append(estilo)
    if genero and genero.lower() not in base.lower():
        partes.append(genero)

    titulo = " ".join(partes).strip()
    if len(titulo) > 70:
        titulo = titulo[:70].rsplit(" ", 1)[0]

    return f"{titulo} | {codigo_interno}"


def conectar_solo_lectura(ruta_db: Path) -> sqlite3.Connection:
    if not ruta_db.exists():
        raise FileNotFoundError(f"No se encontró la base de datos en: {ruta_db}")
    uri = f"file:{ruta_db.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def obtener_tiendas_objetivo(conn: sqlite3.Connection, filtro: str) -> list[dict]:
    cursor = conn.execute(
        "SELECT id, nombre FROM tiendas WHERE TRIM(UPPER(nombre)) = ? ORDER BY id ASC",
        (filtro.strip().upper(),),
    )
    encontradas = [dict(row) for row in cursor]
    if not encontradas:
        raise ValueError(f"No se encontró ninguna tienda exacta con '{filtro}'.")
    return encontradas


def normalizar_talla(talla_raw) -> str:
    talla = str(talla_raw or "").strip().upper()
    if not talla:
        return ""
    try:
        num = float(talla)
        return str(int(num)) if num.is_integer() else str(num)
    except ValueError:
        return talla


def ordenar_tallas(tallas: list[str]) -> list[str]:
    def clave(t: str):
        if t in ORDEN_ROPA:
            return (0, ORDEN_ROPA[t], t)
        try:
            return (1, float(t), t)
        except ValueError:
            return (2, 0.0, t)
    return sorted(tallas, key=clave)


def es_stock_anomalo(valor: int, id_ps: str) -> bool:
    if valor < 0 or valor > MAX_STOCK_VALIDO:
        return True
    try:
        if valor == int(id_ps):
            return True
    except (ValueError, TypeError):
        pass
    return False


def cargar_precios_manuales() -> dict[str, float]:
    """Lee overrides opcionales desde data/precios_manuales.json (por id_ps o M-XXXX)."""
    if not RUTA_PRECIOS_MANUALES.exists():
        return {}
    try:
        raw = json.loads(RUTA_PRECIOS_MANUALES.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            return {}
        salida = {}
        for k, v in raw.items():
            try:
                val = float(v)
                if val > 0:
                    salida[str(k).strip().upper()] = val
            except (TypeError, ValueError):
                continue
        return salida
    except Exception as e:
        print(f"[AVISO] No se pudo leer {RUTA_PRECIOS_MANUALES}: {e}")
        return {}


def cargar_titulos_manuales() -> dict[str, str]:
    """Lee títulos comerciales opcionales desde data/titulos_manuales.json (por id_ps o M-XXXX)."""
    if not RUTA_TITULOS_MANUALES.exists():
        return {}
    try:
        raw = json.loads(RUTA_TITULOS_MANUALES.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            return {}
        return {
            str(k).strip().upper(): str(v).strip()
            for k, v in raw.items()
            if str(v).strip()
        }
    except Exception as e:
        print(f"[AVISO] No se pudo leer {RUTA_TITULOS_MANUALES}: {e}")
        return {}


def calcular_precio_venta(
    costo_socio, precio_publico, precio_manual: float | None = None
) -> tuple[float, float]:
    """Usa precio_manual si existe; de lo contrario, el precio_publico de Price Shoes."""
    costo = float(costo_socio or 0)
    base = float(precio_manual) if (precio_manual and precio_manual > 0) else float(precio_publico or 0)
    if base <= 0:
        return 0, 0.0
    precio_venta = int(base) if base.is_integer() else round(base, 2)
    ganancia = round(precio_venta - costo, 2) if costo > 0 else 0.0
    return precio_venta, ganancia


def es_rentable(precio_venta: float, ganancia: float) -> bool:
    if precio_venta <= 0:
        return False
    margen_pct = (ganancia / precio_venta) * 100.0
    return ganancia >= MIN_GANANCIA_MXN and margen_pct >= MIN_MARGEN_PCT


def cargar_ids_manuales() -> list[str]:
    """Lee IDs desde Google Sheets CSV (si existe la env var) y data/ids_manuales.txt."""
    ids = []
    vistos = set()

    def agregar_texto(texto: str):
        for match in re.findall(r"\b\d{4,10}\b", texto):
            if match not in vistos:
                vistos.add(match)
                ids.append(match)

    csv_url = os.getenv("MANUAL_IDS_CSV_URL", "").strip()
    if csv_url:
        try:
            with urllib.request.urlopen(csv_url, timeout=15) as resp:
                contenido = resp.read().decode("utf-8-sig", errors="ignore")
            for row in csv.reader(io.StringIO(contenido)):
                if row:
                    agregar_texto(row[0])
        except Exception as e:
            print(f"[AVISO] No se pudo leer MANUAL_IDS_CSV_URL: {e}")

    if RUTA_IDS_MANUALES.exists():
        agregar_texto(RUTA_IDS_MANUALES.read_text(encoding="utf-8", errors="ignore"))

    return ids


def cargar_catalogo_previo() -> dict:
    if not RUTA_CATALOGO_ACTIVO.exists():
        return {}
    try:
        data = json.loads(RUTA_CATALOGO_ACTIVO.read_text(encoding="utf-8"))
        return {str(p["id_ps"]): p for p in data.get("productos", [])}
    except Exception:
        return {}


def calcular_rotacion(conn: sqlite3.Connection, tienda_ids: list[int]) -> dict:
    placeholders = ",".join("?" for _ in tienda_ids)
    cursor = conn.execute(
        f"""
        SELECT id_ps, tienda_id, stock_total
        FROM historial_stock
        WHERE tienda_id IN ({placeholders})
        ORDER BY id_ps, tienda_id, fecha ASC, id ASC
        """,
        tienda_ids,
    )

    ultimo_stock = {}
    rotacion = defaultdict(lambda: {"piezas_movidas": 0, "eventos_caida": 0})

    for row in cursor:
        id_ps = str(row["id_ps"])
        stock_actual = int(row["stock_total"] or 0)
        if es_stock_anomalo(stock_actual, id_ps):
            continue

        clave = (id_ps, row["tienda_id"])
        if clave in ultimo_stock:
            previo = ultimo_stock[clave]
            if stock_actual < previo:
                caida = previo - stock_actual
                if caida <= MAX_CAIDA_POR_EVENTO:
                    rotacion[id_ps]["piezas_movidas"] += caida
                    rotacion[id_ps]["eventos_caida"] += 1
        ultimo_stock[clave] = stock_actual

    return rotacion


def obtener_stock_actual(conn: sqlite3.Connection, tienda_ids: list[int]) -> dict:
    placeholders = ",".join("?" for _ in tienda_ids)
    cursor = conn.execute(
        f"""
        SELECT id_ps, talla, cantidad
        FROM stock_tienda
        WHERE cantidad > 0 AND tienda_id IN ({placeholders})
        """,
        tienda_ids,
    )

    tallas_por_sku = defaultdict(lambda: defaultdict(int))
    for row in cursor:
        id_ps = str(row["id_ps"])
        cantidad = int(row["cantidad"] or 0)
        if es_stock_anomalo(cantidad, id_ps):
            continue
        talla = normalizar_talla(row["talla"])
        if talla:
            tallas_por_sku[id_ps][talla] += cantidad

    stock_por_sku = {}
    for id_ps, mapa in tallas_por_sku.items():
        stock_por_sku[id_ps] = {
            "stock_total": sum(mapa.values()),
            "tallas_sanas": ordenar_tallas([t for t, c in mapa.items() if c >= ENTRADA_MIN_POR_TALLA]),
            "tallas_manual": ordenar_tallas([t for t, c in mapa.items() if c >= MANUAL_MIN_POR_TALLA]),
        }
    return stock_por_sku


def obtener_productos(conn: sqlite3.Connection) -> dict:
    """Lee productos incluyendo columnas nuevas de Caja 1 de forma segura."""
    cols_existentes = {
        row["name"] for row in conn.execute("PRAGMA table_info(productos)").fetchall()
    }
    select_cols = [
        "id_ps",
        "nombre_modelo",
        "marca",
        "categoria_ps",
        "tipo_producto",
        "url_real",
        "costo_socio",
        "precio_publico",
    ]
    opcionales = (
        ("es_mas_vendido", "0 AS es_mas_vendido"),
        ("es_nuevo", "0 AS es_nuevo"),
        ("fecha_tendencia", "NULL AS fecha_tendencia"),
        ("origen_catalogo", "'' AS origen_catalogo"),
    )
    for col, fallback in opcionales:
        select_cols.append(col if col in cols_existentes else fallback)

    query = f"""
        SELECT {", ".join(select_cols)}
        FROM productos
        WHERE COALESCE(activo_en_web, 1) = 1
    """
    cursor = conn.execute(query)
    return {str(row["id_ps"]): dict(row) for row in cursor}


def construir_registro(
    id_ps: str, prod: dict, st: dict, rot: dict, origen: str,
    tallas_visibles: list[str], previo: dict | None, ahora: str, salt: str,
    precios_manuales: dict[str, float], titulos_manuales: dict[str, str]
) -> dict:
    codigo_interno = generar_codigo_interno(id_ps, salt)
    precio_override = precios_manuales.get(id_ps.upper()) or precios_manuales.get(codigo_interno.upper())
    titulo_override = titulos_manuales.get(id_ps.upper()) or titulos_manuales.get(codigo_interno.upper()) or ""

    precio_venta, ganancia = calcular_precio_venta(
        prod.get("costo_socio"), prod.get("precio_publico"), precio_override
    )
    margen_pct = round((ganancia / precio_venta) * 100.0, 1) if precio_venta > 0 else 0.0

    nombre_raw = (prod.get("nombre_modelo") or "").strip()
    marca_raw = (prod.get("marca") or "").strip()
    categoria_ps = (prod.get("categoria_ps") or "").strip()
    tipo_prod = (prod.get("tipo_producto") or "").strip()
    titulo_seo = construir_titulo_seo(
        nombre_raw, categoria_ps, tipo_prod, codigo_interno, marca=marca_raw, titulo_manual=titulo_override
    )

    es_mas_vendido = int(prod.get("es_mas_vendido") or 0) == 1
    es_nuevo = int(prod.get("es_nuevo") or 0) == 1
    fecha_tendencia = (prod.get("fecha_tendencia") or "").strip() or None
    origen_catalogo = (prod.get("origen_catalogo") or "").strip()

    score_prioridad = (
        rot["piezas_movidas"]
        + (BONO_MAS_VENDIDO if es_mas_vendido else 0)
        + (BONO_NUEVO if es_nuevo else 0)
    )

    return {
        "id_ps": id_ps,  # SOLO USO INTERNO (nunca exponer en catálogo ni láminas)
        "codigo_interno": codigo_interno,
        "titulo_seo": titulo_seo,
        "origen": origen,
        "origen_catalogo": origen_catalogo,
        "es_mas_vendido": es_mas_vendido,
        "es_nuevo": es_nuevo,
        "fecha_tendencia": fecha_tendencia,
        "score_prioridad": score_prioridad,
        "nombre_modelo": nombre_raw,
        "marca": marca_raw,
        "categoria_ps": categoria_ps,
        "tipo_producto": tipo_prod,
        "url_real": (prod.get("url_real") or "").strip(),
        "costo_socio": prod.get("costo_socio"),
        "precio_publico": prod.get("precio_publico"),
        "precio_venta": precio_venta,
        "ganancia_estimada": ganancia,
        "margen_pct": margen_pct,
        "piezas_movidas": rot["piezas_movidas"],
        "eventos_caida": rot["eventos_caida"],
        "stock_total_centro": st["stock_total"],
        "tallas_disponibles": tallas_visibles,
        "fecha_alta": previo["fecha_alta"] if previo else ahora,
        "enviado_telegram": previo.get("enviado_telegram", False) if previo else False,
    }


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ruta_db = obtener_ruta_db()
    salt = obtener_salt()
    print(f"Leyendo DB (solo lectura): {ruta_db}")

    conn = conectar_solo_lectura(ruta_db)
    try:
        tiendas = obtener_tiendas_objetivo(conn, FILTRO_TIENDA)
        tienda_ids = [t["id"] for t in tiendas]
        productos = obtener_productos(conn)
        rotacion = calcular_rotacion(conn, tienda_ids)
        stock = obtener_stock_actual(conn, tienda_ids)
    finally:
        conn.close()

    previos = cargar_catalogo_previo()
    ids_manuales_archivo = cargar_ids_manuales()
    precios_manuales = cargar_precios_manuales()
    titulos_manuales = cargar_titulos_manuales()

    # Detectar IDs marcados como manual_vip en Caja 1
    ids_manual_vip = [
        id_ps
        for id_ps, prod in productos.items()
        if (prod.get("origen_catalogo") or "").strip().lower() == "manual_vip"
    ]

    # Unificar cola prioritaria (manual_vip de Caja 1 + ids_manuales.txt / Google Sheet)
    cola_prioritaria = []
    vistos_prio = set()
    for id_ps in ids_manual_vip:
        if id_ps not in vistos_prio:
            vistos_prio.add(id_ps)
            cola_prioritaria.append((id_ps, "manual_vip"))
    for id_ps in ids_manuales_archivo:
        if id_ps not in vistos_prio:
            vistos_prio.add(id_ps)
            cola_prioritaria.append((id_ps, "manual"))

    # 1. Ranking automático Top 30 de Centro (con filtro de rentabilidad + bono Caja 1)
    candidatos_top = []
    descartados_margen = 0
    for id_ps, prod in productos.items():
        st = stock.get(id_ps)
        if not st:
            continue
        if st["stock_total"] < ENTRADA_MIN_PIEZAS or len(st["tallas_sanas"]) < ENTRADA_MIN_TALLAS:
            continue
        if not (prod.get("url_real") or "").strip():
            continue

        codigo_tmp = generar_codigo_interno(id_ps, salt)
        override = precios_manuales.get(id_ps.upper()) or precios_manuales.get(codigo_tmp.upper())
        precio_venta, ganancia = calcular_precio_venta(
            prod.get("costo_socio"), prod.get("precio_publico"), override
        )
        if not es_rentable(precio_venta, ganancia):
            descartados_margen += 1
            continue

        es_mv = int(prod.get("es_mas_vendido") or 0) == 1
        es_nv = int(prod.get("es_nuevo") or 0) == 1
        rot = rotacion.get(id_ps, {"piezas_movidas": 0, "eventos_caida": 0})
        if rot["piezas_movidas"] <= 0 and not es_mv and not es_nv:
            continue

        candidatos_top.append(
            construir_registro(
                id_ps, prod, st, rot, "top_centro", st["tallas_sanas"],
                previos.get(id_ps), ahora, salt, precios_manuales, titulos_manuales
            )
        )

    candidatos_top.sort(
        key=lambda x: (
            x["score_prioridad"],
            1 if x["es_mas_vendido"] else 0,
            x["piezas_movidas"],
            x["eventos_caida"],
            x["stock_total_centro"],
        ),
        reverse=True,
    )
    top_30 = candidatos_top[:MAX_AUTOMATICOS]
    for idx, item in enumerate(top_30, start=1):
        item["ranking"] = idx

    # 2. Catálogo Activo (Manuales/VIP + Permanencia por Histéresis + Top 30)
    catalogo_activo = {}
    avisos_manuales = []

    for id_ps, etiqueta_origen in cola_prioritaria:
        prod = productos.get(id_ps)
        st = stock.get(id_ps)
        if not prod:
            avisos_manuales.append(f"ID {id_ps}: no encontrado en priceshoes_raw.db")
            continue
        if not (prod.get("url_real") or "").strip():
            avisos_manuales.append(f"ID {id_ps}: sin url_real para descargar fotos")
            continue
        codigo_tmp = generar_codigo_interno(id_ps, salt)
        override = precios_manuales.get(id_ps.upper()) or precios_manuales.get(codigo_tmp.upper())
        precio_venta, _ = calcular_precio_venta(
            prod.get("costo_socio"), prod.get("precio_publico"), override
        )
        if precio_venta <= 0:
            avisos_manuales.append(f"ID {id_ps}: sin precio_publico capturado")
            continue
        if not st or len(st["tallas_manual"]) < MANUAL_MIN_TALLAS:
            avisos_manuales.append(f"ID {id_ps} ({prod.get('nombre_modelo')}): sin stock sano en Centro")
            continue

        rot = rotacion.get(id_ps, {"piezas_movidas": 0, "eventos_caida": 0})
        catalogo_activo[id_ps] = construir_registro(
            id_ps, prod, st, rot, etiqueta_origen, st["tallas_manual"],
            previos.get(id_ps), ahora, salt, precios_manuales, titulos_manuales
        )

    bajas_por_stock = []
    bajas_por_margen = []
    for id_ps, prev in previos.items():
        if id_ps in catalogo_activo or prev.get("origen") in ("manual", "manual_vip"):
            continue
        prod = productos.get(id_ps)
        st = stock.get(id_ps)
        if not prod or not st:
            bajas_por_stock.append(f"{prev.get('codigo_interno', id_ps)} ({prev.get('nombre_modelo', '')})")
            continue

        codigo_tmp = generar_codigo_interno(id_ps, salt)
        override = precios_manuales.get(id_ps.upper()) or precios_manuales.get(codigo_tmp.upper())
        precio_venta, ganancia = calcular_precio_venta(
            prod.get("costo_socio"), prod.get("precio_publico"), override
        )
        if not es_rentable(precio_venta, ganancia):
            bajas_por_margen.append(f"{prev.get('codigo_interno', id_ps)} (${ganancia:.0f})")
            continue

        if (
            st["stock_total"] >= PERMANENCIA_MIN_PIEZAS
            and len(st["tallas_sanas"]) >= PERMANENCIA_MIN_TALLAS
        ):
            rot = rotacion.get(id_ps, {"piezas_movidas": 0, "eventos_caida": 0})
            catalogo_activo[id_ps] = construir_registro(
                id_ps, prod, st, rot, "top_centro", st["tallas_sanas"],
                prev, ahora, salt, precios_manuales, titulos_manuales
            )
        else:
            bajas_por_stock.append(f"{prev.get('codigo_interno', id_ps)} ({prev.get('nombre_modelo', '')})")

    for item in top_30:
        if item["id_ps"] not in catalogo_activo:
            catalogo_activo[item["id_ps"]] = item

    lista_activa = list(catalogo_activo.values())
    lista_activa.sort(
        key=lambda x: (
            0 if x["origen"] == "manual_vip" else (1 if x["origen"] == "manual" else 2),
            -x["score_prioridad"],
            -x["piezas_movidas"],
        )
    )

    # Exportar archivos
    with open(RUTA_TOP_30_JSON, "w", encoding="utf-8") as f:
        json.dump(
            {"generado_en": ahora, "tiendas": tiendas, "productos": top_30},
            f, ensure_ascii=False, indent=2,
        )

    campos_csv = [
        "ranking", "codigo_interno", "titulo_seo", "id_ps", "marca", "categoria_ps",
        "es_mas_vendido", "es_nuevo", "fecha_tendencia", "origen_catalogo", "score_prioridad",
        "costo_socio", "precio_venta", "ganancia_estimada", "margen_pct",
        "piezas_movidas", "stock_total_centro", "tallas_disponibles", "url_real",
    ]
    with open(RUTA_TOP_30_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=campos_csv)
        writer.writeheader()
        for item in top_30:
            fila = {k: item.get(k, "") for k in campos_csv}
            fila["tallas_disponibles"] = ", ".join(item["tallas_disponibles"])
            writer.writerow(fila)

    with open(RUTA_CATALOGO_ACTIVO, "w", encoding="utf-8") as f:
        json.dump(
            {
                "actualizado_en": ahora,
                "tiendas": tiendas,
                "total_activos": len(lista_activa),
                "avisos_manuales": avisos_manuales,
                "bajas_por_stock": bajas_por_stock,
                "bajas_por_margen": bajas_por_margen,
                "productos": lista_activa,
            },
            f, ensure_ascii=False, indent=2,
        )

    # Resumen en consola
    total_vip = sum(1 for x in lista_activa if x["origen"] in ("manual_vip", "manual"))
    total_mv = sum(1 for x in lista_activa if x["es_mas_vendido"])
    print(f"\nSucursal: {', '.join(t['nombre'] for t in tiendas)}")
    print(
        f"Top 30 Centro: {len(top_30)} | Total Activo: {len(lista_activa)} "
        f"| Manual/VIP: {total_vip} | Hot Movers (Caja 1): {total_mv}"
    )
    print(f"Filtro rentabilidad (>= ${MIN_GANANCIA_MXN:.0f} y >= {MIN_MARGEN_PCT:.0f}%): {descartados_margen} candidatos descartados")
    if avisos_manuales:
        print("Avisos IDs manuales:", " | ".join(avisos_manuales))
    if bajas_por_margen:
        print(f"Bajas por margen ({len(bajas_por_margen)}):", ", ".join(bajas_por_margen))
    if bajas_por_stock:
        print("Bajas por stock:", " | ".join(bajas_por_stock))

    print("\n=== MUESTRA TOP 5 (BLINDADO M-XXXX + TÍTULO SEO) ===")
    for item in lista_activa[:5]:
        badges = []
        if item["origen"] == "manual_vip":
            badges.append("VIP")
        if item["es_mas_vendido"]:
            badges.append("MÁS VENDIDO")
        if item["es_nuevo"]:
            badges.append("NUEVO")
        badge_str = f" [{' | '.join(badges)}]" if badges else ""
        print(
            f"[{item['codigo_interno']}]{badge_str} {item['titulo_seo']} "
            f"| Venta: ${item['precio_venta']} (+${item['ganancia_estimada']} / {item['margen_pct']}%) "
            f"| Tallas: {', '.join(item['tallas_disponibles'])}"
        )


if __name__ == "__main__":
    main()