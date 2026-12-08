"""Registro Militar como nomenclador (08-12-2026).

    python manage.py test nomencladores.tests_registro_militar
"""

from django.test import TestCase
from django.urls import reverse

from bolsa.models import Aspirante
from contratos.models import CAlta
from usuarios.models import CustomUser

from .models import NMunicipio, NProvincia, NRegistroMilitar


class RegistroMilitarTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.admin = CustomUser.objects.create_user(username='adm_regmil', password='x', es_admin=True)

    def setUp(self):
        self.client.force_login(self.admin)

    def _contrato_con(self, valor):
        provincia = NProvincia.objects.create(nombre='Camagüey', siglas='CMG')
        municipio = NMunicipio.objects.create(nombre='Florida', provincia=provincia, siglas='FLO')
        persona = Aspirante.objects.create(
            nivel_educ='SA', nombre='Ana', papellido='Pérez', sapellido='Gil',
            doc_identidad='85010112400', estado='ACTIVO', sexo='F', raza='BL',
            provincia=provincia, municipio=municipio)
        return CAlta.objects.create(aspirante=persona, no_expediente='00001', reg_militar=valor)

    def test_la_migracion_trae_los_seis_de_la_empresa_en_su_orden(self):
        self.assertEqual(list(NRegistroMilitar.objects.values_list('descripcion', flat=True)),
                         ['Unidades Militares', 'MTT', 'Formación Especial', 'BPD (Población)',
                          'Imprescindible (BPD Empresa)', 'No Incorporado'])

    def test_crear_renombrar_y_sin_repetidos(self):
        r = self.client.post(reverse('registro_militar_nuevo'), {'descripcion': '  Reserva  '})
        self.assertEqual(r.status_code, 204)
        nuevo = NRegistroMilitar.objects.get(descripcion='Reserva')
        self.assertEqual(nuevo.orden, 7)                      # al final de la lista

        r = self.client.post(reverse('registro_militar_nuevo'), {'descripcion': 'no incorporádo'})
        self.assertEqual(r.status_code, 200)                  # vuelve el formulario con el error
        self.assertContains(r, 'Ya existe')

        bpd = NRegistroMilitar.objects.get(descripcion='BPD (Población)')
        contrato = self._contrato_con(bpd)
        self.client.post(reverse('registro_militar_editar', args=[bpd.pk]),
                         {'descripcion': 'Brigadas de Producción y Defensa'})
        contrato.refresh_from_db()
        self.assertEqual(str(contrato.reg_militar), 'Brigadas de Producción y Defensa')

    def test_no_se_borra_si_lo_usa_un_contrato(self):
        mtt = NRegistroMilitar.objects.get(descripcion='MTT')
        self._contrato_con(mtt)
        r = self.client.post(reverse('registro_militar_eliminar', args=[mtt.pk]))
        self.assertEqual(r.status_code, 204)
        self.assertIn('lo usan 1 contrato', r['HX-Trigger'])
        self.assertTrue(NRegistroMilitar.objects.filter(pk=mtt.pk).exists())

        libre = NRegistroMilitar.objects.create(descripcion='Sin usar')
        self.client.post(reverse('registro_militar_eliminar', args=[libre.pk]))
        self.assertFalse(NRegistroMilitar.objects.filter(pk=libre.pk).exists())

    def test_la_tarjeta_y_el_formulario_de_contrato_usan_el_nomenclador(self):
        from contratos.forms import CAltaForm

        self.assertContains(self.client.get(reverse('registro_militar_tarjeta')), 'No Incorporado')
        opciones = [str(o) for o in CAltaForm.base_fields['reg_militar'].queryset]
        self.assertEqual(opciones, ['Unidades Militares', 'MTT', 'Formación Especial', 'BPD (Población)',
                                    'Imprescindible (BPD Empresa)', 'No Incorporado'])

    def test_solo_admin_o_permiso_de_nomencladores(self):
        moderador = CustomUser.objects.create_user(username='mod_regmil', password='x', es_moderador=True)
        self.client.force_login(moderador)
        self.assertEqual(self.client.get(reverse('registro_militar_tarjeta')).status_code, 403)
