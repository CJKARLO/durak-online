from django.db import models


class GameRoom(models.Model):
    code = models.CharField(max_length=6, unique=True)
    state = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.code
