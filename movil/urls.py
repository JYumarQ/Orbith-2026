from django.urls import path

from . import vistas_anexos, vistas_cierres, vistas_plantilla, views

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
    path('lista/<slug:clave>/', views.lista, name='lista'),
    path('buscar/', views.buscar, name='buscar'),
    path('ficha/<int:aspirante_id>/', views.ficha, name='ficha'),
    path('perfil/', views.perfil, name='perfil'),
]
