# Telegram bot

## Free setup

This bot runs as a Render Free web service using Telegram webhooks and Neon Free PostgreSQL.

1. Create a Neon Free PostgreSQL project. Its free plan is $0 and does not require a credit card; stay within the included quotas.
2. Copy the PostgreSQL connection string from Neon.
3. In Render, set the environment variables:
   - `BOT_TOKEN`: token from BotFather
   - `DATABASE_URL`: Neon PostgreSQL connection string
   - `ADMIN_IDS`: your numeric Telegram user ID
   - `SUPPORT_USERNAME`: support username, for example `@your_support`
4. Deploy the service.

Do not paste tokens or database connection strings into chats or commit them to GitHub.

## Free-tier limitations

Render Free web services sleep after 15 minutes without inbound traffic and take about a minute to wake. They have an ephemeral filesystem, so this bot stores purchases and keys in Neon PostgreSQL rather than a local SQLite file. Neon Free has usage limits; if its monthly compute or network allowance is exhausted, database compute pauses until the next billing period. Keep an eye on the provider dashboard.

Telegram Stars are used only for purchases inside Telegram. They do not pay for hosting.
