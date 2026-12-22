import logging
import threading
from decimal import Decimal
from django.contrib.contenttypes.models import ContentType
from django.core.signals import request_started
from django.db import models
from django.db.models.signals import post_delete, post_save
from bolsa.models import Aspirante
from strorganizativa.models import CargoPlantilla, UnidadOrganizativa
from nomencladores.models import (NTridente, NSalario, NCausaAltaBaja, NTipoContrato,
                                  NMotivoContrato, NImporteGradoCientifico)
from django.core.validators import MaxValueValidator, MinValueValidator
from datetime import timedelta
from django.utils import timezone
from auditoria.models import Base
from auditoria.registro_automatico import cambios_derivados, sin_auditoria_automatica
from django.core.exceptions import ValidationError
from contratos.salarios import calcular_salario


logger = logging.getLogger(__name__)


# ==================== CACHÉ DE LA ESCALA SALARIAL ====================
# `NSalario` es un nomenclador diminuto (una fila por combinación grupo/rol/tridente)
# que antes se consultaba UNA VEZ POR CONTRATO desde `_buscar_monto_salario`. En el
# dashboard eso producía 14 consultas idénticas por carga, y en el listado de
# contratos una por fila.
#
# La caché es por PETICIÓN (`threading.local` + `request_started`), no global: así no
# puede sobrevivir a un rollback de transacción — un caché de módulo dejaría datos de
# un test revertido visibles para el siguiente. Dentro de una misma petición también
# se invalida si alguien edita la escala.
_local_escala = threading.local()


def _obtener_escala_salarial():
    """`{(grupo_escala_id, rol_id, tridente_id): monto}` de toda la escala."""
    escala = getattr(_local_escala, 'valores', None)
    if escala is None:
        escala = {
            (grupo_id, rol_id, tridente_id): monto
            for grupo_id, rol_id, tridente_id, monto in NSalario.objects.values_list(
                'grupo_escala_id', 'rol_id', 'tridente_id', 'monto')
        }
        _local_escala.valores = escala
    return escala


_local_grados = threading.local()


def _obtener_importes_de_grado():
    """`{'MC': importe, 'DC': importe}` del nomenclador, una consulta por petición
    (mismo criterio que la escala salarial de arriba)."""
    importes = getattr(_local_grados, 'valores', None)
    if importes is None:
        importes = dict(NImporteGradoCientifico.objects.values_list('grado', 'importe'))
        _local_grados.valores = importes
    return importes


def invalidar_importes_de_grado(**kwargs):
    _local_grados.valores = None


request_started.connect(invalidar_importes_de_grado, dispatch_uid='contratos_importes_grado')
post_save.connect(invalidar_importes_de_grado, sender=NImporteGradoCientifico, dispatch_uid='contratos_grado_save')
post_delete.connect(invalidar_importes_de_grado, sender=NImporteGradoCientifico, dispatch_uid='contratos_grado_delete')


# --- Modo «corrección del histórico» (editor del histórico, 24-10-2026) ---------
# Mientras el editor guarda, borrar un movimiento o un contrato NO es una baja ni
# un «vaciado» del histórico: es corregir un error. Así que se apagan los dos
# automatismos pensados para esos casos (el cierre automático de
# `_al_eliminar_movimiento` y el aviso de baja de `CAlta.delete`). El editor deja
# a la persona en el estado que corresponde y audita cada cambio con su motivo.
import contextlib as _contextlib
import contextvars as _contextvars

_CORRECCION_HISTORICO = _contextvars.ContextVar('correccion_historico', default=False)


@_contextlib.contextmanager
def correccion_de_historico():
    token = _CORRECCION_HISTORICO.set(True)
    try:
        yield
    finally:
        _CORRECCION_HISTORICO.reset(token)


def en_correccion_de_historico():
    return _CORRECCION_HISTORICO.get()


def invalidar_escala_salarial(**kwargs):
    _local_escala.valores = None


request_started.connect(invalidar_escala_salarial, dispatch_uid='contratos_escala_salarial')
post_save.connect(invalidar_escala_salarial, sender=NSalario, dispatch_uid='contratos_escala_save')
post_delete.connect(invalidar_escala_salarial, sender=NSalario, dispatch_uid='contratos_escala_delete')


# Los movimientos de baja se crean DELIBERADAMENTE sin contrato (véase la creación del
# movimiento de baja en `contratos/views.py`), porque el contrato se borra justo después.
# Es el diseño del histórico inmutable, no un defecto, así que el reenganche los excluye.
#
# Se compara por el texto porque `TMovimiento.tipo_movimiento` es un CharField libre, sin
# `choices`. Si algún día ese literal cambia en views.py, hay que cambiarlo aquí también
# (y en `subsanacion/reglas/nomina.py`, que tiene su propia copia por el mismo motivo).
TIPO_MOVIMIENTO_BAJA = 'Baja'


def movimientos_con_cambio_de_plaza(movimientos):
    """Los movimientos de nómina que cambian la PLAZA: el cargo, el departamento o la
    unidad (decisión del usuario, 08-12-2026). Son los que mueven la «Fecha Cargo
    Actual»; los demás (salario, renovación, jornada, años de servicio…) no.

    Compara los TEXTOS que guardó el movimiento antes y después, sin mayúsculas ni
    espacios a los lados: así vale también para movimientos antiguos, que no siempre
    tienen el enlace a la unidad. Las altas, recontrataciones y bajas no cuentan.
    """
    from django.db.models import F, Q, Value
    from django.db.models.functions import Coalesce, Lower, Trim

    def texto(campo):
        return Lower(Trim(Coalesce(campo, Value(''))))

    return (movimientos
            .exclude(tipo_movimiento__icontains='alta')
            .exclude(tipo_movimiento__icontains='baja')
            .exclude(tipo_movimiento__icontains='recontrat')
            .annotate(_cargo_antes=texto('cargo_anterior'), _cargo_despues=texto('cargo_nuevo'),
                      _depto_antes=texto('departamento_anterior'), _depto_despues=texto('departamento_nuevo'),
                      _unidad_antes=texto('unidad_anterior'), _unidad_despues=texto('unidad_nueva'))
            .filter(~Q(_cargo_antes=F('_cargo_despues')) | ~Q(_depto_antes=F('_depto_despues'))
                    | ~Q(_unidad_antes=F('_unidad_despues'))))


#?CONTRATO
class ContratoBase(Base):
    
    aspirante = models.ForeignKey(Aspirante, on_delete=models.RESTRICT, related_name="%(class)s_contratos")
    no_expediente = models.CharField(
        max_length=5, 
        unique=True,
        verbose_name="No. Expediente"
    )
    #?CONTRATO
    tipo = models.ForeignKey(
        NTipoContrato, 
        on_delete=models.RESTRICT, 
        null=True,  # Para que no de error la migración inicial
        blank=True,
        verbose_name="Tipo de Contrato"
    )

    motivo = models.ForeignKey(
        NMotivoContrato,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        verbose_name="Motivo de Contrato"
    )
    
    cargo = models.ForeignKey(CargoPlantilla, on_delete=models.RESTRICT, blank=True, null= True)
    
    # Nomenclador desde el 08-12-2026 (antes, lista fija MTT / Imprescindible / BPD /
    # No Incorporado; ver `contratos.0032`). PROTECT: un valor en uso no se borra.
    reg_militar = models.ForeignKey(
        'nomencladores.NRegistroMilitar', on_delete=models.PROTECT, blank=True, null=True,
        related_name='+', verbose_name='Registro Militar')
        
    #?CHOFER
    profesional = models.BooleanField(default=False)

    # La Misión (`mision`, `pais`, días e importe) vive solo en `CAlta`: es un
    # dato del contrato vigente. Estaba aquí y por eso `CBaja` tenía también
    # esas columnas, que nunca se rellenaban (la baja no las copia).


    class Meta:
        verbose_name = ("Contrato")
        verbose_name_plural = ("Contratos")
        abstract = True
        
    
    def __str__(self):
        return self.aspirante.nombre

class CAlta(ContratoBase):
    
    duracion = models.IntegerField(null=True, blank=True)
    
     #?CALIFICACION
    c_formal = models.BooleanField(default=False)    
    
    c_formal_res = models.TextField(max_length=7, null=True, blank=True)    
    funcionario_res = models.TextField(max_length=7, null=True, blank=True)    
    designado_res = models.TextField(max_length=7, null=True, blank=True)
    confianza_res = models.TextField(max_length=7, null=True, blank=True)

    #?MODALIDAD DE TRABAJO (decisión de RRHH del 24-10-2026). Pueden coincidir
    # entre sí mientras no haya otra indicación.
    trabajo_distancia = models.BooleanField(default=False, verbose_name='Trab. a distancia')
    teletrabajo = models.BooleanField(default=False, verbose_name='Teletrabajo')
    pluriempleo = models.BooleanField(default=False, verbose_name='Pluriempleo')
    
    #?SALARIO
    tipo_salario = models.CharField(max_length=3, choices=[
        ('FIJ', 'Fijo'),
        ('DIN', 'Dinámico')
    ], default='DIN')

    # Sin campo «rol»: el rol de pago es del CARGO que ocupa (`cargo.rol`, se define
    # en el Gestor de cargos), no del contrato. Hasta el 23-10-2026 había una copia
    # aquí que un movimiento de nómina dejaba con el rol del cargo anterior, y el Word
    # del contrato salía con el salario de ese rol (migración 0022).

    tridente = models.ForeignKey(
        NTridente,
        on_delete=models.RESTRICT,
        blank=True,
        null= True
        )
    # Los cuatro importes que se suman al salario (Maestría, Doctorado, CNCI e
    # Instructor) NO se guardan en el contrato desde el 23-10-2026: el nomenclador
    # manda. Se leen con `importe_maestria`, `importe_doctorado`, `importe_cnci` e
    # `importe_instructor` (abajo). La nómina ya emitida no cambia porque la
    # Pre-Nómina y los cierres congelan su propia copia al emitirse. Los importes
    # tecleados a mano antes de existir el nomenclador que no encajaron con
    # ninguna entrada quedaron en `ImporteSinNomenclador` (migración 0024).
    #
    # Qué entrada del nomenclador se eligió. PROTECT: una entrada que usan
    # contratos no se puede borrar (se edita su importe o se cambian antes).
    instructor_nomenclador = models.ForeignKey(
        'nomencladores.NPagoAdicional',
        on_delete=models.PROTECT, null=True, blank=True,
        related_name='contratos_instructor',
        verbose_name='Instructor (nomenclador)')
    cnci_nomenclador = models.ForeignKey(
        'nomencladores.NPagoAdicional',
        on_delete=models.PROTECT, null=True, blank=True,
        related_name='contratos_cnci',
        verbose_name='CNCI (nomenclador)')
    
    
    # El campo `jornada` (FK a NJornada) se eliminó: ningún contrato lo tenía
    # relleno y el nomenclador estaba vacío y sin interfaz. El tipo de jornada de
    # cada trabajador se gestiona ahora en Pre-Nómina → Calendario.

    cla = models.ForeignKey(
        'nomencladores.NCondicionLaboralAnormal', 
        on_delete=models.RESTRICT, 
        null=True, blank=True, 
        related_name='contratos_cla',
        verbose_name="Condición Laboral Anormal (CLA)"
    )
    nocturnidad_1 = models.ForeignKey(
        'nomencladores.NCondicionLaboralAnormal', 
        on_delete=models.RESTRICT, 
        null=True, blank=True, 
        related_name='contratos_noct1',
        verbose_name="Nocturnidad 1"
    )
    nocturnidad_2 = models.ForeignKey(
        'nomencladores.NCondicionLaboralAnormal', 
        on_delete=models.RESTRICT, 
        null=True, blank=True, 
        related_name='contratos_noct2',
        verbose_name="Nocturnidad 2"
    )

    fecha_vence_lic = models.DateField(null=True, blank=True)
    fecha_vence_recal = models.DateField(null=True, blank=True)
    fecha_vence_seg = models.DateField(null=True, blank=True)
    
    fecha_alta = models.DateField(null=True, blank=True)
    fecha_alta_entidad = models.DateField(null=True, blank=True)
    # Fecha de antigüedad (08-12-2026): la F. Alta Ininterrumpida menos los años
    # anteriores. De ella salen los años cumplidos y el aniversario que sube el pago.
    # Dato derivado: lo guarda `contratos.antiguedad.recalcular()`; no se edita.
    fecha_antiguedad = models.DateField(null=True, blank=True, editable=False,
                                        verbose_name='Fecha de antigüedad')
    # Sin uso desde el 21-12-2026: guardaba el último cambio de los años cumplidos que
    # no vino de un aniversario para que CTR-025 pidiera un movimiento de nómina, y ese
    # aviso se quitó. Se deja el campo para no cambiar la base.
    ajuste_antiguedad = models.JSONField(null=True, blank=True, editable=False)

    jubilado_recontratado = models.BooleanField(default=False)
    en_proceso_movimiento = models.BooleanField(default=False, verbose_name="En Proceso de Movimiento")

    #?MISION
    # País, días e importe solo tienen sentido con `mision` activa: el formulario
    # los vacía al apagarla. Pueden quedar vacíos (el dato puede llegar después
    # del alta) y Subsanación los reclama: CTR-014 el país, CTR-021 días e importe.
    mision = models.BooleanField(default=False, verbose_name="Misión")
    pais = models.CharField(max_length=100, null=True, blank=True, verbose_name="País")
    mision_dias = models.PositiveIntegerField(
        null=True, blank=True,
        validators=[MaxValueValidator(9999)],
        verbose_name="Días de misión")
    mision_importe = models.DecimalField(
        max_digits=9, decimal_places=2,
        null=True, blank=True,
        validators=[MinValueValidator(Decimal('0.00'))],
        verbose_name="Importe de misión")

    salario_actual = models.DecimalField(
        max_digits=10, decimal_places=2,
        null=True, blank=True, editable=False,
        verbose_name="Salario actual (calculado)",
        help_text="Se recalcula automáticamente en cada guardado. No editar a mano."
    )

    def clean(self):
        super().clean()
        
        # 1. Regla de Exclusividad: No pueden ser iguales
        if self.nocturnidad_1 and self.nocturnidad_2:
            if self.nocturnidad_1_id == self.nocturnidad_2_id:
                raise ValidationError({
                    'nocturnidad_2': "Las dos nocturnidades seleccionadas deben ser diferentes."
                })

        # 2. Blindaje de Seguridad (Lógica limpia)
        for campo in ['nocturnidad_1', 'nocturnidad_2']:
            condicion = getattr(self, campo)
            # Comprobación directa y optimizada
            if condicion and condicion.nocturnidad_id is None:
                raise ValidationError({
                    campo: f"La condición '{condicion.nombre}' no tiene una nocturnidad configurada."
                })

        # 3. UN CARGO FUERA DE PLANTILLA NO ADMITE CONTRATOS QUE OCUPEN PLAZA
        #
        # La regla ya la comprobaban el formulario (`CAltaForm.clean`) y el JS de
        # los tres modales, pero ahí no bastaba: el admin de Django usa su propio
        # formulario, y una importación o un script guardan el modelo directamente.
        # Por esas puertas entraban justo los contratos que Subsanación (CTR-020)
        # tiene que reclamar después. Aquí la regla vive donde vive el dato y la
        # cumple todo el que guarde un CAlta.
        #
        # Se comprueba por `_id` para no disparar una consulta cuando no hay cargo
        # ni tipo, que es el caso de un objeto a medio construir.
        if self.cargo_id and self.tipo_id:
            if self.tipo.ocupa_plaza and not self.cargo.en_plantilla:
                raise ValidationError({
                    'tipo': (
                        f'El cargo "{self.cargo}" está fuera de la plantilla aprobada, '
                        f'por lo que no admite contratos que ocupen plaza.'
                    )
                })
    class Meta:
        verbose_name = ("Alta")
        verbose_name_plural = ("Altas")
        constraints = [
            # Mitad de la "REGLA DE ORO" que SÍ se puede expresar en una CHECK de una
            # sola tabla: un salario Fijo nunca debe tener tridente. Protege incluso
            # contra escrituras que se saltan `save()` (bulk_update, SQL directo).
            #
            # La otra mitad (Cuadro ⇒ sin tridente) depende de NCargo.cat_ocupacional
            # vía `cargo__ncargo`, una tabla relacionada: PostgreSQL no permite un
            # CHECK entre tablas sin un trigger, así que esa mitad se queda a cargo
            # del "escudo" de `save()`, de `CAltaForm.clean()` y de la regla CTR-009
            # de Subsanación.
            models.CheckConstraint(
                condition=~models.Q(tipo_salario='FIJ', tridente__isnull=False),
                name='calta_fijo_sin_tridente',
            ),
        ]

    @staticmethod
    def actualizar_aspirante(doc_aspirante):
        # CAMBIO: Ahora actualizamos el ESTADO a 'ACTIVO'
        aspirante = Aspirante.objects.filter(doc_identidad = doc_aspirante).first()
        if aspirante:
            aspirante.estado = 'ACTIVO'
            # Consecuencia del alta: la Auditoría ya registra la creación del contrato.
            with cambios_derivados():
                aspirante.save()
        
    @staticmethod
    def actualizar_plantilla(cargo_id):
        """Recalcula la cantidad cubierta del cargo contando los contratos reales."""
        cargo = CargoPlantilla.objects.filter(pk=cargo_id).first()
        if cargo:
            with cambios_derivados():
                cargo.refrescar_conteo_plazas()
        
    @staticmethod
    def _buscar_monto_salario(grupo_escala_id, rol_id, tridente_id):
        """Busca el monto de una combinación de la escala. None si no existe la fila.

        La clave usa los `_id` directamente, así que `rol_id=None` corresponde a un
        cuadro (sin tridente) o a la escala del grupo sin rol concreto — el mismo
        criterio que el `rol IS NULL` de la consulta que había antes aquí.

        Lee de `_obtener_escala_salarial()` (una sola consulta por petición) en vez de
        consultar la base de datos en cada llamada.
        """
        return _obtener_escala_salarial().get((grupo_escala_id, rol_id, tridente_id))

    def calcular_salario_escala(self):
        """Salario de escala de este contrato, o None si no se puede calcular.

        El árbol de decisión vive en `contratos/salarios.py`, que es la única fuente de
        verdad del cálculo. Aquí solo se extraen los datos del contrato y se delega, de
        modo que el módulo de Subsanación pueda usar EXACTAMENTE el mismo cálculo sin
        consultar la base de datos por cada fila.
        """
        try:
            cargo = self.cargo
            ncargo = cargo.ncargo if cargo else None

            return calcular_salario(
                tipo_salario=self.tipo_salario,
                tiene_cargo=bool(cargo),
                es_cuadro=bool(ncargo.es_cuadro) if ncargo else False,
                grupo_escala_id=ncargo.grupo_escala_id if ncargo else None,
                rol_id_cargo=cargo.rol_id if cargo else None,
                tridente_id=self.tridente_id,
                salario_basico=ncargo.salario_basico if ncargo else None,
                buscar_monto=self._buscar_monto_salario,
            )
        except Exception as e:
            # Se devuelve None para no romper listados ni informes, pero el error se
            # registra: antes cualquier fallo de cálculo desaparecía sin rastro.
            logger.exception("No se pudo calcular el salario de escala del contrato %s: %s", self.pk, e)
            return None

    # ---- Importes que se suman al salario: siempre del nomenclador ----

    def _importe_de_grado(self, grado):
        if not self.aspirante_id or self.aspirante.grado_cientifico != grado:
            return Decimal('0.00')
        return _obtener_importes_de_grado().get(grado) or Decimal('0.00')

    @property
    def importe_maestria(self):
        """Importe de Maestría si el trabajador es Máster (nomenclador), si no 0."""
        return self._importe_de_grado('MC')

    @property
    def importe_doctorado(self):
        """Importe de Doctorado si el trabajador es Doctor (nomenclador), si no 0."""
        return self._importe_de_grado('DC')

    @property
    def importe_cnci(self):
        """Importe de la entrada de CNCI elegida, o 0."""
        return self.cnci_nomenclador.importe if self.cnci_nomenclador_id else Decimal('0.00')

    @property
    def importe_instructor(self):
        """Importe de la entrada de Instructor elegida, o 0."""
        return self.instructor_nomenclador.importe if self.instructor_nomenclador_id else Decimal('0.00')

    @staticmethod
    def recalcular_salarios(queryset):
        """Recalcula el salario guardado (`salario_actual`) de los contratos de
        `queryset` y devuelve los que cambiaron como `[(contrato, antes, despues)]`
        (lo necesita el registro de cambios externos).

        Hace falta cuando cambia algo de lo que depende el salario SIN guardar el
        contrato: el rol de un cargo en el Gestor de cargos o un importe de la escala
        salarial. Va con `update()` fila a fila (solo las que cambian) y no con
        `save()`: no es una edición del contrato, así que no debe disparar
        avisos, plazas ni Auditoría (que ya excluye `salario_actual`).
        """
        invalidar_escala_salarial()
        cambiados = []
        for contrato in queryset.select_related('aspirante', 'cargo__ncargo', 'cargo__rol'):
            nuevo = contrato.calcular_salario_escala()
            nuevo = Decimal(str(nuevo)).quantize(Decimal('0.01')) if nuevo is not None else None
            antes = contrato.salario_actual
            if nuevo != antes:
                CAlta.objects.filter(pk=contrato.pk).update(salario_actual=nuevo)
                contrato.salario_actual = nuevo
                cambiados.append((contrato, antes, nuevo))
        return cambiados

    @property
    def funcionario(self):
        return self.cargo.funcionario if self.cargo else False

    @property
    def designado(self):
        return self.cargo.designado if self.cargo else False

    @property
    def de_confianza(self):
        return self.cargo.de_confianza if self.cargo else False

    @property
    def fecha_para_antiguedad(self):
        """La fecha de la que salen los años de servicio y su pago (08-12-2026): la
        fecha de antigüedad guardada, es decir, la F. Alta Ininterrumpida menos los
        años anteriores (ver `contratos/antiguedad.py`). En un contrato que aún no se
        ha guardado (asistente de contratación) se calcula al momento."""
        if not self.fecha_alta_entidad:
            return None
        if self.pk and self.fecha_antiguedad:
            return self.fecha_antiguedad
        from .antiguedad import fecha_calculada
        return fecha_calculada(self)

    @property
    def importe_annos_servicio(self):
        """Pago por años de servicio a hoy (nomenclador), o 0 sin F. Alta Ininterrumpida."""
        from .annos_servicio import annos_y_pago
        _, pago = annos_y_pago(self.fecha_para_antiguedad)
        return pago or Decimal('0.00')

    @property
    def importe_otros(self):
        """«Otros» del movimiento de nómina (decisión de RRHH del 24-10-2026):
        grado científico (Maestría o Doctorado) + Instructor + CNCI + Años de
        servicio. El movimiento lo CONGELA al crearse (`TMovimiento.otros_*`)."""
        return (self.importe_maestria + self.importe_doctorado + self.importe_instructor
                + self.importe_cnci + self.importe_annos_servicio)

    def importe_otros_a(self, fecha):
        """«Otros» con los años de servicio que tiene a `fecha` (19-11-2026). El
        movimiento congela «A» a su fecha efectiva y «DE» al día anterior: así sale
        bien aunque se registre antes del aniversario."""
        from .annos_servicio import annos_y_pago
        _, pago = annos_y_pago(self.fecha_para_antiguedad, fecha)
        return self.importe_otros - self.importe_annos_servicio + (pago or Decimal('0.00'))
    
    @property
    def inicio_periodo(self):
        """Desde cuándo cuenta la duración del contrato.

        Desde la fecha efectiva del último movimiento que RENOVÓ el contrato
        (`TMovimiento.renueva_contrato`, decisión del 15-12-2026); sin ninguno, desde la
        fecha de alta. Del 18-11 al 15-12 contaba desde el último movimiento, fuera
        cual fuera: uno que solo cambiaba el salario alargaba el contrato. Antes del
        18-11 contaba siempre desde la fecha de alta y CTR-018 daba por vencidos
        contratos ya renovados. Usa `ultimo_movimiento` si viene anotado
        (`con_inicio_del_periodo`), para no hacer una consulta por contrato.
        """
        if 'ultimo_movimiento' in self.__dict__:
            ultimo = self.ultimo_movimiento
        elif self.pk:
            ultimo = (self.trazabilidad.filter(renueva_contrato=True)
                      .exclude(tipo_movimiento=TIPO_MOVIMIENTO_BAJA)
                      .order_by('-fecha_efectiva').values_list('fecha_efectiva', flat=True).first())
        else:
            ultimo = None
        fechas = [f for f in (self.fecha_alta, ultimo) if f]
        return max(fechas) if fechas else None

    @property
    def fecha_vencimiento(self):
        inicio = self.inicio_periodo
        if not inicio or self.duracion is None:
            return None
        return inicio + timedelta(days=self.duracion)

    @property
    def dias_restantes(self):
        venc = self.fecha_vencimiento
        if not venc:
            return None
        hoy   = timezone.localdate()
        delta = (venc - hoy).days
        return delta
        
    def get_director(self):
        if self.cargo and self.cargo.ncargo.cat_ocupacional != 'CDI' and self.cargo.ncargo.cat_ocupacional != 'CEJ':
            director = CAlta.objects.filter(cargo__ncargo__cat_ocupacional__in=['CDI','CEJ']).first()
            return director
        else:
            return 'Es Director' 
    
    

    @property
    def salario_total(self):
        """ ALIAS MÁGICO: Evita que el frontend falle al pedir 'salario_total' """
        return self.calcular_salario_escala()
    
    @property
    def fecha_ultima_accion(self):
        """Fecha del último evento del contrato: la mínima para darle de baja o para
        un nuevo movimiento. Es la misma que `fecha_efectiva_vigente()` (antes buscaba
        los movimientos por número de expediente y fallaba si se había corregido)."""
        return self.fecha_efectiva_vigente()

    @staticmethod
    def con_fecha_ultimo_movimiento(queryset):
        """Añade a cada contrato la fecha de su último movimiento en la MISMA consulta
        de la lista. Sin esto, `fecha_ultima_accion` hacía una consulta por fila en las
        listas de Contratos y del Gestor de Plantilla."""
        ultimo = (TMovimiento.objects.filter(contrato=models.OuterRef('pk'))
                  .order_by('-fecha_efectiva').values('fecha_efectiva')[:1])
        return queryset.annotate(fecha_ultimo_movimiento=models.Subquery(ultimo))

    def fecha_efectiva_vigente(self):
        """Fecha efectiva del último movimiento de nómina de ESTE contrato, contando
        el alta, que también es un movimiento («Alta Inicial»). Es la «Fecha
        Efectiva de Firma» que propone el Asistente de Exportación Legal para el
        Contrato de Trabajo y su Modificación (antes proponía siempre la de alta).

        Busca por el ENLACE del movimiento (`TMovimiento.contrato`), no por el
        número de expediente como `fecha_ultima_accion`: si el expediente se corrige
        después de crear un movimiento, el movimiento conserva el número viejo y
        por expediente dejaría de encontrarse (decisión de RRHH, 12-10-2026).
        Nunca devuelve una fecha anterior a la de alta del contrato."""
        if hasattr(self, 'fecha_ultimo_movimiento'):  # ya viene de la lista
            ultima = self.fecha_ultimo_movimiento
        else:
            ultima = self.trazabilidad.aggregate(ultima=models.Max('fecha_efectiva'))['ultima']
        if ultima and (not self.fecha_alta or ultima > self.fecha_alta):
            return ultima
        return self.fecha_alta

    @staticmethod
    def con_fecha_cargo_actual(queryset):
        """Añade a cada contrato la fecha de su último cambio de plaza en la MISMA
        consulta (listas, Excel de contratos, Informe inteligente): sin esto,
        `fecha_cargo_actual` haría una consulta por fila."""
        ultimo = (movimientos_con_cambio_de_plaza(TMovimiento.objects.filter(contrato=models.OuterRef('pk')))
                  .order_by('-fecha_efectiva', '-pk').values('fecha_efectiva')[:1])
        return queryset.annotate(fecha_ultimo_cambio_plaza=models.Subquery(ultimo))

    @property
    def fecha_cargo_actual(self):
        """«Fecha Cargo Actual» (decisión del usuario, 08-12-2026): desde cuándo ocupa
        la persona su plaza de hoy —cargo, departamento y unidad—.

        Es la fecha efectiva del último movimiento de nómina que cambió alguno de los
        tres (`movimientos_con_cambio_de_plaza`); si no hubo ninguno, la del Alta
        Inicial (`fecha_alta`). Los demás movimientos no la mueven. Es un dato
        CALCULADO: la fecha guardada del contrato sigue siendo la del Alta Inicial, que
        usan el histórico, la duración y los informes de altas.

        Nunca es anterior al Alta Inicial: los movimientos de ciclos anteriores que la
        recontratación engancha al contrato nuevo quedan antes de su alta.
        """
        if 'fecha_ultimo_cambio_plaza' in self.__dict__:  # ya viene de la lista
            cambio = self.fecha_ultimo_cambio_plaza
        elif self.pk:
            cambio = (movimientos_con_cambio_de_plaza(TMovimiento.objects.filter(contrato_id=self.pk))
                      .order_by('-fecha_efectiva', '-pk').values_list('fecha_efectiva', flat=True).first())
        else:
            cambio = None
        if cambio and (not self.fecha_alta or cambio > self.fecha_alta):
            return cambio
        return self.fecha_alta

    def movimientos_huerfanos_reenganchables(self):
        """Movimientos del histórico que son de este contrato pero quedaron sueltos.

        `TMovimiento.contrato` es SET_NULL a propósito: al dar de baja al trabajador se
        borra su CAlta y los movimientos sobreviven con el enlace en blanco. El problema
        aparece al recontratarlo reutilizando el mismo número de expediente: el contrato
        nuevo es OTRA fila, así que ese histórico anterior no vuelve solo y no aparece al
        abrir el histórico del trabajador desde su contrato.

        El criterio es deliberadamente estricto: mismo aspirante y mismo `no_expediente`
        EXACTO. No hay ambigüedad posible en el destino, porque `no_expediente` es único
        entre los contratos vivos, así que solo este contrato puede reclamarlos. Los
        movimientos de tipo «Baja» se excluyen: están sin contrato por diseño.

        Este método define el criterio en un solo sitio; lo usan tanto `save()` como el
        comando `reenganchar_movimientos`.
        """
        if not self.pk or not self.aspirante_id or not self.no_expediente:
            return TMovimiento.objects.none()

        return (TMovimiento.objects
                .filter(contrato__isnull=True,
                        aspirante_id=self.aspirante_id,
                        no_expediente=self.no_expediente)
                .exclude(tipo_movimiento__iexact=TIPO_MOVIMIENTO_BAJA))

    def propagar_expediente(self):
        """Lleva el expediente de este contrato a TODO lo de la persona.

        Decisión de RRHH del 24-10-2026: el número de expediente es único e
        irrepetible y una persona nunca tiene dos, aunque cause baja y la
        recontraten. Si se corrige es porque estaba mal, así que cambia en todas
        partes: sus movimientos de todos los ciclos, sus bajas, sus cambios externos
        y las fotografías de los cierres. Va con `update()`: es un cambio derivado
        del que ya registra Auditoría (el expediente del contrato).
        """
        nuevo = self.no_expediente
        TMovimiento.objects.filter(
            models.Q(contrato=self) | models.Q(aspirante_id=self.aspirante_id)
        ).exclude(no_expediente=nuevo).update(no_expediente=nuevo)
        if not self.aspirante_id:
            return
        CBaja.objects.filter(aspirante_id=self.aspirante_id).exclude(
            no_expediente=nuevo).update(no_expediente=nuevo)
        CambioExterno.objects.filter(aspirante_id=self.aspirante_id).exclude(
            no_expediente=nuevo).update(no_expediente=nuevo)
        from cierres.models import CierreContrato
        CierreContrato.objects.filter(aspirante_id_original=self.aspirante_id).exclude(
            no_expediente=nuevo).update(no_expediente=nuevo)

    def reenganchar_movimientos_huerfanos(self):
        """Reasocia a este contrato su histórico suelto. Devuelve cuántos reenganchó."""
        return self.movimientos_huerfanos_reenganchables().update(contrato=self)

    def save(self, *args, **kwargs):
        try:
            es_nuevo = self._state.adding

            # Cargo que tenía antes, para liberar su plaza si cambió, y expediente
            # que tenía antes, para llevar el nuevo a sus movimientos (abajo).
            cargo_anterior_id = None
            expediente_anterior = None
            fecha_ininterrumpida_anterior = None
            if not es_nuevo:
                anterior = (CAlta.objects.filter(pk=self.pk)
                            .values('cargo_id', 'no_expediente', 'fecha_alta_entidad').first())
                if anterior:
                    cargo_anterior_id = anterior['cargo_id']
                    expediente_anterior = anterior['no_expediente']
                    fecha_ininterrumpida_anterior = anterior['fecha_alta_entidad']

            # EL ESCUDO: Asignación y Limpieza real en base de datos
            #
            # Misma "REGLA DE ORO" que `CAltaForm.clean()` (contratos/forms.py): un
            # Cuadro no usa tridente (calcular_salario() lo ignora para ese caso), así
            # que aquí también hay que anularlo, no solo cuando el salario es Fijo. Sin
            # esta simetría, un guardado que no pase por el formulario (admin de
            # Django, un script, un cargo que pasa a ser Cuadro después del alta)
            # puede dejar un contrato dinámico de Cuadro con tridente asignado.
            ncargo = self.cargo.ncargo if self.cargo_id else None
            es_cuadro = bool(ncargo.es_cuadro) if ncargo else False

            if es_cuadro or self.tipo_salario == 'FIJ':
                self.tridente = None
            # Un contrato dinámico sin tridente NO recibe «Tridente I» por defecto
            # (decisión de RRHH del 23-10-2026): nadie lo habría elegido. Se queda sin
            # él y SAL-002 avisa (en rojo) hasta que RRHH elija el correcto.

            if es_nuevo:
                self.actualizar_aspirante(self.aspirante.doc_identidad)

            super().save(*args, **kwargs)

            # Recalcular el salario cacheado DESPUÉS del primer save
            # (necesita que self.pk y las relaciones ya estén resueltas)
            nuevo_salario = self.calcular_salario_escala()
            if nuevo_salario != self.salario_actual:
                CAlta.objects.filter(pk=self.pk).update(salario_actual=nuevo_salario)
                self.salario_actual = nuevo_salario

            # Antigüedad (08-12-2026). Los años anteriores escritos a mano son «lo de
            # antes de la F. Alta Ininterrumpida»: si se corrige esa fecha en el mismo
            # contrato, el corte la sigue. Después, la fecha de antigüedad se recalcula.
            persona = self.aspirante
            if (fecha_ininterrumpida_anterior and self.fecha_alta_entidad
                    and fecha_ininterrumpida_anterior != self.fecha_alta_entidad
                    and persona.anos_anteriores is not None
                    and persona.anos_anteriores_hasta == fecha_ininterrumpida_anterior):
                Aspirante.objects.filter(pk=persona.pk).update(anos_anteriores_hasta=self.fecha_alta_entidad)
                persona.anos_anteriores_hasta = self.fecha_alta_entidad
            from .antiguedad import recalcular
            recalcular(self)

            # Se corrigió el expediente: los movimientos de este contrato pasan al
            # número nuevo. Si no, conservaban el viejo y dejaban de encontrarse por
            # expediente (búsqueda «E:», documento del movimiento…). Decisión de RRHH
            # del 12-10-2026; los casos anteriores los detecta Subsanación (MOV-008).
            # Es un cambio derivado: Auditoría ya registra el del expediente del
            # contrato, así que va con `update()` y no repite un evento por movimiento.
            # Importe antiguo sin entrada (CTR-023): al elegir la entrada de CNCI o
            # de Instructor en el contrato, el pendiente queda resuelto.
            resueltos = [c for c, fk in (('cnci', self.cnci_nomenclador_id),
                                         ('instructor', self.instructor_nomenclador_id)) if fk]
            if resueltos and not es_nuevo:
                self.importes_sin_nomenclador.filter(
                    concepto__in=resueltos, importe_nomenclador__isnull=True).delete()

            if expediente_anterior is not None and expediente_anterior != self.no_expediente:
                self.propagar_expediente()

            if es_nuevo:
                # Recontratación: recuperar el histórico que se quedó huérfano cuando se
                # borró el contrato anterior de esta misma persona.
                #
                # Va en su propio try/except, y no en el general de abajo, a propósito: el
                # reenganche es una recuperación de histórico, no parte de la contratación.
                # Si fallara, el contrato debe guardarse igual; el aviso queda en el log y
                # el comando `reenganchar_movimientos` lo repara después.
                try:
                    reenganchados = self.reenganchar_movimientos_huerfanos()
                    if reenganchados:
                        logger.info(
                            "Recontratación: reenganchados %s movimiento(s) huérfanos al "
                            "contrato %s (expediente %s, aspirante %s).",
                            reenganchados, self.pk, self.no_expediente, self.aspirante_id)
                except Exception:
                    logger.exception(
                        "No se pudieron reenganchar los movimientos huérfanos del "
                        "contrato %s (expediente %s). El contrato SÍ se guardó; ejecute "
                        "el comando reenganchar_movimientos para repararlo.",
                        self.pk, self.no_expediente)

            # Recalculamos DESPUÉS de guardar, para contar la realidad
            if self.cargo_id:
                self.actualizar_plantilla(self.cargo_id)
            if cargo_anterior_id and cargo_anterior_id != self.cargo_id:
                self.actualizar_plantilla(cargo_anterior_id)

            # Alertas de campos vacíos/inconsistencias (Subsanación en caliente) y
            # aviso de alta. Cada una en su propio try/except: son avisos, no parte
            # de la contratación; si fallaran, el contrato debe guardarse igual.
            try:
                from notificaciones.avisos import avisar_hallazgos_en_caliente
                avisar_hallazgos_en_caliente(self)
            except Exception:
                logger.exception(
                    "No se pudieron evaluar/notificar las alertas de integridad "
                    "del contrato %s.", self.pk)

            # Si este guardado corrigió un hallazgo de Subsanación (p. ej. CTR-009,
            # el tridente indebido), lo cierra ya mismo en vez de esperar al próximo
            # análisis completo. Ver el docstring de la función para por qué esto es
            # seguro sin recorrer toda la tabla.
            try:
                from subsanacion.servicios import reconciliar_hallazgos_en_caliente
                reconciliar_hallazgos_en_caliente(self)
            except Exception:
                logger.exception(
                    "No se pudieron reconciliar los hallazgos de Subsanación del "
                    "contrato %s.", self.pk)

            if es_nuevo:
                try:
                    from notificaciones.avisos import avisar_alta_contrato
                    avisar_alta_contrato(self)
                except Exception:
                    logger.exception(
                        "No se pudo notificar el alta del contrato %s.", self.pk)

            # Revisión por registro (Fase 2, 23-10-2026): los hallazgos Críticos y
            # Altos de este contrato, su ficha y su cargo (y el cargo anterior si
            # cambió) quedan al día al momento. Nunca lanza.
            from subsanacion.por_registro import revisar_registros
            revisar_registros(contratos=[self.pk], aspirantes=[self.aspirante_id],
                              cargos=[self.cargo_id, cargo_anterior_id])

        except Exception as e:
            logger.exception("Error al guardar el contrato %s: %s", self.pk, e)
            raise

    def delete(self, *args, **kwargs):
        # Guardamos el cargo ANTES de borrar, porque después ya no podremos leerlo
        cargo_id_afectado = self.cargo_id

        try:
            # 1. Mover Aspirante a BAJA
            if self.aspirante:
                try:
                    aspirante_obj = Aspirante.objects.get(pk=self.aspirante.pk)
                    aspirante_obj.estado = 'BAJA'
                    # Consecuencia del borrado del contrato, que es lo que se audita.
                    with cambios_derivados():
                        aspirante_obj.save()
                except Aspirante.DoesNotExist:
                    pass

            # Aviso de baja ANTES de super().delete(): tiene que apuntar al
            # Aspirante (que sigue existiendo), no a este CAlta, que a partir de
            # aquí queda inaccesible. No hay aviso si el contrato se borra al
            # corregir el histórico: no es una baja, nunca debió existir.
            try:
                if not en_correccion_de_historico():
                    from notificaciones.avisos import avisar_baja_contrato
                    avisar_baja_contrato(self)
            except Exception:
                logger.exception(
                    "No se pudo notificar la baja del contrato %s.", self.pk)

        except Exception as e:
            logger.exception("Error al eliminar el contrato %s: %s", self.pk, e)

        pk_borrado, aspirante_id = self.pk, self.aspirante_id
        super().delete(*args, **kwargs)

        # 2. Recalculamos la plaza DESPUÉS de borrar, contando la realidad
        if cargo_id_afectado:
            self.actualizar_plantilla(cargo_id_afectado)

        # Los hallazgos del contrato borrado se cierran (ya no existe) y se revisan
        # su ficha y su cargo (Fase 2, 23-10-2026). Nunca lanza.
        from subsanacion.por_registro import revisar_registros
        revisar_registros(contratos=[pk_borrado], aspirantes=[aspirante_id],
                          cargos=[cargo_id_afectado])


    def __str__(self):
        return self.aspirante.nombre

class CBaja(ContratoBase):

    no_expediente = models.CharField(max_length=5, unique=False)

    # Sobrescribe el `RESTRICT` de `ContratoBase`, que aquí impedía eliminar a nadie.
    #
    # Toda persona que aparece en la Lista de Bajas tiene por definición un `CBaja`, así
    # que con `RESTRICT` el botón «Eliminar» de esa lista fallaba SIEMPRE con «tiene un
    # historial de contratos o bajas asociado». La protección tiene sentido en `CAlta`
    # —no se puede borrar a alguien con un contrato activo, y ahí sigue vigente— pero no
    # en el registro histórico de la baja, que es precisamente lo que se quiere eliminar
    # junto con la persona.
    #
    # `related_name` se declara explícito para conservar el mismo accesor que generaba
    # `"%(class)s_contratos"` en la clase base: hay código que usa `cbaja_contratos`.
    #
    # Consecuencia asumida: eliminar un Aspirante borra su historial de bajas y, por la
    # cascada de `TMovimiento.aspirante`, también sus movimientos de nómina.
    aspirante = models.ForeignKey(
        Aspirante, on_delete=models.CASCADE, related_name="cbaja_contratos")

    fecha_baja = models.DateField(null=True, blank=True)
    fecha_alta = models.DateField(null=True, blank=True) # Necesario para guardar el historial
    fecha_documento = models.DateField(null=True, blank=True, verbose_name="Fecha de documento")

    # Entrada REAL a la empresa, copiada del contrato al darlo de baja.
    #
    # `fecha_alta` guarda la del CONTRATO, que no es lo mismo: a un trabajador de
    # veinte años recontratado hace dos, `fecha_alta` le da dos. El modelo de bajas
    # de la UNE pide «Años en la Organización», y con la fecha del contrato salía
    # sistemáticamente corta en todo el que hubiera cambiado de contrato alguna vez.
    #
    # Las bajas YA registradas se quedan a NULL —ese dato no existe en ninguna
    # parte y no se puede inventar—; para ellas la antigüedad se sigue calculando
    # con `fecha_alta`. Las nuevas la dan exacta.
    fecha_alta_entidad = models.DateField(
        null=True, blank=True,
        verbose_name="F. Alta Ininterrumpida")
    # Fecha de antigüedad del contrato el día de la baja (08-12-2026): de ella salen los
    # «Años en la Organización» del modelo de bajas. Las bajas anteriores, vacía.
    fecha_antiguedad = models.DateField(null=True, blank=True, verbose_name='Fecha de antigüedad')

    tridente = models.ForeignKey(
        NTridente,
        on_delete=models.RESTRICT,
        blank=True, 
        null=True
    )
    
    causa_baja = models.ForeignKey(
        NCausaAltaBaja, 
        on_delete=models.RESTRICT,
        null=True, 
        blank=True
    )

    cobro_sistema_pago = models.BooleanField(
        default=False, 
        verbose_name="Cobró sistema de pago"
    )

    completar_cargo = models.BooleanField(
        default=True, 
        verbose_name="Completar cargo"
    )

    actividad_realizada = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        verbose_name="Actividad que realizaba"
    )

    observaciones = models.TextField(
        blank=True, 
        null=True, 
        verbose_name="Observaciones de la Baja")
    
    # Asumo que 'observaciones' viene de 'Base', si no, agrégalo aquí también.

    class Meta:
        verbose_name = ("Baja")
        verbose_name_plural = ("Bajas")

    def __str__(self):
        return self.aspirante.nombre
    

# En contratos/models.py

def salario_de_escala_para(cargo, tipo_salario, tridente_id):
    """Salario de escala de HOY para ese cargo, tipo de salario y tridente, o None si
    la escala no da ninguno. Es el mismo cálculo que enseña la pantalla del
    movimiento (`cargar_salario`) y que guarda el contrato (`calcular_salario_escala`).

    Desde el 24-10-2026 el movimiento de nómina y el asistente de contratación guardan
    ESTE salario, calculado en el servidor, y no el que manda el navegador: si el
    JavaScript fallaba o alguien alteraba la página, se guardaba un salario equivocado.
    """
    if cargo is None:
        return None
    ncargo = cargo.ncargo
    return calcular_salario(
        tipo_salario=tipo_salario or 'DIN', tiene_cargo=True,
        es_cuadro=bool(ncargo.es_cuadro) if ncargo else False,
        grupo_escala_id=ncargo.grupo_escala_id if ncargo else None,
        rol_id_cargo=cargo.rol_id, tridente_id=tridente_id,
        salario_basico=ncargo.salario_basico if ncargo else None,
        buscar_monto=CAlta._buscar_monto_salario,
    )


class TMovimiento(models.Model):
    contrato = models.ForeignKey(CAlta, on_delete=models.SET_NULL, null=True, blank=True, related_name='trazabilidad')
    aspirante = models.ForeignKey('bolsa.Aspirante', on_delete=models.CASCADE, null=True, blank=True)
    no_expediente = models.CharField(max_length=20, null=True, blank=True)

    fecha_movimiento = models.DateField(auto_now_add=True)
    fecha_efectiva = models.DateField()
    
    cargo_anterior = models.CharField(max_length=255)
    cargo_nuevo = models.CharField(max_length=255)
    salario_anterior = models.DecimalField(max_digits=10, decimal_places=2)
    salario_nuevo = models.DecimalField(max_digits=10, decimal_places=2)

    unidad_anterior = models.CharField(max_length=255, null=True, blank=True)
    unidad_nueva = models.CharField(max_length=255, null=True, blank=True)

    # FKs reales (además de los campos de texto de arriba, que se conservan
    # tal cual para mostrar el nombre histórico exacto de la unidad en ese
    # momento). Estas sí son relaciones consultables, usadas únicamente para
    # acotar qué movimientos puede ver un Moderador según sus Unidades
    # Organizativas asignadas — no se muestran en ningún informe ni cambian
    # el texto ya guardado. SET_NULL: borrar una Unidad Organizativa nunca
    # debe bloquear ni borrar historial de movimientos.
    unidad_anterior_fk = models.ForeignKey(
        UnidadOrganizativa, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+", verbose_name="Unidad Anterior (relación)"
    )
    unidad_nueva_fk = models.ForeignKey(
        UnidadOrganizativa, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+", verbose_name="Unidad Nueva (relación)"
    )

    # -------------------------------------------------------------
    # NUEVOS CAMPOS AÑADIDOS PARA HISTORIAL INMUTABLE (FOTO EXACTA)
    # -------------------------------------------------------------
    departamento_anterior = models.CharField(max_length=255, null=True, blank=True)
    departamento_nuevo = models.CharField(max_length=255, null=True, blank=True)
    
    grupo_escala_anterior = models.CharField(max_length=50, null=True, blank=True)
    grupo_escala_nuevo = models.CharField(max_length=50, null=True, blank=True)
    
    cat_ocupacional_anterior = models.CharField(max_length=150, null=True, blank=True)
    cat_ocupacional_nuevo = models.CharField(max_length=150, null=True, blank=True)
    
    tipo_salario_anterior = models.CharField(max_length=50, null=True, blank=True)
    tipo_salario_nuevo = models.CharField(max_length=50, null=True, blank=True)

    rol_anterior = models.CharField(max_length=150, null=True, blank=True)
    rol_nuevo = models.CharField(max_length=150, null=True, blank=True)
    
    tridente_anterior = models.CharField(max_length=50, null=True, blank=True)
    tridente_nuevo = models.CharField(max_length=50, null=True, blank=True)
    
    tipo_contrato_anterior = models.CharField(max_length=150, null=True, blank=True)
    tipo_contrato_nuevo = models.CharField(max_length=150, null=True, blank=True)
    
    motivo_anterior = models.CharField(max_length=255, null=True, blank=True)
    motivo_nuevo = models.CharField(max_length=255, null=True, blank=True)
    
    duracion_nueva = models.IntegerField(null=True, blank=True)

    # ¿Empieza aquí un período nuevo del contrato determinado? (15-12-2026, 3.11.1).
    # Renovar es una decisión EXPLÍCITA del movimiento («Se mantiene / Se renueva»),
    # como en los sistemas de RRHH (Workday, SAP): un movimiento que solo cambia el
    # salario —p. ej. el de los años de servicio— ya no alarga el contrato. El
    # vencimiento cuenta desde la fecha efectiva del último movimiento que renovó
    # (`CAlta.inicio_periodo`); sin ninguno, desde el alta. Los anteriores se marcaron
    # con la migración 0037 (cambios de días, tipo, motivo o plaza, o contrato vencido).
    renueva_contrato = models.BooleanField(default=False, verbose_name='Renueva el contrato')

    # «Otros» (grado científico + Instructor + CNCI + Años de servicio) antes y
    # después, CONGELADO al crear el movimiento (24-10-2026): así su documento no
    # cambia con el tiempo. Ver `CAlta.importe_otros`.
    otros_anterior = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    otros_nuevo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # -------------------------------------------------------------

    tipo_movimiento = models.CharField(max_length=50, default="Movimiento de Nómina")
    usuario = models.CharField(max_length=100, null=True, blank=True) 
    fecha_solicitud = models.DateField(null=True, blank=True, verbose_name="Fecha de Solicitud")
    observaciones = models.TextField(null=True, blank=True)

    # Unidad, departamento y cargo escritos a mano en el editor del histórico
    # (25-10-2026): plazas de antes que ya no existen en la plantilla de hoy, o
    # movimientos que faltaron. Solo cambia cómo se ENSEÑA el evento (marca
    # «escrito a mano» en el editor, el Histórico y su PDF); los informes no leen
    # estos textos, y `unidad_nueva_fk` sigue diciendo a qué unidad de hoy
    # corresponde.
    escrito_a_mano = models.BooleanField(default=False, verbose_name='Escrito a mano')

    class Meta:
        verbose_name = "T Movimiento (detalle sin agrupar)"
        verbose_name_plural = "T Movimientos (detalle sin agrupar)"
        ordering = ['-fecha_efectiva']
        indexes = [
            # Sirve exactamente al `partition_by=[aspirante_id]` +
            # `order_by=[fecha_efectiva, id]` que usa la regla MOV-001 de
            # Subsanación para comprobar la continuidad del histórico salarial
            # (subsanacion/reglas/nomina.py). Sin este índice, PostgreSQL resuelve
            # la partición y el orden de la función de ventana con un `Sort`
            # explícito en memoria (confirmado con EXPLAIN ANALYZE antes de
            # añadirlo); con él, el motor puede recorrer el índice ya ordenado.
            # Con el volumen actual de datos (109 filas) la diferencia es
            # inapreciable, pero el plan de ejecución ya muestra el nodo de
            # ordenamiento que este índice existe para eliminar a medida que la
            # tabla crezca.
            models.Index(fields=['aspirante', 'fecha_efectiva', 'id'],
                         name='contratos_tmov_asp_fecha_id'),
        ]


class TMovimientoAgrupado(TMovimiento):
    """Proxy de solo-navegación para el Admin: una fila por (aspirante, no_expediente).

    No añade tabla ni columnas — es la única forma de registrar en Django Admin una
    vista alternativa agrupada de los mismos datos sin duplicar la tabla real. El
    detalle de cada movimiento se sigue editando en TMovimiento/TMovimientoAdmin.
    """
    class Meta:
        proxy = True
        verbose_name = "T Movimiento"
        verbose_name_plural = "T Movimientos"


def con_inicio_del_periodo(queryset):
    """Anota en cada contrato `ultimo_movimiento`: la fecha efectiva de su último
    movimiento que RENOVÓ el contrato (sin contar bajas; 15-12-2026). Con ella
    `CAlta.inicio_periodo` y `CAlta.fecha_vencimiento` no hacen una consulta por
    contrato."""
    ultimo = (TMovimiento.objects.filter(contrato_id=models.OuterRef('pk'), renueva_contrato=True)
              .exclude(tipo_movimiento=TIPO_MOVIMIENTO_BAJA)
              .order_by('-fecha_efectiva').values('fecha_efectiva')[:1])
    return queryset.annotate(ultimo_movimiento=models.Subquery(ultimo))


def renueva_por_defecto(*, determinado, cambia_condiciones, cambia_plaza, vencido):
    """Lo que el movimiento propone marcado en «Se mantiene / Se renueva» (decisión del
    15-12-2026): renueva si cambian los días, el tipo o el motivo, si cambia la plaza
    (cargo, departamento o unidad: período nuevo en el puesto nuevo, caso real del
    expediente 76065) o si el contrato ya había vencido. Un Indeterminado no vence:
    nunca renueva. La misma regla marcó los movimientos anteriores (migración 0037)."""
    if not determinado:
        return False
    return bool(cambia_condiciones or cambia_plaza or vencido)


# ==================== BORRADO DE TMOVIMIENTO DESDE EL ADMIN ====================
# Decisión tomada con el usuario tras un caso real en producción: el Admin de Django
# puede borrar movimientos de nómina libremente (uno, varios o todo el histórico), pero
# eso NUNCA debe quedar en silencio ni dejar datos a medias.
#
# Va en `post_delete` (no en `TMovimiento.delete()`) porque `post_delete` se dispara
# también en los borrados masivos (`QuerySet.delete()`, la acción «Eliminar
# seleccionados» y la acción agrupada de `TMovimientoAgrupadoAdmin`), que NO pasan por
# el `.delete()` de una instancia concreta.
# En pausa del registro automático: todo lo que hace ya se audita a mano aquí
# mismo, con el motivo de cada cambio (ver `auditoria/registro_automatico.py`).
@sin_auditoria_automatica()
def _al_eliminar_movimiento(sender, instance, **kwargs):
    """Audita CADA borrado de TMovimiento y, si deja al trabajador sin ningún
    movimiento de nómina, cierra su ciclo de contratación.

    «Sin ningún movimiento» se comprueba sobre TODOS los expedientes del aspirante,
    no solo el de `instance`: lo que dispara este cierre es vaciar el histórico
    COMPLETO del trabajador, no un expediente suelto.

    Vaciar el histórico completo de alguien es una decisión deliberada del
    administrador (quiere borrar sus datos de la BD), así que aquí SÍ se borra todo
    lo que se pueda borrar: si el aspirante todavía tenía un `CAlta` vigente, se
    elimina por completo (cargo, unidad, salario, tridente, todo) — solo sobrevive
    el `no_expediente`, para no perder la trazabilidad del expediente. Se crea un
    `CBaja` "vacío" (sin cargo, sin fecha_alta) que sirve de marcador: certifica que
    el trabajador existió y fue dado de baja, pero deja explícito que no tiene
    ningún dato real porque su histórico se borró desde el Admin, no por una baja
    real documentada. `list_aspir.html`/`BajaListView` lo resalta en rojo cuando lo
    detecta (`fecha_alta is None`), para que quede claro a simple vista que esa
    fila no tiene información real detrás.

    Ese `fecha_alta=None` es también la clave de que, si se recontrata a este
    trabajador más adelante, el nuevo ciclo se vea como «Alta Inicial» y no como
    «Recontratación»: `historico_trabajador()` (`contratos/views.py`) solo genera
    un hito de alta para un `CBaja` que tenga `fecha_alta` (`if b.fecha_alta:`), así
    que este marcador vacío no cuenta para esa cronología — no tendría sentido
    "recontratar" a alguien de quien no queda ningún rastro documental.

    Envuelto en try/except: una excepción aquí NUNCA debe impedir que el borrado que
    el usuario pidió se complete.
    """
    from auditoria.middleware import get_current_user
    from auditoria.models import AccionAuditoria
    from auditoria.servicios import registrar as registrar_auditoria

    # El editor del histórico audita él mismo cada borrado (con su motivo) y decide
    # cómo queda la persona: aquí no hay nada que hacer.
    if en_correccion_de_historico():
        return

    usuario_actual = get_current_user()

    try:
        registrar_auditoria(
            usuario=usuario_actual, accion=AccionAuditoria.ELIMINAR, modulo='contratos',
            content_type=ContentType.objects.get_for_model(TMovimiento),
            object_id=str(instance.pk),
            descriptor=f'Movimiento de nómina eliminado (expediente '
                       f'{instance.no_expediente or "—"}, {instance.tipo_movimiento}) '
                       f'de {instance.aspirante or "trabajador desconocido"}.')
    except Exception:
        logger.exception(
            "No se pudo registrar en Auditoría la eliminación del movimiento %s.",
            instance.pk)

    if str(instance.tipo_movimiento or '').strip().lower() == TIPO_MOVIMIENTO_BAJA.lower():
        _borrar_cbaja_asociada(instance, usuario_actual)

    aspirante_id = instance.aspirante_id
    if not aspirante_id:
        return

    _reencadenar_el_siguiente(instance, usuario_actual)

    try:
        if TMovimiento.objects.filter(aspirante_id=aspirante_id).exists():
            return  # todavía le quedan movimientos: nada que cerrar

        aspirante = Aspirante.objects.filter(pk=aspirante_id).first()
        if aspirante is None or aspirante.estado == 'BAJA':
            return  # ya está de baja (o no existe): no hay nada que reconciliar

        no_expediente = instance.no_expediente
        contrato = CAlta.objects.filter(aspirante_id=aspirante_id).first()
        if contrato:
            no_expediente = contrato.no_expediente
            object_id_contrato = str(contrato.pk)
            descriptor_contrato = str(contrato)
            contrato.delete()  # deja al aspirante en BAJA, notifica y recalcula la plaza
            registrar_auditoria(
                usuario=usuario_actual, accion=AccionAuditoria.ELIMINAR, modulo='contratos',
                content_type=ContentType.objects.get_for_model(CAlta),
                object_id=object_id_contrato,
                descriptor=f'Contrato de {descriptor_contrato} cerrado automáticamente: '
                           f'se quedó sin ningún movimiento de nómina en su histórico.')
        else:
            aspirante.estado = 'BAJA'
            aspirante.save(update_fields=['estado'])

        if not no_expediente:
            return

        ya_existe = CBaja.objects.filter(
            aspirante_id=aspirante_id, no_expediente=no_expediente,
            cargo__isnull=True, fecha_alta__isnull=True).exists()
        if ya_existe:
            return

        baja = CBaja.objects.create(
            aspirante=aspirante, no_expediente=no_expediente,
            fecha_alta=None, fecha_baja=timezone.now().date(),
            observaciones=(
                'Baja generada automáticamente por Orbith: se eliminó todo el '
                'histórico de movimientos de nómina de este trabajador desde el '
                'Admin de Django, sin dejar cargo, Unidad Organizativa ni '
                'Departamento asociado. Este registro no tiene datos reales, solo '
                'certifica que el expediente existió.'))
        registrar_auditoria(
            usuario=usuario_actual, accion=AccionAuditoria.CREAR, instancia=baja,
            modulo='contratos',
            descriptor=f'Baja automática de {aspirante} al vaciarse su histórico de '
                       f'movimientos de nómina (expediente {no_expediente}).')
    except Exception:
        logger.exception(
            "No se pudo cerrar automáticamente el ciclo del aspirante %s tras "
            "quedarse sin histórico de movimientos.", aspirante_id)


def _reencadenar_el_siguiente(instance, usuario_actual):
    """Al borrar un movimiento, el «antes» del SIGUIENTE pasa a ser lo que dejó el
    ANTERIOR (decisión del usuario, 21-12-2026; caso real del 13-11-2026: se borró un
    movimiento que bajaba el tridente y el siguiente siguió diciendo que venía de ese
    tridente, y Subsanación avisó con MOV-015).

    Mismo criterio que `editor_historico.encadenar`, pero solo con el movimiento que
    sigue al borrado: no se toca si el siguiente es un alta (empieza de cero) ni si el
    anterior es una baja (el siguiente empieza un ciclo nuevo). Se escribe con
    `update()` y se audita aquí con el antes y el después. Nunca impide el borrado.
    """
    from auditoria.models import AccionAuditoria
    from django.db.models import Q

    from auditoria.servicios import registrar as registrar_auditoria

    from .editor_historico import COLUMNAS_ESTADO

    fecha = instance.fecha_efectiva
    if not fecha or 'ALTA' in str(instance.tipo_movimiento or '').upper():
        return
    try:
        del_mismo = TMovimiento.objects.filter(aspirante_id=instance.aspirante_id)
        siguiente = (del_mismo.filter(Q(fecha_efectiva__gt=fecha) | Q(fecha_efectiva=fecha, pk__gt=instance.pk))
                     .order_by('fecha_efectiva', 'pk').first())
        anterior = (del_mismo.filter(Q(fecha_efectiva__lt=fecha) | Q(fecha_efectiva=fecha, pk__lt=instance.pk))
                    .order_by('-fecha_efectiva', '-pk').first())
        if siguiente is None or anterior is None:
            return
        if 'ALTA' in str(siguiente.tipo_movimiento or '').upper():
            return
        if str(anterior.tipo_movimiento or '').strip().lower() == TIPO_MOVIMIENTO_BAJA.lower():
            return

        cambios, antes, despues = {}, {}, {}
        for col_antes, col_despues in COLUMNAS_ESTADO.values():
            valor = getattr(anterior, col_despues)
            if getattr(siguiente, col_antes) != valor:
                cambios[col_antes] = valor
                antes[col_antes] = str(getattr(siguiente, col_antes))
                despues[col_antes] = str(valor)
        if siguiente.unidad_anterior_fk_id != anterior.unidad_nueva_fk_id:
            cambios['unidad_anterior_fk_id'] = anterior.unidad_nueva_fk_id
        if not cambios:
            return
        TMovimiento.objects.filter(pk=siguiente.pk).update(**cambios)
        registrar_auditoria(
            usuario=usuario_actual, accion=AccionAuditoria.MODIFICAR, modulo='contratos',
            content_type=ContentType.objects.get_for_model(TMovimiento),
            object_id=str(siguiente.pk), datos_antes=antes, datos_despues=despues,
            descriptor=f'«Antes» del {siguiente.tipo_movimiento} del '
                       f'{siguiente.fecha_efectiva:%d/%m/%Y} rehecho al borrar el movimiento '
                       f'anterior (expediente {siguiente.no_expediente or "—"}).')
    except Exception:
        logger.exception(
            "No se pudo reencadenar el movimiento siguiente al borrado %s.", instance.pk)


def _borrar_cbaja_asociada(instance, usuario_actual):
    """Borra el `CBaja` que corresponde al mismo evento que el `TMovimiento` tipo
    «Baja» que se acaba de eliminar.

    Se empareja por (aspirante, expediente, fecha) en vez de por una FK directa
    porque nunca existió ese enlace en el modelo. `fecha_efectiva` del movimiento
    de Baja y `fecha_baja` del CBaja se escriben SIEMPRE con el mismo valor en el
    único lugar del código que crea ambos a la vez (ver `dar_baja` en
    `contratos/views.py`), así que la pareja (aspirante_id, no_expediente,
    fecha_baja) identifica sin ambigüedad un único ciclo de contratación — el
    mismo criterio que ya usa `historico_trabajador()` para asociar cada Baja a
    su ciclo cuando hay expedientes reutilizados por recontratación.
    """
    from auditoria.models import AccionAuditoria
    from auditoria.servicios import registrar as registrar_auditoria

    if not instance.aspirante_id or not instance.no_expediente or not instance.fecha_efectiva:
        return

    try:
        baja = CBaja.objects.filter(
            aspirante_id=instance.aspirante_id,
            no_expediente=instance.no_expediente,
            fecha_baja=instance.fecha_efectiva,
        ).first()
        if not baja:
            return

        object_id, descriptor = str(baja.pk), str(baja)
        baja.delete()
        registrar_auditoria(
            usuario=usuario_actual, accion=AccionAuditoria.ELIMINAR, modulo='contratos',
            content_type=ContentType.objects.get_for_model(CBaja),
            object_id=object_id,
            descriptor=f'Baja de {descriptor} eliminada junto con su movimiento de '
                       f'nómina asociado.')
    except Exception:
        logger.exception(
            "No se pudo eliminar el CBaja asociado al movimiento de Baja %s.",
            instance.pk)


post_delete.connect(_al_eliminar_movimiento, sender=TMovimiento,
                     dispatch_uid='contratos_al_eliminar_movimiento')

class ImporteSinNomenclador(models.Model):
    """Importe que un contrato tenía tecleado a mano y que no encajaba con el
    nomenclador cuando el importe dejó de guardarse en el contrato (23-10-2026).

    Dos casos, los dos de antes de que existieran los nomencladores:
    * CNCI o Instructor con importe pero SIN entrada del nomenclador (y ninguna
      entrada con el mismo importe a la que enlazarlo).
    * Un importe distinto del que dice el nomenclador (entrada elegida con otra
      cuantía, o Maestría/Doctorado distinto del importe del grado).

    Es un registro transitorio: la regla CTR-023 de Subsanación lo muestra hasta
    que RRHH lo revisa. Se borra solo al asignar la entrada al contrato, o con el
    botón «Dar por revisado» del hallazgo.
    """

    CONCEPTOS = [
        ('cnci', 'CNCI'),
        ('instructor', 'Instructor'),
        ('maestria', 'Maestría'),
        ('doctorado', 'Doctorado'),
    ]

    contrato = models.ForeignKey(
        CAlta, on_delete=models.CASCADE, related_name='importes_sin_nomenclador')
    concepto = models.CharField(max_length=12, choices=CONCEPTOS)
    importe_antiguo = models.DecimalField(max_digits=10, decimal_places=2)
    importe_nomenclador = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Lo que dice el nomenclador; vacío si el contrato no tenía entrada.')
    fecha = models.DateField(auto_now_add=True)

    class Meta:
        verbose_name = 'Importe antiguo sin nomenclador'
        verbose_name_plural = 'Importes antiguos sin nomenclador'
        constraints = [
            models.UniqueConstraint(fields=['contrato', 'concepto'],
                                    name='unique_importe_antiguo_por_concepto'),
        ]

    def __str__(self):
        return f'{self.get_concepto_display()} {self.importe_antiguo} del contrato {self.contrato_id}'


class CambioExterno(models.Model):
    """Un cambio hecho MÁS ARRIBA del contrato que lo afectó, sin ser un movimiento
    de nómina (decisión de RRHH del 23-10-2026).

    Ejemplos: la escala salarial de su grupo cambió, su cargo cambió de rol o pasó a
    otro departamento, se renombró su unidad, cambió el importe de su CNCI o el grado
    científico de su ficha. Se muestra intercalado en el histórico del trabajador (y
    en su PDF) con otro aspecto, pero NO es un movimiento: no cuenta para la fecha
    efectiva, ni para Altas y Bajas, ni lo vigilan las reglas de movimientos.

    * `lote` agrupa las filas de un mismo cambio (una edición de la escala toca a
      muchos contratos a la vez).
    * `error_humano`: el cambio corrige un error de tecleo. No se muestra en el
      histórico (solo queda en Auditoría) y ANULA el último cambio real del mismo
      origen, que tampoco se muestra ya.
    * Es permanente: no se purga con Auditoría. Se escribe solo desde
      `contratos.cambios_externos`.
    """

    class Origen(models.TextChoices):
        ESCALA = 'ESC', 'Escala salarial'
        CARGO = 'CAR', 'Cargo'
        NOMENCLADOR_CARGO = 'NCA', 'Nomenclador de cargo'
        DEPARTAMENTO = 'DEP', 'Departamento'
        UNIDAD = 'UNI', 'Unidad organizativa'
        IMPORTE = 'IMP', 'Importe de nomenclador'
        FICHA = 'FIC', 'Ficha del trabajador'
        HISTORICO = 'HIS', 'Corrección del histórico'

    contrato = models.ForeignKey(
        CAlta, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='cambios_externos')
    aspirante = models.ForeignKey(
        Aspirante, on_delete=models.CASCADE, related_name='cambios_externos')
    no_expediente = models.CharField(max_length=20, blank=True, default='')
    fecha = models.DateTimeField(auto_now_add=True)

    origen = models.CharField(max_length=3, choices=Origen.choices)
    origen_content_type = models.ForeignKey(
        ContentType, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    origen_object_id = models.CharField(max_length=50, blank=True, default='')
    lote = models.CharField(max_length=32, db_index=True)

    descripcion = models.TextField()
    valor_anterior = models.CharField(max_length=150, blank=True, default='')
    valor_nuevo = models.CharField(max_length=150, blank=True, default='')
    #: Cómo quedó el contrato DESPUÉS del cambio (25-10-2026): unidad, departamento,
    #: cargo y salario. El histórico lo enseña debajo del cambio («Actualizado por
    #: cambio externo») y en el último movimiento cuando se ocultan los cambios.
    situacion = models.JSONField(null=True, blank=True)
    motivo = models.TextField(blank=True, default='')
    error_humano = models.BooleanField(default=False)
    anulado = models.BooleanField(default=False)

    usuario = models.ForeignKey(
        'usuarios.CustomUser', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    usuario_nombre = models.CharField(max_length=150, blank=True, default='')

    class Meta:
        verbose_name = 'Cambio externo'
        verbose_name_plural = 'Cambios externos'
        ordering = ['-fecha']
        indexes = [models.Index(fields=['aspirante', 'fecha'])]

    def __str__(self):
        return f'{self.get_origen_display()}: {self.descripcion[:60]}'

    @property
    def visible_en_historico(self):
        return not self.error_humano and not self.anulado


def _recalcular_antiguedad_por_baja(sender, instance, **kwargs):
    """Una etapa cerrada nueva, corregida o borrada cambia los años anteriores de la
    persona: su contrato vigente, si lo tiene, recalcula la fecha de antigüedad."""
    from .antiguedad import recalcular_persona
    if instance.aspirante_id:
        recalcular_persona(instance.aspirante_id)


post_save.connect(_recalcular_antiguedad_por_baja, sender=CBaja,
                  dispatch_uid='contratos_antiguedad_baja_save')
post_delete.connect(_recalcular_antiguedad_por_baja, sender=CBaja,
                    dispatch_uid='contratos_antiguedad_baja_delete')
