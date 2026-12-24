"""Orbith en el teléfono (`/movil/`): solo consulta y con una sesión que no sale de ahí."""

import re
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import PropertyMock, patch

from django.contrib.auth import SESSION_KEY
from django.test import Client
from django.urls import URLResolver, get_resolver, reverse
from django.utils import timezone

from contratos.models import CAlta
from contratos.tests_ver_persona import BaseDePersonas
from movil import dibujo
from movil.inicio import porciento
from movil.sesion import CLAVE_TELEFONO, CLAVE_UNIDADES
from usuarios.middleware import CLAVE_ACTIVIDAD, MENSAJE_EXPULSION, MENSAJE_INACTIVIDAD
from strorganizativa.models import CargoPlantilla, UnidadOrganizativa
from usuarios.models import CustomUser, IntentoAcceso


def rutas_sin_argumentos(patrones=None, prefijo='/'):
    """Todas las direcciones de Orbith que se pueden abrir sin ningún número."""
    rutas = []
    for patron in get_resolver().url_patterns if patrones is None else patrones:
        trozo = str(patron.pattern).lstrip('^').rstrip('$').replace('\\Z', '')
        if '<' in trozo or '(' in trozo:
            continue
        if isinstance(patron, URLResolver):
            rutas += rutas_sin_argumentos(patron.url_patterns, prefijo + trozo)
        else:
            rutas.append(prefijo + trozo)
    return rutas


class BaseMovil(BaseDePersonas):

    def entrar(self, usuario, **extra):
        return self.client.post(reverse('movil:entrar'),
                                {'username': usuario.username, 'password': 'x', **extra})


class EntrarYSalirTest(BaseMovil):

    def test_entrar_marca_la_sesion_y_lleva_al_inicio(self):
        r = self.entrar(self.observador)
        self.assertRedirects(r, reverse('movil:inicio'))
        self.assertTrue(self.client.session[CLAVE_TELEFONO])

    def test_clave_mala_dice_lo_mismo_que_en_el_pc_y_cuenta_para_el_bloqueo(self):
        r = self.client.post(reverse('movil:entrar'), {'username': 'obs_vp', 'password': 'mala'})
        self.assertContains(r, 'Usuario o contraseña incorrectos.')
        self.assertNotIn(CLAVE_TELEFONO, self.client.session)
        self.assertTrue(IntentoAcceso.objects.filter(username='obs_vp').exists())

    def test_sin_sesion_movil_lleva_a_entrar_movil(self):
        r = self.client.get(reverse('movil:perfil'))
        self.assertRedirects(r, '%s?next=%s' % (reverse('movil:entrar'), reverse('movil:perfil')))

    def test_sesion_del_pc_sin_marca_va_a_entrar(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('movil:inicio'))
        self.assertRedirects(r, reverse('movil:entrar'))  # y el formulario responde 200: sin bucle

    def test_con_sesion_de_telefono_entrar_lleva_al_inicio(self):
        self.entrar(self.observador)
        self.assertRedirects(self.client.get(reverse('movil:entrar')), reverse('movil:inicio'))

    def test_vuelve_a_la_pantalla_pedida_solo_si_es_del_telefono(self):
        casos = {
            reverse('movil:perfil'): reverse('movil:perfil'),
            reverse('dashboard'): reverse('movil:inicio'),
            'https://otra.cu/movil/': reverse('movil:inicio'),
            reverse('movil:salir'): reverse('movil:inicio'),  # solo admite POST
        }
        for pedida, final in casos.items():
            with self.subTest(pedida):
                self.client.logout()
                self.assertEqual(self.entrar(self.observador, next=pedida).url, final)

    def test_salir_borra_la_marca(self):
        self.entrar(self.observador)
        self.assertRedirects(self.client.post(reverse('movil:salir')), reverse('movil:entrar'))
        self.assertNotIn(CLAVE_TELEFONO, self.client.session)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_salir_no_se_hace_con_un_enlace(self):
        self.entrar(self.observador)
        self.assertEqual(self.client.get(reverse('movil:salir')).status_code, 405)

    def test_inactividad_y_expulsion_llevan_a_entrar_movil(self):
        self.entrar(self.observador)
        sesion = self.client.session
        sesion[CLAVE_ACTIVIDAD] = (timezone.now() - timedelta(minutes=61)).timestamp()
        sesion.save()
        r = self.client.get(reverse('movil:inicio'), follow=True)
        self.assertRedirects(r, reverse('movil:entrar'))
        self.assertContains(r, MENSAJE_INACTIVIDAD)

        self.entrar(self.observador)
        CustomUser.objects.filter(pk=self.observador.pk).update(
            sesion_invalidada_en=timezone.now() + timedelta(seconds=5))
        r = self.client.get(reverse('movil:inicio'), follow=True)
        self.assertRedirects(r, reverse('movil:entrar'))
        self.assertContains(r, MENSAJE_EXPULSION)

    def test_en_el_pc_la_inactividad_sigue_llevando_a_su_entrada(self):
        self.client.force_login(self.admin)
        sesion = self.client.session
        sesion[CLAVE_ACTIVIDAD] = (timezone.now() - timedelta(minutes=61)).timestamp()
        sesion.save()
        self.assertRedirects(self.client.get(reverse('dashboard')), reverse('login'))


class SesionCerradaTest(BaseMovil):
    """Con la sesión del teléfono no se abre nada de lo que Orbith tiene en el PC."""

    def test_telefono_no_abre_nada_del_pc(self):
        rutas = [r for r in rutas_sin_argumentos() if not r.startswith('/movil/')]
        self.assertGreater(len(rutas), 100)
        for usuario in (self.admin, self.moderador, self.observador):
            self.entrar(usuario)
            for ruta in rutas:
                with self.subTest(ruta=ruta, usuario=usuario.username):
                    self.assertRedirects(self.client.get(ruta), reverse('movil:inicio'),
                                         fetch_redirect_response=False)
                    self.assertEqual(self.client.post(ruta).status_code, 403)
            self.assertIn(SESSION_KEY, self.client.session)  # ni siquiera el «Salir» del PC
            self.client.logout()

    def test_telefono_no_abre_rutas_del_pc_con_numero(self):
        self.entrar(self.admin)
        for ruta in (reverse('historico_trabajador', args=[self.de_a.pk]),
                     reverse('ver_datos_persona', args=[self.de_a.pk]),
                     reverse('admin:usuarios_customuser_change', args=[self.admin.pk]),
                     '/media/avatars/x.png'):
            with self.subTest(ruta):
                self.assertRedirects(self.client.get(ruta), reverse('movil:inicio'),
                                     fetch_redirect_response=False)
                for cabecera in ({'x-requested-with': 'XMLHttpRequest'}, {'HX-Request': 'true'}):
                    self.assertEqual(self.client.get(ruta, headers=cabecera).status_code, 403)

    def test_sesion_del_pc_sigue_abriendo_todo(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('historico_trabajador', args=[self.de_a.pk])).status_code, 200)


    def test_cuenta_desactivada_no_deja_atascado_el_navegador(self):
        self.entrar(self.observador)
        CustomUser.objects.filter(pk=self.observador.pk).update(is_active=False)
        r = self.client.get(reverse('dashboard'))
        self.assertNotIn('/movil/', r.url)
        self.assertEqual(self.client.get(r.url).status_code, 200)
        # Reactivada, entra en el PC con normalidad.
        CustomUser.objects.filter(pk=self.observador.pk).update(is_active=True)
        self.client.post(r.url, {'username': 'obs_vp', 'password': 'x'})
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 200)


class ArmazonTest(BaseMovil):

    def test_paginas_movil_no_se_guardan(self):
        self.assertIn('no-store', self.client.get(reverse('movil:entrar'))['Cache-Control'])
        self.entrar(self.observador)
        for nombre in ('inicio', 'perfil'):
            self.assertIn('no-store', self.client.get(reverse('movil:' + nombre))['Cache-Control'])

    def test_base_movil_no_consulta_contadores_del_pc(self):
        self.entrar(self.admin)
        contexto = self.client.get(reverse('movil:perfil')).context
        for clave in ('solicitudes_pendientes', 'advertencias_pendientes', 'progreso_total'):
            self.assertNotIn(clave, contexto)
        self.assertIn('orbith_version', contexto)

    def test_perfil_dice_las_unidades_y_la_version(self):
        sin_nada = CustomUser.objects.create_user(username='sin_vp', password='x', es_moderador=True)
        for usuario, texto in ((self.admin, 'Toda la Empresa'), (self.moderador, 'División P'),
                               (sin_nada, 'Tu cuenta no tiene unidades asignadas')):
            with self.subTest(usuario.username):
                self.entrar(usuario)
                self.assertContains(self.client.get(reverse('movil:perfil')), texto)
                self.client.logout()

    def test_el_menu_solo_ensena_pantallas_que_existen(self):
        from movil.armazon import MENU
        for ruta, *_ in MENU:
            reverse('movil:' + ruta)


class ConPlantillaTest(BaseMovil):
    """Datos de sobra para comparar con el Dashboard del PC."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        hoy = date.today()
        cls.de_p1 = cls.nueva_persona(3, 'Carla')
        cls.contratar(cls.de_p1, cls.cargo_p1)
        cls.hombre = cls.nueva_persona(4, 'Daniel')
        cls.hombre.sexo = 'M'
        cls.hombre.save()
        cls.contratar(cls.hombre, cls.cargo_a)
        CAlta.objects.filter(aspirante=cls.hombre).update(fecha_alta=hoy - timedelta(days=3))
        cls.se_fue = cls.nueva_persona(5, 'Elsa', estado='BAJA')
        baja = cls.dar_de_baja(cls.se_fue, cls.cargo_b)
        type(baja).objects.filter(pk=baja.pk).update(
            fecha_alta=hoy - timedelta(days=20), fecha_baja=hoy - timedelta(days=2))

    def elegir(self, *unidades, **extra):
        return self.client.post(reverse('movil:unidades'), {'uo': [u.pk for u in unidades], **extra})

    def inicio(self):
        r = self.client.get(reverse('movil:inicio'))
        self.assertEqual(r.status_code, 200)
        return r


class UnidadesTest(ConPlantillaTest):

    def test_elegir_dos_unidades_suma_las_dos(self):
        self.entrar(self.admin)
        self.assertEqual(self.inicio().context['trabajadores'], 4)
        self.elegir(self.unidad_a, self.unidad_b)
        r = self.inicio()
        self.assertEqual(r.context['trabajadores'], 3)
        self.assertContains(r, '2 unidades')

    def test_elegir_principal_incluye_sus_subunidades(self):
        self.entrar(self.admin)
        self.elegir(self.principal)
        r = self.inicio()
        self.assertEqual(r.context['trabajadores'], 1)
        self.assertEqual(r.context['rotulo_unidades'], 'División P')

    def test_sin_elegir_ninguna_se_ven_todas_las_permitidas(self):
        self.entrar(self.moderador)
        self.elegir(self.unidad_a)
        self.elegir()
        r = self.inicio()
        self.assertEqual(r.context['trabajadores'], 2)  # Ana y Daniel: nada de la unidad B
        self.assertEqual(r.context['rotulo_unidades'], 'Todas mis unidades')

    def test_unidad_ajena_se_ignora(self):
        self.entrar(self.moderador)
        self.elegir(self.unidad_b)
        self.assertEqual(self.client.session[CLAVE_UNIDADES], [])
        self.assertEqual(self.inicio().context['trabajadores'], 2)
        r = self.client.get(reverse('movil:inicio'), {'uo': self.unidad_b.pk})
        self.assertEqual(r.context['trabajadores'], 2)

    def test_uo_escrita_a_mano_no_cambia_la_eleccion(self):
        self.entrar(self.admin)
        r = self.client.get(reverse('movil:inicio'), {'uo': self.unidad_b.pk})
        self.assertEqual(r.context['trabajadores'], 4)

    def test_la_eleccion_sigue_al_cambiar_de_pantalla(self):
        self.entrar(self.admin)
        self.elegir(self.unidad_a)
        self.assertContains(self.client.get(reverse('movil:plantilla')), 'Unidad A')
        self.assertEqual(self.client.get(reverse('movil:lista', args=['activos'])).context['total'], 2)

    def test_salir_borra_la_eleccion(self):
        self.entrar(self.admin)
        self.elegir(self.unidad_a)
        self.client.post(reverse('movil:salir'))
        self.entrar(self.admin)
        self.assertEqual(self.inicio().context['trabajadores'], 4)

    def test_volver_solo_acepta_direcciones_movil(self):
        self.entrar(self.admin)
        for volver in ('https://otra.cu/movil/', '//otra.cu/movil/', '/contrato/list_contrato/',
                       reverse('movil:salir'), ''):
            with self.subTest(volver):
                self.assertEqual(self.elegir(self.unidad_a, volver=volver).url, reverse('movil:inicio'))
        destino = reverse('movil:lista', args=['activos']) + '?sexo=F'
        self.assertEqual(self.elegir(self.unidad_a, volver=destino).url, destino)

    def test_unidad_borrada_despues_de_elegirla_no_rompe(self):
        self.entrar(self.admin)
        vacia = UnidadOrganizativa.objects.create(
            descripcion='Unidad Vacía', tipo=self.unidad_a.tipo, grupo_nomina=9, orden_informe=9)
        self.elegir(vacia)
        self.assertEqual(self.inicio().context['trabajadores'], 0)
        vacia.delete()
        self.assertEqual(self.inicio().context['trabajadores'], 4)

    def test_get_a_unidades_no_se_permite(self):
        self.entrar(self.admin)
        self.assertEqual(self.client.get(reverse('movil:unidades')).status_code, 405)

    def test_numeros_absurdos_no_rompen(self):
        self.entrar(self.admin)
        r = self.client.post(reverse('movil:unidades'), {'uo': ['x', '-1', '9' * 40, '²']})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.inicio().context['trabajadores'], 4)


class InicioTest(ConPlantillaTest):

    def test_cifras_iguales_a_las_del_dashboard(self):
        for usuario in (self.admin, self.observador, self.moderador):
            self.entrar(usuario)
            pc = Client()
            pc.force_login(usuario)
            for unidades in ([], [self.unidad_a], [self.unidad_a, self.principal]):
                with self.subTest(usuario=usuario.username, unidades=len(unidades)):
                    self.elegir(*unidades)
                    del_pc = pc.get(reverse('dashboard'), {'uo': [u.pk for u in unidades]}).context
                    aqui = self.inicio().context
                    self.assertEqual(aqui['aprobadas'], del_pc['plazas']['totales'])
                    self.assertEqual(aqui['cubiertas'], del_pc['plazas']['cubiertas'])
                    self.assertEqual(aqui['trabajadores'], del_pc['contratos_count'])
                    self.assertEqual(aqui['mujeres'], del_pc['generos']['mujeres'])
                    self.assertEqual((aqui['altas'], aqui['bajas']),
                                     (del_pc['altas_30d'], del_pc['bajas_30d']))
                    self.assertEqual([m['altas'] for m in aqui['meses']], del_pc['graficos']['altas'])
                    self.assertEqual([m['bajas'] for m in aqui['meses']], del_pc['graficos']['bajas'])
                    # El PC las da en el orden OPE, TEC, ADM, SER, CUA.
                    cantidades = {c['codigo']: c['cantidad'] for c in aqui['categorias']}
                    self.assertEqual([cantidades.get(c, 0) for c in ('OPE', 'TEC', 'ADM', 'SER', 'CUA')],
                                     del_pc['cat_ocupacional'])
            self.client.logout()

    def mas_unidades(self, cuantas):
        for n in range(cuantas):
            self.nuevo_cargo(UnidadOrganizativa.objects.create(
                descripcion='Otra %d' % n, tipo=self.unidad_a.tipo, grupo_nomina=20 + n,
                orden_informe=20 + n))

    def test_ocho_mayores_y_ver_todas(self):
        self.mas_unidades(6)  # con A, B y la principal, nueve
        self.entrar(self.admin)
        r = self.inicio()
        self.assertEqual(len(r.context['mayores']), 8)
        self.assertContains(r, 'class="planeta"', count=8)
        self.assertContains(r, 'Ver todas (9)', count=1)

    def test_cada_planeta_lleva_el_numero_de_su_unidad_en_la_lista(self):
        self.mas_unidades(6)
        self.entrar(self.admin)
        r = self.inicio()
        html = r.content.decode()
        planetas = re.findall(r'<g class="planeta"[^>]*aria-label="([^"]+): \d+ % de ocupación".*?<text[^>]*>(\d+)</text></g>', html)
        lista = html.split('class="claves"')[1].split('</div>')[0]
        filas = re.findall(r'<a href="([^"]+)"><b[^>]*>(\d+)</b><span>([^<]+)</span><em>([^<]+)</em></a>', lista)
        esperado = [(str(n), u['nombre']) for n, u in enumerate(r.context['mayores'], 1)]
        self.assertEqual([(numero, nombre) for nombre, numero in planetas], esperado)
        self.assertEqual([(numero, nombre) for _, numero, nombre, _ in filas], esperado)
        self.assertEqual([(enlace, porciento) for enlace, _, _, porciento in filas],
                         [(reverse('movil:unidad', args=[u['pk']]), '%d %%' % u['porciento'])
                          for u in r.context['mayores']])
        # La lista de la órbita sustituye a la sección que repetía las mismas unidades.
        self.assertNotContains(r, 'Plazas por unidad')

    def test_en_el_planeta_mas_pequeno_cabe_su_numero(self):
        unidades = [{'aprobadas': n, 'porciento': 0, 'color': 0} for n in (1000, 1, 0)]
        self.assertTrue(all(float(u['r']) >= 11 for u in dibujo.planetas(unidades)))

    def test_con_ocho_o_menos_no_sale_ver_todas(self):
        self.entrar(self.admin)
        r = self.inicio()
        self.assertContains(r, 'class="planeta"', count=3)
        self.assertNotContains(r, 'Ver todas')

    def test_la_principal_suma_sus_subunidades(self):
        self.entrar(self.admin)
        nombres = {u['nombre']: u for u in self.inicio().context['mayores']}
        self.assertEqual((nombres['División P']['aprobadas'], nombres['División P']['cubiertas']), (5, 1))
        self.assertNotIn('Brigada P1', nombres)
        # Elegida ella sola, la subunidad sale con su nombre y no con el de la principal.
        self.elegir(self.unidad_p1)
        self.assertEqual([u['nombre'] for u in self.inicio().context['mayores']], ['Brigada P1'])

    def test_unidad_sin_plazas_y_unidad_sobregirada(self):
        CargoPlantilla.objects.filter(pk=self.cargo_a.pk).update(cant_aprobada=5, cant_cubierta=6)
        CargoPlantilla.objects.filter(pk=self.cargo_b.pk).update(cant_aprobada=0, cant_cubierta=0)
        self.entrar(self.admin)
        r = self.client.get(reverse('movil:plantilla'))
        por_nombre = {u['nombre']: u for u in r.context['unidades']}
        self.assertEqual(por_nombre['Unidad A']['porciento'], 120)
        self.assertEqual(por_nombre['Unidad A']['vacantes'], 0)
        self.assertEqual(por_nombre['Unidad B']['porciento'], 0)
        self.assertContains(r, '120 %')
        self.inicio()

    def test_cien_solo_si_esta_lleno_y_cero_solo_si_esta_vacio(self):
        for parte, todo, esperado in ((999, 1000, 99), (1000, 1000, 100), (1, 1000, 1), (0, 1000, 0),
                                      (1003, 1000, 100), (1, 2, 50), (3, 0, 0)):
            with self.subTest(parte=parte, todo=todo):
                self.assertEqual(porciento(parte, todo), esperado)

    def test_unidades_sin_plazas_no_son_planetas_pero_estan_en_ver_todas(self):
        self.mas_unidades(6)
        CargoPlantilla.objects.exclude(pk__in=[self.cargo_a.pk, self.cargo_b.pk, self.cargo_p1.pk])             .update(cant_aprobada=0, cant_cubierta=0)
        self.entrar(self.admin)
        r = self.inicio()
        self.assertContains(r, 'class="planeta"', count=3)
        self.assertContains(r, 'Ver todas (9)')

    def test_cuenta_sin_unidades(self):
        sin_nada = CustomUser.objects.create_user(username='sin_vp', password='x', es_moderador=True)
        self.entrar(sin_nada)
        for ruta in (reverse('movil:inicio'), reverse('movil:plantilla'),
                     reverse('movil:lista', args=['activos'])):
            with self.subTest(ruta):
                r = self.client.get(ruta)
                self.assertContains(r, 'Tu cuenta no tiene unidades asignadas')
                self.assertNotContains(r, 'Unidad A')
                self.assertNotIn('trabajadores', r.context)

    def test_lista_tiene_tantas_personas_como_su_cifra(self):
        for usuario in (self.admin, self.moderador):
            self.entrar(usuario)
            aqui = self.inicio().context
            for clave, consulta, cifra in (('activos', {}, aqui['trabajadores']),
                                           ('activos', {'sexo': 'F'}, aqui['mujeres']),
                                           ('activos', {'cat_ocupacional': 'TEC'}, aqui['trabajadores']),
                                           ('altas', {}, aqui['altas']), ('bajas', {}, aqui['bajas'])):
                with self.subTest(clave=clave, consulta=consulta, usuario=usuario.username):
                    r = self.client.get(reverse('movil:lista', args=[clave]), consulta)
                    self.assertEqual(r.context['total'], cifra)
                    self.assertContains(r, 'class="fila"', count=cifra)
            for mes in aqui['meses']:
                r = self.client.get(reverse('movil:lista', args=['mes']),
                                    {'anno': mes['anno'], 'mes': mes['mes']})
                self.assertEqual(r.context['total'], mes['altas'] + mes['bajas'])
            self.client.logout()

    def test_lista_rara_404(self):
        self.entrar(self.admin)
        for clave, consulta in (('salario', {}), ('loquesea', {}), ('mes', {'anno': 'x', 'mes': '13'})):
            with self.subTest(clave):
                r = self.client.get(reverse('movil:lista', args=[clave]), consulta)
                self.assertEqual(r.status_code, 404)
                self.assertContains(r, 'Esa página no existe', status_code=404)

    def test_lista_por_paginas(self):
        for n in range(30):
            self.contratar(self.nueva_persona(10 + n, 'Persona %02d' % n), self.cargo_b)
        self.entrar(self.admin)
        r = self.client.get(reverse('movil:lista', args=['activos']), {'page': 2})
        self.assertEqual((r.context['total'], len(r.context['pagina'])), (34, 4))
        self.assertContains(r, 'Página 2 de 2')

    def test_inicio_hace_pocas_consultas(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.entrar(self.admin)
        self.inicio()
        with CaptureQueriesContext(connection) as antes:
            self.inicio()
        for n in range(12):
            self.contratar(self.nueva_persona(10 + n, 'Persona %02d' % n), self.cargo_b)
        self.mas_unidades(4)
        with CaptureQueriesContext(connection) as ahora:
            self.inicio()
        self.assertEqual(len(ahora), len(antes))
        self.assertLessEqual(len(ahora), 20)


class BuscadorTest(ConPlantillaTest):

    def buscar(self, texto, usuario=None, pagina=None):
        if CLAVE_TELEFONO not in self.client.session:
            self.entrar(usuario or self.admin)
        r = self.client.post(reverse('movil:buscar'), {'q': texto})
        self.assertEqual((r.status_code, r.url), (302, reverse('movil:buscar')))
        r = self.client.get(r.url, {'page': pagina} if pagina else {})
        self.assertEqual(r.status_code, 200)
        return r

    def nombres(self, texto, usuario=None):
        r = self.buscar(texto, usuario)
        return [p['nombre'] for p in r.context['pagina']] if 'pagina' in r.context else []

    def test_ignora_mayusculas_y_tildes(self):
        otro = self.nueva_persona(6, 'Óscar')
        otro.papellido = 'Núñez'
        otro.save()
        self.contratar(otro, self.cargo_a)
        for texto in ('nunez', 'NÚÑEZ', 'Oscar nuñez', 'núñez óscar'):
            with self.subTest(texto):
                self.assertEqual(self.nombres(texto), ['Óscar Núñez Prueba'])

    def test_por_carne_y_por_expediente_con_y_sin_ceros(self):
        CAlta.objects.filter(pk=self.contrato_a.pk).update(no_expediente='00777')
        CAlta.objects.filter(pk=self.contrato_b.pk).update(no_expediente='888')
        for texto, nombre in ((self.de_a.doc_identidad, 'Ana Pérez Prueba'), ('777', 'Ana Pérez Prueba'),
                              ('00777', 'Ana Pérez Prueba'), ('888', 'Berta Pérez Prueba'),
                              ('00888', 'Berta Pérez Prueba'), ('E:888', 'Berta Pérez Prueba')):
            with self.subTest(texto):
                self.assertEqual(self.nombres(texto), [nombre])

    def test_expediente_de_una_baja(self):
        from contratos.models import CBaja
        CBaja.objects.filter(aspirante=self.se_fue).update(no_expediente='00999')
        self.assertEqual(self.nombres('999'), ['Elsa Pérez Prueba'])

    def test_activos_primero_y_bajas_marcadas_con_fecha(self):
        r = self.buscar('pérez')
        self.assertEqual([(p['nombre'].split()[0], p['es_baja']) for p in r.context['pagina']],
                         [('Ana', False), ('Berta', False), ('Carla', False), ('Daniel', False),
                          ('Elsa', True)])
        self.assertContains(
            r, 'Baja en Unidad B desde el %s' % (date.today() - timedelta(days=2)).strftime('%d/%m/%Y'))

    def test_recontratado_sale_una_vez_como_activo(self):
        self.dar_de_baja(self.de_a, self.cargo_b)
        self.dar_de_baja(self.de_a, self.cargo_a)
        self.assertEqual(self.nombres('ana'), ['Ana Pérez Prueba'])
        self.assertFalse(self.buscar('ana').context['pagina'][0]['es_baja'])

    def test_varias_bajas_sale_una_vez(self):
        self.dar_de_baja(self.se_fue, self.cargo_a)
        self.assertEqual(self.nombres('elsa'), ['Elsa Pérez Prueba'])

    def test_dos_bajas_en_la_busqueda_la_de_sus_unidades_y_en_la_ficha_la_ultima(self):
        self.dar_de_baja(self.se_fue, self.cargo_a)  # la antigua, el 30/06/2023
        r = self.buscar('elsa', self.moderador)
        self.assertContains(r, 'Baja en Unidad A desde el 30/06/2023')
        r = self.client.get(reverse('movil:ficha', args=[self.se_fue.pk]))
        self.assertContains(
            r, 'Baja en Unidad B desde el %s' % (date.today() - timedelta(days=2)).strftime('%d/%m/%Y'))
        self.assertEqual([e['evento'] for e in r.context['historico']].count('Baja'), 2)

    def test_moderador_no_encuentra_gente_de_otra_unidad(self):
        self.assertEqual(self.nombres('pérez', self.moderador), ['Ana Pérez Prueba', 'Daniel Pérez Prueba'])
        self.assertEqual(self.nombres(self.de_b.doc_identidad), [])
        self.dar_de_baja(self.nueva_persona(7, 'Fidel', estado='BAJA'), self.cargo_a)
        self.assertEqual(self.nombres('fidel'), ['Fidel Pérez Prueba'])
        self.assertEqual(self.nombres('elsa'), [])

    def test_el_filtro_de_unidades_no_esconde_resultados(self):
        self.entrar(self.admin)
        self.elegir(self.unidad_a)
        self.assertEqual(self.nombres('berta'), ['Berta Pérez Prueba'])

    def test_menos_de_dos_caracteres_pide_mas(self):
        for texto in ('', ' ', 'a', ' a '):
            with self.subTest(texto):
                self.assertNotIn('pagina', self.buscar(texto).context)
        self.assertContains(self.buscar('a'), 'al menos dos')

    def test_segunda_pagina(self):
        for n in range(27):
            self.contratar(self.nueva_persona(10 + n, 'Persona %02d' % n), self.cargo_b)
        r = self.buscar('pérez', pagina=2)  # 31 activos y 1 baja
        self.assertEqual(r.context['pagina'].paginator.count, 32)
        self.assertEqual([p['es_baja'] for p in r.context['pagina']], [False, True])

    def test_sin_resultados_explica_que_hacer(self):
        self.assertContains(self.buscar('zzz'), 'No hay nadie con ese dato')

    def test_caracteres_raros_no_rompen(self):
        for texto in ('%%', '__', "o'b", '<b>x', '😀😀', '²²', '((', 'E:', 'N:', 'x' * 500, 'a\x00b'):
            with self.subTest(texto):
                self.assertEqual(self.nombres(texto), [])
        self.assertNotContains(self.buscar('<b>x'), '<b>x')

    def test_cuenta_sin_unidades_no_encuentra_a_nadie(self):
        sin_nada = CustomUser.objects.create_user(username='sin_vp', password='x', es_moderador=True)
        self.entrar(sin_nada)
        self.client.post(reverse('movil:buscar'), {'q': 'pérez'})
        r = self.client.get(reverse('movil:buscar'))
        self.assertContains(r, 'Tu cuenta no tiene unidades asignadas')
        self.assertNotContains(r, 'Pérez')


class FichaTest(ConPlantillaTest):

    def ficha(self, persona, estado=200):
        r = self.client.get(reverse('movil:ficha', args=[getattr(persona, 'pk', persona)]))
        self.assertEqual(r.status_code, estado)
        return r

    def test_ficha_de_activo_con_todos_sus_datos(self):
        self.entrar(self.observador)
        r = self.ficha(self.de_a)
        for texto in ('Ana Pérez Prueba', 'Unidad A', 'Dpto Unidad A', 'Especialista Prueba',
                      'Contrato de prueba', '01/03/2024', self.de_a.doc_identidad,
                      self.contrato_a.no_expediente, 'Activo'):
            with self.subTest(texto):
                self.assertContains(r, texto)
        self.assertNotContains(r, 'None')

    def test_ficha_lleva_direccion_y_telefonos(self):
        type(self.de_a).objects.filter(pk=self.de_a.pk).update(
            direccion='Calle Inventada 1', movil_personal='50000001', fijo_personal='32000001')
        self.entrar(self.observador)
        r = self.ficha(self.de_a)
        for texto in ('Calle Inventada 1', '50000001', '32000001'):
            self.assertContains(r, texto)

    def test_ficha_de_baja(self):
        self.entrar(self.admin)
        r = self.ficha(self.se_fue)
        self.assertContains(
            r, 'Baja en Unidad B desde el %s' % (date.today() - timedelta(days=2)).strftime('%d/%m/%Y'))
        self.assertNotContains(r, 'Salario Escala')

    def test_ficha_ajena_404(self):
        self.entrar(self.moderador)
        self.assertNotContains(self.ficha(self.de_b, 404), 'Berta', status_code=404)
        self.ficha(self.de_a)

    def test_persona_que_no_existe_404(self):
        self.entrar(self.admin)
        self.ficha(99999999, 404)

    def test_aspirante_sin_contrato(self):
        self.entrar(self.admin)
        r = self.ficha(self.nueva_persona(8, 'Gema', estado='ASPIRANTE'))
        self.assertContains(r, 'Todavía no tiene contrato')

    def test_historico_igual_que_en_el_pc(self):
        self.dar_de_baja(self.de_a, self.cargo_b)
        self.mover(self.contrato_a, self.unidad_b, self.unidad_a)
        pc = Client()
        pc.force_login(self.admin)
        del_pc = pc.get(reverse('historico_trabajador', args=[self.de_a.pk])).json()['data']
        self.entrar(self.admin)
        aqui = self.ficha(self.de_a).context['historico']
        self.assertGreaterEqual(len(aqui), 4)
        self.assertEqual([(e['evento'], e['fecha_inicio_str'], e['fecha_fin']) for e in aqui],
                         [(e['evento'], e['fecha_inicio_str'], e['fecha_fin']) for e in reversed(del_pc)])

    def test_sin_fecha_sin_cargo_y_sin_departamento(self):
        from contratos.models import CBaja
        CBaja.objects.filter(aspirante=self.se_fue).update(fecha_baja=None, fecha_alta=None, cargo=None)
        self.entrar(self.admin)
        r = self.ficha(self.se_fue)
        self.assertContains(r, 'Baja sin fecha')
        self.assertNotContains(r, 'None')

    def test_contrato_sin_fecha_dice_sin_fecha(self):
        CAlta.objects.filter(pk=self.contrato_a.pk).update(fecha_alta=None)
        self.entrar(self.admin)
        r = self.ficha(self.de_a)
        self.assertEqual(r.context['historico'][0]['periodo'], 'Sin fecha')
        self.assertContains(r, 'Contrato: Sin fecha')
        for mal in ('desde el —', 'el Sin fecha', 'None'):
            self.assertNotContains(r, mal)

    def test_salario_a_la_vista(self):
        CAlta.objects.filter(pk=self.contrato_a.pk).update(tipo_salario='FIJ')
        con_otros = patch.object(CAlta, 'importe_otros', new_callable=PropertyMock,
                                 return_value=Decimal('350.00'))
        con_otros.start()
        self.addCleanup(con_otros.stop)
        self.entrar(self.admin)
        r = self.ficha(self.de_a)
        for rotulo, valor in (('Salario Escala', '4000.00'), ('Otros', '350.00'), ('Total', '4350.00')):
            self.assertRegex(r.content.decode(), r'%s</span><b>%s</b>' % (rotulo, valor.replace('.', r'\.')))
        self.assertNotContains(r, 'Toca para verlo')
        self.assertNotContains(r, '<details open')

    def test_se_llega_desde_la_busqueda_y_la_lista(self):
        self.entrar(self.admin)
        enlace = 'href="%s"' % reverse('movil:ficha', args=[self.de_a.pk])
        self.client.post(reverse('movil:buscar'), {'q': 'ana'})
        self.assertContains(self.client.get(reverse('movil:buscar')), enlace)
        self.assertContains(self.client.get(reverse('movil:lista', args=['activos'])), enlace)
