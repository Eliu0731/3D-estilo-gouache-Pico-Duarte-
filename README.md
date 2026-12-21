# Relieve 3D estilo gouache · Pico Duarte y Cordillera Central

[![Abrir en Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Eliu0731/3D-estilo-gouache-Pico-Duarte-/blob/main/gouache_pico_duarte_colab.ipynb)

Render 3D del relieve dominicano con aspecto de **pintura gouache** (pinceladas, sombras azul pizarra, luz cálida y desenfoque tipo maqueta),
hecho con el **DTM GEM-15 de Google (15 m)** y **Blender (Cycles)**. Todo corre en Google Colab con un panel.

## Pasos (igual que en el desglose de referencia)

| Paso | Qué hace |
|---|---|
| 01 Datos | Lee del GEM-15 solo el área que ve la cámara (se calcula a partir de la posición de la cámara). |
| 02 Malla | Las alturas se vuelven picos (escena en km, exageración vertical opcional). |
| 03 Resolución | Malla **fija** o **adaptativa** (Cycles: más fina en las laderas cercanas a la cámara). |
| 04 Sombreador base | La **cobertura real (ESA WorldCover 10 m)** decide el color —bosque latifoliado abajo y pinar arriba, pastizales de altura, cultivos, suelo desnudo— y la altura y la pendiente lo matizan (sin WorldCover, en tonos cálidos y terrosos: bosque latifoliado, pinar, sabanas de altura, pasto en los valles, laderas soleadas doradas y roca en las laderas fuertes; o nieve en la paleta «alpina»). |
| 05 Sol | Sol bajo y cálido (sombras largas) y cielo azul pizarra que rellena las sombras. |
| 06 Gouache | Filtro Kuwahara anisotrópico en el compositor de Blender (pinceladas que siguen las formas) + gradación: sombras azul pizarra, luces ocre, grano de papel. |
| 07 Cámara | Perspectiva con poca profundidad de campo: la apertura se calcula con la distancia real al relieve para que la montaña parezca una maqueta. |

## 3D interactivo (como zona3D)

Pestaña **«3D interactivo»** del panel (o `interactivo.generar_html("Pico Duarte", picos=6)`): un **HTML autónomo** con el bloque 3D que se gira con el ratón
(arrastrar gira, rueda acerca, clic derecho mueve) y abre sin internet. Los efectos gouache se calculan en el navegador en tiempo real (three.js):
pinceladas (filtro Kuwahara **anisotrópico**: se alargan siguiendo las formas y son más grandes cerca de la cámara), desenfoque tipo maqueta según la profundidad (el foco sigue al centro de la vista), sombras suaves azul verdosas a medio tono (no negras), luces durazno, **nitidez** ajustable (máscara de enfoque), grano de papel y **cielo con bruma** que aparece al bajar la cámara (las montañas lejanas se aclaran y azulan).
El cuadro **Ajustes** del visor cambia la exageración, el sol (azimut, altura, calidez), la pincelada, las sombras, el desenfoque y el papel; enciende o apaga
pueblos, picos, montañas y ríos; gira solo; vuelve a la vista inicial y **guarda un JPG** (2,5× la pantalla, con título, nombres y créditos).
**Luz horneada** (casilla, activada por defecto): Blender (Cycles) calcula una sola vez la oclusión ambiental del relieve —cuánta luz de cielo llega a cada punto— y se pega a la textura,
así valles y quebradas salen en sombra suave y algo azulada, como en el render, sin perder fluidez al girar (añade ~1 min; con GPU, segundos). Sin la casilla no hace falta Blender.
Tamaño del bloque y «Detalle 3D» (640, 1024 o 1600 puntos por lado) en el panel.

## Panel (Colab)

- **Imagen (Blender)**: zona (Pico Duarte, Loma La Rucilla, Alto de la Bandera, Valle de Constanza o coordenadas propias), cámara (azimut, inclinación, distancia, lente, encuadre), calidad, formato (16:9, 4:5, 1:1, 3:2), GPU.
- **Estilo**: exageración, paleta (trópico, alpina, seca), malla fija o adaptativa, sol (altura, azimut, calidez), pincelada, sombras azul pizarra, desenfoque, grano de papel, bruma.
- **Capas**: pueblos, picos, montañas y ríos. Las alturas de los picos se leen del **DTM GEM-15** (máximo a ≤ 400 m del punto), nunca de GeoNames; los rótulos que quedan detrás de una montaña se ocultan.
- **Título y créditos**: posición del título y pie editable (por defecto `@elisaurysuárez`).

## Uso en Python

```python
import gouache
gouache.generar("Pico Duarte", picos=4)
gouache.generar("Alto de la Bandera (Valle Nuevo)", calidad="media (1920×1080, 48 muestras)")
gouache.generar("Personalizada", lat=19.05, lon=-70.88, azimut=180, elevacion=35, distancia=10)
```

Línea de comandos: `python gouache.py "Pico Duarte" --picos 4 --calidad media --gpu`.

## Archivos

- `gouache.py`: datos, cámara, sombreador base, rótulos, composición.
- `render_gouache.py`: escena de Blender (malla, luz, cámara, Kuwahara).
- `interactivo.py`, `hornear_bl.py` (horneado de la luz de cielo), `visor_gouache.html` y `visor3d_three.js` (three.js r160, MIT): el 3D interactivo.
- `panel_gouache.py` y `gouache_pico_duarte_colab.ipynb`: panel de Colab.
- `worldcover.py`: cobertura ESA WorldCover (una tesela de ~50 MB cubre la Cordillera Central).
- `gem15.py`: acceso al GEM-15 (COG en Google Cloud; en Colab lee por rangos, si falla baja la celda de ~200 MB).
- `capas_geo.py`: GeoNames (pueblos, picos, montañas) y OpenStreetMap (ríos).

## Límites conocidos

- El GEM-15 es un DTM a 15 m: suaviza un poco las cumbres (Pico Duarte sale con ~3 094 m). Sus pequeños huecos sin dato se rellenan desde los bordes.
- Render por CPU: 1–2 min en borrador; con GPU T4 en Colab es mucho más rápido. La malla adaptativa necesita más memoria.
- Los ríos vienen de Overpass (OpenStreetMap); si el servicio no responde, el mapa sale sin ríos.

Datos: GEM-15 DTM © Google (CC BY 4.0) · ESA WorldCover 2021 (CC BY 4.0) · GeoNames (CC BY 4.0) · © colaboradores de OpenStreetMap (ODbL).
