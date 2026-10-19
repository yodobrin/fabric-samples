# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   }
# META }

# MARKDOWN ********************

# # NB_Bootstrap_Warehouse
# Permanently retained, idempotent bootstrap for `Caldova_Gold`.
# Run this notebook after creating or recreating the Warehouse. It creates only
# missing schema objects, so rerunning it is safe.

# CELL ********************

import re

import requests

WAREHOUSE_NAME = "Caldova_Gold"
STATEMENTS = [
    (
        "monthly_recall_summary",
        """
CREATE TABLE [dbo].[monthly_recall_summary] (
    [month_start]          DATE          NOT NULL,
    [classification]       VARCHAR (30)  NOT NULL,
    [reason_category]      VARCHAR (100) NOT NULL,
    [recall_count]         BIGINT        NOT NULL,
    [affected_firm_count]  BIGINT        NOT NULL,
    [ongoing_recall_count] BIGINT        NOT NULL,
    [latest_report_date]   DATE          NULL
)
""".strip(),
    ),
]

workspace_id = notebookutils.runtime.context["currentWorkspaceId"]
api_host = spark.conf.get("spark.trident.pbiHost", "api.fabric.microsoft.com")
fabric_token = notebookutils.credentials.getToken(
    "https://api.fabric.microsoft.com")
headers = {"Authorization": f"Bearer {fabric_token}"}

items = requests.get(
    f"https://{api_host}/v1/workspaces/{workspace_id}/items",
    headers=headers,
    timeout=60,
).json()["value"]
warehouse = next(
    item
    for item in items
    if item["displayName"] == WAREHOUSE_NAME and item["type"] == "Warehouse"
)
properties = requests.get(
    f"https://{api_host}/v1/workspaces/{workspace_id}/warehouses/{warehouse['id']}",
    headers=headers,
    timeout=60,
).json()["properties"]
server = (
    properties["connectionString"]
    .removeprefix("tcp:")
    .split(",")[0]
    .split(":")[0]
)

# Ring endpoints present a certificate for the ring-specific datamart host.
ring = re.search(
    r"\.([a-z0-9]+)-datawarehouse\.fabric\.microsoft\.com$",
    server,
)
certificate_host = (
    f"{ring.group(1)}.{ring.group(1)}-datamart.pbidedicated.windows.net"
    if ring
    else "*.datawarehouse.fabric.microsoft.com"
)

sql_token = notebookutils.credentials.getToken(
    "https://database.windows.net/")
driver_manager = spark._sc._gateway.jvm.java.sql.DriverManager
java_properties = spark._sc._gateway.jvm.java.util.Properties()
java_properties.setProperty("accessToken", sql_token)
connection = driver_manager.getConnection(
    f"jdbc:sqlserver://{server}:1433;database={WAREHOUSE_NAME};encrypt=true;"
    f"trustServerCertificate=false;hostNameInCertificate={certificate_host};"
    "loginTimeout=30;",
    java_properties,
)
statement = connection.createStatement()
try:
    for table_name, ddl in STATEMENTS:
        result = statement.executeQuery(
            "SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES "
            f"WHERE TABLE_SCHEMA='dbo' AND TABLE_NAME='{table_name}'"
        )
        result.next()
        if result.getInt(1):
            print("exists, skipping:", table_name)
            continue
        statement.executeUpdate(ddl)
        print("created:", table_name)
finally:
    statement.close()
    connection.close()

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
