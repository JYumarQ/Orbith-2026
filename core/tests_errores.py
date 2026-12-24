"""Páginas de error en español y direcciones o búsquedas con datos que no valen (24-12-2026)."""

from unittest.mock import patch

from django.template.loader import render_to_string
from django.urls import reverse

from contratos.tests_ver_persona import BaseDePersonas


class PaginasDeErrorTests(BaseDePersonas):

    def test_403_dice_el_motivo(self):
        self.client.force_login(self.observador)
        r = self.client.get(reverse('updt_aspir', args=[self.de_a.pk]))
        self.assertContains(r, 'No puedes abrir esta página', status_code=403)
        self.assertContains(r, 'Solo lectura. No tienes permisos para modificar.', status_code=403)
        self.assertContains(r, 'Volver al Inicio', status_code=403)
        # Lo que se pide por detrás sigue recibiendo solo el texto.
        r = self.client.get(reverse('updt_aspir', args=[self.de_a.pk]),
                            HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual((r.status_code, r.content.decode()),
                         (403, 'Solo lectura. No tienes permisos para modificar.'))

    def test_404(self):
        self.client.force_login(self.admin)
        r = self.client.get('/una-direccion-que-no-existe/')
        self.assertContains(r, 'Esa página no existe', status_code=404)
        self.assertContains(r, 'Volver al Inicio', status_code=404)

    def test_500_se_pinta_sin_datos_de_la_peticion(self):
        self.client.force_login(self.admin)
        self.client.raise_request_exception = False
        with patch('dashboard.ventanas._construir', side_effect=RuntimeError('detalle interno')):
            r = self.client.get(reverse('dashboard_ventana', args=['activos']))
        self.assertContains(r, 'Algo ha fallado en Orbith', status_code=500)
        self.assertContains(r, 'Volver al Inicio', status_code=500)
        self.assertNotContains(r, 'detalle interno', status_code=500)
        self.assertIn('lang="es"', render_to_string('500.html'))


class DireccionesInvalidasTests(BaseDePersonas):
    CONSULTAS = ({'especialidad': 'abc'}, {'municipio': 'x'}, {'municipio': '²'})

    def test_contratos(self):
        self.client.force_login(self.admin)
        for datos in self.CONSULTAS + ({'provincia': '-'},):
            for nombre in ('list_contrato', 'search_contrato', 'exportar_contratos_excel'):
                with self.subTest(nombre, datos=datos):
                    self.assertContains(self.client.get(reverse(nombre), datos),
                                        'Esa página no existe', status_code=404)

    def test_aspirantes_y_bajas(self):
        self.client.force_login(self.admin)
        for nombre in ('search_aspirantes', 'list_baja', 'search_bajas'):
            for datos in self.CONSULTAS + ({'provincia': '-'},):
                with self.subTest(nombre, datos=datos):
                    self.assertContains(self.client.get(reverse(nombre), datos),
                                        'Esa página no existe', status_code=404)
            with self.subTest(nombre, datos='válidos'):
                self.assertEqual(self.client.get(reverse(nombre), {
                    'municipio': self.municipio.pk, 'provincia': '', 'especialidad': ''}).status_code, 200)

    def test_ventanas_del_dashboard_y_telefono(self):
        casos = [('activos', d) for d in self.CONSULTAS]
        casos += [('mes', d) for d in ({'anno': 9999, 'mes': 12}, {'anno': 0, 'mes': 1},
                                       {'anno': 2026, 'mes': 13}, {'anno': 'x', 'mes': 1})]
        self.client.force_login(self.admin)
        for clave, datos in casos:
            for nombre in ('dashboard_ventana', 'dashboard_ventana_excel'):
                with self.subTest(nombre, clave=clave, datos=datos):
                    self.assertContains(self.client.get(reverse(nombre, args=[clave]), datos),
                                        'Esa página no existe', status_code=404)
        self.client.logout()
        self.client.post(reverse('movil:entrar'), {'username': 'adm_vp', 'password': 'x'})
        for clave, datos in casos:
            with self.subTest('telefono', clave=clave, datos=datos):
                self.assertContains(self.client.get(reverse('movil:lista', args=[clave]), datos),
                                    'Esa página no existe', status_code=404)

    def test_lo_que_si_vale_sigue_valiendo(self):
        self.client.force_login(self.admin)
        for clave, datos in (('activos', {'municipio': self.municipio.pk}), ('activos', {'especialidad': 'ninguna'}),
                             ('activos', {'especialidad': 999999}), ('mes', {'anno': 2024, 'mes': 12})):
            with self.subTest(clave, datos=datos):
                self.assertEqual(self.client.get(reverse('dashboard_ventana', args=[clave]), datos).status_code, 200)


class SoloUnCodigoAjenoTests(BaseDePersonas):
    """«COD:CTR» en Contratos enseñaba a todo el mundo: no filtraba nada."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.se_fue = cls.nueva_persona(31, 'Elsa', estado='BAJA')
        cls.dar_de_baja(cls.se_fue, cls.cargo_a)
        cls.espera = cls.nueva_persona(32, 'Irma', estado='ASPIRANTE')

    def test_nadie_y_aviso_claro(self):
        self.client.force_login(self.admin)
        pista = ' Prueba con un nombre, un carné o E: y el expediente.'
        for nombre, campo, texto, persona, aviso in (
                ('search_contrato', 'filter_contrato', 'COD:CTR', 'Ana', 'El código COD: no se usa en Contratos.' + pista),
                ('list_contrato', 'filter_contrato', 'cod:ctr', 'Ana', 'El código COD: no se usa en Contratos.' + pista),
                ('search_bajas', 'filter_aspirante', 'COD:CTR', 'Elsa', 'El código COD: no se usa en Bajas.' + pista),
                ('search_aspirantes', 'filter_aspirante', 'E:8855 CA:x', 'Irma',
                 'Los códigos E: y CA: no se usan en Aspirantes. Prueba con un nombre o un carné.')):
            with self.subTest(nombre, texto=texto):
                r = self.client.get(reverse(nombre), {campo: texto})
                self.assertNotContains(r, persona + ' ')
                self.assertContains(r, aviso)

    def test_con_algo_valido_el_codigo_ajeno_no_estorba(self):
        self.client.force_login(self.admin)
        for texto in ('N:Ana COD:CTR', 'Ana COD:CTR'):
            r = self.client.get(reverse('search_contrato'), {'filter_contrato': texto})
            self.assertEqual([c.aspirante_id for c in r.context['object_list']], [self.de_a.pk])
            self.assertNotContains(r, 'no se usa en Contratos')

    def test_telefono(self):
        self.client.post(reverse('movil:entrar'), {'username': 'adm_vp', 'password': 'x'})
        r = self.client.post(reverse('movil:buscar'), {'q': 'COD:CTR'}, follow=True)
        self.assertContains(r, 'El código COD: no se usa aquí. Prueba con un nombre, un carné o E: y el expediente.')
        self.assertNotContains(r, 'Ana')
