from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.services import sync_role_groups_and_permissions


class Command(BaseCommand):
    help = "Crea o sincroniza los grupos y permisos base de roles de POSRest."

    def handle(self, *args, **options):
        try:
            groups = sync_role_groups_and_permissions()
        except ImproperlyConfigured as exc:
            raise CommandError(str(exc)) from exc
        names = ", ".join(group.name for group in groups.values())
        self.stdout.write(self.style.SUCCESS(f"Grupos de roles sincronizados: {names}"))
