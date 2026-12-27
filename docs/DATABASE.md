# Database and catalog ingestion · v0.14.0

The [initial migration](../apps/backend/alembic/versions/0001_create_normalized_schema.py) creates **21 application tables** in PostgreSQL. [Revision 0002](../apps/backend/alembic/versions/0002_identity_and_session_security.py) adds authentication sessions and rate windows for 23 tables at that revision. [Revision 0005](DATABASE.md#upgrade-to-0005) brings the total to **24**. Seeding populates the catalog, four diet codes and four original catalog file snapshots. It creates no user, basket, order, conversation or evaluation records. Alembic tracks the revision in its own table.

## Commands

From the repository root, run `python scripts/setup_env.py` on Windows or `python3 scripts/setup_env.py` on Linux once. For the native CLI, use the following commands in PowerShell or Bash. The database can be offline for `validate`.

```sh
docker compose up -d --wait postgres
cd apps/backend
uv sync --locked
uv run alembic upgrade head
uv run alembic check
uv run python -m app.dataset validate --report ../../data/processed/validation.json
uv run python -m app.dataset seed
uv run python -m app.dataset stats
uv run pytest -q
```

Alternatively, from the root use the development containers. The original dataset mounts read-only. Rebuild after migration file changes.

```sh
docker compose up --build -d --wait
docker compose exec -T backend alembic upgrade head
docker compose exec -T backend python -m app.dataset validate
docker compose exec -T backend python -m app.dataset seed
docker compose exec -T backend python -m app.dataset stats
```

Both `validate` and `seed` accept `--source PATH` for a complete alternative v1 directory and `--report FILE.json` for diagnostics outside the source directory. Default input is [twiggy_genie_v1](../twiggy_genie_v1/README.md). The validator prints a JSON report. A successful seed prints database statistics. A validation failure prints a report and exits nonzero before connecting. The optional saved report covers input validation only. Check the seed exit status and statistics for publication success.

### Development reset

**Destructive.** Reset empties all 24 Twiggy tables, including credentials, sessions, rate counters, profiles, order history, logs and archived catalog bytes, in one transaction. It keeps the schema, Alembic revision and original filesystem inputs. No external tables are cascaded. It requires `APP_ENV=development`, a loopback or Compose `postgres` host, and an exact match between the confirmation, configured database and connected database. Check the target before use.

From `apps/backend` for the default development database only, run these commands to reset and repopulate.

```sh
uv run python -m app.dataset reset --confirm twiggy
uv run python -m app.dataset seed
```

Routine imports only need `seed`. Tests run the reset and downgrade inside isolated temporary schemas.

### Upgrade to 0013

[Revision 0013](../apps/backend/alembic/versions/0013_intelligent_memory.py) adds `user_memories` and `conversation_summaries` with Row Level Security enabled, `anon`/`authenticated` grants revoked (when those roles exist), functional deduplication index `uq_user_memories_key`, vector sync tracking (`vector_status`, `embedding_model`), and cascade cleanup on `users`/`conversations`. No `pgvector` extension is required; optional semantic recall uses Pinecone Serverless REST and NVIDIA NIM embeddings.

### Upgrade to 0008

[Revision 0008](../apps/backend/alembic/versions/0008_preferences.py) adds four nullable fields to `user_profiles`. The API validates `preferred_cuisine` and the source ID `preferred_restaurant` against the catalog. PostgreSQL checks `preferred_spice_level` from 0 to 5. The timezone-aware `inference_since` excludes orders placed before or at a reset. Existing users initially have all delivered orders available. [SQL aggregation](PREFERENCES.md#what-counts) needs no backfill or extra service. Downgrading loses saved choices and cutoff timestamps.

### Upgrade to 0007

[Revision 0007](../apps/backend/alembic/versions/0007_chat.py) retains 24 tables. `conversations` gains a JSONB checkpoint, encrypted binary approval, turn claim and timezone-aware update time. `messages.payload` stores public assistant data and metrics. Ordered history and per-attempt metadata are committed with the checkpoint. Restrict access to chat history because reviews contain delivery information. Downgrading removes the checkpoint and payload fields.

### Upgrade to 0006

[Revision 0006](../apps/backend/alembic/versions/0006_order_lifecycle.py) keeps 24 application tables. It adds `accepted` to the two status constraints, backfills `status_changed_at` from each last journal entry and sets the first pending deadline using the default phase durations. A legacy order missing all history receives a current-state entry. Existing v0.6.0 orders catch up from creation when the simulator starts.

The partial `ix_orders_due` index covers pending deadlines and UUIDs. A PostgreSQL trigger validates each transition and appends a unique per-order sequence in the same transaction. Direct writes to history fail. Both terminal states have a null deadline. The migration refuses to downgrade a database containing accepted events because the prior schema cannot represent them. Verify downgrade in a clean disposable schema. See [timing and worker recovery](ORDERS.md#configuration-and-restart-recovery).

### Upgrade to 0005

[Revision 0005](../apps/backend/alembic/versions/0005_secure_checkout.py) adds `checkout_requests`, bringing the total to **24 application tables**. It extends confirmations with bound terms, challenge evidence and invalidation time. Legacy rows without snapshots cannot authorize public placement. `dishes.is_available` defaults to true and survives reimport. Existing v0.5.0 catalogs require migration only. If upgrading from 0003 or earlier, reseed for declaration counts.

### Upgrade to 0004

[Revision 0004](../apps/backend/alembic/versions/0004_cart_policy.py) adds `dishes.declared_allergen_count` and cart fields for extra dietary restrictions and the terms digest of an approved default-budget exception. The existing `spend_limit_paise` stores the explicit order cap. The 23 tables remain in place. **Run the validated seed after upgrading.** A missing count remains unknown. A count of zero is meaningful only when the importer observed a declared empty list. Discovery and cart checks reject missing or inconsistent declarations.

The profile lock serializes cart and address changes for one owner. Active cart rows, item rows and catalog records are read under locks before mutation. Catalog reads in the cart service take a shared lock on the importer's publication lock table. Dropping the new columns would lose active order restrictions. Only test downgrades in isolated schemas.

### Upgrade to 0003

Run `alembic upgrade head` before serving the new routes. [Revision 0003](../apps/backend/alembic/versions/0003_restaurant_hours.py) adds a timezone-aware SQL function shared by catalog reads and a trigger on `orders`. The trigger locks the venue and city, then uses the current wall time to reject placement at a closed restaurant. It also checks restaurant reassignment. Downgrading removes this protection and the function required for discovery. The revision adds no tables or seed data. [Delivery and opening hours](DISCOVERY.md#delivery-and-opening-hours) defines the boundary rules.

### Upgrade to 0002

Run the setup script, rebuild and run `alembic upgrade head` before sending identity traffic. Existing credential-free users are classified as evaluation identities and old addresses start unselected. This migration creates no login credentials. Downgrading removes account credentials and session data and restores required address coordinates. It fails if any coordinates are absent. Test rollback only with disposable data.

## Entity relationships

The diagram shows relationships and selected key columns. Composite foreign keys enforce shared owner or restaurant where summarized by two lines. Entity keys are server-generated UUIDs. The one-to-one profile shares its user's UUID. Association tables use the two participating UUIDs as a composite primary key.

```mermaid
erDiagram
    users ||--o{ auth_sessions : holds
    users ||--o| user_profiles : has
    users {
        uuid id PK
        boolean is_evaluation
        string email UK
        string password_hash
    }
    auth_sessions {
        uuid id PK
        uuid user_id FK
        int generation
        string refresh_digest UK
        timestamptz expires_at
        timestamptz revoked_at
    }
    rate_windows {
        string key PK
        bigint window
        int hits
    }
    diets ||--o{ user_profiles : classifies
    cities ||--o{ user_profiles : scopes
    users ||--o{ addresses : owns
    cities ||--o{ addresses : locates
    users ||--o{ user_allergens : declares
    allergens ||--o{ user_allergens : excludes
    source_files ||--o{ restaurants : documents
    source_files ||--o{ dishes : documents
    cities ||--o{ restaurants : contains
    cuisines ||--o{ restaurants : classifies
    restaurants ||--o{ dishes : serves
    dishes ||--o{ dish_allergens : carries
    allergens ||--o{ dish_allergens : identifies
    users ||--o{ carts : owns
    restaurants |o--o{ carts : supplies
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : selects
    carts ||--o{ checkout_confirmations : previews
    addresses ||--o{ checkout_confirmations : targets
    checkout_confirmations ||--o{ checkout_requests : records
    checkout_confirmations ||--o| orders : authorizes
    users ||--o{ orders : owns
    restaurants ||--o{ orders : fulfills
    orders ||--o{ order_items : snapshots
    dishes ||--o{ order_items : references
    orders ||--o{ order_status_history : records
    users ||--o{ conversations : owns
    conversations ||--o{ messages : contains
    users ||--o{ tool_call_logs : initiates
    conversations |o--o{ tool_call_logs : groups

    restaurants {
        uuid id PK
        string source_id UK
        uuid city_id FK
        uuid cuisine_id FK
        uuid source_file_id FK
    }
    dishes {
        uuid id PK
        string source_id UK
        uuid restaurant_id FK
        uuid source_file_id FK
        int declared_allergen_count
        boolean is_available
        bigint price_paise
    }
    carts {
        uuid id PK
        uuid user_id FK
        uuid restaurant_id FK
        string status
        int version
        bigint spend_limit_paise
        string extra_diet
        string extra_allergens
        string default_approval_digest
    }
    checkout_confirmations {
        uuid id PK
        uuid cart_id FK
        uuid address_id FK
        uuid user_id FK
        uuid restaurant_id FK
        int cart_version
        string token_digest UK
        string terms_digest
        bigint total_paise
        timestamptz expires_at
        jsonb snapshot
        string challenge_digest UK
        timestamptz challenge_expires_at
        timestamptz confirmed_at
        timestamptz additional_confirmed_at
        timestamptz invalidated_at
        timestamptz consumed_at
    }
    checkout_requests {
        uuid id PK
        uuid user_id FK
        uuid confirmation_id FK
        string key_digest
        string request_digest
        string outcome
    }
    orders {
        uuid id PK
        uuid confirmation_id FK, UK
        bigint total_paise
        string status
        timestamptz status_changed_at
        timestamptz next_transition_at
    }
    order_status_history {
        uuid id PK
        uuid order_id FK
        int sequence
        string status
        timestamptz created_at
    }
    order_items {
        uuid id PK
        uuid order_id FK
        uuid dish_id FK
        bigint unit_price_paise
        int quantity
    }
```

## Schema guarantees and limits

| Area | Stored data and invariants |
| --- | --- |
| [Identity](../apps/backend/app/models/identity.py) | One profile per user. Diet and city reference lookup tables. Budget may be absent or nonnegative. A partial unique index allows one default address per owner. Coordinates are both absent or both present and bounded. A user can declare each allergen once |
| Accounts | Evaluation users cannot hold an email or hash. Password accounts require a unique lowercase email and Argon2id hash. Sessions link to one user and record expiry, revocation, generation and at most one current refresh digest. Rate counters use a keyed peer and route digest independent of user IDs |
| [Catalog](../apps/backend/app/models/catalog.py) | Unique source IDs with leading zeros. Cuisine and city use foreign keys. Restaurant name, description, coordinates, rating, availability, band and opening interval survive ingestion. Each dish has one venue, its original name, classification, Jain flag, spice level, prep time, rating and price. Repeated labels remain distinct |
| Carts | A partial unique index on `user_id` where `status='active'` permits historical carts. Each cart can contain one row per dish. Composite references require the same restaurant for cart and dish. A cart without a venue cannot contain items |
| Checkout | Each confirmation refers to the owner's address and cart, cart version, terms digest, unique token digest, amount and decision times. Checks enforce timestamp order and require a second decision before recording consumption above 200,000 paise |
| Retry ledger | A composite foreign key binds the confirmation to the request owner. The key digest is unique per user. Outcomes distinguish preview, challenge, declined and placed |
| [Orders](../apps/backend/app/models/commerce.py) | Unique confirmation per order, with matching owner, venue and total. Snapshot the delivery address and line names and prices. Both item tables require positive quantities. A PostgreSQL trigger rejects updates and deletes on purchased lines, including direct SQL. Status history has a unique sequence per order |
| [Conversations](../apps/backend/app/models/conversation.py) | Ordered messages have a role and unique sequence within their thread. Tool logs contain owner, optional owner-matched conversation, correlation ID, tool, outcome and duration. No arguments or raw tool outputs are required |
| Indexes | Unique lookup codes and source IDs, `lower(name)` equality, city/open/cuisine discovery, restaurant/type/price menu access, reverse allergen joins, checkout expiry and cart version, owner/time history, ordered messages and request IDs |

All instants use `timestamptz`. Opening hours are local wall-clock times, so `18:00-02:00` survives as an overnight interval. Cities default to `Asia/Kolkata`. Prices, totals and limits are `BIGINT` paise. JSON numbers parse as integers or Decimal and CSV numeric fields convert from text. Conversion uses integer division with a remainder check. ₹343 becomes 34,300 paise. A fractional paisa, negative amount, non-finite value, float or overflow fails. A dish price must be positive.

The [checkout service](CHECKOUT.md) locks and revalidates owner, approval, address, policy and canonical prices in PostgreSQL. Failed writes roll back consumption, order, lines, first event, cart changes and retry receipt together. See [transaction tests](../apps/backend/tests/orders/test_orders.py).

## Input, normalization and publication

1. **Read once.** The [validator](../apps/backend/app/dataset/validation.py) reads five named UTF-8 data files with a 4 MiB per-file limit. It checks duplicates, types, ranges, blank values, headers, JSON keys and v1 ID coverage. It validates the 40 intent profiles and expectation shapes separately. Those inputs never seed runtime records.
2. **Compare by ID.** The two JSON catalog arrays are canonical because they retain booleans, numbers and allergen arrays. Parse CSV `True` and `False` explicitly, split semicolon lists, and interpret empty allergen cells as empty arrays. Compare normalized fields independent of row and tag order. Missing, extra, duplicated or conflicting records and broken restaurant references block publication. The v1 coverage checks come from the [source README](../twiggy_genie_v1/README.md) and [observed distributions](DATASET_ANALYSIS.md). A new dataset edition needs its own coverage rules.
3. **Normalize.** [Schema rules](../apps/backend/app/dataset/schema.py) case-fold and normalize spaces, underscores and hyphens in cuisine and allergen codes. For example `South Indian` becomes `south_indian`. Plural peanuts, tree nuts, eggs and soya map to `peanut`, `tree_nut`, `egg` and `soy` respectively. Unsupported tags fail validation. Diet codes are separate from dish types. To extend vocabulary, add reviewed codes and aliases to the v1 contract and tests, then reseed the lookup tables. Future dietary policy must explicitly define eligibility.
4. **Keep originals.** The original folder stays unchanged. `source_files` stores the four exact catalog byte streams once per filename and SHA-256. Each venue and dish references the canonical JSON version. Descriptions are bound as inert text, excluded from diagnostics and configured to raise on implicit ORM loading. Never interpret descriptions or any source string as code, SQL or instructions.
5. **Publish atomically.** The [importer](../apps/backend/app/dataset/store.py) takes a transaction-scoped lock on `source_files` to serialize seed runs. Upserts use stable codes and source IDs, preserve existing UUIDs and skip unchanged rows. It reconciles added and removed allergen associations for imported dishes. Previous source versions are retained. A write error rolls back the archive, catalog and relationships together. Seeding never truncates tables.

## Baseline evidence

The [validation report](dataset-validation.json) records the file hashes, warnings and counts. PostgreSQL returned 120 restaurants, 3,000 dishes, 6 cities, 8 cuisines, 7 allergens, 3,133 dish–allergen pairs, 4 diets and zero orphan dishes. Prices span 9,200–70,600 paise. Two consecutive seed runs produced identical counts.

There were no JSON/CSV conflicts. The source has 430 zero-spice entries outside the documented 1–5 range, 739 repeated name groups within menus and eight suspicious descriptions. Preserve zero as supplied. The warning identifies deviations from the common description template and provides no trust guarantee for other text. All records remain untrusted.

[Database tests](../apps/backend/tests/test_postgres.py) exercise the actual migration in per-test schemas under a transaction-local search path. The test role needs schema creation permission. Tests roll back the outer transaction, including the isolated schema, after each run.
