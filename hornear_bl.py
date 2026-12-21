"""Script de Blender: hornea (bake) la oclusión ambiental del relieve en una imagen, para el 3D interactivo.
    blender -b --python hornear_bl.py -- params.json

Cycles calcula una sola vez cuánta luz de cielo llega a cada punto (valles y quebradas más oscuros, crestas más claras);
el visor la lleva pegada a la textura, así se ve «renderizado» sin perder velocidad al girar.
"""
import json, sys
import bpy
import numpy as np

P = json.load(open(sys.argv[sys.argv.index("--") + 1]))
esc = bpy.context.scene
for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)

z = np.load(P["dem"]).astype(np.float32); H, W = z.shape; cs = P["cs"] / 1000.0; ex = P["exageracion"]
X, Y = np.meshgrid(np.arange(W) * cs, -np.arange(H) * cs)
vs = np.column_stack([X.ravel(), Y.ravel(), (z.ravel() - z.min()) * ex / 1000.0]).astype(np.float32)
idx = np.arange(H * W).reshape(H, W)
caras = np.column_stack([idx[:-1, :-1].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel(), idx[:-1, 1:].ravel()]).astype(np.int32)
me = bpy.data.meshes.new("t"); me.vertices.add(len(vs)); me.vertices.foreach_set("co", vs.ravel())
me.loops.add(caras.size); me.loops.foreach_set("vertex_index", caras.ravel())
me.polygons.add(len(caras)); me.polygons.foreach_set("loop_start", np.arange(0, caras.size, 4, dtype=np.int32)); me.polygons.foreach_set("loop_total", np.full(len(caras), 4, np.int32))
me.update(); uv = me.uv_layers.new(name="UV")
u = (np.arange(W) + 0.5) / W; v = 1 - (np.arange(H) + 0.5) / H; U, V = np.meshgrid(u, v)
uv.data.foreach_set("uv", np.column_stack([U.ravel(), V.ravel()])[caras.ravel()].astype(np.float32).ravel())
me.polygons.foreach_set("use_smooth", np.ones(len(caras), bool))
ob = bpy.data.objects.new("terreno", me); esc.collection.objects.link(ob)

img = bpy.data.images.new("ao", P["ancho"], P["alto"], alpha=False, float_buffer=True); img.colorspace_settings.name = "Non-Color"
mat = bpy.data.materials.new("m"); mat.use_nodes = True; nodo = mat.node_tree.nodes.new("ShaderNodeTexImage"); nodo.image = img
mat.node_tree.nodes.active = nodo; ob.data.materials.append(mat)

mundo = bpy.data.worlds.new("w"); esc.world = mundo; mundo.light_settings.distance = P.get("distancia_km", 0.8)
esc.render.engine = "CYCLES"; esc.cycles.samples = P.get("muestras", 32); esc.cycles.bake_type = "AO"
if P.get("gpu"):
    try:
        pr = bpy.context.preferences.addons["cycles"].preferences
        for t in ("OPTIX", "CUDA", "HIP"):
            try:
                pr.compute_device_type = t; pr.get_devices()
                if any(d.type == t for d in pr.devices):
                    for d in pr.devices: d.use = d.type == t
                    esc.cycles.device = "GPU"; print("DISPOSITIVO: GPU", t); break
            except Exception: pass
    except Exception: pass
bpy.context.view_layer.objects.active = ob; ob.select_set(True)
bpy.ops.object.bake(type="AO", margin=4)
a = np.array(img.pixels[:], np.float32).reshape(P["alto"], P["ancho"], 4)[::-1, :, 0]
np.save(P["salida"], a.astype(np.float16)); print("LISTO", P["salida"], float(a.min()), float(a.mean()))
