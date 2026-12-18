# Leyes federales de México

El texto de cada ley federal vigente después de cada publicación del Diario
Oficial de la Federación (DOF) de la que se conserva su texto: un commit por
versión de cada ley y un archivo por artículo. El historial de git de la
carpeta de una ley es la historia de esa ley.

## Qué hay

```
{ley}/001.md …                 el texto de cada artículo (lft/, lgs/, cff/ …)
metadata/{ley}/articulos.json  artículo → fechas en que cambió, según sus notas
metadata/{ley}/reformas.json   fecha del DOF → artículos que cambiaron
fuentes.json                   el registro: clave, nombre y PDF oficial de cada ley
```

El texto conserva las notas editoriales de la Cámara de Diputados («Párrafo
reformado DOF…»): la historia aquí no está completa, y las notas dicen lo que
pasó antes de la primera versión que se conserva.

## Cómo leer la historia

```sh
git log --oneline -- lft/               # las versiones de la Ley Federal del Trabajo
git show lft/2012-11-30                 # qué cambió esa reforma
git show lft/2012-11-30:lft/047.md      # el artículo 47 ese día
git diff lft/2012-11-30 lft/2019-05-01 -- lft/
```

Cada versión tiene un tag `{ley}/{fecha}`. Los hashes cambian si la cadena se
regenera; los tags no.

## Qué dice cada commit

```
Reforma LFT (DOF 2012-11-30): 363 artículos

Documento: lft
Tipo: reforma
Publicacion: 2012-11-30
Medio: DOF
Articulos-Modificados: 002, 003, …
Verificacion: archivado
Fuente: https://web.archive.org/web/…/LFT.pdf
Fuente-Sha256: …
Extractor: OpenCodice/fiscal-extractor@…
```

- `Tipo`: `alta` (la primera versión que se conserva de la ley, no su
  promulgación), `reforma` o `retiro`.
- `Verificacion: extraido`: el texto salió del PDF vigente de la Cámara y lo
  verificó la vigilancia. `archivado`: salió de una copia del PDF que guardó
  el Internet Archive; lo leyó el mismo extractor, sin esa verificación.
- La fecha del commit es la de la publicación (1970-01-02 si es anterior a
  1970); la fecha del cambio es `Publicacion`.
- Entre dos versiones puede haber reformas de las que no se conserva copia:
  el commit trae entonces el cambio acumulado, con una línea `Publicacion`
  por cada fecha que anotan las notas.

Lo que produce el extractor del PDF vigente (con sus correcciones de lectura)
está en la rama `extraccion`.
