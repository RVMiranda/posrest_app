from django.core.management.base import BaseCommand

from apps.accounts.services import sync_role_groups_and_permissions


class Command(BaseCommand):
    help = "Crea o sincroniza los grupos y permisos base de roles de POSRest."

    def handle(self, *args, **options):
        groups = sync_role_groups_and_permissions()
        names = ", ".join(group.name for group in groups.values())
        self.stdout.write(self.style.SUCCESS(f"Grupos de roles sincronizados: {names}"))
