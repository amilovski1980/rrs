from django.urls import path

from . import views

app_name = "devspace"

urlpatterns = [
    path("", views.home, name="home"),
    path("tache/<int:pk>/", views.task_detail, name="task"),
    path("messages/", views.messages_page, name="messages"),
    path("equipe/", views.team, name="team"),
    path("visio/", views.visio, name="visio"),
    path("canvas/", views.canvas, name="canvas"),
    path("docs/", views.docs_page, name="docs"),
    path("docs/<int:pk>/telecharger/", views.docs_download, name="docs_download"),
    path("docs/<int:pk>/supprimer/", views.docs_delete, name="docs_delete"),
    path("tuto/", views.tuto, name="tuto"),
    path("api/messages/", views.api_messages, name="api_messages"),
    path("api/messages/envoyer/", views.api_message_create, name="api_message_create"),
    path("message/fichier/<int:pk>/", views.api_message_file, name="api_message_file"),
    path("api/canvas/", views.api_canvas, name="api_canvas"),
    path("api/presence/", views.api_presence, name="api_presence"),
]
