# Secrets Management

## Storage tiers

| Secret type | Storage |
|---|---|
| Platform bootstrap (DB URL, Redis, JWT keys) | Environment variables / compose secrets |
| Tenant provider API keys | Encrypted at rest in PostgreSQL (Fernet with `ENCRYPTION_KEY`), managed via admin dashboard |
| Integration credentials (Magento etc.) | Encrypted at rest, per store |

## Rules

1. `.env` files are gitignored; `.env.example` documents every variable.
2. Production requires explicitly set secrets; missing values fail startup.
3. API responses never return plaintext secrets — only masked previews
   (`sk-…abcd`) plus last-rotated metadata.
4. Rotation and deletion are first-class operations (Phase 3 endpoints).
5. Logs are scrubbed of secret-shaped values by the logging layer.
