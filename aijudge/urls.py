from django.urls import path

from aijudge import views

app_name = "aijudge"
urlpatterns = [
    path("problem/<int:pk>/suggest/", views.suggest, name="suggest"),
    path("problem/<int:pk>/suggestion/<int:suggestion_id>/", views.decide, name="decide"),
]
