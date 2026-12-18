from rest_framework.routers import DefaultRouter
from django.urls import path
from .views import JourneyViewSet,public_live,accuracy_summary,user_preferences
router=DefaultRouter(); router.register("",JourneyViewSet,basename="journey")
urlpatterns=[path("accuracy/",accuracy_summary),path("settings/",user_preferences),path("live/<uuid:token>/",public_live),*router.urls]
