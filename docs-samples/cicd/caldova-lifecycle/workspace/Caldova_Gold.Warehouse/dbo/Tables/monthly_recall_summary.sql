CREATE TABLE [dbo].[monthly_recall_summary] (
    [month_start]          DATE          NOT NULL,
    [classification]       VARCHAR (30)  NOT NULL,
    [reason_category]      VARCHAR (100) NOT NULL,
    [recall_count]         BIGINT        NOT NULL,
    [affected_firm_count]  BIGINT        NOT NULL,
    [ongoing_recall_count] BIGINT        NOT NULL,
    [latest_report_date]   DATE          NULL,
    [aged_recall_count]    BIGINT        NULL
);


GO