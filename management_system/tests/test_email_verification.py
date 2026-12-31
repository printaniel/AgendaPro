import re
from datetime import time, timedelta
from unittest.mock import patch

import pytest
from django.contrib.admin.sites import site
from django.core.cache import cache
from django.test import RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone

from management_system.models import Appointment, User, WorkTimeSlot
from management_system.services import email_services
from management_system.services.email_services import (
    EMAIL_VERIFICATION_SALT,
    EmailSendError,
    generate_email_verification_token,
)
from management_system.tests.factories import (
    CustomerFactory,
    ProfessionalFactory,
)
from django.core import signing


WEEKDAYS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]

REGISTRATION_DATA = {
    "username": "newuser",
    "password": "hesoyamgewsgfafas",
    "email": "newuser@example.com",
}


@pytest.fixture(autouse=True)
def clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


def extract_verification_token(message):
    return re.search(r"/api/auth/verify-email/([^/\s]+)/", message.body).group(1)


def future_midday(days_ahead=1, hour=10):
    return (timezone.localtime() + timedelta(days=days_ahead)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )


def create_workday(professional, moment):
    local = timezone.localtime(moment)
    return WorkTimeSlot.objects.create(
        professional=professional,
        day=WEEKDAYS[local.weekday()],
        start_time=time(9, 0),
        end_time=time(17, 0),
    )


@pytest.mark.django_db
class TestEmailVerificationRegistration:
    @pytest.mark.parametrize(
        "url_name, role",
        [
            ("customer_create", "customer"),
            ("professional_create", "professional"),
        ],
    )
    def test_registration_sends_verification_email(
        self, api_client, mailoutbox, url_name, role
    ):
        response = api_client.post(reverse(url_name), data=REGISTRATION_DATA)

        assert response.status_code == 201
        user = User.objects.get(username="newuser")
        assert user.role == role
        assert user.email_verified is False
        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == ["newuser@example.com"]
        assert (
            "/api/auth/verify-email/" in mailoutbox[0].body
        )
        assert "http://localhost:8000" in mailoutbox[0].body

    @pytest.mark.parametrize(
        "url_name, role",
        [
            ("customer_create", "customer"),
            ("professional_create", "professional"),
        ],
    )
    def test_registration_succeeds_when_email_fails(
        self, api_client, mailoutbox, url_name, role
    ):
        with patch(
            "management_system.services.email_services.send_email",
            side_effect=EmailSendError("boom"),
        ):
            response = api_client.post(reverse(url_name), data=REGISTRATION_DATA)

        assert response.status_code == 201
        assert User.objects.filter(username="newuser", role=role).exists()
        assert mailoutbox == []

    def test_registration_uses_backend_base_url(self, api_client, mailoutbox):
        with override_settings(BACKEND_BASE_URL="https://api.example.com/"):
            response = api_client.post(
                reverse("customer_create"), data=REGISTRATION_DATA
            )

        assert response.status_code == 201
        assert "https://api.example.com/api/auth/verify-email/" in mailoutbox[0].body

    def test_duplicate_email_same_role_is_rejected_case_insensitively(
        self, api_client
    ):
        CustomerFactory(email="taken@example.com")

        response = api_client.post(
            reverse("customer_create"),
            data={**REGISTRATION_DATA, "email": "TAKEN@example.com"},
        )

        assert response.status_code == 400
        assert "email" in response.data["error"]

    def test_same_email_allowed_for_different_roles(self, api_client, mailoutbox):
        CustomerFactory(email="shared@example.com")

        response = api_client.post(
            reverse("professional_create"),
            data={
                **REGISTRATION_DATA,
                "username": "pro",
                "email": "shared@example.com",
            },
        )

        assert response.status_code == 201
        assert User.objects.filter(email__iexact="shared@example.com").count() == 2


@pytest.mark.django_db
class TestVerifyEmailEndpoint:
    def test_valid_token_verifies_user(self, api_client, mailoutbox):
        user = CustomerFactory(email_verified=False)
        token = generate_email_verification_token(user)

        response = api_client.get(reverse("verify_email", args=[token]))

        assert response.status_code == 200
        user.refresh_from_db()
        assert user.email_verified is True

    def test_already_verified_user_gets_200(self, api_client):
        user = CustomerFactory(email_verified=True)
        token = generate_email_verification_token(user)

        response = api_client.get(reverse("verify_email", args=[token]))

        assert response.status_code == 200
        user.refresh_from_db()
        assert user.email_verified is True

    def test_altered_token_returns_400(self, api_client):
        user = CustomerFactory(email_verified=False)
        token = generate_email_verification_token(user)
        altered = token[:-1] + ("a" if token[-1] != "a" else "b")

        response = api_client.get(reverse("verify_email", args=[altered]))

        assert response.status_code == 400
        user.refresh_from_db()
        assert user.email_verified is False

    def test_expired_token_returns_400(self, api_client):
        user = CustomerFactory(email_verified=False)
        token = generate_email_verification_token(user)

        with patch(
            "django.core.signing.time.time",
            return_value=timezone.now().timestamp() + 3600,
        ):
            response = api_client.get(reverse("verify_email", args=[token]))

        assert response.status_code == 400
        user.refresh_from_db()
        assert user.email_verified is False

    def test_token_with_previous_email_returns_400(self, api_client):
        user = CustomerFactory(email_verified=False)
        token = generate_email_verification_token(user)
        user.email = "changed@example.com"
        user.save(update_fields=["email"])

        response = api_client.get(reverse("verify_email", args=[token]))

        assert response.status_code == 400
        user.refresh_from_db()
        assert user.email_verified is False

    def test_inactive_user_token_returns_400(self, api_client):
        user = CustomerFactory(email_verified=False)
        token = generate_email_verification_token(user)
        user.is_active = False
        user.save(update_fields=["is_active"])

        response = api_client.get(reverse("verify_email", args=[token]))

        assert response.status_code == 400
        user.refresh_from_db()
        assert user.email_verified is False

    def test_token_is_only_valid_for_its_own_account(self, api_client):
        customer = CustomerFactory(email_verified=False)
        professional = ProfessionalFactory(
            email=CustomerFactory(email_verified=False).email,
            email_verified=False,
        )
        token = generate_email_verification_token(customer)

        response = api_client.get(reverse("verify_email", args=[token]))

        assert response.status_code == 200
        customer.refresh_from_db()
        professional.refresh_from_db()
        assert customer.email_verified is True
        assert professional.email_verified is False


@pytest.mark.django_db
class TestBookingPermission:
    def _appointment_payload(self, professional, customer, service):
        return {
            "professional": professional.id,
            "customer": customer.id,
            "service": service.id,
            "start_at": future_midday(),
        }

    def test_unverified_customer_cannot_book(
        self, customer_client, customer, professional, professionalservice, service
    ):
        customer.email_verified = False
        customer.save(update_fields=["email_verified"])
        start = future_midday()
        create_workday(professional, start)

        response = customer_client.post(
            reverse("appointment_create"),
            data=self._appointment_payload(professional, customer, service),
        )

        assert response.status_code == 403
        assert Appointment.objects.count() == 0

    def test_verified_customer_can_book(
        self, customer_client, customer, professional, professionalservice, service
    ):
        start = future_midday()
        create_workday(professional, start)

        response = customer_client.post(
            reverse("appointment_create"),
            data=self._appointment_payload(professional, customer, service),
        )

        assert response.status_code == 201
        assert Appointment.objects.count() == 1

    def test_unverified_professional_can_book(
        self,
        professional_client,
        customer,
        professional,
        professionalservice,
        service,
    ):
        professional.email_verified = False
        professional.save(update_fields=["email_verified"])
        start = future_midday()
        create_workday(professional, start)

        response = professional_client.post(
            reverse("appointment_create"),
            data=self._appointment_payload(professional, customer, service),
        )

        assert response.status_code == 201
        assert Appointment.objects.count() == 1


@pytest.mark.django_db
class TestEmailChange:
    def test_customer_email_change_unverifies_and_sends_email(
        self, customer_client, customer, mailoutbox
    ):
        customer.email_verified = True
        customer.save(update_fields=["email_verified"])
        old_token = generate_email_verification_token(customer)

        response = customer_client.patch(
            reverse("customer_update", args=[customer.id]),
            data={"email": "new.customer@example.com"},
        )

        assert response.status_code == 200
        customer.refresh_from_db()
        assert customer.email == "new.customer@example.com"
        assert customer.email_verified is False
        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == ["new.customer@example.com"]

        new_token = extract_verification_token(mailoutbox[0])
        verify_response = customer_client.get(
            reverse("verify_email", args=[new_token])
        )
        assert verify_response.status_code == 200
        customer.refresh_from_db()
        assert customer.email_verified is True

        old_response = customer_client.get(reverse("verify_email", args=[old_token]))
        assert old_response.status_code == 400

    def test_professional_email_change_unverifies_and_sends_email(
        self, professional_client, professional, mailoutbox
    ):
        response = professional_client.patch(
            reverse("professional_update", args=[professional.id]),
            data={"email": "new.professional@example.com"},
        )

        assert response.status_code == 200
        professional.refresh_from_db()
        assert professional.email_verified is False
        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == ["new.professional@example.com"]

    def test_same_email_different_case_keeps_verification_and_sends_nothing(
        self, customer_client, customer, mailoutbox
    ):
        customer.email_verified = True
        customer.save(update_fields=["email_verified"])

        response = customer_client.patch(
            reverse("customer_update", args=[customer.id]),
            data={"email": customer.email.upper()},
        )

        assert response.status_code == 200
        customer.refresh_from_db()
        assert customer.email_verified is True
        assert mailoutbox == []

    def test_email_change_survives_send_failure(
        self, customer_client, customer, mailoutbox
    ):
        with patch(
            "management_system.services.email_services.send_email",
            side_effect=EmailSendError("boom"),
        ):
            response = customer_client.patch(
                reverse("customer_update", args=[customer.id]),
                data={"email": "new.customer@example.com"},
            )

        assert response.status_code == 200
        customer.refresh_from_db()
        assert customer.email == "new.customer@example.com"
        assert customer.email_verified is False
        assert mailoutbox == []

    def test_duplicate_email_on_update_is_rejected(self, customer_client, customer):
        CustomerFactory(email="taken@example.com")

        response = customer_client.patch(
            reverse("customer_update", args=[customer.id]),
            data={"email": "TAKEN@example.com"},
        )

        assert response.status_code == 400
        customer.refresh_from_db()
        assert customer.email != "TAKEN@example.com"

    def test_same_email_of_another_role_is_allowed_on_update(
        self, customer_client, customer
    ):
        ProfessionalFactory(email="shared@example.com")

        response = customer_client.patch(
            reverse("customer_update", args=[customer.id]),
            data={"email": "shared@example.com"},
        )

        assert response.status_code == 200

    def test_admin_email_change_unverifies_and_sends_email(self, mailoutbox):
        user = CustomerFactory(email_verified=True)
        admin_instance = site._registry[User]
        user.email = "admin.changed@example.com"

        admin_instance.save_model(
            RequestFactory().post("/"),
            user,
            form=None,
            change=True,
        )

        user.refresh_from_db()
        assert user.email == "admin.changed@example.com"
        assert user.email_verified is False
        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == ["admin.changed@example.com"]
        assert "email_verified" in admin_instance.readonly_fields


@pytest.mark.django_db
class TestResendVerification:
    def test_resend_sends_new_link(self, user_client_maker, mailoutbox):
        user = CustomerFactory(email_verified=False)
        client = user_client_maker(user)

        response = client.post(reverse("resend_verification"))

        assert response.status_code == 204
        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == [user.email]
        token = extract_verification_token(mailoutbox[0])
        assert client.get(reverse("verify_email", args=[token])).status_code == 200

    def test_resend_is_throttled_per_user(self, user_client_maker, mailoutbox):
        user = CustomerFactory(email_verified=False)
        client = user_client_maker(user)

        first = client.post(reverse("resend_verification"))
        second = client.post(reverse("resend_verification"))

        assert first.status_code == 204
        assert second.status_code == 429
        assert len(mailoutbox) == 1

    def test_resend_does_nothing_if_already_verified(
        self, customer_client, mailoutbox
    ):
        response = customer_client.post(reverse("resend_verification"))

        assert response.status_code == 204
        assert mailoutbox == []

    def test_resend_requires_authentication(self, api_client):
        response = api_client.post(reverse("resend_verification"))

        assert response.status_code == 401

    def test_token_expires_after_configured_timeout(self, api_client):
        user = CustomerFactory(email_verified=False)
        token = signing.dumps(
            {"uid": user.pk, "email": user.email},
            salt=EMAIL_VERIFICATION_SALT,
        )
        with override_settings(EMAIL_VERIFICATION_TIMEOUT=-1):
            response = api_client.get(reverse("verify_email", args=[token]))

        assert response.status_code == 400
