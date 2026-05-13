# gcloud

Internal-only shared Google Cloud stack for local services on `hetzner_net`.

## What this stack does

- exposes a private HTTP API for approved Google Cloud operations
- centralizes service-account credentials outside app repos
- keeps runtime off Traefik and without public ports
- supports V1 operations:
  - `POST /fcm/send`
  - `POST /gcs/upload`
  - `POST /pubsub/publish`
  - `GET /healthz`

## Layout

- `docker-compose.yml`: runtime and opt-in admin utility service
- `app/`: FastAPI runtime implementation
- `.env.example`: config contract for project aliases, bucket aliases, topic aliases, and caller tokens

## Runtime model

- `gcloud-api`: always-on internal API service
- `gcloud-admin`: opt-in Cloud SDK container for manual bootstrap and diagnostics

The runtime joins:

- `hetzner_net`: shared internal network used by other stacks
- `gcloud_internal`: optional private network for future sidecars/workers

## Security model

- bearer-token auth per caller stack
- service-account files mounted read-only into `/run/secrets/...`
- no Traefik labels
- no public ports
- read-only root filesystem in runtime container

## Setup

1. Copy `.env.example` to `.env`.
2. Replace the placeholder tokens, bucket names, topic names, and secret paths.
3. Put service-account JSON files under a central host path such as `/srv/secrets/gcloud/`.
4. Start the stack:

```bash
docker compose up -d --build
```

5. Optional admin shell:

```bash
docker compose --profile admin run --rm gcloud-admin bash
```

## Config contract

`PROJECTS_JSON`

- maps logical aliases to `project_id`, `credential_file`, and allowed `capabilities`
- recommended aliases in V1:
  - `fcm_chat`
  - `fcm_dpc`
  - `fcm_barion`
  - `gcs_default`
  - `pubsub_default`

`BUCKETS_JSON`

- maps whitelisted bucket aliases to:
  - bucket name
  - backing project alias
  - allowed object prefixes
  - optional signed URL TTL

`TOPICS_JSON`

- maps whitelisted topic aliases to:
  - backing project alias
  - topic name

`CALLER_TOKENS_JSON`

- maps caller stack names to static bearer tokens

## API examples

Health:

```bash
curl http://gcloud-api:8080/healthz
```

FCM:

```bash
curl -X POST http://gcloud-api:8080/fcm/send \
  -H "Authorization: Bearer REPLACE_ME" \
  -H "Content-Type: application/json" \
  -d '{
    "project_alias": "fcm_chat",
    "token": "DEVICE_TOKEN",
    "notification": {"title": "Hello", "body": "World"},
    "data": {"event": "catalog_changed"}
  }'
```

Mozzart (topic `mozzart_purchase_orders`; bearer mora odgovarati ključu `mozzart` u `CALLER_TOKENS_JSON`):

```bash
curl -X POST http://gcloud-api:8080/fcm/send \
  -H "Authorization: Bearer REPLACE_ME_MOZZART_CALLER" \
  -H "Content-Type: application/json" \
  -d '{
    "project_alias": "fcm_barion",
    "topic": "mozzart_purchase_orders",
    "notification": {"title": "Test", "body": "Mozzart FCM"},
    "data": {"type": "purchase_order_sent", "purchase_order_id": "0", "supplier_name": "Test"}
  }'
```

GCS upload:

```bash
curl -X POST http://gcloud-api:8080/gcs/upload \
  -H "Authorization: Bearer REPLACE_ME" \
  -H "Content-Type: application/json" \
  -d '{
    "bucket_alias": "app_uploads",
    "object_key": "mozart/example.txt",
    "text_content": "hello",
    "content_type": "text/plain"
  }'
```

Pub/Sub publish:

```bash
curl -X POST http://gcloud-api:8080/pubsub/publish \
  -H "Authorization: Bearer REPLACE_ME" \
  -H "Content-Type: application/json" \
  -d '{
    "topic_alias": "events",
    "data": "aGVsbG8="
  }'
```

## Runbook

### Rotate service accounts

1. Create or rotate the target service account key using `qubitsecured@gmail.com` only for administration.
2. Replace the JSON file under `/srv/secrets/gcloud/...`.
3. Restart `gcloud-api`.
4. Confirm `GET /healthz` succeeds and run a smoke test against the affected alias.

### Add a new caller stack

1. Generate a new long random bearer token.
2. Add it to `CALLER_TOKENS_JSON`.
3. Add the same token to the caller stack `.env`.
4. Restart `gcloud-api`.

### Add a new bucket or topic alias

1. Update `BUCKETS_JSON` or `TOPICS_JSON`.
2. Ensure the referenced project alias has the required capability and IAM roles.
3. Restart `gcloud-api`.
4. Smoke test the alias from an approved caller stack.

### Validate access with `gcloud-admin`

Use the admin profile container for one-off checks, for example:

```bash
docker compose --profile admin run --rm \
  -e GOOGLE_APPLICATION_CREDENTIALS=/run/secrets/gcs_default.json \
  gcloud-admin gcloud auth activate-service-account --key-file=/run/secrets/gcs_default.json
```

## Notes

- the runtime does not require `gcloud auth login`
- callers must specify explicit aliases; the service does not infer project or topic choices
- Pub/Sub is publish-only in V1; a worker can be added later on `gcloud_internal`
