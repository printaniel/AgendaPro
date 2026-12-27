from datetime import datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from management_system.models import Appointment, ProfessionalBlockedTime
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


def next_weekday_at(weekday: str, hour: int, minute: int = 0):
    on_date = next_weekday_date(weekday)
    naive = datetime.combine(on_date, time(hour, minute))
    return timezone.make_aware(naive, timezone.get_current_timezone())


@pytest.mark.django_db
class TestBlockedTimeCreateAPI:

    @pytest.fixture
    def url(self):
        return reverse("blocked_time_create")

    def _post(self, client, url, on_date, start_time, end_time):
        return client.post(
            url,
            data={
                "date": on_date.isoformat(),
                "start_time": start_time,
                "end_time": end_time,
            },
            format="json",
        )

    def test_requires_authentication(self, api_client, url):
        response = self._post(
            api_client, url, timezone.localdate() + timedelta(days=7),
            "09:00", "10:00"
        )

        assert response.status_code == 401

    def test_customer_cannot_create(self, customer_client, url):
        response = self._post(
            customer_client, url, timezone.localdate() + timedelta(days=7),
            "09:00", "10:00"
        )

        assert response.status_code == 403

    def test_reject_past_date(self, professional_client, url):
        response = self._post(
            professional_client, url,
            timezone.localdate() - timedelta(days=1), "09:00", "10:00"
        )

        assert response.status_code == 400
        assert response.data["error"]["code"] == "blocked_time_past_date"

    def test_allow_today_if_interval_is_completely_in_future(
        self, professional_client, professional, work_time_slot_maker,
        url, monkeypatch,
    ):
        fixed_now = timezone.make_aware(
            datetime(2026, 6, 15, 10, 0), timezone.get_current_timezone()
        )
        monkeypatch.setattr(timezone, "now", lambda: fixed_now)
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))

        response = self._post(
            professional_client, url, fixed_now.date(), "11:00", "12:00"
        )

        assert response.status_code == 201
        assert response.data["date"] == "2026-06-15"
        assert ProfessionalBlockedTime.objects.count() == 1

    def test_reject_today_if_interval_started(
        self, professional_client, professional, work_time_slot_maker,
        url, monkeypatch,
    ):
        fixed_now = timezone.make_aware(
            datetime(2026, 6, 15, 10, 0), timezone.get_current_timezone()
        )
        monkeypatch.setattr(timezone, "now", lambda: fixed_now)
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))

        response = self._post(
            professional_client, url, fixed_now.date(), "09:00", "12:00"
        )

        assert response.status_code == 400
        assert response.data["error"]["code"] == "blocked_time_already_started"

    def test_reject_today_if_start_equals_now(
        self, professional_client, professional, work_time_slot_maker,
        url, monkeypatch,
    ):
        fixed_now = timezone.make_aware(
            datetime(2026, 6, 15, 10, 0), timezone.get_current_timezone()
        )
        monkeypatch.setattr(timezone, "now", lambda: fixed_now)
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))

        response = self._post(
            professional_client, url, fixed_now.date(), "10:00", "11:00"
        )

        assert response.status_code == 400
        assert response.data["error"]["code"] == "blocked_time_already_started"

    def test_reject_today_if_interval_already_ended(
        self, professional_client, professional, work_time_slot_maker,
        url, monkeypatch,
    ):
        fixed_now = timezone.make_aware(
            datetime(2026, 6, 15, 10, 0), timezone.get_current_timezone()
        )
        monkeypatch.setattr(timezone, "now", lambda: fixed_now)
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))

        response = self._post(
            professional_client, url, fixed_now.date(), "08:00", "09:00"
        )

        assert response.status_code == 400
        assert response.data["error"]["code"] == "blocked_time_already_started"

    def test_allow_future_working_day(
        self, professional_client, professional, work_time_slot_maker, url
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        on_date = next_weekday_date("monday")

        response = self._post(
            professional_client, url, on_date, "10:00", "11:00"
        )

        assert response.status_code == 201
        assert response.data["start_time"] == "10:00:00"
        assert response.data["end_time"] == "11:00:00"
        block = ProfessionalBlockedTime.objects.get()
        assert block.professional == professional
        assert block.date == on_date

    def test_reject_day_without_work_schedule(self, professional_client, url):
        on_date = next_weekday_date("monday")

        response = self._post(
            professional_client, url, on_date, "10:00", "11:00"
        )

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"

    def test_allow_partial_block(
        self, professional_client, professional, work_time_slot_maker, url
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(12, 0))
        on_date = next_weekday_date("monday")

        response = self._post(
            professional_client, url, on_date, "10:00", "11:00"
        )

        assert response.status_code == 201

    def test_allow_block_spanning_multiple_slots_and_break(
        self, professional_client, professional, work_time_slot_maker, url
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(12, 0))
        work_time_slot_maker(professional, "monday", time(13, 0), time(17, 0))
        on_date = next_weekday_date("monday")

        response = self._post(
            professional_client, url, on_date, "10:00", "15:00"
        )

        assert response.status_code == 201
        block = ProfessionalBlockedTime.objects.get()
        assert block.start_time == time(10, 0)
        assert block.end_time == time(15, 0)

    def test_reject_interval_not_overlapping_work_schedule(
        self, professional_client, professional, work_time_slot_maker, url
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(12, 0))
        on_date = next_weekday_date("monday")

        response = self._post(
            professional_client, url, on_date, "12:00", "13:00"
        )

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"

    @pytest.mark.parametrize(
        "start_time,end_time",
        [("10:00", "10:00"), ("11:00", "10:00"), ("23:00", "01:00")],
    )
    def test_reject_invalid_interval(
        self, professional_client, professional, work_time_slot_maker, url,
        start_time, end_time,
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        on_date = next_weekday_date("monday")

        response = self._post(
            professional_client, url, on_date, start_time, end_time
        )

        assert response.status_code == 400
        assert response.data["error"]["code"] == "blocked_time_invalid_interval"

    def test_reject_overlapping_block(
        self, professional_client, professional, work_time_slot_maker,
        blocked_time_maker, url,
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        on_date = next_weekday_date("monday")
        blocked_time_maker(professional, on_date, time(10, 0), time(11, 0))

        response = self._post(
            professional_client, url, on_date, "10:30", "11:30"
        )

        assert response.status_code == 409
        assert response.data["error"]["code"] == "blocked_time_overlap"

    def test_allow_adjacent_block(
        self, professional_client, professional, work_time_slot_maker,
        blocked_time_maker, url,
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        on_date = next_weekday_date("monday")
        blocked_time_maker(professional, on_date, time(10, 0), time(11, 0))

        response = self._post(
            professional_client, url, on_date, "11:00", "12:00"
        )

        assert response.status_code == 201

    def test_other_professionals_block_does_not_interfere(
        self, professional_client, professional, work_time_slot_maker, url
    ):
        other_professional = ProfessionalFactory()
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        on_date = next_weekday_date("monday")
        ProfessionalBlockedTime.objects.create(
            professional=other_professional,
            date=on_date,
            start_time=time(10, 0),
            end_time=time(11, 0),
        )

        response = self._post(
            professional_client, url, on_date, "10:00", "11:00"
        )

        assert response.status_code == 201

    def test_reject_block_overlapping_confirmed_appointment(
        self, professional_client, professional, customer, service,
        work_time_slot_maker, appointment_maker, url,
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        start_at = next_weekday_at("monday", 10)
        appointment_maker(
            professional, customer, service,
            start_at=start_at,
            price=1,
            duration=timedelta(hours=1),
            end_at=start_at + timedelta(hours=1),
        )

        response = self._post(
            professional_client, url, start_at.date(), "10:30", "11:30"
        )

        assert response.status_code == 409
        assert response.data["error"]["code"] == "appointment_conflict"

    def test_other_appointment_statuses_do_not_impede_block(
        self, professional_client, professional, customer, service,
        work_time_slot_maker, appointment_maker, url,
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        start_at = next_weekday_at("monday", 10)
        appointment = appointment_maker(
            professional, customer, service,
            start_at=start_at,
            price=1,
            duration=timedelta(hours=1),
            end_at=start_at + timedelta(hours=1),
        )
        appointment.status = Appointment.Status.CANCELLED
        appointment.save(update_fields=["status"])

        response = self._post(
            professional_client, url, start_at.date(), "10:00", "11:00"
        )

        assert response.status_code == 201

    def test_admin_can_create_for_professional(
        self, admin_client, professional, work_time_slot_maker, url
    ):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))
        on_date = next_weekday_date("monday")

        response = admin_client.post(
            url,
            data={
                "date": on_date.isoformat(),
                "start_time": "10:00",
                "end_time": "11:00",
                "professional": professional.id,
            },
            format="json",
        )

        assert response.status_code == 201
        assert ProfessionalBlockedTime.objects.filter(
            professional=professional
        ).count() == 1


@pytest.mark.django_db
class TestBlockedTimeListAPI:

    @pytest.fixture
    def url(self):
        return reverse("blocked_time_list")

    def test_list_only_own_blocks(
        self, professional_client, professional, blocked_time_maker, url
    ):
        other_professional = ProfessionalFactory()
        on_date = timezone.localdate() + timedelta(days=7)
        blocked_time_maker(professional, on_date, time(10, 0), time(11, 0))
        blocked_time_maker(other_professional, on_date, time(10, 0), time(11, 0))

        response = professional_client.get(url)

        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]["start_time"] == "10:00:00"

    def test_filter_by_date(
        self, professional_client, professional, blocked_time_maker, url
    ):
        on_date = timezone.localdate() + timedelta(days=7)
        other_date = on_date + timedelta(days=1)
        blocked_time_maker(professional, on_date, time(10, 0), time(11, 0))
        blocked_time_maker(professional, other_date, time(10, 0), time(11, 0))

        response = professional_client.get(url, {"date": on_date.isoformat()})

        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]["date"] == on_date.isoformat()

    def test_invalid_date_filter_is_rejected(self, professional_client, url):
        response = professional_client.get(url, {"date": "not-a-date"})

        assert response.status_code == 400

    def test_customer_cannot_list(self, customer_client, url):
        response = customer_client.get(url)

        assert response.status_code == 403

    def test_requires_authentication(self, api_client, url):
        response = api_client.get(url)

        assert response.status_code == 401


@pytest.mark.django_db
class TestBlockedTimeUpdateAPI:

    @pytest.fixture
    def workday(self, work_time_slot_maker, professional):
        work_time_slot_maker(professional, "monday", time(8, 0), time(17, 0))

    def _patch(self, client, block, data):
        url = reverse("blocked_time_update", args=[block.id])
        return client.patch(url, data=data, format="json")

    def test_edit_does_not_detect_itself_as_overlap(
        self, professional_client, professional, workday, blocked_time_maker
    ):
        on_date = next_weekday_date("monday")
        block = blocked_time_maker(professional, on_date, time(9, 0), time(10, 0))

        response = self._patch(
            professional_client, block,
            {"start_time": "09:30", "end_time": "10:30"},
        )

        assert response.status_code == 200
        block.refresh_from_db()
        assert block.start_time == time(9, 30)
        assert block.end_time == time(10, 30)

    def test_edit_rejects_overlap_with_other_block(
        self, professional_client, professional, workday, blocked_time_maker
    ):
        on_date = next_weekday_date("monday")
        block = blocked_time_maker(professional, on_date, time(9, 0), time(10, 0))
        blocked_time_maker(professional, on_date, time(10, 0), time(11, 0))

        response = self._patch(
            professional_client, block,
            {"start_time": "09:30", "end_time": "10:30"},
        )

        assert response.status_code == 409
        assert response.data["error"]["code"] == "blocked_time_overlap"
        block.refresh_from_db()
        assert block.end_time == time(10, 0)

    def test_edit_rejects_confirmed_appointment_overlap(
        self, professional_client, professional, customer, service, workday,
        appointment_maker, blocked_time_maker,
    ):
        start_at = next_weekday_at("monday", 10)
        appointment_maker(
            professional, customer, service,
            start_at=start_at,
            price=1,
            duration=timedelta(hours=1),
            end_at=start_at + timedelta(hours=1),
        )
        block = blocked_time_maker(
            professional, start_at.date(), time(8, 0), time(9, 0)
        )

        response = self._patch(
            professional_client, block,
            {"start_time": "09:30", "end_time": "10:30"},
        )

        assert response.status_code == 409
        assert response.data["error"]["code"] == "appointment_conflict"

    def test_edit_revalidates_date(
        self, professional_client, professional, workday, blocked_time_maker
    ):
        on_date = next_weekday_date("monday")
        block = blocked_time_maker(professional, on_date, time(9, 0), time(10, 0))
        past_date = timezone.localdate() - timedelta(days=1)

        response = self._patch(
            professional_client, block, {"date": past_date.isoformat()}
        )

        assert response.status_code == 400
        assert response.data["error"]["code"] == "blocked_time_past_date"

    def test_edit_revalidates_work_schedule(
        self, professional_client, professional, workday, blocked_time_maker
    ):
        on_date = next_weekday_date("monday")
        block = blocked_time_maker(professional, on_date, time(9, 0), time(10, 0))
        tuesday = next_weekday_date("tuesday")

        response = self._patch(
            professional_client, block, {"date": tuesday.isoformat()}
        )

        assert response.status_code == 409
        assert response.data["error"]["code"] == "work_day_conflict"

    def test_cannot_edit_another_professionals_block(
        self, professional_client, professional, workday, blocked_time_maker
    ):
        other_professional = ProfessionalFactory()
        on_date = next_weekday_date("monday")
        block = blocked_time_maker(
            other_professional, on_date, time(9, 0), time(10, 0)
        )

        response = self._patch(
            professional_client, block, {"end_time": "10:30"}
        )

        assert response.status_code == 404
        assert response.data["error"]["code"] == "entity_not_found"

    def test_editing_nonexistent_block_returns_not_found(
        self, professional_client, workday
    ):
        url = reverse("blocked_time_update", args=[999999])

        response = professional_client.patch(
            url, data={"end_time": "10:30"}, format="json"
        )

        assert response.status_code == 404


@pytest.mark.django_db
class TestBlockedTimeDeleteAPI:

    def _delete(self, client, block):
        url = reverse("blocked_time_delete", args=[block.id])
        return client.delete(url)

    def test_delete_own_block(
        self, professional_client, professional, blocked_time_maker
    ):
        on_date = next_weekday_date("monday")
        block = blocked_time_maker(professional, on_date, time(9, 0), time(10, 0))

        response = self._delete(professional_client, block)

        assert response.status_code == 204
        assert not ProfessionalBlockedTime.objects.filter(pk=block.pk).exists()

    def test_cannot_delete_another_professionals_block(
        self, professional_client, blocked_time_maker
    ):
        other_professional = ProfessionalFactory()
        on_date = next_weekday_date("monday")
        block = blocked_time_maker(
            other_professional, on_date, time(9, 0), time(10, 0)
        )

        response = self._delete(professional_client, block)

        assert response.status_code == 404
        assert ProfessionalBlockedTime.objects.filter(pk=block.pk).exists()

    def test_delete_nonexistent_block_returns_not_found(
        self, professional_client
    ):
        url = reverse("blocked_time_delete", args=[999999])

        response = professional_client.delete(url)

        assert response.status_code == 404

    def test_customer_cannot_delete(
        self, customer_client, professional, blocked_time_maker
    ):
        on_date = next_weekday_date("monday")
        block = blocked_time_maker(professional, on_date, time(9, 0), time(10, 0))

        response = self._delete(customer_client, block)

        assert response.status_code == 403
        assert ProfessionalBlockedTime.objects.filter(pk=block.pk).exists()
