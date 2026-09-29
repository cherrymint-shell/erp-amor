from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model


class ExpenseConsumer(AsyncWebsocketConsumer):
    """Notify authenticated readers; fetch rows via the permission-checked HTTP view."""
    async def connect(self):
        user = self.scope.get('user')
        if not user or not user.is_authenticated or not user.is_active:
            await self.close(code=4401)
            return
        self.group_name = 'expenses_updates'
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, 'group_name'):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    @database_sync_to_async
    def still_authorized(self):
        return get_user_model().objects.filter(pk=self.scope['user'].pk, is_active=True).exists()

    async def expense_update(self, event):
        if not await self.still_authorized():
            await self.close(code=4403)
            return
        # No row data in broadcasts: filters, pagination and per-user actions stay intact.
        await self.send(text_data='<div id="live-status" hx-swap-oob="true" role="status" class="alert alert-info">Hay cambios en los gastos. <a href="" data-refresh>Actualizar esta vista</a></div>')


class InboxConsumer(AsyncWebsocketConsumer):
    """Send only an invalidation notice to the authenticated recipient."""
    async def connect(self):
        user = self.scope.get('user')
        if not user or not user.is_authenticated or not user.is_active:
            await self.close(code=4401)
            return
        self.group_name = f'notifications_{user.pk}'
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, 'group_name'):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def inbox_changed(self, event):
        if not await self.still_authorized():
            await self.close(code=4403)
            return
        await self.send(text_data=(
            '<span id="notification-stream" hx-swap-oob="true" role="status">'
            'Tienes nuevos cambios en tu bandeja. '
            '<a href="/pendientes/">Revisar pendientes</a></span>'
        ))

    @database_sync_to_async
    def still_authorized(self):
        return get_user_model().objects.filter(pk=self.scope['user'].pk, is_active=True).exists()
