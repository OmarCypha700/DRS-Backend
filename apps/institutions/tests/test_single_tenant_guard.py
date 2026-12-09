"""The guard migration runs before any institution data is dropped. These
tests pin down exactly when it must refuse to migrate."""

import importlib

import pytest

guard = importlib.import_module("apps.institutions.migrations.0002_single_tenant_guard")

SAFE = {
    "institution_count": 1,
    "stored_paystack_currencies": ["GHS"],
    "paystack_secret_key": "sk_live_abc",
    "paystack_currency": "GHS",
}


def test_single_institution_with_key_moved_to_env_is_allowed():
    guard.check_single_tenant(**SAFE)


def test_empty_database_is_allowed():
    guard.check_single_tenant(
        institution_count=0, stored_paystack_currencies=[], paystack_secret_key="", paystack_currency="GHS"
    )


def test_refuses_to_merge_several_institutions_into_one_deployment():
    with pytest.raises(RuntimeError, match="contains 2 institutions"):
        guard.check_single_tenant(**{**SAFE, "institution_count": 2})


def test_refuses_to_drop_stored_paystack_config_before_key_is_in_env():
    with pytest.raises(RuntimeError, match="Set PAYSTACK_SECRET_KEY"):
        guard.check_single_tenant(**{**SAFE, "paystack_secret_key": ""})


def test_refuses_to_silently_change_the_charged_currency():
    with pytest.raises(RuntimeError, match="charges in GHS, but PAYSTACK_CURRENCY is NGN"):
        guard.check_single_tenant(**{**SAFE, "paystack_currency": "NGN"})


def test_no_stored_config_needs_no_key():
    guard.check_single_tenant(**{**SAFE, "stored_paystack_currencies": [], "paystack_secret_key": ""})
