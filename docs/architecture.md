# TikTok Coin Loyalty - Architecture

## Business rules (must not break)
- Closed-loop coin only: redeem rewards only. No cash-out / transfer / THB exchange.
- Coin ledger is source of truth: no single balance field. Every movement is a row in `coin_ledger`.
- Atomic DB transactions for redeem (deduct coins + reserve stock/code) and order coin transitions.
- Coin lifecycle: `PENDING` -> `AVAILABLE` (after COMPLETED + return window) or `VOID` (cancel/refund).
- Coin formula: `Coins = Actual_Commission * Cashback_Percentage * Coin_Rate` (configurable).
- Order attribution: support Order ID claim (fallback when no sub_id).

## Core flow
1. Customer sends TikTok link in LINE OA.
2. Webhook verifies signature, extracts/unshortens URL, finds Product ID, creates `link_jobs` row, replies via Reply Token.
3. OpenBot worker polls `GET /api/worker/next-job`, creates affiliate link, posts `POST /api/worker/complete-job`.
4. Worker/scraper syncs orders to `POST /api/worker/sync-orders` (idempotent by `tiktok_order_id`).
5. System applies coin transitions (PENDING/AVAILABLE/VOID) into `coin_ledger`.
6. Customer checks balance and redeems rewards in LIFF.

## Config (env)
- `LINE_CHANNEL_SECRET`, `LINE_CHANNEL_ACCESS_TOKEN`
- `DATABASE_URL`, `WORKER_API_KEY`
- `CASHBACK_PERCENTAGE`, `COIN_RATE`, `RETURN_WINDOW_DAYS`
