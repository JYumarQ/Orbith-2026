"""El certificado público del servidor en el diagnóstico (24-12-2026): lo necesita la app del teléfono."""

import hashlib
import os
import socket
import ssl
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from unittest import mock

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from django.test import SimpleTestCase, TestCase, override_settings

from core import actualizacion


def certificado_de_prueba():
    """Uno autofirmado, como el «snakeoil» del servidor: `(certificado, clave)` en PEM."""
    clave = ec.generate_private_key(ec.SECP256R1())
    nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'servidor-de-prueba')])
    certificado = (x509.CertificateBuilder().subject_name(nombre).issuer_name(nombre)
                   .public_key(clave.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(datetime(2026, 1, 2, tzinfo=timezone.utc))
                   .not_valid_after(datetime(2035, 12, 30, tzinfo=timezone.utc))
                   .add_extension(x509.SubjectAlternativeName([x509.DNSName('servidor-de-prueba')]), False)
                   .sign(clave, hashes.SHA256()))
    return (certificado.public_bytes(serialization.Encoding.PEM),
            clave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()))


class CertificadoTests(SimpleTestCase):

    def servidor(self, certificado, clave):
        """Un servidor seguro que atiende una visita. Devuelve su puerto."""
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, 'los-dos.pem')
            with open(ruta, 'wb') as fichero:
                fichero.write(certificado + clave)
            contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            contexto.load_cert_chain(ruta)
        escucha = socket.create_server(('127.0.0.1', 0))
        escucha.settimeout(10)

        def atender():
            try:
                with escucha, contexto.wrap_socket(escucha.accept()[0], server_side=True) as visita:
                    visita.recv(1)
            except OSError:
                pass
        hilo = threading.Thread(target=atender, daemon=True)
        hilo.start()
        self.addCleanup(hilo.join, 10)
        return escucha.getsockname()[1]

    def test_ensena_el_certificado_que_entrega_el_servidor(self):
        certificado, clave = certificado_de_prueba()
        texto = '\n'.join(actualizacion._certificado(self.servidor(certificado, clave)))
        self.assertIn(certificado.decode().strip(), texto)
        huella = hashlib.sha256(ssl.PEM_cert_to_DER_cert(certificado.decode())).hexdigest()
        self.assertIn('Huella SHA-256: ' + huella, texto)
        self.assertIn('Válido: del 02/01/2026 al 30/12/2035', texto)
        self.assertIn('servidor-de-prueba', texto)
        self.assertNotIn('PRIVATE KEY', texto)

    def test_sin_servidor_seguro_lo_dice_y_no_falla(self):
        with socket.create_server(('127.0.0.1', 0)) as libre:
            puerto = libre.getsockname()[1]
        lineas = actualizacion._certificado(puerto)
        self.assertEqual(len(lineas), 1)
        self.assertIn('No se pudo leer', lineas[0])

    @override_settings(ALLOWED_HOSTS=['orbith.ejemplo.cu', 'localhost'])
    def test_pregunta_por_el_nombre_de_orbith(self):
        """En el servidor hay otra página web: Nginx elige por el nombre."""
        with mock.patch('ssl.SSLContext.wrap_socket', side_effect=OSError('parada')) as pedir, \
                mock.patch('socket.create_connection'):
            actualizacion._certificado()
        self.assertEqual(pedir.call_args.kwargs['server_hostname'], 'orbith.ejemplo.cu')


class DiagnosticoConCertificadoTests(TestCase):

    def test_el_diagnostico_lo_incluye(self):
        with mock.patch.object(actualizacion, '_certificado', return_value=['(el certificado)']):
            texto = actualizacion.diagnostico()
        self.assertIn('## Certificado público del servidor\n(el certificado)', texto)
