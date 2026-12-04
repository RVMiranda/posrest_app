from django.conf import settings
from django.db import models
from django.db.models.lookups import Exact

from .contracts import AUDIT_ACTIONS


class AuditEvent(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        verbose_name="actor",
    )
    action = models.CharField("acción", max_length=64)
    entity_type = models.CharField("tipo de entidad", max_length=32)
    entity_id = models.BigIntegerField("identificador de entidad")
    order_id = models.BigIntegerField("orden", null=True, blank=True)
    previous_state = models.CharField("estado anterior", max_length=32, null=True, blank=True)
    new_state = models.CharField("estado nuevo", max_length=32, null=True, blank=True)
    reason_code = models.CharField("motivo", max_length=64, null=True, blank=True)
    metadata = models.JSONField("datos", default=dict, blank=True)
    occurred_at = models.DateTimeField("instante de la operación")

    class Meta:
        verbose_name = "evento de auditoría"
        verbose_name_plural = "eventos de auditoría"
        default_permissions = ()
        permissions = [("view_audit_log", "Puede consultar el registro de auditoría")]
        ordering = ("-occurred_at", "-id")
        indexes = [
            models.Index(fields=["-occurred_at", "-id"], name="audit_event_time_idx"),
            models.Index(fields=["order_id", "-occurred_at", "-id"], name="audit_event_order_time_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(entity_id__gt=0),
                name="audit_event_positive_entity",
            ),
            models.CheckConstraint(
                condition=models.Q(order_id__isnull=True) | models.Q(order_id__gt=0),
                name="audit_event_positive_order",
            ),
            models.CheckConstraint(
                condition=Exact(
                    models.Func("metadata", function="jsonb_typeof", output_field=models.CharField()),
                    models.Value("object"),
                ),
                name="audit_event_metadata_object",
            ),
        ]

    @property
    def action_label(self) -> str:
        definition = AUDIT_ACTIONS.get(self.action)
        return definition.label if definition else self.action

    @property
    def reason_label(self) -> str:
        if not self.reason_code:
            return ""
        definition = AUDIT_ACTIONS.get(self.action)
        return definition.reasons.get(self.reason_code, self.reason_code) if definition else self.reason_code
