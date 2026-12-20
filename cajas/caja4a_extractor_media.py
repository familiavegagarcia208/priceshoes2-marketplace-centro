import argparse
import io
import json
import re
import shutil
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageOps

# ==========================================
# CONFIGURACIÓN DE RUTAS Y VALIDACIÓN
# ==========================================
BASE_DIR = Path(__file__).resolve().parent.parent
RUTA_CATALOGO_ACTIVO = BASE_DIR / "data" / "catalogo_activo.json"
DIR_PUBLICO_IMG = BASE_DIR / "dist_web" / "img"
DIR_TEMP_MEDIA = BASE_DIR / "temp_media"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-MX,es;q=0.9",
}

MIN_BYTES_IMAGEN = 8_000      # Descarta iconos vacíos o placeholders diminutos
MIN_DIMENSION_PX = 400        # Descarta miniaturas borrosas
MAX_ANGULOS_POR_SKU = 4       # Ángulos máximos a intentar por producto (-1 a -4)
PAUSA_ENTRE_SKUS_SEG = 0.4    # Evita saturar peticiones

NOMBRES_PUBLICOS = {
    1: "01_portada.jpg",
    2: "02_angulo.jpg",
    3: "03_angulo.jpg",
    4: "04_angulo.jpg",
}

PALABRAS_EXCLUIDAS_URL = (
    "logo", "icon", "sprite", "banner", "placeholder",
    "favicon", "whatsapp", "facebook", "instagram", "avatar", "svg",
)


def cargar_catalogo_activo() -> list[dict]:
    if not RUTA_CATALOGO_ACTIVO.exists():
        raise FileNotFoundError(
            f"No existe {RUTA_CATALOGO_ACTIVO}. Corre primero caja2_selector_centro.py."
        )
    data = json.loads(RUTA_CATALOGO_ACTIVO.read_text(encoding="utf-8"))
    return data.get("productos", [])


def construir_urls_cloudinary(id_ps: str) -> list[str]:
    """
    Construye las URLs directas de Cloudinary en 1200 px para los ángulos 1..N:
    .../e_trim,f_jpg,q_auto:best,w_1200/product/{d1}/{d2}/{id_ps}-{n}.jpg
    """
    id_limpio = re.sub(r"\D", "", str(id_ps or ""))
    if len(id_limpio) < 2:
        return []
    d1, d2 = id_limpio[0], id_limpio[1]
    return [
        f"https://res.cloudinary.com/priceshoes/image/upload/"
        f"e_trim,f_jpg,q_auto:best,w_1200/product/{d1}/{d2}/{id_limpio}-{n}.jpg"
        for n in range(1, MAX_ANGULOS_POR_SKU + 1)
    ]


def escalar_url_alta_resolucion(url: str) -> str:
    if "res.cloudinary.com" in url and "/upload/" in url:
        base, resto = url.split("/upload/", 1)
        resto_limpio = re.sub(
            r"^([^/]*,[^/]*/|w_\d+[^/]*/|h_\d+[^/]*/|c_[^/]*/|q_[^/]*/|f_[^/]*/|e_[^/]*/)+",
            "",
            resto,
        )
        return f"{base}/upload/e_trim,f_jpg,q_auto:best,w_1200/{resto_limpio}"
    return url


def clave_deduplicacion(url: str) -> str:
    parsed = urlparse(url)
    nombre = Path(parsed.path).name.lower()
    nombre = re.sub(r"[-_]\d{2,4}x\d{2,4}", "", nombre)
    return nombre or parsed.path.lower()


def es_url_producto_valida(url: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    lower = url.lower()
    if any(p in lower for p in PALABRAS_EXCLUIDAS_URL):
        return False
    if lower.endswith((".svg", ".gif", ".ico")):
        return False
    return True


def extraer_urls_html_respaldo(session: requests.Session, url_real: str) -> list[str]:
    """Respaldo: extrae portada/ángulos desde HTML si Cloudinary directo no devuelve nada."""
    if not url_real:
        return []
    try:
        resp = session.get(url_real, headers=HEADERS, timeout=20)
        if resp.status_code != 200:
            return []
    except Exception:
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    candidatas: list[str] = []

    og_img = soup.find("meta", property="og:image")
    if og_img and og_img.get("content"):
        candidatas.append(urljoin(url_real, og_img["content"].strip()))

    for match in re.findall(
        r"https://res\.cloudinary\.com/[^\"'\s<>]+?\.(?:jpg|jpeg|png|webp)",
        resp.text.replace("\\/", "/"),
        re.I,
    ):
        candidatas.append(match)

    finales: list[str] = []
    vistas: set[str] = set()
    for raw_url in candidatas:
        if not es_url_producto_valida(raw_url):
            continue
        clave = clave_deduplicacion(raw_url)
        if clave in vistas:
            continue
        vistas.add(clave)
        finales.append(escalar_url_alta_resolucion(raw_url))
    return finales


def descargar_y_normalizar_imagen(session: requests.Session, url: str) -> tuple[Image.Image | None, int]:
    """
    Descarga y valida que la imagen sea HTTP 200, formato válido, sin corrupción
    y la devuelve en modo RGB limpia (0 metadatos EXIF).
    """
    try:
        resp = session.get(url, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            return None, resp.status_code
        content_type = resp.headers.get("Content-Type", "").lower()
        if "image" not in content_type and not url.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            return None, resp.status_code
        if len(resp.content) < MIN_BYTES_IMAGEN:
            return None, resp.status_code

        buf = io.BytesIO(resp.content)
        with Image.open(buf) as img_check:
            img_check.verify()

        buf.seek(0)
        with Image.open(buf) as img:
            img = ImageOps.exif_transpose(img)
            if max(img.width, img.height) < MIN_DIMENSION_PX or min(img.width, img.height) < 150:
                return None, resp.status_code

            if img.mode in ("RGBA", "LA", "P"):
                fondo = Image.new("RGB", img.size, (255, 255, 255))
                rgba = img.convert("RGBA")
                fondo.paste(rgba, mask=rgba.split()[-1])
                limpia = fondo
            else:
                limpia = img.convert("RGB")

            sin_exif = Image.new("RGB", limpia.size)
            sin_exif.paste(limpia)
            return sin_exif, 200
    except Exception:
        return None, 0


def carpeta_ya_vigente(codigo_interno: str) -> bool:
    carpeta = DIR_PUBLICO_IMG / codigo_interno
    portada = carpeta / "01_portada.jpg"
    return portada.exists() and portada.stat().st_size >= MIN_BYTES_IMAGEN


def sincronizar_angulos_desde_temp(codigo_interno: str) -> int:
    """Completa ángulos 3 y 4 en dist_web/img desde temp_media si ya existen localmente."""
    dir_temp_sku = DIR_TEMP_MEDIA / codigo_interno
    dir_pub_sku = DIR_PUBLICO_IMG / codigo_interno
    copiados = 0
    for idx in (3, 4):
        src = dir_temp_sku / f"raw_{idx:02d}.jpg"
        dst = dir_pub_sku / NOMBRES_PUBLICOS[idx]
        if src.exists() and not dst.exists():
            try:
                with Image.open(src) as img:
                    img.convert("RGB").save(dst, format="JPEG", quality=85, optimize=True)
                copiados += 1
            except Exception:
                continue
    return copiados


def limpiar_carpetas_obsoletas(codigos_activos: set[str]) -> int:
    if not DIR_PUBLICO_IMG.exists():
        return 0
    eliminadas = 0
    for item in DIR_PUBLICO_IMG.iterdir():
        if item.is_dir() and item.name.startswith("M-") and item.name not in codigos_activos:
            shutil.rmtree(item, ignore_errors=True)
            eliminadas += 1
    return eliminadas


def limpiar_temporales() -> None:
    if DIR_TEMP_MEDIA.exists():
        shutil.rmtree(DIR_TEMP_MEDIA, ignore_errors=True)


def procesar_producto(session: requests.Session, prod: dict, forzar: bool = False) -> dict:
    codigo = prod["codigo_interno"]
    id_ps = str(prod.get("id_ps") or "").strip()
    url_real = (prod.get("url_real") or "").strip()

    if not forzar and carpeta_ya_vigente(codigo):
        extras = sincronizar_angulos_desde_temp(codigo)
        return {"codigo": codigo, "estado": "omitido_vigente", "angulos": extras}

    imagenes_ok: list[Image.Image] = []

    # 1. Intento principal: Cloudinary directo en 1200 px (-1.jpg, -2.jpg, -3.jpg, -4.jpg)
    for url in construir_urls_cloudinary(id_ps):
        img, status = descargar_y_normalizar_imagen(session, url)
        if img is not None:
            imagenes_ok.append(img)
        elif status == 404 and imagenes_ok:
            # Si ya descargó al menos el ángulo 1 y el siguiente dio 404, no hay más ángulos
            break

    # 2. Respaldo: extraer desde HTML si Cloudinary directo no encontró nada
    if not imagenes_ok and url_real:
        for url in extraer_urls_html_respaldo(session, url_real):
            if len(imagenes_ok) >= MAX_ANGULOS_POR_SKU:
                break
            img, _ = descargar_y_normalizar_imagen(session, url)
            if img is not None:
                imagenes_ok.append(img)

    if not imagenes_ok:
        return {"codigo": codigo, "estado": "descarga_fallida", "angulos": 0}

    # Guardar en carpeta temporal para generador_laminas.py (solo M-XXXX, 0 EXIF)
    dir_temp_sku = DIR_TEMP_MEDIA / codigo
    dir_temp_sku.mkdir(parents=True, exist_ok=True)

    # Guardar hasta 4 fotos limpias del carrusel en dist_web/img/M-XXXX/
    dir_pub_sku = DIR_PUBLICO_IMG / codigo
    dir_pub_sku.mkdir(parents=True, exist_ok=True)

    for idx, img in enumerate(imagenes_ok, start=1):
        img.save(dir_temp_sku / f"raw_{idx:02d}.jpg", format="JPEG", quality=95, optimize=True)
        if idx in NOMBRES_PUBLICOS:
            img.save(dir_pub_sku / NOMBRES_PUBLICOS[idx], format="JPEG", quality=85, optimize=True)

    return {"codigo": codigo, "estado": "descargado", "angulos": len(imagenes_ok)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Caja 4A: Extractor de media blindado (M-XXXX)")
    parser.add_argument("--limite", type=int, default=0, help="Procesar solo N productos (0 = todos)")
    parser.add_argument("--forzar", action="store_true", help="Ignorar caché incremental y re-descargar")
    parser.add_argument("--limpiar-temp", action="store_true", help="Borrar temp_media al finalizar")
    args = parser.parse_args()

    DIR_PUBLICO_IMG.mkdir(parents=True, exist_ok=True)
    productos = cargar_catalogo_activo()
    codigos_activos = {p["codigo_interno"] for p in productos}

    obsoletas = limpiar_carpetas_obsoletas(codigos_activos)
    if obsoletas:
        print(f"Carpetas obsoletas eliminadas de dist_web/img: {obsoletas}")

    lote = productos[: args.limite] if args.limite > 0 else productos
    print(f"Procesando {len(lote)} productos (modo incremental={'OFF' if args.forzar else 'ON'})...\n")

    resumen = {"descargado": 0, "omitido_vigente": 0, "error": 0, "extras_temp": 0}
    with requests.Session() as session:
        for i, prod in enumerate(lote, start=1):
            res = procesar_producto(session, prod, forzar=args.forzar)
            estado = res["estado"]
            if estado == "descargado":
                resumen["descargado"] += 1
                print(f"[{i}/{len(lote)}] OK  {res['codigo']} -> {res['angulos']} ángulos listos")
                time.sleep(PAUSA_ENTRE_SKUS_SEG)
            elif estado == "omitido_vigente":
                resumen["omitido_vigente"] += 1
                resumen["extras_temp"] += res["angulos"]
                nota = f" (+{res['angulos']} ángulos copiados)" if res["angulos"] else ""
                print(f"[{i}/{len(lote)}] SKIP {res['codigo']} (ya vigente{nota})")
            else:
                resumen["error"] += 1
                print(f"[{i}/{len(lote)}] ERR {res['codigo']} -> {estado}")

    if args.limpiar_temp:
        limpiar_temporales()
        print("\nCarpeta temp_media eliminada.")

    print(
        f"\nResumen Caja 4A | Descargados: {resumen['descargado']} | "
        f"Omitidos: {resumen['omitido_vigente']} (+{resumen['extras_temp']} ángulos extra) | "
        f"Errores: {resumen['error']}"
    )


if __name__ == "__main__":
    main()