from datetime import date, datetime, time, timedelta, timezone as dt_timezone

import pytest
from django.urls import reverse
from django.utils import timezone

from management_system.models import Appointment
from management_system.tests.factories import ProfessionalFactory


WEEKDAYS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


def next_weekday_date(weekday: str):
    now = timezone.localtime()
    target = WEEKDAYS.index(weekday)
    days_ahead = (target - now.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return (now + timedelta(days=days_ahead)).date()


def slot_at(hour, minute=0, duration=timedelta(hours=1)):
    start = datetime(2000, 1, 1, hour, minute)
    end = start + duration
    return {
        "start_time": start.strftime("%H:%M"),
        "end_time": end.strftime("%H:%M"),
    }


@pytest.mark.django_db
class TestAppointmentAvailability:

    @pytest.fixture
    def url(self):
        return reverse("appointment_availability")

    def _post(self, client, url, professional, service, on_date):
        return client.post(
            url,
            data={
                "professional": professional.id,
                "service": service.id,
                "date": on_date.isoformat(),
            },
            format="json",
        )

    def test_requires_authentication(
        self, api_client, url, professional, service
    ):
        response = self._post(
            api_client, url, professional, service, next_weekday_date("monday")
        )

        assert response.status_code == 401

    def test_professional_cannot_query_availability(
        self, professional_client, url, professional, service
    ):
        response = self._post(
            professional_client, url, professional, service,
            next_weekday_date("monday"),
        )

        assert response.status_code == 403

    def test_admin_can_query_availability(
        self, admin_client, url, professional, service, professionalservice_maker
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        on_date = next_weekday_date("monday")

        response = self._post(admin_client, url, professional, service, on_date)

        assert response.status_code == 200

    def test_service_not_offered_is_rejected(
        self, customer_client, url, professional, service
    ):
        response = self._post(
            customer_client, url, professional, service,
            next_weekday_date("monday"),
        )

        assert response.status_code == 400
        assert response.data["error"]["code"] == "service_not_offered"

    def test_past_date_is_rejected(
        self, customer_client, url, professional, service, professionalservice_maker
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        on_date = timezone.localdate() - timedelta(days=1)

        response = self._post(customer_client, url, professional, service, on_date)

        assert response.status_code == 400

    def test_day_without_workdays_has_no_availability(
        self, customer_client, url, professional, service, professionalservice_maker
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        on_date = next_weekday_date("monday")

        response = self._post(customer_client, url, professional, service, on_date)

        assert response.status_code == 200
        assert response.data == []

    def test_multiple_intervals_generate_slots_for_each_interval(
        self, customer_client, url, professional, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        work_time_slot_maker(professional, "monday", time(14, 0), time(16, 0))
        on_date = next_weekday_date("monday")

        response = self._post(customer_client, url, professional, service, on_date)

        assert response.status_code == 200
        assert response.data == [
            slot_at(9),
            slot_at(10),
            slot_at(11),
            slot_at(14),
            slot_at(15),
        ]

    def test_response_is_a_direct_list_of_slots(
        self, customer_client, url, professional, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(9, 0), time(10, 0))
        on_date = next_weekday_date("monday")

        response = self._post(customer_client, url, professional, service, on_date)

        assert response.status_code == 200
        assert isinstance(response.data, list)
        assert response.data == [slot_at(9)]

    def test_slots_respect_service_duration_with_minutes(
        self, customer_client, url, professional, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(minutes=45)
        )
        work_time_slot_maker(professional, "monday", time(9, 0), time(10, 30))
        on_date = next_weekday_date("monday")

        response = self._post(customer_client, url, professional, service, on_date)

        assert response.status_code == 200
        assert response.data == [
            slot_at(9, duration=timedelta(minutes=45)),
            slot_at(9, 45, duration=timedelta(minutes=45)),
        ]

    def test_confirmed_appointment_blocks_overlapping_slots(
        self, customer_client, url, professional, customer, service,
        professionalservice_maker, work_time_slot_maker, appointment_maker,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        on_date = next_weekday_date("monday")
        start_at = timezone.make_aware(
            datetime.combine(on_date, time(10, 0)),
            timezone.get_current_timezone(),
        )
        appointment_maker(
            professional, customer, service,
            start_at=start_at,
            price=1,
            duration=timedelta(hours=1),
            end_at=start_at + timedelta(hours=1),
        )

        response = self._post(customer_client, url, professional, service, on_date)

        assert response.status_code == 200
        assert response.data == [
            slot_at(9),
            slot_at(11),
        ]

    def test_cancelled_appointment_does_not_block_slots(
        self, customer_client, url, professional, customer, service,
        professionalservice_maker, work_time_slot_maker, appointment_maker,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        on_date = next_weekday_date("monday")
        start_at = timezone.make_aware(
            datetime.combine(on_date, time(10, 0)),
            timezone.get_current_timezone(),
        )
        appointment = appointment_maker(
            professional, customer, service,
            start_at=start_at,
            price=1,
            duration=timedelta(hours=1),
            end_at=start_at + timedelta(hours=1),
        )
        appointment.status = Appointment.Status.CANCELLED
        appointment.save(update_fields=["status"])

        response = self._post(customer_client, url, professional, service, on_date)

        assert response.status_code == 200
        assert response.data == [
            slot_at(9),
            slot_at(10),
            slot_at(11),
        ]

    def test_other_professional_appointment_does_not_block_slots(
        self, customer_client, url, professional, customer, service,
        professionalservice_maker, work_time_slot_maker, appointment_maker,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        on_date = next_weekday_date("monday")
        start_at = timezone.make_aware(
            datetime.combine(on_date, time(10, 0)),
            timezone.get_current_timezone(),
        )
        appointment_maker(
            ProfessionalFactory(), customer, service,
            start_at=start_at,
            price=1,
            duration=timedelta(hours=1),
            end_at=start_at + timedelta(hours=1),
        )

        response = self._post(customer_client, url, professional, service, on_date)

        assert response.status_code == 200
        assert response.data == [
            slot_at(9),
            slot_at(10),
            slot_at(11),
        ]

    def test_today_excludes_slots_that_already_started(
        self, customer_client, url, professional, service, professionalservice_maker,
        work_time_slot_maker, monkeypatch,
    ):
        fixed_now = datetime(2026, 6, 15, 10, 15, tzinfo=dt_timezone.utc)
        monkeypatch.setattr(timezone, "now", lambda: fixed_now)
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        on_date = date(2026, 6, 15)

        response = self._post(customer_client, url, professional, service, on_date)

        assert response.status_code == 200
        assert response.data == [slot_at(11)]
