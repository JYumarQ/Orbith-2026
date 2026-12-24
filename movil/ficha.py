"""La ficha de una persona en el teléfono. Los datos son los de «Ver datos» del PC
(`contratos.datos_persona`) y las etapas, las de su histórico."""

import json

from django.http import Http404
from django.urls import reverse

from contratos.datos_persona import datos_de_persona
from contratos.permisos import puede_ver_persona
from contratos.views import SIN_FECHA, historico_trabajador

from .hojas import hoja

COLORES = {'Alta Inicial': '#059669', 'Recontratación': '#2563eb', 'Movimiento Salario': '#b45309',
           'Movimiento Cargo': '#ea580c', 'Baja': '#e11d48'}
COLOR_EXTERNO = '#64748b'

DATOS_DE_ETAPA = (('Unidad', 'unidad'), ('Departamento', 'departamento'), ('Cargo', 'cargo'),
                  ('Salario', 'salario'))

# Los tres importes de arriba: cómo se llaman en la ficha y en «Ver datos».
SALARIO = (('Salario Escala', 'Salario Escala'), ('Otros', 'Otros (suma de los cinco)'),
           ('Total', 'Total (escala + otros)'))


def exigir_persona(request, aspirante_id):
    """404 y no 403 para una persona ajena: no confirma que exista."""
    if not puede_ver_persona(request.user, aspirante_id):
        raise Http404('Persona ajena.')


def _periodo(etapa):
    fin = etapa['fecha_fin']
    if etapa['fecha_inicio_str'] == SIN_FECHA:
        return SIN_FECHA
    if fin == 'Actualidad':
        return 'Desde el %s hasta hoy' % etapa['fecha_inicio_str']
    if fin == SIN_FECHA:
        return 'Desde el %s' % etapa['fecha_inicio_str']
    if not fin or fin == 'Cerrado':
        return etapa['fecha_inicio_str']
    return 'Del %s al %s' % (etapa['fecha_inicio_str'], fin)


def _etapa(etapa):
    if etapa.get('es_cambio_externo'):
        datos = [('Cambio', etapa['descripcion']), ('Antes', etapa['valor_anterior']),
                 ('Después', etapa['valor_nuevo']), ('Motivo', etapa['motivo'])]
    else:
        datos = [(rotulo, etapa.get(clave)) for rotulo, clave in DATOS_DE_ETAPA]
    numero = etapa.get('id')
    return {**etapa, 'periodo': _periodo(etapa),
            'bajar': hoja('%s del %s' % (etapa['evento'], etapa['fecha_inicio_str']),
                          ('Word', reverse('movil:bajar_movimiento', args=[numero])),
                          clave='hoja-etapa-%s' % numero) if numero else None,
            'color': COLORES.get(etapa['evento'], COLOR_EXTERNO),
            'datos': [(rotulo, valor) for rotulo, valor in datos if valor not in (None, '', '---')]}


def datos_ficha(request, aspirante):
    datos = datos_de_persona(aspirante)
    registro, es_baja = datos['registro'], datos['es_baja']
    # Los datos de arriba salen de los mismos bloques, ya escritos.
    por_bloque = {titulo: dict(filas) for titulo, filas in datos['personales'] + datos['contrato']}
    cargo = por_bloque.get('Cargo', {})
    contrato = por_bloque.get('Baja' if es_baja else 'Contrato', {})
    salario = por_bloque.get('Salario', {})
    etapas = json.loads(historico_trabajador(request, aspirante.pk).content)['data']
    return {
        'persona': aspirante,
        'nombre': por_bloque['Identidad']['Nombre y apellidos'],
        'carne': por_bloque['Identidad']['Carnet de Identidad'],
        'es_baja': es_baja,
        'fecha_baja': registro.fecha_baja if es_baja else None,
        'cargo': cargo.get('Cargo'), 'unidad': cargo.get('Unidad Organizativa'),
        'departamento': cargo.get('Departamento'),
        'tipo_contrato': contrato.get('Tipo de Contrato'), 'expediente': contrato.get('Exp. Laboral'),
        'fecha_alta': contrato.get('Fecha de alta') if registro and registro.fecha_alta else None,
        'annos_servicio': contrato.get('Años de servicio'),
        # Una baja no tiene bloque de salario: no lo enseña.
        'salario': [(corto, salario[rotulo]) for corto, rotulo in SALARIO if rotulo in salario],
        'personales': datos['personales'], 'contrato': datos['contrato'],
        'historico': [_etapa(e) for e in reversed(etapas)],
        'contrato_pk': registro.pk if registro and not es_baja else None,
        'bajar': hoja('Histórico laboral', ('PDF', reverse('movil:bajar_historico', args=[aspirante.pk])))
        if etapas else None,
    }
