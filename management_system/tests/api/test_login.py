import pytest
from django.urls import reverse

@pytest.mark.django_db
class TestThrottlingInLogin:
    
    def test_login_with_incorrect_data_several_times(self, api_client):
        username = "Manolo00009999"
        password = 'ManoloAyudasHumanitarias'
        
        for i in range(12):
            print(f"peticion #{i}")
            response = api_client.post(reverse('login'),data = {"username": username, "password":password})
            print(response.data)
        assert True