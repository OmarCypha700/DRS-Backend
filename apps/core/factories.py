from decimal import Decimal

import factory

from apps.accounts.models import ApplicantProfile, RegistryOfficerProfile, User, UserRole
from apps.applications.constants import ApplicationStatus, DeliveryMethod, PaymentStatus
from apps.applications.models import Application, ApplicationItem
from apps.documents.models import DocumentType
from apps.payments.models import Payment

DEFAULT_PASSWORD = "Str0ng-test-passw0rd!"


class _UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    email = factory.Sequence(lambda n: f"user{n}@example.test")
    first_name = "Test"
    last_name = factory.Sequence(lambda n: f"User{n}")
    phone = "0240000000"
    password = DEFAULT_PASSWORD

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        # create_user hashes the password, so login tests can authenticate
        # with DEFAULT_PASSWORD.
        return cls._get_manager(model_class).create_user(*args, **kwargs)


class ApplicantProfileFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ApplicantProfile

    index_number = factory.Sequence(lambda n: f"IDX{n:05d}")
    program = "BSc Computer Science"
    year_started = 2018
    year_completed = 2022
    address = "1 Test Street"


class RegistryOfficerProfileFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = RegistryOfficerProfile

    employee_id = factory.Sequence(lambda n: f"EMP{n:05d}")
    department = "Registry"


class ApplicantUserFactory(_UserFactory):
    role = UserRole.APPLICANT
    profile = factory.RelatedFactory(ApplicantProfileFactory, factory_related_name="user")


class RegistryOfficerUserFactory(_UserFactory):
    role = UserRole.REGISTRY_OFFICER
    profile = factory.RelatedFactory(RegistryOfficerProfileFactory, factory_related_name="user")


class DocumentTypeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = DocumentType

    name = factory.Sequence(lambda n: f"Document {n}")
    code = factory.Sequence(lambda n: f"doc-{n}")
    price = Decimal("50.00")


class ApplicationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Application

    applicant = factory.SubFactory(ApplicantUserFactory)
    application_number = factory.Sequence(lambda n: f"FACTORY-2000-{n:06d}")
    delivery_method = DeliveryMethod.EMAIL
    status = ApplicationStatus.DRAFT
    total_amount = Decimal("0.00")
    subject_full_name = "Test Subject"
    subject_index_number = "IDX00000"
    subject_program = "BSc Computer Science"
    subject_year_started = 2018
    subject_year_completed = 2022
    subject_phone = "0240000000"
    subject_address = "1 Test Street"


class ApplicationItemFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ApplicationItem

    application = factory.SubFactory(ApplicationFactory)
    document_type = factory.SubFactory(DocumentTypeFactory)
    price = factory.LazyAttribute(lambda o: o.document_type.price)
    quantity = 1


class PaymentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Payment

    application = factory.SubFactory(ApplicationFactory)
    amount = factory.LazyAttribute(lambda o: o.application.total_amount)
    currency = "GHS"
    status = PaymentStatus.PENDING
    reference = factory.Sequence(lambda n: f"PAY-TEST{n:012d}")
