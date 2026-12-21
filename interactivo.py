"""Versión interactiva (como zona3D): un HTML autónomo con el bloque 3D en estilo gouache que se gira con el ratón.

    import interactivo
    interactivo.generar_html("Pico Duarte", picos=6, pueblos=4)

Los efectos gouache se calculan en el navegador en tiempo real (three.js): pinceladas (filtro Kuwahara), desenfoque tipo maqueta según la
profundidad, sombras azul pizarra, luces ocre y grano de papel. El color base (altura y pendiente) es el mismo de la versión de Blender.
No necesita Blender ni GPU en Colab: el HTML pesa unos 10–20 MB y abre sin internet.
"""
import base64, io, json, math, os
import numpy as np
from PIL import Image
import gouache as gq

AQUI = os.path.dirname(os.path.abspath(__file__))


def _b64(b): return base64.b64encode(b).decode("ascii")


def hornear_ao(z, cs, exageracion, blender=None, gpu=False, carpeta="trabajo_gouache/horneado", lado_max=1400, muestras=32):
    """Oclusión ambiental (0 = cerrado, 1 = cielo libre) calculada por Cycles sobre el relieve; mismo tamaño que z."""
    import cv2, subprocess
    os.makedirs(carpeta, exist_ok=True); k = max(1.0, max(z.shape) / lado_max)
    zb = cv2.resize(z, (int(round(z.shape[1] / k)), int(round(z.shape[0] / k))), interpolation=cv2.INTER_AREA) if k > 1 else z
    np.save(os.path.join(carpeta, "dem.npy"), zb.astype(np.float32)); sal = os.path.join(carpeta, "ao.npy")
    par = dict(dem=os.path.join(carpeta, "dem.npy"), cs=cs * k, exageracion=exageracion, ancho=zb.shape[1], alto=zb.shape[0], muestras=muestras, gpu=gpu,
               distancia_km=0.8, salida=sal)
    pj = os.path.join(carpeta, "params.json"); json.dump(par, open(pj, "w"))
    if os.path.exists(sal): os.remove(sal)
    r = subprocess.run([gq._blender(blender), "-b", "--python", os.path.join(AQUI, "hornear_bl.py"), "--", pj], capture_output=True, text=True)
    if r.returncode or not os.path.exists(sal): print(r.stdout[-1500:], r.stderr[-1500:]); raise SystemExit("falló el horneado en Blender")
    ao = np.load(sal).astype(np.float32)
    return cv2.resize(ao, (z.shape[1], z.shape[0]), interpolation=cv2.INTER_CUBIC)


def _con_ao(tex, z, cs, ex, blender, gpu, carpeta, fuerza=0.6):
    """Pega la oclusión ambiental a la textura: oscurece valles y quebradas y los tiñe de azul pizarra (como la luz de cielo en el gouache)."""
    import cv2
    ao = hornear_ao(z, cs, ex, blender, gpu, carpeta)
    ao = cv2.resize(ao, (tex.shape[1], tex.shape[0]), interpolation=cv2.INTER_CUBIC)
    ao = np.clip(cv2.GaussianBlur(ao, (0, 0), 1.0), 0.35, 1.0)                         # sin manchas negras en gargantas cerradas
    m = 1 - fuerza * (1 - ao) ** 1.2; t = tex.astype(np.float32) / 255
    pizarra = np.array([0.36, 0.42, 0.56], np.float32)                                   # lo que no ve el cielo se enfría un poco
    t = t * m[..., None] * (1 - 0.15 * (1 - m[..., None])) + pizarra * 0.15 * (1 - m[..., None]) * m[..., None]
    return (np.clip(t, 0, 1) * 255).astype(np.uint8)


def generar_html(zona="Pico Duarte", salida=None, lat=None, lon=None, ancho_km=16.0, alto_km=12.0, detalle=1024, exageracion=1.5, paleta=gq.PALETAS[0],
                 azimut=None, elevacion=None, sol_azimut=None, sol_elevacion=18, calidez=0.75, pincelada=4, sombra_azul=0.6, desenfoque=0.2, papel=0.35, nitidez=0.6,
                 titulo=None, subtitulo=None, creditos=None, pueblos=0, picos=0, montanas=0, rios=False, datos="datos_gouache", progreso=None,
                 hornear=True, blender=None, gpu=False, trabajo="trabajo_gouache", ao_fuerza=0.7, cobertura=True, bruma=0.5):
    """Escribe el HTML interactivo y devuelve su ruta. ancho_km × alto_km: tamaño del bloque, centrado en la zona. detalle: puntos por lado de la malla.
    hornear=True: Blender (Cycles) calcula la oclusión ambiental del relieve y se pega a la textura (valles y quebradas en sombra suave azulada)."""
    import cv2
    P = progreso or (lambda f, t="": None); os.makedirs(datos, exist_ok=True)
    zz = gq.ZONAS.get(zona, (lat, lon, True, 200, 34, 10.0, "República Dominicana"))
    la, lo = (lat, lon) if lat is not None and lon is not None else zz[:2]
    P(0.05, "GEM-15: buscando el punto…")
    if zz[2]: ox, oy, h0 = gq.cumbre(lo, la, datos)
    else: ox, oy = gq.a_utm(lo, la)
    cs = 15.0
    x0 = math.floor((ox - ancho_km * 500) / cs) * cs; y1 = math.ceil((oy + alto_km * 500) / cs) * cs
    x1 = x0 + round(ancho_km * 1000 / cs) * cs; y0 = y1 - round(alto_km * 1000 / cs) * cs
    P(0.15, f"GEM-15: leyendo {ancho_km:g}×{alto_km:g} km…")
    z = gq.leer_dem(x0, y0, x1, y1, cs, datos)
    P(0.35, "Sombreador base (color por altura y pendiente)…")
    f = 2 if max(z.shape) * 2 <= 4096 else 1
    zt = cv2.resize(z, (z.shape[1] * f, z.shape[0] * f), interpolation=cv2.INTER_CUBIC) if f > 1 else z
    cl = gq.clases_cobertura(x0, y1, zt.shape[1], zt.shape[0], cs / f, datos) if cobertura else None
    tex = gq.textura(zt, cs / f, paleta, exageracion, cl)
    if hornear:
        P(0.4, "Blender: horneando la luz de cielo (oclusión ambiental)…")
        try: tex = _con_ao(tex, z, cs, exageracion, blender, gpu, os.path.join(trabajo, "horneado"), ao_fuerza)
        except SystemExit as e: print("  (sin horneado:", e, ")")
    b = io.BytesIO(); Image.fromarray(tex).save(b, "JPEG", quality=88); tex_b64 = _b64(b.getvalue())
    # malla: como mucho `detalle` puntos por lado
    k = max(1.0, max(z.shape) / detalle); wv, hv = int(round(z.shape[1] / k)), int(round(z.shape[0] / k))
    zm = cv2.resize(z, (wv, hv), interpolation=cv2.INTER_AREA) if k > 1 else z
    zmin, zmax = float(zm.min()), float(zm.max()); q = np.round((zm - zmin) / max(1.0, zmax - zmin) * 65535).astype("<u2")
    P(0.5, "Capas…")
    cap, fuentes = gq.reunir_capas(x0, y0, x1, y1, datos, pueblos, picos, montanas, rios, z, cs) if (pueblos or picos or montanas or rios) else ({}, [])
    km = lambda x, y: (round((x - x0) / 1000, 4), round((y1 - y) / 1000, 4))
    et = []
    for nom, alt, x, y in cap.get("picos", []): et.append(dict(c="pico", n=nom, z=round(alt), **dict(zip("xy", km(x, y)))))
    for nom, _, x, y in cap.get("pueblos", []): et.append(dict(c="pueblo", n=nom, **dict(zip("xy", km(x, y)))))
    for nom, x, y in cap.get("montanas", []): et.append(dict(c="montana", n=nom, **dict(zip("xy", km(x, y)))))
    rios_esc = []
    for ln in cap.get("rios", []):
        p = [km(x, y) for x, y in ln[::max(1, len(ln) // 400)]]
        if len(p) > 1: rios_esc.append(dict(p=p, m=0))
    c = {**gq.CREDITOS_BASE, **(creditos or {})}
    pie = " · ".join([s for s in ["DTM: " + c["dem"] if c["dem"].strip() else "", "Cobertura: ESA WorldCover 2021" if cobertura else "", ("Capas: " + ", ".join(fuentes) + " (alturas de los picos leídas del DTM)") if fuentes else "",
                                  c["nota"].strip()] if s])
    az = zz[3] if azimut is None else azimut
    esc = dict(ancho=wv, alto=hv, ancho_km=round((x1 - x0) / 1000, 4), alto_km=round((y1 - y0) / 1000, 4), zmin=zmin, zmax=zmax, alturas=_b64(q.tobytes()),
               textura=tex_b64, exageracion=float(exageracion), etiquetas=et, rios=rios_esc, objetivo=list(km(ox, oy)),
               cam_azimut=az, cam_elevacion=zz[4] if elevacion is None else elevacion, sol_azimut=(az + 110) % 360 if sol_azimut is None else sol_azimut,
               sol_elevacion=sol_elevacion, calidez=calidez, pincelada=pincelada, sombra_azul=sombra_azul, desenfoque=desenfoque, papel=papel, bruma=bruma, nitidez=nitidez,
               horneado=bool(hornear), titulo=(titulo or (zona.split(" (")[0] if zona in gq.ZONAS else "Cordillera Central")), subtitulo=subtitulo if subtitulo is not None else zz[6],
               pie=pie, autor=c["elaboracion"].strip())
    P(0.8, "Armando el HTML…")
    plantilla = open(os.path.join(AQUI, "visor_gouache.html"), encoding="utf-8").read()
    three = open(os.path.join(AQUI, "visor3d_three.js"), encoding="utf-8").read()
    fuentes_css = ""
    for peso, arch in ((300, "FiraSans-Light.ttf"), (400, "FiraSans-Regular.ttf"), (500, "FiraSans-Medium.ttf")):
        ruta = os.path.join(AQUI, "fuentes", arch)
        if os.path.exists(ruta): fuentes_css += f"@font-face{{font-family:'Fira Sans';font-weight:{peso};src:url(data:font/ttf;base64,{_b64(open(ruta, 'rb').read())}) format('truetype');}}\n"
    html = (plantilla.replace("/*__FUENTES__*/", fuentes_css).replace("/*__THREE__*/", three.replace("</script", "<\\/script"))
            .replace("/*__ESCENA__*/null", json.dumps(esc, ensure_ascii=False).replace("</", "<\\/")).replace("__TITULO__", esc["titulo"]))
    sal = salida or os.path.join("salidas_gouache", f"gouache3d_{esc['titulo'].replace(' ', '_')}.html")
    os.makedirs(os.path.dirname(os.path.abspath(sal)), exist_ok=True); open(sal, "w", encoding="utf-8").write(html)
    print(f"{esc['titulo']}: bloque {esc['ancho_km']:g}×{esc['alto_km']:g} km, malla {wv}×{hv}, {len(et)} rótulos; {os.path.getsize(sal) / 1e6:.1f} MB")
    P(1.0, "Listo"); return sal
