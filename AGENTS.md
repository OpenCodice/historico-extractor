# historico-extractor — guía para agentes

Reconstruye el texto de cada ley después de cada reforma, desde 2006, a partir
de las capturas de Wayback del PDF de LeyesBiblio. Publica en
`OpenCodice/historico`: una rama por documento, un commit por versión.

Es un corpus aparte del vigente. Los repos de datos vigentes
(`constitucion-mexicana`, `leyes-federales`, `fiscal-mexicano`) empiezan en su
alta y no se tocan; el histórico se enlaza con ellos por (Documento,
Publicacion).

## Reglas propias

- **Los extractores vigentes no se modifican por un PDF antiguo.** Este repo
  los llama tal como están (`python -m extractor` de `constitucion-extractor`
  y `fiscal-extractor`). Lo que un formato antiguo necesite se declara aquí,
  en `documentos.json`, y se pasa por los puntos de extensión que ya tienen:
  `fuente/ruido.json` (CPEUM) y `titulos_encabezado` del registro (leyes
  federales). Si un defecto de una versión antigua no se puede resolver así,
  esa versión queda fuera con su motivo; no se parcha el extractor.
- **El texto nunca se edita a mano**, igual que en el resto de OpenCodice.
- **Las ramas se pueden regenerar.** A diferencia de los repos vigentes, la
  rama de un documento se rehace cuando mejora un extractor o aparece una
  captura; por eso cada documento tiene su rama y los hashes de las demás no
  se mueven. El commit registra la captura, su sha256 y el commit del extractor.
- **Una versión solo entra si pasa las compuertas** del extractor (`build`,
  `auditar` sin problemas de cobertura, `validar`) y la rama solo se publica
  si pasa la de coherencia.

## Piezas

| Archivo | Qué hace |
|---|---|
| `documentos.json` | Los documentos declarados (clave, extractor, nombres de archivo que ha tenido su PDF) y los encabezados de página de los formatos antiguos. |
| `historico/capturas.py` | Lista en el CDX de Wayback las capturas distintas del PDF, las baja a `capturas/` (fuera de git) y lee de cada portada su «Última reforma». Deja `manifiestos/<clave>.tsv`, que sí se versiona: es la procedencia. |
| `historico/commoncrawl.py`, `commoncrawl.tsv` | Los PDF de LeyesBiblio que guarda Common Crawl y Wayback no: el registro (archivo WARC, posición y longitud de cada uno) y cómo se bajan. Ver «Versiones que faltan». |
| `historico/declarar.py` | Declara en `documentos.json` las leyes federales del registro vigente (`leyes-federales/fuentes.json`), con el número que tuvo su PDF antes de nombrarse por sigla; lo saca de los índices de LeyesBiblio archivados. |
| `historico/cadena.py` | Por cada versión, en orden: extrae, pasa las compuertas del extractor y hace el commit en la rama del documento, fechado el día del DOF. Continúa una rama a medias si es prefijo del plan con el mismo extractor. |
| `historico/coherencia.py` | La compuerta de la cadena (ver abajo). |
| `historico/reconstruccion.py` | La línea del tiempo de la CPEUM desde 1917, un commit por publicación del DOF (ver «Línea del tiempo desde 1917»). |
| `historico/decretos.py`, `historico/ocr.py`, `lecturas/<clave>/` | El texto de cada decreto para cotejar contra él: los PDF con texto se leen por columnas; los escaneados, por reconocimiento óptico (`python -m historico lecturas cpeum`, solo en macOS), y esa lectura se guarda en `lecturas/` con el sha256 del PDF. |
| `historico/siguiente.py`, `historico/transitorios.py` | La publicación siguiente de la línea ya publicada: proyecta cada reforma que la vigilancia semanal deja en la rama de extracción (ver «La publicación siguiente»), con los transitorios leídos del PDF de su decreto. |
| `historico/faltantes.py` | Las publicaciones que anotan los artículos y no tienen versión en la rama. |
| `historico/reedicion.py` | Prueba, con el texto de los dos PDF, que un cambio sin reforma lo hizo la Cámara. |
| `almacen/` | El Worker `historico-capturas` (Cloudflare, sobre R2): la copia propia de cada PDF archivado, por su sha256. Leer es público (`GET /{sha256}`, `GET /lista`); guardar pide `HISTORICO_ALMACEN_TOKEN` y el cuerpo tiene que ser un PDF con esa huella. Las tandas leen de ahí antes que de Wayback y guardan lo que bajan (`historico/almacen.py`); `copiar-capturas.yml`, a mano, lleva lo que falte. Se despliega a mano (`npx wrangler deploy` en `almacen/`): este repo no tiene los secrets de Cloudflare. |
| `coherencia/<clave>.json`, `verificaciones/<clave>.json` | El informe de la compuerta de cada rama y los veredictos del agente. |

Una versión es una fecha de portada; si hay varias capturas con la misma
fecha se usa la más reciente (la Cámara corrige erratas y notas sin cambiar la
portada). Las capturas que Wayback truncó no abren y quedan en el manifiesto
como `ilegible`.

## Tandas

`reconstruir.yml` corre `python -m historico tanda`: por cada documento de la
tanda, capturas, cadena, coherencia y, si queda limpia, `git push --force` de
su rama a `OpenCodice/historico`; al final, la tabla de ramas del README de
`main`. Lo que pasó con cada documento queda en `estado/<clave>.json` (fecha,
versiones, las que quedaron fuera con su motivo, si se publicó), que el mismo
workflow sube a este repo junto con los manifiestos y los informes.

Qué toca: primero los documentos declarados que nunca se han intentado, hasta
cuarenta por tanda; cuando no quedan, todos, del que lleva más tiempo sin
revisarse al más reciente. Cualquier tanda se detiene al agotar tres horas. La revisión de una rama publicada
sin capturas nuevas ni cambios en lo declarado no rehace nada. Mientras queden sin
intentar, la corrida declara `estado pendiente=[true]` y el supervisor lanza
la siguiente; después basta la cita semanal. Una rama publicada se continúa
(solo se extraen las versiones nuevas) si nada anterior cambió; si no, se
rehace entera. `desde_cero=si` la rehace siempre, por ejemplo para aprovechar
una mejora de un extractor en las versiones viejas.

Una ley abrogada y la que la sustituyó pueden compartir nombre y archivo (la
LISR de 2002 y la de 2013). La portada dice cuándo se publicó la ley
(`origen` en el manifiesto) y solo entran las capturas de la vigente.

Los PDF no se guardan: el manifiesto dice de qué captura salió cada versión y
`capturas.asegurar` la vuelve a bajar comprobando su sha256.

Dos cosas se leen de cada PDF sin declarar nada (`cadena.membretes`): el
renglón del membrete con la fecha de esa versión, que en una ley de pocas
páginas no se repite lo bastante para que el extractor lo reconozca, y el
número de página suelto al pie que algunos PDF llevaron entre 2005 y 2012.

## Versiones que faltan

El histórico solo tiene las versiones que alguien archivó. Las notas al pie
de los artículos anotan todas las fechas del DOF en que se reformaron: una
fecha anotada posterior a la primera versión que no es la de ninguna versión
de la rama es una publicación cuyo PDF no se capturó (`historico/faltantes.py`).
Cada tanda lo mide y lo deja en `estado/<clave>.json` (`faltan`: las fechas;
`anteriores`: cuántas publicaciones hubo antes de la primera versión), y la
tabla del README de `historico` lleva la cuenta por rama.
`python -m historico faltantes --out <clon de historico>` lo mide en las
ramas ya publicadas sin rehacerlas.

Desde 2019 la Cámara publica cada ley también en una edición para móvil
(`LeyesBiblio/pdf_mov/`), que Wayback archivó en otros días. `declarar` liga
cada ley con ese archivo por el índice de LeyesBiblio (`movil` en
`documentos.json`) y sus capturas entran al manifiesto; una de ellas hace
versión solo cuando no hay captura del PDF principal con esa fecha.

Common Crawl guarda unos cuantos PDF de LeyesBiblio que Wayback no tiene.
`commoncrawl.tsv` registra los que sirven: PDF completos (Common Crawl corta
los grandes, y un registro solo entra si trae tantos bytes como declaró el
servidor) de documentos declarados, con un contenido que Wayback no guarda.
Entran al manifiesto de su documento con su lugar en la columna `registro`
y hacen versión solo cuando Wayback no tiene esa fecha. `python -m historico
commoncrawl` rehace el registro recorriendo todos los índices; se corre a
mano, de vez en cuando: los rastreos nuevos casi nunca traen algo que
Wayback no tenga.

Cuando cambia de dónde salen las versiones de un documento (se declara
`version_por_notas` o su edición para móvil, o gana registros de Common
Crawl), la tanda sin claves lo vuelve a
tomar como si no se hubiera intentado: su estado guarda las fuentes con que
se hizo (`fuentes`) y declara trabajo pendiente mientras alguna difiera.

## Compuerta de coherencia

Las compuertas de los extractores comparan una versión contra su propio PDF,
y un defecto que está igual en ambos lados las pasa. La cadena da otra
evidencia: la Cámara anota cada reforma al pie del artículo con su fecha del
DOF. Un artículo que cambia entre dos versiones consecutivas queda:

- **explicado**, si alguna versión de la cadena le anota una reforma de ese
  periodo (o una sentencia de la SCJN notificada en él: su nota cita la
  fecha de notificación, que es cuando el texto cambia);
- **solo notas**, si el texto es idéntico y cambiaron las líneas de notas;
- **solo forma**, si son las mismas palabras en el mismo orden, partidas en
  otros párrafos (una nota nueva corta el párrafo donde antes seguía);
- **reedición**, si cambió sin nota y cada diferencia está literal en el
  PDF de su versión y falta en el de la otra (`historico/reedicion.py`): la
  Cámara retocó puntuación, acentos, mayúsculas o incisos. Vale también para
  un artículo adicionado o retirado, y es la única prueba en las leyes cuyo
  PDF no anota las reformas (el CFF): ahí caen sus reformas. Si la frase
  está repetida en otro artículo, se prueba con más contexto y contando sus
  apariciones en cada PDF. En las leyes del extractor federal el texto de
  cada PDF lleva también sus tablas leídas por celdas, que es como las trae
  el artículo (las cuotas de la LFD);
- **nota en el cuerpo**, si lo que cambia es texto de una nota de reforma
  que una versión dejó como texto del artículo: cita su DOF o la otra
  versión lo lleva entre sus notas (la ley no cambia);
- **solo puntuación**, si son las mismas letras y cifras y cambian espacios o
  signos (un guion de fin de renglón);
- **otro orden**, si son las mismas palabras en otro orden (las celdas de una
  tabla);
- **fórmula**, si cada diferencia es de una fórmula o de una tabla: su marca apunta a otra
  página, una versión la leyó como texto y la otra dejó la marca, o cambian
  restos sueltos de ella (un subíndice, nunca una palabra);
- **juzgado**, si un agente dejó su veredicto (ver abajo);
- **sin explicar**, en cualquier otro caso.

Solo «sin explicar» detiene la publicación de la rama:
`python -m historico coherencia <clave> --out <repo>` sale con 1. «Nota en el
cuerpo», «solo puntuación», «otro orden» y «fórmula» son lecturas distintas del mismo contenido; pasan,
y quedan a la vista en el informe versionado `coherencia/<clave>.json`.

Medido el 2026-11-23, ambas ramas pasan sin ningún veredicto de agente:

| | CPEUM (75 versiones) | LFT (24 versiones) |
|---|---|---|
| Con reforma anotada | 405 | 1,063 |
| Solo notas | 121 | 660 |
| Solo forma | 6 | 14 |
| Reedición de la Cámara | 77 | 12 |
| Nota en el cuerpo | 6 | 0 |
| Otro orden | 0 | 4 |
| Sin explicar | 0 | 0 |

### Juicio de lo que queda sin explicar

Lo que no se puede probar con código lo juzga un agente que solo juzga. El
informe trae, por cada paso, los `pendientes` (artículo y huella de sus dos
versiones) y el sha256 de las dos capturas. El agente compara las dos
versiones del artículo contra sus dos PDF y agrega a
`verificaciones/<clave>.json` un registro por artículo:

```json
{"desde": "2008-05-07", "hasta": "2008-06-18", "articulo": "059",
 "antes": "<huella>", "despues": "<huella>",
 "veredicto": "fuente", "detalle": "el PDF de junio acentúa «período»"}
```

- `fuente`: las dos versiones son fieles, cada una a su PDF; el cambio lo
  hizo la Cámara. Cuenta como juzgado.
- `tabla`: los dos PDF traen la misma tabla y las versiones solo difieren en
  cómo quedaron leídos sus rótulos girados o sus números de fila, sin que
  cambie ninguna palabra. Cuenta como juzgado; el `detalle` dice qué difiere.
- `lectura`: los PDF dicen lo mismo, o alguna versión no es fiel al suyo.
  Sigue sin explicar, y el `detalle` dice cuál versión y qué le falta o sobra.

El veredicto va ligado a las huellas: si la extracción cambia, deja de aplicar.
Un defecto de lectura de una versión antigua se resuelve declarando algo en
`documentos.json` o dejando esa versión fuera (`versiones_fuera` de
`documentos.json`: clave → versión → motivo); nunca parchando el extractor.
Lo declarado en `encabezados_antiguos` vale para todos los documentos y
cambiarlo rehace todas las ramas; lo que es de una sola ley se declara en
`por_documento` (`renglones`: renglones exactos que no son texto de ningún
artículo, como el último de un título de capítulo que quedaba pegado al
artículo anterior; `registro`: opciones del registro del extractor, como
`huecos` cuando una errata del PDF en un rótulo, «Artículo 29l», rompe la
numeración; `version_por_notas`: la portada no cambia con cada publicación y
la versión es la fecha más reciente que anotan los artículos, con
`Publicacion-Origen: notas`) y solo rehace la suya.
Si el defecto también está en el texto vigente, es del extractor: va como
issue a su repo y la rama espera a que se corrija.

## Línea del tiempo desde 1917

Antes de 2006 no hay PDF consolidado de la CPEUM: existen el texto original y
cada decreto. `python -m historico linea cpeum` arma la cadena completa, un
commit por publicación del DOF (el original, cada decreto y cada fe de
erratas), en la rama que declara `lineas` de `documentos.json`. Usa tres
fuentes:

- **Las anclas**: las versiones extraídas de la rama `cpeum`. El estado de un
  artículo en la última publicación que cubre un ancla es el del ancla.
- **Una transcripción pública** de los decretos aplicados uno por uno
  (`lineas.cpeum.transcripcion`: repo y commit fijo). Da la estructura (qué
  publicación tocó qué párrafo, y los títulos y capítulos de cada momento) y
  el texto de lo que ya no existía en 2006. No converge sola con el texto
  oficial (omite reformas y normaliza incisos), así que nunca manda sobre un
  ancla. Una publicación que no trae se declara en `complementos`, con el
  texto leído del escaneo de su decreto (hoy, el decreto 9, de 1931); su
  commit dice `Transcripcion: OpenCodice/historico-extractor`.
  Lo demás en que se aparta del DOF también se declara ahí, cada cosa leída
  del escaneo de su publicación: una fe de erratas que aplicó dentro del
  decreto (`erratas_en_el_decreto`: el decreto vuelve a decir lo que se
  imprimió y lo enmendado entra en la fecha de la fe de erratas), un párrafo
  que aplicó con la publicación siguiente (`aplicado_despues`), un error de
  copia (`correcciones`) y una nota de la Cámara que no cambia el texto
  (`notas_sin_efecto`). Las publicaciones que trae fuera de orden de fecha se
  reordenan solas, y la cadena no se arma si dos de ellas cambian el mismo
  párrafo.
- **La cronología** de `congreso-mexicano` (`cronologia/cpeum.json`): el
  número, el título y los archivos de cada decreto.

Un párrafo de la transcripción que llega sin cambios a un ancla lleva la
redacción oficial desde la publicación en que nació. Si las notas de la Cámara
anotan en ese tramo una reforma del artículo que la transcripción no aplicó,
la redacción oficial vale solo desde esa fecha. Un párrafo que la
transcripción reemplaza antes de llegar a un ancla queda transcrito, y se
coteja contra el PDF de la publicación que lo trajo (`historico/decretos.py`):
el texto original de 1917 y los decretos de 1993 en adelante son PDF con
texto, en columnas, y el párrafo cuenta como cotejado si está ahí letra por
letra (sin la marca del inciso, que la transcripción normaliza, o partido en
dos por el membrete de la página). Los PDF se guardan en
`capturas/_decretos/`, fuera de git; el commit lleva su sha256.

Los decretos de 1921 a 1992 son imágenes del Diario Oficial. Su lectura
óptica (`lecturas/cpeum/`) acierta casi todas las letras, pero no todas, así
que un párrafo que nace en uno de ellos queda en uno de cuatro niveles:

- **cotejado**: la lectura óptica lo trae letra por letra, o un agente que
  solo juzga lo vio igual en el escaneo;
- **distinto de su decreto**: el agente leyó otra cosa impresa (el registro
  dice qué); el texto no se toca, la diferencia se reporta a la transcripción;
- **cotejo óptico**: la lectura trae al menos el 90 % de sus letras en orden
  y nadie lo ha juzgado;
- **sin cotejar**: ni eso (casi siempre, el párrafo no viene en ese decreto).

Los veredictos están en `verificaciones/cpeum-1917.json`, un registro por
párrafo, ligado al sha256 del escaneo y a la huella del párrafo
(`reconstruccion.huella`): si cambia cualquiera de los dos, deja de aplicar.
El agente recibe el párrafo transcrito y el recorte de la página donde la
lectura óptica lo ubica, y responde `igual`, `difiere` (con cada diferencia)
o `no_visible`. No cuentan como diferencia la puntuación, las mayúsculas, la
marca del inciso ni los acentos de las mayúsculas, igual que en el cotejo
literal.

Entre dos anclas, lo que la Cámara retocó sin reforma (puntuación, acentos,
notas «sic») no es un cambio de la ley: vale la lectura más reciente hacia
atrás. Las notas de reforma no van en el texto. Los transitorios de cada
decreto salen de la transcripción (`transitorios/`) y se cotejan igual.

```
Reforma CPEUM (DOF 1979-08-06): art. 107

DECRETO por el que se modifican las fracciones V y VI del artículo 107 …

Documento: cpeum
Tipo: reforma            (alta: el original; erratas: fe de erratas o aclaración)
Decreto: 90
Publicacion: 1979-08-06
Medio: DOF
Articulos-Modificados: 107
Transitorios: 090
Decreto-Fuente: https://www.diputados.gob.mx/LeyesBiblio/ref/dof/CPEUM_ref_090_06ago79_ima.pdf
Verificacion: reconstruido
Parrafos-Sin-Cotejar: 240
Transcripcion: ceyusa/cpeum-decretos@<sha>
```

Un commit `Verificacion: extraido` lleva en su lugar `Fuente`, `Fuente-Sha256`
y `Extractor` del ancla; uno cuyo decreto se leyó, `Decreto-Sha256`.
`Parrafos-Sin-Cotejar` cuenta los párrafos del texto completo en ese commit
que no vienen de un ancla ni están cotejados contra su decreto;
`Parrafos-Cotejo-Optico` y `Parrafos-Distintos-Del-Decreto`, cuando los hay,
los de esos niveles.

Cada commit deja además `indice.md` (títulos, capítulos y secciones con sus
artículos, como estaban en esa fecha), `metadata/articulos.json` y
`metadata/reformas.json` con la forma que publica `constitucion-extractor`
(las fechas de reforma de cada artículo salen de lo que cambió en cada
publicación, no de las notas), y un tag: `original` el de 1917 y
`decreto-NNN` el de cada decreto, con el número que le da la Cámara. El tag
es la dirección estable de una versión; el hash cambia si la cadena se
regenera.

La cadena empieza con un commit `Tipo: indice` que trae el README y la
licencia del repo (`lineas/cpeum/`, declarado en `lineas.cpeum.estructura`);
el texto original es el siguiente.

La compuerta: ningún artículo cambia en una publicación en la que ni la
transcripción ni las notas de la Cámara dicen que le pasó algo (el comando
sale con 1). El informe (`coherencia/cpeum-1917.json`) lleva, por
publicación, sus artículos y cuántos párrafos quedan sin cotejar (del texto
y de sus transitorios), las reformas que la transcripción omitió y los
decretos de la cronología que no trae. Medido el 2026-12-17: 297
publicaciones, 75 extraídas y 222 reconstruidas; la punta es idéntica al
ancla vigente y su índice coincide con los títulos y capítulos de la metadata
publicada. De los 129 escaneos, 529 párrafos no estaban letra por letra en su
lectura óptica y pasaron por el agente, dos veces los que el primer recorte
no dejó ver: 399 iguales, 65 distintos y 65 que el escaneo no deja leer. En
el peor commit (1960) quedan 18 párrafos sin cotejar, 12 con cotejo óptico y
17 distintos de su decreto, 47 entre los tres; al cierre de los noventa, 5, 2
y 0; desde 2006, ninguno. De los transitorios quedan 14 sin cotejar, 7 con
cotejo óptico y 17 distintos. La
transcripción omite reformas de 7 artículos (027, 073, 079, 088, 107, 108,
135).

### La publicación siguiente

La cadena desde 1917 se arma de una vez. Después, cada reforma llega por la
vigilancia semanal de `constitucion-extractor`, que la verifica contra el PDF
oficial y la deja en la rama `extraccion` del repo de datos: el texto con sus
notas, su PDF y su metadata, con el historial y los trailers de siempre
(`Tipo: reforma`, `correccion`, `metadatos`). `python -m historico siguiente
--repo <clon> --cronologia <cpeum.json>` convierte cada `Tipo: reforma` de esa
rama posterior a la última fuente de la línea en el commit siguiente de
`main`:

- entran, sin notas, solo los artículos que cambian entre el commit de la
  reforma y su padre en la extracción. Una corrección de lectura no es una
  publicación del DOF: se queda en la extracción hasta que la línea se rehaga;
- el decreto sale de la cronología (el de esa fecha con número mayor que el
  último de la línea). Si todavía no está, la reforma espera a la corrida
  siguiente;
- los transitorios se leen del PDF del decreto (`historico/transitorios.py`):
  un párrafo termina en el renglón que no llega al margen o donde el espacio
  es mayor que el interlineado. Si el PDF no deja ubicarlos sin duda (más de
  un título «Transitorios», ningún cierre), el commit sale sin ellos y lo
  dice: `Transitorios-Sin-Leer: 286`;
- `metadata/` gana la fecha en cada artículo tocado; `indice.md` no cambia.
  Una reforma que agrega o quita artículos, o cambia un título o capítulo, no
  se proyecta: la línea se rehace entera con `linea`.

El commit lleva `Verificacion: extraido` y la `Fuente`, `Fuente-Sha256` y
`Extractor` del commit de la extracción; no lleva `Transcripcion`.
`--comprobar <base> <cabeza>` rehace esos commits desde la extracción y exige
los mismos mensajes y el mismo árbol: es la validación del PR, que así no
puede traer nada que no salga de la extracción. `--etiquetar` pone el tag
`decreto-NNN` a cada reforma que no lo tenga.

Medido el 2026-12-18: proyectar la reforma del 2026-10-07 sobre la cadena en
el decreto 284 da el mismo árbol que el commit del decreto 285 de la cadena,
transitorios incluidos. El lector de transitorios da los mismos párrafos que
la cadena en 138 de los 162 decretos con texto (de 1993 a 2026); 8 no los
ubica (traen dos títulos «Transitorios») y en los demás difiere una tabla, un
párrafo partido de más o de menos en las páginas a tres columnas de los
noventa, o una palabra en que la transcripción se aparta del decreto.

## Commits de datos

```
Versión LFT (DOF 2012-11-30)

Documento: lft
Tipo: version
Publicacion: 2012-11-30
Publicacion-Origen: portada
Medio: DOF
Articulos-Adicionados: …
Articulos-Modificados: …
Articulos-Retirados: …
Fuente: https://web.archive.org/web/<captura>id_/<url original>
Fuente-Sha256: …
Extractor: OpenCodice/fiscal-extractor@<sha>
Configuracion: <huella de lo declarado en documentos.json>
```

En una versión que sale de Common Crawl, `Fuente` es la dirección de su
registro con el rango de bytes que ocupa:
`https://data.commoncrawl.org/<archivo>#bytes=<desde>-<hasta>`. El registro
es la respuesta del servidor comprimida; `Fuente-Sha256` es el del PDF que
trae dentro.

Los commits van firmados como «OpenCodice», con una identidad fija, para
que regenerar una rama con las mismas capturas y el mismo extractor dé los
mismos hashes. Las listas de artículos salen del diff contra la versión anterior (la primera
versión no las lleva). `Articulos-Modificados` incluye los cambios de solo
notas.

## Para probar en local

`python -m pytest` con el `.venv` de cualquiera de los extractores. Las
cadenas necesitan los clones de ambos extractores junto a este repo, cada uno
con su `.venv`. Git: directo en `main`, commits en español, sin coautoría de
asistentes.

## Historia de cada ley federal

`python -m historico federales --historico <clon de historico> --extraccion
<clon de leyes-federales> --out <repo>` arma, sin extraer nada, la historia de
cada ley federal (`historico/federal.py`): una cadena de commits por ley, sin
rama, con un tag `{ley}/{fecha}` por versión cuyo padre es la versión
anterior. `main` de `leyes-federales` no cambia, y regenerar una ley no mueve
las demás.

De cada ley entran las versiones archivadas anteriores a la versión con que
se dio de alta (`Verificacion: archivado`) y después su alta y sus reformas
de la extracción vigente, cada una con el texto y la fuente de su última
corrección (`Verificacion: extraido`, y `Extraccion`: el commit de `main` del
que sale). El texto es byte a byte el del extractor, con sus notas. Reglas:

- una versión es un PDF: dos seguidas con el mismo `Fuente-Sha256` son una
  sola, y queda la extraída;
- el primer commit de una ley no es su alta sino la versión más antigua que
  se tiene (`Tipo: version`), y dice cuántas reformas traía ya
  (`Reformas-Anteriores`, de `metadata/{ley}/reformas.json`);
- una versión lleva una línea `Publicacion` por cada fecha de reforma que
  trae de más sobre la anterior: más de una dice que no hay copia de las
  versiones intermedias.

Todo se comprueba con git y nada más: `python -m historico federales
--comprobar <clon de leyes-federales>` exige que los tags de cada ley sean
una sola cadena en orden de fecha, que ninguna versión repita el PDF de la
anterior, que sus publicaciones y sus listas de artículos sean las de
`reformas.json` y las de su diff, que el árbol de cada versión extraída sea
el del commit de `main` que nombra, y que la última versión de cada ley sea
su texto vigente. A mano: `git diff lft/2026-05-14 main -- lft` no da nada.

Medido el 2026-12-21: 1,792 versiones de 325 leyes (1,464 archivadas y 328
extraídas), 227 leyes con más de una versión, 239 versiones que acumulan más
de una publicación, y ninguna falla. Regenerar da los mismos hashes. En las
224 uniones entre lo archivado y lo extraído el diff mezcla la reforma con
las diferencias entre dos versiones del extractor (mediana: 3 artículos).
Los tags están publicados en `OpenCodice/leyes-federales` desde el 2026-12-21
(GitHub rechaza un push con todos a la vez: van en lotes de 100). Todavía no
los usa ningún flujo: una reforma nueva no agrega su tag sola.
