class DomainException(Exception):
    code = 'domain_error'
    default_message = 'Domain error'
    def __init__(self, message = None):
        self.default_message = message if message else self.default_message
        super().__init__(self.default_message)
        

class AppointmentConflict(DomainException):
    code = 'appointment_conflict'
    default_message = 'There is an appointment with this data'


class AppointmentLimitReached(DomainException):
    code = 'appointment_limit_reached'

    def __init__(self, limit=None, message=None):
        from django.conf import settings

        if limit is None:
            limit = settings.MAX_PENDING_APPOINTMENTS_PER_PROFESSIONAL
        if message is None:
            message = f'Ya tienes {limit} citas pendientes con este profesional'
        super().__init__(message)
    
class ProfessionalDoesNotOfferService(DomainException):
    code = 'service_not_offered'
    default_message = 'The professional doesnot offer the service'


class AppointmentPastDate(DomainException):
    code = 'appointment_past_date'
    default_message = 'The appointment date cannot be in the past'


class AppointmentAlreadyStarted(DomainException):
    code = 'appointment_already_started'
    default_message = 'The appointment has already started'


class InvalidRole(DomainException):
    code = 'invalid_role'
    default_message = 'Invalid user role for this action'

class EntityNotFound(DomainException):
    code = 'entity_not_found'
    def __init__(self, entity, pk,):
        super().__init__(f'{entity} with id {pk} not found') 
        
class NotAllowedAction(DomainException):
    code = 'not_allowed'
    default_message = 'You are not allowed to do this action '
    
class WorkDayConflict(DomainException):
    code = 'work_day_conflict'
    default_message = 'The work days have conflicts with existing appointments'
    def __init__(self, conflicts, message = default_message):
        self.conflicts = conflicts
        super().__init__(message)


class BlockedTimePastDate(DomainException):
    code = 'blocked_time_past_date'
    default_message = 'The blocked time date cannot be in the past'


class BlockedTimeAlreadyStarted(DomainException):
    code = 'blocked_time_already_started'
    default_message = 'The blocked time interval must be completely in the future'


class BlockedTimeInvalidInterval(DomainException):
    code = 'blocked_time_invalid_interval'
    default_message = 'The blocked time end must be strictly after its start'


class BlockedTimeOverlap(DomainException):
    code = 'blocked_time_overlap'
    default_message = 'The blocked time overlaps another blocked time'


class BlockedTimeDayFullyBlocked(DomainException):
    code = 'blocked_time_day_fully_blocked'
    default_message = 'The professional availability for this date is already fully blocked'


class BlockedTimeConflict(DomainException):
    code = 'blocked_time_conflict'
    default_message = 'The appointment overlaps a professional blocked time'

