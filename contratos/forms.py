from django import forms
from django.db.models import Count, Q
from django.urls import reverse_lazy
from django.utils import timezone
from .models import CAlta
from strorganizativa.models import UnidadOrganizativa, Departamento, CargoPlantilla
from nomencladores.models import (NRol, NTipoContrato, NCondicionLaboralAnormal,
                                  NImporteGradoCientifico, NPagoAdicional)
from decimal import Decimal
import json

def _optimizar_queryset_cargos(queryset):
    """Prepara el queryset de cargos para pintar el desplegable sin N+1.

    Cada opción necesita el nombre del cargo (ncargo), su grupo escala y el número
    de plazas ocupadas. Sin esto se lanzaban tres consultas por cargo: una por
    __str__ (ncargo.descripcion), otra por el grupo escala y otra por la property
    plazas_fijas. 'count_ind' es precisamente el atajo que plazas_fijas reconoce.
    """
    return queryset.select_related('ncargo', 'ncargo__grupo_escala').annotate(
        count_ind=Count(
            'calta',
            filter=Q(calta__tipo__ocupa_plaza=True, calta__aspirante__estado='ACTIVO'),
            distinct=True,
        )
    )


#: Año más antiguo que se acepta en cualquier fecha de un contrato.
#:
#: Un `<input type="date">` nativo guarda lo que tenga escrito en cuanto el usuario sale
#: del campo, aunque el año esté a medio teclear: escribir "2022" y salir antes de tiempo
#: deja «0002» y ni Django ni PostgreSQL protestan. Ese es el origen de las fechas
#: imposibles que llegaban a producción. Se corta en el servidor (aquí) y en el navegador
#: (atributo `min` de los widgets, más abajo).
ANO_MINIMO_FECHAS = 1900

#: Fechas propias del contrato a las que se les exige `ANO_MINIMO_FECHAS`.
CAMPOS_FECHA_CONTRATO = (
    'fecha_alta', 'fecha_alta_entidad',
    'fecha_vence_lic', 'fecha_vence_recal', 'fecha_vence_seg',
)

#: Fechas del contrato que no pueden ser posteriores a hoy (decisión de RRHH del
#: 23-10-2026). Las de vencimiento no están: son futuras por naturaleza.
CAMPOS_FECHA_NO_FUTURA = ('fecha_alta', 'fecha_alta_entidad')

#: Lo que solo se cambia con un movimiento de nómina (o, si es un error, el
#: Administrador): al editar el contrato van bloqueados (24-10-2026). La F. de
#: Contratación tampoco: es la fecha de su Alta Inicial en el histórico.
CAMPOS_SOLO_POR_MOVIMIENTO = ('unidad', 'departamento', 'cargo', 'tipo', 'motivo',
                              'tipo_salario', 'tridente', 'fecha_alta')

#: Datos que solo existen con el switch Misión activo: `clean()` los vacía al apagarlo.
CAMPOS_DE_MISION = ('pais', 'mision_dias', 'mision_importe')

#: Valor del atributo `min` de los `<input type="date">`, derivado de la constante para
#: que navegador y servidor no puedan quedar desalineados.
FECHA_MINIMA_HTML = f'{ANO_MINIMO_FECHAS}-01-01'


class CLAModelChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.nombre} | {obj.tarifa_hora}"

class NocturnidadModelChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        codigo = obj.nocturnidad.codigo if getattr(obj, 'nocturnidad_id', None) else "-"
        return f"{obj.nombre} | {codigo} | {obj.tarifa_hora}"

class SelectUnidadWidget(forms.Select):
    """Widget inteligente que inhabilita las Unidades Organizativas que no tienen
    Departamentos propios (serían un callejón sin salida en la cascada UO ->
    Departamento -> Cargo).

    Antes esto se decidía mirando `tipo.es_principal`, asumiendo que solo las
    Unidades Principales carecen de departamentos propios y que los Departamentos
    siempre cuelgan de una Subunidad. Esa suposición no siempre se cumple (hay
    Unidades Principales con Departamentos propios), así que se dejaban
    deshabilitadas Unidades Organizativas perfectamente válidas y asignadas a
    Moderadores, que ni siquiera podían seleccionarlas. Ahora se comprueba
    directamente si la unidad tiene Departamentos.
    """
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        if value:
            try:
                pk = int(getattr(value, 'value', value))
                from strorganizativa.models import UnidadOrganizativa
                unidad = UnidadOrganizativa.objects.select_related('tipo').get(pk=pk)
                if not unidad.departamentos.exists():
                    # No se deshabilita si ya es la unidad seleccionada: un <select> nativo
                    # sigue mostrando el texto de una <option selected disabled>, pero Select2
                    # no lo hace y la deja en blanco. Con esto el contrato conserva su unidad
                    # actual visible aunque no tenga departamentos; solo se bloquea para
                    # NUEVAS selecciones.
                    if not selected:
                        option['attrs']['disabled'] = True
                        option['attrs']['class'] = 'text-muted bg-light' # Fuerza el color gris en el select
                    option['label'] = f"📁 {label} (Sin Departamentos)"
            except Exception:
                pass
        return option
    
class SelectConImporteWidget(forms.Select):
    """Desplegable de Instructor o CNCI con el importe de cada entrada en
    `data-importe`, para calcular «Otros» en pantalla sin otra petición
    (24-10-2026). `importes` lo rellena el formulario: `{pk: importe}`."""

    importes = {}

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        try:
            pk = int(getattr(value, 'value', value)) if value else None
        except (TypeError, ValueError):
            pk = None
        if pk is not None and pk in self.importes:
            option['attrs']['data-importe'] = str(self.importes[pk])
        return option


class SelectCargosConPlazasWidget(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        if value:
            try:
                pk = int(getattr(value, 'value', value))
                datos = self.mapa_plazas.get(pk)
                if datos:
                    option['attrs']['data-aprobadas'] = datos.get('aprobadas', 0)
                    option['attrs']['data-ocupadas'] = datos.get('ocupadas', 0)
                    option['attrs']['data-grupo'] = datos.get('grupo', '')
                    option['attrs']['data-funcionario'] = 'true' if datos.get('funcionario') else 'false'
                    option['attrs']['data-designado'] = 'true' if datos.get('designado') else 'false'
                    option['attrs']['data-de-confianza'] = 'true' if datos.get('de_confianza') else 'false'
                    # 🔥 NUEVO: data-chofer
                    option['attrs']['data-chofer'] = 'true' if datos.get('chofer') else 'false'
                    # Un cargo fuera de la plantilla aprobada no puede sostener un
                    # contrato que ocupe plaza: el JS apaga esos tipos al elegirlo.
                    option['attrs']['data-en-plantilla'] = (
                        'false' if datos.get('en_plantilla') is False else 'true')
            except Exception:
                pass
        return option
def _dueno_del_expediente(expediente, excluir_aspirante_id):
    """Nombre de la otra persona que ya tiene ese expediente (en un contrato, una
    baja o un movimiento), o None si nadie más lo usa."""
    from .models import CBaja, TMovimiento
    for modelo in (CAlta, CBaja, TMovimiento):
        fila = (modelo.objects.filter(no_expediente=expediente)
                .exclude(aspirante_id=excluir_aspirante_id).exclude(aspirante__isnull=True)
                .select_related('aspirante').first())
        if fila is not None:
            a = fila.aspirante
            return f'{a.nombre} {a.papellido} {a.sapellido or ""}'.strip()
    return None


class CAltaForm(forms.ModelForm):
    #: Al editar un contrato, `CAMPOS_SOLO_POR_MOVIMIENTO` van bloqueados.
    BLOQUEA_CAMPOS_DE_MOVIMIENTO = True
    #: Un contrato que ocupa plaza en un cargo sobregirado no se guarda (25-10-2026).
    #: Ver `contratos/plazas.py`.
    BLOQUEAR_SI_SOBREGIRADO = True

    # Años de servicio ANTERIORES (08-12-2026): los escribe el doble clic en «Años
    # Servicio» y se guardan en la PERSONA al guardar el contrato
    # (`contratos.antiguedad.aplicar_cambio`). `anos_anteriores_accion`: '' (sin
    # cambios), 'poner' o 'quitar' (volver al cálculo de Orbith).
    # Etiquetas y textos legibles: así salen en la revisión de una solicitud (15-12-2026).
    anos_anteriores_accion = forms.ChoiceField(
        label='Años de servicio anteriores',
        required=False, choices=(('', 'Sin cambios'), ('poner', 'Escritos a mano'),
                                 ('quitar', 'Volver al cálculo de Orbith')),
        widget=forms.HiddenInput())
    # Solo años ENTEROS desde el 21-12-2026 (ver `contratos/antiguedad.py`).
    anos_anteriores = forms.IntegerField(
        label='Años anteriores escritos a mano',
        required=False, min_value=0, max_value=80,
        error_messages={'invalid': 'Los años de servicio anteriores van en años enteros (por ejemplo 4).'},
        widget=forms.HiddenInput())
    anos_anteriores_motivo = forms.CharField(label='Motivo de los años anteriores', required=False,
                                             max_length=255, widget=forms.HiddenInput())

    funcionario = forms.BooleanField(required=False, widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))
    designado = forms.BooleanField(required=False, widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))
    # Como Funcionario y Designado: lo decide el CARGO; aquí solo se muestra.
    de_confianza = forms.BooleanField(required=False, label='De Confianza',
                                      widget=forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_de_confianza'}))

    unidad = forms.ModelChoiceField(
        label='Unidad Organizativa',
        queryset=UnidadOrganizativa.objects.all(),
        widget=SelectUnidadWidget(attrs={  # <--- APLICADO AQUÍ
            'class': 'form-select select2-unidad',
            'hx-get': reverse_lazy('cargar_departamentos'),
            'hx-target': '#id_departamento',
            'hx-trigger': 'change',
            'required': True
        }))

    departamento = forms.ModelChoiceField(
        label='Departamento',
        queryset=Departamento.objects.none(),
        widget=forms.Select(attrs={
            'class': 'form-select select2-departamento',
            'hx-get': reverse_lazy('cargar_cargos_contrato'),  # <--- URL CORRECTA
            'hx-target': '#id_cargo',
            'hx-trigger': 'change',
            'required': True
        }))
    cargo = forms.ModelChoiceField(
        label='Cargo',
        queryset=CargoPlantilla.objects.none(), 
        widget=forms.Select(attrs={
            'class': 'form-select', 
            'required': True,
            # HTMX: Al cambiar cargo -> Calcular Todo (Salario, Rol, Grupo)
            'hx-get': reverse_lazy('cargar_salarios'), 
            'hx-target': '#resultados_salariales', # Apunta al contenedor de salarios
            'hx-swap': 'innerHTML', # Reemplaza el contenido interno
            'hx-trigger': 'change',
            'hx-include': '#id_tridente, #id_tipo_salario' # Solución: Enviar también el tipo de salario
        })
    )

    rol = forms.CharField(
        label='Rol',
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'readonly': 'readonly',
            'id': 'id_rol',
            'placeholder': '---'
        })
    )

    grupo_escala = forms.CharField(
        label='Grupo Escala',
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'readonly': 'readonly',
            'id': 'id_grupo_escala',
            'placeholder': '---'
        })
    )

    cla = CLAModelChoiceField(
        queryset=NCondicionLaboralAnormal.objects.all(),
        required=False,
        empty_label="---------",
        widget=forms.Select(attrs={'class': 'form-select select2-basic'})
    )
    nocturnidad_1 = NocturnidadModelChoiceField(
        queryset=NCondicionLaboralAnormal.objects.filter(nocturnidad__isnull=False),
        required=False,
        empty_label="---------",
        widget=forms.Select(attrs={'class': 'form-select select-nocturnidad', 'id': 'id_nocturnidad_1'})
    )
    nocturnidad_2 = NocturnidadModelChoiceField(
        queryset=NCondicionLaboralAnormal.objects.filter(nocturnidad__isnull=False),
        required=False,
        empty_label="---------",
        widget=forms.Select(attrs={'class': 'form-select select-nocturnidad', 'id': 'id_nocturnidad_2'})
    )
    
    
    class Meta:
            
        model = CAlta        
        fields = (
            'no_expediente', 'tipo', 'motivo', 'fecha_alta', 'fecha_alta_entidad', 'duracion', 'cargo', 'reg_militar',
            'tridente', 'profesional', 'fecha_vence_lic', 'fecha_vence_recal', 
            'fecha_vence_seg', 'c_formal', 
            'c_formal_res', 'funcionario_res', 'designado_res', 'confianza_res', 'tipo_salario',
            'trabajo_distancia', 'teletrabajo', 'pluriempleo',
            'instructor_nomenclador', 'cnci_nomenclador', 'jubilado_recontratado',
            'mision', 'pais', 'mision_dias', 'mision_importe',
            'cla', 'nocturnidad_1', 'nocturnidad_2'
        )
        labels = {
            'no_expediente': 'Exp. Laboral', 
            'tipo': 'Tipo de Contrato',
            'motivo' : 'Motivo de Contrato',
            'fecha_alta': 'Fecha Cargo Actual',
            'fecha_alta_entidad': 'F. Alta Ininterrumpida',
            'duracion': 'D. de Contrato',
            'reg_militar': 'Registro Militar',
            'tridente': 'Tridente',
            'profesional': 'Chofer Profesional',
            'fecha_vence_lic': 'Venc. Licencia',
            'fecha_vence_recal': 'Venc. Recalificación',
            'fecha_vence_seg': 'Venc. Seguro',
            'c_formal': 'C. Formal',
            'funcionario': 'Funcionario',
            'designado': 'Designado', 
            'c_formal_res': 'No. Res. C. Formal',
            'funcionario_res': 'No. Res. Funcionario',
            'designado_res':'No. Res. Designado',
            'confianza_res': 'No. Res. De Confianza',
            'trabajo_distancia': 'Trab. a distancia',
            'teletrabajo': 'Teletrabajo',
            'pluriempleo': 'Pluriempleo',
            'tipo_salario': 'Tipo de Salario',
            'instructor_nomenclador': 'Instructor',
            'cnci_nomenclador': 'CNCI',
            'jubilado_recontratado': 'Jubilado Recontratado',
            'mision': 'Misión',
            'pais': 'País',
            'mision_dias': 'Días',
            'mision_importe': 'Importe',
        }
        # Mensajes en español: con LANGUAGE_CODE = 'en-us', los de Django por
        # defecto salían en inglés ("Ensure this value has at most 5
        # characters"). La vista los enseña tal cual en el aviso al guardar.
        error_messages = {
            'no_expediente': {
                'max_length': 'El expediente admite como máximo %(limit_value)d dígitos.',
                'unique': 'Ese número de expediente ya lo tiene otro contrato.',
            },
            'mision_dias': {
                'invalid': 'Los días de misión deben ser un número entero.',
                'min_value': 'Los días de misión no pueden ser negativos.',
                'max_value': 'Los días de misión admiten como máximo 9999.',
            },
            'mision_importe': {
                'invalid': 'El importe de misión debe ser un número.',
                'min_value': 'El importe de misión no puede ser negativo.',
                'max_digits': 'El importe de misión admite como máximo 7 cifras enteras y 2 decimales.',
                'max_whole_digits': 'El importe de misión admite como máximo 7 cifras enteras.',
                'max_decimal_places': 'El importe de misión admite como máximo 2 decimales.',
            },
        }
        widgets = {
            # `inputmode` abre el teclado numérico en el móvil; el límite de
            # 5 caracteres (`maxlength`) lo pone Django desde el modelo.
            'no_expediente': forms.TextInput(attrs={'class':'form-control', 'inputmode': 'numeric'}), 
            'tipo': forms.Select(attrs={'class':'form-select'}),
            'motivo': forms.Select(attrs={'class':'form-select', 'id': 'id_motivo', 'disabled': 'disabled'}),
            'fecha_alta': forms.DateInput(attrs={'type':'date', 'class':'form-control', 'disabled': 'disabled', 'min': FECHA_MINIMA_HTML}),
            'fecha_alta_entidad': forms.DateInput(attrs={'type':'date', 'class':'form-control', 'id': 'id_fecha_alta_entidad', 'disabled': 'disabled', 'min': FECHA_MINIMA_HTML}),
            'duracion': forms.NumberInput(attrs={'class':'form-control', 'disabled': 'disabled'}),
            'reg_militar': forms.Select(attrs={'class':'form-select'}),
            'tridente': forms.Select(attrs={
                'class':'form-select',
                # Tridente también debe recalcular salario si cambia
                'hx-get': reverse_lazy('cargar_salarios'),
                'hx-target': '#resultados_salariales',
                'hx-swap': 'innerHTML',
                'hx-include': '#id_cargo, #id_tipo_salario', # Solución: Enviar también el tipo de salario
                'hx-trigger': 'change'
            }),
            'profesional': forms.CheckboxInput(attrs={'class': 'form-check-input',  'id': 'id_profesional'}),
            'fecha_vence_lic': forms.DateInput(attrs={'type':'date', 'class':'form-control', 'id': 'id_fv_lic', 'disabled': 'disabled', 'min': FECHA_MINIMA_HTML}),
            'fecha_vence_recal': forms.DateInput(attrs={'type':'date', 'class':'form-control', 'id': 'id_fv_rec', 'disabled': 'disabled', 'min': FECHA_MINIMA_HTML}),
            'fecha_vence_seg': forms.DateInput(attrs={'type':'date', 'class':'form-control', 'id': 'id_fv_seg', 'disabled': 'disabled', 'min': FECHA_MINIMA_HTML}),
            'c_formal': forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_c_formal'}),
            'c_formal_res': forms.TextInput(attrs={'class':'form-control', 'placeholder' : '###/AA', 'id': 'id_c_formal_res', 'disabled': 'disabled'}),
            'funcionario': forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_funcionario'}),
            'funcionario_res': forms.TextInput(attrs={'class':'form-control', 'placeholder' : '###/AA', 'id': 'id_funcionario_res', 'disabled': 'disabled'}),
            'designado': forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_designado'}), 
            'designado_res': forms.TextInput(attrs={'class':'form-control', 'placeholder' : '###/AA', 'id': 'id_designado_res', 'disabled': 'disabled'}),
            'confianza_res': forms.TextInput(attrs={'class':'form-control', 'placeholder' : '###/AA', 'id': 'id_confianza_res', 'disabled': 'disabled'}),
            'trabajo_distancia': forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_trabajo_distancia'}),
            'teletrabajo': forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_teletrabajo'}),
            'pluriempleo': forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_pluriempleo'}),
            'tipo_salario': forms.Select(attrs={
                'class': 'form-select',
                'hx-get': reverse_lazy('cargar_salarios'),
                'hx-target': '#resultados_salariales',
                'hx-swap': 'innerHTML',
                'hx-include': '#id_cargo, #id_tridente',
                'hx-trigger': 'change'
            }),
            # Los cuatro importes no son campos del contrato: Maestría y Doctorado salen
            # del grado científico del trabajador + nomenclador, e Instructor y CNCI de
            # la entrada elegida en estos desplegables (decisión de RRHH, 23-10-2026).
            'instructor_nomenclador': SelectConImporteWidget(attrs={'class': 'form-select', 'id': 'id_instructor_nomenclador'}),
            'cnci_nomenclador': SelectConImporteWidget(attrs={'class': 'form-select', 'id': 'id_cnci_nomenclador'}),
            'jubilado_recontratado': forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_jubilado_recontratado'}),
            'mision': forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_mision'}),
            'pais': forms.TextInput(attrs={'class': 'form-control', 'id': 'id_pais', 'disabled': 'disabled'}),
            # Nacen deshabilitados, igual que `pais`: los activa el switch Misión.
            'mision_dias': forms.NumberInput(attrs={
                'class': 'form-control', 'id': 'id_mision_dias', 'disabled': 'disabled',
                'min': '0', 'max': '9999', 'step': '1', 'inputmode': 'numeric'}),
            'mision_importe': forms.NumberInput(attrs={
                'class': 'form-control', 'id': 'id_mision_importe', 'disabled': 'disabled',
                'min': '0', 'max': '9999999.99', 'step': '0.01', 'inputmode': 'decimal'}),
        }
        
    def __init__(self, *args, user=None, aspirante=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

        # De dónde sale el trabajador según el flujo: al EDITAR viene con el
        # contrato; al CREAR el contrato todavía no existe, así que la vista lo
        # pasa desde la URL (`ContratoCreateView.get_form_kwargs`).
        self.aspirante = aspirante
        if self.aspirante is None and self.instance and self.instance.pk:
            self.aspirante = getattr(self.instance, 'aspirante', None)

        self._preparar_importes()

        # El tipo de contrato es OBLIGATORIO (24-10-2026). En el modelo es opcional
        # solo por la migración inicial, y ningún formulario lo exigía: un envío
        # sin tipo (por ejemplo, el segundo paso del asistente) BORRABA el que ya
        # tenía el contrato. Subsanación lo marca en rojo (CTR-003).
        if 'tipo' in self.fields:
            self.fields['tipo'].required = True
            self.fields['tipo'].error_messages['required'] = 'Seleccione el tipo de contrato.'

        f_unidad = self.fields['unidad']

        if user and isinstance(f_unidad, forms.ModelChoiceField):
            if user.is_superuser:
                f_unidad.queryset = UnidadOrganizativa.objects.all()
            else:
                f_unidad.queryset = getattr(user, 'unidades').all()
        
        # 1. PRIMERO: Cargar datos iniciales de la instancia (BD) si existen
        # Esto establece los valores por defecto al abrir el formulario de edición
        if self.instance and self.instance.pk and self.instance.cargo:
            # departamento elegido del cargo
            dpto = self.instance.cargo.departamento
            # unidad asociada a ese departamento
            unidad = dpto.unidad_organizativa

            self.fields['unidad'].initial = unidad.pk

            f_dpto = self.fields['departamento']
            if isinstance(f_dpto, forms.ModelChoiceField):
                f_dpto.queryset = Departamento.objects.filter(unidad_organizativa=unidad)
                f_dpto.initial = dpto.pk

            

            f_cargo = self.fields['cargo']
            if isinstance(f_cargo, forms.ModelChoiceField):
                f_cargo.queryset = CargoPlantilla.objects.filter(departamento=dpto)
                f_cargo.initial = self.instance.cargo.pk


        if self.instance and self.instance.pk and self.instance.cargo:
            # Precargar textos visuales
            if self.instance.cargo.rol:
                 self.fields['rol'].initial = self.instance.cargo.rol.tipo
            if self.instance.cargo.ncargo.grupo_escala:
                 self.fields['grupo_escala'].initial = self.instance.cargo.ncargo.grupo_escala.nivel
            

        # 2. SEGUNDO: Sobrescribir con datos del formulario (POST) si existen
        # Esto es crucial: si el usuario cambió la unidad/departamento, 
        # cargamos los nuevos querysets para que la validación pase.
        if "unidad" in self.data:
            try:
                # [Corrección Pylance] Validamos que no sea None antes de int()
                val_unidad = self.data.get("unidad")
                if val_unidad:
                    unidad_id = int(val_unidad)
                    f_dpto = self.fields["departamento"]
                    if isinstance(f_dpto, forms.ModelChoiceField):
                        f_dpto.queryset = Departamento.objects.filter(unidad_organizativa=unidad_id)
            except (ValueError, TypeError):
                pass

        tipos_con_motivo = list(NTipoContrato.objects.filter(requiere_motivo=True).values_list('id', flat=True))
        if 'tipo' in self.fields:
            self.fields['tipo'].widget.attrs['data-requiere-motivo'] = json.dumps(tipos_con_motivo)
            
        if "departamento" in self.data:
            try:
                val_dpto = self.data.get("departamento")
                if val_dpto:
                    dpto_id = int(val_dpto)
                    f_cargo = self.fields["cargo"]
                    if isinstance(f_cargo, forms.ModelChoiceField):
                        f_cargo.queryset = CargoPlantilla.objects.filter(departamento=dpto_id)
            except (ValueError, TypeError):
                pass

        # 3. TERCERO: ampliar los querysets cuando el formulario no viene de un POST
        # (`self.data` vacío) sino de un `initial` explícito con una unidad/departamento
        # propuestos que NO son los de la instancia — el caso de la pantalla de revisión
        # de Solicitudes (`solicitudes/views.py::_filas_de_comparacion`), que construye
        # el formulario con `instancia=objeto_actual` pero `initial=datos_propuestos`.
        # Sin esto, si el Moderador propuso otro Departamento/Cargo, ese pk no está entre
        # las opciones del `<select>` (que solo trae las del Departamento/Cargo actuales)
        # y el campo se ve vacío al Administrador aunque el dato sí esté guardado.
        if not self.is_bound and self.initial:
            try:
                unidad_id = self.initial.get('unidad')
                if unidad_id:
                    f_dpto = self.fields['departamento']
                    if isinstance(f_dpto, forms.ModelChoiceField):
                        f_dpto.queryset = (f_dpto.queryset | Departamento.objects.filter(
                            unidad_organizativa=unidad_id)).distinct()
            except (ValueError, TypeError):
                pass
            try:
                dpto_id = self.initial.get('departamento')
                if dpto_id:
                    f_cargo = self.fields['cargo']
                    if isinstance(f_cargo, forms.ModelChoiceField):
                        f_cargo.queryset = (f_cargo.queryset | CargoPlantilla.objects.filter(
                            departamento=dpto_id)).distinct()
            except (ValueError, TypeError):
                pass
                
        if 'reg_militar' in self.fields:
            self.fields['reg_militar'].required = True

        if 'fecha_alta_entidad' in self.fields:
            self.fields['fecha_alta_entidad'].required = True

        # El calendario no deja pasar de hoy + 30 días (3.9.0); `clean()` lo vuelve a comprobar.
        from .cronologia import fecha_maxima
        hoy_html = fecha_maxima().isoformat()
        for nombre in CAMPOS_FECHA_NO_FUTURA:
            if nombre in self.fields:
                self.fields[nombre].widget.attrs['max'] = hoy_html

        # --- CAMPOS QUE SOLO CAMBIA UN MOVIMIENTO DE NÓMINA (24-10-2026) ---
        # Al EDITAR un contrato no se pueden cambiar: hacerlo falsearía el histórico
        # del trabajador. Se cambian con un movimiento de nómina; si lo que hay es un
        # ERROR del contrato, el Moderador lo comunica con una solicitud personalizada y
        # el Administrador lo corrige en el editor del histórico (el aviso le ofrece abrirlo).
        # `disabled` hace que Django IGNORE lo que llegue en el envío y use el valor
        # actual, así que ni manipulando la petición se pueden cambiar. El valor actual
        # tiene que estar entre las opciones del desplegable para validarse, y como un
        # campo bloqueado no viaja, se añade aquí. No afecta al alta (sin `pk`) ni a
        # `MovimientoForm`, que es justo quien sí los cambia.
        if self.BLOQUEA_CAMPOS_DE_MOVIMIENTO and self.instance and self.instance.pk:
            cargo = self.instance.cargo if self.instance.cargo_id else None
            departamento = cargo.departamento if cargo else None
            valores = {
                'unidad': departamento.unidad_organizativa if departamento else None,
                'departamento': departamento,
                'cargo': cargo,
                'tipo': self.instance.tipo, 'motivo': self.instance.motivo,
                'tridente': self.instance.tridente,
            }
            for nombre in CAMPOS_SOLO_POR_MOVIMIENTO:
                campo = self.fields.get(nombre)
                if campo is None:
                    continue
                campo.disabled = True
                campo.required = False
                valor = valores.get(nombre)
                if isinstance(campo, forms.ModelChoiceField) and valor is not None:
                    # Las dos mitades con `.distinct()`: Django no une una consulta
                    # «sin repetidos» con otra que no lo es, y el paso 3 de arriba
                    # (pantalla de Solicitudes) ya deja `distinct` la de departamento
                    # y cargo. Sin esto, revisar una solicitud de Editar Contrato daba
                    # error 500 (27-10-2026).
                    campo.queryset = (campo.queryset.distinct()
                                      | type(valor).objects.filter(pk=valor.pk).distinct())
                    self.initial[nombre] = valor.pk

        # --- EL ESCUDO DEL SERVIDOR ---
        # Si la instancia ya existe y es de salario Fijo, bloqueamos el tridente desde Python
        if self.instance and self.instance.pk and self.instance.tipo_salario == 'FIJ':
            if 'tridente' in self.fields:
                self.fields['tridente'].widget.attrs['disabled'] = 'disabled'
                self.fields['tridente'].required = False

        # A) Radar de Tipos de Contrato oficiales
        tipos_plantilla = list(NTipoContrato.objects.filter(ocupa_plaza=True).values_list('id', flat=True))
        if 'tipo' in self.fields:
            self.fields['tipo'].widget.attrs['data-ocupa-plaza'] = json.dumps(tipos_plantilla)

        # B) LA CURA DE EDICIÓN: Si el form ya trae cargos precargados, les amarramos el mapa numérico
        if 'cargo' in self.fields and self.fields['cargo'].queryset.exists():
            cargos_qs = _optimizar_queryset_cargos(self.fields['cargo'].queryset)
            self.fields['cargo'].queryset = cargos_qs

            mapa = {}
            for c in cargos_qs:
                grupo = ""
                if c.ncargo and hasattr(c.ncargo, 'grupo_escala') and c.ncargo.grupo_escala:
                    grupo = c.ncargo.grupo_escala.nivel

                es_chofer = getattr(c.ncargo, 'chofer_profesional', False) if c.ncargo else False    
                
                mapa[c.pk] = {
                    'aprobadas': c.cant_aprobada, 
                    'ocupadas': c.plazas_fijas,
                    'grupo': grupo,
                    'funcionario': getattr(c, 'funcionario', False),
                    'designado': getattr(c, 'designado', False),
                    'de_confianza': getattr(c, 'de_confianza', False),
                    'chofer': es_chofer,
                    'en_plantilla': getattr(c, 'en_plantilla', True)
                }
            
            if self.instance and self.instance.pk and getattr(self.instance.tipo, 'ocupa_plaza', False):
                if self.instance.cargo_id in mapa:
                    mapa[self.instance.cargo_id]['ocupadas'] = max(0, mapa[self.instance.cargo_id]['ocupadas'] - 1)

            # --- LA SOLUCIÓN AL "NO RESULTS FOUND" ---
            # Inyectamos la clase y el mapa dinámicamente al widget original para no destruir los choices
            self.fields['cargo'].widget.__class__ = SelectCargosConPlazasWidget
            self.fields['cargo'].widget.mapa_plazas = mapa
            self.fields['cargo'].widget.attrs.update({'class': 'form-select select2-cargo'})

    # ---------------------------------------------------------
    # VALIDACIONES ESTRICTAS DE NEGOCIO (EL ESCUDO)
    # ---------------------------------------------------------
    # ------------------------------------------------------------------
    # IMPORTES DEL CONTRATO
    # ------------------------------------------------------------------
    #
    # Los cuatro no se guardan en el contrato (23-10-2026): el nomenclador manda.
    # Maestría y doctorado se deducen del grado científico del trabajador;
    # instructor y CNCI, de la entrada elegida en su desplegable. La nómina ya
    # emitida no cambia porque Pre-Nómina y cierres congelan su propia copia.

    #: Texto que se muestra cuando el trabajador tiene el grado pero el
    #: nomenclador está sin definir. Es un aviso, no un importe: el contrato
    #: guarda 0 y la regla CFG-003 de Subsanación reclama el nomenclador.
    TEXTO_NOMENCLADOR_VACIO = 'Nomenc. Vacío'
    TEXTO_NO_APLICA = 'No aplica'

    @staticmethod
    def _importe_del_grado(grado):
        """Importe del nomenclador para 'MC' o 'DC', o `None` si no está definido."""
        if not grado:
            return None
        registro = NImporteGradoCientifico.objects.filter(grado=grado).first()
        return registro.importe if registro else None

    def _preparar_importes(self):
        """Deja listos los desplegables y los textos de solo lectura.

        `texto_maestria` y `texto_doctorado` los pinta la plantilla en una caja
        de solo lectura. Van aparte del campo del formulario porque este es un
        número y tiene que poder mostrar «Nomenc. Vacío», que no lo es.
        """
        # Desplegables acotados a su tipo: la lista de Instructor no debe ofrecer
        # entradas de CNCI ni al revés.
        if 'instructor_nomenclador' in self.fields:
            self.fields['instructor_nomenclador'].queryset = (
                NPagoAdicional.objects.filter(tipo=NPagoAdicional.INSTRUCTOR))
            self.fields['instructor_nomenclador'].required = False
            self.fields['instructor_nomenclador'].empty_label = 'Sin instructor'
            self.fields['instructor_nomenclador'].widget.importes = dict(
                self.fields['instructor_nomenclador'].queryset.values_list('pk', 'importe'))
        if 'cnci_nomenclador' in self.fields:
            self.fields['cnci_nomenclador'].queryset = (
                NPagoAdicional.objects.filter(tipo=NPagoAdicional.CNCI))
            self.fields['cnci_nomenclador'].required = False
            self.fields['cnci_nomenclador'].empty_label = 'Sin CNCI'
            self.fields['cnci_nomenclador'].widget.importes = dict(
                self.fields['cnci_nomenclador'].queryset.values_list('pk', 'importe'))

        grado = getattr(self.aspirante, 'grado_cientifico', None) if self.aspirante else None
        importe = self._importe_del_grado(grado)

        # Un trabajador es máster, doctor o ninguna de las dos cosas: nunca las
        # dos. Lo garantiza el modelo (`grado_cientifico` es un solo campo con
        # opciones), así que aquí basta con repartir el importe al que toque y
        # dejar el otro en cero.
        self.texto_maestria = self.TEXTO_NO_APLICA
        self.texto_doctorado = self.TEXTO_NO_APLICA
        valores = {'maestria': Decimal('0.00'), 'doctorado': Decimal('0.00')}

        if grado in ('MC', 'DC'):
            campo = 'maestria' if grado == 'MC' else 'doctorado'
            if importe is None:
                texto = self.TEXTO_NOMENCLADOR_VACIO
            else:
                valores[campo] = importe
                texto = f'{importe:.2f}'
            setattr(self, f'texto_{campo}', texto)

        self.importes_del_grado = valores

    def clean_no_expediente(self):
        expediente = self.cleaned_data.get('no_expediente')
        if not expediente:
            raise forms.ValidationError("El número de expediente es obligatorio.")
        
        # Validar que solo contenga números enteros positivos mayores a 0
        try:
            exp_num = int(expediente)
            if exp_num <= 0:
                raise forms.ValidationError("El expediente debe ser mayor que 0.")
        except ValueError:
            raise forms.ValidationError("El expediente solo puede contener números.")

        # Único e irrepetible (decisión de RRHH del 24-10-2026): un número que ya usó
        # OTRA persona —aunque esté de baja— no se puede dar a nadie más. La misma
        # persona sí lo recupera al recontratarla.
        aspirante = self.aspirante or getattr(self.instance, 'aspirante', None)
        if aspirante is not None and expediente != getattr(self.instance, 'no_expediente', None):
            otro = _dueno_del_expediente(expediente, excluir_aspirante_id=aspirante.pk)
            if otro is not None:
                raise forms.ValidationError(
                    f'El expediente {expediente} ya pertenece a {otro}. Cada expediente es '
                    f'de una sola persona, aunque esté de baja.')
        return expediente

    def clean(self):
        cleaned_data = super().clean()
        cargo = cleaned_data.get('cargo')

        # --- AÑOS DE SERVICIO ANTERIORES (08-12-2026) ---
        # Al crear los pone quien crea el contrato; después, solo el Administrador y
        # quien tenga el permiso especial «Ajustar años de servicio».
        accion_anteriores = cleaned_data.get('anos_anteriores_accion') or ''
        if accion_anteriores == 'poner' and cleaned_data.get('anos_anteriores') is None:
            self.add_error(None, 'Escriba los años de servicio anteriores en años enteros (de 0 a 80) o cancele el cambio.')
        if accion_anteriores and self.instance.pk:
            from .antiguedad import puede_ajustar
            if not puede_ajustar(self.user):
                self.add_error(None, 'Solo el Administrador o quien tenga el permiso especial «Ajustar '
                                     'años de servicio» puede cambiar los años anteriores de un contrato '
                                     'ya creado.')
        
        # Obtener tipo_contrato del form, o de la instancia si estamos en un movimiento
        tipo_contrato = cleaned_data.get('tipo')
        if not tipo_contrato and self.instance:
            tipo_contrato = getattr(self.instance, 'tipo', None)
            
        tipo_salario = cleaned_data.get('tipo_salario')
        tridente = cleaned_data.get('tridente')

        # --- 1. LÓGICA UNIFICADA DEL TRIDENTE ---
        es_cuadro = cargo.ncargo.es_cuadro if (cargo and cargo.ncargo) else False

        es_fijo = (tipo_salario == 'FIJ')

        # REGLA DE ORO: Si es Fijo O es Cuadro, el Tridente se anula.
        if es_cuadro or es_fijo:
            cleaned_data['tridente'] = None
        else:
            # Si es Dinámico y NO es Cuadro, es estrictamente obligatorio.
            if not tridente:
                self.add_error('tridente', "El tridente es obligatorio para un salario dinámico en este cargo.")

        # --- 1.b MOTIVO OBLIGATORIO SEGÚN EL TIPO DE CONTRATO ---
        # Hasta ahora esto solo lo controlaba el JavaScript: si el campo llegaba vacío
        # (o deshabilitado, y por tanto sin enviarse), el contrato se guardaba con
        # motivo NULL sin ningún aviso. El servidor debe ser el que decida.
        if 'motivo' in self.fields and tipo_contrato and tipo_contrato.requiere_motivo:
            if not cleaned_data.get('motivo'):
                self.add_error(
                    'motivo',
                    f'Debe seleccionar un motivo para los contratos de tipo "{tipo_contrato.descripcion}".'
                )

        # --- 1.c UN CARGO FUERA DE PLANTILLA NO ADMITE CONTRATOS QUE OCUPEN PLAZA ---
        # El JS ya apaga esos tipos al elegir el cargo, pero el servidor es quien
        # decide: una plaza que no está en la plantilla aprobada no puede sostener
        # un contrato oficial.
        if cargo and tipo_contrato and tipo_contrato.ocupa_plaza and not cargo.en_plantilla:
            self.add_error(
                'tipo',
                f'El cargo "{cargo}" está fuera de la plantilla aprobada, por lo que no '
                f'admite contratos que ocupen plaza.'
            )

        # --- 2. VALIDACIÓN DE CAPACIDAD ---
        # Se cuentan los OTROS contratos que ocupan plaza en el cargo y se suma este
        # (25-10-2026). Antes, si el cargo no cambiaba, no se miraba nada: pasar de
        # Determinado a Indeterminado en un cargo lleno sobregiraba la plaza.
        if cargo and tipo_contrato and tipo_contrato.ocupa_plaza:
            from .plazas import ocupantes
            instancia = self.instance if (self.instance and self.instance.pk) else None
            otros = ocupantes(cargo, excluir=instancia.pk if instancia else None).count()
            if otros + 1 > cargo.cant_aprobada:
                # En `clean()` la instancia aún tiene los datos de antes de guardar.
                ya_ocupaba = bool(instancia and instancia.cargo_id == cargo.pk
                                  and instancia.tipo_id and instancia.tipo.ocupa_plaza)
                if not ya_ocupaba:
                    self.add_error('cargo', f'El cargo "{cargo}" no tiene plazas disponibles ({otros}/{cargo.cant_aprobada}).')
                elif self.BLOQUEAR_SI_SOBREGIRADO:
                    self.add_error(None, (
                        f'El cargo "{cargo}" está sobregirado: tiene {otros + 1} contratos que ocupan '
                        f'plaza y solo {cargo.cant_aprobada} aprobadas. No se puede guardar hasta '
                        f'resolverlo (movimiento de nómina, editor del histórico o subir las plazas '
                        f'aprobadas del cargo).'))

        # --- 3. F. ALTA ININTERRUMPIDA NUNCA POSTERIOR AL ALTA DEL CONTRATO ---
        # Solo aplica al formulario normal: el Django Admin usa el ModelForm
        # autogenerado (no este CAltaForm), así que ahí no corre esta regla.
        fecha_alta = cleaned_data.get('fecha_alta')
        fecha_alta_entidad = cleaned_data.get('fecha_alta_entidad')
        if fecha_alta and fecha_alta_entidad and fecha_alta_entidad > fecha_alta:
            # Al crear, la fecha del alta es la «Fecha Cargo Actual» que se acaba de
            # escribir. Al editar es la del Alta Inicial, que va oculta: la casilla
            # enseña la del cargo de hoy, que puede ser posterior (08-12-2026).
            if self.instance.pk:
                mensaje = ('La F. Alta Ininterrumpida no puede ser posterior al Alta Inicial '
                           f'del contrato ({fecha_alta:%d/%m/%Y}).')
            else:
                mensaje = 'La F. Alta Ininterrumpida no puede ser posterior a la Fecha Cargo Actual.'
            self.add_error('fecha_alta_entidad', mensaje)

        # --- 4. NINGUNA FECHA DEL CONTRATO ANTERIOR AL AÑO 1900 ---
        self._validar_ano_minimo(cleaned_data)

        # --- 4.b NI LA FECHA DE ALTA NI LA F. ALTA ININTERRUMPIDA SON FUTURAS ---
        # Decisión de RRHH del 23-10-2026. Las fechas de vencimiento (licencia,
        # recalificación, seguro) quedan fuera: son futuras por naturaleza.
        self._validar_no_futuras(cleaned_data)

        # --- 5. SIN MISIÓN NO HAY PAÍS, DÍAS NI IMPORTE ---
        # Hasta ahora `pais` se vaciaba solo porque el navegador no envía un
        # campo deshabilitado. Aquí lo decide el servidor, para todos los datos
        # de la misión y venga el envío de donde venga.
        if 'mision' in self.fields and not cleaned_data.get('mision'):
            for nombre in CAMPOS_DE_MISION:
                if nombre in self.fields:
                    cleaned_data[nombre] = None

        # --- 6. CAMPOS QUE DEPENDEN DE OTRO (18-11-2026) ---
        # En pantalla nacen deshabilitados y el JavaScript los activa; un campo
        # deshabilitado no viaja. Para no depender de eso, decide el servidor:
        # si el campo NO aplica, se vacía; si aplica pero no llegó en el envío, se
        # conserva lo guardado (antes se habría guardado vacío sin avisar).
        self._ajustar_campos_dependientes(cleaned_data, cargo)

        return cleaned_data

    def _campos_dependientes(self, cleaned_data, cargo):
        """`{campo: aplica}` de los campos que solo tienen sentido según otro dato."""
        def valor(nombre):
            # Un formulario que no trae el campo (el Movimiento no trae «Chófer» ni
            # «C. Formal») usa lo guardado en el contrato.
            if nombre in self.fields:
                return cleaned_data.get(nombre)
            return getattr(self.instance, nombre, None)

        if cargo is None and 'cargo' not in self.fields:
            cargo = getattr(self.instance, 'cargo', None)

        def del_cargo(atributo):
            return bool(cargo and getattr(cargo, atributo, False))

        profesional = bool(valor('profesional'))
        return {
            'fecha_vence_lic': profesional, 'fecha_vence_recal': profesional, 'fecha_vence_seg': profesional,
            'c_formal_res': bool(valor('c_formal')),
            'funcionario_res': del_cargo('funcionario'),
            'designado_res': del_cargo('designado'),
            'confianza_res': del_cargo('de_confianza'),
        }

    def _ajustar_campos_dependientes(self, cleaned_data, cargo):
        for nombre, aplica in self._campos_dependientes(cleaned_data, cargo).items():
            if nombre not in self.fields or self.fields[nombre].disabled:
                continue
            if not aplica:
                cleaned_data[nombre] = None
            elif self.add_prefix(nombre) not in self.data and self.instance and self.instance.pk:
                cleaned_data[nombre] = getattr(self.instance, nombre, None)

    def _validar_no_futuras(self, cleaned_data):
        """Rechaza una fecha de alta o F. Alta Ininterrumpida de más de 30 días después de
        hoy (3.9.0; antes, cualquier fecha futura).

        Igual que `_validar_ano_minimo`, se salta el valor que YA está guardado: si un
        contrato antiguo tiene una fecha futura, abrirlo para corregir otra cosa no debe
        bloquearse por un campo que el usuario no puede tocar (Subsanación lo señala).
        """
        from .cronologia import DIAS_FUTUROS, fecha_maxima
        tope = fecha_maxima()
        for nombre in CAMPOS_FECHA_NO_FUTURA:
            if nombre not in self.fields:
                continue
            valor = cleaned_data.get(nombre)
            if not valor or valor <= tope or valor == getattr(self.instance, nombre, None):
                continue
            etiqueta = self.fields[nombre].label or nombre
            self.add_error(nombre, f'"{etiqueta}" no puede ser más de {DIAS_FUTUROS} días '
                                   f'posterior a hoy (último día: {tope:%d/%m/%Y}).')

    def _validar_ano_minimo(self, cleaned_data):
        """Rechaza las fechas con un año imposible (ver `ANO_MINIMO_FECHAS`).

        Se salta el valor que YA está guardado en el contrato. Es deliberado: en
        producción pueden existir contratos históricos con una fecha imposible ya
        registrada, y `fecha_alta` ni siquiera es editable en el formulario de edición
        (`updt_contrato.html` la pinta de solo lectura). Sin esta excepción, abrir uno de
        esos contratos para corregir cualquier otra cosa daría un error en un campo que
        el usuario no puede tocar, y el contrato quedaría imposible de editar.

        Lo ya guardado no se pierde de vista: la regla CTR-017 de Subsanación lista los
        contratos con la F. Alta Ininterrumpida anterior a 1900 para que se corrijan uno a uno.
        Y en cuanto alguien cambia la fecha, el valor nuevo sí pasa por aquí.
        """
        for nombre in CAMPOS_FECHA_CONTRATO:
            if nombre not in self.fields:
                continue
            valor = cleaned_data.get(nombre)
            if not valor or valor.year >= ANO_MINIMO_FECHAS:
                continue
            if valor == getattr(self.instance, nombre, None):
                continue
            etiqueta = self.fields[nombre].label or nombre
            self.add_error(
                nombre,
                f'El año de "{etiqueta}" debe ser {ANO_MINIMO_FECHAS} o posterior. '
                f'Revise que haya escrito el año completo (por ejemplo 2022, no 0002).'
            )
    

   


class MovimientoForm(CAltaForm):
    # El movimiento es precisamente quien cambia esos campos.
    BLOQUEA_CAMPOS_DE_MOVIMIENTO = False
    # Y es una de las formas de resolver una plaza sobregirada: no se bloquea.
    BLOQUEAR_SI_SOBREGIRADO = False
    fecha_efectiva = forms.DateField(
        label='Fecha Efectiva del Movimiento',
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
        required=True
    )

    fecha_solicitud = forms.DateField(
        label='Fecha de Solicitud',
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
        required=False
    )
    observaciones = forms.CharField(
        label='Observaciones',
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        required=False
    )
    # «Se mantiene / Se renueva» (15-12-2026): renovar es una decisión explícita. La
    # pantalla la trae marcada según los cambios; si no llega (otra pantalla, un envío
    # antiguo), la vista aplica la misma regla (`contratos.models.renueva_por_defecto`).
    renovacion = forms.ChoiceField(
        label='Duración del contrato',
        choices=(('mantiene', 'Se mantiene'), ('renueva', 'Se renueva')),
        required=False, widget=forms.RadioSelect)

    class Meta(CAltaForm.Meta):
        fields = ('unidad', 'departamento', 'cargo', 'tipo', 'motivo', 'duracion',
                  'tipo_salario', 'tridente', 'fecha_efectiva', 'fecha_solicitud', 'observaciones',
                  'c_formal_res', 'funcionario_res', 'designado_res', 'confianza_res')

    def clean_fecha_efectiva(self):
        """Misma regla que las fechas del contrato (`ANO_MINIMO_FECHAS`): un «0026»
        tecleado en vez de «2026» se rechaza aquí. Antes el asistente de contratación
        guardaba el contrato con esa fecha antes de validar y la regla no llegaba a
        actuar (contrato 79991 de la base de pruebas, 13-10-2026)."""
        fecha = self.cleaned_data.get('fecha_efectiva')
        if fecha and fecha.year < ANO_MINIMO_FECHAS:
            raise forms.ValidationError(
                f'El año de la fecha efectiva debe ser {ANO_MINIMO_FECHAS} o posterior. '
                f'Revise que haya escrito el año completo (por ejemplo 2022, no 0002).')
        # Hasta 30 días después de hoy (3.9.0; antes ninguna fecha futura). La
        # comparación con el resto del histórico la hace `contratos/cronologia.py`.
        from .cronologia import validar_fecha_no_futura
        error = validar_fecha_no_futura(fecha, 'La fecha efectiva')
        if error:
            raise forms.ValidationError(error)
        return fecha

    def clean_fecha_solicitud(self):
        fecha = self.cleaned_data.get('fecha_solicitud')
        from .cronologia import validar_fecha_no_futura
        error = validar_fecha_no_futura(fecha, 'La fecha de solicitud')
        if error:
            raise forms.ValidationError(error)
        return fecha

    def __init__(self, *args, unidad_id=None, departamento_id=None, **kwargs):
        super().__init__(*args, **kwargs)

        # Los combos dependientes se pueblan AQUÍ, no desde la vista después de
        # construir el formulario. El bloque B de más abajo arma el mapa de plazas
        # recorriendo el queryset de 'cargo': si todavía estuviera vacío, las <option>
        # saldrían sin data-aprobadas/data-ocupadas y el JS del modal vaciaría el
        # cargo creyendo que el puesto está lleno (0/0).
        if unidad_id:
            f_dpto_dep = self.fields['departamento']
            if isinstance(f_dpto_dep, forms.ModelChoiceField):
                f_dpto_dep.queryset = Departamento.objects.filter(unidad_organizativa_id=unidad_id)
        if departamento_id:
            f_cargo_dep = self.fields['cargo']
            if isinstance(f_cargo_dep, forms.ModelChoiceField):
                f_cargo_dep.queryset = CargoPlantilla.objects.filter(departamento_id=departamento_id)

        # 1. Bloquear Expediente (Read Only)
        if 'no_expediente' in self.fields:
            self.fields['no_expediente'].widget.attrs['readonly'] = 'readonly'
            self.fields['no_expediente'].required = False
        
        # 2. Ocultar o desactivar la fecha_alta original (porque usaremos la efectiva)
        if 'fecha_alta' in self.fields:
            self.fields['fecha_alta'].widget = forms.HiddenInput()
            self.fields['fecha_alta'].required = False

        if 'fecha_alta_entidad' in self.fields:
            self.fields['fecha_alta_entidad'].widget = forms.HiddenInput()
            self.fields['fecha_alta_entidad'].required = False

        # Ni la fecha efectiva ni la de solicitud pueden pasar de hoy + 30 días (3.9.0).
        from .cronologia import fecha_maxima
        for nombre in ('fecha_efectiva', 'fecha_solicitud'):
            self.fields[nombre].widget.attrs['max'] = fecha_maxima().isoformat()

        # 3. Campos obligatorios para el movimiento
        self.fields['unidad'].required = True
        self.fields['departamento'].required = True
        self.fields['cargo'].required = True

        # --- 4. LIMPIEZA DE HTMX HEREDADO ---
        # Eliminamos los llamados HTMX de la clase padre para evitar que busquen 
        # contenedores inexistentes en el modal de movimiento.
        for campo in ['cargo', 'tridente', 'tipo_salario']:
            if campo in self.fields:
                attrs = self.fields[campo].widget.attrs
                for hx_attr in ['hx-get', 'hx-target', 'hx-swap', 'hx-trigger', 'hx-include']:
                    attrs.pop(hx_attr, None)

        # --- EL ESCUDO DEL SERVIDOR ---
        # Si la instancia ya existe y es de salario Fijo, bloqueamos el tridente desde Python
        if self.instance and self.instance.pk and self.instance.tipo_salario == 'FIJ':
            if 'tridente' in self.fields:
                self.fields['tridente'].widget.attrs['disabled'] = 'disabled'
                self.fields['tridente'].required = False

        # A) Radar de Tipos de Contrato oficiales
        tipos_plantilla = list(NTipoContrato.objects.filter(ocupa_plaza=True).values_list('id', flat=True))
        if 'tipo' in self.fields:
            self.fields['tipo'].widget.attrs['data-ocupa-plaza'] = json.dumps(tipos_plantilla)

        # B) LA CURA DE MOVIMIENTOS:
        if 'cargo' in self.fields and self.fields['cargo'].queryset.exists():
            cargos_qs = _optimizar_queryset_cargos(self.fields['cargo'].queryset)
            self.fields['cargo'].queryset = cargos_qs

            mapa = {}
            for c in cargos_qs:
                grupo = ""
                if c.ncargo and hasattr(c.ncargo, 'grupo_escala') and c.ncargo.grupo_escala:
                    grupo = c.ncargo.grupo_escala.nivel
                
                mapa[c.pk] = {
                    'aprobadas': c.cant_aprobada, 
                    'ocupadas': c.plazas_fijas,
                    'grupo': grupo,
                    'funcionario': getattr(c, 'funcionario', False),
                    'designado': getattr(c, 'designado', False),
                    'de_confianza': getattr(c, 'de_confianza', False),
                    'en_plantilla': getattr(c, 'en_plantilla', True)
                }
            
            if self.instance and self.instance.pk and getattr(self.instance.tipo, 'ocupa_plaza', False):
                if self.instance.cargo_id in mapa:
                    mapa[self.instance.cargo_id]['ocupadas'] = max(0, mapa[self.instance.cargo_id]['ocupadas'] - 1)

            # --- LA SOLUCIÓN AL "NO RESULTS FOUND" ---
            # Inyectamos la clase y el mapa dinámicamente al widget original para no destruir los choices
            self.fields['cargo'].widget.__class__ = SelectCargosConPlazasWidget
            self.fields['cargo'].widget.mapa_plazas = mapa
            self.fields['cargo'].widget.attrs.update({'class': 'form-select select2-cargo'})

        # Números de resolución (24-10-2026): en el movimiento NUNCA van
        # deshabilitados. Un campo deshabilitado no viaja en el envío y Django lo
        # guardaría vacío, borrando el número que ya tenía el contrato. Los que no
        # aplican al cargo nuevo se OCULTAN en la plantilla, sin perder su valor.
        for campo in self.CAMPOS_RESOLUCION:
            if campo in self.fields:
                self.fields[campo].widget.attrs.pop('disabled', None)
                self.fields[campo].required = False

    #: Los números de resolución que se pueden escribir desde el movimiento. Son
    #: opcionales (a veces llegan semanas después) y sustituyen a los del contrato.
    CAMPOS_RESOLUCION = ('c_formal_res', 'funcionario_res', 'designado_res', 'confianza_res')
    #: Lo que de verdad cambia un movimiento de nómina: sin ninguno de estos, no
    #: hay movimiento que registrar.
    CAMPOS_DEL_MOVIMIENTO = ('cargo', 'tipo', 'motivo', 'duracion', 'tipo_salario', 'tridente')

    def clean(self):
        """Cada número solo se guarda si el cargo NUEVO (o la Calificación formal del
        contrato) lo pide; el que deja de aplicar se vacía, igual que hace el
        formulario del contrato al cambiar de cargo."""
        cleaned_data = super().clean()
        cargo = cleaned_data.get('cargo') or getattr(self.instance, 'cargo', None)
        aplica = {
            'c_formal_res': bool(getattr(self.instance, 'c_formal', False)),
            'funcionario_res': bool(cargo and cargo.funcionario),
            'designado_res': bool(cargo and cargo.designado),
            'confianza_res': bool(cargo and cargo.de_confianza),
        }
        for campo, si_aplica in aplica.items():
            if campo in cleaned_data:
                valor = (cleaned_data.get(campo) or '').strip()
                cleaned_data[campo] = valor if (si_aplica and valor) else None
        return cleaned_data


class ExportarContratoWordForm(forms.Form):
    # 0. Tipo de documento a generar
    TIPO_DOCUMENTO_CHOICES = [
        ('creacion', 'Contrato de Trabajo (Creación)'),
        ('modificacion', 'Modificación al Contrato de Trabajo'),
    ]
    tipo_documento = forms.ChoiceField(
        choices=TIPO_DOCUMENTO_CHOICES,
        initial='creacion',
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'})
    )

    # 1. Firma Cuadro (El queryset se inyecta desde la vista)
    firma_cuadro = forms.ModelChoiceField(
        queryset=None, 
        required=False,
        empty_label="Seleccione quién firma el contrato...",
        widget=forms.Select(attrs={'class': 'form-select select2-basic'})
    )

    # 2. Resolución Salario Escala
    resolucion_salario_escala = forms.CharField(
        max_length=14,
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control', 
            'placeholder': 'Ej: Res. 12/2023'
        })
    )

    # 3. Fecha Efectiva
    fecha_efectiva = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            'class': 'form-control', 
            'type': 'date'
        })
    )

    # 4. Jornada
    jornada_texto = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control', 
            'placeholder': 'Ej: Lunes a Viernes'
        })
    )

    # 5. Horario
    horario_texto = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control', 
            'placeholder': 'Ej: 8:00 am a 5:00 pm'
        })
    )

    # 6. Sistema de Pago (Texto libre, sin validadores estrictos)
    sistema_pago = forms.CharField(
        max_length=30,
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control', 
            'placeholder': 'Ej: Pago por Resultado'
        })
    )

    # 7. Nocturnidad (Texto libre para la plantilla)
    nocturnidad_texto = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ej: 7:00 pm a 11:00 pm'
        })
    )

    # 8. Período de Pago
    periodo_pago = forms.ChoiceField(
        choices=[('Quincenal', 'Quincenal'), ('Mensual', 'Mensual')],
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )

    # 9. Observaciones (Motivo del cambio) — solo obligatorio si es modificación
    observaciones = forms.CharField(
        label='Motivo del cambio (Observaciones)',
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3})
    )

    def __init__(self, *args, **kwargs):
        # Extraemos el queryset de los cuadros que la Vista haya preparado
        cuadros_qs = kwargs.pop('cuadros_qs', None)
        
        super().__init__(*args, **kwargs)

        # Asignamos el queryset al campo si fue proporcionado
        if cuadros_qs is not None:
            self.fields['firma_cuadro'].queryset = cuadros_qs

    def clean(self):
        cleaned_data = super().clean()
        tipo = cleaned_data.get('tipo_documento')
        if tipo == 'modificacion' and not cleaned_data.get('observaciones', '').strip():
            self.add_error('observaciones', 'Debe indicar el motivo del cambio para generar una modificación.')
        return cleaned_data