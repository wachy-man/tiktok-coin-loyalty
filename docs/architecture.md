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
2. Webhook verifies signature, extracts/unshortens URL, finds Product ID.
   - If the product is already in Showcase (a completed `link_jobs` row with the same `product_id`/normalized URL and an `affiliate_link` exists), reply immediately with that existing affiliate link (no new job, no worker trigger).
   - Otherwise create a `link_jobs` row (`pending`) and reply via Reply Token.
   Right after the reply (new pending job only), it sends a signed OpenBot webhook trigger (`OPENBOT_TRIGGER_URL` + `OPENBOT_TRIGGER_SECRET`, event type `link_job.created`) to wake the Showcase-Linker worker immediately.
   Native signature: `x-openbot-signature: sha256=<hex HMAC-SHA256 of '<timestamp>.<delivery_id>.<exact body bytes>'>` with `x-openbot-timestamp` and `x-openbot-delivery-id`.
3. OpenBot worker claims 1 job via `GET /api/worker/next-job?worker_id=showcase-linker`, adds the product to the channel Showcase, posts `POST /api/worker/complete-job`.
   - Success: `{"job_id": <id>, "status": "completed", "affiliate_link": "<url>"}` -> system pushes the buy-link Flex to the customer.
   - Product cannot be added to Showcase / not eligible: `{"job_id": <id>, "status": "not_eligible", "error_message": "..."}` (or `status":"failed"` with an error containing `not_eligible`/`cannot_add`) -> system pushes the fixed "product not eligible for Coin" message and asks the customer to send another product link.
   - Other failure: `{"job_id": <id>, "status": "failed", "error_message": "..."}` -> system pushes a generic retry-later message and notifies admin.
4. Worker/scraper syncs orders to `POST /api/worker/sync-orders` (idempotent by `tiktok_order_id`).
5. System applies coin transitions (PENDING/AVAILABLE/VOID) into `coin_ledger`.
6. Customer checks balance and redeems rewards in LIFF.

## Config (env)
- `LINE_CHANNEL_SECRET`, `LINE_CHANNEL_ACCESS_TOKEN`
- `DATABASE_URL`, `WORKER_API_KEY`
- `CASHBACK_PERCENTAGE`, `COIN_RATE`, `RETURN_WINDOW_DAYS`
