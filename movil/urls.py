from django.urls import path

from . import (descargas, vistas_anexos, vistas_cierres, vistas_contrato, vistas_informes,
               vistas_plantilla, views)

app_name = 'movil'

# La sesión del teléfono abre todo lo que esté aquí y nada más (ver middleware.py):
# en esta lista no puede entrar ninguna vista que guarde datos de Recursos Humanos.
urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('entrar/', views.EntrarMovilView.as_view(), name='entrar'),
    path('salir/', views.salir, name='salir'),
    path('unidades/', views.unidades, name='unidades'),
    path('mes/', views.mes, name='mes'),
    path('plantilla/', views.plantilla, name='plantilla'),
    path('plantilla/unidad/<int:pk>/', vistas_plantilla.unidad, name='unidad'),
    path('plantilla/departamento/<int:pk>/', vistas_plantilla.departamento, name='departamento'),
    path('plantilla/cargo/<int:pk>/', vistas_plantilla.cargo, name='cargo'),
    path('resumen/', vistas_plantilla.resumen, name='resumen'),
    path('resumen/cifra/', vistas_plantilla.resumen_cifra, name='resumen_cifra'),
    path('anexos/17/', vistas_anexos.anexo17, name='anexo17'),
    path('anexos/17/<int:pk>/', vistas_anexos.anexo17_unidad, name='anexo17_unidad'),
    path('anexos/17-1/', vistas_anexos.anexo17_1, name='anexo17_1'),
    path('anexos/17-1/<int:pk>/', vistas_anexos.anexo17_1_unidad, name='anexo17_1_unidad'),
    path('anexos/17-2/', vistas_anexos.anexo17_2, name='anexo17_2'),
    path('anexos/17-2/<int:pk>/', vistas_anexos.anexo17_2_unidad, name='anexo17_2_unidad'),
    path('anexos/17-2/<int:pk>/<slug:clave>/', vistas_anexos.anexo17_2_hoja, name='anexo17_2_hoja'),
    path('anexos/cifra/', vistas_anexos.anexo_cifra, name='anexo_cifra'),
    path('cierres/', vistas_cierres.cierres, name='cierres'),
    path('cierres/<int:pk>/', vistas_cierres.cierre, name='cierre'),
    path('cierres/<int:pk>/cifra/', vistas_cierres.cierre_cifra, name='cierre_cifra'),
    path('cierres/<str:clave>/', vistas_cierres.cierre_mes, name='cierre_mes'),
    path('informes/', vistas_informes.informes, name='informes'),
    path('informes/<slug:clave>/', vistas_informes.informe, name='informe'),
    path('informes/<slug:clave>/cifra/', vistas_informes.informe_cifra, name='informe_cifra'),
    path('lista/<slug:clave>/', views.lista, name='lista'),
    path('buscar/', views.buscar, name='buscar'),
    path('ficha/<int:aspirante_id>/', views.ficha, name='ficha'),
    path('contrato/<int:pk>/', vistas_contrato.contrato, name='contrato'),
    path('contrato/<int:pk>/listo/', vistas_contrato.contrato_listo, name='contrato_listo'),
    path('perfil/', views.perfil, name='perfil'),
    path('descargar/lista/<slug:clave>/', descargas.lista, name='bajar_lista'),
    path('descargar/resumen/', descargas.resumen, name='bajar_resumen'),
    path('descargar/resumen/cifra/', descargas.resumen_cifra, name='bajar_resumen_cifra'),
    path('descargar/anexo/cifra/', descargas.anexo_cifra, name='bajar_anexo_cifra'),
    path('descargar/anexo/<slug:clave>/', descargas.anexo, name='bajar_anexo'),
    path('descargar/cierre/<int:pk>/cifra/', descargas.cierre_cifra, name='bajar_cierre_cifra'),
    path('descargar/informe/<slug:clave>/<slug:formato>/', descargas.informe, name='bajar_informe'),
    path('descargar/historico/<int:aspirante_id>/', descargas.historico, name='bajar_historico'),
    path('descargar/movimiento/<int:pk>/', descargas.movimiento, name='bajar_movimiento'),
    path('descargar/contrato/<int:pk>/', descargas.contrato, name='bajar_contrato'),
]
