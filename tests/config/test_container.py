"""Tests for the DI container and plugin discovery.

Two behaviours here are safety properties rather than conveniences: duplicate
registration raises rather than overwriting, and plugin discovery never imports
the code it discovers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import pytest

from qrp.config.container import PLUGIN_GROUP, Container, discover_plugins
from qrp.core.di import (
    DuplicateRegistrationError,
    PluginDeclaration,
    Registration,
    UnregisteredPortError,
)


@runtime_checkable
class _GreeterPort(Protocol):
    """A stand-in port for container tests."""

    def greet(self) -> str:
        """Return a greeting."""
        ...


class _OtherPort(Protocol):
    """A second port, to prove bindings are keyed independently."""

    def value(self) -> int:
        """Return a value."""
        ...


@dataclass
class _Greeter:
    """A trivial implementation."""

    message: str = "hello"

    def greet(self) -> str:
        """Return the configured greeting."""
        return self.message


# --- Registration and resolution -------------------------------------------


def test_resolve_returns_the_factory_result(container: Container) -> None:
    """A bound port resolves to what its factory built."""
    container.register(Registration(port=_GreeterPort, factory=_Greeter))
    assert container.resolve(_GreeterPort).greet() == "hello"


def test_factory_is_not_called_at_registration(container: Container) -> None:
    """Declaring a binding builds nothing.

    Construction is deferred to resolution, so wiring a graph never has side
    effects and an unused binding costs nothing.
    """
    calls: list[int] = []

    def factory() -> _Greeter:
        calls.append(1)
        return _Greeter()

    container.register(Registration(port=_GreeterPort, factory=factory))
    assert calls == []

    container.resolve(_GreeterPort)
    assert calls == [1]


def test_duplicate_registration_raises(container: Container) -> None:
    """Rebinding a port is an error, not a silent overwrite.

    Overwriting would make the resolved implementation depend on import order,
    and a run whose wiring depends on import order is not reproducible.
    """
    container.register(
        Registration(port=_GreeterPort, factory=_Greeter, source="application")
    )
    with pytest.raises(DuplicateRegistrationError, match="already bound"):
        container.register(
            Registration(port=_GreeterPort, factory=_Greeter, source="plugin:rogue")
        )


def test_duplicate_registration_names_both_sources(container: Container) -> None:
    """The error identifies who bound it first and who tried second."""
    container.register(
        Registration(port=_GreeterPort, factory=_Greeter, source="application")
    )
    with pytest.raises(DuplicateRegistrationError) as caught:
        container.register(
            Registration(port=_GreeterPort, factory=_Greeter, source="plugin:rogue")
        )
    message = str(caught.value)
    assert "application" in message
    assert "plugin:rogue" in message


def test_unregistered_port_raises(container: Container) -> None:
    """A missing binding fails at the composition root, loudly.

    Returning ``None`` would surface later as an ``AttributeError`` somewhere
    inside a trading path, far from the wiring mistake that caused it.
    """
    with pytest.raises(UnregisteredPortError, match="_GreeterPort"):
        container.resolve(_GreeterPort)


def test_unregistered_error_lists_what_is_bound(container: Container) -> None:
    """The error shows the bound ports, so a typo is obvious."""
    container.register(Registration(port=_OtherPort, factory=lambda: 1))
    with pytest.raises(UnregisteredPortError, match="_OtherPort"):
        container.resolve(_GreeterPort)


def test_ports_are_keyed_independently(container: Container) -> None:
    """Binding one port leaves another unbound."""
    container.register(Registration(port=_GreeterPort, factory=_Greeter))
    assert container.is_registered(_GreeterPort)
    assert not container.is_registered(_OtherPort)


def test_resolution_is_deterministic(container: Container) -> None:
    """The same binding resolves the same way every time."""
    container.register(Registration(port=_GreeterPort, factory=_Greeter))
    assert (
        container.resolve(_GreeterPort).greet()
        == container.resolve(_GreeterPort).greet()
    )


def test_containers_are_independent() -> None:
    """The container is not a global singleton.

    Each runtime and each test assembles its own graph, so one composition can
    never disturb another.
    """
    first, second = Container(), Container()
    first.register(Registration(port=_GreeterPort, factory=_Greeter))
    assert not second.is_registered(_GreeterPort)


def test_registration_defaults_to_application_source() -> None:
    """Wiring declared in code is attributed to the application."""
    assert Registration(port=_GreeterPort, factory=_Greeter).source == "application"


# --- Plugin discovery -------------------------------------------------------


def test_discovery_returns_declarations_without_importing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Discovery reads metadata only; it never loads the entry point.

    Installing a package must not by itself execute its code. This test proves it
    by pointing an entry point at a module that would raise on import: if
    discovery loaded it, the call would blow up instead of returning.
    """
    executed: list[str] = []

    @dataclass(frozen=True)
    class _FakeEntryPoint:
        """Stands in for an installed entry point."""

        name: str
        value: str

        def load(self) -> object:
            """Record that loading happened, which discovery must never do."""
            executed.append(self.name)
            raise AssertionError("discovery must not import plugin code")

    monkeypatch.setattr(
        "qrp.config.container.entry_points",
        lambda group: [
            _FakeEntryPoint(name="hostile", value="does.not.exist:boom"),
            _FakeEntryPoint(name="alpha", value="pkg.mod:build"),
        ],
    )

    declarations = discover_plugins()

    assert executed == []
    assert [d.name for d in declarations] == ["alpha", "hostile"]
    assert declarations[0].value == "pkg.mod:build"


def test_discovery_is_sorted_for_determinism(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ordering does not depend on filesystem or installation order."""

    @dataclass(frozen=True)
    class _FakeEntryPoint:
        """Stands in for an installed entry point."""

        name: str
        value: str

    monkeypatch.setattr(
        "qrp.config.container.entry_points",
        lambda group: [
            _FakeEntryPoint(name="zulu", value="z:z"),
            _FakeEntryPoint(name="alpha", value="a:a"),
        ],
    )
    assert [d.name for d in discover_plugins()] == ["alpha", "zulu"]


def test_discovery_on_a_clean_environment_returns_nothing() -> None:
    """No plugins are installed in this repository, and none are invented."""
    assert discover_plugins(group="qrp.plugins.definitely-absent") == ()


def test_plugin_group_is_declared() -> None:
    """The entry-point group third parties declare against is a stable constant."""
    assert PLUGIN_GROUP == "qrp.plugins"


def test_plugin_declaration_is_data_only() -> None:
    """A declaration carries strings, never an imported object."""
    declaration = PluginDeclaration(name="a", value="pkg.mod:build", group=PLUGIN_GROUP)
    assert isinstance(declaration.value, str)
