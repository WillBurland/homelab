# Secrets

Non-secret environment variables are committed in stack files.

The following secrets must be injected via Portainer at deployment time.
If an entry doesn't have a description, then its a standard secret/key, refer to online docs.

## Applications

| Variable          | Description |
|-------------------|-------------|
| `ZEROBYTE_SECRET` | -           |

## Authentication

| Variable               | Description |
|------------------------|-------------|
| `AUTHENTIK_SECRET_KEY` | -           |

## Development

None.

## Logging

| Variable              | Description               |
|-----------------------|---------------------------|
| `GRAFANA_AUTH_SECRET` | Grafana Authentik secret  |

## Media

| Variable              | Description |
|-----------------------|-------------|
| `BAZARR_API_KEY`      | Metrics     |
| `JELLYSTAT_SECRET`    | -           |
| `QBITTORRENT_API_KEY` | Metrics     |
| `RADARR_API_KEY`      | Metrics     |
| `SONARR_API_KEY`      | Metrics     |

## Networking

| Variable                  | Description |
|---------------------------|-------------|
| `CLOUDFLARE_TUNNEL_TOKEN` | -           |
| `PIHOLE_PASSWORD`         | Metrics     |
| `TAILSCALE_AUTHKEY`       | -           |

## System

| Variable                     | Description     |
|------------------------------|-----------------|
| `WATCHTOWER_DISCORD_WEBHOOK` | Token@WebhookID |
| `WATCHTOWER_METRICS_TOKEN`   | -               |
