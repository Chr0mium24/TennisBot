from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, Iterable, Protocol, TypeVar


class Plugin(Protocol):
    id: str
    name: str


T = TypeVar("T", bound=Plugin)


@dataclass(frozen=True)
class RegistryEntry(Generic[T]):
    id: str
    plugin: T


class PluginRegistry(Generic[T]):
    def __init__(self, label: str) -> None:
        self.label = label
        self._entries: dict[str, T] = {}

    def register(self, plugin: T) -> T:
        plugin_id = plugin.id
        if not plugin_id:
            raise ValueError(f"{self.label} plugin id must not be empty")
        if plugin_id in self._entries:
            raise ValueError(f"duplicate {self.label} plugin id: {plugin_id}")
        self._entries[plugin_id] = plugin
        return plugin

    def get(self, plugin_id: str) -> T:
        try:
            return self._entries[plugin_id]
        except KeyError as error:
            raise KeyError(f"unknown {self.label} plugin id: {plugin_id}") from error

    def ids(self) -> list[str]:
        return sorted(self._entries)

    def values(self) -> Iterable[T]:
        return self._entries.values()

    def clear(self) -> None:
        self._entries.clear()
