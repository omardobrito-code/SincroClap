# SincroClap 0.1

Sincronización masiva de audio y video para DaVinci Resolve (gratuito y Studio, Windows y macOS).

La app analiza una carpeta de videos y una de audios del grabador, encuentra qué audio corresponde a cada clip y en qué punto exacto coincide, y entrega una **línea de tiempo FCPXML** lista para importar en Resolve, más un **informe** con cada par, el método usado y el nivel de confianza.

## Cómo sincroniza

**Modo automático (recomendado):**

1. **Forma de onda.** Para cada video que tiene audio propio, compara ese audio con los archivos del grabador (correlación cruzada). Encuentra el par y el desfase con precisión de muestra. Un archivo largo del grabador puede contener varias tomas.
2. **Calibración de relojes.** Con los pares encontrados calcula cuánto difiere el reloj de la cámara del reloj del grabador. Eso permite saber qué audio corresponde a cada video mudo.
3. **Claqueta.** Para los videos sin audio, o con audio inservible, busca:
   - en la imagen, el frame en que la barra se cierra (movimiento breve y localizado que se frena de golpe, distinto de la claqueta entrando o saliendo de cuadro);
   - en el audio del grabador, el golpe (transitorio seco de banda ancha);
   - si el video tiene audio de cámara, también busca el golpe ahí, que es más preciso que la imagen.

   Primero busca en los primeros 45 segundos. Si no encuentra, busca una claqueta de cola en los últimos 45.

## Instalación

### Opción recomendada: descargar el ejecutable (sin instalar nada)

En la página del repositorio de GitHub, entrá a **Releases → SincroClap (última versión)** y descargá:

- **Windows:** `SincroClap-Windows.exe`. Doble clic y listo. La primera vez, Windows puede mostrar "Windows protegió su PC": hacé clic en **Más información → Ejecutar de todos modos**.
- **Mac (Apple Silicon):** `SincroClap-Mac.zip`. Descomprimilo y arrastrá SincroClap a Aplicaciones. La primera vez, **clic derecho → Abrir**.

Los ejecutables se compilan solos en GitHub cada vez que se sube un cambio al repositorio (receta en `.github/workflows/compilar.yml`). Los avisos aparecen porque la app no está firmada con un certificado pago; no afectan su funcionamiento.

### Opción alternativa: correrla con Python

1. Instalá Python 3.10 o superior desde <https://www.python.org/downloads/>. En Windows, tildá **Add python.exe to PATH**.
2. Doble clic en `Abrir SincroClap (Windows).bat` o en `Abrir SincroClap (Mac).command` (en Mac, la primera vez: clic derecho → Abrir).
3. La primera vez instala las dependencias (unos minutos). Las siguientes abre directo.

## Uso

1. Arrastrá la carpeta de **video** y la de **audio** a sus recuadros (se buscan archivos también en subcarpetas).
2. Elegí el modo y, si querés, el nombre de la línea de tiempo y la carpeta de salida.
3. **Sincronizar.**
4. En Resolve: **Archivo → Importar → Línea de tiempo…** y elegí el `.fcpxml`. Dejá tildado *importar los clips al Media Pool*.

En la línea de tiempo, cada video queda con su audio de cámara y, debajo, el audio del grabador ya desplazado. Los marcadores indican:

- **Claqueta**: el frame del cierre detectado.
- **REVISAR**: sincronizado con confianza media. Conviene chequearlo.
- **SIN SINCRONIZAR**: no se encontró par (se puede desactivar esta opción).

## Archivos que genera

| Archivo | Para qué |
|---|---|
| `Sincro <carpeta>.fcpxml` | Línea de tiempo para importar en Resolve |
| `informe_sincro.html` | Informe visual con miniaturas del cierre de claqueta |
| `informe_sincro.csv` | Los mismos datos para Excel o planillas |

## Formatos

- Video: MOV, MP4, MXF, MTS/M2TS, AVI, MKV y otros que lee FFmpeg (ProRes, DNxHD, H.264, H.265, XAVC…).
- Audio: WAV/BWF, AIFF, FLAC, MP3, M4A.
- **No soportados:** RED (.R3D), Blackmagic RAW (.braw) y ARRIRAW. Para esos, usá los proxies o el audio de referencia en MOV.

## Recomendaciones de rodaje

- Que el asistente cierre la claqueta **en cuadro, bien iluminada y quieta después del golpe** (medio segundo alcanza).
- Grabar algo de audio de referencia en cámara aunque sea con el micrófono interno: la forma de onda es el método más preciso.
- Si cámara y grabador tienen la fecha y hora configuradas (aunque no coincidan exactas), el emparejamiento de claquetas mejora mucho.

## Línea de comandos (opcional)

```
python -m sincroclap.cli CARPETA_VIDEO CARPETA_AUDIO -o SALIDA --modo auto
```
