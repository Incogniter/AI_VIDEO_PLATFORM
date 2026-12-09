
ROLE_HIERARCHY = {
    "user": 1,
    "admin": 2,
    "super_admin": 3,
}

ROLE_INHERITANCE = {
    "user": {"user"},
    "admin": {"user", "admin"},
    "super_admin": {"user", "admin", "super_admin"},
}

ROLE_PERMISSIONS = {
    "user": {
        "synapse:access",
    },

    "admin": {
        "synapse:access",
        "jobpilot:access",
        "jobpilot:manage",
    },

    "super_admin": {
        "synapse:access",
        "jobpilot:access",
        "jobpilot:manage",
        "rbac:manage",
    },
}