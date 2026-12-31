from django.urls import path
from management_system.api.views import (
    appointment_views,
    availability_views,
    blocked_times_views,
    customer_views,
    email_verification_views,
    professional_views,
    professionalservice_views,
    service_views,
    user_views,
    work_days_views)



urlpatterns = [
    path('auth/login/',user_views.LoginView.as_view(), name = 'login'),
    path('auth/refresh/', user_views.CookieTokenRefreshView.as_view(), name = 'refresh'),
    path('auth/verify-email/<str:token>/', email_verification_views.VerifyEmailView.as_view(), name = 'verify_email'),
    path('auth/resend-verification/', email_verification_views.ResendVerificationEmailView.as_view(), name = 'resend_verification'),
    # User
    path('user/list/', user_views.UserListView.as_view(), name = 'user_list'),
    path('user/role-list/', user_views.RoleSeparetedUserListView.as_view(), name = 'user_role_list'),
    path('user/change-password/',user_views.ChangePasswordView.as_view(), name = 'change_password'),
    # Professional
    path('user/professional-create/', professional_views.ProfessionalCreateView.as_view(), name = 'professional_create'),
    path('user/professional-list/', professional_views.ProfessionalListView.as_view(), name = 'professional_list'),
    path('user/<int:pk>/professional-retrieve/', professional_views.ProfessionalRetrieveView.as_view(), name = 'professional_retrieve'),
    path('user/<int:pk>/professional-update/', professional_views.ProfessionalUpdateView.as_view(), name = 'professional_update'),
    path('user/<int:pk>/professional-deactivate/', professional_views.ProfessionalDestroyView.as_view(), name = 'professional_deactivate'),
    # Customer
    path('user/customer-create/', customer_views.CustomerCreateView.as_view(), name = 'customer_create'),
    path('user/customer-list/', customer_views.CustomerListView.as_view(), name = 'customer_list'),
    path('user/<int:pk>/customer-retrieve/', customer_views.CustomerRetrieveView.as_view(), name = 'customer_retrieve'),
    path('user/<int:pk>/customer-update/', customer_views.CustomerUpdateView.as_view(), name = 'customer_update'),
    path('user/<int:pk>/customer-deactivate/', customer_views.CustomerDestroyView.as_view(), name = 'customer_deactivate'),
    # Service
    path('service/service-list/', service_views.ServiceListView.as_view(),name = 'services_list'),
    path('service/<int:pk>/service-retrieve/',service_views.ServiceRetrieveView.as_view(),name = 'service_retrieve'),
    path('service/service-create/', service_views.ServiceCreateView.as_view(),name = 'service_create'),
    path('service/<int:pk>/service-update/',service_views.ServiceUpdateView.as_view(), name = 'service_update'),
    path('service/<int:pk>/service-destroy/',service_views.ServiceDestroyView.as_view(), name = 'service_destroy'), 
    # ProfessionalService
    path('service/professionalservice-create/', professionalservice_views.ProfessionalServiceCreateView.as_view(),name = 'professionalservice_create'),
    path('service/professionalservice-list/',professionalservice_views.ProfessionalServiceListView.as_view(),name = 'professionalservice_list'),
    path('service/<int:pk>/professionalservice-retrieve/',professionalservice_views.ProfessionalServiceRetrieveView.as_view(), name = 'professionalservice_retrieve'),  
    path('service/<int:pk>/professionalservice-update/', professionalservice_views.ProfessionalServiceUpdateView.as_view(),name = 'professionalservice_update'),
    path('service/<int:pk>/professionalservice-destroy/', professionalservice_views.ProfessionalServiceDestroyView.as_view(),name = 'professionalservice_destroy'),
    # Appointments
    path('appointment/appointment-create/', appointment_views.AppointmentCreateView.as_view(), name = 'appointment_create'),
    path('appointment/availability/', availability_views.AppointmentAvailabilityView.as_view(), name = 'appointment_availability'),
    path('appointment/appointment-list/', appointment_views.AppointmentListView.as_view(), name = 'appointment_list'),
    path('appointment/<int:pk>/appointment-retrieve/', appointment_views.AppointmentRetrieveView.as_view(), name = 'appointment_retrieve'),
    path('appointment/<int:pk>/appointment-update/',appointment_views.AppointmentUpdateView.as_view(), name = 'appointment_update'),
    path('appointment/<int:pk>/appointment-cancel/',appointment_views.AppointmentCancelView.as_view(), name = 'appointment_cancel'),
    path('appointment/<int:pk>/appointment-complete/',appointment_views.AppointmentCompleteView.as_view(), name = 'appointment_complete'),
    #Workdays
    path('workday/workday-list/', work_days_views.WorkDaysListView.as_view(), name = 'workday_list'),
    path('workday/workday-create/', work_days_views.WorkDaysWriteView.as_view(), name = 'workday_create'),
    path('workday/<int:professional_id>/workday-list-for-client/', work_days_views.WorkDaysListViewForClient.as_view(), name = 'workday_list_for_client'),
    # Blocked times
    path('blocked-time/blocked-time-list/', blocked_times_views.BlockedTimeListView.as_view(), name = 'blocked_time_list'),
    path('blocked-time/blocked-time-create/', blocked_times_views.BlockedTimeCreateView.as_view(), name = 'blocked_time_create'),
    path('blocked-time/<int:pk>/blocked-time-update/', blocked_times_views.BlockedTimeUpdateView.as_view(), name = 'blocked_time_update'),
    path('blocked-time/<int:pk>/blocked-time-delete/', blocked_times_views.BlockedTimeDeleteView.as_view(), name = 'blocked_time_delete'),
]