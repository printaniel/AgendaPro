from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler
from rest_framework.views import set_rollback

from management_system.domain.exceptions import (
    AppointmentAlreadyStarted,
    AppointmentConflict,
    AppointmentLimitReached,
    AppointmentPastDate,
    BlockedTimeAlreadyStarted,
    BlockedTimeConflict,
    BlockedTimeDayFullyBlocked,
    BlockedTimeInvalidInterval,
    BlockedTimeOverlap,
    BlockedTimePastDate,
    DomainException,
    EntityNotFound,
    InvalidRole,
    ProfessionalDoesNotOfferService,
    WorkDayConflict,
)
from django.db import IntegrityError

HTTP_STATUS_BY_ERROR = {
    EntityNotFound: 404,
    AppointmentConflict: 409,
    AppointmentAlreadyStarted: 409,
    AppointmentLimitReached: 409,
    AppointmentPastDate: 400,
    ProfessionalDoesNotOfferService: 400,
    InvalidRole: 403,
    WorkDayConflict: 409,
    BlockedTimePastDate: 400,
    BlockedTimeAlreadyStarted: 400,
    BlockedTimeInvalidInterval: 400,
    BlockedTimeOverlap: 409,
    BlockedTimeDayFullyBlocked: 409,
    BlockedTimeConflict: 409,
}


def domain_exception_handler(exc, context):
    if isinstance(exc, DomainException):

        for cls in type(exc).__mro__:
            if cls in HTTP_STATUS_BY_ERROR:
                set_rollback()
                body = {
                    "error": {
                        "code": exc.code,
                        "message": exc.default_message,
                    }
                }
                return Response(body, status=HTTP_STATUS_BY_ERROR[cls])
        return None
    elif isinstance(exc, IntegrityError):
        set_rollback()
        body = {
            "error": {
                "code": "integrity_error",
                "message": "The operation violates a database constraint",
            }
        }
        return Response(body, status=409)

    return drf_exception_handler(exc, context)