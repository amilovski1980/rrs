from django.urls import path

from . import views

app_name = "devspace"

urlpatterns = [
    path("", views.home, name="home"),
    path("tache/<int:pk>/", views.task_detail, name="task"),
    path("canvas/", views.canvas, name="canvas"),
    path("api/messages/", views.api_messages, name="api_messages"),
    path("api/messages/envoyer/", views.api_message_create, name="api_message_create"),
    path("api/canvas/", views.api_canvas, name="api_canvas"),
]
