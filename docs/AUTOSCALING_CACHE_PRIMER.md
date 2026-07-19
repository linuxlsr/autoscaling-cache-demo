# Autoscaling + Cache Primer — How the Shortener Stays Fast Under Load

This is the teaching companion to `autoscaling-cache-demo`. Read it next to
`modules/autoscaling-cache-demo/main.tf` and `app/shortener/app.py` — every
concept here maps to a specific block of code. It targets two SAA-C03 task
statements directly: **3.2 (design high-performing and elastic compute
solutions)** and **3.3 (determine high-performing database solutions)**.

## The problem this solves

A URL shortener's traffic is brutally lopsided: for every one `POST /links`
(someone shortens a URL), there might be thousands of `GET /{code}`
(everyone who clicks the shortened link). Two naive designs both fail here.
Design A — one database, every request hits it — means your write-optimized
primary is doing 99% read work it wasn't sized for, and a traffic spike on
a single popular link can degrade writes for everyone. Design B — a bigger
fixed fleet of app servers "just in case" — either under-provisions for the
spike or pays for idle capacity the rest of the time. This repo's answer:
separate the read path physically (a replica, then a cache in front of the
replica) and let compute capacity track *actual* load instead of a guess.

## The three moving parts, and why each one exists

**Read replica.** `aws_db_instance.read_replica` is a continuously
replicated, read-only copy of the primary (`aws_db_instance.primary`).
Writes are still only valid against the primary — attempting to write to a
replica fails. The app's write path (`POST /links` in `app.py`) connects to
`DB_WRITE_HOST`; the read path connects to `DB_READ_HOST`. This alone gets
you two independent capacity pools: a write spike and a read spike no
longer compete for the same disk I/O and connection limit.

**Cache (read-through).** A replica still costs a real query per request.
Most `GET /{code}` requests are for a small set of popular links — the
"hot set" — so most of that replica load is redundant work answering the
same question repeatedly. `aws_elasticache_cluster.this` sits in front of
the replica: `app.py`'s `redirect()` checks Redis first (`_redis().get(...)`)
and only falls through to the replica on a miss, then populates the cache
(`_redis().setex(...)`) with a 300-second TTL so the next clicks in that
window are served from memory — no database round-trip at all. This is
called **read-through** caching because the *application* owns populating
the cache on a miss, as opposed to a cache that transparently intercepts
every query by itself.

**Elastic compute, scaled on the right metric.** `aws_ecs_service.app` runs
on Fargate — no EC2 instances to patch or right-size by hand, just a
CPU/memory shape per task (`aws_ecs_task_definition.app`: 256 CPU units /
512 MiB). `aws_appautoscaling_policy.requests_per_task` scales the task
count on `ALBRequestCountPerTarget`, not CPU utilization. This matters:
this app is I/O-bound (waiting on Redis/Postgres), so CPU usage stays low
even under heavy load — a CPU-based policy would never trigger, right when
you need more tasks the most. Requests-per-task tracks the thing that's
actually the bottleneck (concurrent connections/requests each task is
juggling), so the service scales out before requests start queuing.

## Request flow, step by step

```
                                          ┌─── cache hit ──────────────┐
                                          │                            │
 Client          ALB           ECS task (Fargate)      ElastiCache     │  RDS read
   |              |                    |                    |         |  replica
   |-- GET /abc123 ---------------->   |                    |         |
   |              |-- forward -------->|                    |         |
   |              |                    |-- GET short:abc123 ---->|    |
   |              |                    |<-- (hit) URL -----------|    |
   |              |<-- 302 Location ---|                            (skipped)
   |<-- 302 -------|                    |
   |                                    |
                                    (cache miss instead)
   |              |                    |-- GET short:abc123 ---->|
   |              |                    |<-- (miss) -------------|
   |              |                    |-- SELECT destination_url ------------>|
   |              |                    |<-- row -------------------------------|
   |              |                    |-- SETEX short:abc123 300 <url> ------>|
   |              |<-- 302 Location ---|
   |<-- 302 -------|
```

Writes take a separate, simpler path straight to the primary:

```
 Client -- POST /links {url} --> ALB --> ECS task --INSERT--> RDS primary
```

## What each resource is for

| Resource | Role in the story |
|---|---|
| `aws_lb` + `aws_lb_target_group` + `aws_lb_listener` | Distributes requests across however many tasks are currently running; the autoscaling policy's metric (`ALBRequestCountPerTarget`) is measured here |
| `aws_ecs_cluster` + `aws_ecs_service` + `aws_ecs_task_definition` | The elastic compute tier — Fargate means no EC2 fleet to manage; the service is what actually gets scaled |
| `aws_appautoscaling_target` + `aws_appautoscaling_policy` | Ties the ECS service's desired count to the ALB's request-per-target metric via target tracking |
| `aws_db_instance.primary` | The only thing `POST /links` ever writes to |
| `aws_db_instance.read_replica` | Continuously replicated read-only copy; the shortener's cache-miss reads land here, never the primary |
| `aws_elasticache_cluster` | The hot-path read cache in front of the replica |
| `aws_iam_role.execution` | Lets Fargate pull the image and ship logs — the standard ECS execution role |
| `aws_iam_role.task` | The *app's own* runtime identity, currently empty — deliberately separate from the execution role so a future real AWS SDK call (e.g. reading a Secrets Manager secret) gets its own least-privilege policy instead of piggybacking on execution permissions |

## Read/write split as a general pattern

The specific technology here (RDS read replica) is one instance of a
broader idea worth naming: **separate your read capacity from your write
capacity whenever the two have different scaling shapes.** The same
reasoning shows up with Aurora read replicas, DynamoDB Global Tables'
eventually-consistent reads, or even application-level CQRS. The tell that
you need it: your read traffic and write traffic grow at different rates,
or a spike in one is degrading the other.

## What this pattern does NOT do

**No cache invalidation on update.** If a link's destination ever changed
after creation (this demo never updates one, only creates), the cached
entry would keep serving the stale URL for up to 300 seconds. A production
version would delete the cache key on update, not just rely on TTL expiry.
**No HTTPS.** The ALB listener in this module is plain HTTP on port 80 —
adding an ACM certificate + HTTPS listener is a small, deliberately
out-of-scope addition here so the demo stays focused on the
compute/cache/database story. **No Multi-AZ on the primary.** A single-AZ
RDS instance is an availability gap (Task 3.3's Availability Zone
knowledge point is exactly about this trade-off) — turned off here purely
for demo cost, not because Multi-AZ isn't the right call for anything that
outlives a lab. **Plaintext DB password.** Called out already in the
Terraform: `var.db_password` rides in a plain container `environment`
entry. Anyone with `ecs:DescribeTaskDefinition` can read it. Swap it for a
`secrets` block referencing an `aws_secretsmanager_secret_version` ARN, and
grant `secretsmanager:GetSecretValue` to `aws_iam_role.task` (not the
execution role) to fix this properly.

## Cost + teardown

Every resource here bills continuously while it exists — this is a
teardown-after-use lab, not a standing service (`docs/SPEC.md` sec 10).
`skip_final_snapshot = true` on both RDS instances means `terraform
destroy` doesn't leave an orphaned snapshot behind still costing storage.
Log retention is capped at 7 days. There is no NAT gateway or VPC in this
module — it composes with an existing one via `var.app_subnet_ids` etc., so
before applying, confirm those subnets already have the routes this needs
(NAT for the app subnets, an internet gateway for the public ones) rather
than discovering a routing gap at `terraform apply` time.

## Glossary

- **Read replica** — a continuously updated, read-only copy of a primary
  database instance; writes must go to the primary.
- **Read-through cache** — a cache the application itself populates on a
  miss, as opposed to one that transparently intercepts every query.
- **Target tracking scaling** — an autoscaling policy type that adjusts
  capacity to hold a chosen metric near a target value, rather than
  reacting to fixed alarm thresholds.
- **ALBRequestCountPerTarget** — the average number of requests each
  registered target (task) received in the sampling window; a proxy for
  per-task load that doesn't depend on the workload being CPU-bound.
- **Fargate** — the serverless compute engine for ECS; no EC2 instances to
  provision or patch, just a CPU/memory shape per task.
- **Execution role vs. task role** — the execution role is what lets ECS
  itself pull the image and ship logs; the task role is what the
  *application code* is allowed to do against the AWS API. Conflating them
  is a common over-privilege mistake.
