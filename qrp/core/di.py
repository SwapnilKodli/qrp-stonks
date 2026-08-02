"""The dependency-injection port and its value types. Declaration only.

Only the Protocol and value types live here. The concrete container, and the
entry-point plugin discovery that populates it, are composition concerns and live
in ``qrp.config``: a wired container resolves adapters, and ``qrp.core`` may never
import an adapter (ARCHITECTURE.md 3.2 rule 4).

The container is used at **composition roots only** — ``live``, ``paper``,
``backtesting``. No domain package imports it. That restriction is what keeps this
a dependency-injection container rather than a service locator: a domain object
that can reach into a registry to fetch its own collaborators has hidden
dependencies that no signature discloses and no test can substitute
(CONTRIBUTING.md 8). Import-linter contract 4 makes the alternative unreachable.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, TypeVar

from qrp.core.exceptions import QRPError

#: The port type a registration satisfies.
PortT = TypeVar("PortT")


class CompositionError(QRPError):
    """Raised when the object graph cannot be assembled as declared."""


class UnregisteredPortError(CompositionError):
    """No implementation was registered for a requested port.

    Raised rather than returning ``None`` so that a missing binding fails at the
    composition root, loudly, instead of surfacing as an ``AttributeError`` deep
    inside a trading path.
    """


class DuplicateRegistrationError(CompositionError):
    """A second implementation was registered for a port that already had one.

    Silently overwriting would make the resolved implementation depend on import
    order, which is exactly the kind of nondeterminism that makes a run
    irreproducible.
    """


@dataclass(frozen=True, slots=True, kw_only=True)
class Registration:
    """A declared binding from a port to a factory that builds it.

    Attributes:
        port: The Protocol or abstract type being satisfied.
        factory: Zero-argument callable returning the implementation. A factory
            rather than an instance, so construction is deferred to resolution
            and nothing is built merely by being declared.
        source: Where the binding came from — ``"application"`` for wiring
            declared in code, or a plugin's entry-point name.
    """

    port: type
    factory: Callable[[], object]
    source: str = "application"


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginDeclaration:
    """A discovered plugin entry point that has **not** been imported.

    Discovery reads the metadata only. Loading is a separate, explicit step, so
    installing a package cannot by itself execute its code (ROADMAP.md P1.2 T3).

    Attributes:
        name: Entry-point name.
        value: Import target, e.g. ``mypkg.adapters:build``. A string; resolving
            it is the caller's deliberate act.
        group: Entry-point group the declaration was found under.
    """

    name: str
    value: str
    group: str


class ContainerPort(Protocol):
    """Registry of port-to-implementation bindings for a composition root.

    Implemented by ``qrp.config.container`` (ROADMAP.md P1.2).
    """

    def register(self, registration: Registration) -> None:
        """Declare a binding.

        Args:
            registration: The port, its factory, and where it came from.

        Raises:
            DuplicateRegistrationError: If the port is already bound.
        """
        ...

    def resolve(self, port: type[PortT]) -> PortT:
        """Build the implementation bound to a port.

        Args:
            port: The port to resolve.

        Returns:
            The implementation produced by the registered factory.

        Raises:
            UnregisteredPortError: If no binding exists for the port.
        """
        ...
