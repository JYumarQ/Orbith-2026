"""Reglas de integridad de los datos personales de los trabajadores."""

from django.apps import apps
from django.db.models import F, Q

from ..constantes import (
    CRITICIDAD_INFORMATIVA,
    CRITICIDAD_ALTA,
    CRITICIDAD_BAJA,
    CRITICIDAD_CRITICA,
    CRITICIDAD_MEDIA,
    MODULO_ASPIRANTES,
    TAMANO_LOTE,
)
from ..formato import referencia_trabajador
from .base import HallazgoDetectado, ReglaBase


class ReglaAspirantes(ReglaBase):
    abstracta = True
    modulo = MODULO_ASPIRANTES
    modelo = 'bolsa.Aspirante'

    COLUMNAS_BASE = (
        'id', 'nombre', 'papellido', 'sapellido', 'doc_identidad', 'estado',
        'unidad_organizativa_id',
    )

    @staticmethod
    def titulo_de(fila, sufijo):
        referencia = referencia_trabajador(
            fila.get('nombre'), fila.get('papellido'),
            fila.get('sapellido'), fila.get('doc_identidad'))
        return f'{referencia} · {sufijo}'


class CarnetConFormatoInvalido(ReglaAspirantes):
    codigo = 'ASP-001'
    nombre = 'Carnet de identidad con formato inválido'
    criticidad = CRITICIDAD_ALTA

    descripcion = (
        'Comprueba que el carnet de identidad tenga exactamente 11 dígitos y que su '
        'parte de fecha corresponda a una fecha real.')
    causa_probable = (
        'El carnet se escribió con espacios, guiones o letras, le faltan o le sobran '
        'dígitos, o se importó desde otra fuente sin validar.')
    impacto = (
        'Orbith calcula la fecha de nacimiento a partir del carnet, así que con un '
        'carnet inválido el trabajador se queda sin fecha de nacimiento y sin edad. '
        'Además el carnet es el identificador con el que se localiza a una persona en '
        'los documentos oficiales.')
    solucion = (
        'Abra el trabajador y corrija el carnet de identidad: 11 dígitos, sin espacios '
        'ni guiones. Al guardar, Orbith recalcula sola la fecha de nacimiento.')

    def ejecutar(self, contexto):
        Aspirante = self.obtener_modelo()

        # El formato se filtra en PostgreSQL: a Python solo llegan los que ya fallan.
        # Después se comprueba en Python si la fecha del carnet es real, reutilizando el
        # mismo método que usa el modelo para calcularla.
        candidatos = (self.base_queryset()
                      .exclude(doc_identidad__regex=r'^\d{11}$')
                      .values(*self.COLUMNAS_BASE)
                      .iterator(chunk_size=TAMANO_LOTE))

        for fila in candidatos:
            carnet = fila.get('doc_identidad') or ''
            yield HallazgoDetectado(
                object_id=str(fila['id']),
                clave_extra='formato',
                titulo=self.titulo_de(fila, f'carnet «{carnet}» no tiene 11 dígitos'),
                detalle=(
                    f'El carnet de identidad «{carnet}» no cumple el formato de 11 '
                    f'dígitos, así que Orbith no puede deducir la fecha de nacimiento.'),
                datos={
                    'carnet_registrado': carnet or 'Vacío',
                    'longitud': len(carnet),
                    'formato_esperado': '11 dígitos, sin espacios ni guiones',
                },
                unidad_organizativa_id=fila.get('unidad_organizativa_id'),
            )

        # Con el formato correcto, la fecha que codifica puede seguir siendo imposible
        # (por ejemplo un mes 13 o un 31 de febrero).
        bien_formados = (self.base_queryset()
                         .filter(doc_identidad__regex=r'^\d{11}$')
                         .values(*self.COLUMNAS_BASE)
                         .iterator(chunk_size=TAMANO_LOTE))

        for fila in bien_formados:
            carnet = fila['doc_identidad']
            # Se reutiliza el staticmethod del propio modelo: es puro, no consulta la
            # base de datos, y así el criterio de interpretación del carnet sigue
            # viviendo en un solo sitio.
            if Aspirante._calcular_fecha_nacimiento(carnet) is not None:
                continue
            yield HallazgoDetectado(
                object_id=str(fila['id']),
                clave_extra='fecha_imposible',
                titulo=self.titulo_de(
                    fila, f'carnet «{carnet}» codifica una fecha que no existe'),
                detalle=(
                    f'El carnet «{carnet}» tiene 11 dígitos, pero los primeros seis no '
                    f'forman una fecha válida, así que no se puede deducir la fecha de '
                    f'nacimiento.'),
                datos={
                    'carnet_registrado': carnet,
                    'fecha_que_codifica': f'{carnet[:2]}/{carnet[2:4]}/{carnet[4:6]} (inválida)',
                },
                unidad_organizativa_id=fila.get('unidad_organizativa_id'),
            )


class CarnetConSigloQueNoCuadra(ReglaAspirantes):
    """Carnés cuyo 7º dígito (el siglo) da una fecha imposible (23-11-2026).

    Orbith ya toma el siglo XX para la edad (`bolsa.carnet.leer_carnet`) y el carnet
    no se toca; esta regla los lista para que RRHH compruebe el carné físico. Si el
    documento es así, se marca «Falso positivo» y no vuelve, salvo que cambie el
    carnet (va en `datos`, y por tanto en la huella)."""

    codigo = 'ASP-011'
    nombre = 'Carnet con dígito del siglo que no cuadra'
    criticidad = CRITICIDAD_MEDIA

    descripcion = (
        'Comprueba que el 7º dígito del carnet (el siglo de nacimiento: 0-5 siglo XX, '
        '6-8 siglo XXI) cuadre con la fecha. Avisa cuando el siglo que marca daría una '
        'fecha de nacimiento futura, o del siglo XIX (dígito 9).')
    causa_probable = (
        'Un dígito mal tecleado al registrar el carnet, o un carné físico que no cumple '
        'la regla del dígito del siglo.')
    impacto = (
        'Orbith toma el siglo XX para que la edad salga bien, pero el carnet registrado '
        'no cuadra: si fue un error al teclear, el número no coincide con el documento '
        'oficial de la persona.')
    solucion = (
        'Compruebe el carné físico. Si en Orbith está mal tecleado, abra el trabajador, '
        'corrija el carnet y guarde: el aviso se cierra solo. Si el documento es así, '
        'marque este aviso como «Falso positivo» con una nota (por ejemplo «el carné '
        'físico es así»): no volverá a salir y el formulario lo mostrará como comprobado.')

    def ejecutar(self, contexto):
        from bolsa.carnet import leer_carnet

        # En PostgreSQL solo se filtran los de 7º dígito 6-9: los de 0-5 siempre cuadran.
        filas = (self.base_queryset()
                 .filter(doc_identidad__regex=r'^\d{6}[6-9]\d{4}$')
                 .values(*self.COLUMNAS_BASE)
                 .iterator(chunk_size=TAMANO_LOTE))

        for fila in filas:
            carnet = fila['doc_identidad']
            lectura = leer_carnet(carnet)
            if not lectura.siglo_no_cuadra:
                continue
            tomada = lectura.fecha_nacimiento.strftime('%d/%m/%Y')
            segun_digito = lectura.fecha_segun_digito.strftime('%d/%m/%Y')
            yield HallazgoDetectado(
                object_id=str(fila['id']),
                clave_extra='siglo',
                titulo=self.titulo_de(
                    fila, f'el 7º dígito del carnet daría nacido el {segun_digito}'),
                detalle=(
                    f'El 7º dígito del carnet «{carnet}» ({lectura.digito_siglo}) daría '
                    f'como fecha de nacimiento el {segun_digito}, que es imposible. '
                    f'Orbith toma el {tomada} para calcular la edad.'),
                datos={
                    'carnet_registrado': carnet,
                    'digito_del_siglo': lectura.digito_siglo,
                    'fecha_segun_el_digito': segun_digito,
                    'fecha_que_toma_orbith': tomada,
                },
                unidad_organizativa_id=fila.get('unidad_organizativa_id'),
                campo_formulario='doc_identidad',
            )


class FechaNacimientoDesincronizada(ReglaAspirantes):
    codigo = 'ASP-002'
    nombre = 'Fecha de nacimiento distinta a la del carnet'
    criticidad = CRITICIDAD_MEDIA

    descripcion = (
        'Comprueba que la fecha de nacimiento guardada coincida con la que codifica el '
        'carnet de identidad.')
    causa_probable = (
        'La fecha de nacimiento no se escribe a mano: Orbith la calcula desde el carnet '
        'cada vez que se guarda el trabajador. Si no coincide es porque la fila se '
        'escribió sin pasar por el formulario, normalmente en una importación o en una '
        'actualización masiva.')
    impacto = (
        'La edad del trabajador sale mal en los informes, y la fecha de nacimiento es un '
        'dato que aparece en documentos oficiales. Además indica que esa fila se escribió '
        'saltándose las validaciones del modelo, así que puede tener más campos mal.')
    solucion = (
        'NO intente cambiar la fecha de nacimiento: no se puede editar, Orbith la '
        'recalcula sola. Compruebe que el carnet de identidad es el correcto y guarde el '
        'trabajador: al guardar, la fecha se recalcula desde el carnet. Si el carnet '
        'está mal, corrija el carnet.')

    def ejecutar(self, contexto):
        Aspirante = self.obtener_modelo()

        filas = (self.base_queryset()
                 .filter(doc_identidad__regex=r'^\d{11}$')
                 .values(*self.COLUMNAS_BASE, 'fecha_nacimiento')
                 .iterator(chunk_size=TAMANO_LOTE))

        for fila in filas:
            carnet = fila['doc_identidad']
            esperada = Aspirante._calcular_fecha_nacimiento(carnet)
            if esperada is None:
                # Carnet con fecha imposible: lo reporta ASP-001, no se duplica aquí.
                continue

            guardada = fila.get('fecha_nacimiento')
            if guardada == esperada:
                continue

            yield HallazgoDetectado(
                object_id=str(fila['id']),
                titulo=self.titulo_de(
                    fila,
                    f'nacimiento {guardada.strftime("%d/%m/%Y") if guardada else "vacío"} '
                    f'frente a {esperada.strftime("%d/%m/%Y")} según el carnet'),
                detalle=(
                    f'El carnet «{carnet}» corresponde al '
                    f'{esperada.strftime("%d/%m/%Y")}, pero la fecha de nacimiento '
                    f'guardada es '
                    f'{guardada.strftime("%d/%m/%Y") if guardada else "está vacía"}.'),
                datos={
                    'carnet_registrado': carnet,
                    'fecha_guardada': (
                        guardada.strftime('%d/%m/%Y') if guardada else 'Vacía'),
                    'fecha_segun_el_carnet': esperada.strftime('%d/%m/%Y'),
                },
                unidad_organizativa_id=fila.get('unidad_organizativa_id'),
            )


class MunicipioDeOtraProvincia(ReglaAspirantes):
    codigo = 'ASP-003'
    nombre = 'Municipio que no pertenece a la provincia registrada'
    criticidad = CRITICIDAD_MEDIA

    descripcion = (
        'Comprueba que el municipio del trabajador pertenezca de verdad a la provincia '
        'que tiene registrada.')
    causa_probable = (
        'El formulario valida esta coherencia, así que la fila se escribió sin pasar por '
        'él: una importación, una actualización masiva o un cambio directo en la base de '
        'datos. También puede ocurrir si se reasignó un municipio a otra provincia '
        'después de haber registrado al trabajador.')
    impacto = (
        'La dirección del trabajador es contradictoria, y los informes que agrupan por '
        'territorio lo cuentan en un lugar equivocado.')
    solucion = (
        'Abra el trabajador y elija de nuevo la provincia y el municipio, en ese orden: '
        'al seleccionar la provincia, la lista de municipios se limita a los que le '
        'corresponden.')

    def ejecutar(self, contexto):
        # Comparación entre dos columnas con F(): la hace PostgreSQL y a Python solo
        # llegan las filas incoherentes. Coste prácticamente nulo.
        filas = (self.base_queryset()
                 .exclude(municipio__provincia=F('provincia'))
                 .values(*self.COLUMNAS_BASE,
                         'municipio__nombre', 'provincia__nombre',
                         'municipio__provincia__nombre')
                 .iterator(chunk_size=TAMANO_LOTE))

        for fila in filas:
            municipio = fila.get('municipio__nombre') or '—'
            provincia = fila.get('provincia__nombre') or '—'
            provincia_real = fila.get('municipio__provincia__nombre') or '—'

            yield HallazgoDetectado(
                object_id=str(fila['id']),
                titulo=self.titulo_de(
                    fila,
                    f'municipio {municipio} no pertenece a {provincia}'),
                detalle=(
                    f'El trabajador tiene registrada la provincia «{provincia}» y el '
                    f'municipio «{municipio}», pero ese municipio pertenece a '
                    f'«{provincia_real}».'),
                datos={
                    'provincia_registrada': provincia,
                    'municipio_registrado': municipio,
                    'provincia_real_del_municipio': provincia_real,
                },
                unidad_organizativa_id=fila.get('unidad_organizativa_id'),
            )


class SexoIncompatibleConCarnet(ReglaAspirantes):
    """Sexo registrado que no coincide con el que codifica el carnet de identidad.

    El criterio replica EXACTAMENTE la lógica que ya usa el formulario de aspirantes
    (`static/js/aspirante_formulario.js`, función `autocompletarSexo`): el décimo
    dígito del carnet (posición 9, contando desde 0) es par para Masculino e impar
    para Femenino. El formulario lo autocompleta y avisa con un mensaje NO bloqueante
    si el usuario lo cambia a mano, precisamente porque puede haber una razón legítima
    para que no coincida (así lo pidió el responsable del área). Por eso esta regla
    tiene criticidad Baja: es una comprobación de coherencia, no una violación segura.
    """

    codigo = 'ASP-004'
    nombre = 'Sexo no coincide con el que indica el carnet'
    criticidad = CRITICIDAD_BAJA

    descripcion = (
        'Compara el sexo registrado con el que codifica el décimo dígito del '
        'carnet de identidad (par = Masculino, impar = Femenino).')
    causa_probable = (
        'El formulario ya advierte de esta diferencia al escribirla (con un aviso '
        'que no bloquea el guardado), así que puede ser una corrección intencional '
        'del usuario o un error de captura sin corregir.')
    impacto = (
        'No es necesariamente un error: el sistema permite guardar un sexo '
        'distinto al que sugiere el carnet a propósito. Conviene revisarlo para '
        'confirmar que la diferencia es intencional y no un dato mal capturado.')
    solucion = (
        'Abra el trabajador y confirme que el sexo registrado es el correcto. Si '
        'fue un error de captura, corríjalo; si es una diferencia intencional, '
        'puede marcar este hallazgo como falso positivo.')

    def ejecutar(self, contexto):
        filas = (self.base_queryset()
                 .filter(sexo__in=['M', 'F'], doc_identidad__regex=r'^\d{11}$')
                 .values(*self.COLUMNAS_BASE, 'sexo')
                 .iterator(chunk_size=TAMANO_LOTE))

        for fila in filas:
            carnet = fila['doc_identidad']
            digito10 = int(carnet[9])
            sexo_calculado = 'M' if digito10 % 2 == 0 else 'F'
            sexo_registrado = fila.get('sexo')

            if sexo_registrado == sexo_calculado:
                continue

            etiqueta = {'M': 'Masculino', 'F': 'Femenino'}
            yield HallazgoDetectado(
                object_id=str(fila['id']),
                titulo=self.titulo_de(
                    fila, f'sexo {etiqueta[sexo_registrado]} y el carnet sugiere '
                          f'{etiqueta[sexo_calculado]}'),
                detalle=(
                    f'El carnet «{carnet}» sugiere sexo {etiqueta[sexo_calculado]} '
                    f'(décimo dígito {digito10}), pero el trabajador tiene '
                    f'registrado {etiqueta[sexo_registrado]}.'),
                datos={
                    'sexo_registrado': etiqueta[sexo_registrado],
                    'sexo_segun_el_carnet': etiqueta[sexo_calculado],
                    'decimo_digito_del_carnet': digito10,
                },
                unidad_organizativa_id=fila.get('unidad_organizativa_id'),
            )


def _campo_de_texto_vacio(valor):
    """Pura: la usan ejecutar() y evaluar_instancia() sin repetir el criterio.

    Vacío = None o cadena en blanco tras strip(). La reutiliza ASP-006 (dirección) y,
    fuera de este archivo, `subsanacion/reglas/extras.py` (móvil, tallas): todas son
    «campo de contacto/complementario sin completar», con el mismo criterio de vacío.
    """
    return not (valor or '').strip()


class DireccionVacia(ReglaAspirantes):
    codigo = 'ASP-006'
    nombre = 'Dirección sin completar'
    criticidad = CRITICIDAD_INFORMATIVA
    evaluable_en_caliente = True

    descripcion = (
        'Comprueba que el trabajador tenga registrada una dirección.')
    causa_probable = (
        'El trabajador no facilitó su dirección al registrarse, o el dato llegará '
        'más adelante.')
    impacto = (
        'Sin dirección registrada, Orbith no tiene forma de localizar al '
        'trabajador fuera del contacto telefónico. No es obligatorio a nivel de '
        'formulario porque el dato puede llegar después del alta.')
    solucion = 'Abra el trabajador y complete la dirección.'

    def _hallazgo(self, object_id, titulo, unidad_organizativa_id=None):
        return HallazgoDetectado(
            object_id=object_id,
            titulo=titulo,
            detalle='El trabajador no tiene registrada ninguna dirección.',
            datos={'direccion': 'Vacía'},
            unidad_organizativa_id=unidad_organizativa_id,
            campo_formulario='direccion',
        )

    def ejecutar(self, contexto):
        filas = (self.base_queryset()
                 .filter(Q(direccion__isnull=True) | Q(direccion=''))
                 .values(*self.COLUMNAS_BASE)
                 .iterator(chunk_size=TAMANO_LOTE))

        for fila in filas:
            yield self._hallazgo(
                str(fila['id']), self.titulo_de(fila, 'sin dirección'),
                fila.get('unidad_organizativa_id'))

    def evaluar_instancia(self, aspirante):
        if not _campo_de_texto_vacio(aspirante.direccion):
            return None
        return [self._hallazgo(str(aspirante.pk), 'Sin dirección')]


class NivelEducativoSinCompletar(ReglaAspirantes):
    """Nivel educativo nunca completado.

    OJO: `nivel_educ` tiene la opción explícita `'SA'` («Sin Acreditar»), que es una
    respuesta legítima del formulario, no una falta de dato. Por eso la condición
    NO reutiliza `_campo_de_texto_vacio` (que trataría cualquier valor no vacío como
    válido, cosa que aquí sí sería correcto) sino que compara contra `None`/`''`
    explícitamente: `'SA'` nunca debe reportarse como vacío.

    Criticidad CRÍTICA, a diferencia de ASP-006 y ASP-008, que son datos que el
    formulario tampoco exige. La diferencia es que el nivel educativo SÍ es ya un
    campo obligatorio (`bolsa.Aspirante.nivel_educ`, `blank=False, null=False`):
    ninguna alta ni edición nueva puede dejarlo vacío. Por tanto, todo lo que esta
    regla encuentre es un registro heredado de antes de esa decisión, y hay que
    vaciar la lista hasta cero en vez de convivir con ella.
    """

    codigo = 'ASP-007'
    nombre = 'Nivel educativo sin completar'
    criticidad = CRITICIDAD_ALTA
    evaluable_en_caliente = True

    descripcion = (
        'Comprueba que el trabajador tenga registrado un nivel educativo (aunque '
        'sea «Sin Acreditar», que es una respuesta válida).')
    causa_probable = (
        'El trabajador se registró antes de que Orbith exigiera el nivel educativo. '
        'Hoy el campo es obligatorio, así que ningún alta nueva puede quedarse sin '
        'él: los que aparecen aquí son todos anteriores a ese cambio.')
    impacto = (
        'El nivel educativo es un dato reportable; dejarlo sin completar (en vez '
        'de marcar explícitamente «Sin Acreditar») distorsiona cualquier informe '
        'que lo desglose. Además, al ser ya un campo obligatorio, estos '
        'trabajadores no se pueden guardar desde el formulario hasta que se les '
        'asigne un nivel: cualquier otra corrección que haya que hacerles queda '
        'bloqueada mientras tanto.')
    solucion = (
        'Abra el trabajador y seleccione su nivel educativo. Si no consta ninguna '
        'acreditación, elija «Sin Acreditar», que es una respuesta válida y '
        'distinta de dejar el campo vacío.')

    def _hallazgo(self, object_id, titulo, unidad_organizativa_id=None):
        return HallazgoDetectado(
            object_id=object_id,
            titulo=titulo,
            detalle='El trabajador no tiene registrado ningún nivel educativo.',
            datos={'nivel_educ': 'Vacío'},
            unidad_organizativa_id=unidad_organizativa_id,
            campo_formulario='nivel_educ',
        )

    def ejecutar(self, contexto):
        filas = (self.base_queryset()
                 .filter(Q(nivel_educ__isnull=True) | Q(nivel_educ=''))
                 .values(*self.COLUMNAS_BASE)
                 .iterator(chunk_size=TAMANO_LOTE))

        for fila in filas:
            yield self._hallazgo(
                str(fila['id']), self.titulo_de(fila, 'sin nivel educativo'),
                fila.get('unidad_organizativa_id'))

    def evaluar_instancia(self, aspirante):
        nivel_educ = aspirante.nivel_educ
        if nivel_educ is not None and nivel_educ != '':
            return None
        return [self._hallazgo(str(aspirante.pk), 'Sin nivel educativo')]


class TrabajadorContratadoSinEspecialidad(ReglaAspirantes):
    """Trabajador CONTRATADO con nivel Medio Superior (TM) o Superior y sin especialidad.

    Solo se reclama a quien tiene contrato: el formulario habilita la especialidad
    para los niveles TM y NS pero NO obliga a rellenarla, y en la bolsa de
    candidatos ese hueco es normal —todavía no hay expediente ni papeles delante—.
    En cambio, en alguien ya contratado el dato SÍ tiene que estar: es lo que dice
    en qué se formó, y sin él los informes por especialidad lo dejan fuera.

    «Tener contrato» se comprueba con la existencia de un `CAlta`, que es el
    criterio del propio módulo de Contratos: al dar de baja a un trabajador su
    `CAlta` desaparece y pasa a `CBaja`, así que un `CAlta` vivo es exactamente un
    contrato vigente. Se usa `Exists` y no un `filter()` sobre la relación para que
    un trabajador con más de un contrato no genere el hallazgo por duplicado.

    NO es `evaluable_en_caliente`: saber si el trabajador tiene contrato exige
    consultar la base de datos, y `evaluar_instancia()` corre dentro de `save()`
    con un presupuesto estricto de operaciones O(1) sin consultas.
    """

    codigo = 'ASP-010'
    nombre = 'Trabajador contratado sin especialidad'
    criticidad = CRITICIDAD_MEDIA

    # Niveles educativos que llevan especialidad. Es la misma pareja que usa
    # `nomencladores.views.cargar_esp` para decidir qué lista ofrecer: TM da las
    # especialidades de nivel medio y NS las de nivel superior. El resto de niveles
    # no tiene especialidad que elegir, así que quedan fuera de esta regla.
    NIVELES_CON_ESPECIALIDAD = ('TM', 'NS')

    descripcion = (
        'Comprueba que los trabajadores contratados con nivel Medio Superior (TM) o '
        'Nivel Superior tengan registrada su especialidad.')
    causa_probable = (
        'La especialidad se habilita al elegir el nivel educativo, pero el formulario '
        'permite guardar sin completarla: el dato se dejó pendiente al dar de alta al '
        'trabajador. O no se podía elegir: si el nomenclador no tiene especialidades de '
        'su nivel, la lista sale vacía (hasta noviembre de 2026 no había ninguna de '
        'Técnico Medio).')
    impacto = (
        'La especialidad es lo que dice en qué se formó el trabajador. Sin ella, '
        'los informes y las plantillas que se desglosan por especialidad lo dejan '
        'fuera de la cuenta, y no hay forma de saber si el cargo que ocupa se '
        'corresponde con su formación.')
    solucion = (
        'Abra el trabajador y seleccione su especialidad: la lista muestra las de su '
        'nivel. Si sale «No hay especialidades de este nivel», primero un Administrador '
        'las crea en Parámetros Generales → Nomencladores → Laborales y Profesionales → '
        'Especialidades (las de Técnico Medio, sin marcar «Educ. Superior»); después ya '
        'se pueden elegir.')

    def ejecutar(self, contexto):
        from django.db.models import Exists, OuterRef

        CAlta = apps.get_model('contratos', 'CAlta')

        filas = (self.base_queryset()
                 .filter(nivel_educ__in=self.NIVELES_CON_ESPECIALIDAD,
                         especialidad__isnull=True)
                 .filter(Exists(CAlta.objects.filter(aspirante_id=OuterRef('pk'))))
                 .values(*self.COLUMNAS_BASE, 'nivel_educ')
                 .iterator(chunk_size=TAMANO_LOTE))

        etiquetas = dict(self.obtener_modelo()._meta.get_field('nivel_educ').choices)

        for fila in filas:
            nivel = etiquetas.get(fila['nivel_educ'], fila['nivel_educ'])
            yield HallazgoDetectado(
                object_id=str(fila['id']),
                titulo=self.titulo_de(fila, f'{nivel} sin especialidad'),
                detalle=(
                    f'El trabajador está contratado y tiene nivel «{nivel}», que '
                    f'lleva especialidad, pero no tiene ninguna registrada.'),
                datos={
                    'nivel_educativo': nivel,
                    'especialidad': 'Vacía',
                },
                unidad_organizativa_id=fila.get('unidad_organizativa_id'),
                campo_formulario='especialidad',
            )


class SerieCarnetSinCompletar(ReglaAspirantes):
    """Serie del carnet nunca registrada.

    Mismo patrón que ASP-006 (dirección) y ASP-007 (nivel educativo): un dato que el
    formulario NO exige —porque puede llegar después del alta y porque hay miles de
    trabajadores antiguos registrados sin él— pero que Recursos Humanos necesita
    tener completo. Por eso se reclama desde Subsanación y no como campo obligatorio:
    marcarlo obligatorio impediría guardar cualquier edición de esos registros
    antiguos hasta conseguir el dato.
    """

    codigo = 'ASP-008'
    nombre = 'Serie del carnet sin completar'
    criticidad = CRITICIDAD_INFORMATIVA
    evaluable_en_caliente = True

    descripcion = (
        'Comprueba que el trabajador tenga registrada la serie que aparece impresa en '
        'su carnet de identidad.')
    causa_probable = (
        'El trabajador se registró antes de que Orbith pidiera la serie, o no se tuvo '
        'el carnet delante al darlo de alta.')
    impacto = (
        'La serie aparece en el carnet de identidad y Recursos Humanos la reporta '
        'mensualmente. Sin ella hay que ir buscando el dato trabajador por trabajador '
        'justo cuando toca entregar el reporte.')
    solucion = (
        'Abra el trabajador y copie la serie tal como aparece en su carnet de '
        'identidad: 9 caracteres, letras y números.')

    def _hallazgo(self, object_id, titulo, unidad_organizativa_id=None):
        return HallazgoDetectado(
            object_id=object_id,
            titulo=titulo,
            detalle='El trabajador no tiene registrada la serie de su carnet de identidad.',
            datos={'serie_ci': 'Vacía'},
            unidad_organizativa_id=unidad_organizativa_id,
            campo_formulario='serie_ci',
        )

    def ejecutar(self, contexto):
        filas = (self.base_queryset()
                 .filter(Q(serie_ci__isnull=True) | Q(serie_ci=''))
                 .values(*self.COLUMNAS_BASE)
                 .iterator(chunk_size=TAMANO_LOTE))

        for fila in filas:
            yield self._hallazgo(
                str(fila['id']), self.titulo_de(fila, 'sin serie del carnet'),
                fila.get('unidad_organizativa_id'))

    def evaluar_instancia(self, aspirante):
        if not _campo_de_texto_vacio(aspirante.serie_ci):
            return None
        return [self._hallazgo(str(aspirante.pk), 'Sin serie del carnet')]


class SerieCarnetConFormatoInvalido(ReglaAspirantes):
    """Serie presente pero que no cumple el formato.

    El formulario ya rechaza una serie mal escrita, así que esta regla no puede
    dispararse por una edición normal: solo caza filas escritas saltándose el
    formulario (importaciones, scripts, `update()` masivos). Ese es exactamente su
    valor, y por eso la criticidad es MEDIA y no BAJA: una serie inválida suele
    indicar que esa fila tiene más campos sin validar.

    El patrón NO se escribe aquí: se importa `PATRON_SERIE_CI` del modelo, el mismo
    que usan el validador del campo y `AspiranteForm.clean_serie_ci`.
    """

    codigo = 'ASP-009'
    nombre = 'Serie del carnet con formato inválido'
    criticidad = CRITICIDAD_INFORMATIVA

    descripcion = (
        'Comprueba que la serie registrada tenga exactamente 9 caracteres '
        'alfanuméricos en mayúsculas.')
    causa_probable = (
        'La serie se escribió con espacios, guiones o minúsculas, quedó incompleta, o '
        'la fila se importó desde otra fuente sin pasar por el formulario de Orbith.')
    impacto = (
        'Una serie mal transcrita no sirve para el reporte mensual de Recursos '
        'Humanos: no identifica el carnet del trabajador. Además, al no coincidir con '
        'el formato, tampoco se detectan series duplicadas entre trabajadores.')
    solucion = (
        'Abra el trabajador y vuelva a escribir la serie tal como aparece en su '
        'carnet: 9 caracteres, solo letras y números, sin espacios ni guiones.')

    def ejecutar(self, contexto):
        # Import diferido, como el resto de los módulos de reglas: ninguno importa
        # modelos en tiempo de import, para no depender del orden de carga de apps.
        from bolsa.models import PATRON_SERIE_CI

        # El patrón se aplica en PostgreSQL: a Python solo llegan las filas que ya
        # fallan. Se excluyen las vacías porque de esas ya informa ASP-008; si no,
        # cada trabajador sin serie generaría dos hallazgos por lo mismo.
        filas = (self.base_queryset()
                 .exclude(serie_ci__isnull=True)
                 .exclude(serie_ci='')
                 .exclude(serie_ci__regex=PATRON_SERIE_CI)
                 .values(*self.COLUMNAS_BASE, 'serie_ci')
                 .iterator(chunk_size=TAMANO_LOTE))

        for fila in filas:
            serie = fila['serie_ci']
            yield HallazgoDetectado(
                object_id=str(fila['id']),
                titulo=self.titulo_de(fila, f'serie «{serie}» con formato inválido'),
                detalle=(
                    f'La serie «{serie}» no cumple el formato de 9 caracteres '
                    f'alfanuméricos en mayúsculas.'),
                datos={
                    'serie_registrada': serie,
                    'longitud': len(serie),
                    'formato_esperado': '9 caracteres A-Z y 0-9, sin espacios ni guiones',
                },
                unidad_organizativa_id=fila.get('unidad_organizativa_id'),
                campo_formulario='serie_ci',
            )
