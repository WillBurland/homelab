# Roadmap

## Todo Next

- [ ] **MIGRATE** - Forgejo Postgres 14 (EOL) to a supported version.
- [ ] **CONFIG** - Grafana dashboards for all Prometheus targets.
- [ ] **CONFIG** - Grafana alerts for critical metrics.

## Future Ideas

- [ ] **RESEARCH** - Non-native OIDC integration for services using forward-auth.
- [ ] **CONFIG** - Separate/restrict Docker networks.
- [ ] **CONFIG** - Restrict volume mounts to read-only if applicable.
- [ ] **DEPLOY** - Automated major release RSS notifications.
- [ ] **DEPLOY** - Home Assistant.
- [ ] **RESEARCH** - Fail2Ban.

## Done

- [x] **DEPLOY** - Initial configuration & deployment.
- [x] **MIGRATE** - Jellyseerr to Seerr.
- [x] **DEPLOY** - Watchtower (modern fork).
- [x] **CONFIG** - Assign containers auto-update strategies.
- [x] **DEPLOY** - Zerobyte.
- [x] **DEPLOY** - Forgejo.
- [x] **DEPLOY** - Personal website.
- [x] **DEPLOY** - Authentik.
- [x] **MIGRATE** - Cloudflare Zero Trust/OAuth to Authentik OIDC.
- [x] **CONFIG** - Container healthchecks where not provided in base image.
- [X] **DEPLOY** - Exporters for relevant services.
- [X] **CONFIG** - Prometheus scraping for all exporters.
- [X] **MIGRATE** - Raw Docker Socket mounts to Docker Socket Proxy container where possible.
- [X] **CONFIG** - Remove any unnecessary host port exposure, use Docker DNS when possible.
- [X] **BUILD** - Manual major release checking script.
