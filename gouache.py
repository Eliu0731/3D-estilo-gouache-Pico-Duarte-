"""Relieve 3D estilo gouache (pintura al agua opaca) de la Cordillera Central dominicana con el DTM GEM-15 (Google, 15 m) y Blender.

    import gouache
    gouache.generar("Pico Duarte")                                   # imagen final

Pasos, como en el desglose de referencia:
  01 Datos   GEM-15 (DTM 15 m) del área que ve la cámara (se calcula a partir de la posición de la cámara).
  02 Malla   las alturas se vuelven picos (malla en kilómetros, exageración vertical opcional).
  03 Resolución  malla fija o adaptativa (Cycles: más fina en las laderas cercanas).
  04 Sombreador base  la altura y la pendiente deciden el color (bosque, pinar, sabana de altura, roca; o nieve en la paleta alpina).
  05 Sol     sol bajo y cálido: sombras largas; cielo azul pizarra que rellena las sombras.
  06 Gouache filtro Kuwahara anisotrópico (pinceladas que siguen las formas) y sombras azul pizarra.
  07 Cámara  perspectiva con poca profundidad de campo: la montaña parece una maqueta.
Capas opcionales: pueblos, picos (altura leída del DEM), montañas y ríos, proyectadas con la misma cámara y ocultas si quedan detrás del relieve.
"""
import argparse, json, math, os, shutil, subprocess, sys, tarfile
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
Image.MAX_IMAGE_PIXELS = None
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import gem15, capas_geo

UTM = 32619
BLENDER_URL = "https://download.blender.org/release/Blender4.2/blender-4.2.3-linux-x64.tar.xz"

# zona: (lat, lon, buscar_cumbre, azimut_cámara, elevación_cámara, distancia_km, subtítulo)
ZONAS = {
    "Pico Duarte": (19.0231, -70.9984, True, 200, 30, 8.0, "Cordillera Central · República Dominicana"),
    "Loma La Rucilla": (19.04472, -70.95785, True, 150, 34, 10.0, "Cordillera Central · República Dominicana"),
    "Alto de la Bandera (Valle Nuevo)": (18.81362, -70.62633, True, 225, 34, 10.0, "Parque Nacional Valle Nuevo · República Dominicana"),
    "Valle de Constanza": (18.90919, -70.74499, False, 200, 38, 13.0, "Cordillera Central · República Dominicana"),
}
# puntos de GeoNames corridos: posición corregida de la cumbre (lat, lon)
CUMBRES = {"Pico Duarte": (19.0231, -70.9984)}
CALIDAD = {"borrador (1280×720, 16 muestras)": (1280, 720, 16), "media (1920×1080, 48 muestras)": (1920, 1080, 48),
           "alta (3840×2160, 96 muestras)": (3840, 2160, 96)}
FORMATOS = {"16:9 (video)": 16 / 9, "4:5 (Instagram)": 4 / 5, "1:1": 1.0, "3:2 (foto)": 1.5}
PALETAS = ["trópico (Cordillera Central)", "alpina (nieve en cumbres)", "seca (verano)"]
CREDITOS_BASE = {"elaboracion": "@elisaurysuárez", "dem": gem15.CREDITO, "render": "Blender (Cycles)", "nota": ""}


# ------------------------------------------------------------------ Blender
def instalar_blender(destino="blender_portable"):
    """Descarga Blender 4.2 LTS portable (Linux) y devuelve la ruta del ejecutable (Colab)."""
    exe = os.path.join(destino, "blender-4.2.3-linux-x64", "blender")
    if os.path.exists(exe): return exe
    os.makedirs(destino, exist_ok=True); tar = os.path.join(destino, "b.tar.xz")
    subprocess.run(["curl", "-sL", "-o", tar, BLENDER_URL], check=True)
    with tarfile.open(tar) as t: t.extractall(destino)
    os.remove(tar); return exe


def _blender(blender):
    b = blender or os.environ.get("BLENDER") or shutil.which("blender")
    if not b: raise SystemExit("No encuentro Blender. En Colab: blender = gouache.instalar_blender() y generar(..., blender=blender).")
    return b


# ------------------------------------------------------------------ DEM
def leer_dem(x0, y0, x1, y1, cs, carpeta):
    """DTM GEM-15 sobre la rejilla UTM 19N (x0, y1 = esquina NO) a cs m. Lee por /vsicurl (Colab); si falla, baja la celda (~200 MB)."""
    import rasterio
    from rasterio.transform import from_origin
    from rasterio.warp import reproject, Resampling, transform_bounds
    w, h = int(round((x1 - x0) / cs)), int(round((y1 - y0) / cs)); tr = from_origin(x0, y1, cs, cs)
    z = np.full((h, w), np.nan, np.float32); lo0, la0, lo1, la1 = transform_bounds(f"EPSG:{UTM}", "EPSG:4326", x0, y0, x1, y1)
    cache = os.path.join(carpeta, f"dem_{int(x0)}_{int(y1)}_{w}x{h}_{cs:g}.npy")
    if os.path.exists(cache): return np.load(cache)
    for u in gem15.fuentes((lo0, la0, lo1, la1)):
        tmp = np.full((h, w), np.nan, np.float32)
        def pegar(s): reproject(rasterio.band(s, 1), tmp, dst_transform=tr, dst_crs=f"EPSG:{UTM}", resampling=Resampling.bilinear, dst_nodata=np.nan)
        try:
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"), rasterio.open("/vsicurl/" + u) as s: pegar(s)
        except Exception:
            with rasterio.open(gem15.descargar(u, os.path.join(carpeta, "gem15"))) as s: pegar(s)
        m = np.isnan(z) & ~np.isnan(tmp); z[m] = tmp[m]
    if np.isnan(z).all(): raise SystemExit("GEM-15 no tiene datos para esta zona.")
    if np.isnan(z).any():                                   # huecos del DTM: se rellenan desde los bordes (no con 0 m, que abriría pozos falsos)
        import cv2
        mk = np.isnan(z).astype(np.uint8); z0 = np.nan_to_num(z, nan=float(np.nanmean(z))).astype(np.float32)
        z = cv2.inpaint(z0, mk, 7, cv2.INPAINT_TELEA)
    os.makedirs(carpeta, exist_ok=True); np.save(cache, z); return z


def a_utm(lon, lat):
    from pyproj import Transformer
    return Transformer.from_crs(4326, UTM, always_xy=True).transform(lon, lat)


def cumbre(lon, lat, carpeta, radio=700.0):
    """Ajusta el punto al máximo del DEM en un radio (el punto de GeoNames suele estar corrido). Devuelve (x, y, altura) UTM."""
    x, y = a_utm(lon, lat); cs = 15.0
    z = leer_dem(x - radio, y - radio, x + radio, y + radio, cs, carpeta)
    yy, xx = np.mgrid[0:z.shape[0], 0:z.shape[1]]; d = np.hypot((xx + .5) * cs - radio, radio - (yy + .5) * cs); z2 = np.where(d <= radio, z, -1e9)
    i, j = np.unravel_index(np.argmax(z2), z.shape)
    return x - radio + (j + .5) * cs, y + radio - (i + .5) * cs, float(z[i, j])


def clases_cobertura(x0, y1, ancho, alto, cs, datos):
    """Clases de ESA WorldCover en la rejilla de la textura; None si no se pueden leer (se usa el color por altura y pendiente)."""
    try:
        import worldcover
        return worldcover.clases(x0, y1, ancho, alto, cs, datos)
    except Exception as e:
        print("  (WorldCover no disponible, color por altura y pendiente:", repr(e)[:90], ")"); return None


# ------------------------------------------------------------------ cámara
def camara(T, az, elev, dist):
    """Cámara que mira al punto T=(x, y, z) en km desde el azimut `az` (de dónde mira, 0 = norte), `elev` grados sobre el horizonte, a `dist` km."""
    a, e = math.radians(az), math.radians(elev)
    C = np.array(T) + dist * np.array([math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)])
    f = np.array(T) - C; f /= np.linalg.norm(f); r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r); u = np.cross(r, f)
    M = np.eye(4); M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = r, u, -f, C
    return C, M


def proyectar(Pk, M, focal, ancho, alto, shift=0.0):
    """Puntos (N×3, km) -> píxeles (N×2) y profundidad. Sensor horizontal de 36 mm y desplazamiento vertical `shift`, como en Blender."""
    R = M[:3, :3]; C = M[:3, 3]; q = (np.asarray(Pk) - C) @ R; prof = -q[:, 2]
    k = focal / 36.0 * ancho
    return np.column_stack([ancho / 2 + q[:, 0] / prof * k, alto / 2 - q[:, 1] / prof * k + shift * ancho]), prof


def rayo(M, focal, ancho, alto, px, py, shift=0.0):
    R = M[:3, :3]; k = focal / 36.0 * ancho
    d = R @ np.array([(px - ancho / 2) / k, -(py - alto / 2) / k + shift * ancho / k, -1.0]); return d / np.linalg.norm(d)


def distancia_terreno(C, d, zkm, x0k, y1k, csk, max_km=60.0):
    """Distancia (km) a la que el rayo C + t·d toca el relieve (zkm, km exagerados); None si no lo toca."""
    H, W = zkm.shape
    for t in np.arange(0.2, max_km, 0.05):
        q = C + d * t; j = int((q[0] - x0k) / csk); i = int((y1k - q[1]) / csk)
        if 0 <= i < H and 0 <= j < W and zkm[i, j] >= q[2]: return t
    return None


def huella(C, M, focal, ancho, alto, z_suelo, max_km=45.0, shift=0.0):
    """Rectángulo (km) del terreno que ve la cámara: corta los rayos de la imagen con el plano z = z_suelo."""
    pts = [C[:2]]
    for px in np.linspace(0, ancho, 7):
        for py in np.linspace(0, alto, 5):
            d = rayo(M, focal, ancho, alto, px, py, shift)
            t = (z_suelo - C[2]) / d[2] if d[2] < -1e-3 else max_km
            pts.append((C + d * min(t, max_km))[:2])
    p = np.array(pts); return p.min(0), p.max(0)


def malla_adaptativa(info, focal, ancho, alto, ex, n_col=1500, archivo=None):
    """Paso «03 Resolución»: malla en abanico desde la cámara. Columnas = rayos con el mismo ángulo; filas espaciadas en proporción a la distancia,
    así cada celda ocupa más o menos lo mismo en pantalla: las laderas cercanas tienen una malla más fina y las lejanas más gruesa."""
    import cv2
    z = info["z"]; cs = info["cs"] / 1000; ox, oy = info["origen"]; x0k = (info["x0"] - ox) / 1000; y1k = (info["y1"] - oy) / 1000
    H, W = z.shape; x1k = x0k + W * cs; y0k = y1k - H * cs; C = np.array(info["C"]); zkm = z * ex / 1000
    f = np.array(info["T"][:2]) - C[:2]; f /= np.linalg.norm(f); r = np.array([f[1], -f[0]])
    esq = np.array([[x0k, y0k], [x1k, y0k], [x0k, y1k], [x1k, y1k]]) - C[:2]
    v_esq = esq @ f; u_esq = esq @ r
    # distancias cercana/lejana realmente visibles (rayos del borde inferior y superior de la imagen)
    cerca = []
    for px in np.linspace(0, ancho, 5):
        dr = rayo(info["M"], focal, ancho, alto, px, alto, info["encuadre"]); t = distancia_terreno(C, dr, zkm, x0k, y1k, cs)
        if t: cerca.append(float((dr[:2] * t) @ f))
    vmin = max(0.15, 0.6 * (min(cerca) if cerca else 1.0)); vmax = max(v_esq.max(), vmin * 1.5)
    ang = u_esq / np.maximum(v_esq, vmin); semi = 1.35 * 18.0 / focal               # campo de visión horizontal + 35 % de margen (sombras de fuera del cuadro)
    zmin = float(zkm.min())
    for px in (0, ancho):                                                            # esquinas de la imagen: con la cámara inclinada, abajo se abre más
        for py in (0, alto):
            dr = rayo(info["M"], focal, ancho, alto, px, py, info["encuadre"])
            if dr[2] < -1e-3:
                h = dr[:2] * (zmin - C[2]) / dr[2]; semi = max(semi, 1.15 * abs(float(h @ r)) / max(float(h @ f), vmin))
    s0, s1 = max(ang.min(), -semi), min(ang.max(), semi)
    d = (s1 - s0) / n_col; nv = int(math.ceil(math.log(vmax / vmin) / math.log(1 + d)))
    nv = min(nv, int(6.0e6 / n_col)); vs = vmin * np.exp(np.linspace(0, math.log(vmax / vmin), nv)); ss = np.linspace(s0, s1, n_col + 1)
    S, V = np.meshgrid(ss, vs); U = S * V
    X = C[0] + V * f[0] + U * r[0]; Y = C[1] + V * f[1] + U * r[1]
    col = (X - x0k) / cs - 0.5; fil = (y1k - Y) / cs - 0.5
    Z = cv2.remap(z.astype(np.float32), col.astype(np.float32), fil.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    dentro = (X >= x0k) & (X <= x1k) & (Y >= y0k) & (Y <= y1k)
    nf, nc = X.shape; idx = np.arange(nf * nc).reshape(nf, nc)
    q = np.column_stack([idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, 1:].ravel(), idx[1:, :-1].ravel()])
    ok = dentro.ravel()[q].all(1); q = q[ok]
    usados = np.unique(q); nuevo = -np.ones(nf * nc, np.int64); nuevo[usados] = np.arange(len(usados))
    vert = np.column_stack([X.ravel()[usados], Y.ravel()[usados], Z.ravel()[usados] * ex / 1000]).astype(np.float32)
    uv = np.column_stack([(X.ravel()[usados] - x0k) / (W * cs), 1 - (y1k - Y.ravel()[usados]) / (H * cs)]).astype(np.float32)
    caras = nuevo[q].astype(np.int32)
    if archivo: np.savez(archivo, vert=vert, uv=uv, caras=caras)
    return len(vert), len(caras)


# ------------------------------------------------------------------ sombreador base (colores por altura y pendiente)
def _ruido(h, w, escala_px, semilla):
    rng = np.random.default_rng(semilla); import cv2
    out = np.zeros((h, w), np.float32); a = 1.0
    for k in range(4):
        s = max(2, int(escala_px / 2 ** k)); g = rng.standard_normal((h // s + 2, w // s + 2)).astype(np.float32)
        out += a * cv2.resize(g, (w, h), interpolation=cv2.INTER_CUBIC); a *= 0.5
    return out / 1.9


def textura(z, cs, paleta, ex=1.0, clases=None):
    """Color (uint8 RGB) a partir de la altura (m) y la pendiente: el «sombreador base».
    clases (misma forma que z, ESA WorldCover): si se da, el color sale de la cobertura real (bosque, pinar, pasto, cultivo, suelo…) y la altura/pendiente lo matizan."""
    if clases is not None and not paleta.startswith("alpina"): return _textura_cobertura(z, cs, paleta, ex, clases)
    import cv2
    gy, gx = np.gradient(z, cs); pend = np.degrees(np.arctan(np.hypot(gx, gy)))
    lap = cv2.Laplacian(cv2.GaussianBlur(z, (0, 0), 2.0), cv2.CV_32F) / cs ** 2; conv = np.clip(-lap * 40, -1, 1)   # >0 crestas, <0 vaguadas
    n1 = _ruido(*z.shape, 40, 1); n2 = _ruido(*z.shape, 8, 2); n3 = _ruido(*z.shape, 3, 3)
    sm = lambda x, a, b: np.clip((x - a) / (b - a), 0, 1) ** 2 * (3 - 2 * np.clip((x - a) / (b - a), 0, 1))
    C = lambda rgb: np.array(rgb, np.float32) / 255
    if paleta.startswith("alpina"):
        base = C((118, 138, 72)) * (1 - sm(z + 120 * n1, 1200, 2000))[..., None] + C((96, 104, 74)) * sm(z + 120 * n1, 1200, 2000)[..., None]
        roca = C((128, 116, 102)); nieve = C((238, 241, 246))
        w_roca = sm(pend + 6 * n2, 30, 42); col = base * (1 - w_roca[..., None]) + roca * w_roca[..., None]
        tope = np.percentile(z, 88); w_n = sm(z + 120 * n1, tope - 60, tope + 160) * (1 - sm(pend + 5 * n2, 38, 50))
        col = col * (1 - w_n[..., None]) + nieve * w_n[..., None]
    else:
        seca = paleta.startswith("seca")
        pasto = C((190, 172, 104) if seca else (176, 166, 96)); lat = C((128, 120, 72) if seca else (92, 122, 64))
        pinar = C((138, 126, 78) if seca else (118, 122, 72)); sabana = C((210, 186, 126) if seca else (204, 180, 118)); roca = C((172, 144, 108))
        w_pin = sm(z + 150 * n1, 1600, 2100)
        bosque = lat * (1 - w_pin[..., None]) + pinar * w_pin[..., None]
        w_pasto = (1 - sm(z + 200 * n1, 700, 1300)) * (1 - sm(pend, 12, 25))           # llanos y valles bajos: pasto/cultivo
        col = bosque * (1 - w_pasto[..., None]) + pasto * w_pasto[..., None]
        w_sab = sm(z, 1500, 1800) * (1 - sm(pend + 3 * n2, 7, 14)) * np.clip(0.5 + n1, 0, 1)   # sabanas y valles de altura (Bao, Tetero)
        col = col * (1 - w_sab[..., None]) + sabana * w_sab[..., None]
        w_r = 0.8 * sm(pend * ex ** 0.5 + 4 * n2, 44, 56); col = col * (1 - w_r[..., None]) + roca * w_r[..., None]
        luz = np.clip(0.5 + 0.5 * (gx * -0.5 + gy * 0.5) / (np.hypot(gx, gy) + 1e-3), 0, 1) * sm(pend, 10, 30)   # laderas soleadas más doradas
        col = col * (1 - 0.36 * luz[..., None]) + C((212, 178, 116)) * 0.36 * luz[..., None]
    col *= (1 + 0.12 * conv + 0.07 * n2 + 0.08 * n3)[..., None]                                     # crestas más claras, vaguadas más oscuras, grano de pincel
    return (np.clip(col, 0, 1) * 255).astype(np.uint8)


def _textura_cobertura(z, cs, paleta, ex, clases):
    import cv2
    gy, gx = np.gradient(z, cs); pend = np.degrees(np.arctan(np.hypot(gx, gy)))
    lap = cv2.Laplacian(cv2.GaussianBlur(z, (0, 0), 2.0), cv2.CV_32F) / cs ** 2; conv = np.clip(-lap * 40, -1, 1)
    n1 = _ruido(*z.shape, 30, 1); n2 = _ruido(*z.shape, 6, 2)
    sm = lambda x, a, b: np.clip((x - a) / (b - a), 0, 1) ** 2 * (3 - 2 * np.clip((x - a) / (b - a), 0, 1))
    C = lambda rgb: np.array(rgb, np.float32) / 255; seca = paleta.startswith("seca")
    # árboles: latifoliado abajo, pinar arriba (en la Cordillera Central el pinar domina sobre ~1 900 m)
    w_pin = sm(z + 120 * n1, 1700, 2100)[..., None]
    arbol = C((92, 120, 64) if not seca else (124, 120, 72)) * (1 - w_pin) + C((106, 116, 70) if not seca else (132, 124, 76)) * w_pin
    colores = {20: C((112, 128, 70)), 30: C((132, 148, 80) if not seca else (170, 160, 98)),          # arbustos y pastizal: vegetación, no suelo pelado
                40: C((160, 164, 92)), 50: C((172, 156, 138)),
               60: C((150, 140, 104)), 80: C((108, 140, 162)), 90: C((120, 142, 100)), 95: C((70, 104, 64)), 100: C((150, 150, 110))}
    sig = max(0.8, 12.0 / cs)                                                      # bordes de clase suaves (~6 m): sin escalones de píxel
    col = np.zeros(z.shape + (3,), np.float32); peso = np.zeros(z.shape, np.float32)
    for k in [10] + list(colores):
        m = (clases == k).astype(np.float32)
        if not m.any(): continue
        w = cv2.GaussianBlur(m, (0, 0), sig)
        c = arbol if k == 10 else colores[k]
        col += (c * w[..., None]) if k == 10 else w[..., None] * c; peso += w
    sin = peso < 1e-3; col[sin] = arbol[sin] if arbol.ndim == 3 else arbol; peso[sin] = 1
    col /= peso[..., None]
    w_r = 0.35 * sm(pend * ex ** 0.5 + 4 * n2, 50, 62); col = col * (1 - w_r[..., None]) + C((124, 124, 90)) * w_r[..., None]   # algo de roca solo en lo muy empinado
    col *= (1 + 0.10 * conv + 0.07 * n2 + 0.07 * n1)[..., None]
    return (np.clip(col, 0, 1) * 255).astype(np.uint8)


# ------------------------------------------------------------------ rótulos
def _fuente(tam, negrita=False):
    for c in (os.path.join(AQUI, "fuentes", "FiraSans-Bold.ttf" if negrita else "FiraSans-Regular.ttf"), "DejaVuSans-Bold.ttf" if negrita else "DejaVuSans.ttf"):
        try: return ImageFont.truetype(c, int(tam))
        except Exception: pass
    return ImageFont.load_default()


def _visible(Pk, C, zkm, x0k, y1k, csk):
    """¿Se ve el punto Pk desde C? Marcha a lo largo del rayo comparando con el relieve (km, ya exagerado)."""
    H, W = zkm.shape
    for t in np.linspace(0.03, 0.97, 60):
        q = C + (Pk - C) * t; j = int((q[0] - x0k) / csk); i = int((y1k - q[1]) / csk)
        if 0 <= i < H and 0 <= j < W and zkm[i, j] > q[2] + 0.004: return False
    return True


def _texto(img, xy, txt, tam, negrita=False, color=(255, 255, 255), sombra=(25, 30, 45)):
    """Texto claro con sombra suave (se lee sobre la pintura sin caja)."""
    capa = Image.new("RGBA", img.size, (0, 0, 0, 0)); d = ImageDraw.Draw(capa); F = _fuente(tam, negrita)
    d.multiline_text((xy[0] + tam * .05, xy[1] + tam * .07), txt, font=F, fill=sombra + (200,), anchor="ms", align="center", spacing=tam * .15)
    capa = capa.filter(ImageFilter.GaussianBlur(tam * .12)); img.alpha_composite(capa)
    ImageDraw.Draw(img).multiline_text(xy, txt, font=F, fill=color + (255,), anchor="ms", align="center", spacing=tam * .15)


def dibujar_capas(img, capas, info, tam=None):
    tam = {"pueblos": 1.0, "picos": 1.0, "montanas": 1.0} | (tam or {}); A, B = img.size; s = A / 1920
    C = np.array(info["C"]); M = np.array(info["M"]); zkm = info["zkm"]; x0k, y1k, csk = info["x0k"], info["y1k"], info["csk"]; ox, oy = info["origen"]
    def P3(x, y):
        xk, yk = (x - ox) / 1000, (y - oy) / 1000; i = int(np.clip((y1k - yk) / csk, 0, zkm.shape[0] - 1)); j = int(np.clip((xk - x0k) / csk, 0, zkm.shape[1] - 1))
        return np.array([xk, yk, zkm[i, j]])
    def en_cuadro(p): return 0.03 * A < p[0] < 0.97 * A and 0.06 * B < p[1] < 0.97 * B
    d = ImageDraw.Draw(img)
    for ln in capas.get("rios", []):                                           # ríos: tramos visibles
        pts = [P3(x, y) for x, y in ln[::max(1, len(ln) // 300)]]
        if len(pts) < 2: continue
        px, prof = proyectar(np.array(pts), M, info["focal"], A, B, info["shift"]); vis = [prof[k] > 0 and _visible(pts[k], C, zkm, x0k, y1k, csk) for k in range(len(pts))]
        for k in range(len(pts) - 1):
            if vis[k] and vis[k + 1]: d.line([tuple(px[k]), tuple(px[k + 1])], fill=(140, 185, 225, 230), width=max(2, int(3 * s)))
    def rotulo(p3, txt, t, negrita, alto_linea):
        (p,), (pr,) = proyectar(p3[None], M, info["focal"], A, B, info["shift"])
        if pr <= 0 or not en_cuadro(p) or not _visible(p3, C, zkm, x0k, y1k, csk): return
        if p[0] < 0.36 * A and p[1] - alto_linea * s - 2.4 * t * s < 0.2 * B: return            # no tapar el título (arriba a la izquierda)
        r = 4 * s; top = p[1] - alto_linea * s
        d.line([(p[0], p[1]), (p[0], top)], fill=(255, 255, 255, 220), width=max(1, int(1.6 * s)))
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=(255, 255, 255, 255), outline=(30, 35, 50, 255))
        _texto(img, (p[0], top - 8 * s), txt, t * s, negrita)
    for nom, x, y in capas.get("montanas", []): rotulo(P3(x, y), nom.upper(), 30 * tam["montanas"], True, 90)
    for nom, alt, x, y in capas.get("picos", []): rotulo(P3(x, y), f"{nom}\n{alt:,.0f} m".replace(",", " "), 27 * tam["picos"], True, 70)
    for nom, _, x, y in capas.get("pueblos", []): rotulo(P3(x, y), nom, 24 * tam["pueblos"], False, 45)
    return img


def reunir_capas(x0, y0, x1, y1, datos, pueblos=0, picos=0, montanas=0, rios=False, z=None, cs=15.0):
    """Busca las capas dentro del área (UTM). Picos: todos los de GeoNames en el área; altura y posición = máximo del DTM a ≤ 300 m del punto (nunca la altura de GeoNames),
    ordenados por esa altura y separados ~6 % del lado del área."""
    from shapely.geometry import box
    g = box(x0 + 300, y0 + 300, x1 - 300, y1 - 300); cap = {"pueblos": [], "picos": [], "montanas": [], "rios": []}; fuentes = []
    if pueblos: cap["pueblos"] = capas_geo.pueblos(g, datos, int(pueblos))
    if montanas: cap["montanas"] = capas_geo.montanas(g, datos, int(montanas))
    if picos:
        # todos los picos de GeoNames dentro del área (PK, MT, HLL); la altura y la posición fina salen del DTM y se ordenan por esa altura
        try: filas = [r for r in capas_geo._geonames(datos) if r[7] in ("PK", "MT", "HLL")]
        except Exception as e: print("  (picos no disponibles:", repr(e)[:90], ")"); filas = []
        out = []
        for nom, _, _, _, x, y in capas_geo._a_utm(filas):
            if nom in CUMBRES: x, y = a_utm(CUMBRES[nom][1], CUMBRES[nom][0])
            if not g.contains(capas_geo._punto(x, y)): continue
            j, i = int((x - x0) / cs), int((y1 - y) / cs); r = int(300 / cs)
            ven = z[max(0, i - r):i + r + 1, max(0, j - r):j + r + 1]
            if ven.size == 0: continue
            a, b = np.unravel_index(np.argmax(ven), ven.shape); ii, jj = max(0, i - r) + a, max(0, j - r) + b
            out.append((nom, float(z[ii, jj]), x0 + (jj + .5) * cs, y1 - (ii + .5) * cs))
        out.sort(key=lambda c: -c[1]); uni = []
        sep = max(700.0, 0.06 * max(x1 - x0, y1 - y0))                                  # ~1 km en un bloque de 16 km
        for c in out:                                                                   # sin repetir nombre (GeoNames trae duplicados con otra mayúscula)
            if all(math.hypot(c[2] - u[2], c[3] - u[3]) > sep and c[0].lower() != u[0].lower() for u in uni): uni.append(c)
        cap["picos"] = uni[:int(picos)]
    if rios: cap["rios"] = capas_geo.rios(g, datos, f"gouache_{int(x0)}_{int(y0)}")
    if cap["pueblos"] or cap["picos"] or cap["montanas"]: fuentes.append("GeoNames")
    if cap["rios"]: fuentes.append("OpenStreetMap")
    return cap, fuentes


# ------------------------------------------------------------------ composición
def gradacion(img, sombra_azul=0.6, calidez=0.75, saturacion=1.1, contraste=1.1):
    """Paso «06 Gouache»: sombras hacia azul pizarra, luces hacia ocre cálido, un poco más de saturación y contraste."""
    a = np.asarray(img).astype(np.float32) / 255; rgb = a[..., :3]
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    rgb = np.clip((rgb - 0.5) * contraste + 0.5, 0, 1); m = rgb.mean(-1, keepdims=True); rgb = np.clip(m + (rgb - m) * saturacion, 0, 1)
    w_s = np.clip(1 - lum / 0.5, 0, 1)[..., None] ** 1.1; w_l = np.clip((lum - 0.42) / 0.45, 0, 1)[..., None]
    pizarra = np.array([0.24, 0.42, 0.56], np.float32)
    rgb = rgb * (1 - 0.55 * sombra_azul * w_s) + (pizarra * (0.55 + 1.2 * lum[..., None]) + 0.35 * rgb) * (0.55 * sombra_azul * w_s)
    calido = np.array([1.05, 0.99, 0.90], np.float32)                                # luz cálida que aclara sin volver beige la vegetación
    rgb = rgb * (1 + (calido - 1) * (0.9 * calidez * w_l))
    a[..., :3] = np.clip(rgb, 0, 1); return Image.fromarray((a * 255).astype(np.uint8), "RGBA")


def componer(src, salida, titulo, subtitulo, pie, papel=0.35, estilo_titulo="arriba a la izquierda", sombra_azul=None, calidez=0.6, nitidez=0.0):
    img = Image.open(src).convert("RGBA"); A, B = img.size; s = A / 1920
    if nitidez > 0: img = img.filter(ImageFilter.UnsharpMask(radius=1.6 * A / 1920, percent=int(160 * nitidez), threshold=2))   # bordes de pincelada definidos
    if sombra_azul is not None: img = gradacion(img, sombra_azul, calidez)
    if papel > 0:                                                           # grano de papel/acuarela suave
        rng = np.random.default_rng(7); import cv2
        g = cv2.GaussianBlur(rng.standard_normal((B, A)).astype(np.float32), (0, 0), 1.2) * 0.6 + cv2.resize(rng.standard_normal((B // 8 + 1, A // 8 + 1)).astype(np.float32), (A, B), interpolation=cv2.INTER_CUBIC) * 0.4
        a = np.asarray(img).astype(np.float32); a[..., :3] *= (1 + 0.045 * papel * g)[..., None]; img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")
    if estilo_titulo != "sin título" and titulo:
        capa = Image.new("RGBA", img.size, (0, 0, 0, 0)); d = ImageDraw.Draw(capa)
        abajo = estilo_titulo.startswith("abajo")
        alto = int(B * 0.30); grad = np.linspace(0.55, 0, alto) ** 1.5 * 255 if not abajo else np.linspace(0, 0.55, alto) ** 1.5 * 255
        som = Image.fromarray(np.repeat(grad[:, None], A, 1).astype(np.uint8)); capa.paste(Image.new("RGBA", (A, alto), (14, 18, 30, 255)), (0, B - alto if abajo else 0), som)
        img.alpha_composite(capa); d = ImageDraw.Draw(img)
        tt = 96
        while tt > 40 and d.textlength(titulo, font=_fuente(tt * s, True)) > 0.8 * A: tt -= 4
        y0 = B - int(190 * s) if abajo else int(70 * s)
        d.text((int(70 * s), y0), titulo, font=_fuente(tt * s, True), fill=(250, 248, 240), anchor="lt")
        if subtitulo: d.text((int(74 * s), y0 + int((tt + 18) * s)), subtitulo, font=_fuente(34 * s), fill=(232, 230, 222), anchor="lt")
    d = ImageDraw.Draw(img); tp = 22
    if not pie: img.convert("RGB").save(salida, quality=93); return salida
    while tp > 12 and d.textlength(pie, font=_fuente(tp * s)) > 0.9 * A: tp -= 1
    _texto(img, (A - d.textlength(pie, font=_fuente(tp * s)) / 2 - int(40 * s), B - int(28 * s)), pie, tp * s, False, (245, 243, 235))
    img.convert("RGB").save(salida, quality=93); return salida


def armar_pie(c, fuentes_capas=()):
    c = {**CREDITOS_BASE, **(c or {})}; p = []
    if c["elaboracion"].strip(): p.append(c["elaboracion"].strip())
    if c["dem"].strip(): p.append("DTM: " + c["dem"].strip())
    if fuentes_capas: p.append("Capas: " + ", ".join(fuentes_capas))
    if c["render"].strip(): p.append("Render: " + c["render"].strip())
    if c["nota"].strip(): p.append(c["nota"].strip())
    return " · ".join(p)


# ------------------------------------------------------------------ principal
def preparar(zona="Pico Duarte", lat=None, lon=None, azimut=None, elevacion=None, distancia=None, focal=50.0, exageracion=1.3, paleta=PALETAS[0],
             ancho=1920, alto=1080, trabajo="trabajo_gouache", datos="datos_gouache", progreso=None, encuadre=-0.08, cobertura=True):
    P = progreso or (lambda f, t="": None); os.makedirs(trabajo, exist_ok=True); os.makedirs(datos, exist_ok=True)
    zz = ZONAS.get(zona, (lat, lon, True, 205, 34, 11.0, "República Dominicana"))
    la, lo = (lat, lon) if lat is not None and lon is not None else zz[:2]
    az = zz[3] if azimut is None else azimut; el = zz[4] if elevacion is None else elevacion; dist = zz[5] if distancia is None else distancia
    P(0.02, "GEM-15: buscando el punto objetivo…")
    if zz[2]: ox, oy, h0 = cumbre(lo, la, datos)
    else:
        ox, oy = a_utm(lo, la); h0 = float(leer_dem(ox - 60, oy - 60, ox + 60, oy + 60, 15.0, datos).mean())
    T = (0.0, 0.0, h0 * exageracion / 1000); C, M = camara(T, az, el, dist)
    mn, mx = huella(C, M, focal, ancho, alto, z_suelo=max(0.0, (h0 - 1800)) * exageracion / 1000, shift=encuadre)
    mn -= 1.5; mx += 1.5; lado = np.minimum(mx - mn, 60); mx = mn + lado
    cs = 15.0 if (mx - mn).max() <= 36 else 30.0
    x0, y0, x1, y1 = ox + mn[0] * 1000, oy + mn[1] * 1000, ox + mx[0] * 1000, oy + mx[1] * 1000
    x0, y0 = math.floor(x0 / cs) * cs, math.floor(y0 / cs) * cs; x1, y1 = math.ceil(x1 / cs) * cs, math.ceil(y1 / cs) * cs
    P(0.06, f"GEM-15: leyendo {(x1 - x0) / 1000:.0f}×{(y1 - y0) / 1000:.0f} km a {cs:.0f} m…")
    z = leer_dem(x0, y0, x1, y1, cs, datos)
    carp = os.path.abspath(os.path.join(trabajo, zona.replace(" ", "_").replace("(", "").replace(")", "") if zona in ZONAS else f"punto_{la:.4f}_{lo:.4f}"))
    os.makedirs(carp, exist_ok=True)
    P(0.15, "Sombreador base: color por altura y pendiente…")
    import cv2
    f = 2 if max(z.shape) * 2 <= 8192 else 1
    zt = cv2.resize(z, (z.shape[1] * f, z.shape[0] * f), interpolation=cv2.INTER_CUBIC) if f > 1 else z
    cl = clases_cobertura(x0, y1, zt.shape[1], zt.shape[0], cs / f, datos) if cobertura else None
    cv2.imwrite(os.path.join(carp, "textura.png"), cv2.cvtColor(textura(zt, cs / f, paleta, exageracion, cl), cv2.COLOR_RGB2BGR))
    np.save(os.path.join(carp, "dem.npy"), z)
    return dict(encuadre=encuadre, carpeta=carp, z=z, cs=cs, x0=x0, y0=y0, x1=x1, y1=y1, origen=(ox, oy), h0=h0, C=C, M=M, T=T, az=az, el=el, dist=dist,
                subtitulo=zz[6], zona=zona)


def _fstop(info, focal, ancho, alto, desenfoque, ex):
    """Apertura para que el borde más cercano o más lejano de la imagen quede desenfocado ~2,5 %·desenfoque del ancho (efecto maqueta)."""
    if not desenfoque: return None
    zkm = info["z"] * ex / 1000; x0k = (info["x0"] - info["origen"][0]) / 1000; y1k = (info["y1"] - info["origen"][1]) / 1000; csk = info["cs"] / 1000
    D = info["dist"]; f = focal / 1000; peor = 0.0
    for py in (alto * 0.02, alto * 0.98):
        t = distancia_terreno(info["C"], rayo(info["M"], focal, ancho, alto, ancho / 2, py, info["encuadre"]), zkm, x0k, y1k, csk) or D * 2.5
        peor = max(peor, abs(t - D) / (t * (D - f)))
    frac = 0.025 * desenfoque
    return round(float(np.clip(f * f * peor / (frac * 0.036), 0.02, 64)), 3)


def _params(info, etapa, salida, ancho, alto, muestras, malla, focal, exageracion, sol_az, sol_el, calidez, kuwahara, sombra_azul, desenfoque, bruma, gpu):
    sx = 1 - 0.42 * calidez
    return dict(dem=os.path.join(info["carpeta"], "dem.npy"), textura=os.path.join(info["carpeta"], "textura.png"), cs=info["cs"], exageracion=exageracion,
                x0_km=(info["x0"] - info["origen"][0]) / 1000, y1_km=(info["y1"] - info["origen"][1]) / 1000, malla=malla, malla_npz=os.path.join(info["carpeta"], "malla.npz"),
                paso=max(1, math.ceil(math.sqrt(info["z"].size / 4.5e6))), etapa=etapa,
                sol_energia=6.5 if etapa != "arcilla" else 3.5, sol_color=(1.0, 0.93 - 0.12 * calidez, sx), sol_azimut=sol_az, sol_elevacion=sol_el, sol_angulo=1.2,
                cielo_color=(0.38, 0.52, 0.76), cielo_energia=0.62, exposicion=0.25, bruma=bruma if etapa == "final" else 0.0,
                focal=focal, camara_matriz=info["M"].tolist(), foco_km=info["dist"], fstop=_fstop(info, focal, ancho, alto, desenfoque, exageracion), shift_y=info["encuadre"],
                ancho=ancho, alto=alto, muestras=muestras, gpu=gpu, kuwahara=kuwahara, sombra_azul=sombra_azul, salida=salida)


def render(par, carpeta, blender, nombre="params.json"):
    pj = os.path.join(carpeta, nombre); json.dump(par, open(pj, "w"))
    r = subprocess.run([_blender(blender), "-b", "--python", os.path.join(AQUI, "render_gouache.py"), "--", pj], capture_output=True, text=True)
    if r.returncode or not os.path.exists(par["salida"]): print(r.stdout[-2500:], r.stderr[-2500:]); raise SystemExit("falló el render de Blender")
    return next((l.split(":", 1)[1].strip() for l in r.stdout.splitlines() if l.startswith("DISPOSITIVO:")), "?")


def generar(zona="Pico Duarte", salida=None, lat=None, lon=None, calidad="borrador (1280×720, 16 muestras)", formato="16:9 (video)", azimut=None, elevacion=None,
            distancia=None, focal=50.0, exageracion=1.5, paleta=PALETAS[0], malla="fija", sol_azimut=None, sol_elevacion=18, calidez=0.75, kuwahara=8,
            sombra_azul=0.6, desenfoque=0.2, bruma=0.0, papel=0.35, nitidez=0.6, titulo=None, subtitulo=None, estilo_titulo="arriba a la izquierda", creditos=None,
            pueblos=0, picos=0, montanas=0, rios=False, tam_rotulos=None, gpu=False, blender=None, trabajo="trabajo_gouache",
            datos="datos_gouache", progreso=None, encuadre=-0.08, cobertura=True):
    """Genera la imagen (JPG) y devuelve su ruta.
    desenfoque 0–1 (0 = todo nítido, 1 = maqueta muy marcada); kuwahara 0–14 (tamaño de pincelada; 0 = sin gouache); sombra_azul 0–1; calidez 0–1."""
    P = progreso or (lambda f, t="": None); W0, H0, muestras = CALIDAD[calidad] if isinstance(calidad, str) else calidad
    rel = FORMATOS.get(formato, 16 / 9)
    ancho, alto = (W0, int(round(W0 / rel / 2)) * 2) if rel >= 1 else (int(round(H0 * rel / 2)) * 2, H0)
    info = preparar(zona, lat, lon, azimut, elevacion, distancia, focal, exageracion, paleta, ancho, alto, trabajo, datos, P, encuadre, cobertura)
    sol_az = sol_azimut if sol_azimut is not None else (info["az"] + 110) % 360        # luz rasante desde un lado de la vista
    s = max(1, ancho // 1920); kw = int(round(kuwahara * ancho / 1920))
    cap, fuentes_capas = reunir_capas(info["x0"], info["y0"], info["x1"], info["y1"], datos, pueblos, picos, montanas, rios, info["z"], info["cs"]) \
        if (pueblos or picos or montanas or rios) else ({}, [])
    zkm = info["z"] * exageracion / 1000
    dib = dict(C=info["C"], M=info["M"], zkm=zkm, x0k=(info["x0"] - info["origen"][0]) / 1000, y1k=(info["y1"] - info["origen"][1]) / 1000, csk=info["cs"] / 1000,
               origen=info["origen"], focal=focal, shift=info["encuadre"])
    nombre = (titulo or (info["zona"].split(" (")[0] if zona in ZONAS else "Cordillera Central")).upper()
    sub = subtitulo if subtitulo is not None else info["subtitulo"]; pie = armar_pie(creditos, (["ESA WorldCover"] if cobertura else []) + fuentes_capas)
    base = salida or os.path.join("salidas_gouache", f"gouache_{os.path.basename(info['carpeta'])}.jpg"); os.makedirs(os.path.dirname(os.path.abspath(base)), exist_ok=True)
    if malla == "adaptativa":
        P(0.2, "Resolución: malla adaptativa (más fina cerca de la cámara)…")
        nv, nf = malla_adaptativa(info, focal, ancho, alto, exageracion, n_col=int(np.clip(ancho * 0.9, 900, 3200)), archivo=os.path.join(info["carpeta"], "malla.npz"))
        print(f"  malla adaptativa: {nv:,} vértices, {nf:,} caras")
    P(0.3, f"Blender: render ({ancho}×{alto}, {muestras} muestras)…")
    o = os.path.join(info["carpeta"], "render_final.png")
    par = _params(info, "final", o, ancho, alto, muestras, malla, focal, exageracion, sol_az, sol_elevacion, calidez, kw, sombra_azul, desenfoque, bruma, gpu)
    print(f"  render con {render(par, info['carpeta'], blender)}"); hechas = {"final": o}
    P(0.92, "Rótulos, título y créditos…")
    fin = Image.open(hechas["final"]).convert("RGBA")
    if cap: fin = dibujar_capas(fin, cap, dib, tam_rotulos)
    tmp = os.path.join(info["carpeta"], "final_capas.png"); fin.save(tmp)
    componer(tmp, base, nombre, sub, pie, papel, estilo_titulo, sombra_azul, calidez, nitidez)
    print(f"{nombre}: cumbre/objetivo a {info['h0']:,.0f} m (GEM-15); área {(info['x1'] - info['x0']) / 1000:.0f}×{(info['y1'] - info['y0']) / 1000:.0f} km a {info['cs']:.0f} m; exageración ×{exageracion}")
    P(1.0, "Listo"); return base


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Relieve 3D estilo gouache (GEM-15 + Blender)")
    ap.add_argument("zona", nargs="?", default="Pico Duarte"); ap.add_argument("-o", "--salida"); ap.add_argument("--calidad", default="borrador")
    ap.add_argument("--azimut", type=float); ap.add_argument("--elevacion", type=float); ap.add_argument("--distancia", type=float); ap.add_argument("--focal", type=float, default=50)
    ap.add_argument("--exageracion", type=float, default=1.5); ap.add_argument("--paleta", default=PALETAS[0]); ap.add_argument("--malla", choices=["fija", "adaptativa"], default="fija")
    ap.add_argument("--sol-elevacion", type=float, default=18); ap.add_argument("--kuwahara", type=float, default=6); ap.add_argument("--desenfoque", type=float, default=0.6)
    ap.add_argument("--pueblos", type=int, default=0); ap.add_argument("--picos", type=int, default=0); ap.add_argument("--montanas", type=int, default=0); ap.add_argument("--rios", action="store_true")
    ap.add_argument("--gpu", action="store_true"); ap.add_argument("--blender"); a = ap.parse_args()
    cal = next((k for k in CALIDAD if k.startswith(a.calidad)), a.calidad); pal = next((k for k in PALETAS if k.startswith(a.paleta)), a.paleta)
    print(generar(a.zona, a.salida, calidad=cal, azimut=a.azimut, elevacion=a.elevacion, distancia=a.distancia, focal=a.focal, exageracion=a.exageracion, paleta=pal,
                  malla=a.malla, sol_elevacion=a.sol_elevacion, kuwahara=a.kuwahara, desenfoque=a.desenfoque, pueblos=a.pueblos, picos=a.picos, montanas=a.montanas,
                  rios=a.rios, gpu=a.gpu, blender=a.blender))
