from django.apps import AppConfig


class NotificacionesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'notificaciones'

    def ready(self):
        """Conecta el receptor que avisa a los administradores de una crítica nueva.

        Es `notificaciones` quien se engancha a la señal de `subsanacion`, no al
        revés: Subsanación no importa `notificaciones` ni sabe que este receptor
        existe, así que puede desconectarse sin tocar nada allí.
        """
        from django.db.models.signals import post_delete

        from subsanacion.signals import analisis_finalizado, hallazgo_revisado

        from .receptores import (avisar_criticas_nuevas, borrar_avisos_del_contrato,
                                 resolver_avisos_al_corregir)

        analisis_finalizado.connect(avisar_criticas_nuevas, dispatch_uid='notificaciones_avisar_criticas')
        # Hallazgo corregido -> sus avisos se resuelven para todos (15-12-2026).
        hallazgo_revisado.connect(resolver_avisos_al_corregir,
                                  dispatch_uid='notificaciones_resolver_al_corregir')
        # Los avisos de un contrato que causa baja se van con él (ver el receptor).
        post_delete.connect(borrar_avisos_del_contrato, sender='contratos.CAlta',
                            dispatch_uid='notificaciones_borrar_avisos_del_contrato')
