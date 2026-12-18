# Constitución Política de los Estados Unidos Mexicanos

El texto de la Constitución después de cada publicación del Diario Oficial de
la Federación (DOF), desde el 5 de febrero de 1917: un commit por publicación
y un archivo por artículo. El historial de git es la historia de la
Constitución.

## Qué hay en cada commit

```
articulos/001.md … 136.md    el texto de cada artículo en esa fecha
transitorios/NNN.md          los transitorios del decreto NNN
indice.md                    títulos, capítulos y secciones, con sus artículos
metadata/articulos.json      artículo → título, capítulo y fechas en que cambió
metadata/reformas.json       fecha del DOF → artículos que cambiaron
```

El texto va sin las notas editoriales de la Cámara de Diputados («Párrafo
reformado DOF…»): qué cambió y cuándo lo dice el historial.

## Cómo leer la historia

```sh
git log --oneline                       # todas las publicaciones, de hoy a 1917
git log -- articulos/027.md             # las reformas del artículo 27
git show decreto-258                    # qué cambió el decreto 258
git show original:articulos/003.md      # el artículo 3o. como se promulgó
git diff decreto-100 decreto-200 -- articulos/
git blame articulos/004.md              # qué publicación trajo cada párrafo
```

- El commit del texto original lleva el tag `original`; el de cada decreto de
  reforma, `decreto-NNN`, con el número que le da la Cámara de Diputados en su
  cronología. El tag es la dirección estable de una versión.
- La fecha de cada commit es la de su publicación en el DOF. Git no admite
  fechas anteriores a 1970: esos commits llevan el 2 de enero de 1970 y su
  fecha real está en `Publicacion`.

Cada commit dice, en renglones `Clave: valor` al final de su mensaje
(`git log --format=%B`, `git interpret-trailers --parse`):

| Clave | Qué dice |
|---|---|
| `Tipo` | `alta` (el texto original), `reforma` (un decreto) o `erratas` (fe de erratas o aclaración) |
| `Decreto` | número del decreto en la cronología de la Cámara |
| `Publicacion` | fecha del DOF |
| `Articulos-Adicionados`, `-Modificados`, `-Derogados` | los artículos que cambian, por su archivo |
| `Transitorios` | los archivos de `transitorios/` que trae |
| `Decreto-Fuente`, `Decreto-Sha256` | el PDF del decreto en el sitio de la Cámara y su huella |
| `Verificacion` | `extraido` o `reconstruido` (ver abajo) |
| `Fuente`, `Fuente-Sha256`, `Extractor` | en un commit extraído: el PDF del texto consolidado, su huella y el código que lo leyó |
| `Parrafos-Sin-Cotejar`, `Parrafos-Cotejo-Optico`, `Parrafos-Distintos-Del-Decreto` | en un commit reconstruido: cuántos párrafos de todo el texto no están confirmados contra su decreto |
| `Transcripcion` | la transcripción de la que sale la estructura de ese commit |

## De dónde sale cada versión

- **`Verificacion: extraido`**. El texto de ese día se leyó del PDF
  consolidado que publica la Cámara de Diputados (existen desde 2006) y se
  comparó contra él.
- **`Verificacion: reconstruido`**. No hay PDF consolidado de esa fecha. El
  texto se armó aplicando cada decreto, en orden, con la transcripción pública
  [`ceyusa/cpeum-decretos`](https://github.com/ceyusa/cpeum-decretos), y cada
  párrafo se cotejó contra el PDF o el escaneo del decreto que lo publicó. Un
  párrafo que llega sin cambios a una versión extraída lleva la redacción
  oficial. Los contadores del commit dicen cuántos párrafos del texto completo
  en esa fecha quedan sin cotejar letra por letra, cuántos solo por lectura
  óptica del escaneo y cuántos difieren de lo impreso.

El método completo y sus mediciones están en
[`historico-extractor`](https://github.com/OpenCodice/historico-extractor).
Si se corrige un error de una versión reconstruida, el historial se rehace y
los hashes cambian; los tags no.

## Cómo se mantiene al día

Cada semana un proceso automático revisa el PDF vigente de la Cámara de
Diputados. Una reforma nueva se lee, se compara párrafo por párrafo contra el
PDF y queda en la rama `extraccion` (el texto con sus notas, el PDF y su
metadata); de ahí sale su commit en `main`, con los transitorios leídos del
decreto. Nada se edita a mano. El código está en
[`constitucion-extractor`](https://github.com/OpenCodice/constitucion-extractor)
y la bitácora de cada cambio, con su proceso legislativo, en
[constitucion.app](https://constitucion.app/bitacora/).

## Fuente

Diario Oficial de la Federación y H. Cámara de Diputados del H. Congreso de la
Unión. Este repositorio es una reproducción para consulta y seguimiento de
cambios; el texto oficial es el publicado en el DOF.

## Licencia

[CC0 1.0](LICENSE): dominio público. Los textos legislativos no son objeto de
derechos de autor (Ley Federal del Derecho de Autor, artículo 14, fracción
VIII); con CC0, la compilación, la metadata y el historial también se pueden
usar, copiar y redistribuir sin restricciones ni atribución.
