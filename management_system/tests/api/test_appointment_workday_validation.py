from datetime import datetime, time, timedelta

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


def next_weekday_at(weekday: str, hour: int, minute: int = 0, second: int = 0):
    """Devuelve un datetime aware, siempre futuro, en el próximo `weekday`."""
    now = timezone.localtime()
    target = WEEKDAYS.index(weekday)
    days_ahead = (target - now.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    date = (now + timedelta(days=days_ahead)).date()
    naive = datetime.combine(date, time(hour, minute, second))
    return timezone.make_aware(naive, timezone.get_current_timezone())


@pytest.mark.django_db
class TestAppointmentCreateWorkDayValidation:

    def _create(self, client, professional, service, start_at):
        return client.post(
            reverse("appointment_create"),
            data={
                "professional": professional.id,
                "service": service.id,
                "start_at": start_at,
            },
            format="json",
        )

    def test_day_without_workday_is_rejected(
        self, customer_client, professional, service, professionalservice_maker
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        start_at = next_weekday_at("monday", 10)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"
        assert Appointment.objects.count() == 0

    def test_professional_without_any_workday_is_rejected(
        self, customer_client, professional, service, professionalservice_maker
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        start_at = next_weekday_at("thursday", 10)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"
        assert Appointment.objects.count() == 0

    def test_another_professionals_workday_does_not_authorize(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        another_professional = ProfessionalFactory()
        work_time_slot_maker(another_professional, "monday", time(9, 0), time(17, 0))
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        start_at = next_weekday_at("monday", 10)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"
        assert Appointment.objects.count() == 0

    def test_appointment_on_working_day_is_accepted(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(17, 0))
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        start_at = next_weekday_at("monday", 10)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == 201
        appointment = Appointment.objects.get()
        assert appointment.start_at == start_at
        assert appointment.end_at == start_at + timedelta(hours=1)
        assert appointment.professional == professional

    def test_appointment_on_second_working_day_is_accepted(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(17, 0))
        work_time_slot_maker(professional, "wednesday", time(9, 0), time(17, 0))
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        start_at = next_weekday_at("wednesday", 10)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == 201
        assert Appointment.objects.count() == 1

    def test_appointment_on_second_interval_of_the_day_is_accepted(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        work_time_slot_maker(professional, "monday", time(14, 0), time(17, 0))
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        start_at = next_weekday_at("monday", 15)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == 201
        appointment = Appointment.objects.get()
        assert appointment.start_at == start_at
        assert appointment.end_at == start_at + timedelta(hours=1)

    def test_appointment_in_gap_between_intervals_is_rejected(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        work_time_slot_maker(professional, "monday", time(14, 0), time(17, 0))
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        start_at = next_weekday_at("monday", 12, 30)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"
        assert Appointment.objects.count() == 0

    @pytest.mark.parametrize(
        "hour,minute,second,expected_status",
        [
            (9, 0, 0, 201),       # inicio exacto del WorkDay (inclusivo)
            (8, 59, 59, 409),     # un segundo antes
            (8, 30, 0, 409),      # empieza antes y termina dentro
            (16, 0, 0, 201),      # fin exacto del WorkDay (inclusivo)
            (16, 0, 1, 409),      # termina un segundo después
            (16, 30, 0, 409),     # empieza dentro y termina después
            (18, 0, 0, 409),      # completamente fuera del horario
            (17, 0, 0, 409),      # empieza justo al cerrar
        ],
    )
    def test_time_boundaries(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker, hour, minute, second, expected_status,
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(17, 0))
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        start_at = next_weekday_at("monday", hour, minute, second)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == expected_status
        if expected_status == 201:
            appointment = Appointment.objects.get()
            assert appointment.start_at == start_at
            assert appointment.end_at == start_at + timedelta(hours=1)
        else:
            assert response.data["error"]["code"] == "work_day_conflict"
            assert Appointment.objects.count() == 0

    def test_appointment_covering_the_whole_workday_is_accepted(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(17, 0))
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=8)
        )
        start_at = next_weekday_at("monday", 9)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == 201
        appointment = Appointment.objects.get()
        assert appointment.start_at == start_at
        assert appointment.end_at == start_at + timedelta(hours=8)

    def test_appointment_crossing_midnight_is_rejected(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker,
    ):
        work_time_slot_maker(professional, "monday", time(0, 0), time(23, 59))
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        start_at = next_weekday_at("monday", 23, 30)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"
        assert Appointment.objects.count() == 0

    def test_overlap_on_valid_workday_raises_appointment_conflict(
        self, customer_client, professional, customer, service,
        professionalservice_maker, work_time_slot_maker, appointment_maker,
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(17, 0))
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        existing_start = next_weekday_at("monday", 10)
        appointment_maker(
            professional, customer, service,
            start_at=existing_start,
            price=1,
            duration=timedelta(hours=1),
            end_at=existing_start + timedelta(hours=1),
        )
        start_at = existing_start.replace(hour=10, minute=30)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "appointment_conflict"

    def test_professional_does_not_offer_service_is_rejected_before_workday(
        self, customer_client, professional, service, work_time_slot_maker
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(17, 0))
        start_at = next_weekday_at("monday", 10)

        response = self._create(customer_client, professional, service, start_at)

        assert response.status_code == 400
        assert response.data["error"]["code"] == "service_not_offered"
        assert Appointment.objects.count() == 0


@pytest.mark.django_db
class TestAppointmentUpdateWorkDayValidation:

    @pytest.fixture
    def workday(self, work_time_slot_maker, professional):
        return work_time_slot_maker(professional, "monday", time(9, 0), time(17, 0))

    def _seed(
        self, appointment_maker, professional, customer, service, start_at,
        duration=timedelta(hours=1),
    ):
        return appointment_maker(
            professional, customer, service,
            start_at=start_at,
            price=1,
            duration=duration,
            end_at=start_at + duration,
        )

    def _patch(self, client, appointment, start_at):
        url = reverse("appointment_update", args=[appointment.id])
        return client.patch(url, data={"start_at": start_at}, format="json")

    def test_move_to_working_day_within_hours_is_accepted(
        self, customer_client, professional, customer, service, workday,
        appointment_maker,
    ):
        seed_start = next_weekday_at("monday", 10)
        appointment = self._seed(
            appointment_maker, professional, customer, service, seed_start
        )
        new_start = seed_start.replace(hour=11, minute=0, second=0)

        response = self._patch(customer_client, appointment, new_start)

        assert response.status_code == 200
        appointment.refresh_from_db()
        assert appointment.start_at == new_start
        assert appointment.end_at == new_start + timedelta(hours=1)

    def test_move_to_day_without_workday_is_rejected_and_does_not_change(
        self, customer_client, professional, customer, service, workday,
        appointment_maker,
    ):
        seed_start = next_weekday_at("monday", 10)
        appointment = self._seed(
            appointment_maker, professional, customer, service, seed_start
        )
        new_start = next_weekday_at("tuesday", 11)

        response = self._patch(customer_client, appointment, new_start)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"
        appointment.refresh_from_db()
        assert appointment.start_at == seed_start
        assert appointment.end_at == seed_start + timedelta(hours=1)

    def test_move_with_professional_without_workdays_is_rejected(
        self, customer_client, professional, customer, service, appointment_maker
    ):
        seed_start = next_weekday_at("monday", 10)
        appointment = self._seed(
            appointment_maker, professional, customer, service, seed_start
        )
        new_start = seed_start.replace(hour=11, minute=0, second=0)

        response = self._patch(customer_client, appointment, new_start)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"
        appointment.refresh_from_db()
        assert appointment.start_at == seed_start

    def test_move_is_not_authorized_by_another_professionals_workday(
        self, customer_client, professional, customer, service, appointment_maker,
        work_time_slot_maker,
    ):
        another_professional = ProfessionalFactory()
        work_time_slot_maker(another_professional, "monday", time(9, 0), time(17, 0))
        seed_start = next_weekday_at("monday", 10)
        appointment = self._seed(
            appointment_maker, professional, customer, service, seed_start
        )
        new_start = seed_start.replace(hour=11, minute=0, second=0)

        response = self._patch(customer_client, appointment, new_start)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"
        appointment.refresh_from_db()
        assert appointment.start_at == seed_start

    def test_empty_payload_keeps_appointment_unchanged(
        self, customer_client, professional, customer, service, workday,
        appointment_maker,
    ):
        seed_start = next_weekday_at("monday", 10)
        appointment = self._seed(
            appointment_maker, professional, customer, service, seed_start
        )
        url = reverse("appointment_update", args=[appointment.id])

        response = customer_client.patch(url, data={}, format="json")

        assert response.status_code == 200
        appointment.refresh_from_db()
        assert appointment.start_at == seed_start
        assert appointment.end_at == seed_start + timedelta(hours=1)

    def test_move_to_second_interval_of_the_day_is_accepted(
        self, customer_client, professional, customer, service, work_time_slot_maker,
        appointment_maker,
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        work_time_slot_maker(professional, "monday", time(14, 0), time(17, 0))
        seed_start = next_weekday_at("monday", 10)
        appointment = self._seed(
            appointment_maker, professional, customer, service, seed_start
        )
        new_start = seed_start.replace(hour=15, minute=0, second=0)

        response = self._patch(customer_client, appointment, new_start)

        assert response.status_code == 200
        appointment.refresh_from_db()
        assert appointment.start_at == new_start
        assert appointment.end_at == new_start + timedelta(hours=1)

    def test_move_to_gap_between_intervals_is_rejected_and_does_not_change(
        self, customer_client, professional, customer, service, work_time_slot_maker,
        appointment_maker,
    ):
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        work_time_slot_maker(professional, "monday", time(14, 0), time(17, 0))
        seed_start = next_weekday_at("monday", 10)
        appointment = self._seed(
            appointment_maker, professional, customer, service, seed_start
        )
        new_start = seed_start.replace(hour=12, minute=30, second=0)

        response = self._patch(customer_client, appointment, new_start)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"
        appointment.refresh_from_db()
        assert appointment.start_at == seed_start
        assert appointment.end_at == seed_start + timedelta(hours=1)

    @pytest.mark.parametrize(
        "hour,minute,second,expected_status",
        [
            (9, 0, 0, 200),       # inicio exacto del WorkDay (inclusivo)
            (8, 59, 59, 409),     # un segundo antes
            (8, 30, 0, 409),      # empieza antes y termina dentro
            (16, 0, 0, 200),      # fin exacto del WorkDay (inclusivo)
            (16, 0, 1, 409),      # termina un segundo después
            (16, 30, 0, 409),     # empieza dentro y termina después
            (18, 0, 0, 409),      # completamente fuera del horario
            (17, 0, 0, 409),      # empieza justo al cerrar
        ],
    )
    def test_edit_time_boundaries(
        self, customer_client, professional, customer, service, workday,
        appointment_maker, hour, minute, second, expected_status,
    ):
        seed_start = next_weekday_at("monday", 10)
        appointment = self._seed(
            appointment_maker, professional, customer, service, seed_start
        )
        new_start = seed_start.replace(hour=hour, minute=minute, second=second)

        response = self._patch(customer_client, appointment, new_start)

        assert response.status_code == expected_status
        appointment.refresh_from_db()
        if expected_status == 200:
            assert appointment.start_at == new_start
            assert appointment.end_at == new_start + timedelta(hours=1)
        else:
            assert response.data["error"]["code"] == "work_day_conflict"
            assert appointment.start_at == seed_start
            assert appointment.end_at == seed_start + timedelta(hours=1)

    def test_edit_to_cover_the_whole_workday_is_accepted(
        self, customer_client, professional, customer, service, workday,
        appointment_maker,
    ):
        seed_start = next_weekday_at("monday", 10)
        appointment = self._seed(
            appointment_maker, professional, customer, service, seed_start,
            duration=timedelta(hours=8),
        )
        new_start = seed_start.replace(hour=9, minute=0, second=0)

        response = self._patch(customer_client, appointment, new_start)

        assert response.status_code == 200
        appointment.refresh_from_db()
        assert appointment.start_at == new_start
        assert appointment.end_at == new_start + timedelta(hours=8)

    def test_edit_crossing_midnight_is_rejected(
        self, customer_client, professional, customer, service, work_time_slot_maker,
        appointment_maker,
    ):
        work_time_slot_maker(professional, "monday", time(0, 0), time(23, 59))
        seed_start = next_weekday_at("monday", 10)
        appointment = self._seed(
            appointment_maker, professional, customer, service, seed_start
        )
        new_start = seed_start.replace(hour=23, minute=30, second=0)

        response = self._patch(customer_client, appointment, new_start)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"
        appointment.refresh_from_db()
        assert appointment.start_at == seed_start

    def test_edit_overlap_on_valid_workday_raises_appointment_conflict(
        self, customer_client, professional, customer, service, workday,
        appointment_maker,
    ):
        seed_start = next_weekday_at("monday", 10)
        appointment = self._seed(
            appointment_maker, professional, customer, service, seed_start
        )
        other_start = seed_start.replace(hour=14, minute=0, second=0)
        appointment_maker(
            professional, customer, service,
            start_at=other_start,
            price=1,
            duration=timedelta(hours=1),
            end_at=other_start + timedelta(hours=1),
        )

        response = self._patch(customer_client, appointment, other_start)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "appointment_conflict"
        appointment.refresh_from_db()
        assert appointment.start_at == seed_start
