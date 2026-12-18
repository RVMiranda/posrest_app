from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        ("orders", "0004_payment_cash_tendered"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(state_operations=[
            migrations.CreateModel(
                name="OperatorPinAttempt",
                fields=[
                    ("actor", models.OneToOneField(
                        to="accounts.user", on_delete=models.CASCADE, primary_key=True, serialize=False,
                    )),
                    ("failures", models.PositiveSmallIntegerField(default=0)),
                    ("window_started_at", models.DateTimeField()),
                ],
                options={"db_table": "orders_operatorpinattempt", "default_permissions": ()},
            ),
        ]),
    ]
