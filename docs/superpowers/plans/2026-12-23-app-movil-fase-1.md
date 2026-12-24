# App móvil, fase 1: plan de implementación

> **Para quien lo ejecute:** SUB-SKILL OBLIGATORIA: superpowers:subagent-driven-development o superpowers:executing-plans, tarea a tarea. Los pasos usan casillas (`- [ ]`).

**Objetivo:** que cualquier cuenta activa entre en `/movil/` desde el teléfono, vea el Inicio, busque a una persona y abra su ficha, sin poder salir de la parte de consulta. Además, cerrar en el PC el hueco del histórico.

**Arquitectura:** aplicación Django nueva `movil` con plantillas y estilos propios. No recalcula nada: usa las funciones del PC (`dashboard/filtros.py`, `dashboard/ventanas.py`, `contratos/views.py`). La sesión abierta desde `/movil/entrar/` lleva una marca, y un middleware solo le deja abrir una lista cerrada de direcciones.

**Tecnología:** Django 5.2, PostgreSQL, HTML con SVG, CSS y JavaScript propios. Sin librerías nuevas, sin Bootstrap ni ApexCharts en el teléfono.

**Diseño:** `docs/superpowers/specs/2026-12-23-app-movil-consulta-design.md`. **Aspecto:** `docs/superpowers/specs/maqueta-app-movil.html`.

## Reglas para todas las tareas

- Textos, variables y comentarios en español. Comentarios de plantilla de varias líneas con `{% comment %}`.
- Ningún carné, nombre ni texto buscado en la dirección. En las direcciones solo van números internos.
- Ninguna vista de `/movil/` escribe datos de RRHH. En esta fase solo se escribe en la sesión.
- Texto mínimo de 14 px, zonas de toque de 44 px, sin desplazamiento horizontal a 360 px. Solo tema claro.
- Sin sondeos, sin tablas nuevas y sin migraciones en esta fase.
- Un botón que todavía no lleva a ninguna parte no se enseña.
- Pruebas: `S='C:\Users\JUANYU~1\AppData\Local\Temp\claude\s\635262847236\scratchpad'; PYTHONPATH="$S;." ./.venv/Scripts/python.exe manage.py test <módulo> --settings=ajustes_test_carnet --noinput`
- **No se hace commit en cada tarea.** El usuario lo autoriza al final. Nunca entra `Orbith_Guia_Examen.docx`.
- Solo cuentas ClaudeAdmin y ClaudeObservador. Al Moderador se le prueba con las pruebas automáticas, que usan una base aparte.

## Decisiones tomadas al leer el código (cambian un poco la maqueta)

1. **El Inicio no lleva botón de mes.** El Dashboard del PC solo tiene información actual. El botón llega en la fase 2, con las pantallas que sí leen meses cerrados.
2. **El menú solo enseña lo ya construido:** Inicio, Plantilla (lista de unidades) y Mi perfil. La fila de cuatro accesos aparece en la fase 2.
3. **Lo buscado no usa el filtro de unidades:** busca en todo lo que la cuenta puede ver, para que un filtro olvidado no esconda a nadie.
4. **El PDF del histórico llega en la fase 3**, con el aviso y el registro en Auditoría.
5. **Las «8 mayores» son unidades principales con sus subunidades sumadas**, porque una principal no tiene cargos propios.

## Revisar con cuidado

1. Cuenta sin unidades: Inicio y Buscador dicen «Tu cuenta no tiene unidades asignadas», nunca enseñan toda la empresa.
2. Unidad con 0 plazas aprobadas: 0 %, sin división por cero. Unidad sobregirada (más cubiertas que aprobadas): se escribe el porcentaje real y el dibujo se queda lleno.
3. Persona con varias bajas o recontratada: sale una sola vez en el buscador, como activa si tiene contrato.
4. Contrato o baja sin fecha, sin cargo o sin departamento: la ficha pone «Sin fecha» o «—» y no da error 500.
5. Volver atrás desde una ficha a la búsqueda: siguen los mismos resultados, sin el aviso de reenviar formulario.

## Archivos

| Archivo | Para qué |
|---|---|
| `contratos/permisos.py` (cambia) | `puede_ver_persona(usuario, aspirante_id)`: única regla de quién ve a quién |
| `contratos/views.py`, `modal_historico_include.html` (cambian) | Aplicar la regla y explicar el rechazo |
| `movil/apps.py`, `movil/urls.py`, `movil/views.py` | La aplicación, sus rutas y sus pantallas |
| `movil/sesion.py`, `movil/middleware.py` | Marca de teléfono, unidades elegidas y lista cerrada |
| `movil/inicio.py`, `movil/busqueda.py`, `movil/ficha.py` | Datos de cada pantalla, sin HTML |
| `movil/dibujo.py`, `movil/templatetags/movil.py` | Geometría de anillo, planetas y dona; iconos |
| `dashboard/cifras.py` | Cálculos que salen de `DashboardView` para compartirlos |
| `templates/movil/*.html`, `static/css/movil.css`, `static/js/movil.js` | Aspecto, copiado de la maqueta |
| `movil/tests.py` | Todas las pruebas de la app |
| `core/settings.py`, `core/urls.py`, `core/context_processors.py`, `usuarios/middleware.py`, `despliegue/armar_paquete.sh` (cambian) | Enganches |

---

### Tarea 1: quién puede ver a una persona (arreglo en el PC)

**Archivos:** cambian `contratos/permisos.py`, `contratos/views.py`, `templates/pages/contrato/partials/modal_historico_include.html`. Prueba: `contratos/tests_ver_persona.py`.

**Entrega:** `puede_ver_persona(usuario, aspirante_id: int) -> bool`.

Regla, en este orden:
1. Quien ve toda la empresa (`usuarios.alcance.ve_toda_la_empresa`): sí.
2. La persona tiene algún `CAlta` o `CBaja` cuyo cargo está en `strorganizativa.permisos.unidades_visibles(usuario)`, o algún `TMovimiento` (por `aspirante_id` o por `contrato__aspirante_id`) con `unidad_nueva_fk` o `unidad_anterior_fk` en ellas: sí. Se usa esa función porque ya cuenta las subunidades y el permiso «Gestor de plantilla completo».
3. La persona no tiene ningún contrato, baja ni movimiento (un aspirante): sí, no hay nada que proteger.
4. En otro caso: no.

- [ ] **Paso 1: pruebas que fallan.** Moderador de la unidad A y personas inventadas:

```python
def test_activa_en_su_unidad_se_ve(self): ...            # 200 y con datos
def test_activa_en_otra_unidad_no_se_ve(self):
    r = self.client.get(reverse('historico_trabajador', args=[self.de_b.pk]))
    self.assertEqual(r.status_code, 403)
    self.assertEqual(r.json()['mensaje'], 'Esta persona no pertenece ni perteneció a tus unidades.')
    self.assertNotIn('data', r.json())
def test_estuvo_en_su_unidad_por_movimiento_se_ve_completa(self): ...  # 200 y salen también sus etapas en B
def test_baja_de_su_unidad_se_ve(self): ...
def test_baja_de_otra_unidad_no_se_ve(self): ...         # 403
def test_subunidad_de_su_principal_se_ve(self): ...
def test_permiso_gestor_completo_ve_a_todos(self): ...
def test_administrador_y_observador_con_todas_ven_a_todos(self): ...
def test_moderador_sin_unidades_no_ve_a_nadie(self): ...
def test_aspirante_sin_contratos_no_da_403(self): ...
def test_pdf_sigue_la_misma_regla(self): ...             # exportar_historico_pdf: 403
```

- [ ] **Paso 2:** ejecutar `contratos.tests_ver_persona`. Deben fallar por no existir la regla.
- [ ] **Paso 3:** escribir `puede_ver_persona` con `exists()`, sin cargar filas. Un solo `Q` para los movimientos.
- [ ] **Paso 4:** aplicarla al principio de `historico_trabajador` (`JsonResponse({'mensaje': …}, status=403)`) y de `ExportarHistoricoPDFView.get` (`PermissionDenied`), antes de leer nada de la persona.
- [ ] **Paso 5:** en el modal, con respuesta 403 se enseña ese mensaje en la tabla y «---» en nombre, carné y expediente. El resto de errores sigue igual.
- [ ] **Paso 6 (aprobado por el usuario):** la misma regla en `movimiento_detalle_readonly`, `ModeloMovimientoDocxView` y `ExportarContratoWordView`, con el aspirante del registro ya encontrado. Una prueba de rechazo y otra de acceso por cada una.
- [ ] **Paso 7:** ejecutar `contratos bolsa cierres informes informes_anexo strorganizativa solicitudes`. Todo en verde.

### Tarea 1b: «Ver datos» en el PC (añadida el 23-12-2026)

**Archivos:** crea `contratos/datos_persona.py`, `templates/pages/contrato/partials/ver_datos.html`, `contratos/tests_ver_datos.py`. Cambia `contratos/views.py`, `contratos/urls.py`, `templates/pages/contrato/list_contrato.html`, `templates/pages/aspirante/list_aspir.html`.

**Por qué:** los datos personales y los del contrato solo se veían en los formularios de edición. El Observador no podía abrirlos y los demás tenían que entrar en «Editar» para mirar.

**Usa:** `puede_ver_persona` (tarea 1).

**Entrega:** `datos_de_persona(aspirante) -> dict` con `personales` y `contrato`: listas de bloques `(titulo, [(rotulo, valor)])` ya en texto; lo vacío sale como «—». La usan esta ventana y la ficha del teléfono (tarea 6). Ruta `ver_datos_persona` (`contrato/ver-datos/<int:aspirante_id>/`), solo GET.

- Activo: su `CAlta` más reciente. De baja: su `CBaja` más reciente, con fecha y causa. Aspirante: solo la pestaña de datos personales.
- Botón con icono de ojo en Contratos, Bajas y Aspirantes, activo para los tres roles al seleccionar una fila.
- No lleva formulario: es texto. Persona ajena: 403 con el mismo mensaje que el histórico.

- [ ] **Paso 1: pruebas que fallan**

```python
def test_observador_ve_datos_personales_y_contrato(self): ...   # 200, dirección, teléfonos, cargo, salario
def test_no_lleva_formulario(self): ...                         # ni <form ni name=
def test_persona_ajena_403(self): ...
def test_baja_ensena_fecha_y_causa(self): ...
def test_aspirante_solo_datos_personales(self): ...
def test_vacios_salen_como_raya(self): ...                      # nunca «None»
def test_post_no_se_permite(self): ...                          # 405
def test_boton_activo_para_el_observador(self): ...             # en Contratos, Bajas y Aspirantes
```

- [ ] **Paso 2:** ejecutar. Fallan.
- [ ] **Paso 3:** implementar, ejecutar `contratos bolsa` y mirarlo en el navegador con ClaudeObservador.

### Tarea 2: entrar, sesión de teléfono y armazón

**Archivos:** crea `movil/` (`apps.py`, `urls.py`, `views.py`, `sesion.py`, `middleware.py`, `templatetags/movil.py`, `tests.py`), `templates/movil/base.html`, `entrar.html`, `perfil.html`, `static/css/movil.css`, `static/js/movil.js`. Cambia `core/settings.py`, `core/urls.py`, `core/context_processors.py`, `usuarios/middleware.py`.

**Entrega:**
- Rutas con `app_name = 'movil'`: `inicio` (`/movil/`), `entrar`, `salir` (POST), `perfil`.
- `movil/sesion.py`: `CLAVE_TELEFONO = 'es_telefono'`, `es_sesion_de_telefono(request) -> bool`, `pantalla_movil(vista)`. Este decorador exige la marca (si falta, lleva a `movil:entrar`), pone `Cache-Control: no-store` y `request.es_movil = True`.
- `movil/middleware.py`: `SesionTelefonoMiddleware`, justo después de `LoginRequiredMiddleware`, con `process_view`.
- `movil/views.py`: `MENU`, lista de `(nombre_de_ruta, texto, icono, tono, condicion(usuario))`. Las fases siguientes añaden filas.

- [ ] **Paso 1: pruebas que fallan**

```python
def test_entrar_marca_la_sesion_y_lleva_al_inicio(self): ...
def test_clave_mala_dice_lo_mismo_que_en_el_pc_y_cuenta_para_el_bloqueo(self): ...
def test_sin_sesion_movil_lleva_a_entrar_movil(self): ...       # no a /accounts/login/
def test_sesion_del_pc_sin_marca_va_a_entrar(self): ...         # sin bucle: el formulario responde 200
def test_telefono_no_abre_nada_del_pc(self):
    # recorre TODAS las rutas sin argumentos de core.urls, con GET y con POST, y con los tres roles
    for ruta in rutas_sin_argumentos():
        if ruta.startswith('/movil/'): continue
        self.assertIn(self.client.get(ruta).status_code, (302, 403), ruta)
        self.assertEqual(self.client.post(ruta).status_code, 403, ruta)
def test_telefono_no_abre_historico_ni_admin_del_pc(self): ...  # rutas con número, y siendo Administrador
def test_sesion_del_pc_sigue_abriendo_todo(self): ...
def test_salir_borra_la_marca(self): ...
def test_inactividad_y_expulsion_llevan_a_entrar_movil(self): ...
def test_paginas_movil_no_se_guardan(self): ...                 # 'no-store' en la cabecera
def test_base_movil_no_consulta_contadores_del_pc(self): ...    # 'solicitudes_pendientes' no está en el contexto
```

- [ ] **Paso 2:** ejecutar `movil`. Fallan.
- [ ] **Paso 3: middleware.** Se decide por el nombre de la ruta ya resuelta (`request.resolver_match`), nunca por el texto de la dirección. Con marca se permite solo el espacio de nombres `movil` y los estáticos. Lo demás: GET normal, redirección a `movil:inicio`; cualquier otro método o AJAX, 403.
- [ ] **Paso 4: entrada.** `EntrarMovilView` hereda de `CustomLoginView` con su plantilla y `redirect_authenticated_user = False`. Con sesión ya marcada va al Inicio. La marca se pone **después** de `login()`. `next` solo se acepta si empieza por `/movil/`. `salir` llama a `logout()` y vuelve a `entrar`.
- [ ] **Paso 5: enganches.** `ControlAccesoMiddleware._forzar_salida` mira la marca **antes** de `logout()` y redirige a `movil:entrar`. `core.context_processors.orbith` devuelve solo `orbith_version`, `colores_categoria` y `colores_sexo` si `request.es_movil`.
- [ ] **Paso 6: armazón.** `base.html` con barra, menú, `cuerpo`, `cielo` y `papel`, copiando clases, colores e iconos de la maqueta. Nada de CSS del PC. El menú se cierra con Escape, con el fondo y con Atrás.
- [ ] **Paso 7:** ejecutar `movil usuarios core auditoria`. En verde.

### Tarea 3: elegir una o varias unidades

**Archivos:** cambian `movil/sesion.py`, `movil/views.py`, `movil/urls.py`, `static/js/movil.js`, `static/css/movil.css`. Crea `templates/movil/partials/hoja_unidades.html`.

**Usa:** `dashboard.filtros.unidades_visibles`, `resolver_filtros`, `strorganizativa.jerarquia.ordenar_con_jerarquia`.

**Entrega:**
- Ruta `movil:unidades` (solo POST, campos `uo` repetido y `volver`).
- `unidades_elegidas(request) -> list[str]`, desde `request.session['movil_unidades']`.
- `con_unidades(request)`: deja `request.GET` como copia con `uo` = lo elegido. Así las funciones del Dashboard sirven sin tocarlas. `pantalla_movil` lo llama siempre; un `?uo=` escrito a mano se ignora.
- `rotulo_unidades(request) -> str`: «Todas las unidades», el nombre si es una, o «N unidades».

- [ ] **Paso 1: pruebas que fallan**

```python
def test_elegir_dos_unidades_suma_las_dos(self): ...
def test_elegir_principal_incluye_sus_subunidades(self): ...
def test_sin_elegir_ninguna_se_ven_todas_las_permitidas(self): ...
def test_unidad_ajena_se_ignora(self): ...                   # moderador: no se guarda ni cambia las cifras
def test_la_eleccion_sigue_al_cambiar_de_pantalla(self): ...
def test_salir_borra_la_eleccion(self): ...
def test_volver_solo_acepta_direcciones_movil(self): ...     # volver=https://otra.cu lleva al Inicio
def test_unidad_borrada_despues_de_elegirla_no_rompe(self): ...
def test_get_a_unidades_no_se_permite(self): ...             # 405
```

- [ ] **Paso 2:** ejecutar. Fallan.
- [ ] **Paso 3:** servidor. Se guardan solo los números pedidos que están en `unidades_visibles`.
- [ ] **Paso 4:** hoja como en la maqueta: buscador (nombre propio o de su principal, sin tildes ni mayúsculas), fichas con ×, «Incluida en…», «Quitar todas», «Cancelar» y «Aplicar (N)». Es un formulario con casillas reales, así que funciona aunque el JavaScript falle.
- [ ] **Paso 5:** ejecutar `movil`. En verde.

### Tarea 4: Inicio, listas y ocupación de todas las unidades

**Archivos:** crea `dashboard/cifras.py`, `movil/inicio.py`, `movil/dibujo.py`, `templates/movil/inicio.html`, `plantilla.html`, `lista.html`. Cambia `dashboard/views.py`.

**Entrega en `dashboard/cifras.py`** (se mueven desde `DashboardView`, que pasa a llamarlas):
- `plazas(uo_ids) -> dict`: el actual `get_plazas`, con las mismas claves.
- `altas_y_bajas_30_dias(uo_ids, hoy) -> tuple[int, int]`: personas, no contratos.
- `evolucion_seis_meses(uo_ids, hoy) -> list[dict]`: `anno`, `mes`, `etiqueta`, `altas`, `bajas`. Dos consultas agrupadas por mes en lugar de recorrer todas las filas.

**Entrega en `movil/inicio.py`:**
- `ocupacion_por_unidad(request) -> list[dict]`: `pk`, `nombre`, `aprobadas`, `cubiertas`, `vacantes`, `porciento`, de mayor a menor `aprobadas`. Cargos con `activo` y `en_plantilla`. Agrupa por la principal si la cuenta la ve; si no, por la propia unidad. Una sola consulta agregada.
- `categorias(uo_ids) -> list[dict]`: `codigo`, `nombre`, `cantidad`, `color`, con CDI y CEJ juntos como «Cuadros» y los colores de `COLORES_CAT_OCUPACIONAL`.
- `datos_inicio(request) -> dict`.

**Rutas:** `movil:plantilla` (todas las unidades con su anillo; es adonde va «Ver todas») y `movil:lista` (`/movil/lista/<slug:clave>/`), con las claves `activos`, `altas`, `bajas` y `mes`. Llama a la ventana correspondiente de `dashboard/ventanas.py`. 30 filas por página. Otra clave, 404.

- [ ] **Paso 1: pruebas que fallan**

```python
def test_cifras_iguales_a_las_del_dashboard(self):
    # con 0, 1 y 2 unidades, y con los tres roles: plazas, trabajadores, mujeres,
    # altas y bajas de 30 días, los 6 meses y las categorías
def test_ocho_mayores_y_ver_todas(self): ...                 # con 9 unidades: 8 planetas, 8 barras y «Ver todas (9)»
def test_con_ocho_o_menos_no_sale_ver_todas(self): ...
def test_la_principal_suma_sus_subunidades(self): ...
def test_unidad_sin_plazas_y_unidad_sobregirada(self): ...   # 0 % y 120 %, respuesta 200
def test_cuenta_sin_unidades(self): ...                      # el aviso y ninguna cifra de la empresa
def test_lista_tiene_tantas_personas_como_su_cifra(self): ...
def test_lista_de_mujeres(self): ...                         # activos?sexo=F
def test_lista_con_clave_rara_404(self): ...
def test_inicio_hace_pocas_consultas(self): ...              # el mismo número con 5 y con 50 trabajadores
```

- [ ] **Paso 2:** ejecutar `movil`. Fallan.
- [ ] **Paso 3:** mover los tres cálculos a `dashboard/cifras.py` y ejecutar `dashboard`. En verde **antes** de seguir: el PC no puede cambiar ni una cifra.
- [ ] **Paso 4:** `movil/inicio.py` y `movil/dibujo.py`. Los dibujos salen del servidor como SVG, con las medidas de la maqueta. El recorrido del anillo se limita a 100 %; el número no.
- [ ] **Paso 5:** plantillas. Tocar un planeta cambia el centro con JavaScript, sin pedir nada al servidor. Los datos van en atributos `data-`.
- [ ] **Paso 6:** ejecutar `movil dashboard`. En verde.

### Tarea 5: buscador

**Archivos:** crea `movil/busqueda.py`, `templates/movil/buscar.html`. Cambia `movil/views.py`, `movil/urls.py`.

**Usa:** `contratos.filtros.contratos_visibles`, `contratos.views._aplicar_busqueda_contratos`, `bolsa.views._aplicar_busqueda`, `core.busqueda.interpretar`.

**Entrega:** `buscar_personas(usuario, texto, pagina) -> Page` de 30, con filas `aspirante_id`, `nombre`, `cargo`, `unidad`, `es_baja`, `fecha_baja`. Primero los activos por nombre y después las bajas por nombre. Las bajas se acotan a quien causó baja en una unidad visible para la cuenta. Un texto solo de números busca también por expediente en las bajas, cosa que hoy la lista de Bajas solo hace con «E:».

**Recorrido:** el formulario llega por POST a `movil:buscar`, guarda el texto en la sesión y redirige al GET, que lo lee de allí. Así nada queda en la dirección y Atrás funciona.

- [ ] **Paso 1: pruebas que fallan**

```python
def test_ignora_mayusculas_y_tildes(self):
    for texto in ('perez', 'PÉREZ', 'Pérez'):
        self.assertEqual(self.nombres(texto), ['Ana Pérez Prueba'])
def test_por_carne_y_por_expediente_con_y_sin_ceros(self): ...
def test_activos_primero_y_bajas_marcadas_con_fecha(self): ...
def test_recontratado_sale_una_vez_como_activo(self): ...
def test_moderador_no_encuentra_gente_de_otra_unidad(self): ...
def test_el_filtro_de_unidades_no_esconde_resultados(self): ...
def test_nada_de_lo_buscado_en_la_direccion(self): ...
def test_menos_de_dos_caracteres_pide_mas(self): ...         # y no consulta la base
def test_segunda_pagina(self): ...                           # 31 personas
def test_sin_resultados_explica_que_hacer(self): ...
def test_caracteres_raros_no_rompen(self): ...               # % _ ' < y un emoji
```

- [ ] **Paso 2:** ejecutar. Fallan.
- [ ] **Paso 3:** implementar y ejecutar `movil`. En verde.

### Tarea 6: ficha

**Archivos:** crea `movil/ficha.py`, `templates/movil/ficha.html`. Cambia `movil/views.py`, `movil/urls.py`, `static/js/movil.js`.

**Usa:** `puede_ver_persona` (tarea 1) y `historico_trabajador`, cuyo JSON se lee igual que ya hace el PDF.

**Entrega:** ruta `movil:ficha` (`/movil/ficha/<int:aspirante_id>/`) y `datos_ficha(request, aspirante) -> dict` con `nombre`, `iniciales`, `es_baja`, `fecha_baja`, `cargo`, `unidad`, `departamento`, `tipo_contrato`, `annos_servicio`, `expediente`, `carne`, `salario`, `historico`, más `personales` y `contrato` de `datos_de_persona` (tarea 1b), cada bloque plegado.

- Activo: su `CAlta` más reciente. De baja: su `CBaja` más reciente, sin salario.
- El salario es `CAlta.salario_total`, el mismo de la lista de Contratos.
- El histórico va de lo más nuevo a lo más viejo, con cambios externos incluidos, como sale al abrirlo en el PC. Cada etapa se abre para ver unidad, departamento, cargo y salario.

- [ ] **Paso 1: pruebas que fallan**

```python
def test_ficha_de_activo_con_todos_sus_datos(self): ...
def test_ficha_lleva_direccion_y_telefonos(self): ...        # decisión del 23-12-2026
def test_ficha_de_baja(self): ...                            # etiqueta con la fecha y sin salario
def test_ficha_ajena_404(self): ...                          # y no 403: no confirma que exista
def test_persona_que_no_existe_404(self): ...
def test_historico_igual_que_en_el_pc(self): ...             # mismas etapas y mismas fechas
def test_sin_fecha_sin_cargo_y_sin_departamento(self): ...   # 200
def test_salario_empieza_tapado(self): ...
def test_atras_vuelve_a_la_busqueda(self): ...
```

- [ ] **Paso 2:** ejecutar. Fallan.
- [ ] **Paso 3:** implementar y ejecutar `movil`. En verde.

### Tarea 7: comprobarlo de verdad y enseñarlo

- [ ] **Paso 1:** en `despliegue/armar_paquete.sh`, añadir `':(exclude)docs'` a la lista de `git archive`.
- [ ] **Paso 2:** todas las pruebas de Orbith con `--parallel 4`. Sin fallos.
- [ ] **Paso 3:** `manage.py check` y `makemigrations --check --dry-run`: sin avisos y sin migraciones pendientes.
- [ ] **Paso 4:** con el servidor local (puerto 8002), a 360 y a 412 px, con ClaudeAdmin y ClaudeObservador: entrar, elegir dos unidades, Inicio, «Ver todas», cada cifra, buscar, ficha, salir. Sin errores en la consola ni desplazamiento horizontal.
- [ ] **Paso 5:** con los datos reales, comparar cada cifra del Inicio con el Dashboard: sin filtro, con una unidad y con tres.
- [ ] **Paso 6:** anotar peso y tiempo del Inicio. Meta: menos de 100 KB en total comprimido y menos de 1 segundo en este PC.
- [ ] **Paso 7:** enseñárselo al usuario y **esperar su visto bueno** antes del commit y de la fase 2.
