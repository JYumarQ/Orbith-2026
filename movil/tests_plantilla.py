"""Plantilla, Resumen, Anexos y Cierres en el teléfono: las mismas cifras que en el PC."""

import re
from datetime import date, datetime, timezone

from django.test import RequestFactory
from django.urls import reverse

from cierres import cifras as cifras_de_cierre
from cierres import filtros as filtros_de_cierre
from cierres import servicios
from cierres.models import CierreUnidad
from contratos.models import CAlta
from informes_anexo import anexo17_1, anexo17_2
from informes_anexo.views import _datos_del_resumen, _raices_del_alcance, _unidades_del_alcance
from movil.sesion import CLAVE_MES
from movil.tests import ConPlantillaTest
from nomencladores.models import NCargo, NTipoContrato
from strorganizativa.models import CargoPlantilla, UnidadOrganizativa
from usuarios.models import CustomUser


class BaseFase2(ConPlantillaTest):
    """Además: en A, un obrero sin ocupar (3 plazas), un Determinado y un cargo fuera de
    la plantilla aprobada (2 plazas) con una persona."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.determinado = NTipoContrato.objects.create(descripcion='Determinado', ocupa_plaza=False)
        obrero = NCargo.objects.create(descripcion='Operario Prueba', cat_ocupacional='OPE',
                                       grupo_escala=cls.grupo, salario_basico=2500)
        dpto = cls.cargo_a.departamento
        cls.vacio = CargoPlantilla.objects.create(
            ncargo=obrero, departamento=dpto, cant_aprobada=3, orden_informe=2)
        cls.fuera = CargoPlantilla.objects.create(
            ncargo=obrero, departamento=dpto, cant_aprobada=2, orden_informe=3, en_plantilla=False)
        # Como hace el formulario de Usuarios: con la principal van sus subunidades.
        cls.moderador.unidades.add(cls.unidad_p1)
        cls.eventual = cls.nueva_persona(40, 'Elena')
        CAlta.objects.filter(pk=cls.contratar(cls.eventual, cls.cargo_a).pk).update(tipo=cls.determinado)
        cls.de_fuera = cls.nueva_persona(41, 'Fausto')
        CAlta.objects.filter(pk=cls.contratar(cls.de_fuera, cls.fuera).pk).update(tipo=cls.determinado)
        for cargo in CargoPlantilla.objects.all():
            cargo.refrescar_conteo_plazas()

    def ver(self, nombre, *args, estado=200, **datos):
        r = self.client.get(reverse('movil:' + nombre, args=args), datos)
        self.assertEqual(r.status_code, estado, nombre)
        return r

    def elegir(self, *unidades):
        self.client.post(reverse('movil:unidades'), {'uo': [u.pk for u in unidades]})


class PlantillaTest(BaseFase2):

    def test_las_sumas_coinciden_de_la_unidad_al_cargo(self):
        self.entrar(self.admin)
        tarjetas = {u['pk']: u for u in self.ver('plantilla').context['unidades']}
        for pk in (self.unidad_a.pk, self.principal.pk):
            r = self.ver('unidad', pk)
            for campo in ('aprobadas', 'cubiertas', 'vacantes'):
                self.assertEqual(r.context['total'][campo], tarjetas[pk][campo])
                self.assertEqual(sum(f[campo] for f in r.context['filas']), tarjetas[pk][campo])
        dpto = self.cargo_a.departamento
        cargos = self.ver('departamento', dpto.pk).context
        fila = next(f for f in self.ver('unidad', self.unidad_a.pk).context['filas'] if f['pk'] == dpto.pk)
        self.assertEqual(sum(c.cant_aprobada for c in cargos['cargos']), fila['aprobadas'])
        self.assertEqual(sum(c.cant_cubierta for c in cargos['cargos']), fila['cubiertas'])

    def test_se_llega_hasta_la_persona(self):
        self.entrar(self.moderador)
        self.assertContains(self.ver('plantilla'), reverse('movil:unidad', args=[self.principal.pk]))
        self.assertContains(self.ver('unidad', self.principal.pk),
                            reverse('movil:unidad', args=[self.unidad_p1.pk]))
        self.assertContains(self.ver('unidad', self.unidad_p1.pk),
                            reverse('movil:departamento', args=[self.cargo_p1.departamento_id]))
        self.assertContains(self.ver('departamento', self.cargo_p1.departamento_id),
                            reverse('movil:cargo', args=[self.cargo_p1.pk]))
        self.assertContains(self.ver('cargo', self.cargo_p1.pk),
                            reverse('movil:ficha', args=[self.de_p1.pk]))

    def test_ocupantes_los_que_ocupan_plaza_primero(self):
        self.entrar(self.admin)
        r = self.ver('cargo', self.cargo_a.pk)
        self.assertEqual([p['ocupa_plaza'] for p in r.context['pagina']],
                         sorted((p['ocupa_plaza'] for p in r.context['pagina']), reverse=True))
        self.assertContains(r, 'Elena')
        self.assertContains(r, 'No ocupa plaza')

    def test_fuera_de_plantilla_va_aparte_y_no_suma(self):
        self.entrar(self.admin)
        r = self.ver('departamento', self.fuera.departamento_id)
        self.assertEqual([c.pk for c in r.context['fuera']], [self.fuera.pk])
        self.assertNotIn(self.fuera.pk, [c.pk for c in r.context['cargos']])
        self.assertContains(r, 'Fuera de la plantilla aprobada')

    def test_cargo_inactivo_solo_si_tiene_gente(self):
        self.entrar(self.admin)
        CargoPlantilla.objects.filter(pk__in=[self.vacio.pk, self.cargo_a.pk]).update(activo=False)
        r = self.ver('departamento', self.cargo_a.departamento_id)
        self.assertEqual([c.pk for c in r.context['inactivos']], [self.cargo_a.pk])
        self.assertEqual(r.context['cargos'], [])

    def test_lo_ajeno_404_en_cada_nivel(self):
        self.entrar(self.moderador)
        self.ver('unidad', self.unidad_b.pk, estado=404)
        self.ver('departamento', self.cargo_b.departamento_id, estado=404)
        self.ver('cargo', self.cargo_b.pk, estado=404)

    def test_sobregirado_y_cargo_sin_nadie(self):
        self.entrar(self.admin)
        CargoPlantilla.objects.filter(pk=self.cargo_a.pk).update(cant_aprobada=1, cant_cubierta=3)
        self.assertContains(self.ver('departamento', self.cargo_a.departamento_id), '2 de más')
        self.assertContains(self.ver('cargo', self.vacio.pk), 'No trabaja nadie en este cargo')

    def test_desde_el_inicio_se_llega_a_la_unidad(self):
        self.entrar(self.admin)
        enlace = reverse('movil:unidad', args=[self.unidad_a.pk])
        r = self.ver('inicio')
        self.assertContains(r, 'data-enlace="%s"' % enlace)
        self.assertContains(r, 'href="%s"' % enlace)


class MesTest(BaseFase2):

    def setUp(self):
        self.cierre = servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        self.entrar(self.observador)

    def test_elegir_un_mes_cerrado(self):
        r = self.client.post(reverse('movil:mes'), {'mes': '2026-09', 'volver': reverse('movil:resumen')})
        self.assertRedirects(r, reverse('movil:resumen'))
        r = self.ver('resumen')
        self.assertTrue(r.context['es_historico'])
        self.assertContains(r, 'Septiembre 2026')

    def test_mes_que_no_existe_se_ignora(self):
        for malo in ('2020-01', 'abc', '9999-99', ''):
            self.client.post(reverse('movil:mes'), {'mes': malo})
            self.assertEqual(self.client.session.get(CLAVE_MES, ''), '')
            self.assertFalse(self.ver('resumen').context['es_historico'])

    def test_mes_que_deja_de_existir_vuelve_a_hoy(self):
        self.client.post(reverse('movil:mes'), {'mes': '2026-09'})
        CierreUnidad.objects.all().delete()
        r = self.ver('resumen')
        self.assertFalse(r.context['es_historico'])
        self.assertContains(r, 'Información actual')

    def test_escrito_en_la_direccion_no_cuenta_y_get_no_se_permite(self):
        self.assertFalse(self.ver('resumen', fuente='cierre', periodo='2026-09').context['es_historico'])
        self.ver('mes', estado=405)

    def test_solo_sale_donde_se_puede_elegir(self):
        self.assertContains(self.ver('resumen'), 'id="hoja-mes"')
        self.assertNotContains(self.ver('plantilla'), 'id="hoja-mes"')


class ResumenTest(BaseFase2):

    def del_pc(self, usuario, **datos):
        peticion = RequestFactory().get('/', datos)
        peticion.user = usuario
        return _datos_del_resumen(peticion)

    def comparar(self, movil, pc):
        def numeros(fila):
            return (fila.nombre, fila.aprobadas, fila.cubiertas, fila.vacantes, fila.personas,
                    [numeros(h) for h in fila.hijas])
        self.assertEqual(numeros(movil['total']), numeros(pc['total']))
        self.assertEqual([numeros(f) for f in movil['filas']], [numeros(f) for f in pc['filas']])
        self.assertEqual(numeros(movil['total_fuera']), numeros(pc['total_fuera']))
        self.assertEqual([(c['clave'], c['fila'].aprobadas) for c in movil['categorias']],
                         [(c['clave'], c['fila'].aprobadas) for c in pc['categorias']])
        self.assertEqual(movil['grupos'], pc['grupos'])

    def test_mismas_cifras_que_el_pc_hoy_y_con_cierre(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        UnidadOrganizativa.objects.update(created_at=datetime(2024, 1, 1, tzinfo=timezone.utc))
        CargoPlantilla.objects.filter(pk=self.vacio.pk).update(cant_aprobada=9)
        for usuario in (self.admin, self.observador):
            self.entrar(usuario)
            self.comparar(self.ver('resumen').context, self.del_pc(usuario))
            self.elegir(self.unidad_a, self.principal)
            self.comparar(self.ver('resumen').context,
                          self.del_pc(usuario, ueb=[self.unidad_a.pk, self.principal.pk]))
            self.client.post(reverse('movil:mes'), {'mes': '2026-09'})
            self.elegir()
            r = self.ver('resumen')
            self.comparar(r.context, self.del_pc(usuario, fuente='cierre', periodo='2026-09'))
            self.assertContains(r, 'sin cierre')  # las otras unidades no cerraron ese mes
            self.client.logout()

    def test_el_moderador_no_lo_ve_ni_en_el_menu(self):
        self.entrar(self.moderador)
        self.assertNotContains(self.ver('inicio'), reverse('movil:resumen'))
        self.assertContains(self.ver('resumen', estado=403), 'solo para el Administrador y el Observador',
                            status_code=403)
        self.ver('resumen_cifra', estado=403)

    def test_cada_cifra_abre_su_lista_y_suma_lo_mismo(self):
        self.entrar(self.admin)
        r = self.ver('resumen')
        enlaces = set(re.findall(r'href="(%s[^"]*)"' % re.escape(reverse('movil:resumen_cifra')),
                                 r.content.decode()))
        self.assertGreater(len(enlaces), 8)
        for enlace in enlaces:
            self.assertEqual(self.client.get(enlace.replace('&amp;', '&')).status_code, 200, enlace)
        total = r.context['total']
        lista = self.ver('resumen_cifra', columna='vacantes').context
        self.assertEqual(sum(f['vacantes'] for f in lista['filas']), total.vacantes)
        lista = self.ver('resumen_cifra', columna='cubiertas').context
        self.assertEqual(len(lista['filas']), total.cubiertas)
        self.assertContains(self.ver('resumen_cifra', cargo=self.cargo_a.pk),
                            reverse('movil:ficha', args=[self.de_a.pk]))

    def test_cifra_rara_404(self):
        self.entrar(self.admin)
        for datos in ({'columna': 'x'}, {'cat': 'x'}, {'cargo': '999999'}, {'cargo': 'x'}):
            self.ver('resumen_cifra', estado=404, **datos)


class AnexosTest(BaseFase2):

    def test_mismas_cifras_que_el_pc_para_cada_rol(self):
        for usuario in (self.admin, self.observador, self.moderador):
            permitidas, raices = _unidades_del_alcance(usuario), _raices_del_alcance(usuario)
            aprobada = anexo17_1.filas_de_empresa(raices, permitidas)
            self.entrar(usuario)
            for anexo in ('17', '17.1', '17.2'):
                with self.subTest(usuario=usuario.username, anexo=anexo):
                    r = self.ver('anexo' + anexo.replace('.', '_'))
                    self.assertEqual(r.context['total'], aprobada['total'])
                    self.assertEqual([(f['pk'], f['total']) for f in r.context['filas']],
                                     [(f['pk'], f['total']) for f in aprobada['filas']])
            for raiz in raices:
                pc = anexo17_1.filas_de_unidad(raiz, permitidas)
                self.assertEqual(self.ver('anexo17_1_unidad', raiz.pk).context['total'], pc['total'])
                r = self.ver('anexo17_unidad', raiz.pk)
                self.assertEqual(sum(s['total'] for s in r.context['secciones']), pc['total']['total'])
                hojas = anexo17_2.hojas_de_unidad(raiz, permitidas)
                self.assertEqual([(h['nombre'], len(h['filas'])) for h in
                                  self.ver('anexo17_2_unidad', raiz.pk).context['hojas']],
                                 [(h['nombre'], len(h['filas'])) for h in hojas])
            self.client.logout()

    def test_elegir_solo_una_subunidad_no_ensena_mas(self):
        self.entrar(self.admin)
        self.elegir(self.unidad_p1)
        r = self.ver('anexo17_1')
        self.assertEqual([f['pk'] for f in r.context['filas']], [self.principal.pk])
        self.assertEqual(r.context['total']['total'], 5)
        self.assertContains(r, 'Solo Brigada P1')
        lista = self.ver('anexo_cifra').context
        self.assertEqual({f['unidad'] for f in lista['filas']}, {'Brigada P1'})
        self.ver('anexo17_unidad', self.unidad_a.pk, estado=404)

    def test_lo_ajeno_404(self):
        self.entrar(self.moderador)
        for nombre in ('anexo17_unidad', 'anexo17_1_unidad', 'anexo17_2_unidad'):
            self.ver(nombre, self.unidad_b.pk, estado=404)
        self.ver('anexo17_2_hoja', self.unidad_b.pk, str(self.cargo_b.departamento_id), estado=404)
        self.ver('anexo_cifra', cargo=self.cargo_b.pk, estado=404)
        self.assertEqual(self.ver('anexo_cifra', raiz=self.unidad_b.pk).context['filas'], [])

    def test_cada_cifra_abre_su_lista(self):
        self.entrar(self.observador)
        paginas = [self.ver('anexo17_1'), self.ver('anexo17_unidad', self.unidad_a.pk),
                   self.ver('anexo17_1_unidad', self.unidad_a.pk),
                   self.ver('anexo17_1_unidad', self.principal.pk)]
        enlaces = set()
        for r in paginas:
            enlaces |= set(re.findall(r'href="(%s[^"]*)"' % re.escape(reverse('movil:anexo_cifra')),
                                      r.content.decode()))
        self.assertGreater(len(enlaces), 5)
        for enlace in enlaces:
            self.assertEqual(self.client.get(enlace.replace('&amp;', '&')).status_code, 200, enlace)
        lista = self.ver('anexo_cifra', raiz=self.unidad_a.pk, cat='obreros').context
        self.assertEqual(sum(f['aprobadas'] for f in lista['filas']), 3)
        self.assertContains(self.ver('anexo_cifra', cargo=self.cargo_a.pk), 'Ana')
        self.ver('anexo_cifra', cat='x', estado=404)

    def test_registro_con_vacantes_y_apartados_sin_plaza(self):
        self.entrar(self.admin)
        r = self.ver('anexo17_2_hoja', self.unidad_a.pk, str(self.cargo_a.departamento_id))
        self.assertContains(r, 'Vacante')
        self.assertContains(r, reverse('movil:ficha', args=[self.de_a.pk]))
        r = self.ver('anexo17_2_hoja', self.unidad_a.pk, 'contratados')
        self.assertContains(r, 'Elena')
        self.ver('anexo17_2_hoja', self.unidad_a.pk, 'inventada', estado=404)


class CierresTest(BaseFase2):

    def setUp(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 8, 22))
        self.de_a_cierre = servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        self.de_b_cierre = servicios.declarar_actualizada(self.unidad_b, self.admin, hoy=date(2026, 9, 22))

    def test_meses_con_las_sumas_de_lo_que_ve_cada_cual(self):
        for usuario in (self.admin, self.moderador):
            self.entrar(usuario)
            meses = self.ver('cierres').context['meses']
            self.assertEqual([m['periodo'].clave for m in meses], ['2026-09', '2026-08'])
            for mes in meses:
                visibles = [c for c in filtros_de_cierre.historial_visible(usuario)
                            if c.periodo.clave == mes['periodo'].clave]
                self.assertEqual(mes['cubiertas'], sum(c.total_plazas_cubiertas for c in visibles))
                self.assertEqual(mes['aprobadas'], sum(c.total_plazas_aprobadas for c in visibles))
                self.assertEqual(mes['unidades'], len(visibles))
                r = self.ver('cierre_mes', mes['periodo'].clave)
                self.assertEqual([c.pk for c in r.context['cierres']], [c.pk for c in sorted(
                    visibles, key=lambda c: (c.unidad_orden_informe, c.unidad_descripcion))])
            self.client.logout()

    def test_el_mes_nombra_las_unidades_que_faltan(self):
        UnidadOrganizativa.objects.update(created_at=datetime(2024, 1, 1, tzinfo=timezone.utc))
        self.entrar(self.admin)
        self.assertEqual(self.ver('cierre_mes', '2026-09').context['faltan'], ['Brigada P1'])
        self.assertContains(self.ver('cierre_mes', '2026-09'), '1 unidad sin cierre')
        self.client.logout()
        self.moderador.unidades.set([self.unidad_a])
        self.entrar(self.moderador)
        self.assertEqual(self.ver('cierre_mes', '2026-09').context['faltan'], [])

    def test_respeta_las_unidades_elegidas(self):
        self.entrar(self.admin)
        self.elegir(self.unidad_b)
        self.assertEqual([m['unidades'] for m in self.ver('cierres').context['meses']], [1])

    def test_fotografia_y_sus_listas(self):
        self.entrar(self.moderador)
        r = self.ver('cierre', self.de_a_cierre.pk)
        enlaces = set(re.findall(r'href="(%s[^"]*)"' % re.escape(
            reverse('movil:cierre_cifra', args=[self.de_a_cierre.pk])), r.content.decode()))
        self.assertGreater(len(enlaces), 4)
        for enlace in enlaces:
            datos = dict(p.split('=') for p in enlace.replace('&amp;', '&').split('?')[1].split('&'))
            pagina = self.client.get(enlace.replace('&amp;', '&'))
            self.assertEqual(pagina.status_code, 200, enlace)
            pc = cifras_de_cierre.obtener(self.de_a_cierre, datos['cifra'], datos.get('cargo'))
            self.assertEqual(len(pagina.context['filas']), len(pc.filas), enlace)
        self.assertContains(self.ver('cierre_cifra', self.de_a_cierre.pk, cifra='trabajadores'), 'Ana')

    def test_persona_que_ya_no_existe_sale_sin_enlace(self):
        CAlta.objects.filter(aspirante=self.eventual).delete()
        self.eventual.delete()
        self.entrar(self.admin)
        r = self.ver('cierre_cifra', self.de_a_cierre.pk, cifra='trabajadores')
        self.assertContains(r, 'Elena')

    def test_ajeno_404_y_direcciones_raras(self):
        self.entrar(self.moderador)
        self.ver('cierre', self.de_b_cierre.pk, estado=404)
        self.ver('cierre_cifra', self.de_b_cierre.pk, cifra='trabajadores', estado=404)
        self.ver('cierre_cifra', self.de_a_cierre.pk, cifra='x', estado=404)
        for clave in ('2020-01', '9999-99', 'abc'):
            self.ver('cierre_mes', clave, estado=404)

    def test_el_observador_no_entra(self):
        self.entrar(self.observador)
        self.assertNotContains(self.ver('inicio'), reverse('movil:cierres'))
        self.ver('cierres', estado=403)
        self.ver('cierre_mes', '2026-09', estado=403)
        self.ver('cierre', self.de_a_cierre.pk, estado=403)
        self.ver('cierre_cifra', self.de_a_cierre.pk, estado=403)

    def test_sin_cierres_lo_dice(self):
        CierreUnidad.objects.all().delete()
        self.entrar(self.admin)
        self.assertContains(self.ver('cierres'), 'Todavía no hay meses cerrados')


class SinUnidadesYSoloConsultaTest(BaseFase2):

    def test_cuenta_sin_unidades(self):
        sin_nada = CustomUser.objects.create_user(username='sin_f2', password='x', es_moderador=True)
        self.entrar(sin_nada)
        for nombre in ('plantilla', 'anexo17', 'anexo17_1', 'anexo17_2', 'cierres'):
            r = self.ver(nombre)
            self.assertContains(r, 'Tu cuenta no tiene unidades asignadas')
        self.assertNotContains(self.ver('unidad', self.unidad_a.pk), 'Unidad A')

    def test_ver_no_cambia_nada(self):
        cierre = servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        self.entrar(self.admin)
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as consultas:
            for nombre, args in (('plantilla', ()), ('unidad', (self.unidad_a.pk,)), ('cargo', (self.cargo_a.pk,)),
                                 ('resumen', ()), ('anexo17', ()), ('anexo17_1_unidad', (self.principal.pk,)),
                                 ('anexo17_2_hoja', (self.unidad_a.pk, 'contratados')), ('cierres', ()),
                                 ('cierre', (cierre.pk,))):
                self.ver(nombre, *args)
        escrituras = [q['sql'] for q in consultas if re.match(r'(INSERT|UPDATE|DELETE)', q['sql'])
                      # Lo que guarda Orbith de cualquier visita: la sesión y «Última actividad».
                      and not re.search('django_session|ultima_actividad', q['sql'])]
        self.assertEqual(escrituras, [])
