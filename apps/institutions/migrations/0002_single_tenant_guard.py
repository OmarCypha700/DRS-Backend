"""Runs before any institution data is removed (every single-tenant migration
depends on this one). Refuses to continue if converting this database to a
single-institution deployment would mix institutions' data or break payments.
"""

from django.conf import settings
from django.db import migrations


def check_single_tenant(*, institution_count, stored_paystack_currencies, paystack_secret_key, paystack_currency):
    if institution_count > 1:
        raise RuntimeError(
            f"This database contains {institution_count} institutions. Removing multi-tenancy would merge their "
            "applicants, applications and payments into one deployment. Move each institution into its own "
            "database first, then run migrate again."
        )
    if stored_paystack_currencies and not paystack_secret_key:
        raise RuntimeError(
            "This database stores a Paystack configuration, which this migration deletes. Set PAYSTACK_SECRET_KEY "
            "in this deployment's .env first, or payments will stop working. Rotate the key in the Paystack "
            "dashboard as well: it has been stored in plaintext in the database and in any backups of it."
        )
    for currency in stored_paystack_currencies:
        if currency != paystack_currency:
            raise RuntimeError(
                f"The stored Paystack configuration charges in {currency}, but PAYSTACK_CURRENCY is "
                f"{paystack_currency}. Set PAYSTACK_CURRENCY={currency} in .env (or confirm the change) first."
            )


def guard(apps, schema_editor):
    Institution = apps.get_model("institutions", "Institution")
    PaystackConfig = apps.get_model("payments", "PaystackConfig")
    check_single_tenant(
        institution_count=Institution.objects.count(),
        stored_paystack_currencies=list(PaystackConfig.objects.values_list("currency", flat=True)),
        paystack_secret_key=settings.PAYSTACK_SECRET_KEY,
        paystack_currency=settings.PAYSTACK_CURRENCY,
    )


class Migration(migrations.Migration):
    dependencies = [
        ("institutions", "0001_initial"),
        ("payments", "0002_alter_payment_application"),
    ]

    operations = [migrations.RunPython(guard, migrations.RunPython.noop)]
