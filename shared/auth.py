from azure.identity import DefaultAzureCredential

# Module-level singleton reused across warm invocations to avoid re-authentication overhead.
# In production the Function App's system-assigned Managed Identity is used automatically.
credential = DefaultAzureCredential()
