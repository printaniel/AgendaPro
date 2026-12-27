from datetime import datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone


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


def next_weekday_at(weekday: str, hour: int, minute: int = 0):
    on_date = next_weekday_date(weekday)
    naive = datetime.combine(on_date, time(hour, minute))
    return timezone.make_aware(naive, timezone.get_current_timezone())


@pytest.mark.django_db
class TestAppointmentBlockedTimeValidation:

    def _create_appointment(self, client, professional, service, start_at):
        return client.post(
            reverse("appointment_create"),
            data={
                "professional": professional.id,
                "service": service.id,
                "start_at": start_at,
            },
            format="json",
        )

    def _patch_appointment(self, client, appointment, start_at):
        return client.patch(
            reverse("appointment_update", args=[appointment.id]),
            data={"start_at": start_at},
            format="json",
        )

    def test_reject_creating_appointment_overlapping_block(
        self, customer_client, professional, service, professionalservice,
        work_time_slot_maker, blocked_time_maker,
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        start_at = next_weekday_at("monday", 10, 30)
        blocked_time_maker(
            professional, start_at.date(), time(10, 0), time(11, 0)
        )

        response = self._create_appointment(
            customer_client, professional, service, start_at
        )

        assert response.status_code == 409
        assert response.data["error"]["code"] == "blocked_time_conflict"

    @pytest.mark.parametrize("hour", [9, 11])
    def test_allow_appointment_adjacent_to_block(
        self, customer_client, professional, service, professionalservice,
        work_time_slot_maker, blocked_time_maker, hour,
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        start_at = next_weekday_at("monday", hour)
        blocked_time_maker(
            professional, start_at.date(), time(10, 0), time(11, 0)
        )

        response = self._create_appointment(
            customer_client, professional, service, start_at
        )

        assert response.status_code == 201

    def test_reject_editing_appointment_so_it_overlaps_block(
        self, customer_client, professional, customer, service,
        professionalservice, work_time_slot_maker, appointment_maker,
        blocked_time_maker,
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        seed_start = next_weekday_at("monday", 9)
        appointment = appointment_maker(
            professional, customer, service,
            start_at=seed_start,
            price=1,
            duration=timedelta(hours=1),
            end_at=seed_start + timedelta(hours=1),
        )
        blocked_time_maker(
            professional, seed_start.date(), time(11, 0), time(12, 0)
        )
        new_start = seed_start.replace(hour=11, minute=0)

        response = self._patch_appointment(
            customer_client, appointment, new_start
        )

        assert response.status_code == 409
        assert response.data["error"]["code"] == "blocked_time_conflict"
        appointment.refresh_from_db()
        assert appointment.start_at == seed_start

    def test_allow_editing_appointment_to_adjacent_interval(
        self, customer_client, professional, customer, service,
        professionalservice, work_time_slot_maker, appointment_maker,
        blocked_time_maker,
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        seed_start = next_weekday_at("monday", 9)
        appointment = appointment_maker(
            professional, customer, service,
            start_at=seed_start,
            price=1,
            duration=timedelta(hours=1),
            end_at=seed_start + timedelta(hours=1),
        )
        blocked_time_maker(
            professional, seed_start.date(), time(11, 0), time(12, 0)
        )
        new_start = seed_start.replace(hour=10, minute=0)

        response = self._patch_appointment(
            customer_client, appointment, new_start
        )

        assert response.status_code == 200
        appointment.refresh_from_db()
        assert appointment.start_at == new_start
