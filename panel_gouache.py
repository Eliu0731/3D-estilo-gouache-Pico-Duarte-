"""Panel interactivo (ipywidgets) para Colab: relieve 3D estilo gouache con GEM-15.

    import panel_gouache as pg
    pg.mostrar()
"""
import os, threading, time, traceback
import gouache as gq
import interactivo

CAMPOS = [("elaboracion", "Elaboración", "Quién hizo el mapa"), ("dem", "Datos de relieve", "Fuente del DTM"),
          ("render", "Render", "Vacío = se omite"), ("nota", "Nota", "Texto final del pie; vacío = sin nota")]


PUERTO = 8765


def _servir(carpeta):
    """Sirve la carpeta de salidas por HTTP dentro de Colab para ver el visor en un marco o en otra pestaña.
    El servidor se guarda en `sys` para que sobreviva a importlib.reload y a volver a correr la celda; si el puerto
    está ocupado (p. ej. por un servidor de una versión anterior), usa el siguiente libre."""
    import functools, http.server, socketserver, sys
    carpeta = os.path.abspath(carpeta)
    reg = getattr(sys, "_gouache_servidor", None)
    if reg and reg.get("carpeta") == carpeta: return reg["puerto"]
    if reg:
        try: reg["srv"].shutdown(); reg["srv"].server_close()
        except Exception: pass

    class Manejador(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a, **k): pass

    class Servidor(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    h = functools.partial(Manejador, directory=carpeta)
    srv = None
    for p in [PUERTO] + list(range(PUERTO + 1, PUERTO + 30)) + [0]:
        try: srv = Servidor(("", p), h); break
        except OSError: continue
    if srv is None: raise OSError("No encontré un puerto libre para el visor")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    sys._gouache_servidor = dict(srv=srv, carpeta=carpeta, puerto=srv.server_address[1])
    return srv.server_address[1]


def _en_colab():
    try:
        import google.colab  # noqa: F401
        return True
    except ImportError:
        return False



def _ver(ruta, carpeta, alto=720):
    """Muestra el visor en un marco (Colab) y da un enlace para abrirlo en otra pestaña."""
    import html
    from IPython.display import display, HTML, IFrame
    n = os.path.basename(ruta)
    if _en_colab():
        from google.colab import output
        pu = _servir(carpeta)
        try:
            url = output.eval_js(f"google.colab.kernel.proxyPort({pu})")
            display(HTML(f"<a href='{html.escape(url + n)}' target='_blank' style='font-size:15px'>↗ Abrir el 3D en una pestaña nueva</a>"
                         " <small>(pantalla completa; ahí funciona siempre «Guardar JPG»)</small>"))
        except Exception: pass
        output.serve_kernel_port_as_iframe(pu, path=f"/{n}", height=alto, width="100%")
    else:
        display(IFrame(os.path.relpath(ruta), width="100%", height=alto))


def _gpu():
    import subprocess
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=20)
        return (r.stdout.strip().splitlines() or [None])[0] if r.returncode == 0 else None
    except Exception: return None


def mostrar(carpeta="salidas_gouache"):
    import ipywidgets as W
    from IPython.display import display, Image as IPImage, clear_output
    gpu = _gpu(); estado = {"blender": None}
    e2 = {"description_width": "150px"}; L = lambda w=460: W.Layout(width=f"{w}px")
    nota = lambda t: W.HTML(f"<span style='font:12px sans-serif;color:#555'>{t}</span>")
    sl = lambda d, v, a, b, p, fmt=None: (W.FloatSlider if isinstance(p, float) else W.IntSlider)(value=v, min=a, max=b, step=p, description=d, layout=L(), style=e2,
                                                                                               **({"readout_format": fmt} if fmt else {}))

    # ---- zona
    dd_zona = W.Dropdown(options=list(gq.ZONAS) + ["Personalizada (lat/lon)"], value="Pico Duarte", description="Zona", layout=L(), style=e2)
    t_lat = W.FloatText(value=19.0231, description="Latitud", layout=L(300), style=e2); t_lon = W.FloatText(value=-70.9984, description="Longitud", layout=L(300), style=e2)
    cb_cumbre = W.Checkbox(value=True, description="Ajustar a la cumbre más alta cercana (DEM)", indent=False)
    caja_pers = W.VBox([W.HBox([t_lat, t_lon]), cb_cumbre])
    # ---- cámara
    sl_az = sl("Cámara: azimut °", 200, 0, 359, 5); sl_el = sl("Cámara: inclinación °", 30, 12, 70, 1); sl_di = sl("Distancia (km)", 8.0, 3.0, 25.0, 0.5, ".1f")
    sl_fo = sl("Lente (mm)", 50, 24, 135, 1); sl_en = sl("Encuadre vertical", -0.08, -0.3, 0.3, 0.01, ".2f")
    html_cam = nota("Azimut: desde dónde mira la cámara (0 = desde el norte, 180 = desde el sur). Encuadre negativo sube la cumbre en la imagen.")
    def zona_cambia(_=None):
        z = gq.ZONAS.get(dd_zona.value); caja_pers.layout.display = "none" if z else ""
        if z: sl_az.value, sl_el.value, sl_di.value = z[3], z[4], z[5]
    dd_zona.observe(zona_cambia, names="value"); zona_cambia()
    # ---- relieve y estilo
    sl_ex = sl("Exageración vertical", 1.5, 1.0, 3.0, 0.1, ".1f")
    dd_pal = W.Dropdown(options=gq.PALETAS, value=gq.PALETAS[0], description="Paleta", layout=L(), style=e2)
    cb_cob = W.Checkbox(value=True, description="Colores de la cobertura real (ESA WorldCover 10 m)", indent=False)
    dd_malla = W.Dropdown(options=[("Fija (rápida, estable)", "fija"), ("Adaptativa (más fina cerca de la cámara)", "adaptativa")], value="fija",
                          description="Resolución de malla", layout=L(), style=e2)
    sl_sel = sl("Sol: altura °", 18, 5, 60, 1); sl_saz = sl("Sol: azimut °", -1, -1, 359, 5); sl_cal = sl("Calidez de la luz", 0.75, 0.0, 1.0, 0.05, ".2f")
    html_sol = nota("Sol: azimut −1 = automático (luz rasante de lado). Más bajo = sombras más largas.")
    sl_kw = sl("Pincelada (Kuwahara)", 8, 0, 16, 1); sl_az2 = sl("Sombras azul pizarra", 0.6, 0.0, 1.0, 0.05, ".2f")
    sl_dof = sl("Desenfoque (maqueta)", 0.2, 0.0, 1.0, 0.05, ".2f"); sl_nit = sl("Nitidez", 0.6, 0.0, 1.0, 0.05, ".2f"); sl_pap = sl("Grano de papel", 0.35, 0.0, 1.0, 0.05, ".2f")
    sl_bru = sl("Bruma lejana", 0.0, 0.0, 0.05, 0.005, ".3f")
    html_gou = nota("Pincelada 0 = sin efecto gouache. Desenfoque 0 = todo nítido; 1 = efecto maqueta fuerte.")
    # ---- salida
    dd_cal = W.Dropdown(options=list(gq.CALIDAD), value=list(gq.CALIDAD)[0], description="Calidad", layout=L(), style=e2)
    dd_fmt = W.Dropdown(options=list(gq.FORMATOS), value="16:9 (video)", description="Formato", layout=L(), style=e2)
    t_tit = W.Text(value="", placeholder="vacío = nombre de la zona", description="Título", layout=L(), style=e2)
    t_sub = W.Text(value="", placeholder="vacío = automático", description="Subtítulo", layout=L(), style=e2)
    dd_tit = W.Dropdown(options=["arriba a la izquierda", "abajo a la izquierda", "sin título"], value="arriba a la izquierda", description="Título", layout=L(), style=e2)
    # ---- capas (pueblos, picos, montañas, ríos)
    cb_pu = W.Checkbox(value=False, description="Pueblos", indent=False); cb_pi = W.Checkbox(value=True, description="Picos", indent=False)
    cb_mo = W.Checkbox(value=False, description="Montañas", indent=False); cb_ri = W.Checkbox(value=False, description="Ríos", indent=False)
    n_pu = W.IntSlider(value=4, min=1, max=12, description="n.º pueblos", layout=L(300)); n_pi = W.IntSlider(value=10, min=1, max=25, description="n.º picos", layout=L(300))
    t_pu = W.IntSlider(value=100, min=50, max=250, step=10, description="tam. %", layout=L(300)); t_pi = W.IntSlider(value=100, min=50, max=250, step=10, description="tam. %", layout=L(300))
    t_mo = W.IntSlider(value=100, min=50, max=250, step=10, description="tam. montañas %", layout=L(300), style={"description_width": "110px"})
    html_cap = nota("Las alturas de los picos se leen del DTM GEM-15 (no de GeoNames). Los rótulos detrás de una montaña se ocultan.")
    cb_gpu = W.Checkbox(value=True, description="Usar GPU si hay", indent=False); cb_desc = W.Checkbox(value=True, description="Descargar al terminar", indent=False)
    html_gpu = W.HTML(f"<span style='font:12px sans-serif;color:{'#2a7' if gpu else '#a60'}'>" + (f"GPU detectada: {gpu}" if gpu else
                      "Sin GPU (Entorno de ejecución → Cambiar tipo de entorno → GPU T4): el render irá por CPU, más lento.") + "</span>")
    # ---- créditos
    cw = {k: W.Text(value=gq.CREDITOS_BASE[k], description=lab, placeholder=ay, layout=L(560), style=e2) for k, lab, ay in CAMPOS}
    vista = W.HTML()
    def act(_=None): vista.value = f"<div style='font:12px sans-serif;border:1px solid #ccc;padding:6px;max-width:560px'><b>Pie:</b> {gq.armar_pie({k: w.value for k, w in cw.items()})}</div>"
    for w in cw.values(): w.observe(act, names="value")
    act()

    b = W.Button(description="Generar", button_style="primary", icon="paint-brush", layout=W.Layout(width="200px"))
    barra = W.FloatProgress(value=0, min=0, max=1, description="Progreso", layout=L(520), style=e2); etq = nota("En espera"); out = W.Output()
    def prog(f, t=""): barra.value = max(0, min(1, f)); etq.value = f"<span style='font:12px sans-serif'><b>{int(barra.value * 100)} %</b> · {t}</span>"

    def generar(_):
        b.disabled = True; barra.bar_style = "info"; prog(0, "Preparando…")
        with out:
            clear_output(wait=True)
            try:
                t0 = time.time()
                if estado["blender"] is None and not os.environ.get("BLENDER") and not gq.shutil.which("blender"):
                    prog(0.01, "Instalando Blender (solo la primera vez)…"); estado["blender"] = gq.instalar_blender()
                pers = dd_zona.value not in gq.ZONAS
                zona = dd_zona.value if not pers else "Personalizada"
                if pers:  # zona personalizada: se registra al vuelo con la vista elegida
                    gq.ZONAS["Personalizada"] = (t_lat.value, t_lon.value, cb_cumbre.value, sl_az.value, sl_el.value, sl_di.value, "República Dominicana")
                tam = {"pueblos": t_pu.value / 100, "picos": t_pi.value / 100, "montanas": t_mo.value / 100}
                sal = os.path.join(carpeta, f"gouache_{zona.split(' (')[0].replace(' ', '_')}.jpg")
                r = gq.generar(zona, sal, calidad=dd_cal.value, formato=dd_fmt.value, azimut=sl_az.value, elevacion=sl_el.value, distancia=sl_di.value,
                               focal=sl_fo.value, exageracion=sl_ex.value, paleta=dd_pal.value, malla=dd_malla.value,
                               sol_azimut=None if sl_saz.value < 0 else sl_saz.value, sol_elevacion=sl_sel.value, calidez=sl_cal.value, kuwahara=sl_kw.value,
                               sombra_azul=sl_az2.value, desenfoque=sl_dof.value, bruma=sl_bru.value, papel=sl_pap.value, titulo=t_tit.value or None,
                               subtitulo=t_sub.value or None, estilo_titulo=dd_tit.value, creditos={k: w.value for k, w in cw.items()},
                               pueblos=n_pu.value if cb_pu.value else 0, picos=n_pi.value if cb_pi.value else 0, montanas=3 if cb_mo.value else 0,
                               rios=cb_ri.value, tam_rotulos=tam, gpu=cb_gpu.value and bool(gpu), blender=estado["blender"],
                               progreso=prog, encuadre=sl_en.value, cobertura=cb_cob.value, nitidez=sl_nit.value)
                rutas = r if isinstance(r, list) else [r]
                barra.bar_style = "success"; prog(1, f"Listo en {time.time() - t0:.0f} s")
                display(IPImage(filename=rutas[0], width=960))
                if cb_desc.value:
                    try:
                        from google.colab import files
                        for x in rutas: files.download(x)
                    except ImportError: print("Archivos en", os.path.abspath(carpeta))
            except SystemExit as e: barra.bar_style = "danger"; print(e)
            except Exception: barra.bar_style = "danger"; traceback.print_exc()
            finally: b.disabled = False
    b.on_click(generar)

    t1 = W.VBox([dd_zona, caja_pers, W.HTML("<b>Cámara</b>"), sl_az, sl_el, sl_di, sl_fo, sl_en, html_cam, W.HTML("<b>Salida</b>"), dd_cal, dd_fmt,
                 W.HBox([cb_gpu, cb_desc]), html_gpu, b, barra, etq, out])
    t2 = W.VBox([W.HTML("<b>Relieve</b>"), sl_ex, dd_pal, cb_cob, nota("Bosque, pinar, pastizales de altura, cultivos y suelo desnudo donde de verdad están; sin la casilla, el color sale solo de la altura y la pendiente."), dd_malla, W.HTML("<b>Sol</b>"), sl_sel, sl_saz, sl_cal, html_sol,
                 W.HTML("<b>Gouache y cámara</b>"), sl_kw, sl_az2, sl_nit, sl_dof, sl_pap, sl_bru, html_gou])
    t3 = W.VBox([html_cap, W.HBox([cb_pu, n_pu, t_pu]), W.HBox([cb_pi, n_pi, t_pi]), W.HBox([cb_mo, t_mo]), cb_ri])
    t4 = W.VBox([dd_tit, t_tit, t_sub, *[cw[k] for k, _, _ in CAMPOS], vista])
    # ---- 3D interactivo (HTML que se gira con el ratón, como zona3D): usa la zona, el estilo, las capas y los créditos de las otras pestañas
    sl_aw = sl("Ancho del bloque (km)", 16.0, 4.0, 40.0, 1.0, ".0f"); sl_ah = sl("Alto del bloque (km)", 12.0, 4.0, 40.0, 1.0, ".0f")
    dd_det = W.Dropdown(options=[("640 (ligero)", 640), ("1024 (normal)", 1024), ("1600 (detalle)", 1600)], value=1024, description="Detalle 3D", layout=L(), style=e2)
    sl_bru3 = sl("Bruma y cielo (3D)", 0.5, 0.0, 1.0, 0.05, ".2f")
    cb_horno = W.Checkbox(value=True, description="Luz horneada con Blender (oclusión ambiental, +1 min)", indent=False)
    b3 = W.Button(description="Generar 3D interactivo", button_style="primary", icon="cube", layout=W.Layout(width="240px"))
    barra3 = W.FloatProgress(value=0, min=0, max=1, description="Progreso", layout=L(520), style=e2); etq3 = nota("En espera"); out3 = W.Output()
    def prog3(f, t=""): barra3.value = max(0, min(1, f)); etq3.value = f"<span style='font:12px sans-serif'><b>{int(barra3.value * 100)} %</b> · {t}</span>"
    def generar3(_):
        b3.disabled = True; barra3.bar_style = "info"
        with out3:
            clear_output(wait=True)
            try:
                if cb_horno.value and estado["blender"] is None and not os.environ.get("BLENDER") and not gq.shutil.which("blender"):
                    prog3(0.01, "Instalando Blender (solo la primera vez)…"); estado["blender"] = gq.instalar_blender()
                pers = dd_zona.value not in gq.ZONAS; zona = dd_zona.value if not pers else "Personalizada"
                if pers: gq.ZONAS["Personalizada"] = (t_lat.value, t_lon.value, cb_cumbre.value, sl_az.value, sl_el.value, sl_di.value, "República Dominicana")
                sal = os.path.join(carpeta, f"gouache3d_{zona.split(' (')[0].replace(' ', '_')}.html")
                r = interactivo.generar_html(zona, sal, ancho_km=sl_aw.value, alto_km=sl_ah.value, detalle=dd_det.value, exageracion=sl_ex.value, paleta=dd_pal.value,
                                             azimut=sl_az.value, elevacion=sl_el.value, sol_azimut=None if sl_saz.value < 0 else sl_saz.value, sol_elevacion=sl_sel.value,
                                             calidez=sl_cal.value, pincelada=min(8, round(sl_kw.value / 2)), sombra_azul=sl_az2.value, desenfoque=sl_dof.value,
                                             papel=sl_pap.value, titulo=t_tit.value or None, subtitulo=t_sub.value or None, creditos={k: w.value for k, w in cw.items()},
                                             pueblos=n_pu.value if cb_pu.value else 0, picos=n_pi.value if cb_pi.value else 0, montanas=3 if cb_mo.value else 0,
                                             rios=cb_ri.value, progreso=prog3, hornear=cb_horno.value, blender=estado["blender"],
                                             gpu=cb_gpu.value and bool(gpu), cobertura=cb_cob.value, bruma=sl_bru3.value, nitidez=sl_nit.value)
                barra3.bar_style = "success"; _ver(r, carpeta)
                b_dl = W.Button(description="Descargar el visor (HTML)", icon="download", layout=W.Layout(width="260px"))
                def bajar(_):
                    try:
                        from google.colab import files; files.download(r)
                    except ImportError: print("Archivo en", os.path.abspath(r))
                b_dl.on_click(bajar); display(b_dl, nota("El archivo abre en cualquier navegador, sin internet. Gíralo con el ratón y pulsa «Guardar JPG de esta vista»."))
            except SystemExit as e: barra3.bar_style = "danger"; print(e)
            except Exception: barra3.bar_style = "danger"; traceback.print_exc()
            finally: b3.disabled = False
    b3.on_click(generar3)
    t5 = W.VBox([nota("Bloque 3D que se gira con el ratón, con los efectos gouache en tiempo real (pinceladas, desenfoque tipo maqueta, sombras azul pizarra). "
                      "Usa la zona de «Imagen (Blender)» y los ajustes de «Estilo», «Capas» y «Título y créditos». Con la luz horneada, Blender calcula una vez la luz de cielo "
                      "(valles y quebradas en sombra suave) y el visor la lleva pegada a la textura; el giro sigue siendo fluido."),
                 sl_aw, sl_ah, dd_det, sl_bru3, cb_horno, b3, barra3, etq3, out3])
    tab = W.Tab(children=[t1, t5, t2, t3, t4])
    for i, n in enumerate(["Imagen (Blender)", "3D interactivo", "Estilo", "Capas", "Título y créditos"]): tab.set_title(i, n)
    display(tab); return tab
