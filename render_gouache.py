"""Script de Blender (Cycles): relieve 3D estilo gouache. Se ejecuta así:
    blender -b --python render_gouache.py -- params.json

Lee del JSON: el DEM (npy, metros), la textura base (png), la cámara, el sol y los ajustes del efecto gouache.
Escena en kilómetros (1 unidad = 1 km): así el desenfoque de la cámara hace que la montaña parezca una maqueta.
Pasos (como en el desglose): malla -> resolución (fija o adaptativa) -> sombreador base -> sol -> gouache (Kuwahara + sombras azul pizarra) -> cámara.
"""
import json, math, sys
import bpy
import numpy as np
from mathutils import Matrix

P = json.load(open(sys.argv[sys.argv.index("--") + 1]))
esc = bpy.context.scene
for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)

# ------------------------------------------------------------------ 1-3) malla
z = np.load(P["dem"]).astype(np.float32)                      # metros, fila 0 = norte
H, W = z.shape; cs = P["cs"] / 1000.0; ex = P["exageracion"]
x0, y1 = P["x0_km"], P["y1_km"]                               # esquina NO de la rejilla, en km relativos al objetivo
etapa = P.get("etapa", "final")                                # final | arcilla | malla | base | sol

if P["malla"] == "adaptativa":
    # malla en abanico hecha en Python (gouache.malla_adaptativa): celdas finas cerca de la cámara, gruesas lejos
    dm = np.load(P["malla_npz"]); vs, uvv, caras = dm["vert"], dm["uv"], dm["caras"]
    me = bpy.data.meshes.new("t"); me.vertices.add(len(vs)); me.vertices.foreach_set("co", vs.ravel())
    me.loops.add(caras.size); me.loops.foreach_set("vertex_index", caras.ravel())
    me.polygons.add(len(caras)); me.polygons.foreach_set("loop_start", np.arange(0, caras.size, 4, dtype=np.int32)); me.polygons.foreach_set("loop_total", np.full(len(caras), 4, np.int32))
    me.update(); uv = me.uv_layers.new(name="UV"); uv.data.foreach_set("uv", uvv[caras.ravel()].ravel())
    me.polygons.foreach_set("use_smooth", np.ones(len(caras), bool))
    ob = bpy.data.objects.new("terreno", me); esc.collection.objects.link(ob)
else:
    paso = P.get("paso", 1); zs = z[::paso, ::paso]; h, w = zs.shape; c2 = cs * paso
    X, Y = np.meshgrid(x0 + np.arange(w) * c2, y1 - np.arange(h) * c2)
    vs = np.column_stack([X.ravel(), Y.ravel(), zs.ravel() * ex / 1000.0]).astype(np.float32)
    idx = np.arange(h * w).reshape(h, w)
    caras = np.column_stack([idx[:-1, :-1].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel(), idx[:-1, 1:].ravel()]).astype(np.int32)
    me = bpy.data.meshes.new("t"); me.vertices.add(len(vs)); me.vertices.foreach_set("co", vs.ravel())
    me.loops.add(caras.size); me.loops.foreach_set("vertex_index", caras.ravel())
    me.polygons.add(len(caras)); me.polygons.foreach_set("loop_start", np.arange(0, caras.size, 4, dtype=np.int32)); me.polygons.foreach_set("loop_total", np.full(len(caras), 4, np.int32))
    me.update(); uv = me.uv_layers.new(name="UV")
    u = (X.ravel() - x0) / ((W - 1) * cs); v = 1 - (y1 - Y.ravel()) / ((H - 1) * cs)
    uv.data.foreach_set("uv", np.column_stack([u, v])[caras.ravel()].astype(np.float32).ravel())
    me.polygons.foreach_set("use_smooth", np.ones(len(caras), bool))
    ob = bpy.data.objects.new("terreno", me); esc.collection.objects.link(ob)

# ------------------------------------------------------------------ 4) sombreador base (textura de altura y pendiente hecha en Python)
mat = bpy.data.materials.new("base"); mat.use_nodes = True; nt = mat.node_tree; N = nt.nodes; L = nt.links
bsdf = N["Principled BSDF"]; bsdf.inputs["Roughness"].default_value = 0.92
for k in ("Specular IOR Level", "Specular"):
    if k in bsdf.inputs: bsdf.inputs[k].default_value = 0.15
tex = N.new("ShaderNodeTexImage"); tex.image = bpy.data.images.load(P["textura"]); tex.interpolation = "Cubic"; tex.extension = "EXTEND"
if etapa in ("arcilla", "malla"):
    bsdf.inputs["Base Color"].default_value = (0.78, 0.78, 0.76, 1)
else:
    L.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
ob.data.materials.append(mat)

# ------------------------------------------------------------------ 5) luz: sol bajo y cálido + cielo azul pizarra (rellena las sombras de azul)
sol = bpy.data.lights.new("sol", "SUN"); sol.energy = P["sol_energia"]; sol.angle = math.radians(P.get("sol_angulo", 1.5)); sol.color = P["sol_color"]
so = bpy.data.objects.new("sol", sol); esc.collection.objects.link(so)
az, el = math.radians(P["sol_azimut"]), math.radians(P["sol_elevacion"])
d = (math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el))      # hacia el sol (az desde el norte, horario)
so.rotation_euler = (0, 0, 0); so.matrix_world = Matrix.Identity(4)
import mathutils
so.rotation_euler = mathutils.Vector(d).to_track_quat("Z", "Y").to_euler()
mundo = bpy.data.worlds.new("w"); esc.world = mundo; mundo.use_nodes = True
bg = mundo.node_tree.nodes["Background"]; bg.inputs["Color"].default_value = (*P["cielo_color"], 1); bg.inputs["Strength"].default_value = P["cielo_energia"]
if P.get("bruma", 0) > 0:                                        # perspectiva aérea: lo lejano se aclara hacia el azul
    vol = mundo.node_tree.nodes.new("ShaderNodeVolumeScatter"); vol.inputs["Density"].default_value = P["bruma"]; vol.inputs["Color"].default_value = (*P["cielo_color"], 1)
    mundo.node_tree.links.new(vol.outputs["Volume"], mundo.node_tree.nodes["World Output"].inputs["Volume"])

# ------------------------------------------------------------------ 7) cámara (perspectiva, poca profundidad de campo)
cam = bpy.data.cameras.new("cam"); cam.lens = P["focal"]; cam.sensor_fit = "HORIZONTAL"; cam.sensor_width = 36.0; cam.clip_start = 0.01; cam.clip_end = 500
co = bpy.data.objects.new("cam", cam); esc.collection.objects.link(co); esc.camera = co
co.matrix_world = Matrix(P["camara_matriz"]); cam.shift_y = P.get("shift_y", 0.0)
if P.get("fstop") and etapa == "final":
    cam.dof.use_dof = True; cam.dof.focus_distance = P["foco_km"]; cam.dof.aperture_fstop = P["fstop"]

# ------------------------------------------------------------------ render
R = esc.render; R.engine = "CYCLES"; R.resolution_x, R.resolution_y = P["ancho"], P["alto"]; R.resolution_percentage = 100
R.image_settings.file_format = "PNG"; R.image_settings.color_mode = "RGB"; R.filepath = P["salida"]
esc.cycles.samples = P["muestras"]; esc.cycles.use_denoising = True; esc.cycles.max_bounces = 4
esc.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in esc.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
esc.view_settings.exposure = P.get("exposicion", 0.0)
for lk in (P.get("look", "AgX - Medium High Contrast"), "Medium High Contrast", "None"):
    try: esc.view_settings.look = lk; break
    except Exception: pass
disp = "CPU"
if P.get("gpu"):
    try:
        pr = bpy.context.preferences.addons["cycles"].preferences
        for t in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
            try:
                pr.compute_device_type = t; pr.get_devices()
                if any(dv.type == t for dv in pr.devices):
                    for dv in pr.devices: dv.use = dv.type == t
                    esc.cycles.device = "GPU"; disp = f"GPU ({t})"; break
            except Exception: pass
    except Exception: pass
print("DISPOSITIVO:", disp)

# ------------------------------------------------------------------ 6) gouache en el compositor: Kuwahara anisotrópico (pinceladas que siguen las formas) + sombras azul pizarra
if etapa == "final" and P.get("kuwahara", 0) > 0:
    esc.use_nodes = True; ct = esc.node_tree; ct.nodes.clear()
    rl = ct.nodes.new("CompositorNodeRLayers"); comp = ct.nodes.new("CompositorNodeComposite")
    kw = ct.nodes.new("CompositorNodeKuwahara")
    try: kw.variation = "ANISOTROPIC"
    except Exception: pass
    for k, v in (("uniformity", 4), ("sharpness", 0.5), ("eccentricity", 1.0), ("use_high_precision", True)):
        try: setattr(kw, k, v)
        except Exception: pass
    if "Size" in kw.inputs: kw.inputs["Size"].default_value = P["kuwahara"]
    else:
        try: kw.size = int(P["kuwahara"])
        except Exception: pass
    cb = ct.nodes.new("CompositorNodeColorBalance"); cb.correction_method = "LIFT_GAMMA_GAIN"
    a = P.get("sombra_azul", 0.5)
    cb.lift = (1 - 0.06 * a, 1 - 0.02 * a, 1 + 0.07 * a); cb.gain = (1 + 0.04 * a, 1 + 0.01 * a, 1 - 0.04 * a)
    ct.links.new(rl.outputs["Image"], kw.inputs["Image"]); ct.links.new(kw.outputs["Image"], cb.inputs["Image"]); ct.links.new(cb.outputs["Image"], comp.inputs["Image"])

bpy.ops.render.render(write_still=True)
print("LISTO", P["salida"])
