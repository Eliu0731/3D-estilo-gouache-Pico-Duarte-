"""Video tipo «breakdown» (desglose) a partir de las etapas renderizadas: imagen a la izquierda con zoom lento, panel oscuro a la derecha con el paso y una frase.
Necesita ffmpeg (Colab lo trae)."""
import os, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont

AQUI = os.path.dirname(os.path.abspath(__file__))
PASOS = [  # (etapa, etiqueta, frase)
    ("final", "Final", "Del DEM\nal gouache."),
    ("arcilla", "02 | Malla", "Las alturas\nse vuelven picos."),
    ("base", "04 | Sombreador base", "La altura y la\npendiente deciden\nel color."),
    ("sol", "05 | Sol", "Sol bajo.\nSombras largas.\nLuz cálida."),
    ("final", "06 | Gouache", "Las pinceladas\nsiguen las laderas."),
    ("final", "06 | Gouache", "Las sombras se\nvuelven azul pizarra."),
    ("final", "07 | Cámara", "Poco foco: la\nmontaña parece\nuna maqueta."),
    ("final", "Final", "Del DEM\nal gouache."),
]


def _f(t, neg=False):
    try: return ImageFont.truetype(os.path.join(AQUI, "fuentes", "FiraSans-Bold.ttf" if neg else "FiraSans-Regular.ttf"), int(t))
    except Exception: return ImageFont.load_default()


def _panel(W, H, titulo, etiqueta, frase):
    p = Image.new("RGB", (W, H), (17, 17, 17)); d = ImageDraw.Draw(p)
    d.text((48, 52), "Desglose", font=_f(30, True), fill=(235, 235, 235)); x = 48 + d.textlength("Desglose ", font=_f(30, True))
    d.text((x, 52), titulo.title(), font=_f(30), fill=(170, 170, 170))
    y = int(H * 0.36); d.line([(0, y), (W, y)], fill=(200, 200, 200), width=2)
    tw = d.textlength(etiqueta, font=_f(34)); d.rounded_rectangle([40, y - 34, 40 + tw + 44, y + 34], radius=34, fill=(17, 17, 17), outline=(230, 230, 230), width=2)
    for cx in (40, 40 + tw + 44): d.ellipse([cx - 6, y - 6, cx + 6, y + 6], fill=(240, 240, 240))
    d.text((62, y), etiqueta, font=_f(34), fill=(240, 240, 240), anchor="lm")
    d.multiline_text((48, y + 90), frase, font=_f(58), fill=(245, 245, 245), spacing=12)
    return np.asarray(p)


def video(etapas, final_jpg, salida, titulo, fps=30, seg=3.0, W=1920, H=1080):
    import cv2
    lado = H; pw = W - lado; imgs = {}
    for k, ruta in etapas.items():
        a = cv2.cvtColor(cv2.imread(final_jpg if k == "final" else ruta), cv2.COLOR_BGR2RGB)
        h, w = a.shape[:2]; s = min(h, w); a = a[(h - s) // 2:(h - s) // 2 + s, (w - s) // 2:(w - s) // 2 + s]
        imgs[k] = cv2.resize(a, (int(lado * 1.12), int(lado * 1.12)), interpolation=cv2.INTER_AREA)
    pasos = [p for p in PASOS if p[0] in imgs]; n = int(fps * seg); fundido = int(fps * 0.4)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", salida]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE); prev = None
    for k, (et, eti, fr) in enumerate(pasos):
        panel = _panel(pw, H, titulo, eti, fr); src = imgs[et]; S = src.shape[0]
        for i in range(n):
            z = 1.12 - 0.10 * i / n; c = int(S / 2); m = cv2.getRotationMatrix2D((c, c), 0, 1 / z * 1.12)   # zoom lento hacia adentro
            m[:, 2] += (lado / 2 - c)
            izq = cv2.warpAffine(src, m, (lado, lado), flags=cv2.INTER_LINEAR)
            fr_ = np.concatenate([izq, panel], axis=1)
            if prev is not None and i < fundido: fr_ = cv2.addWeighted(fr_, i / fundido, prev, 1 - i / fundido, 0)
            pr.stdin.write(fr_.tobytes())
        prev = fr_
    pr.stdin.close(); pr.wait()
    if pr.returncode: raise SystemExit("ffmpeg falló al crear el video")
    return salida
