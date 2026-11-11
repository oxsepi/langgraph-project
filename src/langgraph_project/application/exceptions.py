class ApplicationServiceError(Exception):
    """Base exception for application use-case failures."""


class ResourceNotFoundError(ApplicationServiceError):
    """A requested resource does not exist in the requested workspace."""


class ResourceNotActiveError(ApplicationServiceError):
    """A resource exists but is not enabled for execution."""


class ParameterValidationError(ApplicationServiceError, ValueError):
    """Runtime parameters do not satisfy the endpoint contract."""


class UnsupportedAuthenticationError(ApplicationServiceError):
    """The configured authentication mode is not supported yet."""


class AuthenticationConfigurationError(ApplicationServiceError):
    """Authentication configuration is incomplete or invalid."""


class APIConfigurationError(ApplicationServiceError):
    """Stored API source or endpoint configuration cannot build a connector config."""
