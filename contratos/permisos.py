"""Control de alcance del módulo de Contratos.

Mismo reparto que `cierres/permisos.py` y `subsanacion/permisos.py`: el
Administrador ve toda la empresa; el Moderador solo los contratos de las
Unidades Organizativas que tiene asignadas en `CustomUser.unidades`. A
diferencia de Subsanación, aquí el Observador se trata como el Dashboard
general: ve todo igual que el Administrador —porque el listado de Contratos es
informativo (no expone acciones de edición) y así lo pidió RRHH— salvo que el
Administrador le haya asignado unidades, en cuyo caso queda acotado a ellas.
Esa decisión no se toma aquí: vive en `usuarios.alcance` y la aplica
`contratos.filtros.contratos_visibles()`.

`CustomUser.save()` fuerza `is_superuser=True`/`es_admin` en los
administradores, así que `es_moderador()` los excluye explícitamente para que
un admin no pase por los dos roles a la vez (mismo detalle documentado en
`cierres/permisos.py`).

`puede_ver_persona()` (23-12-2026) decide quién CONSULTA los datos de una persona por
su número: histórico, su PDF, «Ver datos», detalle y documento de un movimiento y Word
del contrato, en el PC y en el teléfono. No cubre las demás pantallas del PC.
`exigir_editar_persona()` (24-12-2026) decide quién abre los formularios de datos
personales, contrato y movimiento.
"""

from django.core.exceptions import PermissionDenied
from django.db.models import Q

MENSAJE_PERSONA_AJENA = 'Esta persona no pertenece ni perteneció a tus unidades.'
MENSAJE_TRABAJA_EN_OTRA = ('Esta persona trabaja en otra unidad. Sus datos solo los cambian un '
                           'Administrador o el Moderador de esa unidad.')


def es_administrador(usuario):
    if not getattr(usuario, 'is_authenticated', False):
        return False
    return bool(usuario.is_superuser or getattr(usuario, 'es_admin', False))


def es_moderador(usuario):
    if not getattr(usuario, 'is_authenticated', False):
        return False
    return bool(getattr(usuario, 'es_moderador', False)) and not es_administrador(usuario)


def puede_ver_persona(usuario, aspirante_id):
    """¿Puede `usuario` abrir los datos de esta persona?

    Sí, si está o ESTUVO en alguna de sus unidades (contrato, baja o movimiento); en ese
    caso la ve completa, con sus etapas en otras unidades. Las unidades son las del
    Gestor: cuentan las subunidades y el permiso «Gestor de plantilla completo». Quien
    nunca ha tenido contrato (un aspirante) no es de ninguna unidad: lo ven todos, como
    en la Lista de Aspirantes.
    """
    from strorganizativa.permisos import unidades_visibles
    from usuarios.alcance import ve_toda_la_empresa

    from .models import CAlta, CBaja, TMovimiento

    if not getattr(usuario, 'is_authenticated', False):
        return False
    if ve_toda_la_empresa(usuario):
        return True
    if not aspirante_id:
        return False

    altas = CAlta.objects.filter(aspirante_id=aspirante_id)
    bajas = CBaja.objects.filter(aspirante_id=aspirante_id)
    # Algunos movimientos solo están enlazados por su contrato.
    movimientos = TMovimiento.objects.filter(
        Q(aspirante_id=aspirante_id) | Q(contrato__aspirante_id=aspirante_id))

    unidades = unidades_visibles(usuario).values('pk')
    en_sus_unidades = Q(cargo__departamento__unidad_organizativa__in=unidades)
    if (altas.filter(en_sus_unidades).exists() or bajas.filter(en_sus_unidades).exists()
            or movimientos.filter(Q(unidad_nueva_fk__in=unidades)
                                  | Q(unidad_anterior_fk__in=unidades)).exists()):
        return True
    return not (altas.exists() or bajas.exists() or movimientos.exists())


def trabaja_en_otra_unidad(usuario, aspirante_id):
    """¿Es un Moderador y esa persona TRABAJA hoy en una unidad que no es suya?

    Un aspirante o una baja no trabajan en ninguna: siguen abiertos a todos los
    moderadores, porque cualquiera puede contratarlos (24-12-2026).
    """
    from strorganizativa.permisos import unidades_visibles

    from .models import CAlta

    if not es_moderador(usuario):
        return False
    con_unidad = CAlta.objects.filter(
        aspirante_id=aspirante_id, cargo__departamento__unidad_organizativa__isnull=False)
    return (con_unidad.exists() and not con_unidad.filter(
        cargo__departamento__unidad_organizativa__in=unidades_visibles(usuario)).exists())


def exigir_editar_persona(usuario, aspirante_id):
    if trabaja_en_otra_unidad(usuario, aspirante_id):
        raise PermissionDenied(MENSAJE_TRABAJA_EN_OTRA)


def exigir_ver_persona(usuario, aspirante_id):
    """Como `puede_ver_persona`, pero corta la petición con un 403."""
    if not puede_ver_persona(usuario, aspirante_id):
        raise PermissionDenied(MENSAJE_PERSONA_AJENA)
