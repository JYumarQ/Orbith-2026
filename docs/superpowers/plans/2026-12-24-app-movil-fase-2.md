# App móvil, fase 2: Plantilla, Resumen, Anexos y Cierres

**Objetivo:** consultar en `/movil/` la plantilla hasta la persona, el Resumen, los Anexos 17, 17.1 y 17.2 y los Cierres, con las
mismas cifras que en el PC. **Diseño:** `../specs/2026-12-23-app-movil-consulta-design.md`. **Aspecto:** `../specs/maqueta-app-movil.html`.

**Reglas:** solo consulta (ninguna ruta guarda datos de RRHH); no se recalcula nada, se llama a lo que usa el PC; solo tema claro;
14 px y 44 px como mínimo; 30 por página; sin commit hasta que el usuario lo autorice. Las descargas son de la fase 3.

| Tarea | Qué entrega | Prueba que la cierra |
|---|---|---|
| 1. Cifras comunes | `informes_anexo/cifras.py::describir_cifra_de_anexo`, `informes_anexo/views.py::cifra_del_resumen` y `cierres/cifras.py::por_departamento`, sacadas de las vistas del PC | las pruebas del PC que ya existen, sin tocarlas |
| 2. Mes | hoja «Mes», `movil:mes` (POST) y `CLAVE_MES`; solo en pantallas que admiten cierres (Resumen) | mes inexistente se ignora; se borra al salir |
| 3. Plantilla | unidad → subunidades o departamentos → cargos → ocupantes → ficha | las sumas coinciden en cada nivel; unidad ajena, 404 |
| 4. Resumen | Administrador y Observador; categoría, unidades, grupos, fuera de plantilla y la lista de cada cifra | mismas cifras que `/informes-anexo/resumen/`, hoy y con cierre |
| 5. Anexos | 17, 17.1 y 17.2 por unidad, y la lista de cada cifra | mismas cifras que el PC para los tres roles |
| 6. Cierres | Administrador y Moderador; meses, unidades, fotografía y lista de cada cifra | mismas cifras que el PC; unidad ajena, 404 |
| 7. Enlaces del Inicio | tocar un planeta o una unidad lleva a su plantilla | enlace correcto |

## Decisiones tomadas por Claude (24-12-2026, para confirmar)
1. **Unidades en los Anexos.** El PC solo deja elegir unidades principales; el teléfono también subunidades. Si se elige una subunidad
   sola, sale su unidad principal contando solo lo de esa subunidad, y lo dice.
2. **Cargos inactivos.** No suman, igual que en el Dashboard. Solo salen si alguien trabaja en ellos, en un apartado propio.
3. **Cierres por mes.** La lista dice cuántas unidades cerraron. Al abrir un mes, un aviso nombra las que faltan (con la regla del PC).
4. **Filtros de cargo del Anexo 17** (búsqueda, categoría y rol): no están en la maqueta, así que no salen.
