# NGINX Proxy Manager custom config

| Subdomain   | Service             | Custom config |
|-------------|---------------------|---------------|
| authentik   | Authentik           | None          |
| bazarr      | Bazarr              | `base.conf`   |
| fileflows   | FileFlows           | `base.conf`   |
| cloudbeaver | CloudBeaver         | `base.conf`   |
| forgejo     | Forgejo             | None          |
| grafana     | Grafana             | None          |
| home        | Homepage            | `base.conf`   |
| immich      | Immich              | None          |
| jackett     | Jackett             | `base.conf`   |
| jellyfin    | Jellyfin            | `base.conf`   |
| jellystat   | Jellystat           | `base.conf`   |
| komga       | Komga               | `komga.conf`  |
| nginx       | Nginx Proxy Manager | `base.conf`   |
| pihole      | Pi-hole             | `base.conf`   |
| portainer   | Portainer           | `base.conf`   |
| prometheus  | Prometheus          | `base.conf`   |
| qbittorrent | qBittorrent         | `base.conf`   |
| radarr      | Radarr              | `base.conf`   |
| scrutiny    | Scrutiny            | `base.conf`   |
| seerr       | Seerr               | `base.conf`   |
| sonarr      | Sonarr              | `base.conf`   |
| status      | Uptime Kuma         | `base.conf`   |
| syncthing   | Syncthing           | `base.conf`   |
| truenas     | TrueNAS             | `base.conf`   |
| vaultwarden | Vaultwarden         | None          |
| www         | Website             | None          |
| zerobyte    | Zerobyte            | `base.conf`   |

**None** = public-facing, so no Authentik forward-auth redirect (no custom config needed).

**`base.conf`** = Authentik forward auth.

**`komga.conf`** = same, plus identity headers, kept separate on purpose.
