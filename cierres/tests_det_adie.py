"""Columnas DET. y ADIE. del historial y de la fotografía (21-12-2026)."""

from datetime import date

from django.urls import reverse

from contratos.models import CAlta
from bolsa.models import Aspirante
from nomencladores.models import NTipoContrato

from .tests import BaseCierres


class DeterminadosYAdiestramientoTests(BaseCierres):

    def test_historial_y_fotografia_cuentan_determinados_y_adiestramiento(self):
        determinado = NTipoContrato.objects.create(descripcion='Determinado', ocupa_plaza=True)
        adiestramiento = NTipoContrato.objects.create(descripcion='Adiestramiento', ocupa_plaza=True)
        for doc, tipo, expediente in (('85010112346', determinado, '00101'),
                                      ('85010112347', determinado, '00102'),
                                      ('85010112348', adiestramiento, '00103')):
            persona = Aspirante.objects.create(
                nivel_educ='SA', nombre='Otra', papellido='Pérez', sapellido='Gómez',
                doc_identidad=doc, estado='ACTIVO', sexo='M', raza='BL',
                provincia=self.provincia, municipio=self.municipio)
            CAlta.objects.create(aspirante=persona, no_expediente=expediente, tipo=tipo,
                                 cargo=self.cargo, fecha_alta=date(2026, 1, 15))
        cierre = self.declarar()
        self.client.force_login(self.admin)

        historial = self.client.get(reverse('historial_cierres', args=[self.unidad.pk]))
        self.assertContains(historial, 'DET.')
        fila = historial.context['cierres'].get(pk=cierre.pk)
        self.assertEqual((fila.det, fila.adie), (2, 1))

        detalle = self.client.get(reverse('detalle_cierre', args=[cierre.pk]))
        self.assertContains(detalle, 'ADIE.')
        cargos = {c.ncargo_descripcion: (c.det, c.adie)
                  for _, lista in detalle.context['departamentos'] for c in lista}
        self.assertEqual(cargos['Especialista B'], (2, 1))
        self.assertEqual(cargos['Operario'], (0, 0))
