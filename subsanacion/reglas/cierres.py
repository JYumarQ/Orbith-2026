"""Reglas del módulo de Cierres.

El estado de cada unidad ya está calculado y materializado en
`cierres.EstadoCierreUnidad`, así que esta regla no recalcula nada: lee esa
tabla, que es exactamente para lo que existe.

POR QUÉ NO ES UNA DUPLICIDAD DEL AVISO QUE YA HAY
--------------------------------------------------
El barrido diario de Cierres (`cierres.servicios.barrido_diario`) ya avisa a las
unidades que no declaran. Pero una notificación se lee y desaparece.

Un hallazgo de Subsanación es otra cosa: persiste hasta que se resuelve, sale en
el panel sin que nadie lo lance, se puede silenciar con motivo y queda en el
histórico. Son dos superficies distintas para el mismo hecho, igual que CTR-016
convive con la validación del formulario de contrato.
"""

from ..constantes import CRITICIDAD_MEDIA, CRITICIDAD_ALTA, MODULO_CONFIGURACION, TAMANO_LOTE
from .base import HallazgoDetectado, ReglaBase


class UnidadSinDeclararElCierre(ReglaBase):
    """Unidades que pasaron el día 25 sin declarar el cierre del mes en curso.

    Las Direcciones Principales no declaran (su estado se deriva del de sus
    hijas) y las unidades sin cargos nunca quedan Desactualizadas
    (`cierres.servicios.calcular_estado`). Desde el 08-12-2026 todas las demás
    están obligadas, hayan declarado alguna vez o no. El hallazgo desaparece al
    declarar o cuando Orbith cierra el mes automáticamente.
    """

    codigo = 'CIE-001'
    enlace_url = 'list_cierres'
    enlace_etiqueta = 'Abrir Cierres'
    nombre = 'Unidad que no declaró su cierre mensual'
    modulo = MODULO_CONFIGURACION
    criticidad = CRITICIDAD_MEDIA
    modelo = 'strorganizativa.UnidadOrganizativa'

    descripcion = (
        'Busca las unidades organizativas que pasaron el día 25 sin declarar el '
        'cierre del mes en curso.')
    causa_probable = (
        'Nadie de esa unidad entró a declarar entre los días 20 y 25, aunque '
        'Orbith avisa a sus moderadores.')
    impacto = (
        'El cierre queda fuera de plazo. Si no se declara antes de que termine el '
        'mes, Orbith la cierra automáticamente con los datos que tenga, aunque no '
        'estén al día.')
    solucion = (
        'Revise la plantilla de esa unidad y declárela desde el Gestor de '
        'Plantilla antes de que termine el mes.')

    def ejecutar(self, contexto):
        from cierres.models import EstadoUnidad

        estados = (self.obtener_modelo()._default_manager
                   .select_related('estado_cierre', 'tipo')
                   .filter(estado_cierre__estado=EstadoUnidad.DESACTUALIZADA)
                   .exclude(tipo__es_principal=True)
                   .iterator(chunk_size=TAMANO_LOTE))

        for unidad in estados:
            estado = unidad.estado_cierre
            periodo = estado.periodo_pendiente
            if periodo is None:
                continue

            yield HallazgoDetectado(
                object_id=str(unidad.pk),
                # El período forma parte de la clave: si la unidad se pone al día
                # con agosto pero sigue debiendo septiembre, es otro hallazgo.
                clave_extra=periodo.clave,
                titulo=f'{unidad.descripcion} · sin declarar el cierre de {periodo.etiqueta}',
                detalle=(
                    f'La unidad no declaró su cierre de {periodo.etiqueta} y el '
                    f'plazo ya venció. Si no lo declara antes de fin de mes, '
                    f'Orbith la cerrará automáticamente.'),
                # `meses_pendientes` NO entra en `datos`: crece cada mes que pasa y
                # movería la huella del hallazgo, devolviendo a Pendiente uno ya
                # silenciado sin que el problema haya cambiado.
                datos={
                    'unidad': unidad.descripcion,
                    'periodo_sin_declarar': periodo.etiqueta,
                    'estado': 'Desactualizada',
                },
                unidad_organizativa_id=unidad.pk,
            )
