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
        "version": "3.14.1",
        "fecha": "2026-12-24",
        "titulo": "«Ver datos» con diseño nuevo",
        "cambios": [
            ("mejorado", "«Ver datos» (contratos, bajas y aspirantes): diseño nuevo, con lo más importante arriba y los datos en tarjetas. Los datos son los mismos."),
            ("mejorado", "Teléfono: en el Inicio, cada planeta de la órbita lleva un número, y debajo sale la lista con el nombre y la ocupación de cada unidad."),
            ("corregido", "Años de servicio: al escribir el año de la F. Alta Ininterrumpida, el cálculo podía fallar si la persona tenía años anteriores."),
            ("corregido", "Al volver a contratar: el Registro Militar recuperado se ve en su casilla, y los datos anteriores se recuperan para cada persona sin recargar la página."),
            ("corregido", "Textos e iconos: lo que se descarga en Word lleva el icono de Word, y los avisos al contratar nombran cada campo como se ve en pantalla."),
            ("corregido", "Gestor de Plantilla: ya se puede registrar una unidad; antes Guardar seguía bloqueado aunque se eligiera el tipo."),
            ("corregido", "Gestor de Plantilla: un Orden de Prioridad ocupado avisa y, al guardar, pregunta si se quiere intercalar y mover los siguientes."),
            ("mejorado", "Gestor de Plantilla: los errores de unidades y cargos se explican debajo de cada campo."),
            ("corregido", "Filtro de unidades: al quitar una con su ×, la lista queda abierta y las cifras se actualizan al hacer clic afuera; antes seguían las anteriores."),
            ("corregido", "Dashboard: las ventanas Unidades, Departamentos y Plazas, y su Excel, salen con cada unidad principal seguida de sus subunidades."),
            ("corregido", "Dashboard: el DPS ya no cuenta la fila Total, y al Observador no le salen Recordatorios ni Advertencias, que siempre estaban vacíos."),
            ("corregido", "Anexo 17: al filtrar o elegir quién firma se conservan las unidades marcadas; antes el Excel podía salir de toda la empresa sin avisar."),
            ("corregido", "Anexo 17: el municipio es el de la unidad elegida, la tabla lleva títulos y se puede cambiar al firmante elegido a mano."),
            ("mejorado", "Anexo 17.2: su Excel lleva las firmas, el nombre de cada hoja dice la unidad cuando hay varias, y la portada separa las plazas de las personas sin plaza aprobada."),
            ("corregido", "Anexo 17.2: la tarifa por hora ya no sale como «#####» y el carné cabe en su columna."),
            ("corregido", "Excel: la portada de los informes se imprime en una sola página de ancho."),
        ],
    },
    {
        "version": "3.14.0",
        "fecha": "2026-12-24",
        "titulo": "Orbith en el teléfono, solo para consultar",
        "cambios": [
            ("nuevo", "Orbith en el teléfono (dirección /movil/): Inicio, buscador y ficha del trabajador. Solo consulta, con los mismos permisos y unidades que en el PC."),
            ("nuevo", "Teléfono: Plantilla hasta la persona, Resumen, Anexos 17, 17.1 y 17.2, y Cierres."),
            ("nuevo", "Teléfono: los siete Informes RRHH con su gráfico, y los documentos del trabajador."),
            ("nuevo", "Teléfono: Informe Inteligente para abrir, crear, guardar, compartir y descargar."),
            ("nuevo", "Teléfono: las descargas con datos personales avisan antes, y todas quedan en Auditoría como «Descarga desde el teléfono»."),
            ("nuevo", "Botón «Ver datos», para consultar a un trabajador sin editarlo."),
            ("nuevo", "El diagnóstico del servidor incluye su certificado público, que necesitará la app del teléfono."),
            ("seguridad", "El Moderador ya no abre ni guarda los datos de quien trabaja en otra unidad. Aspirantes y bajas siguen igual."),
            ("seguridad", "Trabajadores por UEB: cada cuenta ve solo sus unidades."),
            ("mejorado", "Sin elegir unidad se lee «Toda la Empresa», «Todas mis unidades» o el nombre de la única que tenga la cuenta."),
            ("mejorado", "Los documentos dicen de qué unidades son."),
            ("mejorado", "Las páginas de error salen en español."),
            ("mejorado", "Dashboard: una cuenta sin unidades lo ve a cero y con un aviso."),
            ("corregido", "El PDF de Altas y Bajas fallaba con toda la empresa, y el Excel de Trabajadores por UEB, cuando no había trabajadores."),
            ("corregido", "Informe Inteligente: fallaban las descargas de meses cerrados, cuatro columnas (Maestría, Doctorado, CNCI e Instructor) y las vacantes y plazas por unidad de un mes cerrado."),
            ("corregido", "Informe Inteligente: la portada nombra las unidades filtradas, y los filtros se leen con nombres y no con códigos."),
        ],
    },
    {
        "version": "3.13.1",
        "fecha": "2026-12-23",
        "titulo": "Prueba de la actualización desde la web",
        "cambios": [
            ("mejorado", "Esta versión se instaló desde la web (Panel de administración › Soporte › Actualizar Orbith), sin la memoria USB. Solo sirve para comprobar que la actualización desde la web funciona en el servidor."),
        ],
    },
    {
        "version": "3.13.0",
        "fecha": "2026-12-22",
        "titulo": "Resumen de la plantilla, cifras que se pueden pulsar y desgloses por sexo",
        "cambios": [
            ("nuevo", "Gestor de Plantilla › Resumen: plazas aprobadas, cubiertas y vacantes, ocupación de cada unidad, peso de cada categoría y plazas por grupo de escala, de hoy o de un mes cerrado. Con filtro de unidades y Excel. Lo ven el Administrador y el Observador."),
            ("nuevo", "Anexos 17 y 17.1 y Resumen: pulsar una cifra enseña los cargos que la suman; pulsar un cargo, quién trabaja en él; y pulsar a una persona, su histórico. Con «Volver» y Excel. En el Anexo 17.2, pulsar a una persona abre su histórico."),
            ("nuevo", "Cierres Mensuales: en la fotografía de un cierre se pueden pulsar las tarjetas y las cifras de cada cargo para ver quién era ese día, con «Volver» y Excel. Columnas nuevas DET. (Determinados) y ADIE. (Adiestramiento), también en el historial."),
            ("mejorado", "Fotografía de un cierre: los cargos fuera de la plantilla aprobada llevan una etiqueta y una nota que explica por qué no suman en las tarjetas."),
            ("nuevo", "Dashboard: botón DPS (desglose por sexo) en Raza, Categoría Ocupacional, Tipos de Contratos, Nivel Educacional, Grado Científico y Municipio, y DPE (desglose por especialidad). Desde ahí se abre el Informe Inteligente ya generado."),
            ("nuevo", "Dashboard: «Otros» de Especialidad y de Municipio, y «Sin Definir» de Especialidad, ya se pueden pulsar. Las ventanas llevan «Volver» y basta un clic en una persona para abrir su histórico, también en los Informes RRHH."),
            ("nuevo", "Informe Inteligente: desglose cruzado de dos campos (por ejemplo, raza por sexo) en pantalla, PDF, Word y Excel, y campo Municipio en Contratos."),
            ("mejorado", "Años de servicio anteriores escritos a mano: solo años enteros (los que tenían decimales se quedan con su parte entera). El aumento llega siempre en el aniversario de la F. Alta Ininterrumpida, y se muestra cuántos días antes llegaría la fórmula de RRHH."),
            ("corregido", "Subsanación CTR-025: ya no pide un movimiento de nómina cuando solo se corrigen los años de servicio. Sigue avisando cuando el trabajador cumple años y el pago cambia."),
            ("corregido", "Al borrar un movimiento de nómina, el siguiente ya no se queda diciendo que venía de los datos del movimiento borrado (aviso «el histórico no encaja»)."),
            ("mejorado", "Movimiento de nómina en Word: el código REUP sale junto al nombre de la empresa."),
            ("mejorado", "Excel de cargos del nomenclador (panel de administración): se exportan y se importan también Puesto Clave y Familias."),
            ("mejorado", "Resumen de Puestos Clave: la barra de totales va debajo de la última fila y ya no tapa la tabla en pantallas pequeñas."),
            ("corregido", "Al cerrar el histórico de un trabajador abierto desde otra ventana, el fondo oscuro desaparecía."),
            ("corregido", "Actualizar Orbith desde la web: la primera prueba en el servidor se deshizo sola porque la versión nueva buscaba Python en una carpeta que desaparece al cambiar de versión. Ahora se instala en una carpeta que nunca cambia de nombre, y Orbith lo comprueba antes de tocar nada."),
        ],
    },
    {
        "version": "3.12.0",
        "fecha": "2026-12-16",
        "titulo": "Actualizar Orbith desde la web y mantenimiento con aviso a los usuarios",
        "cambios": [
            ("nuevo", "Mantenimiento con aviso: al activarlo, a todos los conectados les sale una ventana con 5 minutos de cuenta atrás para guardar su trabajo (no se puede cerrar, pero sí arrastrar). A cero se cierran sus sesiones. El Administrador puede adelantarlo («Ahora») o cancelar el aviso desde Usuarios. La ventana llega al cambiar de página o al hacer algo en Orbith, sin consultas extra al servidor."),
            ("nuevo", "Panel de administración › Soporte › Actualizar Orbith: el Administrador sube el paquete, lo prepara (Orbith sigue funcionando) y pulsa «Actualizar». Los usuarios reciben el aviso de 5 minutos; después Orbith copia la base, aplica los cambios, cambia a la versión nueva y se reinicia solo, en uno o dos minutos. Si algo falla, lo deshace todo y Orbith sigue con la versión anterior. Al terminar queda en mantenimiento hasta que un Administrador lo reabre."),
            ("mejorado", "El diagnóstico del servidor dice si Orbith puede reiniciarse solo para actualizarse desde la web."),
        ],
    },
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
