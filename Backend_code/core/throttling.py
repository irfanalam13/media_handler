from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class LoginRateThrottle(AnonRateThrottle):
    scope = "login"


class AgentRateThrottle(UserRateThrottle):
    scope = "agent"


class AnalyticsRateThrottle(UserRateThrottle):
    scope = "analytics"


class PublicationRateThrottle(UserRateThrottle):
    scope = "publication"
