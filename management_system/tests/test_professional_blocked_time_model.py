from datetime import time, timedelta

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from management_system.models import ProfessionalBlockedTime
from management_system.tests.factories import (
    ProfessionalBlockedTimeFactory,
    ProfessionalFactory,
)


def _create_block(professional, on_date, start_time, end_time):
    with transaction.atomic():
        return ProfessionalBlockedTime.objects.create(
            professional=professional,
            date=on_date,
            start_time=start_time,
            end_time=end_time,
        )


@pytest.mark.django_db
class TestProfessionalBlockedTimeConstraints:

    @pytest.fixture
    def on_date(self):
        return timezone.localdate()

    @pytest.mark.parametrize(
        "start_time,end_time",
        [
            (time(10, 0), time(10, 0)),
            (time(11, 0), time(10, 0)),
        ],
    )
    def test_end_time_must_be_strictly_after_start_time(
        self, professional, on_date, start_time, end_time
    ):
        with pytest.raises(IntegrityError):
            _create_block(professional, on_date, start_time, end_time)

    def test_adjacent_blocks_are_allowed(self, professional, on_date):
        _create_block(professional, on_date, time(8, 0), time(12, 0))
        block = _create_block(professional, on_date, time(12, 0), time(14, 0))

        assert block.pk is not None
        assert ProfessionalBlockedTime.objects.filter(
            professional=professional, date=on_date
        ).count() == 2

    @pytest.mark.skipif(
        connection.vendor != "postgresql",
        reason="ExclusionConstraint only exists on PostgreSQL",
    )
    def test_overlapping_blocks_same_professional_and_date_are_rejected(
        self, professional, on_date
    ):
        _create_block(professional, on_date, time(8, 0), time(12, 0))

        with pytest.raises(IntegrityError):
            _create_block(professional, on_date, time(11, 0), time(13, 0))

    @pytest.mark.skipif(
        connection.vendor != "postgresql",
        reason="ExclusionConstraint only exists on PostgreSQL",
    )
    def test_overlapping_blocks_on_different_dates_are_allowed(
        self, professional, on_date
    ):
        _create_block(professional, on_date, time(8, 0), time(12, 0))
        other_date = on_date + timedelta(days=1)

        block = _create_block(professional, other_date, time(8, 0), time(12, 0))

        assert block.pk is not None

    @pytest.mark.skipif(
        connection.vendor != "postgresql",
        reason="ExclusionConstraint only exists on PostgreSQL",
    )
    def test_overlapping_blocks_of_different_professionals_are_allowed(
        self, professional, on_date
    ):
        other_professional = ProfessionalFactory()
        _create_block(professional, on_date, time(8, 0), time(12, 0))

        block = _create_block(other_professional, on_date, time(8, 0), time(12, 0))

        assert block.pk is not None

    def test_factory_creates_valid_block(self):
        block = ProfessionalBlockedTimeFactory()

        assert block.end_time > block.start_time
