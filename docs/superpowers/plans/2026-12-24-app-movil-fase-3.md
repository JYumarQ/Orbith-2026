# App móvil, fase 3: Informes RRHH, documentos del trabajador y descargas

**Objetivo:** ver en `/movil/` los siete Informes RRHH, sacar los documentos de un trabajador y descargar desde el teléfono lo mismo que
en el PC, con cada descarga apuntada en Auditoría. **Diseño:** `../specs/2026-12-23-app-movil-consulta-design.md` (apartados 4, 5, 6 y 8).
**Aspecto:** `../specs/maqueta-app-movil.html`. **Método:** Native, como las fases 1 y 2.

**Reglas:** solo consulta; no se recalcula nada, se llama a las vistas y funciones del PC; los documentos salen iguales que en el PC; solo
tema claro; 14 px y 44 px como mínimo; 30 por página; cada prueba se ve fallar antes de escribir el código; sin commit hasta que el
usuario lo autorice. Una sola migración (`auditoria/0008`), que se aplica en local nada más crearla.

| Tarea | Qué entrega | Prueba que la cierra |
|---|---|---|
| 1. Base de las descargas | `movil/descargas.py`: todas bajo `/movil/descargar/…` y por GET; hoja «Descargar» con el aviso; acción «Descarga desde el teléfono» (`DTE`) con su insignia en Auditoría | se apunta una vez si el archivo salió y ninguna si falló; no suma Ranking ni Guía; una sesión sin marca de teléfono no descarga |
| 2. Descargas de la fase 2 | Excel del Resumen, de los Anexos 17, 17.1, 17 + 17.1 y 17.2, y de las listas de Inicio, Resumen, Anexos y Cierres | mismo contenido que el Excel del PC; con una subunidad elegida nunca sale la empresa entera |
| 3. Histórico y movimientos | en la ficha: PDF del histórico y Word de cada movimiento, alta o baja | mismo contenido que en el PC; persona de otra unidad, rechazada |
| 4. Contrato y modificación | pantalla corta con lo que pide el Word; queda en la sesión y se descarga por GET | mismo documento que el PC con los mismos datos; modificación sin motivo, avisa; no cambia ningún contrato |
| 5. Informes: menú y los dos primeros | rejilla de los siete, Consolidado y Trabajadores por UEB, con la lista de cada cifra | mismas cifras que el PC, hoy y con cierre |
| 6. Puestos Clave y Registro Diario | tipo de familia y «Por unidad / Todo junto»; el plan mensual se ve pero no se edita | igual; con una, varias y ninguna unidad |
| 7. Misiones y Contratos determinados | por unidad y por motivo, con los vencimientos; Días e Importe se ven pero no se editan | igual |
| 8. Altas y Bajas | gráfico de seis meses, resumen, listas y su propio selector de mes | gráfico y listas dan lo mismo en cada mes |
| 9. Repaso | teléfono contra PC con los datos locales, los tres roles, pantallas a 360 px y todas las pruebas | 0 cifras y 0 documentos distintos |

**Archivos del PC que se tocan, sin cambiar lo que enseñan**
- `informes/views.py`: de las cinco ventanas de detalle se saca la función que devuelve sus filas, para usarla en los dos sitios.
- `informes/altas_bajas.py`: `FilaMovimiento` gana `aspirante_id`, para abrir la ficha desde la lista.
- `ranking/middleware.py`: no cuenta las descargas hechas con sesión de teléfono. Hoy cuenta cualquier archivo que salga de Orbith.
- `auditoria/`: acción nueva, su insignia y el módulo «Teléfono» en los filtros.

## Casos que vigilar (cada uno con su prueba)
1. **Subunidad sola en un Anexo.** El Excel del PC solo entiende unidades principales. Si recibe una subunidad, la ignora y saca **todas** las
   del usuario. El teléfono le pasará su unidad principal, y la hoja dirá «Incluye toda la unidad …».
2. **El archivo falla al crearse.** Sale «No se pudo crear el archivo» con el aspecto de la app, sin texto interno y sin apuntarlo.
3. **Mes sin cierre o informe vacío.** La pantalla lo dice y el archivo sale con ceros, como en el PC.
4. **Fotografía de un cierre con alguien ya borrado.** La persona sale en la lista, pero sin enlace a la ficha.
5. **Dos descargas seguidas** de contratos distintos: cada una sale con sus datos, no con los de la otra.

## Lo que se apunta en Auditoría
Quién, cuándo, documento, formato, mes y unidades. En los documentos de una persona, también su nombre, enlazado a ella. No se guarda el
contenido del archivo ni el carné.

## Decisiones para confirmar
1. **Contrato y modificación.** Arriba, lo imprescindible: documento, quién firma, fecha y el motivo si es una modificación. El resto (jornada,
   horario, resolución, sistema de pago, municipio…) va plegado en «Más datos», ya relleno con lo mismo que propone el PC.
2. **Aviso de datos personales.** Sale en Misiones, Contratos determinados, Altas y Bajas, Anexo 17.2, listas de personas y documentos del
   trabajador. No sale en Consolidado, Trabajadores por UEB, Puestos Clave, Registro Diario, Resumen ni Anexos 17 y 17.1, que solo llevan
   cantidades. En la maqueta también salía en Puestos Clave y Registro Diario. Auditoría apunta todas, con aviso o sin él.
3. **Mes de Altas y Bajas.** Tiene su propio selector, como en el PC, y abre en el mes anterior. No usa el mes elegido en los demás informes,
   porque aquel elige un cierre y este el mes de los movimientos.
4. **Sin archivo donde el PC no lo tiene.** Las listas que se abren desde una cifra de los Informes RRHH y el cierre completo no tienen Excel
   en el PC, así que tampoco en el teléfono.
5. **Histórico en PDF.** Sale con los cambios externos incluidos, que es como se ve en la ficha y como viene marcado en el PC.
