from django.contrib import admin

from auditoria.admin_mixins import AuditoriaAdminMixin

from .models import ImagenReporteProblema, ReporteProblema


class ImagenReporteProblemaInline(admin.TabularInline):
    model = ImagenReporteProblema
    extra = 0
    readonly_fields = ('imagen', 'fecha_subida')
    can_delete = False


@admin.register(ReporteProblema)
class ReporteProblemaAdmin(AuditoriaAdminMixin, admin.ModelAdmin):
    modulo_auditoria = 'soporte'
    list_display = ('fecha_creado', 'usuario', 'estado', 'url_origen')
    list_filter = ('estado', 'fecha_creado')
    search_fields = ('mensaje', 'error_consola', 'usuario__username')
    list_select_related = ('usuario',)
    readonly_fields = (
        'usuario', 'mensaje', 'error_consola', 'url_origen',
        'fecha_creado', 'fecha_actualizado',
    )
    inlines = (ImagenReporteProblemaInline,)


from django.http import FileResponse, Http404  # noqa: E402
from django.template.response import TemplateResponse  # noqa: E402
from django.urls import path, reverse  # noqa: E402

from core import registro_errores  # noqa: E402

from .models import RegistroErrores  # noqa: E402

#: Lo que se muestra en pantalla de un fichero grande: el final, que es lo último.
MAXIMO_EN_PANTALLA = 200_000


@admin.register(RegistroErrores)
class RegistroErroresAdmin(admin.ModelAdmin):
    """Los ficheros del registro de errores: lista de días, contenido y descarga.
    Solo para el Administrador de Orbith (o un superusuario de Django)."""

    def _puede(self, request):
        usuario = request.user
        return usuario.is_active and (usuario.is_superuser or getattr(usuario, 'es_admin', False))

    def has_module_permission(self, request):
        return self._puede(request)

    def has_view_permission(self, request, obj=None):
        return self._puede(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        return [
            path('descargar/<str:nombre>/', self.admin_site.admin_view(self.descargar),
                 name='soporte_registroerrores_descargar'),
        ] + super().get_urls()

    def _fichero(self, nombre):
        for fichero in registro_errores.ficheros():
            if fichero.name == nombre:  # solo nombres de la lista: nada de rutas
                return fichero
        return None

    def changelist_view(self, request, extra_context=None):
        if not self._puede(request):
            raise Http404
        registro_errores.borrar_antiguos()
        ficheros = registro_errores.ficheros()
        elegido = self._fichero(request.GET.get('f', '')) or (ficheros[0] if ficheros else None)
        contenido, recortado = '', False
        if elegido:
            datos = elegido.read_bytes()
            recortado = len(datos) > MAXIMO_EN_PANTALLA
            contenido = datos[-MAXIMO_EN_PANTALLA:].decode('utf-8', errors='replace')
        contexto = {
            **self.admin_site.each_context(request),
            'title': 'Registro de errores',
            'opts': self.model._meta,
            'ficheros': [{'nombre': f.name, 'kb': max(1, round(f.stat().st_size / 1024))}
                         for f in ficheros],
            'elegido': elegido.name if elegido else '',
            'contenido': contenido,
            'recortado': recortado,
            'dias': registro_errores.DIAS_QUE_SE_GUARDAN,
            'carpeta_ok': bool(str(registro_errores.carpeta())) and registro_errores.carpeta().is_dir(),
        }
        return TemplateResponse(request, 'admin/soporte/registro_errores.html', contexto)

    def descargar(self, request, nombre):
        if not self._puede(request):
            raise Http404
        fichero = self._fichero(nombre)
        if fichero is None:
            raise Http404
        return FileResponse(open(fichero, 'rb'), as_attachment=True, filename=fichero.name,
                            content_type='text/plain; charset=utf-8')


from .models import CopiaBaseDatos  # noqa: E402


@admin.register(CopiaBaseDatos)
class CopiaBaseDatosAdmin(RegistroErroresAdmin):
    """Copia completa de la base para el desarrollador (18-11-2026): se prepara en un
    proceso aparte y luego se descarga. Mismos permisos que el Registro de errores (solo
    el Administrador) y cada copia preparada o descargada queda en Auditoría."""

    def get_urls(self):
        return [
            path('preparar/', self.admin_site.admin_view(self.preparar),
                 name='soporte_copiabasedatos_preparar'),
            path('descargar/<str:nombre>/', self.admin_site.admin_view(self.descargar),
                 name='soporte_copiabasedatos_descargar'),
        ] + admin.ModelAdmin.get_urls(self)

    def _fichero(self, nombre):
        from core import copia_base
        for fichero in copia_base.copias():
            if fichero.name == nombre:  # solo nombres de la lista: nada de rutas
                return fichero
        return None

    def _auditar(self, request, descriptor):
        from auditoria.models import AccionAuditoria
        from auditoria.servicios import registrar
        registrar(usuario=request.user, accion=AccionAuditoria.COPIA_BASE,
                  modulo='soporte', descriptor=descriptor)

    def changelist_view(self, request, extra_context=None):
        if not self._puede(request):
            raise Http404
        from core import copia_base
        copia_base.borrar_antiguas()
        errores = copia_base.errores()
        contexto = {
            **self.admin_site.each_context(request),
            'title': 'Copia de la base de datos',
            'opts': self.model._meta,
            'copias': [{'nombre': f.name, 'mb': round(f.stat().st_size / 1048576, 1)}
                       for f in copia_base.copias()],
            'preparando': bool(copia_base.en_preparacion()),
            'error': errores[0].read_text(encoding='utf-8', errors='replace') if errores else '',
            'sin_programa': not copia_base.programa(),
            'horas': copia_base.HORAS_QUE_SE_GUARDAN,
        }
        return TemplateResponse(request, 'admin/soporte/copia_base.html', contexto)

    def preparar(self, request):
        from django.contrib import messages
        from django.shortcuts import redirect
        from core import copia_base
        if not self._puede(request):
            raise Http404
        if request.method == 'POST':
            try:
                nombre = copia_base.preparar()
            except (RuntimeError, OSError) as exc:
                messages.error(request, str(exc))
            else:
                self._auditar(request, f'Preparó una copia completa de la base de datos ({nombre}).')
                messages.success(request, 'Se está preparando la copia. La página se actualiza sola '
                                          'y aparecerá en la lista al terminar.')
        return redirect('admin:soporte_copiabasedatos_changelist')

    def descargar(self, request, nombre):
        if not self._puede(request):
            raise Http404
        fichero = self._fichero(nombre)
        if fichero is None:
            raise Http404
        self._auditar(request, f'Descargó la copia completa de la base de datos ({nombre}).')
        return FileResponse(open(fichero, 'rb'), as_attachment=True, filename=fichero.name,
                            content_type='application/octet-stream')


from .models import ActualizacionOrbith  # noqa: E402

#: Lo que la página enseña del registro del ensayo en marcha (el final).
MAXIMO_REGISTRO_EN_PANTALLA = 60_000


@admin.register(ActualizacionOrbith)
class ActualizacionOrbithAdmin(RegistroErroresAdmin):
    """Diagnóstico del servidor y ENSAYO de actualización (18-11-2026). No toca el
    Orbith en uso. Mismos permisos que el Registro de errores (solo el Administrador);
    subir un paquete y lanzar un ensayo quedan en Auditoría."""

    def get_urls(self):
        vista = self.admin_site.admin_view
        return [
            path('diagnostico/', vista(self.descargar_diagnostico), name='soporte_actualizacion_diagnostico'),
            path('subir/', vista(self.subir), name='soporte_actualizacion_subir'),
            path('ensayar/', vista(self.ensayar), name='soporte_actualizacion_ensayar'),
            # Actualizar de verdad (16-12-2026, 3.12.0): ver core/actualizacion_real.py.
            path('preparar/', vista(self.preparar), name='soporte_actualizacion_preparar'),
            path('programar/', vista(self.programar), name='soporte_actualizacion_programar'),
            path('cancelar/', vista(self.cancelar), name='soporte_actualizacion_cancelar'),
            path('estado/', vista(self.estado), name='soporte_actualizacion_estado'),
            path('registro/<str:nombre>/', vista(self.descargar_registro), name='soporte_actualizacion_registro'),
        ] + admin.ModelAdmin.get_urls(self)

    def _auditar(self, request, descriptor):
        from auditoria.models import AccionAuditoria
        from auditoria.servicios import registrar
        registrar(usuario=request.user, accion=AccionAuditoria.ACTUALIZACION,
                  modulo='soporte', descriptor=descriptor[:200])

    def _registro(self, nombre):
        from core import actualizacion
        return next((f for f in actualizacion.lista_de_registros() if f.name == nombre), None)

    def changelist_view(self, request, extra_context=None):
        if not self._puede(request):
            raise Http404
        from core import actualizacion
        actualizacion.borrar_antiguos()
        en_curso = actualizacion.ensayo_en_curso()
        registros = actualizacion.lista_de_registros()
        elegido = self._registro(request.GET.get('registro', '')) or (
            self._registro(en_curso) if en_curso else (registros[0] if registros else None))
        texto = ''
        if elegido:
            datos = elegido.read_bytes()
            texto = datos[-MAXIMO_REGISTRO_EN_PANTALLA:].decode('utf-8', errors='replace')
        from core import actualizacion_real
        from core.changelog import ORBITH_VERSION
        real = actualizacion_real.comprobar_tras_reinicio()
        if not request.GET.get('registro') and real.get('registro') and self._registro(real['registro']):
            elegido = self._registro(real['registro'])
        if elegido:
            datos = elegido.read_bytes()
            texto = datos[-MAXIMO_REGISTRO_EN_PANTALLA:].decode('utf-8', errors='replace')
        contexto = {
            **self.admin_site.each_context(request),
            'title': 'Actualizar Orbith',
            'version_en_uso': ORBITH_VERSION,
            'real': real,
            'texto_fase': actualizacion_real.TEXTO_FASE.get(real.get('fase'), ''),
            'en_marcha': real.get('fase') in actualizacion_real.EN_MARCHA,
            'opts': self.model._meta,
            'diagnostico': actualizacion.diagnostico() if request.GET.get('diagnostico') else '',
            'paquetes': [{'nombre': f.name, 'mb': round(f.stat().st_size / 1048576, 1)}
                         for f in actualizacion.paquetes_subidos()],
            'registros': [f.name for f in registros],
            'elegido': elegido.name if elegido else '',
            'texto_registro': texto,
            'en_curso': en_curso,
            'tamano_trozo': actualizacion.TAMANO_TROZO,
            'dias': actualizacion.DIAS_QUE_SE_GUARDAN,
        }
        return TemplateResponse(request, 'admin/soporte/actualizacion.html', contexto)

    def descargar_diagnostico(self, request):
        from django.http import HttpResponse
        from django.utils import timezone
        from core import actualizacion
        if not self._puede(request):
            raise Http404
        respuesta = HttpResponse(actualizacion.diagnostico(), content_type='text/plain; charset=utf-8')
        respuesta['Content-Disposition'] = 'attachment; filename="diagnostico-%s.txt"' % (
            timezone.localtime().strftime('%Y-%m-%d_%H%M'))
        return respuesta

    def subir(self, request):
        from django.http import JsonResponse
        from core import actualizacion
        if not self._puede(request) or request.method != 'POST':
            raise Http404
        trozo = request.FILES.get('trozo')
        try:
            indice, total = int(request.POST.get('indice', -1)), int(request.POST.get('total', 0))
            if trozo is None or trozo.size > actualizacion.TAMANO_TROZO:
                raise actualizacion.ErrorDeActualizacion('Trozo no válido. Vuelva a empezar la subida.')
            final = actualizacion.recibir_trozo(request.POST.get('nombre', ''), indice, total, trozo.read())
        except (ValueError, actualizacion.ErrorDeActualizacion) as exc:
            return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
        if final is not None:
            self._auditar(request, 'Subió el paquete %s (%.1f MB) para ensayar la actualización.'
                          % (final.name, final.stat().st_size / 1048576))
        return JsonResponse({'ok': True, 'terminado': final is not None})

    def ensayar(self, request):
        from django.contrib import messages
        from django.shortcuts import redirect
        from core import actualizacion
        if not self._puede(request):
            raise Http404
        if request.method == 'POST':
            paquete = next((f for f in actualizacion.paquetes_subidos()
                            if f.name == request.POST.get('paquete')), None)
            try:
                if paquete is None:
                    raise actualizacion.ErrorDeActualizacion('Elija uno de los paquetes subidos.')
                nombre = actualizacion.lanzar_ensayo(paquete)
            except (actualizacion.ErrorDeActualizacion, OSError) as exc:
                messages.error(request, str(exc))
            else:
                self._auditar(request, 'Lanzó el ensayo de actualización con %s.' % paquete.name)
                messages.success(request, 'Ensayo en marcha. La página se actualiza sola; no hace falta '
                                          'quedarse en ella.')
                return redirect('%s?registro=%s' % (
                    reverse('admin:soporte_actualizacionorbith_changelist'), nombre))
        return redirect('admin:soporte_actualizacionorbith_changelist')

    def _volver(self):
        from django.shortcuts import redirect
        return redirect('admin:soporte_actualizacionorbith_changelist')

    def preparar(self, request):
        from django.contrib import messages
        from core import actualizacion, actualizacion_real
        if not self._puede(request) or request.method != 'POST':
            raise Http404
        paquete = next((f for f in actualizacion.paquetes_subidos() if f.name == request.POST.get('paquete')), None)
        try:
            if paquete is None:
                raise actualizacion.ErrorDeActualizacion('Elija uno de los paquetes subidos.')
            actualizacion_real.lanzar_preparacion(paquete, request.user.username)
        except (actualizacion.ErrorDeActualizacion, OSError) as exc:
            messages.error(request, str(exc))
        else:
            self._auditar(request, 'Preparó la actualización de Orbith con %s.' % paquete.name)
            messages.success(request, 'Preparando la versión nueva. Orbith sigue funcionando; esta página '
                                      'se actualiza sola.')
        return self._volver()

    def programar(self, request):
        from django.contrib import messages
        from django.utils import timezone
        from core import actualizacion, actualizacion_real
        if not self._puede(request) or request.method != 'POST':
            raise Http404
        ahora = request.POST.get('cuando') == 'ahora'
        try:
            hora = actualizacion_real.programar(ahora, request.user.username)
        except (actualizacion.ErrorDeActualizacion, ValueError, OSError) as exc:
            messages.error(request, str(exc))
        else:
            version = actualizacion_real.leer_estado().get('version')
            self._auditar(request, 'Actualizó Orbith a la %s (%s).'
                          % (version, 'ahora' if ahora else 'con aviso de 5 minutos'))
            messages.success(request, 'Orbith se actualizará a las %s. No cierre esta página si quiere '
                                      'seguirlo; si la cierra, la actualización sigue igual.'
                             % timezone.localtime(hora).strftime('%H:%M'))
        return self._volver()

    def cancelar(self, request):
        from django.contrib import messages
        from core import actualizacion, actualizacion_real
        if not self._puede(request) or request.method != 'POST':
            raise Http404
        try:
            actualizacion_real.cancelar()
        except actualizacion.ErrorDeActualizacion as exc:
            messages.error(request, str(exc))
        else:
            self._auditar(request, 'Canceló la actualización de Orbith antes de empezar.')
            messages.success(request, 'Actualización cancelada: no se tocó nada y se quitó el aviso a los usuarios.')
        return self._volver()

    def estado(self, request):
        """Lo que la página consulta mientras dura la actualización (solo el Administrador
        que la está mirando): fase, versión en uso y el final del registro."""
        import time

        from django.http import JsonResponse
        from core import actualizacion_real
        from core.changelog import ORBITH_VERSION
        if not self._puede(request):
            raise Http404
        real = actualizacion_real.comprobar_tras_reinicio()
        registro = self._registro(real.get('registro', '')) if real.get('registro') else None
        texto = registro.read_bytes()[-MAXIMO_REGISTRO_EN_PANTALLA:].decode('utf-8', 'replace') if registro else ''
        restan = max(0, int(real.get('hora_corte', 0) - time.time())) if real.get('fase') == 'programada' else 0
        return JsonResponse({'fase': real.get('fase', ''), 'texto_fase': actualizacion_real.TEXTO_FASE.get(real.get('fase'), ''),
                             'version_en_uso': ORBITH_VERSION, 'version': real.get('version'),
                             'mensaje': real.get('mensaje', ''), 'segundos': restan, 'registro': texto})

    def descargar_registro(self, request, nombre):
        if not self._puede(request):
            raise Http404
        fichero = self._registro(nombre)
        if fichero is None:
            raise Http404
        return FileResponse(open(fichero, 'rb'), as_attachment=True, filename=fichero.name,
                            content_type='text/plain; charset=utf-8')


from .models import DiagnosticoServidor  # noqa: E402


@admin.register(DiagnosticoServidor)
class DiagnosticoServidorAdmin(RegistroErroresAdmin):
    """Dónde guarda Orbith los ficheros subidos, si existen y quién los sirve.
    Mismos permisos que el Registro de errores: solo el Administrador."""

    def get_urls(self):
        return admin.ModelAdmin.get_urls(self)

    def changelist_view(self, request, extra_context=None):
        if not self._puede(request):
            raise Http404
        from core import diagnostico
        contexto = {
            **self.admin_site.each_context(request),
            'title': 'Diagnóstico del servidor',
            'opts': self.model._meta,
            'd': diagnostico.datos(),
            'url_prueba': diagnostico.escribir_fichero_de_prueba(),
        }
        return TemplateResponse(request, 'admin/soporte/diagnostico.html', contexto)
