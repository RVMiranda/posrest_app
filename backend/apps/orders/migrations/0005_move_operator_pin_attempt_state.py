from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_operator_pin_attempt_state"),
        ("orders", "0004_payment_cash_tendered"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(state_operations=[
            migrations.DeleteModel(name="OperatorPinAttempt"),
        ]),
    ]
