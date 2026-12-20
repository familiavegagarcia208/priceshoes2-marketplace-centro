import argparse
import json
import shutil
from collections import deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ==========================================
# CONFIGURACIÓN DE RUTAS Y FORMATO
# ==========================================
BASE_DIR = Path(__file__).resolve().parent.parent
RUTA_CATALOGO_ACTIVO = BASE_DIR / "data" / "catalogo_activo.json"
DIR_TEMP_MEDIA = BASE_DIR / "temp_media"
DIR_PUBLICO_IMG = BASE_DIR / "dist_web" / "img"
DIR_FONTS = BASE_DIR / "assets" / "fonts"

TAMANO_LIENZO = (1200, 1200)
DPI_SALIDA = (300, 300)

# Paleta Boutique Femenina (Pastel + Alto Contraste para Móvil)
BLANCO = (255, 255, 255)
FONDO_TOP = (253, 249, 247)          # Marfil perla (#FDF9F7)
FONDO_BOT = (244, 229, 226)          # Rosa empolvado suave (#F4E5E2)
ARCO_INTERIOR = (251, 244, 242)      # Blush muy luminoso (#FBF4F2)
ORO_ROSA = (196, 152, 142)           # Filete oro rosa (#C4988E)
ACENTO_ROSA = (166, 93, 111)         # Rosa vino sofisticado y legible (#A65D6F)
ROSA_SUAVE = (244, 228, 231)         # Pastilla rosa pastel (#F4E4E7)
TEXTO_CARBON = (40, 30, 29)          # Espresso profundo (#281E1D)
TEXTO_SUAVE = (94, 77, 74)           # Topo oscuro legible (#5E4D4A)
BORDE_SUTIL = (232, 217, 214)        # Borde delicado (#E8D9D6)
SOMBRA_RGBA = (135, 100, 98, 36)     # Sombra cálida difusa


def cargar_fuente(tamano: int, serif: bool = False, bold: bool = False) -> ImageFont.FreeTypeFont:
    """Carga fuentes con buen grosor y legibilidad (sin versiones Light)."""
    candidatas = []
    if serif:
        if bold:
            candidatas += [
                DIR_FONTS / "PlayfairDisplay-Bold.ttf",
                Path("C:/Windows/Fonts/georgiab.ttf"),
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"),
                Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"),
            ]
        else:
            candidatas += [
                DIR_FONTS / "PlayfairDisplay-Regular.ttf",
                Path("C:/Windows/Fonts/georgia.ttf"),
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"),
                Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"),
            ]
    else:
        if bold:
            candidatas += [
                DIR_FONTS / "Montserrat-Bold.ttf",
                DIR_FONTS / "Montserrat-SemiBold.ttf",
                Path("C:/Windows/Fonts/segoeuib.ttf"),
                Path("C:/Windows/Fonts/seguisb.ttf"),
                Path("C:/Windows/Fonts/arialbd.ttf"),
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
            ]
        else:
            candidatas += [
                DIR_FONTS / "Montserrat-Medium.ttf",
                DIR_FONTS / "Montserrat-Regular.ttf",
                Path("C:/Windows/Fonts/seguisb.ttf"),
                Path("C:/Windows/Fonts/segoeui.ttf"),
                Path("C:/Windows/Fonts/arial.ttf"),
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
            ]

    for ruta in candidatas:
        if ruta.exists():
            try:
                return ImageFont.truetype(str(ruta), tamano)
            except Exception:
                continue
    return ImageFont.load_default()


def envolver_texto_px(draw: ImageDraw.ImageDraw, texto: str, fuente, ancho_max: int) -> list[str]:
    """Envuelve texto midiendo el ancho real en píxeles (sin cortar palabras)."""
    palabras = texto.split()
    if not palabras:
        return []
    lineas = []
    linea_actual = palabras[0]
    for palabra in palabras[1:]:
        prueba = f"{linea_actual} {palabra}"
        if draw.textlength(prueba, font=fuente) <= ancho_max:
            linea_actual = prueba
        else:
            lineas.append(linea_actual)
            linea_actual = palabra
    lineas.append(linea_actual)
    return lineas


def ajustar_titulo_dinamico(
    draw: ImageDraw.ImageDraw,
    texto: str,
    ancho_max: int,
    alto_max: int,
    tamano_max: int,
    tamano_min: int = 24,
    serif: bool = True,
    bold: bool = True,
) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    """Reduce la fuente progresivamente hasta que el título completo quepa en el área."""
    for tam in range(tamano_max, tamano_min - 1, -2):
        fuente = cargar_fuente(tam, serif=serif, bold=bold)
        lineas = envolver_texto_px(draw, texto, fuente, ancho_max)
        interlineado = int(tam * 1.24)
        alto_total = len(lineas) * interlineado
        if alto_total <= alto_max:
            return fuente, lineas, interlineado

    fuente = cargar_fuente(tamano_min, serif=serif, bold=bold)
    lineas = envolver_texto_px(draw, texto, fuente, ancho_max)
    return fuente, lineas, int(tamano_min * 1.22)


def cargar_catalogo_activo() -> list[dict]:
    if not RUTA_CATALOGO_ACTIVO.exists():
        raise FileNotFoundError(
            f"No existe {RUTA_CATALOGO_ACTIVO}. Corre primero caja2_selector_centro.py."
        )
    data = json.loads(RUTA_CATALOGO_ACTIVO.read_text(encoding="utf-8"))
    return data.get("productos", [])


def crear_fondo_degradado(tamano: tuple[int, int], top: tuple, bot: tuple) -> Image.Image:
    w, h = tamano
    base = Image.new("RGB", (1, h))
    pix = base.load()
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(top[0] + (bot[0] - top[0]) * t)
        g = int(top[1] + (bot[1] - top[1]) * t)
        b = int(top[2] + (bot[2] - top[2]) * t)
        pix[0, y] = (r, g, b)
    return base.resize((w, h), Image.Resampling.BILINEAR)


def encajar_imagen(img: Image.Image, max_w: int, max_h: int) -> Image.Image:
    copia = img.copy()
    copia.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
    return copia


def remover_fondo_exterior(foto: Image.Image, umbral: int = 242) -> Image.Image:
    """Elimina SOLO el fondo blanco exterior (flood-fill), protegiendo prendas claras."""
    rgb = foto.convert("RGB")
    w, h = rgb.size
    pix = rgb.load()

    visitado = bytearray(w * h)
    cola = deque()

    for x in range(w):
        for y in (0, h - 1):
            r, g, b = pix[x, y]
            if r >= umbral and g >= umbral and b >= umbral:
                idx = y * w + x
                if not visitado[idx]:
                    visitado[idx] = 1
                    cola.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            r, g, b = pix[x, y]
            if r >= umbral and g >= umbral and b >= umbral:
                idx = y * w + x
                if not visitado[idx]:
                    visitado[idx] = 1
                    cola.append((x, y))

    while cola:
        cx, cy = cola.popleft()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                idx = ny * w + nx
                if not visitado[idx]:
                    r, g, b = pix[nx, ny]
                    if r >= umbral and g >= umbral and b >= umbral:
                        visitado[idx] = 1
                        cola.append((nx, ny))

    alpha = Image.new("L", (w, h), 255)
    apix = alpha.load()
    for y in range(h):
        fila = y * w
        for x in range(w):
            if visitado[fila + x]:
                apix[x, y] = 0

    alpha = alpha.filter(ImageFilter.GaussianBlur(radius=0.8))
    rgba = rgb.convert("RGBA")
    rgba.putalpha(alpha)
    return rgba


def dibujar_tarjeta_con_sombra(
    lienzo: Image.Image,
    caja: list[int],
    radio: int = 28,
    fill: tuple = BLANCO,
    outline: tuple | None = BORDE_SUTIL,
    blur: int = 18,
    offset_y: int = 8,
) -> None:
    x1, y1, x2, y2 = caja
    capa = Image.new("RGBA", lienzo.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    d.rounded_rectangle(
        [x1, y1 + offset_y, x2, y2 + offset_y],
        radius=radio,
        fill=SOMBRA_RGBA,
    )
    capa = capa.filter(ImageFilter.GaussianBlur(radius=blur))
    lienzo.paste(capa, (0, 0), capa)

    draw = ImageDraw.Draw(lienzo)
    draw.rounded_rectangle(
        caja,
        radius=radio,
        fill=fill,
        outline=outline,
        width=1 if outline else 0,
    )


def dibujar_arco_doble(
    draw: ImageDraw.ImageDraw, x1: int, y1: int, x2: int, y2: int
) -> None:
    ancho = x2 - x1
    radio = ancho // 2
    draw.pieslice([x1, y1, x2, y1 + ancho], start=180, end=360, fill=ARCO_INTERIOR)
    draw.rectangle([x1, y1 + radio, x2, y2], fill=ARCO_INTERIOR)

    pad = 12
    ex1, ey1, ex2, ey2 = x1 - pad, y1 - pad, x2 + pad, y2 + pad
    eancho = ex2 - ex1
    eradio = eancho // 2
    draw.arc([ex1, ey1, ex2, ey1 + eancho], start=180, end=360, fill=ORO_ROSA, width=2)
    draw.line([(ex1, ey1 + eradio), (ex1, ey2)], fill=ORO_ROSA, width=2)
    draw.line([(ex2, ey1 + eradio), (ex2, ey2)], fill=ORO_ROSA, width=2)
    draw.line([(ex1, ey2), (ex2, ey2)], fill=ORO_ROSA, width=2)


def dibujar_rombo(draw: ImageDraw.ImageDraw, cx: int, cy: int, r: int, color: tuple) -> None:
    """Dibuja un rombo elegante (reemplaza símbolos Unicode que pueden fallar)."""
    draw.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=color)


def dibujar_texto_tracking(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    texto: str,
    fuente,
    fill: tuple,
    tracking: int = 2,
    centrado: bool = False,
) -> None:
    if not texto:
        return
    anchos = [draw.textlength(ch, font=fuente) for ch in texto]
    ancho_total = sum(anchos) + tracking * (len(texto) - 1)
    cursor_x = x - ancho_total / 2 if centrado else x
    for ch, aw in zip(texto, anchos):
        draw.text((cursor_x, y), ch, font=fuente, fill=fill)
        cursor_x += aw + tracking


def limpiar_titulo_visual(titulo_seo: str, codigo_interno: str) -> str:
    limpio = titulo_seo.replace(f"| {codigo_interno}", "").replace(codigo_interno, "").strip()
    return limpio.rstrip("|- ").strip()


def dibujar_grid_tallas(
    draw: ImageDraw.ImageDraw,
    tallas: list[str],
    x_inicio: int,
    y_inicio: int,
    ancho_max: int,
    fuente,
    cols: int = 3,
    alto_chip: int = 54,
    gap: int = 12,
) -> int:
    if not tallas:
        return y_inicio

    ancho_chip = (ancho_max - gap * (cols - 1)) // cols
    y_actual = y_inicio

    for idx, talla in enumerate(tallas[:9]):
        col = idx % cols
        fila = idx // cols
        x1 = x_inicio + col * (ancho_chip + gap)
        y1 = y_inicio + fila * (alto_chip + gap)
        x2 = x1 + ancho_chip
        y2 = y1 + alto_chip

        draw.rounded_rectangle(
            [x1, y1, x2, y2],
            radius=27,
            fill=FONDO_TOP,
            outline=ORO_ROSA,
            width=2,
        )
        draw.text(
            ((x1 + x2) // 2, (y1 + y2) // 2),
            str(talla),
            font=fuente,
            fill=TEXTO_CARBON,
            anchor="mm",
        )
        y_actual = y2

    return y_actual


def generar_lamina_ficha(prod: dict, ruta_foto: Path, ruta_salida: Path) -> None:
    """Lámina 1: Portada boutique femenina con título completo autoajustable."""
    with Image.open(ruta_foto) as img_raw:
        img_rgb = img_raw.convert("RGB")
        es_vertical = img_rgb.height >= img_rgb.width * 1.05

    lienzo = crear_fondo_degradado(TAMANO_LIENZO, FONDO_TOP, FONDO_BOT)
    draw = ImageDraw.Draw(lienzo)

    codigo = prod["codigo_interno"]
    titulo = limpiar_titulo_visual(prod.get("titulo_seo", ""), codigo)
    precio = prod.get("precio_venta", 0)
    tallas = prod.get("tallas_disponibles", [])
    tipo = (prod.get("tipo_producto") or "CATÁLOGO").strip().upper()

    f_kicker = cargar_fuente(20, serif=False, bold=True)
    f_precio = cargar_fuente(68, serif=False, bold=True)
    f_mxn = cargar_fuente(26, serif=False, bold=True)
    f_label = cargar_fuente(19, serif=False, bold=True)
    f_talla = cargar_fuente(24, serif=False, bold=True)
    f_meta = cargar_fuente(24, serif=False, bold=False)
    f_ref = cargar_fuente(23, serif=False, bold=True)

    if es_vertical:
        # 1. Arco doble oro rosa a la izquierda
        dibujar_arco_doble(draw, 62, 78, 560, 1122)

        # 2. Foto protagonista encajada limpiamente dentro del arco
        foto_fit = encajar_imagen(img_rgb, 475, 1010)
        foto_rgba = remover_fondo_exterior(foto_fit)
        fx = 62 + (498 - foto_rgba.width) // 2
        fy = 1122 - foto_rgba.height - 16
        lienzo.paste(foto_rgba, (fx, fy), foto_rgba)

        # 3. Tarjeta editorial flotante a la derecha
        card = [605, 62, 1148, 1138]
        dibujar_tarjeta_con_sombra(lienzo, card, radio=28, fill=BLANCO, outline=BORDE_SUTIL)
        draw = ImageDraw.Draw(lienzo)

        pad_x = card[0] + 44
        ancho_col = (card[2] - card[0]) - 88

        # Encabezado
        dibujar_texto_tracking(draw, pad_x, 108, f"COLECCIÓN · {tipo}", f_kicker, ACENTO_ROSA, tracking=2)
        draw.line([(pad_x, 146), (pad_x + 74, 146)], fill=ORO_ROSA, width=3)

        # Título editorial completo con autoajuste por píxeles
        f_titulo, lineas_tit, paso_y = ajustar_titulo_dinamico(
            draw, titulo, ancho_max=ancho_col, alto_max=185, tamano_max=44, tamano_min=26
        )
        y = 176
        for linea in lineas_tit:
            draw.text((pad_x, y), linea, font=f_titulo, fill=TEXTO_CARBON)
            y += paso_y

        # Precio protagonista
        y += 18
        precio_str = f"${precio}"
        draw.text((pad_x, y), precio_str, font=f_precio, fill=TEXTO_CARBON)
        pw = draw.textlength(precio_str, font=f_precio)
        draw.text((pad_x + pw + 12, y + 36), "MXN", font=f_mxn, fill=TEXTO_SUAVE)

        y += 104
        draw.line([(pad_x, y), (pad_x + ancho_col, y)], fill=BORDE_SUTIL, width=2)

        # Tallas grandes y claras
        y += 30
        dibujar_texto_tracking(draw, pad_x, y, "TALLAS DISPONIBLES", f_label, TEXTO_SUAVE, tracking=2)
        y += 36
        y_fin_tallas = dibujar_grid_tallas(draw, tallas, pad_x, y, ancho_col, f_talla, cols=3, alto_chip=54, gap=12)

        # Bloque de confianza con rombos dibujados
        y_conf = max(y_fin_tallas + 36, 745)
        draw.line([(pad_x, y_conf), (pad_x + ancho_col, y_conf)], fill=BORDE_SUTIL, width=2)
        y_conf += 32
        for texto_b in ("Producto nuevo y original", "Disponibilidad inmediata", "Entregas y envíos seguros"):
            dibujar_rombo(draw, pad_x + 8, y_conf + 15, 6, ACENTO_ROSA)
            draw.text((pad_x + 30, y_conf), texto_b, font=f_meta, fill=TEXTO_CARBON)
            y_conf += 46

        # Botón de código unificado con Lámina 2
        draw.rounded_rectangle(
            [pad_x, 1012, pad_x + ancho_col, 1088],
            radius=38,
            fill=ACENTO_ROSA,
        )
        draw.text(
            (pad_x + ancho_col // 2, 1050),
            f"CÓDIGO  ·  {codigo}",
            font=f_ref,
            fill=BLANCO,
            anchor="mm",
        )
    else:
        # === LAYOUT HORIZONTAL (CALZADO / ACCESORIOS) ===
        draw.ellipse([230, 58, 970, 640], fill=ARCO_INTERIOR, outline=ORO_ROSA, width=2)
        dibujar_texto_tracking(draw, 62, 40, f"COLECCIÓN · {tipo}", f_kicker, ACENTO_ROSA, tracking=2)

        foto_fit = encajar_imagen(img_rgb, 960, 550)
        foto_rgba = remover_fondo_exterior(foto_fit)
        fx = (1200 - foto_rgba.width) // 2
        fy = 75 + (560 - foto_rgba.height) // 2
        lienzo.paste(foto_rgba, (fx, fy), foto_rgba)

        card = [54, 665, 1146, 1146]
        dibujar_tarjeta_con_sombra(lienzo, card, radio=28, fill=BLANCO, outline=BORDE_SUTIL)
        draw = ImageDraw.Draw(lienzo)

        # Título completo en columna izquierda (530px ancho x 145px alto)
        f_titulo, lineas_tit, paso_y = ajustar_titulo_dinamico(
            draw, titulo, ancho_max=530, alto_max=145, tamano_max=42, tamano_min=26
        )
        y = card[1] + 36
        for linea in lineas_tit:
            draw.text((98, y), linea, font=f_titulo, fill=TEXTO_CARBON)
            y += paso_y

        y_precio = max(y + 14, card[1] + 200)
        precio_str = f"${precio}"
        draw.text((98, y_precio), precio_str, font=f_precio, fill=TEXTO_CARBON)
        pw = draw.textlength(precio_str, font=f_precio)
        draw.text((98 + pw + 12, y_precio + 36), "MXN", font=f_mxn, fill=TEXTO_SUAVE)

        dibujar_rombo(draw, 106, y_precio + 114, 6, ACENTO_ROSA)
        draw.text((126, y_precio + 98), "Producto nuevo · Entregas seguras", font=f_meta, fill=TEXTO_SUAVE)

        dibujar_texto_tracking(draw, 665, card[1] + 44, "TALLAS DISPONIBLES", f_label, TEXTO_SUAVE, tracking=2)
        dibujar_grid_tallas(draw, tallas, 665, card[1] + 84, 435, f_talla, cols=4, alto_chip=52, gap=10)

        draw.rounded_rectangle([665, 1028, 1100, 1098], radius=35, fill=ACENTO_ROSA)
        draw.text((882, 1063), f"CÓDIGO  ·  {codigo}", font=f_ref, fill=BLANCO, anchor="mm")

    lienzo.save(ruta_salida, format="JPEG", quality=94, dpi=DPI_SALIDA, optimize=True)


def generar_lamina_detalles(prod: dict, ruta_foto: Path, ruta_salida: Path) -> None:
    """Lámina 2: Guía de compra legible en celular + segundo ángulo en arco oro rosa."""
    with Image.open(ruta_foto) as img_raw:
        img_rgb = img_raw.convert("RGB")

    lienzo = crear_fondo_degradado(TAMANO_LIENZO, FONDO_TOP, FONDO_BOT)
    draw = ImageDraw.Draw(lienzo)

    codigo = prod["codigo_interno"]
    titulo = limpiar_titulo_visual(prod.get("titulo_seo", ""), codigo)
    tallas = prod.get("tallas_disponibles", [])
    precio = prod.get("precio_venta", 0)

    f_kicker = cargar_fuente(20, serif=False, bold=True)
    f_precio = cargar_fuente(52, serif=False, bold=True)
    f_mxn = cargar_fuente(22, serif=False, bold=True)
    f_label = cargar_fuente(19, serif=False, bold=True)
    f_num = cargar_fuente(21, serif=False, bold=True)
    f_body = cargar_fuente(23, serif=False, bold=False)
    f_talla = cargar_fuente(22, serif=False, bold=True)
    f_cta = cargar_fuente(23, serif=False, bold=True)

    # 1. Arco doble oro rosa a la derecha + segundo ángulo encajado dentro del arco
    dibujar_arco_doble(draw, 640, 78, 1138, 1122)
    foto_fit = encajar_imagen(img_rgb, 475, 1010)
    foto_rgba = remover_fondo_exterior(foto_fit)
    fx = 640 + (498 - foto_rgba.width) // 2
    fy = 1122 - foto_rgba.height - 16
    lienzo.paste(foto_rgba, (fx, fy), foto_rgba)

    # 2. Tarjeta flotante izquierda
    card = [52, 62, 595, 1138]
    dibujar_tarjeta_con_sombra(lienzo, card, radio=28, fill=BLANCO, outline=BORDE_SUTIL)
    draw = ImageDraw.Draw(lienzo)

    pad_x = card[0] + 42
    ancho_col = (card[2] - card[0]) - 84

    dibujar_texto_tracking(draw, pad_x, 104, "GUÍA DE COMPRA", f_kicker, ACENTO_ROSA, tracking=2)
    draw.line([(pad_x, 140), (pad_x + 74, 140)], fill=ORO_ROSA, width=3)

    # Título completo con autoajuste por píxeles
    f_h2, lineas_tit, paso_y = ajustar_titulo_dinamico(
        draw, titulo, ancho_max=ancho_col, alto_max=150, tamano_max=38, tamano_min=24
    )
    y = 164
    for linea in lineas_tit:
        draw.text((pad_x, y), linea, font=f_h2, fill=TEXTO_CARBON)
        y += paso_y

    y += 10
    p_str = f"${precio}"
    draw.text((pad_x, y), p_str, font=f_precio, fill=TEXTO_CARBON)
    pw = draw.textlength(p_str, font=f_precio)
    draw.text((pad_x + pw + 10, y + 24), "MXN", font=f_mxn, fill=TEXTO_SUAVE)
    y += 74

    draw.line([(pad_x, y), (pad_x + ancho_col, y)], fill=BORDE_SUTIL, width=2)
    y += 28

    # Pasos grandes y claros
    dibujar_texto_tracking(draw, pad_x, y, "¿CÓMO HACER TU PEDIDO?", f_label, TEXTO_SUAVE, tracking=2)
    y += 40

    pasos = [
        ("1", "Envíanos mensaje con tu talla"),
        ("2", f"Indica el código {codigo}"),
        ("3", "Confirmamos existencia hoy"),
        ("4", "Entregas y envíos seguros"),
    ]
    cx = pad_x + 22
    draw.line([(cx, y + 20), (cx, y + 20 + 58 * (len(pasos) - 1))], fill=ORO_ROSA, width=2)

    for num, texto in pasos:
        cy = y + 20
        draw.ellipse([cx - 20, cy - 20, cx + 20, cy + 20], fill=ROSA_SUAVE, outline=ACENTO_ROSA, width=2)
        draw.text((cx, cy), num, font=f_num, fill=TEXTO_CARBON, anchor="mm")
        draw.text((pad_x + 58, cy), texto, font=f_body, fill=TEXTO_CARBON, anchor="lm")
        y += 58

    y += 16
    draw.line([(pad_x, y), (pad_x + ancho_col, y)], fill=BORDE_SUTIL, width=2)
    y += 26

    # Tallas en existencia
    dibujar_texto_tracking(draw, pad_x, y, "TALLAS EN EXISTENCIA", f_label, TEXTO_SUAVE, tracking=2)
    y += 34
    dibujar_grid_tallas(draw, tallas, pad_x, y, ancho_col, f_talla, cols=3, alto_chip=48, gap=10)

    # Botón CTA final grande y legible
    draw.rounded_rectangle(
        [pad_x, 1012, pad_x + ancho_col, 1088],
        radius=38,
        fill=ACENTO_ROSA,
    )
    draw.text(
        (pad_x + ancho_col // 2, 1050),
        f"ESCRÍBENOS  ·  {codigo}",
        font=f_cta,
        fill=BLANCO,
        anchor="mm",
    )

    lienzo.save(ruta_salida, format="JPEG", quality=94, dpi=DPI_SALIDA, optimize=True)


def laminas_vigentes(codigo: str) -> bool:
    carpeta = DIR_PUBLICO_IMG / codigo
    return (carpeta / "03_lamina_ficha.jpg").exists() and (carpeta / "04_lamina_detalles.jpg").exists()


def main() -> None:
    parser = argparse.ArgumentParser(description="Caja 4B: Generador editorial boutique 1200x1200")
    parser.add_argument("--limite", type=int, default=0, help="Procesar solo N productos (0 = todos)")
    parser.add_argument("--forzar", action="store_true", help="Regenerar aunque ya existan")
    parser.add_argument("--limpiar-temp", action="store_true", help="Borrar temp_media al terminar")
    args = parser.parse_args()

    productos = cargar_catalogo_activo()
    lote = productos[: args.limite] if args.limite > 0 else productos
    print(f"Generando láminas boutique legibles para {len(lote)} productos...\n")

    ok = skip = err = 0
    for i, prod in enumerate(lote, start=1):
        codigo = prod["codigo_interno"]
        if not args.forzar and laminas_vigentes(codigo):
            skip += 1
            print(f"[{i}/{len(lote)}] SKIP {codigo} (láminas ya vigentes)")
            continue

        dir_temp = DIR_TEMP_MEDIA / codigo
        dir_pub = DIR_PUBLICO_IMG / codigo
        dir_pub.mkdir(parents=True, exist_ok=True)

        foto_1 = dir_temp / "raw_01.jpg"
        if not foto_1.exists():
            foto_1 = dir_pub / "01_portada.jpg"

        foto_2 = dir_temp / "raw_02.jpg"
        if not foto_2.exists():
            foto_2 = dir_pub / "02_angulo.jpg"
        if not foto_2.exists():
            foto_2 = foto_1

        if not foto_1.exists():
            err += 1
            print(f"[{i}/{len(lote)}] ERR  {codigo} (sin foto base; corre primero caja4a)")
            continue

        generar_lamina_ficha(prod, foto_1, dir_pub / "03_lamina_ficha.jpg")
        generar_lamina_detalles(prod, foto_2, dir_pub / "04_lamina_detalles.jpg")
        ok += 1
        print(f"[{i}/{len(lote)}] OK   {codigo} -> 03_lamina_ficha.jpg y 04_lamina_detalles.jpg")

    if args.limpiar_temp and DIR_TEMP_MEDIA.exists():
        shutil.rmtree(DIR_TEMP_MEDIA, ignore_errors=True)
        print("\nCarpeta temp_media eliminada.")

    print(f"\nResumen Caja 4B | Generadas: {ok} | Omitidas: {skip} | Errores: {err}")


if __name__ == "__main__":
    main()