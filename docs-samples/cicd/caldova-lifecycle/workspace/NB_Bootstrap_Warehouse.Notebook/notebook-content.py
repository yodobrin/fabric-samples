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

%run NB_Common

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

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
    [latest_report_date]   DATE          NULL,
    [aged_recall_count]    BIGINT        NULL
)
""".strip(),
    ),
]

connection = warehouse_connection()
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

    # Upgrade an existing baseline without dropping the table or its rows.
    result = statement.executeQuery(
        "SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_SCHEMA='dbo' AND TABLE_NAME='monthly_recall_summary' "
        "AND COLUMN_NAME='aged_recall_count'"
    )
    result.next()
    if not result.getInt(1):
        statement.executeUpdate(
            "ALTER TABLE [dbo].[monthly_recall_summary] ADD [aged_recall_count] BIGINT NULL"
        )
finally:
    statement.close()
    connection.close()

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
