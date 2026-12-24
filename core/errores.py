"""Direcciones con datos que no valen (24-12-2026)."""

from django.http import Http404


def numero_de(parametros, nombre):
    """El número de `?nombre=`, o None si no viene. Si no es un número, 404: la dirección
    está mal escrita y antes acababa en un error 500."""
    valor = (parametros.get(nombre) or '').strip()
    if not valor:
        return None
    if not valor.isdecimal():
        raise Http404('%s no válido.' % nombre)
    return int(valor)
