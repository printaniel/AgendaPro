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


def slot_at(hour, minute=0, duration=timedelta(hours=1)):
    start = datetime(2000, 1, 1, hour, minute)
    end = start + duration
    return {
        "start_time": start.strftime("%H:%M"),
        "end_time": end.strftime("%H:%M"),
    }


@pytest.mark.django_db
class TestAvailabilityBlockedTimes:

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

    def test_blocked_time_is_excluded_from_availability(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker, blocked_time_maker, url,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        on_date = next_weekday_date("monday")
        blocked_time_maker(professional, on_date, time(10, 0), time(11, 0))

        response = self._post(
            customer_client, url, professional, service, on_date
        )

        assert response.status_code == 200
        assert response.data == [slot_at(9), slot_at(11)]

    def test_block_spanning_multiple_work_slots_is_subtracted_from_each(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker, blocked_time_maker, url,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(8, 0), time(12, 0))
        work_time_slot_maker(professional, "monday", time(13, 0), time(17, 0))
        on_date = next_weekday_date("monday")
        blocked_time_maker(professional, on_date, time(10, 0), time(15, 0))

        response = self._post(
            customer_client, url, professional, service, on_date
        )

        assert response.status_code == 200
        assert response.data == [
            slot_at(8),
            slot_at(9),
            slot_at(15),
            slot_at(16),
        ]

    def test_slots_are_realigned_from_free_segment_start(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker, blocked_time_maker, url,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(minutes=45)
        )
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        on_date = next_weekday_date("monday")
        blocked_time_maker(professional, on_date, time(10, 0), time(10, 20))

        response = self._post(
            customer_client, url, professional, service, on_date
        )

        assert response.status_code == 200
        assert response.data == [
            slot_at(9, duration=timedelta(minutes=45)),
            slot_at(10, 20, duration=timedelta(minutes=45)),
            slot_at(11, 5, duration=timedelta(minutes=45)),
        ]

    def test_deleting_block_restores_availability(
        self, customer_client, professional_client, professional, service,
        professionalservice_maker, work_time_slot_maker, blocked_time_maker, url,
    ):
        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        on_date = next_weekday_date("monday")
        block = blocked_time_maker(
            professional, on_date, time(10, 0), time(11, 0)
        )

        response = self._post(
            customer_client, url, professional, service, on_date
        )
        assert response.data == [slot_at(9), slot_at(11)]

        delete_url = reverse("blocked_time_delete", args=[block.id])
        delete_response = professional_client.delete(delete_url)
        assert delete_response.status_code == 204

        response = self._post(
            customer_client, url, professional, service, on_date
        )
        assert response.data == [slot_at(9), slot_at(10), slot_at(11)]

    def test_blocked_time_of_another_professional_does_not_block_slots(
        self, customer_client, professional, service, professionalservice_maker,
        work_time_slot_maker, url,
    ):
        from management_system.models import ProfessionalBlockedTime
        from management_system.tests.factories import ProfessionalFactory

        professionalservice_maker(
            professional, service, price=1, duration=timedelta(hours=1)
        )
        work_time_slot_maker(professional, "monday", time(9, 0), time(12, 0))
        on_date = next_weekday_date("monday")
        ProfessionalBlockedTime.objects.create(
            professional=ProfessionalFactory(),
            date=on_date,
            start_time=time(10, 0),
            end_time=time(11, 0),
        )

        response = self._post(
            customer_client, url, professional, service, on_date
        )

        assert response.status_code == 200
        assert response.data == [slot_at(9), slot_at(10), slot_at(11)]
