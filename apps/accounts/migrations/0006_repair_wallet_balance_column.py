from django.db import migrations


def ensure_wallet_balance_column(apps, schema_editor):
    connection = schema_editor.connection
    cursor = connection.cursor()

    if connection.vendor == 'sqlite':
        cursor.execute("PRAGMA table_info(accounts_profile)")
        columns = [row[1] for row in cursor.fetchall()]
        if 'wallet_balance' not in columns:
            cursor.execute(
                "ALTER TABLE accounts_profile "
                "ADD COLUMN wallet_balance decimal NOT NULL DEFAULT 0"
            )
        return

    if connection.vendor == 'postgresql':
        cursor.execute(
            """
            ALTER TABLE accounts_profile
            ADD COLUMN IF NOT EXISTS wallet_balance numeric(12,2) NOT NULL DEFAULT 0
            """
        )


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0005_usersettings'),
    ]

    operations = [
        migrations.RunPython(ensure_wallet_balance_column, migrations.RunPython.noop),
    ]
