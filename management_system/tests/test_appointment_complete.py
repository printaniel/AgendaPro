from datetime import time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from management_system.models import Appointment, ProfessionalService, WorkTimeSlot
from management_system.services.appointments_services import AppointmentService
from management_system.tests.factories import (
    AppointmentFactory,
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


def future_midday(days_ahead: int = 1, hour: int = 10):
    return (timezone.localtime() + timedelta(days=days_ahead)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )


def full_workday(professional, moment):
    local = timezone.localtime(moment)
    return WorkTimeSlot.objects.create(
        professional=professional,
        day=WEEKDAYS[local.weekday()],
        start_time=time(9, 0),
        end_time=time(17, 0),
    )


@pytest.mark.django_db
class TestAppointmentCompleteView:

    @pytest.fixture(autouse=True)
    def setup(self, appointment):
        self.appointment = appointment
        self.url = reverse("appointment_complete", args=[appointment.id])

    def test_professional_owner_can_complete_confirmed_appointment(
        self, user_client_maker
    ):
        client = user_client_maker(self.appointment.professional)
        response = client.post(self.url)

        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.status == Appointment.Status.COMPLETED

    def test_another_professional_cannot_complete(self, user_client_maker):
        client = user_client_maker(ProfessionalFactory())
        response = client.post(self.url)

        self.appointment.refresh_from_db()
        assert response.status_code == 403
        assert self.appointment.status == Appointment.Status.CONFIRMED

    def test_customer_cannot_complete(self, user_client_maker):
        client = user_client_maker(self.appointment.customer)
        response = client.post(self.url)

        self.appointment.refresh_from_db()
        assert response.status_code == 403
        assert self.appointment.status == Appointment.Status.CONFIRMED

    def test_admin_cannot_complete(self, admin_client):
        response = admin_client.post(self.url)

        self.appointment.refresh_from_db()
        assert response.status_code == 403
        assert self.appointment.status == Appointment.Status.CONFIRMED

    def test_unauthenticated_cannot_complete(self, api_client):
        response = api_client.post(self.url)

        assert response.status_code == 401

    def test_missing_appointment_returns_404(self, user_client_maker):
        client = user_client_maker(self.appointment.professional)
        response = client.post(reverse("appointment_complete", args=[999999]))

        assert response.status_code == 404

    @pytest.mark.parametrize(
        "status",
        [
            Appointment.Status.CANCELLED,
            Appointment.Status.LATE_CANCELLED,
            Appointment.Status.COMPLETED,
            Appointment.Status.NO_SHOW,
        ],
    )
    def test_non_confirmed_appointment_returns_404(
        self, user_client_maker, status
    ):
        self.appointment.status = status
        self.appointment.save(update_fields=["status"])
        client = user_client_maker(self.appointment.professional)

        response = client.post(self.url)

        self.appointment.refresh_from_db()
        assert response.status_code == 404
        assert self.appointment.status == status

    def test_completing_future_appointment_frees_slot(self):
        start_at = future_midday(hour=10)
        professional = ProfessionalFactory()
        customer = CustomerFactory()
        service = ServiceFactory()
        full_workday(professional, start_at)
        ProfessionalService.objects.create(
            professional=professional,
            service=service,
            price=1,
            duration=timedelta(hours=1),
        )
        appointment = Appointment.objects.create(
            professional=professional,
            customer=customer,
            service=service,
            start_at=start_at,
            end_at=start_at + timedelta(hours=1),
            duration=timedelta(hours=1),
            price=1,
            status=Appointment.Status.CONFIRMED,
        )

        AppointmentService.complete_appointment(appointment)

        appointment.refresh_from_db()
        assert appointment.status == Appointment.Status.COMPLETED

        from management_system.api.command_builders import (
            build_create_appointment_command,
        )

        command = build_create_appointment_command(
            customer,
            {
                "professional": professional,
                "customer": customer,
                "service": service,
                "start_at": start_at,
            },
        )
        new_appointment = AppointmentService.create_appointment(command)
        assert new_appointment.start_at == start_at
        assert new_appointment.status == Appointment.Status.CONFIRMED

    def test_completed_appointment_cannot_be_cancelled_or_rescheduled(
        self, user_client_maker
    ):
        self.appointment.status = Appointment.Status.COMPLETED
        self.appointment.save(update_fields=["status"])
        client = user_client_maker(self.appointment.professional)
        cancel_url = reverse("appointment_cancel", args=[self.appointment.id])
        update_url = reverse("appointment_update", args=[self.appointment.id])

        cancel_response = client.put(cancel_url)
        update_response = client.patch(
            update_url,
            data={"start_at": timezone.now() + timedelta(days=2)},
        )

        self.appointment.refresh_from_db()
        assert cancel_response.status_code == 404
        assert update_response.status_code == 404
        assert self.appointment.status == Appointment.Status.COMPLETED


@pytest.mark.django_db
class TestStartedAppointmentProtection:

    def _started_appointment(self, professional=None, customer=None):
        start_at = timezone.now() - timedelta(hours=1)
        return Appointment.objects.create(
            professional=professional or ProfessionalFactory(),
            customer=customer or CustomerFactory(),
            service=ServiceFactory(),
            start_at=start_at,
            end_at=start_at + timedelta(hours=1),
            duration=timedelta(hours=1),
            price=1,
            status=Appointment.Status.CONFIRMED,
        )

    def test_customer_cannot_cancel_started_appointment(self, user_client_maker):
        appointment = self._started_appointment()
        client = user_client_maker(appointment.customer)
        url = reverse("appointment_cancel", args=[appointment.id])

        response = client.put(url)

        appointment.refresh_from_db()
        assert response.status_code == 409
        assert response.data["error"]["code"] == "appointment_already_started"
        assert appointment.status == Appointment.Status.CONFIRMED

    def test_customer_cannot_reschedule_started_appointment(
        self, user_client_maker
    ):
        appointment = self._started_appointment()
        original_start = appointment.start_at
        original_end = appointment.end_at
        client = user_client_maker(appointment.customer)
        url = reverse("appointment_update", args=[appointment.id])
        new_start = timezone.now() + timedelta(days=2)

        response = client.patch(url, data={"start_at": new_start})

        appointment.refresh_from_db()
        assert response.status_code == 409
        assert response.data["error"]["code"] == "appointment_already_started"
        assert appointment.start_at == original_start
        assert appointment.end_at == original_end
        assert appointment.status == Appointment.Status.CONFIRMED

    def test_professional_can_cancel_started_appointment(self, user_client_maker):
        appointment = self._started_appointment()
        client = user_client_maker(appointment.professional)
        url = reverse("appointment_cancel", args=[appointment.id])

        response = client.put(url)

        appointment.refresh_from_db()
        assert response.status_code == 200
        assert appointment.status == Appointment.Status.LATE_CANCELLED

    def test_professional_can_reschedule_started_appointment(
        self, user_client_maker
    ):
        start_at = future_midday(hour=10)
        appointment = self._started_appointment()
        full_workday(appointment.professional, start_at)
        ProfessionalService.objects.create(
            professional=appointment.professional,
            service=appointment.service,
            price=1,
            duration=timedelta(hours=1),
        )
        client = user_client_maker(appointment.professional)
        url = reverse("appointment_update", args=[appointment.id])

        response = client.patch(url, data={"start_at": start_at})

        appointment.refresh_from_db()
        assert response.status_code == 200
        assert appointment.start_at == start_at

    def test_admin_can_cancel_started_appointment(self, admin_client):
        appointment = self._started_appointment()
        url = reverse("appointment_cancel", args=[appointment.id])

        response = admin_client.put(url)

        appointment.refresh_from_db()
        assert response.status_code == 200
        assert appointment.status == Appointment.Status.LATE_CANCELLED
