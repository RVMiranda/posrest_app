# Verificación del flujo de Servicio para la demostración

16 de diciembre de 2026, rama `fix/service-demo-flow` desde `develop` (`877bb42`). [Plan del ajuste](../../plans/fase-4/fix-orders-demo-flow.md).

| Verificación | Resultado |
| --- | --- |
| `manage.py test --noinput` con `config.settings.test` | 103 pruebas en PostgreSQL 17.12. Se comprueban la redirección del mesero, los importes, la mesa libre tras liquidar y el acceso a comandas de la fecha operativa, incluido el límite de medianoche y el alcance por mesero. |
| `ruff check .`, `manage.py check`, `makemigrations --check --dry-run`, `node --check` y `git diff --check` | Comprobaciones realizadas. El ajuste no requiere migraciones. |
| Playwright con Edge | A 1600 px se comprobó el ingreso directo a Servicio, las acciones agrupadas, el cálculo por productos y partes iguales, el saldo prellenado y la mesa libre al liquidar. El aviso desapareció a los cinco segundos. |
| Impresión y pantalla estrecha | Se simuló el evento de cierre del diálogo de impresión y se verificó el retorno a Mesas. A 390 px se abrió la comanda histórica de una mesa libre sin desbordamiento horizontal. Los orígenes externos estuvieron bloqueados. |

La prueba en Edge cubre la navegación después del diálogo. Sigue pendiente la impresión física en el equipo del local.
