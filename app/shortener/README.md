# shortener

The demo app for `autoscaling-cache-demo`. Two endpoints (`POST /links`,
`GET /{code}`) that deliberately exercise different tiers — see
`docs/AUTOSCALING_CACHE_PRIMER.md` for why.

## Environment variables

| Var | What |
|---|---|
| `DB_WRITE_HOST` | RDS primary address — `POST /links` writes here |
| `DB_READ_HOST` | RDS read replica address — cache-miss reads land here |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Postgres credentials (see the module's hardening note on Secrets Manager) |
| `REDIS_HOST`, `REDIS_PORT` | ElastiCache endpoint |

## Local run (against your own Postgres + Redis)

```bash
docker build -t shortener .
docker run --rm -p 8000:8000 \
  -e DB_WRITE_HOST=host.docker.internal -e DB_READ_HOST=host.docker.internal \
  -e DB_NAME=shortener -e DB_USER=shortener_app -e DB_PASSWORD=change-me \
  -e REDIS_HOST=host.docker.internal -e REDIS_PORT=6379 \
  shortener

curl -X POST localhost:8000/links -H 'content-type: application/json' -d '{"url":"https://example.com"}'
curl -i localhost:8000/<code-from-above>   # -> 302, and cached in Redis for 300s
```
