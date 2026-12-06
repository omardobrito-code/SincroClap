# SincroClap 0.14.4

Sincronización masiva de audio y video para DaVinci Resolve, Premiere Pro y Final Cut Pro (Windows y macOS).

La app analiza una carpeta de videos y una de audios del grabador, encuentra qué audio corresponde a cada clip y en qué punto exacto coincide, y entrega la **línea de tiempo** lista para importar (FCPXML para Resolve y Final Cut, XML para Premiere), más un **informe** con cada par, el método usado y el nivel de confianza.

## Cambios masivos en la lista

Arriba de la lista hay una barra para cambiar varios archivos a la vez:

- **Valoración:** Buena, Revisar, No o Sin valorar.
- **Escena / Plano / Toma:** solo se cambian los campos que escribas.
- **Prefijo:** se escribe en el campo; **✕** lo quita.
- **Gamma y Espacio de color:** S-Log3, LogC3, Canon Log, V-Log, HLG…, o «Según metadatos» para volver a lo que dice el archivo.

Elegí lo que quieras cambiar, tildá los archivos en la primera columna (o seleccioná filas) y tocá **Aplicar cambios**. Eso aplica lo elegido, renombra lo que tenga un nombre nuevo pendiente y guarda la clasificación.

- **Audios vinculados:** los audios de una toma van siempre debajo de su video, marcados con **↳**: los sincronizados (con sus pistas y grabadores extra) o, antes de sincronizar, los que tienen la misma escena / plano / toma. Al ordenar por columnas se mueven junto con su video. Un audio largo que cubre varias tomas aparece debajo de la primera.
- **Ordenar:** clic en el título de cualquier columna (Tipo, Archivo, Prefijo, Valoración, Escena, Duración…) ordena la lista, como en el Explorador. Otro clic invierte el orden y los vacíos van siempre al final.
- **Gamma y espacio de color:** se detectan solos cuando el archivo lo informa (por ejemplo, el XML de las cámaras Sony o las marcas HLG / PQ del video). Lo que pongas a mano se ve en violeta y se guarda con la clasificación y en el proyecto.
- **En DaVinci Resolve:** el script los carga como metadatos (Gamma Notes / Color Space Notes) y, si el proyecto usa gestión de color de DaVinci, como **Input Color Space** del clip. La valoración va al campo **Tag**: Buena = Good Take, No = Rejected, Revisar y sin valorar = Untagged.

## Importar y Ajustes del proyecto

- **Archivo → Importar… (Ctrl+I):** se abre una ventana para elegir (o arrastrar) la carpeta de **video** y la de **audio**. Para sincronizar hacen falta las dos; para solo ordenar, alcanza con la de video. Al crear un proyecto nuevo, esta ventana se abre sola.
- **Ajustes del proyecto (Ctrl+P):** se abre una ventana con el modo de **sincronización**, el nombre de la **línea de tiempo**, los segundos para **buscar la claqueta** y la carpeta donde **guardar** lo exportado.

En la pantalla principal queda un resumen de tres líneas: carpeta de video, carpeta de audio y ajustes del proyecto.

## Configuración

En el menú **Configuración** (Ctrl+,) se abre una ventana con las opciones que antes estaban en la pantalla principal:

- **Línea de tiempo:** incluir o no los videos que no se pudieron sincronizar (con marcador).
- **Exportar para:** DaVinci Resolve / Final Cut (.fcpxml) y Premiere Pro (.xml).
- **Multitrack:** agrupar las pistas del mismo grabador y buscar grabadores adicionales.

Se guardan al tocar **Aceptar**, y también quedan en el proyecto.

## Proyectos

En el menú **Archivo**:

- **Nuevo proyecto…** (Ctrl+N): pedís nombre y ubicación y se crea el archivo `Nombre.sincroclap`.
- **Abrir proyecto…** (Ctrl+O) y **Abrir reciente**: retomás un trabajo guardado.
- **Guardar proyecto** (Ctrl+S) y **Guardar proyecto como…** (Ctrl+Shift+S): este último pide nombre y ubicación nuevos.

El proyecto guarda:

- las carpetas de video y audio;
- todas las opciones (sincronización, nombre de la línea de tiempo, carpeta de salida, formatos, multitrack);
- la clasificación de cada archivo: valoración, escena/plano/toma, mic, prefijo y los nombres escritos que todavía no aplicaste.

Las carpetas quedan anotadas también en forma relativa al proyecto. Si guardás el proyecto en el mismo disco que el material y el disco cambia de letra o de computadora, igual las encuentra.

Al abrir la app se reabre el último proyecto. El título de la ventana muestra el proyecto y un **●** si hay cambios sin guardar. Si cerrás con cambios pendientes, la app pregunta si querés guardarlos.

## Dos pasos: clasificar y, si querés, sincronizar u ordenar

**1. Clasificar (sin sincronizar).** Apenas elegís la carpeta de video y/o la de audio, la lista de archivos aparece en la tabla. Ahí podés, para videos y audios:

- **Cambiar el nombre:** doble clic en la columna *Archivo*. El nombre nuevo queda en amarillo hasta que tocás **Guardar cambios**.
- **Teclado en la lista:** **barra espaciadora** reproduce / pausa el archivo seleccionado (no hace falta tocar el reproductor). **Enter** abre la celda vacía para escribir un nombre o dato nuevo; **F2** o doble clic la abre conservando el texto; **Esc** cancela sin cambiar nada.
- **Prefijo:** sirve para agrupar por proyecto, fecha, locación, escena, capítulo, etc. Tildá los archivos en la primera columna (el ☐ del encabezado tilda o destilda todos), escribí el prefijo arriba de la lista y tocá **Poner prefijo**. Si no hay nada tildado, se aplica a las filas seleccionadas. Para uno solo, doble clic en la columna *Prefijo*. Admite hasta 10 caracteres: letras, números, punto, guion medio y guion bajo. Queda así: `CAP01_E03_P02_T01.mov`. Si el prefijo termina en punto o guion (`2026-12.`), no se agrega otro separador. **Quitar prefijo** lo saca. El prefijo se mantiene aunque después renombres la toma a mano o por la claqueta, y los audios de una toma sincronizada sin prefijo propio llevan el de su video.
- **Abrir:** la columna *Abrir* tiene un botón 📂 en cada archivo: abre su carpeta en el Explorador / Finder con el archivo seleccionado. En el monitor, el botón **Abrir** (encima de Guardar) hace lo mismo con el archivo que se está viendo.
- **Valorar:** ✓ Buena, ? Revisar o ✕ No.
- **Escena / Plano / Toma:** doble clic para escribirlos.
- **Previsualizar:** clic en la fila para verla o escucharla en el reproductor.
- **Mostrar** solo videos, solo audios o ambos.

**Guardar cambios** aplica los nombres nuevos y guarda la clasificación en un archivo `SincroClap_clasificacion.json` dentro de cada carpeta, así la retomás otro día (o en otra computadora, si copiás la carpeta). Los registros para deshacer renombrados quedan en `SincroClap_registros`.

**Emparejar a mano.** Si un video y uno o más audios tienen la **misma escena, plano y toma**, SincroClap los toma como verificados: al sincronizar no busca entre todos los audios, solo calcula el desfase de esos. Si un audio viene de otro grabador (por ejemplo, un corbatero con su propia grabadora), se ubica por separado comparándolo con el primero. Si para alguno no se puede calcular el desfase, se coloca al inicio del video con un marcador **REVISAR**. Para cargar los datos rápido, seleccioná varias filas (Ctrl o Shift + clic) y escribí escena, plano o toma en una de ellas: se aplica a todas las seleccionadas.

> Un audio largo que cubre varias tomas (un corbatero grabando todo el día) conviene dejarlo **sin** escena / plano / toma: la app lo encuentra sola en cada toma. Si se lo clasifica con una toma, queda reservado para esa.

**Mic / pista.** Para los audios hay una columna con Boom 1-4, Corbatero 1-4, Mic de cámara y Otro (o un nombre propio). Sirve para:

- **Ordenar los grabadores**: si hay más de un equipo grabador, el que tiene Boom va antes que el de corbateros.
- **Nombrar los clips** en la línea de tiempo (`Boom 1 · ZOOM0001_Tr1`).
- **Renombrar archivos:** `E03_P02_T01_Boom1_ZOOM0001_Tr1.WAV`.

**2. Seguir (opcional).** Con **Sincronizar**, **Ordenar** o **Sincronizar y ordenar** se analizan los archivos. Lo que clasificaste se respeta: las escenas cargadas a mano no se vuelven a leer de la claqueta, y las valoraciones y los nombres nuevos se mantienen.

## Cómo sincroniza

**Modo automático (recomendado):**

1. **Forma de onda.** Para cada video que tiene audio propio, compara ese audio con los archivos del grabador (correlación cruzada). Encuentra el par y el desfase con precisión de muestra. Un archivo largo del grabador puede contener varias tomas.
2. **Calibración de relojes.** Con los pares encontrados calcula cuánto difiere el reloj de la cámara del reloj del grabador. Eso permite saber qué audio corresponde a cada video mudo.
3. **Claqueta.** Para los videos sin audio, o con audio inservible, busca:
   - en la imagen, el frame en que la barra se cierra (movimiento breve y localizado que se frena de golpe, distinto de la claqueta entrando o saliendo de cuadro);
   - en el audio del grabador, el golpe (transitorio seco de banda ancha);
   - si el video tiene audio de cámara, también busca el golpe ahí, que es más preciso que la imagen.

   Primero busca en los primeros 45 segundos. Si no encuentra, busca una claqueta de cola en los últimos 45. Si marcaste la claqueta a mano en el reproductor, usa esa marca.
4. **Misma toma en el nombre.** Si un video y un audio tienen la misma escena / plano / toma (en la clasificación o en el nombre del archivo), ese audio se prueba primero y se prefiere si coincide razonablemente. En tomas de una misma escena se repite el texto, y otra toma puede "parecerse".
5. **Un tramo de audio, una sola toma.** Si dos videos de la misma cámara quedaron en el mismo tramo de un audio, uno está mal. Se queda con el audio la toma con mejor coincidencia, y la otra se vuelve a buscar sin ese audio. Si no aparece nada confiable, queda sin sincronizar para revisar. Con dos cámaras distintas grabando la misma toma, compartir el audio es correcto.

Al terminar aparece un aviso de **Completado** con el resumen (sincronizadas, para revisar, sin sincronizar) y los archivos generados.

## Multitrack

- **Un archivo por micrófono** (`ZOOM0001_Tr1.WAV`, `_Tr2`, `_LR`, `TASCAM_0001S12`, etc.): las pistas de una misma toma se agrupan por nombre, duración y timecode del grabador. Se sincroniza la mezcla de todas, y cada pista queda en su propia pista de audio, en el mismo punto.
- **Archivo polifónico** (un WAV con todos los canales): entra entero, con todos sus canales.
- **Grabadores adicionales** (opción desactivada por defecto; activala solo si hubo **otro equipo** grabando a la vez, por ejemplo corbateros con grabadora propia, aunque tengan otro reloj o un archivo largo de todo el día): después de sincronizar cada toma, la app busca en los audios de los otros equipos el tramo que coincide con el audio principal. Los demás archivos del mismo grabador nunca se suman, porque son otras tomas. Se confirman comparando la toma en varios tramos.

**Pistas en la línea de tiempo:** cada equipo grabador tiene sus pistas fijas en todas las tomas.

- **A1:** el audio de cámara, dentro del clip.
- **A2:** el grabador principal. Si es multipista, ocupa pistas consecutivas, una por pista del equipo (Tr1, Tr2…, mezcla LR al final).
- **Pistas siguientes:** solo si hubo otro equipo grabador, con sus pistas.

El equipo se reconoce por la carpeta y la serie de nombres de sus archivos (`ZOOM0001`, `ZOOM0002`… o `080101-019`, `080102-003`…). Escena / plano / toma, mic y prefijo agregados al renombrar no cuentan.

En el XML de Premiere cada canal de un archivo polifónico va en su propia pista mono, consecutiva. En Resolve / Final Cut, un archivo polifónico entra como un clip con todos sus canales en su pista.

## Orden por escena / plano / toma

Además de la línea de tiempo sincronizada (en el orden en que se grabó), SincroClap puede crear una segunda línea de tiempo **ordenada por escena, plano y toma**, con un hueco de 2 segundos entre escenas y un marcador en cada clip (por ejemplo, `Esc 3 · Plano 2 · Toma 1`).

Para identificar cada toma usa, en este orden:

1. **La claqueta:** lee la pizarra en los frames alrededor del golpe (casilleros ESCENA / PLANO / TOMA, o SCENE / SHOT / TAKE). Funciona con letra impresa y con letra a mano clara.
2. **La voz:** si la pizarra no se lee, escucha al asistente que canta la claqueta ("escena tres, plano dos, toma uno"). Usa el audio del grabador si está sincronizado, que suele ser más limpio, o el de cámara.
3. **Los metadatos del grabador** (escena y toma cargadas en el Zoom, Sound Devices, etc.) y **el nombre del archivo** (por ejemplo `E3_P2_T1.mov`).

Si la claqueta y la voz no coinciden, la toma se marca para revisar. Todo funciona sin conexión a internet.

**Corregir a mano:** en la tabla de resultados, las columnas Escena, Plano y Toma se editan con doble clic. Después tocá **Volver a exportar** y se regeneran las líneas de tiempo y el informe.

**Tres botones:**

- **Sincronizar:** sincroniza los audios del grabador con cada video. Entrega la línea de tiempo en el orden en que se grabó.
- **Ordenar:** no necesita carpeta de audio. Usa el audio propio de cada video y entrega solo la línea de tiempo ordenada por escena / plano / toma.
- **Sincronizar y ordenar:** hace las dos cosas y entrega las dos líneas de tiempo. Si la carpeta de audio no tiene audios externos (por ejemplo, porque elegiste la misma carpeta que la de video), ordena los videos con su propio audio y te avisa.

## Previsualización

A la derecha de la tabla hay un reproductor. Hacé clic en una fila y el video se carga ahí:

- **Claqueta:**
  - **⏮ Ir** (tecla **C**) salta a 2 segundos antes del golpe, con la pizarra a la vista, para leerla y escuchar cómo se canta. Funciona aunque no hayas sincronizado: al abrir el video, la claqueta se busca sola.
  - En los **audios sueltos** el golpe también se busca solo, en la forma de onda (al principio y, si no aparece, al final del archivo).
  - **◆ Marcar claqueta** (tecla **X**) marca el golpe en el cuadro actual. Sirve para las tomas donde no se detecta o se detecta mal. También funciona en un audio suelto, sobre su forma de onda.
  - **✕ Borrar claqueta** quita la marca.
  - Al lado se ve si la claqueta está detectada, marcada a mano o sin marcar.
  - Al sincronizar, la marca manual se usa en lugar de la detección automática. Se guarda con **Guardar cambios** y en el proyecto.
- **Transporte:** **▶ / ⏸** (barra espaciadora) reproduce y pausa. **◀ 1 fr / 1 fr ▶** (← →) avanza o retrocede de a un cuadro. Las teclas **Inicio** / **Fin** (o **↑** / **↓**) van al principio y al final del clip. **⏮ / ⏭** (teclas **RePág** / **AvPág**) pasan al clip anterior o siguiente de la lista, respetando el filtro de la lista. Funcionan también desde la lista y a pantalla completa.
- **−5 s / +5 s:** a los costados de los botones de cuadro, saltan 5 segundos hacia atrás o hacia adelante.
- **Monitor adaptable:** el panel del monitor toma el ancho de la imagen (lo que sobra a los costados pasa a la lista), y los botones se achican para no pasar de ese ancho. En pantallas chicas usan textos cortos (−5, ◀, ▶, +5, Marcar, Borrar) y se ocultan el deslizador de volumen y el subtítulo de la app.
- **Tamaños:** entre las opciones de arriba y la lista con el monitor hay un divisor que se puede arrastrar, igual que entre la lista y el monitor. Si la parte de arriba queda chica, tiene su propia barra para desplazarse. El monitor siempre se ve completo, con todos sus controles, y la app recuerda dónde dejaste los divisores.
- **J K L:** **L** reproduce hacia adelante, **K** pausa y **J** reproduce hacia atrás (sin sonido). Al apretar L o J otra vez se duplica la velocidad: 2×, 4×, 8×. Funcionan también desde la lista, con una fila seleccionada.
- **Volumen:** botón 🔊 para silenciar (tecla **M**) y deslizador; el nivel se recuerda. En pantalla completa, **+** y **−** suben y bajan el volumen.
- **⛶ Pantalla completa:** botón, tecla **F** o doble clic en el video. Adentro funcionan los mismos atajos (espacio, J K L, ← →, ↑ ↓, C, X, M), y **Esc** o doble clic para salir. Respeta el LUT elegido.
- **Línea de tiempo con cursor:** debajo del video hay una franja con la forma de onda del audio de cámara y el cursor de reproducción (y la claqueta marcada, si se detectó). Clic o arrastrá para ir a ese punto. Al reproducir un audio, se ve su forma de onda completa con el cursor.
- **LUT de monitor:** desplegable con conversiones técnicas a Rec.709 (ARRI LogC3 y LogC4, Sony S-Log3, Canon Log 2 y 3, Panasonic V-Log, Blackmagic Film Gen 5, RED Log3G10, Fujifilm F-Log y F-Log2, Nikon N-Log, DJI D-Log). Con **Examinar…** cargás cualquier `.cube` (técnico oficial del fabricante o creativo); los que cargues quedan en la lista. El LUT se aplica a cualquier video que previsualices y no modifica los archivos ni las líneas de tiempo exportadas. Las conversiones técnicas incluidas se generan con las curvas y gamas publicadas por cada fabricante: sirven para monitorear; si necesitás el resultado exacto del LUT oficial, descargalo del sitio del fabricante y cargalo con Examinar…
- **Fuente:** cambia entre el video con su audio de cámara, cada pista del grabador y los grabadores adicionales, manteniendo el mismo instante de la toma.
- **Escena / Plano / Toma:** corregilos mientras mirás y tocá **Guardar** (o Enter). También sirve para completar los clips sin claqueta.

## Valorar tomas y exportar filtrado

Cada video tiene, al lado de su nombre, una casilla **Valoración**: ✓ Buena, ? Revisar, ✕ No o sin marcar. También se marca desde el reproductor con los botones **Buena / Revisar / No** o con las teclas **B**, **R** y **N** mientras mirás la toma. Tocar de nuevo el mismo botón la desmarca.

El botón **Exportar…** permite elegir:

- **Tomas a incluir:** buenas, para revisar, descartadas y/o sin marcar (con la cantidad de cada una).
- **Líneas de tiempo:** en el orden en que se grabó y/o ordenada por escena / plano / toma.

Si filtrás, los archivos llevan el filtro en el nombre, por ejemplo `Rodaje - por escena (buenas).fcpxml`, y no reemplazan a las líneas completas. La valoración también aparece en el marcador de cada clip (`Esc 3 · Plano 2 · Toma 1 · ✓ Buena`), en el informe y en el CSV.

## Renombrar archivos según la claqueta

Después de analizar, el botón **Renombrar archivos…** cambia el nombre de cada video (y, si querés, de los audios del grabador de esa toma) según escena / plano / toma. Formatos disponibles:

- `E03_P02_T01_A001.mov`: escena, plano, toma + nombre original (recomendado: no se pierde el nombre de cámara)
- `E03_P02_T01.mov`
- `Esc 3 - Plano 2 - Toma 1.mov`

Antes de tocar nada muestra una vista previa con el nombre actual y el nuevo. Cualquier nombre se puede escribir a mano con doble clic, incluidos los de los videos sin claqueta ni voz legible, que aparecen en la lista con su nombre actual. Las tomas con lectura dudosa aparecen en amarillo y destildadas. Los audios largos compartidos por varias tomas no se renombran. Si dos archivos quedarían con el mismo nombre, se agrega `_2`, `_3`, etc.

Al renombrar, las líneas de tiempo se vuelven a generar con los nombres nuevos, así que conviene hacerlo **antes de importar en el editor**. Se guarda un registro (`deshacer_renombrado_….csv` en la carpeta de resultados) y el botón **Deshacer renombrado** devuelve los nombres originales.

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

1. Arrastrá la carpeta de **video** y, si vas a sincronizar, la de **audio** a sus recuadros (se buscan archivos también en subcarpetas).
2. Elegí el modo y, si querés, el nombre de la línea de tiempo y la carpeta de salida.
3. Tocá **Sincronizar**, **Ordenar** o **Sincronizar y ordenar**.
4. Importá la línea de tiempo:
   - **DaVinci Resolve:** Archivo → Importar → Línea de tiempo… y elegí el `.fcpxml`. Dejá tildado *importar los clips al Media Pool*. Después, con la línea de tiempo abierta: **Workspace → Scripts → SincroClap - Vincular audios** (ver abajo).
   - **Final Cut Pro:** Archivo → Importar → XML… y elegí el `.fcpxml`.
   - **Premiere Pro:** Archivo → Importar… y elegí `(Premiere).xml`. Se crea una secuencia nueva.

## Audios vinculados al video

Para que al mover un video sus audios lo sigan:

- **Premiere Pro:** el XML ya trae cada video vinculado (link) con su audio de cámara y todas las pistas sincronizadas.
- **Final Cut Pro:** los audios llegan como clips conectados al video, que es la forma en que Final Cut los mantiene unidos.
- **DaVinci Resolve:** el FCPXML no garantiza que Resolve los vincule al importar, así que SincroClap trae un script que lo hace. Instalalo una vez con el botón **Instalar script en Resolve** (si Resolve estaba abierto, reinicialo). Después de importar cada línea de tiempo, andá a **Workspace → Scripts → SincroClap - Vincular audios**. El script vincula cada video con los audios que tiene exactamente debajo y muestra el resultado en Workspace → Console. Está escrito en Lua, que viene incluido en Resolve, así que no requiere instalar nada más. Necesita Resolve 18.5 o posterior. También queda una copia en cada carpeta de resultados, por si preferís copiarlo a mano a la carpeta de scripts de Resolve (`Fusion/Scripts/Utility`).

  El mismo script aplica además la **clasificación** de SincroClap a los clips de la línea de tiempo:
  - **Scene / Shot / Take** en los metadatos de cada clip (panel Metadata del Media Pool), en videos y audios.
  - **Valoración como color del clip:** Buena = verde, Revisar = amarillo y No = naranja. Las buenas además quedan marcadas como **Good Take**.
  - **Marcadores** sobre cada video: uno al principio con "Esc · Plano · Toma · valoración" (o "REVISAR sincro" / "SIN SINCRONIZAR") y otro en el golpe de claqueta. Se ven en la línea de tiempo y en **Index → Markers**.

  Los datos salen de la última exportación de esa línea de tiempo, así que si cambiás valoraciones o escenas, exportá de nuevo y volvé a correr el script (no duplica marcadores). Al abrir SincroClap, si el script instalado es de una versión anterior, se actualiza solo.

En la línea de tiempo, cada video queda con su audio de cámara y, debajo, cada micrófono en su propia pista, ya desplazado. Los marcadores indican:

- **Claqueta**: el frame del cierre detectado.
- **REVISAR**: sincronizado con confianza media. Conviene chequearlo.
- **SIN SINCRONIZAR**: no se encontró par (se puede desactivar esta opción).

## Archivos que genera

| Archivo | Para qué |
|---|---|
| `Sincro <carpeta>.fcpxml` | Línea de tiempo para DaVinci Resolve y Final Cut Pro |
| `Sincro <carpeta> (Premiere).xml` | Línea de tiempo para Premiere Pro (XML de Final Cut 7; también la leen Resolve y otros editores) |
| `… - por escena.fcpxml` / `… - por escena (Premiere).xml` | Las mismas tomas ordenadas por escena / plano / toma |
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
python -m sincroclap.cli CARPETA_VIDEO CARPETA_AUDIO -o SALIDA --modo auto --formatos fcpxml,premiere
```

## Notas sobre Premiere

El XML de Premiere ubica los clips en frames de la secuencia e incluye además la posición exacta en "ticks" de Premiere para el punto de entrada de cada audio, así se conserva la precisión de submuestra. Cada canal de audio entra como clip mono en su propia pista.
