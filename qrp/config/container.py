"""The concrete dependency-injection container and plugin discovery.

Used at composition roots only — ``live``, ``paper``, ``backtesting``. No domain
package imports it; import-linter contract 4 makes that unreachable. The container
assembles the object graph once, at startup, and hands finished collaborators to
constructors. It is never passed into the domain to be queried, which is what
separates dependency injection from a service locator (CONTRIBUTING.md 8).

It is roughly a hundred lines of standard library. A DI framework would add a
dependency, a metaclass, and a debugging surface to solve a problem this size
(CONTRIBUTING.md 8, YAGNI).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib.metadata import entry_points
from typing import Final, TypeVar, cast

from qrp.core.di import (
    DuplicateRegistrationError,
    PluginDeclaration,
    Registration,
    UnregisteredPortError,
)

#: Entry-point group third-party adapters declare themselves under.
PLUGIN_GROUP: Final = "qrp.plugins"

PortT = TypeVar("PortT")


@dataclass(eq=False)
class Container:
    """A registry of port-to-factory bindings for one composition root.

    Not a singleton and not global. Each runtime builds its own, so a test can
    assemble a graph without disturbing any other.

    Attributes:
        _registrations: Bindings by port type.
    """

    _registrations: dict[type, Registration] = field(default_factory=dict)

    def register(self, registration: Registration) -> None:
        """Declare a binding.

        Args:
            registration: The port, its factory, and where it came from.

        Raises:
            DuplicateRegistrationError: If the port is already bound. Overwriting
                silently would make the resolved implementation depend on import
                order, and a run whose wiring depends on import order is not
                reproducible.
        """
        existing = self._registrations.get(registration.port)
        if existing is not None:
            raise DuplicateRegistrationError(
                f"{registration.port.__name__} is already bound by "
                f"{existing.source!r}; {registration.source!r} attempted to rebind "
                f"it. Remove one binding rather than relying on which import ran "
                f"first."
            )
        self._registrations[registration.port] = registration

    def resolve(self, port: type[PortT]) -> PortT:
        """Build the implementation bound to a port.

        Args:
            port: The port to resolve.

        Returns:
            The implementation produced by the registered factory.

        Raises:
            UnregisteredPortError: If no binding exists.
        """
        registration = self._registrations.get(port)
        if registration is None:
            bound = sorted(existing.__name__ for existing in self._registrations)
            raise UnregisteredPortError(
                f"no implementation registered for {port.__name__}. Bound ports: "
                f"{bound or ['<none>']}. Register it at the composition root."
            )
        # `Registration.factory` is typed as returning `object` because
        # Registration is not generic. This is the single, documented place where
        # that widening is reversed. No runtime `isinstance` check is possible:
        # Protocols are structural, and the non-runtime-checkable ones — which are
        # most of the platform's ports — would raise on `isinstance`.
        return cast("PortT", registration.factory())

    def is_registered(self, port: type) -> bool:
        """Report whether a port has a binding.

        Args:
            port: The port to check.

        Returns:
            ``True`` if bound.
        """
        return port in self._registrations


def discover_plugins(group: str = PLUGIN_GROUP) -> tuple[PluginDeclaration, ...]:
    """List declared plugin entry points **without importing any of them**.

    Only entry-point metadata is read. Loading is a separate, deliberate act by
    the composition root, so merely installing a package cannot execute its code —
    a broken or hostile plugin must not run just by being present on the path
    (ROADMAP.md P1.2 T3).

    Args:
        group: Entry-point group to enumerate.

    Returns:
        The declarations found, sorted by name for deterministic ordering.
    """
    found = entry_points(group=group)
    return tuple(
        sorted(
            (
                PluginDeclaration(name=item.name, value=item.value, group=group)
                for item in found
            ),
            key=lambda declaration: declaration.name,
        )
    )
