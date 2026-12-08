"""Pruebas del ciclo de cierres mensuales.

Dos bloques con intención distinta:

* `ReglasDeCalendario` no toca la base de datos. Cubre los bordes que se rompen en
  silencio (en plazo el 25 y fuera el 26, el salto de diciembre a enero, los días
  1 a 3 para actualizar) y es la red que protege cualquier retoque futuro de
  `periodos.py`. Ciclo vigente desde el 08-12-2026: se declara del 20 a fin de mes,
  Orbith cierra sola a fin de mes y el cierre automático se actualiza del 1 al 3.
* El resto verifica que la fotografía es **realmente** inmutable. Ese es el motivo
  por el que existe el módulo: si cambiar un nomenclador moviera un cierre ya
  declarado, todo lo demás sobraría.

No se prueban plantillas ni HTML: se prueba `servicios.py`, único punto por el que
pasa cualquier cambio de estado.
"""

from contextlib import contextmanager
from datetime import date, datetime
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from bolsa.models import Aspirante
from cierres import integracion, servicios
from cierres.constantes import (COLOR_AZUL, COLOR_NARANJA, COLOR_ROJO,
                                COLOR_SIN_HIJAS, COLOR_VERDE)
from cierres.models import (CierreCargo, CierreUnidad, EstadoCierreUnidad,
                            EstadoUnidad)
from cierres.periodos import (Periodo, desde_clave, en_plazo_ordinario, en_ventana,
                              fue_en_plazo, periodo_a_cerrar_automaticamente,
                              periodo_actualizable, periodo_declarable,
                              periodos_pendientes, puede_reabrirse,
                              ultimo_dia_del_mes)
from contratos.models import CAlta
from nomencladores.models import (NCargo, NGrupoEscala, NMunicipio, NProvincia,
                                  NTipoContrato, NTipoUnidadOrganizativa)
from strorganizativa.models import CargoPlantilla, Departamento, UnidadOrganizativa
from usuarios.models import CustomUser

AGOSTO = Periodo(2026, 8)
JULIO = Periodo(2026, 7)
JUNIO = Periodo(2026, 6)
SEPTIEMBRE = Periodo(2026, 9)
OCTUBRE = Periodo(2026, 10)
NOVIEMBRE = Periodo(2026, 11)
DICIEMBRE = Periodo(2026, 12)


class ReglasDeCalendario(SimpleTestCase):
    """Aritmética de períodos. Sin base de datos, así que corre en milisegundos."""

    def test_se_declara_del_20_a_fin_de_mes_y_en_plazo_hasta_el_25(self):
        self.assertFalse(en_ventana(date(2026, 8, 19)))
        self.assertTrue(en_ventana(date(2026, 8, 20)))
        self.assertTrue(en_ventana(date(2026, 8, 26)))
        self.assertTrue(en_ventana(date(2026, 8, 31)))
        self.assertTrue(en_plazo_ordinario(date(2026, 8, 25)))
        self.assertFalse(en_plazo_ordinario(date(2026, 8, 26)))

    def test_tambien_se_reclama_a_quien_nunca_declaro(self):
        """Desde el 08-12-2026 todas las unidades están obligadas."""
        self.assertEqual(periodos_pendientes(None, date(2026, 8, 26)), [AGOSTO])
        self.assertEqual(periodos_pendientes(None, date(2026, 8, 10)), [])

    def test_antes_del_dia_20_no_se_puede_declarar(self):
        self.assertIsNone(periodo_declarable(JULIO, date(2026, 8, 5)))

    def test_declaracion_ordinaria_dentro_de_la_ventana(self):
        self.assertEqual(periodo_declarable(JULIO, date(2026, 8, 22)), AGOSTO)

    def test_pasado_el_25_aun_declara_su_mes_hasta_fin_de_mes(self):
        self.assertEqual(periodo_declarable(JULIO, date(2026, 8, 26)), AGOSTO)
        self.assertEqual(periodo_declarable(JULIO, date(2026, 8, 31)), AGOSTO)

    def test_un_mes_pasado_ya_no_se_declara(self):
        """Ya no hay regularización: agosto lo cierra Orbith sola."""
        self.assertIsNone(periodo_declarable(JULIO, date(2026, 9, 10)))
        self.assertEqual(periodo_declarable(JULIO, date(2026, 9, 22)), SEPTIEMBRE)

    def test_quien_ya_cerro_el_mes_no_puede_volver_a_declarar(self):
        self.assertIsNone(periodo_declarable(AGOSTO, date(2026, 8, 24)))
        self.assertIsNone(periodo_declarable(AGOSTO, date(2026, 9, 1)))

    def test_no_se_arrastran_meses(self):
        self.assertIsNone(periodo_declarable(JUNIO, date(2026, 10, 15)))
        self.assertEqual(periodos_pendientes(JUNIO, date(2026, 10, 15)), [])
        self.assertEqual(periodos_pendientes(JUNIO, date(2026, 10, 22)), [OCTUBRE])

    def test_el_cierre_automatico_se_actualiza_del_dia_1_al_3(self):
        self.assertEqual(periodo_actualizable(date(2026, 9, 1)), AGOSTO)
        self.assertEqual(periodo_actualizable(date(2026, 9, 3)), AGOSTO)
        self.assertIsNone(periodo_actualizable(date(2026, 9, 4)))
        self.assertEqual(periodo_actualizable(date(2027, 1, 2)), DICIEMBRE)

    def test_orbith_cierra_sola_desde_diciembre_de_2026(self):
        """Noviembre de 2026 y los anteriores se quedan como estaban."""
        self.assertIsNone(periodo_a_cerrar_automaticamente(date(2026, 12, 1)))
        self.assertEqual(periodo_a_cerrar_automaticamente(date(2027, 1, 1)), DICIEMBRE)
        self.assertEqual(periodo_a_cerrar_automaticamente(date(2027, 1, 15)), DICIEMBRE)

    def test_ultimo_dia_del_mes(self):
        self.assertEqual(ultimo_dia_del_mes(date(2027, 2, 10)), 28)
        self.assertEqual(ultimo_dia_del_mes(date(2028, 2, 10)), 29)
        self.assertEqual(ultimo_dia_del_mes(date(2026, 11, 1)), 30)

    def test_el_mes_en_curso_solo_cuenta_tras_abrirse_su_ventana(self):
        self.assertNotIn(OCTUBRE, periodos_pendientes(JUNIO, date(2026, 10, 15)))
        self.assertIn(OCTUBRE, periodos_pendientes(JUNIO, date(2026, 10, 22)))

    def test_cambio_de_anno(self):
        self.assertEqual(Periodo(2026, 12).siguiente(), Periodo(2027, 1))
        self.assertEqual(Periodo(2026, 1).anterior(), Periodo(2025, 12))
        self.assertEqual(
            periodo_declarable(Periodo(2026, 12), date(2027, 1, 21)),
            Periodo(2027, 1))

    def test_solo_esta_en_plazo_el_mes_en_curso_dentro_de_su_ventana(self):
        self.assertTrue(fue_en_plazo(AGOSTO, date(2026, 8, 22)))
        self.assertFalse(fue_en_plazo(AGOSTO, date(2026, 8, 26)))
        self.assertFalse(fue_en_plazo(AGOSTO, date(2026, 9, 10)))

    def test_solo_se_reabre_del_20_al_25(self):
        """Pasado el 25 lo declarado queda fijo (decidido el 08-12-2026)."""
        self.assertTrue(puede_reabrirse(AGOSTO, date(2026, 8, 22)))
        self.assertFalse(puede_reabrirse(AGOSTO, date(2026, 8, 26)))
        self.assertFalse(puede_reabrirse(AGOSTO, date(2026, 9, 22)))

    def test_las_claves_de_url_no_lanzan_con_basura(self):
        self.assertEqual(AGOSTO.clave, '2026-08')
        self.assertEqual(desde_clave('2026-08'), AGOSTO)
        self.assertIsNone(desde_clave('diciembre'))
        self.assertIsNone(desde_clave('2026-13'))


class BaseCierres(TestCase):
    """Una unidad con un departamento, dos cargos y un contrato.

    `tipo_unidad` es una UEB de hoja (ni principal ni subunidad): es la que
    declara de verdad, como cualquier unidad real con plantilla propia. Las
    unidades PRINCIPALES (padre) no declaran — su estado se deriva de sus
    hijas — así que los tests de ese comportamiento viven aparte, en
    `PadresEHijasNoSeCascadean`, con su propio tipo `es_principal=True`.
    """

    @classmethod
    def setUpTestData(cls):
        cls.tipo_unidad = NTipoUnidadOrganizativa.objects.create(
            descripcion='UEB', es_principal=False, es_subunidad=False)
        cls.unidad = UnidadOrganizativa.objects.create(
            descripcion='UEB Central', tipo=cls.tipo_unidad, grupo_nomina=1)
        cls.otra_unidad = UnidadOrganizativa.objects.create(
            descripcion='UEB Norte', tipo=cls.tipo_unidad, grupo_nomina=2)
        cls.departamento = Departamento.objects.create(
            descripcion='Contabilidad', unidad_organizativa=cls.unidad, orden_informe=1)

        cls.grupo = NGrupoEscala.objects.create(nivel='IV')
        cls.ncargo = NCargo.objects.create(
            descripcion='Especialista B', cat_ocupacional='TEC',
            grupo_escala=cls.grupo, salario_basico=4000, puesto_clave=True)
        cls.otro_ncargo = NCargo.objects.create(
            descripcion='Operario', cat_ocupacional='OPE',
            grupo_escala=cls.grupo, salario_basico=2000)

        cls.cargo = CargoPlantilla.objects.create(
            ncargo=cls.ncargo, departamento=cls.departamento,
            cant_aprobada=10, orden_informe=1)
        cls.cargo_dos = CargoPlantilla.objects.create(
            ncargo=cls.otro_ncargo, departamento=cls.departamento,
            cant_aprobada=4, orden_informe=2)

        cls.provincia = NProvincia.objects.create(nombre='La Habana', siglas='LHA')
        cls.municipio = NMunicipio.objects.create(
            nombre='Playa', provincia=cls.provincia, siglas='PLA')
        cls.tipo_contrato = NTipoContrato.objects.create(
            descripcion='Indeterminado', ocupa_plaza=True)
        cls.aspirante = Aspirante.objects.create(nivel_educ='SA', 
            nombre='Ana', papellido='Pérez', sapellido='Gómez',
            doc_identidad='85010112345', estado='ACTIVO', sexo='F', raza='BL',
            provincia=cls.provincia, municipio=cls.municipio)
        cls.contrato = CAlta.objects.create(
            aspirante=cls.aspirante, no_expediente='00100',
            tipo=cls.tipo_contrato, cargo=cls.cargo, fecha_alta=date(2026, 1, 15))

        cls.admin = CustomUser.objects.create_user(
            username='admin_cierres', password='x', es_admin=True)
        cls.moderador = CustomUser.objects.create_user(
            username='mod_cierres', password='x', es_moderador=True)
        cls.moderador.unidades.add(cls.unidad)
        cls.ajeno = CustomUser.objects.create_user(
            username='mod_ajeno', password='x', es_moderador=True)
        cls.ajeno.unidades.add(cls.otra_unidad)

    def declarar(self, hoy=date(2026, 8, 22), usuario=None, unidad=None):
        return servicios.declarar_actualizada(
            unidad or self.unidad, usuario or self.admin, hoy=hoy)


@contextmanager
def fingir_hoy(dia):
    """Simula la fecha del sistema en la capa HTTP.

    Las vistas llaman a `date.today()` porque un usuario no elige en qué día
    declara — sería justo la puerta trasera que el módulo trata de cerrar. Para
    poder probarlas fuera de la ventana hay que fingir el calendario en los tres
    módulos que lo consultan: `integracion` decide qué botones ofrece el Gestor
    de Plantilla, `views` atiende la petición y `servicios` vuelve a comprobarlo
    por su cuenta antes de escribir nada.
    """
    class FechaFija(date):
        @classmethod
        def today(cls):
            return dia

    with mock.patch('cierres.views.date', FechaFija), \
            mock.patch('cierres.servicios.date', FechaFija), \
            mock.patch('cierres.integracion.date', FechaFija):
        yield


class CapturaDeLaFotografia(BaseCierres):

    def test_captura_todos_los_cargos_y_contratos_de_la_unidad(self):
        cierre = self.declarar()
        self.assertEqual(cierre.cargos.count(), 2)
        self.assertEqual(cierre.contratos.count(), 1)
        self.assertEqual(cierre.total_plazas_aprobadas, 14)

    def test_no_captura_lo_de_otras_unidades(self):
        Departamento.objects.create(
            descripcion='Ajeno', unidad_organizativa=self.otra_unidad, orden_informe=1)
        cierre = self.declarar()
        self.assertEqual(cierre.cargos.count(), 2)

    def test_cada_contrato_queda_enlazado_a_su_cargo(self):
        cierre = self.declarar()
        fila = cierre.contratos.first()
        self.assertIsNotNone(fila.cierre_cargo)
        self.assertEqual(fila.cierre_cargo.cargo_id_original, self.cargo.pk)

    def test_congela_los_atributos_del_nomenclador(self):
        cierre = self.declarar()
        fila = cierre.cargos.get(cargo_id_original=self.cargo.pk)
        self.assertEqual(fila.cat_ocupacional, 'TEC')
        self.assertTrue(fila.puesto_clave)
        self.assertEqual(fila.grupo_escala_nivel, 'IV')

    def test_cambiar_el_nomenclador_no_mueve_un_cierre_ya_declarado(self):
        """**La prueba que justifica todo el módulo.**

        Sin congelar `cat_ocupacional`, reclasificar un NCargo en octubre
        cambiaría en qué fila del consolidado aparece agosto, y el informe ya
        firmado dejaría de cuadrar.
        """
        cierre = self.declarar()

        NCargo.objects.filter(pk=self.ncargo.pk).update(
            cat_ocupacional='SER', descripcion='Renombrado', puesto_clave=False)

        fila = cierre.cargos.get(cargo_id_original=self.cargo.pk)
        self.assertEqual(fila.cat_ocupacional, 'TEC')
        self.assertEqual(fila.ncargo_descripcion, 'Especialista B')
        self.assertTrue(fila.puesto_clave)

    def test_borrar_un_contrato_no_mueve_el_cierre(self):
        """Al dar de baja, el CAlta se borra físicamente. Si el informe histórico
        dependiera de él, agosto perdería trabajadores retroactivamente."""
        cierre = self.declarar()
        self.contrato.delete()

        self.assertEqual(cierre.contratos.count(), 1)
        self.assertEqual(CAlta.objects.count(), 0)

    def test_congela_la_estructura_de_la_unidad(self):
        cierre = self.declarar()
        self.unidad.descripcion = 'Renombrada'
        self.unidad.save()

        cierre.refresh_from_db()
        self.assertEqual(cierre.unidad_descripcion, 'UEB Central')


class DatosDelTrabajadorEnLaFotografia(BaseCierres):
    """La fotografía trata dos clases de datos personales de forma distinta.

    Lo que EVOLUCIONA con el tiempo (la formación) se congela: un informe de
    2024 debe decir qué título tenía esa persona en 2024. Lo que NO es historia
    (contacto, ubicación, tallas) se lee en vivo, para que corregir hoy un dato
    mal cargado arregle también los cierres ya tomados.
    """

    def test_congela_la_formacion_y_la_fecha_de_nacimiento(self):
        self.aspirante.nivel_educ = 'TM'
        self.aspirante.grado_cientifico = 'MC'
        self.aspirante.titulo_oro = True
        self.aspirante.save()

        cierre = self.declarar()
        fila = cierre.contratos.get()

        self.assertEqual(fila.nivel_educ, 'TM')
        self.assertEqual(fila.grado_cientifico, 'MC')
        self.assertTrue(fila.titulo_oro)
        # `Aspirante.fecha_nacimiento` no se teclea: la deduce `save()` del
        # carné. Lo que importa aquí es que la fotografía copie ese valor.
        self.aspirante.refresh_from_db()
        self.assertEqual(fila.fecha_nacimiento, self.aspirante.fecha_nacimiento)
        self.assertIsNotNone(fila.fecha_nacimiento)

    def test_terminar_una_maestria_despues_no_reescribe_el_pasado(self):
        self.aspirante.nivel_educ = 'TM'
        self.aspirante.save()
        cierre = self.declarar()

        self.aspirante.nivel_educ = 'NS'
        self.aspirante.save()

        fila = cierre.contratos.get()
        self.assertEqual(fila.nivel_educ, 'TM')

    def test_corregir_un_dato_de_contacto_si_llega_al_historico(self):
        """El caso opuesto: `aspirante_vivo` es una relación viva a propósito."""
        cierre = self.declarar()
        otra_provincia = NProvincia.objects.create(nombre='Matanzas', siglas='MTZ')
        otro_municipio = NMunicipio.objects.create(
            nombre='Cárdenas', provincia=otra_provincia, siglas='CAR')
        self.aspirante.provincia = otra_provincia
        self.aspirante.municipio = otro_municipio
        self.aspirante.save()

        fila = cierre.contratos.get()
        self.assertEqual(fila.aspirante_vivo.provincia, otra_provincia)

    def test_borrar_a_la_persona_no_borra_su_fila_del_cierre(self):
        """`aspirante_vivo` es SET_NULL: el cierre es un documento histórico y
        tiene que sobrevivir aunque la persona ya no exista."""
        cierre = self.declarar()
        self.contrato.delete()
        self.aspirante.delete()

        fila = cierre.contratos.get()
        self.assertIsNone(fila.aspirante_vivo)
        # Lo congelado sigue ahí: el histórico no pierde a la persona.
        self.assertEqual(fila.aspirante_nombre, 'Ana Pérez Gómez')

    def test_el_periodo_se_guarda_como_clave_para_el_desplegable(self):
        cierre = self.declarar(hoy=date(2026, 8, 22))
        self.assertEqual(cierre.periodo_clave, '2026-08')


class FuentesHistoricasDeInformeInteligente(BaseCierres):
    """Las fotografías, expuestas como fuentes de Informe Inteligente.

    Es la única forma de informar sobre un mes pasado: los datos vivos no
    sirven porque al dar de baja a alguien su contrato se borra físicamente.
    """

    def test_el_desplegable_solo_ofrece_meses_realmente_cerrados(self):
        from informe_inteligente.metadata import _opciones_periodos_cerrados

        self.assertEqual(_opciones_periodos_cerrados(), [])

        self.declarar(hoy=date(2026, 8, 22))
        self.assertEqual(_opciones_periodos_cerrados(), [('2026-08', 'Agosto 2026')])

    def test_los_periodos_se_ofrecen_del_mas_reciente_al_mas_antiguo(self):
        from informe_inteligente.metadata import _opciones_periodos_cerrados

        self.declarar(hoy=date(2026, 8, 22))
        self.declarar(hoy=date(2026, 9, 22))

        self.assertEqual(
            [clave for clave, _ in _opciones_periodos_cerrados()],
            ['2026-09', '2026-08'])

    def test_el_moderador_solo_ve_el_historico_de_sus_unidades(self):
        from informe_inteligente.motor import construir_queryset

        self.declarar(hoy=date(2026, 8, 22), unidad=self.unidad)
        self.declarar(hoy=date(2026, 8, 22), unidad=self.otra_unidad)

        configuracion = {'campos': ['nombre_completo'], 'filtros': []}
        kwargs = dict(periodo='2026-08')
        propio = construir_queryset('CAlta', configuracion, self.moderador, **kwargs)
        ajeno = construir_queryset('CAlta', configuracion, self.ajeno, **kwargs)
        todo = construir_queryset('CAlta', configuracion, self.admin, **kwargs)

        # La única fila de contrato está en `self.unidad`, la del moderador.
        self.assertEqual(propio.count(), 1)
        self.assertEqual(ajeno.count(), 0)
        self.assertEqual(todo.count(), 1)

    def test_el_historico_conserva_las_plazas_del_mes(self):
        from informe_inteligente.motor import construir_queryset

        self.declarar(hoy=date(2026, 8, 22))
        # La plantilla cambia DESPUÉS del cierre: el informe de agosto no debe
        # moverse.
        self.cargo.cant_aprobada = 99
        self.cargo.save()

        filas = construir_queryset(
            'CargoPlantilla', {'campos': ['cargo', 'cant_aprobada'], 'filtros': []},
            self.admin, periodo='2026-08')
        aprobadas = {f.ncargo_descripcion: f.cant_aprobada for f in filas}

        self.assertEqual(aprobadas['Especialista B'], 10)

    def test_el_periodo_acota_al_mes_pedido(self):
        from informe_inteligente.motor import construir_queryset

        self.declarar(hoy=date(2026, 8, 22))
        self.declarar(hoy=date(2026, 9, 22))

        configuracion = {'campos': ['nombre_completo'], 'filtros': []}
        agosto = construir_queryset('CAlta', configuracion, self.admin, periodo='2026-08')

        self.assertEqual(agosto.count(), 1)
        self.assertEqual(agosto.first().cierre.periodo_clave, '2026-08')

    def test_sin_periodo_el_informe_sigue_leyendo_los_datos_vivos(self):
        """El comportamiento por defecto no cambia: sin fecha, tiempo real."""
        from informe_inteligente.motor import construir_queryset

        self.declarar(hoy=date(2026, 8, 22))
        vivo = construir_queryset(
            'CAlta', {'campos': ['nombre_completo'], 'filtros': []}, self.admin)

        self.assertEqual(vivo.model.__name__, 'CAlta')

    def test_una_fuente_sin_fotografia_rechaza_el_periodo(self):
        """Bajas, Aspirantes y Movimientos no se congelan: pedirles un mes
        pasado tiene que fallar con un mensaje claro, no devolver algo falso."""
        from informe_inteligente.motor import construir_queryset
        from informe_inteligente.motor import ConfiguracionInformeInvalida

        self.declarar(hoy=date(2026, 8, 22))

        for fuente in ('CBaja', 'Aspirante', 'TMovimiento'):
            with self.subTest(fuente=fuente):
                with self.assertRaises(ConfiguracionInformeInvalida):
                    construir_queryset(
                        fuente, {'campos': [], 'filtros': []},
                        self.admin, periodo='2026-08')

    def test_la_evolucion_devuelve_los_doce_meses_del_anno(self):
        from informe_inteligente.motor import calcular_evolucion

        self.declarar(hoy=date(2026, 8, 22))
        self.declarar(hoy=date(2026, 9, 22))

        puntos, etiqueta, _ = calcular_evolucion(
            'CAlta', {'campos': ['nombre_completo'], 'filtros': []},
            self.admin, '_total', 2026)

        self.assertEqual(len(puntos), 12)
        self.assertEqual(puntos[0]['etiqueta'], 'Enero')
        self.assertEqual(puntos[-1]['etiqueta'], 'Diciembre')
        self.assertEqual(etiqueta, 'Total de trabajadores')

    def test_los_meses_sin_cierre_van_vacios_y_no_en_cero(self):
        """Un cero diría que ese mes no había nadie. Lo cierto es que nadie lo
        declaró, y son cosas distintas: el gráfico tiene que dejar el hueco."""
        from informe_inteligente.motor import calcular_evolucion

        self.declarar(hoy=date(2026, 8, 22))

        puntos, _, _ = calcular_evolucion(
            'CAlta', {'campos': ['nombre_completo'], 'filtros': []},
            self.admin, '_total', 2026)
        por_mes = {p['etiqueta']: p['valor'] for p in puntos}

        self.assertEqual(por_mes['Agosto'], 1)
        self.assertIsNone(por_mes['Enero'])
        self.assertIsNone(por_mes['Diciembre'])

    def test_la_evolucion_respeta_los_filtros_del_informe(self):
        """Si el usuario está mirando solo una categoría, la línea es la de esa
        categoría, no la de toda la plantilla."""
        from informe_inteligente.motor import calcular_evolucion

        self.declarar(hoy=date(2026, 8, 22))

        configuracion = {
            'campos': ['nombre_completo'],
            'filtros': [{'campo': 'categoria_ocupacional',
                         'operador': 'igual', 'valor': 'Obrero'}],
        }
        puntos, _, _ = calcular_evolucion(
            'CAlta', configuracion, self.admin, '_total', 2026)
        por_mes = {p['etiqueta']: p['valor'] for p in puntos}

        # El único contrato es de categoría Técnico: filtrando por Obrero, el
        # mes SÍ declarado queda en cero (que aquí sí es un cero de verdad).
        self.assertEqual(por_mes['Agosto'], 0)

    def test_la_evolucion_respeta_el_alcance_del_moderador(self):
        from informe_inteligente.motor import calcular_evolucion

        self.declarar(hoy=date(2026, 8, 22), unidad=self.unidad)
        self.declarar(hoy=date(2026, 8, 22), unidad=self.otra_unidad)

        configuracion = {'campos': ['nombre_completo'], 'filtros': []}
        propio, _, _ = calcular_evolucion(
            'CAlta', configuracion, self.moderador, '_total', 2026)
        ajeno, _, _ = calcular_evolucion(
            'CAlta', configuracion, self.ajeno, '_total', 2026)

        self.assertEqual({p['etiqueta']: p['valor'] for p in propio}['Agosto'], 1)
        self.assertEqual({p['etiqueta']: p['valor'] for p in ajeno}['Agosto'], 0)

    def test_los_annos_con_cierre_no_se_repiten(self):
        """`CierreUnidad` ordena por (-anno, -mes, unidad), y esas columnas se
        cuelan en el SELECT DISTINCT: sin limpiar el orden, un año con tres
        cierres salía tres veces y rompía la navegación por años."""
        from informe_inteligente.motor import annos_con_cierre

        self.declarar(hoy=date(2026, 7, 22))
        self.declarar(hoy=date(2026, 8, 22))
        self.declarar(hoy=date(2026, 9, 22))

        self.assertEqual(annos_con_cierre(), [2026])

    def test_una_fuente_sin_fotografia_no_tiene_evolucion(self):
        from informe_inteligente.motor import (
            calcular_evolucion, indicadores_graficables, ConfiguracionInformeInvalida)

        self.assertEqual(indicadores_graficables('CBaja'), [])
        with self.assertRaises(ConfiguracionInformeInvalida):
            calcular_evolucion(
                'CBaja', {'campos': [], 'filtros': []}, self.admin, '_total', 2026)

    def test_la_gemela_usa_las_mismas_claves_de_campo_que_la_fuente_viva(self):
        """Invariante del diseño: un informe favorito guardado en tiempo real
        tiene que poder ejecutarse en un mes pasado sin traducir nada. Si una
        clave dejara de coincidir, ese favorito se rompería en silencio."""
        from informe_inteligente.metadata import (
            REGISTRO_MODELOS, FUENTES_HISTORICAS, campos_sin_historico)

        for fuente in FUENTES_HISTORICAS:
            with self.subTest(fuente=fuente):
                vivos = set(REGISTRO_MODELOS[fuente]['campos'])
                historicos = set(FUENTES_HISTORICAS[fuente]['campos'])
                # Lo único que puede faltar son las familias de cargo, que la
                # fotografía guarda como lista JSON y no se pueden consultar.
                self.assertEqual(
                    vivos - historicos, campos_sin_historico(fuente))
                self.assertTrue(campos_sin_historico(fuente) <= {
                    'familia_cargo', 'tipo_familia_cargo'})


class CicloDeDeclaracion(BaseCierres):

    def test_declarar_en_ventana_queda_en_plazo(self):
        cierre = self.declarar(hoy=date(2026, 8, 22))
        self.assertEqual(cierre.periodo, AGOSTO)
        self.assertTrue(cierre.en_plazo)

    def test_antes_del_dia_20_no_deja_declarar(self):
        with self.assertRaises(servicios.ErrorDeCierre):
            self.declarar(hoy=date(2026, 8, 5))

    def test_no_se_puede_declarar_dos_veces_el_mismo_mes(self):
        self.declarar()
        with self.assertRaises(servicios.ErrorDeCierre):
            self.declarar()

    def test_del_26_a_fin_de_mes_se_declara_fuera_de_plazo(self):
        cierre = self.declarar(hoy=date(2026, 8, 28))
        self.assertEqual(cierre.periodo, AGOSTO)
        self.assertFalse(cierre.en_plazo)
        self.assertFalse(cierre.automatico)
        self.assertEqual(cierre.estado_plazo, 'Fuera de plazo')

    def test_un_mes_pasado_ya_no_se_puede_declarar(self):
        self.declarar(hoy=date(2026, 7, 22))
        with self.assertRaises(servicios.ErrorDeCierre):
            self.declarar(hoy=date(2026, 9, 10))


class EstadoDeLaUnidad(BaseCierres):

    def test_una_unidad_que_nunca_declaro_tambien_queda_desactualizada(self):
        calculo = servicios.calcular_estado(self.unidad, date(2026, 8, 26))
        self.assertEqual(calculo['estado'], EstadoUnidad.DESACTUALIZADA)
        self.assertEqual(calculo['pendientes'], [AGOSTO])

    def test_antes_del_20_esta_actualizada(self):
        calculo = servicios.calcular_estado(self.unidad, date(2026, 8, 10))
        self.assertEqual(calculo['estado'], EstadoUnidad.ACTUALIZADA)

    def test_tras_declarar_queda_actualizada(self):
        self.declarar()
        estado = servicios.refrescar_estado(self.unidad, hoy=date(2026, 8, 22))
        self.assertEqual(estado.estado, EstadoUnidad.ACTUALIZADA)
        self.assertEqual(estado.meses_pendientes, 0)

    def test_dentro_de_la_ventana_sin_declarar_es_pendiente_no_incumplimiento(self):
        self.declarar(hoy=date(2026, 7, 22))
        calculo = servicios.calcular_estado(self.unidad, date(2026, 8, 22))
        self.assertEqual(calculo['estado'], EstadoUnidad.PENDIENTE)

    def test_pasada_la_ventana_queda_desactualizada(self):
        self.declarar(hoy=date(2026, 7, 22))
        calculo = servicios.calcular_estado(self.unidad, date(2026, 8, 26))
        self.assertEqual(calculo['estado'], EstadoUnidad.DESACTUALIZADA)

    def test_una_unidad_sin_cargos_nunca_queda_desactualizada(self):
        calculo = servicios.calcular_estado(self.otra_unidad, date(2026, 8, 26))
        self.assertEqual(calculo['estado'], EstadoUnidad.ACTUALIZADA)
        self.assertEqual(calculo['pendientes'], [])


class Reapertura(BaseCierres):

    def test_reabrir_borra_la_fotografia_y_vuelve_a_pendiente(self):
        cierre = self.declarar()
        cierre_id = cierre.pk

        servicios.reabrir(self.unidad, self.admin, hoy=date(2026, 8, 24))

        self.assertFalse(CierreUnidad.objects.filter(pk=cierre_id).exists())
        self.assertEqual(CierreCargo.objects.filter(cierre_id=cierre_id).count(), 0)

    def test_tras_reabrir_se_puede_declarar_de_nuevo_el_mismo_mes(self):
        self.declarar()
        servicios.reabrir(self.unidad, self.admin, hoy=date(2026, 8, 24))

        nuevo = self.declarar(hoy=date(2026, 8, 25))
        self.assertEqual(nuevo.periodo, AGOSTO)
        self.assertTrue(nuevo.en_plazo)

    def test_la_redeclaracion_recoge_los_cambios_intermedios(self):
        """Regla 12: la fotografía válida es la de la última declaración."""
        self.declarar(hoy=date(2026, 8, 22))
        servicios.reabrir(self.unidad, self.admin, hoy=date(2026, 8, 24))
        # Mismo motivo que arriba: NCargo propio para no repetir uno ya usado en
        # este departamento dentro de la plantilla aprobada.
        tercer_ncargo = NCargo.objects.create(
            descripcion='Auxiliar', cat_ocupacional='SER',
            grupo_escala=self.grupo, salario_basico=2500)
        CargoPlantilla.objects.create(
            ncargo=tercer_ncargo, departamento=self.departamento,
            cant_aprobada=7, orden_informe=3)

        nuevo = self.declarar(hoy=date(2026, 8, 25))
        self.assertEqual(nuevo.cargos.count(), 3)
        self.assertEqual(nuevo.total_plazas_aprobadas, 21)

    def test_pasada_la_ventana_ya_no_se_reabre(self):
        self.declarar(hoy=date(2026, 8, 22))
        with self.assertRaises(servicios.ErrorDeCierre):
            servicios.reabrir(self.unidad, self.admin, hoy=date(2026, 8, 26))


class Permisos(BaseCierres):

    def test_el_moderador_declara_su_unidad(self):
        cierre = self.declarar(usuario=self.moderador)
        self.assertEqual(cierre.declarado_por, self.moderador)

    def test_el_moderador_no_declara_unidades_ajenas(self):
        with self.assertRaises(servicios.ErrorDeCierre):
            self.declarar(usuario=self.ajeno)

    def test_el_administrador_declara_cualquiera(self):
        cierre = self.declarar(usuario=self.admin, unidad=self.otra_unidad)
        self.assertEqual(cierre.unidad, self.otra_unidad)


class ConsultasParaInformes(BaseCierres):

    def test_solo_ofrece_periodos_que_existen(self):
        self.declarar(hoy=date(2026, 8, 22))
        self.assertEqual(servicios.periodos_disponibles(), [AGOSTO])

    def test_senala_las_unidades_que_faltan_por_cerrar(self):
        """Decisión de diseño: el informe excluye y avisa, nunca mezcla períodos."""
        UnidadOrganizativa.objects.update(created_at=timezone.make_aware(datetime(2026, 1, 1)))
        self.declarar(hoy=date(2026, 7, 22), unidad=self.unidad)
        self.declarar(hoy=date(2026, 7, 22), unidad=self.otra_unidad)
        self.declarar(hoy=date(2026, 8, 22), unidad=self.unidad)

        faltan = servicios.unidades_sin_cierre(AGOSTO)
        self.assertEqual(faltan, ['UEB Norte'])

    def test_no_reclama_a_quien_aun_no_habia_empezado(self):
        """Una unidad cuya primera declaración es de septiembre no se echa en falta
        en el informe de agosto (regla 4)."""
        self.declarar(hoy=date(2026, 8, 22), unidad=self.unidad)
        self.declarar(hoy=date(2026, 9, 22), unidad=self.otra_unidad)

        self.assertEqual(servicios.unidades_sin_cierre(AGOSTO), [])

    def test_tambien_falta_la_unidad_con_cargos_que_nunca_declaro(self):
        """Noviembre de 2026: el aviso decía 3 unidades y faltaban 28, porque solo
        contaba las que ya habían declarado alguna vez."""
        UnidadOrganizativa.objects.update(created_at=timezone.make_aware(datetime(2026, 1, 1)))
        self.declarar(hoy=date(2026, 8, 22), unidad=self.otra_unidad)

        self.assertEqual(servicios.unidades_sin_cierre(AGOSTO), ['UEB Central'])

    def test_no_reclama_una_unidad_creada_despues_del_mes(self):
        self.declarar(hoy=date(2026, 8, 22), unidad=self.otra_unidad)
        UnidadOrganizativa.objects.filter(pk=self.unidad.pk).update(
            created_at=timezone.make_aware(datetime(2026, 9, 15)))

        self.assertEqual(servicios.unidades_sin_cierre(AGOSTO), [])


class AccionesDeDeclaracion(BaseCierres):
    """Las acciones que invoca la toolbar del Gestor de Plantilla.

    Responden JSON `{status, message}`, el mismo contrato que ya consumía el
    gestor para eliminar. Lo que se prueba aquí es el endpoint, no el JavaScript.
    """

    def declarar_por_http(self, unidad=None, hoy=date(2026, 8, 22)):
        url = reverse('declarar_cierre', args=[(unidad or self.unidad).pk])
        with fingir_hoy(hoy):
            return self.client.post(url, HTTP_HX_REQUEST='true')

    def test_declarar_devuelve_json_y_crea_el_cierre(self):
        self.client.force_login(self.moderador)

        respuesta = self.declarar_por_http()

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['status'], 'ok')
        cierre = CierreUnidad.objects.get(unidad=self.unidad)
        self.assertEqual(cierre.periodo, AGOSTO)
        self.assertEqual(cierre.declarado_por, self.moderador)

    def test_declarar_fuera_de_plazo_responde_error_sin_crear_nada(self):
        self.client.force_login(self.admin)

        respuesta = self.declarar_por_http(hoy=date(2026, 8, 5))

        self.assertEqual(respuesta.json()['status'], 'error')
        self.assertIn('día 20', respuesta.json()['message'])
        self.assertFalse(CierreUnidad.objects.filter(unidad=self.unidad).exists())

    def test_declarar_dos_veces_el_mismo_mes_responde_error(self):
        self.client.force_login(self.admin)
        self.declarar_por_http()

        respuesta = self.declarar_por_http()

        self.assertEqual(respuesta.json()['status'], 'error')
        self.assertEqual(CierreUnidad.objects.filter(unidad=self.unidad).count(), 1)

    def test_reabrir_devuelve_json_y_borra_la_fotografia(self):
        self.declarar(hoy=date(2026, 8, 22))
        self.client.force_login(self.admin)
        url = reverse('reabrir_cierre', args=[self.unidad.pk])

        with fingir_hoy(date(2026, 8, 24)):
            respuesta = self.client.post(url, HTTP_HX_REQUEST='true')

        self.assertEqual(respuesta.json()['status'], 'ok')
        self.assertFalse(CierreUnidad.objects.filter(unidad=self.unidad).exists())

    def test_no_se_puede_declarar_por_GET(self):
        """Una acción que congela una fotografía no puede dispararse navegando."""
        self.client.force_login(self.admin)
        with fingir_hoy(date(2026, 8, 22)):
            respuesta = self.client.get(reverse('declarar_cierre', args=[self.unidad.pk]))
        self.assertEqual(respuesta.status_code, 405)


class PermisosDeDeclaracion(BaseCierres):
    """Los tres roles, contra el endpoint directamente.

    El alcance no puede depender de que el botón no se pinte: un moderador que
    copie la URL de otra unidad tiene que chocar con el servidor.
    """

    def test_el_moderador_declara_la_unidad_que_tiene_asignada(self):
        self.client.force_login(self.moderador)
        with fingir_hoy(date(2026, 8, 22)):
            respuesta = self.client.post(
                reverse('declarar_cierre', args=[self.unidad.pk]))

        self.assertEqual(respuesta.json()['status'], 'ok')

    def test_el_moderador_no_declara_una_unidad_ajena(self):
        self.client.force_login(self.moderador)
        with fingir_hoy(date(2026, 8, 22)):
            respuesta = self.client.post(
                reverse('declarar_cierre', args=[self.otra_unidad.pk]))

        self.assertEqual(respuesta.status_code, 404)
        self.assertFalse(CierreUnidad.objects.filter(unidad=self.otra_unidad).exists())

    def test_el_moderador_no_reabre_una_unidad_ajena(self):
        servicios.declarar_actualizada(self.otra_unidad, self.admin, hoy=date(2026, 8, 22))
        self.client.force_login(self.moderador)

        with fingir_hoy(date(2026, 8, 24)):
            respuesta = self.client.post(
                reverse('reabrir_cierre', args=[self.otra_unidad.pk]))

        self.assertEqual(respuesta.status_code, 404)
        self.assertTrue(CierreUnidad.objects.filter(unidad=self.otra_unidad).exists())

    def test_el_administrador_declara_cualquier_unidad(self):
        self.client.force_login(self.admin)
        with fingir_hoy(date(2026, 8, 22)):
            respuesta = self.client.post(
                reverse('declarar_cierre', args=[self.otra_unidad.pk]))

        self.assertEqual(respuesta.json()['status'], 'ok')

    def test_el_observador_no_puede_declarar(self):
        observador = CustomUser.objects.create_user(
            username='obs_declara', password='x', es_observador=True)
        self.client.force_login(observador)

        with fingir_hoy(date(2026, 8, 22)):
            respuesta = self.client.post(
                reverse('declarar_cierre', args=[self.unidad.pk]))

        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(CierreUnidad.objects.filter(unidad=self.unidad).exists())

    def test_el_observador_no_puede_reabrir(self):
        self.declarar(hoy=date(2026, 8, 22))
        observador = CustomUser.objects.create_user(
            username='obs_reabre', password='x', es_observador=True)
        self.client.force_login(observador)

        with fingir_hoy(date(2026, 8, 24)):
            respuesta = self.client.post(
                reverse('reabrir_cierre', args=[self.unidad.pk]))

        self.assertEqual(respuesta.status_code, 403)
        self.assertTrue(CierreUnidad.objects.filter(unidad=self.unidad).exists())


class HabilitacionDeclararYReabrir(BaseCierres):
    """Qué botón se ofrece cada día: declarar del 20 a fin de mes, reabrir del
    20 al 25 y actualizar el cierre automático del 1 al 3."""

    def test_actualizada_no_puede_redeclarar_sin_reabrir(self):
        self.declarar(hoy=date(2026, 8, 22))
        for dia in (23, 25, 26, 31):
            with self.subTest(dia=dia):
                self.assertIsNone(periodo_declarable(AGOSTO, date(2026, 8, dia)))

    def test_actualizada_dentro_del_plazo_si_puede_reabrir(self):
        self.declarar(hoy=date(2026, 8, 22))
        self.assertTrue(puede_reabrirse(AGOSTO, date(2026, 8, 25)))

    def test_desde_el_26_ya_no_puede_reabrir(self):
        self.declarar(hoy=date(2026, 8, 22))
        self.assertFalse(puede_reabrirse(AGOSTO, date(2026, 8, 26)))
        self.assertFalse(puede_reabrirse(AGOSTO, date(2026, 8, 31)))

    def test_antes_del_20_no_se_declara_aunque_no_haya_declarado_nunca(self):
        for dia in (1, 10, 19):
            with self.subTest(dia=dia):
                self.assertIsNone(periodo_declarable(None, date(2026, 8, dia)))

    def test_el_gestor_ofrece_declarar_del_26_a_fin_de_mes(self):
        acciones = integracion.acciones_por_unidad([self.unidad], self.admin,
                                                    hoy=date(2026, 8, 28))
        self.assertTrue(acciones[self.unidad.pk]['puede_declarar'])
        self.assertFalse(acciones[self.unidad.pk]['actualizar'])
        self.assertEqual(acciones[self.unidad.pk]['color'], COLOR_ROJO)

    def test_el_gestor_no_ofrece_un_mes_pasado(self):
        self.declarar(hoy=date(2026, 7, 22))
        acciones = integracion.acciones_por_unidad([self.unidad], self.admin,
                                                    hoy=date(2026, 9, 10))
        self.assertFalse(acciones[self.unidad.pk]['puede_declarar'])

    def test_el_gestor_no_habilita_nada_a_una_actualizada_tras_el_25(self):
        self.declarar(hoy=date(2026, 8, 22))
        acciones = integracion.acciones_por_unidad([self.unidad], self.admin,
                                                    hoy=date(2026, 8, 28))
        self.assertFalse(acciones[self.unidad.pk]['puede_declarar'])
        self.assertFalse(acciones[self.unidad.pk]['puede_reabrir'])

    def test_el_gestor_no_ofrece_declarar_una_unidad_sin_cargos(self):
        acciones = integracion.acciones_por_unidad([self.otra_unidad], self.admin,
                                                    hoy=date(2026, 8, 22))
        self.assertFalse(acciones[self.otra_unidad.pk]['puede_declarar'])
        self.assertEqual(acciones[self.otra_unidad.pk]['color'], COLOR_SIN_HIJAS)


class PadresEHijasNoSeCascadean(BaseCierres):
    """Las Direcciones Principales (padre) no tienen departamentos ni cargos
    propios — toda su plantilla vive en sus subunidades — así que no pueden
    declararse directamente, con ningún rol. Su color/estado se agrega a partir
    del de sus hijas. `cls.padre` es un tipo genuino `es_principal=True`,
    distinto de `cls.unidad` (que sigue siendo una UEB de hoja normal, para no
    tocar el resto de los tests de esta clase base).
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.tipo_padre = NTipoUnidadOrganizativa.objects.create(
            descripcion='Direccion Principal', es_principal=True)
        cls.padre = UnidadOrganizativa.objects.create(
            descripcion='Oficina Central', tipo=cls.tipo_padre, grupo_nomina=9)

        tipo_sub = NTipoUnidadOrganizativa.objects.create(
            descripcion='Subunidad', es_subunidad=True, tipo_padre=cls.tipo_padre)
        cls.hija_a = UnidadOrganizativa.objects.create(
            descripcion='Sub A', tipo=tipo_sub, padre=cls.padre, orden_informe=1)
        cls.hija_b = UnidadOrganizativa.objects.create(
            descripcion='Sub B', tipo=tipo_sub, padre=cls.padre, orden_informe=2)

        cls.dept_a = Departamento.objects.create(
            descripcion='Depto A', unidad_organizativa=cls.hija_a, orden_informe=1)
        cls.dept_b = Departamento.objects.create(
            descripcion='Depto B', unidad_organizativa=cls.hija_b, orden_informe=1)
        cls.cargo_a = CargoPlantilla.objects.create(
            ncargo=cls.ncargo, departamento=cls.dept_a, cant_aprobada=3, orden_informe=1)
        cls.cargo_b = CargoPlantilla.objects.create(
            ncargo=cls.ncargo, departamento=cls.dept_b, cant_aprobada=2, orden_informe=1)

    # --- El padre no declara, ni siquiera el Administrador ---

    def test_el_padre_no_puede_declararse_ni_el_administrador(self):
        with self.assertRaises(servicios.ErrorDeCierre):
            servicios.declarar_actualizada(self.padre, self.admin, hoy=date(2026, 8, 22))
        self.assertFalse(CierreUnidad.objects.filter(unidad=self.padre).exists())

    def test_el_mensaje_de_error_es_especifico_no_generico(self):
        """No debe decir «no tiene asignada esta unidad» — eso confundiría al
        Administrador, que sí tiene acceso a todas."""
        try:
            servicios.declarar_actualizada(self.padre, self.admin, hoy=date(2026, 8, 22))
            self.fail('debía lanzar ErrorDeCierre')
        except servicios.ErrorDeCierre as error:
            self.assertIn('principales', str(error))

    def test_el_padre_tampoco_se_reabre(self):
        with self.assertRaises(servicios.ErrorDeCierre):
            servicios.reabrir(self.padre, self.admin, hoy=date(2026, 8, 22))

    def test_el_boton_declarar_nunca_se_ofrece_para_un_padre(self):
        acciones = integracion.acciones_por_unidad(
            [self.padre], self.admin, hoy=date(2026, 8, 22))
        self.assertFalse(acciones[self.padre.pk]['puede_declarar'])
        self.assertFalse(acciones[self.padre.pk]['puede_reabrir'])
        self.assertFalse(acciones[self.padre.pk]['autorizado'])

    # --- Independencia entre hijas (y frente al padre) ---

    def test_declarar_una_hija_no_declara_a_su_hermana_ni_al_padre(self):
        servicios.declarar_actualizada(self.hija_a, self.admin, hoy=date(2026, 8, 22))

        self.assertTrue(CierreUnidad.objects.filter(unidad=self.hija_a).exists())
        self.assertFalse(CierreUnidad.objects.filter(unidad=self.hija_b).exists())
        self.assertFalse(CierreUnidad.objects.filter(unidad=self.padre).exists())

    def test_la_fotografia_de_una_hija_no_incluye_cargos_de_la_otra(self):
        """`Departamento.unidad_organizativa` apunta a una sola unidad."""
        cierre_a = servicios.declarar_actualizada(
            self.hija_a, self.admin, hoy=date(2026, 8, 22))

        ids_capturados = set(cierre_a.cargos.values_list('cargo_id_original', flat=True))
        self.assertIn(self.cargo_a.pk, ids_capturados)
        self.assertNotIn(self.cargo_b.pk, ids_capturados)

    def test_cada_hija_tiene_su_propio_estado_independiente(self):
        servicios.declarar_actualizada(self.hija_a, self.admin, hoy=date(2026, 8, 22))

        acciones = integracion.acciones_por_unidad(
            [self.hija_a, self.hija_b], self.admin, hoy=date(2026, 8, 22))

        self.assertFalse(acciones[self.hija_a.pk]['puede_declarar'])  # ya declaró
        self.assertTrue(acciones[self.hija_a.pk]['puede_reabrir'])
        self.assertTrue(acciones[self.hija_b.pk]['puede_declarar'])   # independiente
        self.assertFalse(acciones[self.hija_b.pk]['puede_reabrir'])

    def test_el_gestor_da_entradas_separadas_a_padre_e_hijas(self):
        """`anotar_acciones` (el que usa `gestor_plantilla_view`) recorre las
        hijas dentro de `direcciones_hijas` y les da SU PROPIA entrada."""
        unidades = list(UnidadOrganizativa.objects
                        .filter(pk=self.padre.pk)
                        .prefetch_related('direcciones_hijas'))
        integracion.anotar_acciones(unidades, self.admin, hoy=date(2026, 8, 22))

        padre = unidades[0]
        hijas_anotadas = {h.pk: h for h in padre.direcciones_hijas.all()}
        self.assertTrue(hasattr(padre, 'acciones_cierre'))
        self.assertIn(self.hija_a.pk, hijas_anotadas)
        self.assertTrue(hasattr(hijas_anotadas[self.hija_a.pk], 'acciones_cierre'))

    # --- Color agregado del padre: el peor color entre sus hijas ---

    def test_padre_verde_si_todas_las_hijas_declararon_el_mes_en_curso(self):
        servicios.declarar_actualizada(self.hija_a, self.admin, hoy=date(2026, 8, 22))
        servicios.declarar_actualizada(self.hija_b, self.admin, hoy=date(2026, 8, 22))

        acciones = integracion.acciones_por_unidad(
            [self.padre, self.hija_a, self.hija_b], self.admin, hoy=date(2026, 8, 24))

        self.assertEqual(acciones[self.hija_a.pk]['color'], COLOR_VERDE)
        self.assertEqual(acciones[self.hija_b.pk]['color'], COLOR_VERDE)
        self.assertEqual(acciones[self.padre.pk]['color'], COLOR_VERDE)

    def test_padre_rojo_si_una_sola_hija_esta_desactualizada(self):
        servicios.declarar_actualizada(self.hija_a, self.admin, hoy=date(2026, 7, 22))
        servicios.declarar_actualizada(self.hija_b, self.admin, hoy=date(2026, 7, 22))
        # hija_a se pone al día en agosto; hija_b deja pasar el plazo.
        servicios.declarar_actualizada(self.hija_a, self.admin, hoy=date(2026, 8, 22))

        acciones = integracion.acciones_por_unidad(
            [self.padre, self.hija_a, self.hija_b], self.admin, hoy=date(2026, 8, 27))

        self.assertEqual(acciones[self.hija_a.pk]['color'], COLOR_VERDE)
        self.assertEqual(acciones[self.hija_b.pk]['color'], COLOR_ROJO)
        self.assertEqual(acciones[self.padre.pk]['color'], COLOR_ROJO)

    def test_padre_naranja_si_ninguna_roja_pero_alguna_pendiente_en_ventana(self):
        servicios.declarar_actualizada(self.hija_a, self.admin, hoy=date(2026, 7, 22))
        servicios.declarar_actualizada(self.hija_b, self.admin, hoy=date(2026, 7, 22))
        servicios.declarar_actualizada(self.hija_a, self.admin, hoy=date(2026, 8, 22))
        # hija_b sigue sin declarar agosto; estamos dentro de la ventana.

        acciones = integracion.acciones_por_unidad(
            [self.padre, self.hija_a, self.hija_b], self.admin, hoy=date(2026, 8, 23))

        self.assertEqual(acciones[self.hija_b.pk]['color'], COLOR_NARANJA)
        self.assertEqual(acciones[self.padre.pk]['color'], COLOR_NARANJA)

    def test_padre_azul_si_todas_al_dia_pero_ninguna_declaro_este_mes(self):
        servicios.declarar_actualizada(self.hija_a, self.admin, hoy=date(2026, 7, 22))
        servicios.declarar_actualizada(self.hija_b, self.admin, hoy=date(2026, 7, 22))
        # Agosto, día 10: la ventana de agosto aún no ha abierto.

        acciones = integracion.acciones_por_unidad(
            [self.padre, self.hija_a, self.hija_b], self.admin, hoy=date(2026, 8, 10))

        self.assertEqual(acciones[self.hija_a.pk]['color'], COLOR_AZUL)
        self.assertEqual(acciones[self.hija_b.pk]['color'], COLOR_AZUL)
        self.assertEqual(acciones[self.padre.pk]['color'], COLOR_AZUL)

    def test_hijas_que_nunca_declararon_siguen_el_calendario(self):
        """Naranja en plazo y rojo desde el 26, como cualquier otra."""
        en_plazo = integracion.acciones_por_unidad(
            [self.padre, self.hija_a, self.hija_b], self.admin, hoy=date(2026, 8, 22))
        self.assertEqual(en_plazo[self.hija_a.pk]['color'], COLOR_NARANJA)
        self.assertEqual(en_plazo[self.padre.pk]['color'], COLOR_NARANJA)

        atrasadas = integracion.acciones_por_unidad(
            [self.padre, self.hija_a, self.hija_b], self.admin, hoy=date(2026, 8, 27))
        self.assertEqual(atrasadas[self.hija_a.pk]['color'], COLOR_ROJO)
        self.assertEqual(atrasadas[self.padre.pk]['color'], COLOR_ROJO)

    def test_padre_gris_sin_ninguna_hija(self):
        tipo_solo = NTipoUnidadOrganizativa.objects.create(
            descripcion='Direccion Sola', es_principal=True)
        padre_solo = UnidadOrganizativa.objects.create(
            descripcion='Sin Hijas', tipo=tipo_solo, grupo_nomina=1)

        acciones = integracion.acciones_por_unidad(
            [padre_solo], self.admin, hoy=date(2026, 8, 22))
        self.assertEqual(acciones[padre_solo.pk]['color'], COLOR_SIN_HIJAS)

    def test_el_barrido_no_avisa_ni_cierra_a_los_padres(self):
        """Un padre nunca podrá declarar, así que reclamarle un cierre sería
        ruido: el barrido diario se lo salta en los avisos y en el cierre."""
        from notificaciones.models import Notificacion
        from django.contrib.contenttypes.models import ContentType
        from strorganizativa.models import UnidadOrganizativa as UO

        servicios.barrido_diario(hoy=date(2026, 12, 31))
        servicios.barrido_diario(hoy=date(2027, 1, 1))
        self.assertFalse(CierreUnidad.objects.filter(unidad=self.padre).exists())
        self.assertTrue(CierreUnidad.objects.filter(unidad=self.hija_a, automatico=True).exists())

        ct_unidad = ContentType.objects.get_for_model(UO)
        avisos_al_padre = Notificacion.objects.filter(
            content_type=ct_unidad, object_id=str(self.padre.pk))
        self.assertFalse(avisos_al_padre.exists())


class ToolbarDelGestor(BaseCierres):
    """Lo que el Gestor de Plantilla necesita para pintar sus botones."""

    def _acciones(self, usuario, hoy):
        unidades = list(UnidadOrganizativa.objects.prefetch_related('direcciones_hijas'))
        integracion.anotar_acciones(unidades, usuario, hoy)
        return {u.pk: u.acciones_cierre for u in unidades}

    def test_dentro_de_la_ventana_se_ofrece_declarar(self):
        acciones = self._acciones(self.admin, date(2026, 8, 22))
        self.assertTrue(acciones[self.unidad.pk]['puede_declarar'])
        self.assertEqual(acciones[self.unidad.pk]['etiqueta_declarable'], 'Agosto 2026')

    def test_antes_del_dia_20_no_se_ofrece(self):
        acciones = self._acciones(self.admin, date(2026, 8, 5))
        self.assertFalse(acciones[self.unidad.pk]['puede_declarar'])

    def test_el_moderador_solo_puede_con_las_suyas(self):
        acciones = self._acciones(self.moderador, date(2026, 8, 22))
        self.assertTrue(acciones[self.unidad.pk]['puede_declarar'])
        self.assertFalse(acciones[self.otra_unidad.pk]['puede_declarar'])
        self.assertFalse(acciones[self.otra_unidad.pk]['autorizado'])

    def test_el_observador_no_puede_con_ninguna(self):
        observador = CustomUser.objects.create_user(
            username='obs_toolbar', password='x', es_observador=True)
        acciones = self._acciones(observador, date(2026, 8, 22))
        self.assertFalse(acciones[self.unidad.pk]['puede_declarar'])
        self.assertFalse(acciones[self.unidad.pk]['puede_reabrir'])

    def test_tras_declarar_se_ofrece_reabrir_y_ya_no_declarar(self):
        self.declarar(hoy=date(2026, 8, 22))
        acciones = self._acciones(self.admin, date(2026, 8, 24))

        self.assertFalse(acciones[self.unidad.pk]['puede_declarar'])
        self.assertTrue(acciones[self.unidad.pk]['puede_reabrir'])

    def test_pasada_la_ventana_ya_no_se_ofrece_reabrir(self):
        self.declarar(hoy=date(2026, 8, 22))
        acciones = self._acciones(self.admin, date(2026, 8, 26))
        self.assertFalse(acciones[self.unidad.pk]['puede_reabrir'])

    def test_un_mes_atrasado_ya_no_se_ofrece(self):
        self.declarar(hoy=date(2026, 7, 22))
        acciones = self._acciones(self.admin, date(2026, 9, 10))
        self.assertFalse(acciones[self.unidad.pk]['puede_declarar'])

    def test_las_subunidades_tambien_reciben_sus_acciones(self):
        # Una subunidad solo puede colgar de una Dirección Principal
        # (`UnidadOrganizativa.clean()` lo exige) — `self.unidad` es una UEB de
        # hoja, así que hace falta un padre genuino para esta prueba.
        tipo_padre = NTipoUnidadOrganizativa.objects.create(
            descripcion='Direccion Principal', es_principal=True)
        padre = UnidadOrganizativa.objects.create(
            descripcion='Central Norte', tipo=tipo_padre, grupo_nomina=5)
        tipo_sub = NTipoUnidadOrganizativa.objects.create(
            descripcion='Subunidad', es_subunidad=True, tipo_padre=tipo_padre)
        hija = UnidadOrganizativa.objects.create(
            descripcion='Sub Norte', tipo=tipo_sub, padre=padre, orden_informe=9)
        departamento = Departamento.objects.create(
            descripcion='Depto Norte', unidad_organizativa=hija, orden_informe=1)
        CargoPlantilla.objects.create(
            ncargo=self.ncargo, departamento=departamento, cant_aprobada=1, orden_informe=1)

        acciones = self._acciones(self.admin, date(2026, 8, 22))
        self.assertIn(hija.pk, acciones)
        self.assertTrue(acciones[hija.pk]['puede_declarar'])

    def test_el_gestor_expone_los_datos_en_la_fila(self):
        """La plantilla lee estos `data-*`; si cambian de nombre, el botón muere."""
        self.client.force_login(self.admin)
        with fingir_hoy(date(2026, 8, 22)):
            respuesta = self.client.get(reverse('gestor_plantilla'))

        self.assertContains(respuesta, 'data-url-declarar')
        self.assertContains(respuesta, 'data-puede-declarar="true"')
        self.assertContains(respuesta, 'data-periodo-declarable="Agosto 2026"')
        self.assertContains(respuesta, 'data-actualizar-cierre="false"')


class BarridoDiario(BaseCierres):
    """Estados y avisos se calculan solos cada día; ya no hay botón (08-12-2026)."""

    def _codigos(self):
        from notificaciones.models import Notificacion
        return set(Notificacion.objects.filter(object_id=str(self.unidad.pk))
                   .values_list('codigo_regla', flat=True))

    def test_ya_no_existe_el_boton_de_procesar(self):
        with self.assertRaises(NoReverseMatch):
            reverse('procesar_cierres')

    def test_no_existe_ningun_comando_de_gestion(self):
        from django.core.management import get_commands
        self.assertNotIn('procesar_cierres', get_commands())

    def test_marca_desactualizada_a_quien_paso_el_25_aunque_nunca_declarase(self):
        servicios.barrido_diario(hoy=date(2026, 8, 26))
        estado = EstadoCierreUnidad.objects.get(unidad=self.unidad)
        self.assertEqual(estado.estado, EstadoUnidad.DESACTUALIZADA)

    def test_una_unidad_sin_cargos_no_se_reclama(self):
        servicios.barrido_diario(hoy=date(2026, 8, 26))
        estado = EstadoCierreUnidad.objects.get(unidad=self.otra_unidad)
        self.assertEqual(estado.estado, EstadoUnidad.ACTUALIZADA)

    def test_los_avisos_de_cada_dia(self):
        casos = (
            (date(2026, 8, 20), 'CIE-VENTANA'),
            (date(2026, 8, 24), 'CIE-ULTIMO-DIA'),
            (date(2026, 8, 25), 'CIE-HOY-PLAZO'),
            (date(2026, 8, 31), 'CIE-ESTA-NOCHE'),
        )
        for dia, codigo in casos:
            with self.subTest(dia=dia):
                servicios.barrido_diario(hoy=dia)
                self.assertIn(codigo, self._codigos())

    def test_el_26_y_antes_del_20_no_hay_aviso(self):
        servicios.barrido_diario(hoy=date(2026, 8, 10))
        servicios.barrido_diario(hoy=date(2026, 8, 26))
        self.assertEqual(self._codigos(), set())

    def test_quien_ya_declaro_no_recibe_avisos(self):
        self.declarar(hoy=date(2026, 8, 22))
        servicios.barrido_diario(hoy=date(2026, 8, 25))
        self.assertNotIn('CIE-HOY-PLAZO', self._codigos())

    def test_repetirlo_no_duplica_avisos(self):
        from notificaciones.models import Notificacion
        servicios.barrido_diario(hoy=date(2026, 8, 20))
        tras_una = Notificacion.objects.count()
        servicios.barrido_diario(hoy=date(2026, 8, 20))
        self.assertEqual(Notificacion.objects.count(), tras_una)

    def test_corre_una_sola_vez_al_dia(self):
        cache.clear()
        with mock.patch('cierres.servicios.barrido_diario') as barrido:
            servicios.barrido_si_toca()
            servicios.barrido_si_toca()
        self.assertEqual(barrido.call_count, 1)

    def test_un_fallo_no_rompe_la_peticion(self):
        cache.clear()
        with mock.patch('cierres.servicios.barrido_diario', side_effect=RuntimeError):
            self.assertIsNone(servicios.barrido_si_toca())

    def test_lo_lanza_la_campana(self):
        cache.clear()
        self.client.force_login(self.admin)
        with mock.patch('cierres.servicios.barrido_diario') as barrido:
            self.client.get(reverse('notificaciones_json'))
        self.assertEqual(barrido.call_count, 1)


class CierreAutomatico(BaseCierres):
    """Fin de mes: Orbith cierra a quien no declaró; del 1 al 3 se actualiza."""

    PRIMERO_DE_ENERO = date(2027, 1, 1)

    def test_cierra_el_mes_anterior_de_quien_no_declaro(self):
        self.assertEqual(servicios.cerrar_automaticamente(self.PRIMERO_DE_ENERO), 1)

        cierre = CierreUnidad.objects.get(unidad=self.unidad, anno=2026, mes=12)
        self.assertTrue(cierre.automatico)
        self.assertFalse(cierre.en_plazo)
        self.assertEqual(cierre.estado_plazo, 'Automático')
        self.assertEqual(cierre.declarado_por_nombre, 'Orbith (cierre automático)')
        hora = timezone.localtime(cierre.fecha_declaracion)
        self.assertEqual((hora.date(), hora.hour, hora.minute), (date(2026, 12, 31), 23, 59))
        self.assertEqual(cierre.cargos.count(), 2)
        self.assertEqual(cierre.contratos.count(), 1)

    def test_no_cierra_unidades_sin_cargos(self):
        servicios.cerrar_automaticamente(self.PRIMERO_DE_ENERO)
        self.assertFalse(CierreUnidad.objects.filter(unidad=self.otra_unidad).exists())

    def test_no_toca_a_quien_declaro(self):
        self.declarar(hoy=date(2026, 12, 22))
        self.assertEqual(servicios.cerrar_automaticamente(self.PRIMERO_DE_ENERO), 0)
        self.assertFalse(CierreUnidad.objects.get(unidad=self.unidad).automatico)

    def test_noviembre_de_2026_no_se_cierra_solo(self):
        self.assertEqual(servicios.cerrar_automaticamente(date(2026, 12, 1)), 0)

    def test_es_idempotente(self):
        servicios.cerrar_automaticamente(self.PRIMERO_DE_ENERO)
        self.assertEqual(servicios.cerrar_automaticamente(self.PRIMERO_DE_ENERO), 0)
        self.assertEqual(CierreUnidad.objects.filter(unidad=self.unidad).count(), 1)

    def test_si_nadie_entra_el_dia_1_lo_hace_el_siguiente(self):
        self.assertEqual(servicios.cerrar_automaticamente(date(2027, 1, 2)), 1)

    def test_avisa_a_la_unidad(self):
        from notificaciones.models import Notificacion
        servicios.cerrar_automaticamente(self.PRIMERO_DE_ENERO)
        self.assertTrue(Notificacion.objects.filter(
            destinatario=self.moderador, codigo_regla='CIE-AUTOMATICO',
            clave_extra='2026-12').exists())

    def test_queda_en_auditoria(self):
        from auditoria.models import EventoAuditoria
        servicios.cerrar_automaticamente(self.PRIMERO_DE_ENERO)
        evento = EventoAuditoria.objects.filter(modulo='cierres').latest('fecha')
        self.assertIn('Cierre automático de Diciembre 2026', evento.descriptor)
        self.assertIsNone(evento.usuario)

    # --- Actualizar del 1 al 3 ---

    def _cargo_nuevo(self):
        ncargo = NCargo.objects.create(
            descripcion='Auxiliar', cat_ocupacional='SER',
            grupo_escala=self.grupo, salario_basico=2500)
        CargoPlantilla.objects.create(
            ncargo=ncargo, departamento=self.departamento, cant_aprobada=1, orden_informe=3)

    def test_del_1_al_3_se_actualiza_con_los_datos_de_ese_momento(self):
        servicios.cerrar_automaticamente(self.PRIMERO_DE_ENERO)
        original = CierreUnidad.objects.get(unidad=self.unidad)
        self._cargo_nuevo()

        cierre = self.declarar(hoy=date(2027, 1, 3), usuario=self.moderador)

        self.assertEqual(cierre.pk, original.pk)
        self.assertEqual(cierre.periodo, DICIEMBRE)
        self.assertTrue(cierre.automatico)
        self.assertIsNotNone(cierre.fecha_actualizacion)
        self.assertEqual(cierre.cargos.count(), 3)
        self.assertEqual(cierre.declarado_por, self.moderador)
        self.assertTrue(cierre.estado_plazo.startswith('Automático · actualizado el'))

    def test_el_dia_4_ya_no_se_actualiza(self):
        servicios.cerrar_automaticamente(self.PRIMERO_DE_ENERO)
        with self.assertRaises(servicios.ErrorDeCierre):
            self.declarar(hoy=date(2027, 1, 4))

    def test_un_cierre_declarado_no_se_actualiza(self):
        self.declarar(hoy=date(2026, 12, 22))
        with self.assertRaises(servicios.ErrorDeCierre):
            self.declarar(hoy=date(2027, 1, 2))

    def test_el_gestor_ofrece_actualizar_solo_del_1_al_3(self):
        servicios.cerrar_automaticamente(self.PRIMERO_DE_ENERO)

        dia_2 = integracion.acciones_por_unidad([self.unidad], self.admin, hoy=date(2027, 1, 2))
        self.assertTrue(dia_2[self.unidad.pk]['puede_declarar'])
        self.assertTrue(dia_2[self.unidad.pk]['actualizar'])
        self.assertEqual(dia_2[self.unidad.pk]['etiqueta_declarable'], 'Diciembre 2026')

        dia_4 = integracion.acciones_por_unidad([self.unidad], self.admin, hoy=date(2027, 1, 4))
        self.assertFalse(dia_4[self.unidad.pk]['puede_declarar'])
        self.assertFalse(dia_4[self.unidad.pk]['actualizar'])

    def test_actualizar_por_http_no_suma_xp_de_cierre_en_plazo(self):
        from ranking.models import Actividad, ActividadXP
        servicios.cerrar_automaticamente(self.PRIMERO_DE_ENERO)
        self.client.force_login(self.moderador)
        with fingir_hoy(date(2027, 1, 2)):
            respuesta = self.client.post(reverse('declarar_cierre', args=[self.unidad.pk]))

        self.assertEqual(respuesta.json()['status'], 'ok')
        self.assertIn('actualizado', respuesta.json()['message'])
        self.assertFalse(ActividadXP.objects.filter(
            usuario=self.moderador, actividad=Actividad.CIERRE_EN_PLAZO).exists())


class PantallaDeConsulta(BaseCierres):
    """La app de Cierres se mantiene, pero ya no declara: solo consulta."""

    def test_el_observador_no_entra_al_modulo(self):
        observador = CustomUser.objects.create_user(
            username='obs_cierres', password='x', es_observador=True)
        self.client.force_login(observador)

        with fingir_hoy(date(2026, 8, 22)):
            respuesta = self.client.get(reverse('list_cierres'))
        self.assertEqual(respuesta.status_code, 403)

    def test_el_moderador_solo_ve_sus_unidades(self):
        self.client.force_login(self.moderador)
        with fingir_hoy(date(2026, 8, 22)):
            respuesta = self.client.get(reverse('list_cierres'))

        self.assertContains(respuesta, 'UEB Central')
        self.assertNotContains(respuesta, 'UEB Norte')

    def test_ya_no_ofrece_declarar_y_remite_al_gestor(self):
        self.client.force_login(self.admin)
        with fingir_hoy(date(2026, 8, 22)):
            respuesta = self.client.get(reverse('list_cierres'))

        self.assertNotContains(respuesta, 'Declarar Agosto 2026')
        self.assertContains(respuesta, 'Gestor de Plantilla')

    def test_ya_no_hay_boton_de_procesar(self):
        with fingir_hoy(date(2026, 8, 22)):
            self.client.force_login(self.admin)
            self.assertNotContains(self.client.get(reverse('list_cierres')), 'btn-procesar')

    def test_el_historial_marca_los_cierres_automaticos(self):
        servicios.cerrar_automaticamente(date(2027, 1, 1))
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('historial_cierres', args=[self.unidad.pk]))
        self.assertContains(respuesta, 'Automático')

    def test_el_historial_muestra_los_cierres(self):
        self.declarar(hoy=date(2026, 8, 22))
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('historial_cierres', args=[self.unidad.pk]))

        self.assertContains(respuesta, 'Agosto 2026')
        self.assertContains(respuesta, 'En plazo')

    def test_el_detalle_muestra_la_fotografia_congelada(self):
        cierre = self.declarar(hoy=date(2026, 8, 22))
        NCargo.objects.filter(pk=self.ncargo.pk).update(descripcion='Renombrado')
        self.client.force_login(self.admin)

        respuesta = self.client.get(reverse('detalle_cierre', args=[cierre.pk]))

        self.assertContains(respuesta, 'Especialista B')
        self.assertNotContains(respuesta, 'Renombrado')
