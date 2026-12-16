"""Historial de versiones de Orbith.

Fuente única de la versión del sistema y de las novedades que se muestran en el
menú de usuario ("Novedades de la versión" y "Acerca de Orbith").

CÓMO AÑADIR UNA VERSIÓN NUEVA
-----------------------------
Añade un diccionario al PRINCIPIO de la lista CHANGELOG (el primero es siempre
la versión vigente) con esta forma:

    {
        "version": "2.2.0",
        "fecha": "2026-08-15",
        "titulo": "Resumen corto de la entrega",   # opcional
        "cambios": [
            ("nuevo", "Descripción de la funcionalidad añadida."),
            ("corregido", "Descripción del error resuelto."),
            ("mejorado", "Descripción de la optimización."),
        ],
    }

Cada cambio es una tupla (tipo, descripción). Los tipos válidos están en
TIPOS_CAMBIO; si usas uno que no existe, se muestra con estilo neutro.
No hace falta migración ni reinicio de base de datos: basta con editar este
archivo y desplegar.

Se conservan las 10 ÚLTIMAS versiones (decisión del 24-10-2026; antes eran 5):
al añadir la undécima, se borra la más antigua del final de la lista.
"""

# Etiqueta y color (clase de Bootstrap) de cada tipo de cambio.
TIPOS_CAMBIO = {
    "nuevo": ("Nuevo", "bg-label-primary"),
    "corregido": ("Corregido", "bg-label-danger"),
    "mejorado": ("Mejorado", "bg-label-success"),
    "seguridad": ("Seguridad", "bg-label-warning"),
    "eliminado": ("Eliminado", "bg-label-secondary"),
}

CHANGELOG = [
    {
        "version": "3.11.1",
        "fecha": "2026-12-16",
        "titulo": "Vencimientos desde la última renovación, avisos al día para todos, fotos que vuelven a verse",
        "cambios": [
            ("corregido", "Vencimiento del contrato Determinado: se cuenta desde la última renovación y no desde el Alta Inicial. En el movimiento de nómina se elige «Se mantiene» o «Se renueva»; Orbith lo deja marcado según lo que cambia (días, tipo de contrato, motivo, plaza, o si el contrato ya había vencido). Los movimientos que ya había se marcaron con la misma regla y se pueden corregir en el editor del histórico (casilla «Renueva el contrato»)."),
            ("nuevo", "Contratación, Editar contrato y Movimiento de nómina: línea «Vence el … · quedan N días» (en rojo si ya venció). Los Indeterminados no vencen."),
            ("mejorado", "Meses cerrados: la foto de cada cierre guarda desde cuándo cuenta el vencimiento, y los informes de meses cerrados lo usan."),
            ("corregido", "Avisos: cuando un dato se corrige, el aviso desaparece para todos los que lo tenían (Administrador y Moderadores), no solo para quien lo corrigió. Al actualizar se cerraron los avisos que ya no aplicaban."),
            ("corregido", "El botón de actualizar los recordatorios tardaba tanto que fallaba con «No se pudieron actualizar los recordatorios»; ahora tarda menos de un segundo. Además, los recordatorios se ponen al día solos una vez al día."),
            ("nuevo", "Años de servicio: el Moderador con el permiso «Ajustar años de servicio» los guarda directamente y puede «Volver al cálculo de Orbith». Sin el permiso, el botón «Pedírselo al Administrador» abre una solicitud ya rellena."),
            ("corregido", "La ventana para escribir los años de servicio, dentro de Editar contrato, no dejaba escribir y se cerraba con Escape."),
            ("mejorado", "Años de servicio: textos más claros, como los pidió RRHH."),
            ("corregido", "Las fotos de perfil y el logo de la empresa no se veían en el servidor (los ficheros seguían guardados). Ahora Orbith los entrega, solo a quien ha iniciado sesión."),
            ("mejorado", "Fotos de perfil, logo e imágenes de «Reportar problema»: si son grandes se reducen antes de enviarlas, porque el servidor no acepta más de 1 MB por envío; si aun así no caben, Orbith lo dice claramente."),
        ],
    },
    {
        "version": "3.11.0",
        "fecha": "2026-12-08",
        "titulo": "Años de servicio sumando etapas, Fecha Cargo Actual y editor del histórico más flexible",
        "cambios": [
            ("nuevo", "Años de servicio: cuentan todas las etapas trabajadas en la Unión Eléctrica, aunque haya interrupciones, con la misma cuenta que el Excel de RRHH (días ÷ 365 con 2 decimales, sumando las etapas). El aumento llega en el aniversario de la «fecha de antigüedad»: la F. Alta Ininterrumpida menos los años anteriores."),
            ("nuevo", "Contrato: doble clic en «Años Servicio» para escribir los años trabajados antes de la F. Alta Ininterrumpida (con punto o coma y un motivo opcional). Al crear el contrato los pone quien lo crea; después, el Administrador o quien tenga el permiso especial nuevo «Ajustar años de servicio». Las etapas con baja en Orbith se suman solas."),
            ("mejorado", "Contrato: «Años Servicio» enseña el total como el Excel de RRHH y, debajo, de dónde sale, los años cumplidos y el día en que cumple el siguiente. Pre-Nómina, documentos Word, Anexo 17.2, Dashboard, Informe inteligente, Altas y Bajas y los avisos de aniversario usan la misma cuenta."),
            ("nuevo", "«Fecha Cargo Actual» (antes F. de Contratación): desde cuándo ocupa la persona su cargo, departamento y unidad de hoy (el último movimiento que los cambió). Sale en el contrato, el Excel de contratos, el Informe inteligente y la foto de cada cierre."),
            ("mejorado", "«F. Alta Entidad» se llama ahora «F. Alta Ininterrumpida» en todo Orbith."),
            ("nuevo", "Editor del histórico: añadir etapas antiguas (contratos que ya terminaron), un alta anterior (el alta que había pasa a movimiento de nómina), quitar una baja que no debió existir (las dos etapas se unen) y la F. Alta Ininterrumpida de cada etapa."),
            ("mejorado", "Meses cerrados: al corregir el histórico, la foto del cierre se corrige sola y al moderador solo se le avisa si cambia quién estaba, su plaza o su salario."),
            ("nuevo", "Subsanación: CTR-025 pide también el movimiento de nómina cuando se corrigen los años de servicio, y regla nueva CTR-026 «F. Alta Ininterrumpida anterior a la última baja»."),
            ("corregido", "Histórico: al actualizar se completan solos el tipo de contrato y el motivo que faltaban y se pueden deducir con certeza (con los datos de la empresa, unas 750 personas); los que no, los sigue avisando la regla MOV-016."),
        ],
    },
    {
        "version": "3.10.1",
        "fecha": "2026-12-08",
        "titulo": "Cierre de mes automático, Registro Militar como nomenclador y Word del contrato según el procedimiento nuevo",
        "cambios": [
            ("nuevo", "Cierres de mes automáticos: desde diciembre de 2026 todas las unidades con cargos deben cerrar el mes. Se declara del 20 al último día (del 20 al 25, «En plazo»; desde el 26, «Fuera de plazo»). La unidad que no lo haga queda cerrada sola el día 1 con su situación del último día («Automático»), y hasta el día 3 su moderador puede actualizar ese cierre con la situación de ese momento."),
            ("mejorado", "Cierres: avisos solos el día 20 (se abre el plazo), el 24 y el 25 (últimos días en plazo), el último día del mes y el día 1. Reabrir solo se puede del 20 al 25. Ya no hace falta el botón «Procesar cierres»: los estados se actualizan solos cada día."),
            ("mejorado", "Informes en modo cierre: el aviso «no incluye N unidades» cuenta todas las unidades que no cerraron y sale también en el PDF, el Word y el Excel."),
            ("mejorado", "Contratos Determinados: el PDF, el Word y el Excel llevan las mismas columnas que la pantalla, con Duración y Renovación; el PDF aprovecha mejor la hoja y el Excel trae fechas reales."),
            ("mejorado", "Consolidado de la Fuerza de Trabajo: sin el resumen repetido del final; ahora cabe en una hoja."),
            ("corregido", "Si falta el fichero del logo de la empresa, los informes usan el de la UNE en lugar de fallar al exportar a Word."),
            ("nuevo", "Registro Militar: ahora es un nomenclador (Nomencladores → Laborales y Profesionales) con los 6 valores de la empresa: Unidades Militares, MTT, Formación Especial, BPD (Población), Imprescindible (BPD Empresa) y No Incorporado."),
            ("mejorado", "Carné de identidad: si el dígito del siglo da una fecha de nacimiento imposible, Orbith calcula la edad con 19.. y lo marca en rojo en la ficha y en el contrato (regla ASP-011). El formulario avisa también de edades raras (menos de 18 o más de 75)."),
            ("mejorado", "Word del Contrato de Trabajo y de su Modificación según el procedimiento nuevo de la empresa: datos de la empresa desde Parámetros Generales, lugar de trabajo, «Cuadro» en la categoría y casillas de modalidad marcadas según el contrato (Presencial si no tiene ninguna)."),
            ("nuevo", "Administración: el menú muestra cuántos Reportes de problemas faltan por atender (solo el Administrador)."),
        ],
    },
    {
        "version": "3.10.0",
        "fecha": "2026-11-19",
        "titulo": "Avisos agrupados, Ranking con nuevos niveles, Subsanación más clara y Orbith en español",
        "cambios": [
            ("mejorado", "Notificaciones: la campana solo cuenta lo que hay que hacer (advertencias Críticas y Altas, recordatorios de los próximos 15 días, solicitudes y cierres) y su desplegable lo agrupa: «CTR-018 · 3 nuevos». Las altas, bajas y cargos nuevos se ven juntos en «Actividad de hoy», con quién hizo cada cosa."),
            ("mejorado", "Notificaciones: Advertencias agrupadas por regla, Recordatorios por tipo y Supervisión por moderador. Al decidir una solicitud, su aviso se cierra para todos los Administradores. Los avisos viejos se limpian solos cada día."),
            ("nuevo", "Ranking: niveles Maestro (600 XP) y Leyenda (900 XP) para los Moderadores, distinción «Más mejorado del mes», +5 XP por corregir un hallazgo al guardar el registro y aviso el día 15 a quien aún no llega a Activo. El tope diario de Altas sube de 15 a 25."),
            ("mejorado", "Subsanación: la salud de los datos ya no cuenta las reglas Informativas (son datos pendientes, no problemas) y se corrigió el porcentaje de cada categoría. 27 reglas explican mejor la solución, y su botón lleva a donde se arregla: el editor del histórico, el movimiento de nómina, Parámetros o Cierres."),
            ("eliminado", "Subsanación: se retira la regla MOV-012; la sustituye MOV-017 (dos eventos del histórico el mismo día), que se arregla en el editor."),
            ("nuevo", "Editor del histórico: crea el Alta Inicial que falte y arregla los eventos del mismo día con «Quitar el duplicado» o «Pasar al día siguiente». La F. de Contratación se toma del Alta Inicial."),
            ("nuevo", "Años de servicio: aviso cuando un trabajador cumple años que cambian su importe, con un botón que abre el movimiento de nómina con la fecha y la observación ya puestas. Un movimiento sin otros cambios se puede guardar confirmándolo."),
            ("mejorado", "Contratos: el vencimiento de un determinado cuenta desde su último movimiento (las renovaciones ya no salen como vencidas)."),
            ("mejorado", "Word del Movimiento de Nómina: cada cifra lleva su tarifa debajo, la categoría va con su grupo y el organismo y la empresa salen de Parámetros Generales."),
            ("corregido", "Al editar un contrato o un usuario y abrir después otra ventana sin recargar la página, la segunda no funcionaba bien (no cargaba los motivos ni los Permisos especiales). Las fechas de chófer y los números de resolución ya no se borran si no llegan al guardar."),
            ("mejorado", "Orbith en español también en los mensajes automáticos y en el panel de administración."),
            ("nuevo", "Admin de Django → Soporte → Actualizar Orbith: subir un paquete nuevo y ensayarlo con una copia de la base antes de instalarlo."),
            ("mejorado", "Ficha del trabajador: si no hay especialidades del nivel elegido, el campo lo dice. RRHH debe crear en Nomencladores las especialidades de Técnico Medio (sin marcar «Educ. Superior»): hoy no hay ninguna y 334 técnicos medios no pueden tenerla."),
        ],
    },
    {
        "version": "3.9.2",
        "fecha": "2026-11-18",
        "titulo": "El histórico ya no falla con un contrato sin fecha y copia de la base desde el admin",
        "cambios": [
            ("corregido", "Histórico del trabajador: si el contrato no tenía F. de Contratación, la ventana mostraba «Error en la red» y el PDF «Exportar Todo» no se generaba. Ahora el evento aparece el primero, con «Sin fecha» en ámbar; Subsanación lo lista en la regla CTR-004 para completarlo."),
            ("nuevo", "Admin de Django → Soporte → Copia de la base de datos: el Administrador prepara una copia completa de la base y la descarga para el desarrollador, sin entrar en el servidor. Cada copia preparada o descargada queda en Auditoría y se borra sola a las 24 horas."),
        ],
    },
    {
        "version": "3.9.1",
        "fecha": "2026-11-16",
        "titulo": "Unidades Temporales: sus cargos van fuera de la plantilla aprobada",
        "cambios": [
            ("mejorado", "Los cargos que ya existían en unidades de tipo Temporal pasan a «Fuera de Plantilla» al actualizar (los nuevos ya nacían así). No se mueve el que tenga un contrato Indeterminado. Sus plazas dejan de contar en la plantilla aprobada de la empresa."),
            ("nuevo", "Editar Unidad: si el tipo pasa a Temporal (o deja de serlo) y la unidad tiene cargos en el otro lado de la plantilla, Orbith pregunta si moverlos también."),
            ("nuevo", "Subsanación: regla EST-012 «Cargo de una unidad Temporal dentro de la plantilla aprobada», para confirmarlos (Ignorado) o corregirlos."),
        ],
    },
    {
        "version": "3.9.0",
        "fecha": "2026-11-09",
        "titulo": "Peticiones de la empresa: Subsanación más clara, varios Moderadores por unidad, fechas futuras y nombres largos",
        "cambios": [
            ("corregido", "Subsanación: la regla CFG-006 «Nomenclador con nombres repetidos» fallaba con nombres largos y el análisis la saltaba; ahora se guarda bien."),
            ("mejorado", "Al guardar un contrato (o la ficha de la persona) se revisan al momento TODAS las reglas Críticas y Altas de ese trabajador: su contrato, su ficha, su cargo, su histórico y sus bajas. Antes algunas solo se revisaban en el análisis diario, y el triángulo podía seguir aunque el problema ya estuviera corregido."),
            ("mejorado", "Subsanación: desactivar una regla oculta sus avisos en todas partes (Hallazgos, triángulos, campana y Dashboard). No se borran: al reactivarla se ejecuta en el momento y vuelven los que sigan siendo ciertos, con su estado."),
            ("mejorado", "Subsanación: las reglas Informativas solo se ven en Subsanación; ya no llenan la campana ni Advertencias. Pasan a Informativa el móvil, el teléfono fijo, la serie del carnet, la dirección, los espacios y mayúsculas del nombre, el orden de unidades, departamentos y cargos, el nivel de preparación del cargo, los números de resolución y el Administrador sin superusuario."),
            ("mejorado", "Subsanación: nuevas gravedades — Crítica: motivo incoherente con el tipo (CTR-002), salario distinto al de la escala (SAL-001) y más de un contrato de alta (CTR-008); Alta: motivo sin duración (CTR-005); Media: tridente asignado indebidamente (CTR-009), Moderador sin unidades o sin todas las subunidades (VIS-007, VIS-008) y unidad sin cierre declarado (CIE-001)."),
            ("mejorado", "Subsanación: las reglas de Pre-Nómina (jornada sin asignar, calendario sin horas y fórmulas de pagos) quedan desactivadas hasta que se use Pre-Nómina."),
            ("nuevo", "Usuarios: una unidad puede tener varios Moderadores. Cada Moderador ve también las solicitudes de sus compañeros de unidad (solo edita o retira las suyas)."),
            ("nuevo", "Usuarios: opción «Todas las unidades (también las futuras)» al asignar unidades a un Moderador o a un Observador; las unidades que se creen después se le añaden solas. Elegir unidades o «Todas» pasa a ser obligatorio: los Observadores que no tenían ninguna (y veían toda la empresa) reciben «Todas» al actualizar."),
            ("mejorado", "Ficha de la persona: el móvil, el teléfono fijo y la serie del carnet dejan de marcarse en amarillo como recomendados."),
            ("mejorado", "Aspirantes: el nombre y cada apellido admiten hasta 40 letras (antes 20 y 30); algunos nombres compuestos quedaban cortados."),
            ("nuevo", "Altas, movimientos de nómina y bajas admiten una fecha de hasta 30 días después de hoy (fecha efectiva, de solicitud, de baja y de documento). Se aplican al confirmarlos. Subsanación solo avisa si una fecha pasa de esos 30 días."),
            ("mejorado", "Editor del histórico: el motivo de la corrección pasa a ser opcional."),
            ("mejorado", "Subsanación: el Índice de Reglas se puede ordenar por código (por categoría), por gravedad o por hallazgos abiertos; se recuerda la última elección."),
        ],
    },
    {
        "version": "3.8.2",
        "fecha": "2026-10-27",
        "titulo": "Nomencladores: borrados seguros, sin repetidos, orden por arrastre y escala salarial dinámica",
        "cambios": [
            ("nuevo", "Nomencladores: casi todas las listas se ordenan arrastrando el asa ⋮⋮ de cada fila (tipos de unidad, roles, tipos y familias de cargos, nocturnidad, condiciones laborales, causas, especialidades, niveles de preparación, tipos y motivos de contrato, provincias y municipios, Instructor, CNCI y los conceptos de Pre-Nómina). Ese orden es el de todo Orbith: tarjetas, desplegables, filtros e informes."),
            ("nuevo", "Escala salarial: la tabla se construye con los roles y tridentes que existan, cada importe en su celda; en gris lo que no corresponde al grupo (como XXIV y XXV, que solo llevan Decisorio) y en amarillo el importe que falta."),
            ("nuevo", "Subsanación: regla CFG-006 «Nomenclador con nombres repetidos», para unir los que se crearon antes de esta versión."),
            ("mejorado", "Nomencladores: no se pueden crear repetidos aunque cambien las mayúsculas, los acentos o los espacios («renuncia » = «Renuncia»); el motivo puede repetirse en otro tipo de contrato y el municipio en otra provincia."),
            ("mejorado", "Tridentes: solo I, II o III, siempre de menor a mayor. Grupos escala ordenados por su número romano en todo Orbith. Roles en el orden oficial: Decisorio, Fundamental, Apoyo."),
            ("mejorado", "El filtro de rol del Anexo 17 sale del nomenclador, en su orden."),
            ("mejorado", "Dashboard: la esquina del gráfico «Evolución Altas y Bajas» dice de qué periodo es cada número: las altas y bajas del mes en curso y el total de los 6 meses del gráfico (antes solo «+6 −10», que parecía el total)."),
            ("corregido", "Crear un Tridente o un Rol no hacía nada al pulsar guardar."),
            ("corregido", "Borrar un nomenclador en uso (por ejemplo, el Tridente II) mostraba «Unexpected token»; ahora no se borra y se explica qué lo usa y cuántos."),
            ("corregido", "Borrar un tridente, un rol o un grupo escala se llevaba en silencio sus importes de la escala salarial, y borrar un tipo de familia, sus familias. Ahora nada se borra en cadena."),
            ("corregido", "Borrar una nocturnidad, un municipio o la provincia de la entidad dejaba vacío el campo de quien los usaba; ahora se impide y se explica."),
            ("corregido", "Al editar un rol, una especialidad, una causa u otro nomenclador con un nombre no válido, la celda mostraba «undefined»; ahora sale el motivo y se puede corregir."),
            ("corregido", "La tabla de la escala salarial se descuadraba si faltaba un tridente: los importes se corrían de columna."),
            ("corregido", "Gestor de Plantilla: el interruptor «En Plantilla» de Registrar y Editar Cargo no se enviaba, así que todo cargo creado o editado quedaba «Fuera de Plantilla» (en amarillo) y al editar un cargo de la plantilla se salía de ella. Ahora se guarda lo que marque el interruptor; los cargos que quedaron fuera por este error se vuelven a poner en plantilla editándolos."),
            ("corregido", "Subsanación: en el Índice de Reglas, «Último fallo» decía el tiempo en inglés («36 minutes»); ahora «hace 36 minutos»."),
            ("corregido", "Subsanación: al terminar un análisis, arriba seguía diciendo «Analizando la base de datos…» y «No cierre esta página»; ahora dice «Análisis terminado»."),
            ("corregido", "Subsanación: en la lista de Hallazgos el código de la regla ya no se parte en dos líneas, y en el detalle los datos se leen bien («Tipo de contrato», no «Tipodecontrato»)."),
            ("corregido", "Subsanación: CTR-005 y CTR-018 hablaban de la duración del contrato «en meses»; es en días."),
            ("corregido", "Notificaciones de solicitudes: el nombre va entre «comillas», como en el resto de Orbith."),
            ("corregido", "Solicitudes: el Administrador no podía revisar una solicitud de «Editar Contrato» (ni abrirla ya decidida): la pantalla daba un error. Ahora se revisa, se aprueba y se consulta con normalidad."),
            ("corregido", "Subsanación (CTR-016 y CTR-017) y la visita guiada de Contratación explican bien la F. Alta Entidad: desde cuándo trabaja la persona sin interrupción en la Unión Eléctrica (tras una baja, normalmente la del nuevo contrato), no «la primera vez que entró»."),
        ],
    },
    {
        "version": "3.8.1",
        "fecha": "2026-10-26",
        "titulo": "Correcciones en Usuarios, permisos especiales, contrato y Aspirantes",
        "cambios": [
            ("mejorado", "Permisos especiales: el Moderador con «Resolver solicitudes» puede aprobar o rechazar también sus propias solicitudes, incluidas las que envió antes de tener el permiso."),
            ("mejorado", "Registrar y Editar contrato: «Modalidad de trabajo» pasa arriba y «Chofer Profesional» y «Jubilado Recontratado» debajo."),
            ("corregido", "Los selectores de varias opciones (unidades del usuario, del Dashboard, de Informes…) no enseñaban la «×» de cada elemento elegido: ahora se ve y se quita con un clic, sin abrir la lista."),
            ("corregido", "Al editar un usuario, su propio nombre aparecía como «El usuario ya existe»."),
            ("mejorado", "Editar contrato: debajo de «F. de Contratación» (que muestra la fecha de la situación actual, la del último movimiento) se ve en pequeño la fecha del Alta Inicial cuando son distintas."),
            ("corregido", "Editar contrato: el aviso de «F. de Contratación» decía que era la fecha del Alta Inicial; ahora explica que es la de la situación actual (último movimiento)."),
            ("corregido", "Histórico: el detalle de un evento («Cápsula del tiempo») mostraba las fechas como 2026-10-19; ahora 19/10/2026."),
            ("corregido", "Mov. Nómina: la bandeja muestra el nombre completo, con el segundo apellido."),
            ("corregido", "Asistente de Exportación Legal: «descargará» con tilde."),
            ("corregido", "Editor del histórico: el tridente salía en minúsculas («tridente i»); ahora se ve «Tridente I»."),
            ("corregido", "Contratar desde la Lista de Contratos («+ Nuevo»): al pulsar «Continuar» no aparecía la ventana del movimiento de nómina de Alta Inicial y no se guardaba nada. Desde Aspirantes, Bajas y el Gestor de Plantilla ya funcionaba."),
            ("corregido", "Aspirantes y Bajas: el Moderador pulsaba Eliminar, confirmaba y no pasaba nada. Ahora envía la solicitud de eliminación de cualquier persona de la lista (con el permiso especial «Editar sin solicitud» elimina directamente)."),
            ("mejorado", "Búsqueda con prefijos: en Bajas, «U:» busca la unidad donde la persona causó baja; en Aspirantes ya no se ofrece, porque un aspirante no pertenece a ninguna unidad."),
            ("mejorado", "Subsanación: los avisos sobre los datos personales de un trabajador llegan al Moderador de la unidad de su contrato."),
            ("eliminado", "La ficha de la persona ya no guarda una unidad propia (era un dato duplicado e incoherente): la unidad es siempre la del cargo de su contrato."),
        ],
    },
    {
        "version": "3.8.0",
        "fecha": "2026-10-25",
        "titulo": "Permisos especiales para Moderadores, reglas de Subsanación activables y plazas sobregiradas",
        "cambios": [
            ("nuevo", "Permisos especiales: el Administrador crea perfiles con nombre (Usuarios → Perfiles de permisos) y asigna uno a cada Moderador, con fecha de caducidad y motivo opcionales. Siete permisos para toda la empresa: resolver solicitudes (incluye guardar sin solicitud), editar sin solicitud, nomencladores y parámetros, gestor de plantilla completo, editor del histórico, Subsanación como administrador, y auditoría y estadísticas. Nunca dan acceso al admin de Django ni a Usuarios, ni permiten resolver una solicitud propia."),
            ("nuevo", "Auditoría: lo que un Moderador hace gracias a un permiso especial queda marcado «con permiso especial». Asignar, cambiar o quitar un perfil queda en Auditoría y se avisa al Moderador por la campana."),
            ("nuevo", "Subsanación → Índice de Reglas: el Administrador puede desactivar las reglas que ya están limpias para aliviar el análisis (no se borran y sus avisos abiertos siguen normales), ver cuántos avisos tiene cada una, su último fallo y cuánto tarda, y «Probar ahora» una regla sin crear avisos, con opción de reactivarla."),
            ("nuevo", "Plazas sobregiradas: un contrato que ocupa plaza en un cargo con más ocupantes que plazas aprobadas no se guarda en «Editar contrato»; un aviso lista a todos los que ocupan la plaza y explica cómo resolverlo (movimiento de nómina, editor del histórico o subir las plazas aprobadas). El Moderador lo pide con una solicitud personalizada."),
            ("nuevo", "Subsanación: regla EST-011 «Cargo con más plazas cubiertas que aprobadas» y EST-010 «Unidad principal con departamentos propios»."),
            ("nuevo", "Aviso común «No se puede guardar todavía» en todos los formularios de alta y edición (aspirantes, contratos, movimientos, unidades, departamentos, cargos, bajas…): el botón se ve inactivo y, al pulsarlo, un recuadro dice qué falta o qué está mal y en qué pestaña, y lleva al campo."),
            ("nuevo", "Editor del histórico: Unidad, Departamento y Cargo en cascada; el grupo escala al pasar el ratón por el cargo; mismas reglas que el contrato para el tridente (cuadros sin tridente), el motivo y la duración; y plazas libres solo en el último evento del contrato vigente."),
            ("nuevo", "Editor del histórico: los eventos antiguos se ven con los nombres de entonces, y la casilla «Escribir a mano» permite anotar una plaza que ya no existe (o un movimiento que faltó), con la unidad de hoy a la que corresponde. Se marca «escrito a mano» en el editor, el Histórico y su PDF."),
            ("nuevo", "Notificaciones: cada usuario tiene su propia bandeja, y el Administrador una pestaña «Supervisión» con lo que se avisó a todos."),
            ("mejorado", "Editar contrato: los datos que solo cambian con un movimiento llevan al Administrador al editor del histórico; al Moderador, a una solicitud personalizada."),
            ("mejorado", "Las unidades principales no pueden tener departamentos (los tienen sus subunidades): lo impiden el formulario, el Gestor (con una explicación en el botón «+») y el importador de Excel."),
            ("mejorado", "No se pueden aprobar menos plazas de las que están cubiertas al editar un cargo."),
            ("corregido", "Editar contrato no dejaba guardar a ciertos cuadros (p. ej. Director de UEB con salario Dinámico): una copia oculta del tridente se daba por obligatoria."),
            ("corregido", "Editar contrato vaciaba el Cargo de un Indeterminado en un cargo lleno, contándose a sí mismo como si ocupara otra plaza."),
            ("corregido", "Un movimiento de nómina que pasaba a un tipo que ocupa plaza sin cambiar de cargo no comprobaba si había plaza libre."),
            ("corregido", "Editor del histórico: no reconocía el cargo de un evento cuando la unidad o el departamento se habían renombrado, y el tridente se bloqueaba según el tipo de salario sin mirar si el cargo era de cuadro."),
            ("corregido", "«Marcar todas como leídas» de un Administrador marcaba también las copias de los Moderadores."),
        ],
    },
]

# Versión vigente: siempre la primera entrada de la lista.
ORBITH_VERSION = CHANGELOG[0]["version"] if CHANGELOG else "0.0.0"
ORBITH_FECHA_VERSION = CHANGELOG[0]["fecha"] if CHANGELOG else ""

# Datos fijos que muestra el modal "Acerca de Orbith".
ORBITH_INFO = {
    "nombre": "Orbith",
    "descripcion": (
        "Sistema de gestión de Recursos Humanos: plantilla, contratación, "
        "movimientos de nómina, bajas e informes."
    ),
    "desarrollador": [  # ← Cambia esto
        "Juan Manuel Yumar Quiles",
        "Armides Campos Mayo",
    ],
    "tecnologias": [
        ("Python", "bxl-python"),
        ("Django", "bx-server"),
        ("PostgreSQL", "bx-data"),
        ("HTMX", "bx-transfer-alt"),
        ("Bootstrap", "bxl-bootstrap"),
    ],
}


def obtener_changelog():
    """Devuelve el changelog con las etiquetas de cada tipo ya resueltas."""
    versiones = []
    for entrada in CHANGELOG:
        cambios = []
        for tipo, descripcion in entrada.get("cambios", []):
            etiqueta, clase = TIPOS_CAMBIO.get(tipo, (tipo.capitalize(), "bg-label-secondary"))
            cambios.append({"etiqueta": etiqueta, "clase": clase, "descripcion": descripcion})
        versiones.append({
            "version": entrada["version"],
            "fecha": entrada.get("fecha", ""),
            "titulo": entrada.get("titulo", ""),
            "cambios": cambios,
        })
    return versiones
