import argparse
import sys
from pathlib import Path

import requests

# Permite importar los módulos hermanos dentro de cajas/
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "cajas"))

from caja2_selector_centro import (
    FILTRO_TIENDA,
    calcular_precio_venta,
    cargar_precios_manuales,
    cargar_titulos_manuales,
    conectar_solo_lectura,
    construir_titulo_seo,
    generar_codigo_interno,
    obtener_productos,
    obtener_ruta_db,
    obtener_salt,
    obtener_stock_actual,
    obtener_tiendas_objetivo,
)
from caja4a_extractor_media import (
    DIR_PUBLICO_IMG,
    DIR_TEMP_MEDIA,
    construir_urls_cloudinary,
    descargar_y_normalizar_imagen,
)
from generador_laminas import generar_lamina_detalles, generar_lamina_ficha


def leer_datos_desde_db(id_ps: str) -> dict | None:
    """Consulta en modo solo lectura los datos reales del producto y su stock en Centro."""
    ruta_db = obtener_ruta_db()
    if not ruta_db.exists():
        return None

    conn = conectar_solo_lectura(ruta_db)
    try:
        tiendas = obtener_tiendas_objetivo(conn, FILTRO_TIENDA)
        tienda_ids = [t["id"] for t in tiendas]
        productos = obtener_productos(conn)
        prod = productos.get(id_ps)
        if not prod:
            return None

        stock = obtener_stock_actual(conn, tienda_ids)
        st = stock.get(id_ps, {"stock_total": 0, "tallas_sanas": [], "tallas_manual": []})
        return {"prod": prod, "stock": st}
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generador Express: usa datos reales de priceshoes_raw.db (o overrides manuales)"
    )
    parser.add_argument("--id", required=True, help="ID real de Price Shoes (ej. 1347810)")
    parser.add_argument("--titulo", default="", help="Opcional: sobreescribir título comercial")
    parser.add_argument("--precio", type=int, default=0, help="Opcional: sobreescribir precio MXN")
    parser.add_argument("--tallas", default="", help="Opcional: sobreescribir tallas (ej. '23,24,25')")
    parser.add_argument("--tipo", default="", help="Opcional: sobreescribir etiqueta superior")
    args = parser.parse_args()

    id_ps = str(args.id).strip()
    salt = obtener_salt()
    codigo = generar_codigo_interno(id_ps, salt)

    db_info = leer_datos_desde_db(id_ps)
    precios_manuales = cargar_precios_manuales()
    titulos_manuales = cargar_titulos_manuales()

    if db_info:
        prod_db = db_info["prod"]
        st_db = db_info["stock"]
        precio_override = precios_manuales.get(id_ps.upper()) or precios_manuales.get(codigo.upper())
        titulo_override = titulos_manuales.get(id_ps.upper()) or titulos_manuales.get(codigo.upper()) or ""

        precio_db, ganancia_db = calcular_precio_venta(
            prod_db.get("costo_socio"), prod_db.get("precio_publico"), precio_override
        )
        titulo_seo_db = construir_titulo_seo(
            prod_db.get("nombre_modelo", ""),
            prod_db.get("categoria_ps", ""),
            prod_db.get("tipo_producto", ""),
            codigo,
            marca=prod_db.get("marca", ""),
            titulo_manual=titulo_override,
        )
        tallas_db = st_db["tallas_manual"] or st_db["tallas_sanas"]
        tipo_db = (prod_db.get("tipo_producto") or "Catálogo").strip()

        titulo_final = f"{args.titulo.strip()} | {codigo}" if args.titulo.strip() else titulo_seo_db
        precio_final = args.precio if args.precio > 0 else int(precio_db)
        tallas_final = (
            [t.strip().upper() for t in args.tallas.split(",") if t.strip()]
            if args.tallas.strip()
            else tallas_db
        )
        tipo_final = args.tipo.strip() if args.tipo.strip() else tipo_db

        print(f"Datos cargados desde priceshoes_raw.db para ID {id_ps} -> {codigo}")
        print(
            f"Título: {titulo_final} | Precio: ${precio_final} (+${ganancia_db}) "
            f"| Stock Centro: {st_db['stock_total']} pzs | Tallas: {', '.join(tallas_final) or 'N/D'}"
        )
    else:
        if not (args.titulo.strip() and args.precio > 0 and args.tallas.strip()):
            print(
                f"[ERROR] ID {id_ps} no existe en priceshoes_raw.db. "
                "Pasa --titulo, --precio y --tallas manualmente."
            )
            sys.exit(1)
        titulo_final = f"{args.titulo.strip()} | {codigo}"
        precio_final = args.precio
        tallas_final = [t.strip().upper() for t in args.tallas.split(",") if t.strip()]
        tipo_final = args.tipo.strip() or "Catálogo"
        print(f"ID {id_ps} fuera de DB -> usando parámetros manuales ({codigo})")

    if precio_final <= 0:
        print(f"[ERROR] Precio inválido (${precio_final}). Pasa --precio manualmente.")
        sys.exit(1)

    # 1. Descargar ángulos directo de Cloudinary (1200 px, sin EXIF)
    imagenes_ok = []
    with requests.Session() as session:
        for url in construir_urls_cloudinary(id_ps):
            img, status = descargar_y_normalizar_imagen(session, url)
            if img is not None:
                imagenes_ok.append(img)
            elif status == 404 and imagenes_ok:
                break

    if not imagenes_ok:
        print(f"[ERROR] No se encontraron fotos en Cloudinary para el ID {id_ps}.")
        sys.exit(1)

    dir_temp = DIR_TEMP_MEDIA / codigo
    dir_pub = DIR_PUBLICO_IMG / codigo
    dir_temp.mkdir(parents=True, exist_ok=True)
    dir_pub.mkdir(parents=True, exist_ok=True)

    nombres_pub = {
        1: "01_portada.jpg",
        2: "02_angulo.jpg",
        3: "03_angulo.jpg",
        4: "04_angulo.jpg",
    }
    for idx, img in enumerate(imagenes_ok, start=1):
        img.save(dir_temp / f"raw_{idx:02d}.jpg", format="JPEG", quality=95, optimize=True)
        if idx in nombres_pub:
            img.save(dir_pub / nombres_pub[idx], format="JPEG", quality=85, optimize=True)

    # 2. Generar láminas boutique 1200x1200 a 300 DPI (para Marketplace)
    prod_lamina = {
        "codigo_interno": codigo,
        "titulo_seo": titulo_final,
        "precio_venta": precio_final,
        "tallas_disponibles": tallas_final,
        "tipo_producto": tipo_final,
    }

    foto_1 = dir_temp / "raw_01.jpg"
    foto_2 = dir_temp / "raw_02.jpg" if (dir_temp / "raw_02.jpg").exists() else foto_1

    generar_lamina_ficha(prod_lamina, foto_1, dir_pub / "03_lamina_ficha.jpg")
    generar_lamina_detalles(prod_lamina, foto_2, dir_pub / "04_lamina_detalles.jpg")

    print(f"\n[LISTO] {len(imagenes_ok)} ángulos descargados y láminas generadas.")
    print(f"Carpeta: {dir_pub}")
    print(f"Mapeo interno: {codigo} -> ID {id_ps}")


if __name__ == "__main__":
    main()