"""ESA WorldCover 2021 (10 m, CC BY 4.0): cobertura real del suelo para el color base.
Clases: 10 árboles · 20 arbustos · 30 pastizal · 40 cultivos · 50 urbano · 60 suelo desnudo · 70 nieve · 80 agua · 90 humedal · 95 manglar · 100 musgo.
"""
import math, os
import numpy as np

BASE = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
CREDITO = "ESA WorldCover 2021 (CC BY 4.0)"


def _tesela(lat, lon):
    la, lo = int(math.floor(lat / 3) * 3), int(math.floor(lon / 3) * 3)
    return f"ESA_WorldCover_10m_2021_v200_{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}_Map.tif"


def _bajar(nombre, carpeta):
    import httpx
    dest = os.path.join(carpeta, nombre)
    if os.path.exists(dest) and os.path.getsize(dest) > 1000: return dest
    os.makedirs(carpeta, exist_ok=True)
    with httpx.stream("GET", BASE + nombre, timeout=300, follow_redirects=True) as r:
        r.raise_for_status()
        with open(dest + ".part", "wb") as f:
            for b in r.iter_bytes(1 << 20): f.write(b)
    os.replace(dest + ".part", dest); return dest


def clases(x0, y1, ancho, alto, cs, carpeta, utm=32619):
    """Clase de WorldCover en una rejilla UTM (x0, y1 = esquina NO; ancho×alto celdas de cs m). Lee por /vsicurl (Colab) o baja la tesela (~50 MB)."""
    import rasterio
    from rasterio.transform import from_origin
    from rasterio.warp import reproject, Resampling, transform_bounds
    out = np.zeros((alto, ancho), np.uint8); tr = from_origin(x0, y1, cs, cs)
    lo0, la0, lo1, la1 = transform_bounds(f"EPSG:{utm}", "EPSG:4326", x0, y1 - alto * cs, x0 + ancho * cs, y1)
    nombres = sorted({_tesela(la, lo) for la in (la0, la1) for lo in (lo0, lo1)})
    for n in nombres:
        tmp = np.zeros_like(out)
        def pegar(s): reproject(rasterio.band(s, 1), tmp, dst_transform=tr, dst_crs=f"EPSG:{utm}", resampling=Resampling.nearest, src_nodata=0, dst_nodata=0)
        try:
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"), rasterio.open("/vsicurl/" + BASE + n) as s: pegar(s)
        except Exception:
            with rasterio.open(_bajar(n, os.path.join(carpeta, "worldcover"))) as s: pegar(s)
        m = (out == 0) & (tmp > 0); out[m] = tmp[m]
    return out
