# App móvil, fase 4: Informe Inteligente

**Objetivo:** abrir, crear, guardar, compartir y descargar Informes Inteligentes desde `/movil/`, con el mismo resultado que en el PC.
**Diseño:** `../specs/2026-12-23-app-movil-consulta-design.md` (apartados 4, 5, 6 y 8). **Aspecto:** `../specs/maqueta-app-movil.html`.
**Método:** Native, como las fases 1 a 3.

**Reglas:** no se recalcula nada, se llama a `informe_inteligente/motor.py`; los documentos salen iguales que en el PC; solo tema claro; 14 px y
44 px como mínimo; 30 por página; cada prueba se ve fallar antes de escribir el código; sin commit hasta que el usuario lo autorice.
Sin tablas ni migraciones nuevas. No suma puntos del Ranking ni de la Guía, ni cambia «el último informe» que recuerda el PC.

**Lo único que se escribe:** informes propios (`InformePersonalizado`, `InformeFavorito`) y el aviso al compartir (`Notificacion`), además
del registro en Auditoría. Ningún dato de RRHH.

| Tarea | Qué entrega | Prueba que la cierra |
|---|---|---|
| 1. Funciones comunes | en `informe_inteligente/views.py` se separa «leer el formulario» de «calcular, exportar, guardar y compartir» | las pruebas actuales del módulo siguen en verde sin tocarlas |
| 2. Entrada | apartado «Informe Inteligente» en el menú y pantalla con Crear, Mis favoritos, Compartidos conmigo y las seis plantillas rápidas | cada rol ve solo lo suyo; un informe ajeno no compartido, «Esa página no existe» |
| 3. Resultado | total, tarjetas, un gráfico por cada desglose, desglose cruzado, filas que se abren y enlace a la ficha | mismas cifras, columnas, orden y filas que el PC, hoy y con un mes cerrado |
| 4. Descargas | PDF, Word y Excel por GET, con aviso y registro en Auditoría | mismo contenido que el PC, sin guardar, guardado y de plantilla |
| 5. Asistente, pasos 1 y 2 | sobre qué (cinco fuentes), unidades y mes; datos que se ven, con buscador, «los más usados» y el orden en que se marcan | la configuración que resulta es idéntica a la del PC |
| 6. Asistente, paso 3 | filtros con todas las condiciones del PC, según el tipo de dato, y uno o varios valores con buscador | cada condición da el mismo total que en el PC; un filtro incompleto avisa y no se añade |
| 7. Asistente, paso 4 | «Agrupar el resumen por», «Cifras del resumen» y «Más opciones» plegado (orden y desglose cruzado) | igual |
| 8. Guardar y compartir | hojas para guardar en favoritos y para compartir con varias personas, con buscador de usuarios | sale en el PC; el destinatario recibe el mismo aviso; no se escribe ninguna otra tabla |
| 9. Repaso | teléfono contra PC con los datos locales, los tres roles, pantallas a 360 px y todas las pruebas | 0 cifras y 0 documentos distintos |

## Cómo queda por dentro
- **Archivos nuevos:** `movil/inteligente.py` (borrador y permisos), `movil/vistas_inteligente.py`, `movil/tests_inteligente.py` y
  `templates/movil/inteligente/`. Se amplían `movil/urls.py`, `armazon.py`, `descargas.py`, `movil.css` y `movil.js`.
- **El borrador** (fuente, configuración, mes, nombre y número si está guardado) vive en la sesión y se envía por POST. Así un nombre o un
  carné escrito en un filtro nunca queda en la dirección. Cada paso es una página, para que el botón Atrás retroceda un paso.
- **La configuración tiene la misma forma que en el PC.** La unidad va como filtro `unidad_organizativa` / `en_lista`, igual que en el PC.
- **Funciones comunes** en `informe_inteligente/views.py`, que usan los dos sitios:
  - `preparar_datos(usuario, modelo_raiz, configuracion, periodo=None)`: lo que hoy hace `_preparar_datos_informe` tras leer el formulario.
  - `documento(usuario, datos, formato, modo='completo', nombre='', descripcion='')`: la respuesta en `pdf`, `word` o `excel`.
  - `guardar_informe(usuario, nombre, modelo_raiz, configuracion, descripcion='', informe=None)`: crea uno o actualiza el propio.
  - `compartir_informe(usuario, informe, ids)`: envía los avisos y devuelve cuántos.
- **Valores de los filtros bajo demanda.** El PC manda todas las listas de golpe (unos 80 KB: 503 cargos, 183 departamentos, 167 municipios).
  El teléfono pide solo la del dato elegido.

## Casos que vigilar (cada uno con su prueba)
1. **Mes cerrado que no guarda un dato.** El informe dice qué datos no existen en ese mes y ofrece volver a la información actual. Bajas,
   Aspirantes y Movimientos no tienen meses cerrados: ahí no sale el botón del mes.
2. **Fuentes sin unidad.** Aspirantes y Movimientos no se filtran por unidad en el PC, así que tampoco sale ese botón. Se mantiene el alcance de
   hoy: un moderador ve toda la bolsa de Aspirantes, y los movimientos que salen de sus unidades o llegan a ellas.
3. **Informe guardado con un dato o un filtro que ya no vale.** Aviso claro con «Cambiar datos o filtros», nunca un error 500.
4. **Compartido con unidades que no son de quien lo abre.** Sale en cero, como en el PC, pero explica el motivo y permite cambiar las unidades.
5. **Informe muy grande.** Con más de 500 filas, el PDF y el Word ofrecen «Primeras 500 filas» o «Solo el resumen»; el Excel sale completo. Si
   las columnas no caben, también avisa. Son las mismas reglas del PC.
6. **Informe compartido que su dueño borró:** no sale en la lista.

## Decisiones para confirmar
1. **Unidades y mes.** Un informe nuevo empieza con las unidades y el mes que tengas elegidos en la app. Uno guardado, compartido o de plantilla
   abre con las unidades que lleva guardadas y la información actual, para que dé lo mismo que en el PC. Ahí se pueden cambiar sin tocar el
   informe guardado ni la elección del resto de la app.
2. **Guardar un favorito que ya existe.** Si es tuyo, se podrá elegir entre «Guardar los cambios» y «Guardar como nuevo», para no acabar con copias
   repetidas. Cambiarle solo el nombre y eliminarlo se quedan en el PC.
3. **Gráfico de evolución por meses.** No va en el teléfono: no estaba en la maqueta y el panel se usa mejor en una pantalla ancha.
4. **Texto de los filtros en los documentos (fallo del PC).** Los PDF, Word y Excel enseñan ocho condiciones con su nombre interno: «Unidad
   Organizativa **en_lista** Nuevitas» o «Fecha de Alta **entre_fechas** {'desde': '2026-01-01'…}». Propuesta: escribir «es alguno de Nuevitas» y
   «entre 01/01/2026 y 30/06/2026», en el PC y en el teléfono. Solo cambia esa línea; las cifras y las tablas no se tocan.
5. **Compartidos conmigo.** Salen los de los últimos 60 días, porque Orbith borra los avisos más antiguos y el aviso es también el permiso.
   La pantalla lo dirá y recordará que se pueden guardar en favoritos para conservarlos.
