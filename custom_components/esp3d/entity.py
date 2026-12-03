from __future__ import annotations

from collections.abc import Callable
from functools import partial

from homeassistant.helpers.entity import Entity

from .esp3d import Esp3d
from .event_emitter import Event


class Esp3dEntity(Entity):
    """Base for all esp3d entities.

    Handlers declared with `subscribe` are attached to the event emitter only
    while the entity is added to Home Assistant. A disabled entity is created
    but never added (its `hass` stays None), so it never receives events.
    """

    # The printer pushes every change: Home Assistant never needs to poll.
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, esp3d: Esp3d):
        self.esp3d = esp3d
        self._subscriptions: list[tuple[Event, Callable]] = []

    def subscribe(self, event: Event, handler: Callable) -> None:
        self._subscriptions.append((event, handler))

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        for event, handler in self._subscriptions:
            self.esp3d.event_emitter.on(event, handler)
            self.async_on_remove(partial(self.esp3d.event_emitter.off, event, handler))
        # The connection may have changed before this entity was added:
        # start from the current state instead of waiting for the next event.
        for event, handler in self._subscriptions:
            if event == Event.CONNECTION_STATUS:
                handler(self.esp3d.connected)
