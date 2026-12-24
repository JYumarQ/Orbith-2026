"""Los datos de una persona y de su contrato, ya escritos para ENSEÑAR (23-12-2026).

Los usan «Ver datos» del PC y la ficha del teléfono: se describen una sola vez, así las
dos dicen siempre lo mismo. Solo lee. Los cálculos no se repiten aquí: salen de las
propiedades de `CAlta`, `contratos.antiguedad` y `contratos.tarifas`.
"""

from decimal import Decimal

from .models import CAlta, CBaja

VACIO = '—'

RELACIONES = ('tipo', 'motivo', 'reg_militar', 'cargo__ncargo__grupo_escala', 'cargo__rol',
              'cargo__departamento__unidad_organizativa')


def _texto(valor):
    """Lo que se lee en pantalla. Nunca «None» ni un hueco."""
    if valor is None or valor == '':
        return VACIO
    if valor is True:
        return 'Sí'
    if valor is False:
        return 'No'
    if hasattr(valor, 'strftime'):
        return valor.strftime('%d/%m/%Y')
    return str(valor)


def _dinero(valor):
    return VACIO if valor is None else '%.2f' % Decimal(str(valor))


def _tarifa(valor):
    return VACIO if valor is None else '%.5f' % valor


def _bloque(titulo, *filas):
    return titulo, [(rotulo, _texto(valor)) for rotulo, valor in filas]


def _resolucion(marcado, numero):
    """«Sí · Res. 123»: la resolución solo tiene sentido si está marcado."""
    if not marcado:
        return False
    return 'Sí · Res. %s' % numero if numero else True


def contrato_de(aspirante):
    """Su contrato vigente; si no tiene, su última baja; si nunca tuvo, `None`."""
    from django.db.models import F

    alta = (CAlta.objects.filter(aspirante=aspirante)
            .select_related('tridente', 'instructor_nomenclador', 'cnci_nomenclador', 'cla',
                            'nocturnidad_1', 'nocturnidad_2', *RELACIONES)
            .order_by(F('fecha_alta').desc(nulls_last=True), '-pk').first())
    if alta is not None:
        alta.aspirante = aspirante
        return alta
    return (CBaja.objects.filter(aspirante=aspirante)
            .select_related('causa_baja', 'tridente', *RELACIONES)
            .order_by(F('fecha_baja').desc(nulls_last=True), '-pk').first())


def _personales(a):
    return [
        _bloque('Identidad',
                ('Nombre y apellidos', ' '.join(p for p in (a.nombre, a.papellido, a.sapellido) if p)),
                ('Carnet de Identidad', a.doc_identidad), ('Serie del Carnet', a.serie_ci),
                ('Fecha de nacimiento', a.fecha_nacimiento), ('Edad', a.get_edad),
                ('Sexo', a.get_sexo_display()), ('Raza', a.get_raza_display())),
        _bloque('Contacto y dirección',
                ('Móvil', a.movil_personal), ('Teléfono Fijo', a.fijo_personal),
                ('Dirección', a.direccion), ('Municipio', a.municipio.nombre if a.municipio_id else None),
                ('Provincia', a.provincia.nombre if a.provincia_id else None),
                ('Código Postal', a.codigo_postal)),
        _bloque('Formación',
                ('Nivel Educacional', a.get_nivel_educ_display()), ('Especialidad', a.especialidad),
                ('Título de Oro', a.titulo_oro), ('Grado Científico', a.get_grado_cientifico_display())),
        _bloque('Tallas y notas',
                ('Pantalón/Falda', a.tpantalon), ('Camisa/Blusa', a.tcamisa), ('Zapatos', a.tzapatos),
                ('Nota adicional', a.nota_adicional)),
    ]


def _puesto(c):
    """El cargo, igual en un contrato y en una baja."""
    cargo = c.cargo
    ncargo = cargo.ncargo if cargo else None
    departamento = cargo.departamento if cargo else None
    unidad = departamento.unidad_organizativa if departamento else None
    return _bloque(
        'Cargo',
        ('Unidad Organizativa', unidad.descripcion if unidad else None),
        ('Departamento', departamento.descripcion if departamento else None),
        ('Cargo', ncargo.descripcion if ncargo else None),
        ('Categoría Ocupacional', ncargo.get_cat_ocupacional_display() if ncargo else None),
        ('Grupo Escala', ncargo.grupo_escala.nivel if ncargo and ncargo.grupo_escala_id else None),
        ('Rol', cargo.rol.tipo if cargo and cargo.rol_id else None),
        ('Tridente', c.tridente.tipo if c.tridente_id else None))


def _de_alta(c):
    from .antiguedad import de_contrato
    from .tarifas import calcular_tarifas

    salario = c.calcular_salario_escala()
    tarifas = calcular_tarifas(salario)
    vence = c.fecha_vencimiento
    bloques = [
        _bloque('Contrato',
                ('Exp. Laboral', c.no_expediente), ('Tipo de Contrato', c.tipo),
                ('Motivo de Contrato', c.motivo), ('Fecha de alta', c.fecha_alta),
                ('Fecha Cargo Actual', c.fecha_cargo_actual),
                ('F. Alta Ininterrumpida', c.fecha_alta_entidad),
                ('Años de servicio', de_contrato(c).total if c.fecha_alta_entidad else None),
                ('Duración', '%s días' % c.duracion if c.duracion is not None else None),
                ('Vence', vence), ('Registro Militar', c.reg_militar)),
        _puesto(c),
        _bloque('Salario',
                ('Tipo de Salario', c.get_tipo_salario_display()), ('Salario Escala', _dinero(salario)),
                ('Tarifa Horaria', _tarifa(tarifas['tarifa'])),
                ('Tarifa Horas Extras', _tarifa(tarifas['extras'])),
                ('Pago Años de Servicio', _dinero(c.importe_annos_servicio)),
                ('Maestría', _dinero(c.importe_maestria)), ('Doctorado', _dinero(c.importe_doctorado)),
                ('Instructor', _dinero(c.importe_instructor)), ('CNCI', _dinero(c.importe_cnci)),
                ('Otros (suma de los cinco)', _dinero(c.importe_otros)),
                # El mismo total del Movimiento de Nómina; no lleva nocturnidad ni CLA.
                ('Total (escala + otros)',
                 _dinero(None if salario is None else Decimal(str(salario)) + c.importe_otros))),
        _bloque('Condiciones',
                ('C. Formal', _resolucion(c.c_formal, c.c_formal_res)),
                ('Funcionario', _resolucion(c.funcionario, c.funcionario_res)),
                ('Designado', _resolucion(c.designado, c.designado_res)),
                ('De Confianza', _resolucion(c.de_confianza, c.confianza_res)),
                ('Trab. a distancia', c.trabajo_distancia), ('Teletrabajo', c.teletrabajo),
                ('Pluriempleo', c.pluriempleo), ('Jubilado Recontratado', c.jubilado_recontratado),
                ('CLA', c.cla), ('Nocturnidad (1)', c.nocturnidad_1), ('Nocturnidad (2)', c.nocturnidad_2)),
    ]
    if c.profesional:
        bloques.append(_bloque(
            'Chofer Profesional', ('Venc. Licencia', c.fecha_vence_lic),
            ('Venc. Recalificación', c.fecha_vence_recal), ('Venc. Seguro', c.fecha_vence_seg)))
    if c.mision:
        bloques.append(_bloque('Misión', ('País', c.pais), ('Días', c.mision_dias),
                               ('Importe', _dinero(c.mision_importe))))
    return bloques


def _de_baja(b):
    return [
        _bloque('Baja',
                ('Exp. Laboral', b.no_expediente), ('Fecha de baja', b.fecha_baja),
                ('Causa', b.causa_baja.descripcion if b.causa_baja_id else None),
                ('Fecha de alta', b.fecha_alta), ('F. Alta Ininterrumpida', b.fecha_alta_entidad),
                ('Tipo de Contrato', b.tipo), ('Actividad que realizaba', b.actividad_realizada),
                ('Observaciones de la Baja', b.observaciones)),
        _puesto(b),
    ]


def datos_de_persona(aspirante, registro=None):
    """`{'personales', 'contrato', 'es_baja', 'registro'}`. Los dos primeros son listas de
    bloques `(título, [(rótulo, valor)])` con todo en texto; `contrato` sale vacío para
    un aspirante. `registro`: el `contrato_de()` ya leído, para no pedirlo dos veces."""
    registro = registro or contrato_de(aspirante)
    es_baja = isinstance(registro, CBaja)
    if registro is None:
        contrato = []
    else:
        contrato = _de_baja(registro) if es_baja else _de_alta(registro)
    return {'personales': _personales(aspirante), 'contrato': contrato,
            'es_baja': es_baja, 'registro': registro}


def cabecera_de_persona(datos):
    """Lo que se lee de un vistazo en «Ver datos» del PC: `{'cargo', 'unidad', 'estado',
    'tipo', 'cifras'}`. Sale de lo que ya preparó `datos_de_persona`: no consulta ni calcula."""
    todo = {rotulo: valor for _, filas in datos['personales'] + datos['contrato'] for rotulo, valor in filas}
    if not datos['contrato']:
        estado, cifras = 'Aspirante', ('Edad', 'Nivel Educacional', 'Especialidad', 'Municipio')
    elif datos['es_baja']:
        estado, cifras = 'Baja', ('Exp. Laboral', 'Fecha de alta', 'Fecha de baja', 'Causa')
    else:
        # Un contrato que no vence enseña desde cuándo está.
        estado, cifras = 'Activo', ('Exp. Laboral', 'Años de servicio', 'Total (escala + otros)',
                                    'Fecha de alta' if todo['Vence'] == VACIO else 'Vence')

    def o_nada(rotulo):
        valor = todo.get(rotulo, VACIO)
        return '' if valor == VACIO else valor
    return {'cargo': o_nada('Cargo'), 'unidad': o_nada('Unidad Organizativa'), 'estado': estado,
            'tipo': o_nada('Tipo de Contrato'), 'cifras': [(rotulo, todo[rotulo]) for rotulo in cifras]}
