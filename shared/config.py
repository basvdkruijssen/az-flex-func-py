import os


def get_management_group_id() -> str:
    """Return the target management group ID from app settings. Raises on missing value."""
    value = os.environ.get("AZURE_MANAGEMENT_GROUP_ID", "")
    if not value:
        raise EnvironmentError(
            "Required app setting 'AZURE_MANAGEMENT_GROUP_ID' is missing or empty."
        )
    return value


def get_table_storage_connection() -> str:
    """Return the Azure Table Storage connection string from app settings. Raises on missing value."""
    value = os.environ.get("TABLE_STORAGE_CONNECTION", "")
    if not value:
        raise EnvironmentError(
            "Required app setting 'TABLE_STORAGE_CONNECTION' is missing or empty."
        )
    return value
