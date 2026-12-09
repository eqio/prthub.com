from django.urls import path

from . import views

app_name = "clipboard"
urlpatterns = [
    path("", views.index, name="index"),
    path("panel/", views.panel, name="panel"),
    path("new/", views.edit, name="new"),
    path("save/", views.quick_save, name="quick_save"),
    path("<int:pk>/", views.edit, name="edit"),
    path("<int:pk>/delete/", views.delete, name="delete"),
    path("<int:pk>/pin/", views.pin, name="pin"),
    path("<int:pk>/convert/", views.convert, name="convert"),
]
