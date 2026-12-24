"""La hoja «Descargar» de cada pantalla (`movil/partials/hoja_bajar.html`)."""

from django.urls import reverse

from .armazon import consulta_de


def hoja(nombre, *formatos, personales=True, nota='', clave='hoja-bajar'):
    """`formatos`: pares (rótulo, dirección). `personales`: avisa de que el archivo lleva
    datos de personas; ante la duda, se deja puesto. `clave`: el `id` de la hoja, si en la
    pantalla hay varias."""
    return {'nombre': nombre, 'formatos': formatos, 'personales': personales, 'nota': nota, 'clave': clave}


def hoja_de_lista(request, nombre, ruta, *args, personales=True):
    """El Excel de la lista que se está viendo, con sus mismos filtros."""
    direccion, consulta = reverse('movil:' + ruta, args=args), consulta_de(request)
    return hoja(nombre, ('Excel', direccion + ('?' + consulta if consulta else '')), personales=personales)
