from datetime import datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from management_system.models import WorkTimeSlot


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
    now = timezone.localtime()
    target = WEEKDAYS.index(weekday)
    days_ahead = (target - now.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    date = (now + timedelta(days=days_ahead)).date()
    naive = datetime.combine(date, time(hour, minute, second))
    return timezone.make_aware(naive, timezone.get_current_timezone())


def work_day_payload(day, start_time, end_time):
    return {"day": day, "start_time": start_time, "end_time": end_time}


@pytest.mark.django_db
class TestWorkDayScheduleValidation:

    @pytest.fixture
    def create_url(self):
        return reverse("workday_create")

    @pytest.fixture
    def list_url(self):
        return reverse("workday_list")

    def _post(self, client, url, work_days):
        return client.post(url, data={"work_days": work_days}, format="json")

    def test_multiple_intervals_same_day_are_accepted(
        self, professional_client, professional, create_url, list_url
    ):
        payload = [
            work_day_payload("monday", "09:00", "12:00"),
            work_day_payload("monday", "14:00", "17:00"),
        ]

        response = self._post(professional_client, create_url, payload)

        assert response.status_code == 201
        assert WorkTimeSlot.objects.filter(professional=professional, day="monday").count() == 2

        response = professional_client.get(list_url)
        assert response.status_code == 200
        assert len(response.data) == 2

    def test_overlapping_intervals_same_day_are_rejected(
        self, professional_client, professional, create_url
    ):
        payload = [
            work_day_payload("monday", "09:00", "12:00"),
            work_day_payload("monday", "11:00", "13:00"),
        ]

        response = self._post(professional_client, create_url, payload)

        assert response.status_code == 400
        assert WorkTimeSlot.objects.filter(professional=professional).count() == 0

    def test_adjacent_intervals_same_day_are_accepted(
        self, professional_client, professional, create_url
    ):
        payload = [
            work_day_payload("monday", "09:00", "12:00"),
            work_day_payload("monday", "12:00", "15:00"),
        ]

        response = self._post(professional_client, create_url, payload)

        assert response.status_code == 201
        assert WorkTimeSlot.objects.filter(professional=professional, day="monday").count() == 2

    def test_appointment_day_removed_is_rejected(
        self, professional_client, professional, customer, service,
        appointment_maker, create_url,
    ):
        start_at = next_weekday_at("monday", 10)
        appointment_maker(
            professional, customer, service,
            start_at=start_at,
            price=1,
            duration=timedelta(hours=1),
            end_at=start_at + timedelta(hours=1),
        )
        payload = [work_day_payload("tuesday", "09:00", "17:00")]

        response = self._post(professional_client, create_url, payload)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"

    def test_appointment_outside_all_intervals_is_rejected(
        self, professional_client, professional, customer, service,
        appointment_maker, create_url,
    ):
        start_at = next_weekday_at("monday", 15)
        appointment_maker(
            professional, customer, service,
            start_at=start_at,
            price=1,
            duration=timedelta(hours=1),
            end_at=start_at + timedelta(hours=1),
        )
        payload = [
            work_day_payload("monday", "09:00", "12:00"),
            work_day_payload("monday", "17:00", "18:00"),
        ]

        response = self._post(professional_client, create_url, payload)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"

    def test_appointment_spanning_interval_end_is_rejected(
        self, professional_client, professional, customer, service,
        appointment_maker, create_url,
    ):
        start_at = next_weekday_at("monday", 11, 30)
        appointment_maker(
            professional, customer, service,
            start_at=start_at,
            price=1,
            duration=timedelta(hours=1),
            end_at=start_at + timedelta(hours=1),
        )
        payload = [work_day_payload("monday", "09:00", "12:00")]

        response = self._post(professional_client, create_url, payload)

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"

    def test_appointment_covered_by_second_interval_is_accepted(
        self, professional_client, professional, customer, service,
        appointment_maker, create_url,
    ):
        start_at = next_weekday_at("monday", 15)
        appointment_maker(
            professional, customer, service,
            start_at=start_at,
            price=1,
            duration=timedelta(hours=1),
            end_at=start_at + timedelta(hours=1),
        )
        payload = [
            work_day_payload("monday", "09:00", "12:00"),
            work_day_payload("monday", "14:00", "17:00"),
        ]

        response = self._post(professional_client, create_url, payload)

        assert response.status_code == 201
        assert WorkTimeSlot.objects.filter(professional=professional, day="monday").count() == 2
