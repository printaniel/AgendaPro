import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import time, timedelta

import pytest
from django.db import connection
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from management_system.api.command_builders import build_create_appointment_command
from management_system.domain.exceptions import AppointmentLimitReached
from management_system.models import Appointment, ProfessionalService, WorkTimeSlot
from management_system.services.appointments_services import AppointmentService
from management_system.tests.factories import (
    CustomerFactory,
    ProfessionalFactory,
    ServiceFactory,
)


WEEKDAYS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


def future_midday(days_ahead: int = 7, hour: int = 10):
    return (timezone.localtime() + timedelta(days=days_ahead)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )


def make_appointment(professional, customer, service, start_at, status=Appointment.Status.CONFIRMED):
    return Appointment.objects.create(
        professional=professional,
        customer=customer,
        service=service,
        start_at=start_at,
        end_at=start_at + timedelta(hours=1),
        duration=timedelta(hours=1),
        price=1,
        status=status,
    )


@pytest.mark.django_db
class TestAppointmentLimit:

    @pytest.fixture(autouse=True)
    def setup(self, professional, customer, service):
        self.professional = professional
        self.customer = customer
        self.service = service
        self.base_start = future_midday(days_ahead=7, hour=10)
        local = timezone.localtime(self.base_start)
        WorkTimeSlot.objects.create(
            professional=professional,
            day=WEEKDAYS[local.weekday()],
            start_time=time(9, 0),
            end_time=time(17, 0),
        )
        ProfessionalService.objects.create(
            professional=professional,
            service=service,
            price=1,
            duration=timedelta(hours=1),
        )
        self.url = reverse("appointment_create")

    def _seed_pending(self, count=5, professional=None, customer=None, service=None, start_hour=13):
        professional = professional or self.professional
        customer = customer or self.customer
        service = service or self.service
        start = future_midday(days_ahead=1, hour=start_hour)
        created = []
        for index in range(count):
            created.append(
                make_appointment(
                    professional,
                    customer,
                    service,
                    start + timedelta(hours=index),
                )
            )
        return created

    def _post_customer(self, client, start_at=None):
        start_at = start_at or self.base_start
        return client.post(
            self.url,
            data={
                "professional": self.professional.id,
                "service": self.service.id,
                "start_at": start_at,
            },
        )

    def test_four_pending_allows_fifth_appointment_201(self, customer_client):
        self._seed_pending(4)

        response = self._post_customer(customer_client)

        assert response.status_code == 201
        assert Appointment.objects.filter(
            customer=self.customer,
            professional=self.professional,
            status=Appointment.Status.CONFIRMED,
        ).count() == 5

    def test_five_pending_returns_409_and_does_not_create_or_send_email(
        self, customer_client, django_capture_on_commit_callbacks, mailoutbox
    ):
        self._seed_pending(5)

        with django_capture_on_commit_callbacks(execute=True):
            response = self._post_customer(customer_client)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "appointment_limit_reached"
        assert Appointment.objects.filter(
            customer=self.customer,
            professional=self.professional,
            status=Appointment.Status.CONFIRMED,
        ).count() == 5
        assert len(mailoutbox) == 0

    def test_past_cancelled_and_late_cancelled_do_not_count(self, customer_client):
        now = timezone.now()
        make_appointment(
            self.professional,
            self.customer,
            self.service,
            now - timedelta(hours=5),
            status=Appointment.Status.CONFIRMED,
        )
        self._seed_pending(2)
        future = future_midday(days_ahead=1, hour=16)
        make_appointment(
            self.professional,
            self.customer,
            self.service,
            future,
            status=Appointment.Status.CANCELLED,
        )
        make_appointment(
            self.professional,
            self.customer,
            self.service,
            future + timedelta(hours=1),
            status=Appointment.Status.LATE_CANCELLED,
        )

        response = self._post_customer(customer_client)

        assert response.status_code == 201

    def test_cancelling_one_of_five_allows_new_booking(self, customer_client):
        pending = self._seed_pending(5)

        AppointmentService.cancel_appointment(pending[0], self.customer)
        response = self._post_customer(customer_client)

        assert response.status_code == 201

    def test_appointments_with_other_professional_or_customer_do_not_count(
        self, customer_client
    ):
        other_professional = ProfessionalFactory()
        other_customer = CustomerFactory()
        self._seed_pending(3, professional=other_professional)
        self._seed_pending(3, customer=other_customer)

        response = self._post_customer(customer_client)

        assert response.status_code == 201

    def test_different_services_for_same_professional_count(self, customer_client):
        services = [ServiceFactory() for _ in range(5)]
        for index, service in enumerate(services):
            make_appointment(
                self.professional,
                self.customer,
                service,
                future_midday(days_ahead=1, hour=13) + timedelta(hours=index),
            )

        response = self._post_customer(customer_client)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "appointment_limit_reached"

    def test_professional_can_create_sixth_then_customer_gets_409(
        self, professional_client, customer_client
    ):
        self._seed_pending(5)

        professional_response = professional_client.post(
            self.url,
            data={
                "customer": self.customer.id,
                "service": self.service.id,
                "start_at": self.base_start,
            },
        )
        customer_response = self._post_customer(
            customer_client, start_at=self.base_start + timedelta(hours=2)
        )

        assert professional_response.status_code == 201
        assert customer_response.status_code == 409
        assert customer_response.data["error"]["code"] == "appointment_limit_reached"

    def test_rescheduling_with_five_pending_works(self):
        pending = self._seed_pending(5)
        target = pending[0]
        new_start = self.base_start

        AppointmentService.edit_appointment(target, new_start, self.customer)

        target.refresh_from_db()
        assert target.start_at == new_start

    @override_settings(MAX_PENDING_APPOINTMENTS_PER_PROFESSIONAL=2)
    def test_limit_respects_setting_value(self, customer_client):
        self._seed_pending(2)

        response = self._post_customer(customer_client)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "appointment_limit_reached"
        assert (
            response.data["error"]["message"]
            == "Ya tienes 2 citas pendientes con este profesional"
        )

    @override_settings(MAX_PENDING_APPOINTMENTS_PER_PROFESSIONAL=2)
    def test_limit_allows_creation_below_setting_value(self, customer_client):
        self._seed_pending(1)

        response = self._post_customer(customer_client)

        assert response.status_code == 201


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
class TestAppointmentLimitConcurrency:

    @pytest.fixture(autouse=True)
    def require_postgres(self):
        if connection.vendor != "postgresql":
            pytest.skip("Concurrency guarantees require PostgreSQL")

    def test_two_simultaneous_bookings_with_four_pending_only_one_wins(
        self, professional, customer, service
    ):
        base_start = future_midday(days_ahead=7, hour=10)
        local = timezone.localtime(base_start)
        WorkTimeSlot.objects.create(
            professional=professional,
            day=WEEKDAYS[local.weekday()],
            start_time=time(9, 0),
            end_time=time(17, 0),
        )
        ProfessionalService.objects.create(
            professional=professional,
            service=service,
            price=1,
            duration=timedelta(hours=1),
        )
        seed_start = future_midday(days_ahead=1, hour=13)
        for index in range(4):
            make_appointment(
                professional,
                customer,
                service,
                seed_start + timedelta(hours=index),
            )

        barrier = threading.Barrier(2, timeout=30)
        starts = [base_start, base_start + timedelta(hours=1)]

        def book(start_at):
            try:
                command = build_create_appointment_command(
                    customer,
                    {
                        "professional": professional,
                        "service": service,
                        "start_at": start_at,
                    },
                )
                barrier.wait()
                AppointmentService.create_appointment(command)
                return "ok"
            except AppointmentLimitReached:
                return "limit"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(book, starts))

        assert results.count("ok") == 1, f"Resultados: {results}"
        assert results.count("limit") == 1, f"Resultados: {results}"
        assert Appointment.objects.filter(
            customer=customer,
            professional=professional,
            status=Appointment.Status.CONFIRMED,
            start_at__gt=timezone.now(),
        ).count() == 5
