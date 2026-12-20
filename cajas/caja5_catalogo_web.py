import html
import json
import os
from datetime import datetime
from pathlib import Path

# ==========================================
# CONFIGURACIÓN DE RUTAS Y NEGOCIO
# ==========================================
BASE_DIR = Path(__file__).resolve().parent.parent
RUTA_CATALOGO_ACTIVO = BASE_DIR / "data" / "catalogo_activo.json"
DIR_DIST_WEB = BASE_DIR / "dist_web"
DIR_PUBLICO_IMG = DIR_DIST_WEB / "img"
RUTA_INDEX_HTML = DIR_DIST_WEB / "index.html"

# Configura tu número en GitHub Secrets como WHATSAPP_NUMBER (ej. 525512345678)
WHATSAPP_DEFAULT = "525500000000"
NOMBRE_TIENDA = os.getenv("TIENDA_NOMBRE", "Catálogo Boutique")


def limpiar_titulo(titulo_seo: str, codigo: str) -> str:
    limpio = titulo_seo.replace(f"| {codigo}", "").replace(codigo, "").strip()
    return limpio.rstrip("|- ").strip()


def obtener_imagenes_disponibles(codigo: str) -> list[str]:
    """Devuelve solo las fotos limpias del producto que existen en dist_web/img/M-XXXX/."""
    carpeta = DIR_PUBLICO_IMG / codigo
    orden = [
        "01_portada.jpg",
        "02_angulo.jpg",
        "03_angulo.jpg",
        "04_angulo.jpg",
    ]
    rutas = []
    for archivo in orden:
        if (carpeta / archivo).exists():
            rutas.append(f"img/{codigo}/{archivo}")
    return rutas


def cargar_productos_sanitizados() -> tuple[list[dict], str]:
    """
    Lee catalogo_activo.json y filtra estrictamente los campos públicos.
    Nunca expone id_ps, url_real, costo_socio ni ganancia_estimada.
    """
    if not RUTA_CATALOGO_ACTIVO.exists():
        raise FileNotFoundError(
            f"No existe {RUTA_CATALOGO_ACTIVO}. Corre primero caja2_selector_centro.py."
        )

    data = json.loads(RUTA_CATALOGO_ACTIVO.read_text(encoding="utf-8"))
    actualizado_en = data.get("actualizado_en") or datetime.now().strftime("%Y-%m-%d %H:%M")
    productos_pub = []

    for p in data.get("productos", []):
        codigo = str(p.get("codigo_interno", "")).strip()
        if not codigo:
            continue

        imagenes = obtener_imagenes_disponibles(codigo)
        if not imagenes:
            continue

        es_vip = p.get("origen") in ("manual_vip", "manual")
        es_mas_vendido = bool(p.get("es_mas_vendido")) or es_vip
        es_nuevo = bool(p.get("es_nuevo"))

        productos_pub.append(
            {
                "codigo": codigo,
                "titulo": limpiar_titulo(p.get("titulo_seo", ""), codigo),
                "precio": p.get("precio_venta", 0),
                "tallas": p.get("tallas_disponibles", []),
                "categoria": (p.get("tipo_producto") or "Catálogo").strip(),
                "mas_vendido": es_mas_vendido,
                "destacado": es_vip,
                "nuevo": es_nuevo,
                "imagenes": imagenes,
            }
        )

    return productos_pub, actualizado_en


def construir_html(productos: list[dict], actualizado_en: str, whatsapp: str) -> str:
    json_seguro = json.dumps(productos, ensure_ascii=False).replace("</", "<\\/")
    titulo_esc = html.escape(NOMBRE_TIENDA)
    fecha_corta = actualizado_en.split(" ")[0]

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{titulo_esc} | Disponible Hoy</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet" />
  <style>
    :root {{
      --bg-top: #FDF9F7;
      --bg-bot: #F4E5E2;
      --blanco: #FFFFFF;
      --acento: #A65D6F;
      --acento-hover: #8E4B5C;
      --oro-rosa: #C4988E;
      --rosa-suave: #F4E4E7;
      --texto: #281E1D;
      --texto-suave: #5E4D4A;
      --borde: #E8D9D6;
      --sombra: 0 8px 24px rgba(135, 100, 98, 0.12);
    }}

    * {{ box-sizing: border-box; margin: 0; padding: 0; }}

    body {{
      font-family: 'Montserrat', -apple-system, BlinkMacSystemFont, sans-serif;
      background: linear-gradient(180deg, var(--bg-top) 0%, var(--bg-bot) 100%);
      background-attachment: fixed;
      color: var(--texto);
      min-height: 100vh;
      padding-bottom: 48px;
    }}

    header {{
      background: rgba(255, 255, 255, 0.92);
      backdrop-filter: blur(10px);
      border-bottom: 1px solid var(--borde);
      position: sticky;
      top: 0;
      z-index: 20;
      padding: 14px 16px 12px;
    }}

    .header-inner {{
      max-width: 1120px;
      margin: 0 auto;
    }}

    .brand-row {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 10px;
    }}

    .brand-title {{
      font-family: 'Playfair Display', Georgia, serif;
      font-size: 1.35rem;
      font-weight: 700;
      color: var(--texto);
      letter-spacing: 0.2px;
    }}

    .badge-update {{
      font-size: 0.72rem;
      font-weight: 600;
      color: var(--acento);
      background: var(--rosa-suave);
      padding: 4px 10px;
      border-radius: 999px;
      white-space: nowrap;
    }}

    .search-box {{
      position: relative;
      margin-bottom: 10px;
    }}

    .search-box input {{
      width: 100%;
      padding: 11px 16px;
      border-radius: 999px;
      border: 1.5px solid var(--borde);
      background: var(--bg-top);
      font-family: inherit;
      font-size: 0.92rem;
      color: var(--texto);
      outline: none;
      transition: border-color 0.2s;
    }}

    .search-box input:focus {{
      border-color: var(--acento);
      background: var(--blanco);
    }}

    .filters {{
      display: flex;
      gap: 8px;
      overflow-x: auto;
      padding-bottom: 4px;
      scrollbar-width: none;
    }}

    .filters::-webkit-scrollbar {{ display: none; }}

    .pill {{
      border: 1.5px solid var(--borde);
      background: var(--blanco);
      color: var(--texto-suave);
      padding: 7px 14px;
      border-radius: 999px;
      font-family: inherit;
      font-size: 0.8rem;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
      transition: all 0.2s;
    }}

    .pill.active {{
      background: var(--acento);
      border-color: var(--acento);
      color: var(--blanco);
    }}

    main {{
      max-width: 1120px;
      margin: 18px auto 0;
      padding: 0 14px;
    }}

    .meta-bar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 14px;
      font-size: 0.82rem;
      color: var(--texto-suave);
      font-weight: 500;
    }}

    .grid {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 12px;
    }}

    @media (min-width: 700px) {{
      .grid {{ grid-template-columns: repeat(3, 1fr); gap: 18px; }}
    }}

    @media (min-width: 1024px) {{
      .grid {{ grid-template-columns: repeat(4, 1fr); gap: 20px; }}
    }}

    .card {{
      background: var(--blanco);
      border-radius: 18px;
      border: 1px solid var(--borde);
      box-shadow: var(--sombra);
      overflow: hidden;
      display: flex;
      flex-direction: column;
      cursor: pointer;
      transition: transform 0.18s ease;
    }}

    .card:active {{ transform: scale(0.985); }}

    .card-img-wrap {{
      position: relative;
      width: 100%;
      aspect-ratio: 1 / 1;
      background: #FFFFFF;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
      border-bottom: 1px solid var(--borde);
    }}

    .card-img-wrap img {{
      width: 100%;
      height: 100%;
      object-fit: contain;
      padding: 6px;
    }}

    .tag-top {{
      position: absolute;
      top: 8px;
      left: 8px;
      background: var(--acento);
      color: var(--blanco);
      font-size: 0.66rem;
      font-weight: 700;
      letter-spacing: 0.5px;
      padding: 4px 9px;
      border-radius: 999px;
      text-transform: uppercase;
    }}

    .tag-code {{
      position: absolute;
      bottom: 8px;
      right: 8px;
      background: rgba(255, 255, 255, 0.92);
      color: var(--texto);
      border: 1px solid var(--oro-rosa);
      font-size: 0.68rem;
      font-weight: 700;
      padding: 3px 8px;
      border-radius: 999px;
    }}

    .card-body {{
      padding: 12px;
      display: flex;
      flex-direction: column;
      flex: 1;
      gap: 6px;
    }}

    .card-cat {{
      font-size: 0.68rem;
      font-weight: 700;
      color: var(--acento);
      text-transform: uppercase;
      letter-spacing: 0.8px;
    }}

    .card-title {{
      font-family: 'Playfair Display', Georgia, serif;
      font-size: 0.98rem;
      font-weight: 700;
      line-height: 1.25;
      color: var(--texto);
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}

    .card-price {{
      font-size: 1.15rem;
      font-weight: 700;
      color: var(--texto);
      margin-top: auto;
      padding-top: 4px;
    }}

    .card-price span {{
      font-size: 0.72rem;
      font-weight: 600;
      color: var(--texto-suave);
    }}

    .card-sizes {{
      font-size: 0.72rem;
      color: var(--texto-suave);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}

    .empty {{
      text-align: center;
      padding: 48px 16px;
      color: var(--texto-suave);
      font-size: 0.95rem;
    }}

    /* Modal de detalle */
    .modal-backdrop {{
      position: fixed;
      inset: 0;
      background: rgba(40, 30, 29, 0.55);
      backdrop-filter: blur(4px);
      display: none;
      align-items: flex-end;
      justify-content: center;
      z-index: 50;
      padding: 0;
    }}

    @media (min-width: 700px) {{
      .modal-backdrop {{ align-items: center; padding: 20px; }}
    }}

    .modal-backdrop.open {{ display: flex; }}

    .modal {{
      background: var(--blanco);
      width: 100%;
      max-width: 520px;
      max-height: 92vh;
      overflow-y: auto;
      border-radius: 24px 24px 0 0;
      padding: 18px 18px 24px;
      position: relative;
      box-shadow: 0 18px 40px rgba(0, 0, 0, 0.25);
    }}

    @media (min-width: 700px) {{
      .modal {{ border-radius: 24px; }}
    }}

    .modal-close {{
      position: absolute;
      top: 14px;
      right: 14px;
      width: 36px;
      height: 36px;
      border-radius: 50%;
      border: 1px solid var(--borde);
      background: var(--blanco);
      color: var(--texto);
      font-size: 1.2rem;
      font-weight: 700;
      cursor: pointer;
      z-index: 5;
    }}

    .gallery-main {{
      width: 100%;
      aspect-ratio: 1 / 1;
      background: var(--bg-top);
      border-radius: 16px;
      border: 1px solid var(--borde);
      overflow: hidden;
      display: flex;
      align-items: center;
      justify-content: center;
      margin-bottom: 10px;
    }}

    .gallery-main img {{
      width: 100%;
      height: 100%;
      object-fit: contain;
    }}

    .gallery-thumbs {{
      display: flex;
      gap: 8px;
      margin-bottom: 16px;
      overflow-x: auto;
    }}

    .thumb {{
      width: 66px;
      height: 66px;
      border-radius: 10px;
      border: 2px solid var(--borde);
      overflow: hidden;
      cursor: pointer;
      flex-shrink: 0;
      background: var(--blanco);
    }}

    .thumb.active {{ border-color: var(--acento); }}

    .thumb img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
    }}

    .modal-cat {{
      font-size: 0.74rem;
      font-weight: 700;
      color: var(--acento);
      text-transform: uppercase;
      letter-spacing: 1px;
      margin-bottom: 4px;
    }}

    .modal-title {{
      font-family: 'Playfair Display', Georgia, serif;
      font-size: 1.4rem;
      font-weight: 700;
      line-height: 1.2;
      margin-bottom: 8px;
    }}

    .modal-price {{
      font-size: 1.55rem;
      font-weight: 700;
      margin-bottom: 14px;
    }}

    .modal-price span {{
      font-size: 0.85rem;
      color: var(--texto-suave);
      font-weight: 600;
    }}

    .size-label {{
      font-size: 0.76rem;
      font-weight: 700;
      color: var(--texto-suave);
      text-transform: uppercase;
      letter-spacing: 0.8px;
      margin-bottom: 8px;
    }}

    .size-grid {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 18px;
    }}

    .size-btn {{
      padding: 8px 16px;
      border-radius: 999px;
      border: 1.5px solid var(--oro-rosa);
      background: var(--bg-top);
      color: var(--texto);
      font-family: inherit;
      font-size: 0.85rem;
      font-weight: 700;
      cursor: pointer;
      transition: all 0.15s;
    }}

    .size-btn.selected {{
      background: var(--acento);
      border-color: var(--acento);
      color: var(--blanco);
    }}

    .btn-wa {{
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      width: 100%;
      padding: 14px 18px;
      border-radius: 999px;
      background: var(--acento);
      color: var(--blanco);
      text-decoration: none;
      font-weight: 700;
      font-size: 0.95rem;
      letter-spacing: 0.4px;
      transition: background 0.2s;
    }}

    .btn-wa:hover {{ background: var(--acento-hover); }}

    .modal-note {{
      text-align: center;
      font-size: 0.76rem;
      color: var(--texto-suave);
      margin-top: 10px;
    }}
  </style>
</head>
<body>
  <header>
    <div class="header-inner">
      <div class="brand-row">
        <div class="brand-title">{titulo_esc}</div>
        <div class="badge-update">Actualizado: {fecha_corta}</div>
      </div>
      <div class="search-box">
        <input id="searchInput" type="search" placeholder="Buscar modelo, talla o código (ej. M-AE9C)..." autocomplete="off" />
      </div>
      <div class="filters" id="filtersBar"></div>
    </div>
  </header>

  <main>
    <div class="meta-bar">
      <span id="countLabel">Cargando catálogo...</span>
      <span>Entregas y envíos seguros</span>
    </div>
    <div class="grid" id="catalogGrid"></div>
    <div class="empty" id="emptyState" style="display:none;">
      No encontramos modelos con ese filtro. Prueba otra búsqueda.
    </div>
  </main>

  <div class="modal-backdrop" id="modalBackdrop">
    <div class="modal" role="dialog" aria-modal="true">
      <button class="modal-close" id="modalClose" aria-label="Cerrar">&times;</button>
      <div class="gallery-main"><img id="modalMainImg" src="" alt="" /></div>
      <div class="gallery-thumbs" id="modalThumbs"></div>
      <div class="modal-cat" id="modalCat"></div>
      <h2 class="modal-title" id="modalTitle"></h2>
      <div class="modal-price" id="modalPrice"></div>
      <div class="size-label">Elige tu talla disponible:</div>
      <div class="size-grid" id="modalSizes"></div>
      <a class="btn-wa" id="modalWaBtn" href="#" target="_blank" rel="noopener">
        Pedir por WhatsApp
      </a>
      <div class="modal-note">Producto nuevo y original · Confirmamos tu talla al instante</div>
    </div>
  </div>

  <script id="catalogo-data" type="application/json">{json_seguro}</script>
  <script>
    const WHATSAPP_NUMBER = "{whatsapp}";
    const PRODUCTOS = JSON.parse(document.getElementById("catalogo-data").textContent);

    let filtroActivo = "TODOS";
    let busqueda = "";
    let productoActual = null;
    let tallaSeleccionada = "";

    const filtersBar = document.getElementById("filtersBar");
    const catalogGrid = document.getElementById("catalogGrid");
    const countLabel = document.getElementById("countLabel");
    const emptyState = document.getElementById("emptyState");
    const searchInput = document.getElementById("searchInput");

    const modalBackdrop = document.getElementById("modalBackdrop");
    const modalClose = document.getElementById("modalClose");
    const modalMainImg = document.getElementById("modalMainImg");
    const modalThumbs = document.getElementById("modalThumbs");
    const modalCat = document.getElementById("modalCat");
    const modalTitle = document.getElementById("modalTitle");
    const modalPrice = document.getElementById("modalPrice");
    const modalSizes = document.getElementById("modalSizes");
    const modalWaBtn = document.getElementById("modalWaBtn");

    function construirFiltros() {{
      const categorias = [...new Set(PRODUCTOS.map(p => p.categoria))].sort();
      const opciones = [
        {{ id: "TODOS", label: `Todos (${{PRODUCTOS.length}})` }},
        {{ id: "MAS_VENDIDOS", label: "★ Más vendidos" }},
        ...categorias.map(c => ({{ id: c, label: c }}))
      ];

      filtersBar.innerHTML = "";
      opciones.forEach(op => {{
        const btn = document.createElement("button");
        btn.className = "pill" + (filtroActivo === op.id ? " active" : "");
        btn.textContent = op.label;
        btn.onclick = () => {{
          filtroActivo = op.id;
          construirFiltros();
          renderizarCatalogo();
        }};
        filtersBar.appendChild(btn);
      }});
    }}

    function filtrarProductos() {{
      const q = busqueda.trim().toLowerCase();
      return PRODUCTOS.filter(p => {{
        if (filtroActivo === "MAS_VENDIDOS" && !p.mas_vendido) return false;
        if (filtroActivo !== "TODOS" && filtroActivo !== "MAS_VENDIDOS" && p.categoria !== filtroActivo) return false;
        if (!q) return true;
        const texto = `${{p.titulo}} ${{p.codigo}} ${{p.categoria}} ${{p.tallas.join(" ")}}`.toLowerCase();
        return texto.includes(q);
      }});
    }}

    function renderizarCatalogo() {{
      const lista = filtrarProductos();
      countLabel.textContent = `${{lista.length}} modelo${{lista.length === 1 ? "" : "s"}} disponible${{lista.length === 1 ? "" : "s"}}`;
      catalogGrid.innerHTML = "";

      if (lista.length === 0) {{
        emptyState.style.display = "block";
        return;
      }}
      emptyState.style.display = "none";

      lista.forEach(p => {{
        const card = document.createElement("article");
        card.className = "card";
        card.onclick = () => abrirModal(p);

        const badge = p.destacado
          ? '<span class="tag-top">Destacado</span>'
          : (p.mas_vendido ? '<span class="tag-top">Más vendido</span>' : "");

        card.innerHTML = `
          <div class="card-img-wrap">
            ${{badge}}
            <img src="${{p.imagenes[0]}}" alt="${{p.titulo}}" loading="lazy" />
            <span class="tag-code">${{p.codigo}}</span>
          </div>
          <div class="card-body">
            <div class="card-cat">${{p.categoria}}</div>
            <h3 class="card-title">${{p.titulo}}</h3>
            <div class="card-price">$${{p.precio}} <span>MXN</span></div>
            <div class="card-sizes">Tallas: ${{p.tallas.join(", ")}}</div>
          </div>
        `;
        catalogGrid.appendChild(card);
      }});
    }}

    function actualizarLinkWhatsApp() {{
      if (!productoActual) return;
      const tallaTxt = tallaSeleccionada ? ` en talla ${{tallaSeleccionada}}` : "";
      const msg = `Hola, me interesa el modelo ${{productoActual.titulo}} (Código ${{productoActual.codigo}})${{tallaTxt}}. ¿Lo tienes disponible?`;
      modalWaBtn.href = `https://wa.me/${{WHATSAPP_NUMBER}}?text=${{encodeURIComponent(msg)}}`;
      modalWaBtn.textContent = tallaSeleccionada
        ? `Pedir talla ${{tallaSeleccionada}} por WhatsApp`
        : `Preguntar por código ${{productoActual.codigo}}`;
    }}

    function abrirModal(p) {{
      productoActual = p;
      tallaSeleccionada = p.tallas.length === 1 ? p.tallas[0] : "";

      modalMainImg.src = p.imagenes[0];
      modalMainImg.alt = p.titulo;
      modalCat.textContent = `${{p.categoria}} · Código ${{p.codigo}}`;
      modalTitle.textContent = p.titulo;
      modalPrice.innerHTML = `$${{p.precio}} <span>MXN</span>`;

      modalThumbs.innerHTML = "";
      p.imagenes.forEach((src, idx) => {{
        const div = document.createElement("div");
        div.className = "thumb" + (idx === 0 ? " active" : "");
        div.innerHTML = `<img src="${{src}}" alt="Vista ${{idx + 1}}" />`;
        div.onclick = () => {{
          modalMainImg.src = src;
          modalThumbs.querySelectorAll(".thumb").forEach(t => t.classList.remove("active"));
          div.classList.add("active");
        }};
        modalThumbs.appendChild(div);
      }});

      modalSizes.innerHTML = "";
      p.tallas.forEach(t => {{
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "size-btn" + (tallaSeleccionada === t ? " selected" : "");
        btn.textContent = t;
        btn.onclick = () => {{
          tallaSeleccionada = t;
          modalSizes.querySelectorAll(".size-btn").forEach(b => b.classList.remove("selected"));
          btn.classList.add("selected");
          actualizarLinkWhatsApp();
        }};
        modalSizes.appendChild(btn);
      }});

      actualizarLinkWhatsApp();
      modalBackdrop.classList.add("open");
      document.body.style.overflow = "hidden";
    }}

    function cerrarModal() {{
      modalBackdrop.classList.remove("open");
      document.body.style.overflow = "";
    }}

    modalClose.onclick = cerrarModal;
    modalBackdrop.onclick = (e) => {{ if (e.target === modalBackdrop) cerrarModal(); }};
    document.addEventListener("keydown", (e) => {{ if (e.key === "Escape") cerrarModal(); }});
    searchInput.addEventListener("input", (e) => {{
      busqueda = e.target.value;
      renderizarCatalogo();
    }});

    construirFiltros();
    renderizarCatalogo();
  </script>
</body>
</html>
"""


def main() -> None:
    DIR_DIST_WEB.mkdir(parents=True, exist_ok=True)
    whatsapp = os.getenv("WHATSAPP_NUMBER", "").strip() or WHATSAPP_DEFAULT

    productos, actualizado_en = cargar_productos_sanitizados()
    html_final = construir_html(productos, actualizado_en, whatsapp)

    RUTA_INDEX_HTML.write_text(html_final, encoding="utf-8")
    (DIR_DIST_WEB / ".nojekyll").write_text("", encoding="utf-8")

    print(f"Catálogo web generado: {RUTA_INDEX_HTML}")
    print(f"Productos publicados: {len(productos)} (100% blindados con M-XXXX)")
    if whatsapp == WHATSAPP_DEFAULT:
        print("[AVISO] Usando número de WhatsApp de ejemplo. Configura WHATSAPP_NUMBER antes de publicar.")


if __name__ == "__main__":
    main()