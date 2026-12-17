# Kubernetes deployment

**Upgrade 0010 requires downtime.** Follow the [maintenance procedure](production-readiness.md) before invoking Helm.

The Helm chart deploys the API, Celery worker, outbox relay and an Alembic migration job. It expects an existing PostgreSQL database and Redis service. It does not create cloud infrastructure or provision credentials.

## Before installation

- Build the repository's Docker image and publish it to a registry reachable by the cluster.
- Provision PostgreSQL and Redis with backups, restricted network access and suitable TLS settings.
- Create a Kubernetes secret named `lastmile-runtime` in the release namespace. It must contain `DATABASE_URL`, `REDIS_URL` and `DISPATCH_SERVICE_TOKEN`. Use a random service token of at least 32 characters. Keep secret values out of Git and shell history.
- Configure an ingress controller, a TLS certificate secret and rate limits for login and password endpoints. Restrict access to the service credential. It grants operator access to all batch data and metrics.
- Review your privacy, retention and worker-location policies. This prototype still uses synthetic depot zones and a single-depot organisation model.

An example values file can contain non-secret settings.

```yaml
image:
  repository: registry.example.com/lastmile
  tag: "release-1"
runtimeSecret: lastmile-runtime
ingress:
  enabled: true
  host: dispatch.example.com
  tlsSecret: dispatch-tls
  className: nginx
api:
  autoscaling:
    enabled: true
    minReplicas: 2
    maxReplicas: 6
```

HPA requires a working Kubernetes metrics server. Configure `networkPolicy.allowedNamespaces` for the actual ingress and monitoring namespaces. The cluster must enforce NetworkPolicy. Add `imagePullSecrets` if your registry requires them. For OSRM, set `routingMode: osrm` and `osrmUrl` to an accessible, separately prepared OSRM service.

## Install

After creating the namespace and secrets through your secret-management process, run the following with your values file.

```bash
helm lint --strict deploy/helm/lastmile
helm upgrade --install lastmile deploy/helm/lastmile \
  --namespace lastmile --create-namespace \
  -f my-values.yaml --wait --timeout 10m
kubectl -n lastmile get pods,svc,ingress
```

The Helm pre-install and pre-upgrade job runs migrations before application rollout. Back up the database and review migration compatibility before upgrading. Rolling back a Helm release does not reverse database migrations.

Create the first organisation from a trusted API pod with the interactive command below. Replace the deployment name if the Helm release differs.

```bash
kubectl -n lastmile exec -it deploy/lastmile-api -- \
  python -m dispatch_engine.create_organisation \
  --name "My Logistics" --email admin@example.com
```

Open the configured HTTPS host and sign in. The managed profile disables demo credentials and legacy demo routes. Batch and metrics endpoints require the operator service token. Configure your metrics scraper to send it as a bearer token. Health probes do not require a token.

## Validation and limits

The chart has been checked with Helm lint and template rendering. The managed HTTP boundary and organisation workflow have been tested locally. A live Kubernetes rollout, cloud load test and recovery exercise still need to run in your environment.

Before a customer pilot, configure secret rotation, external identity or MFA, ingress rate limits, audit retention, scheduled location cleanup, encrypted backups and monitoring. Test failover and restore. Validate real addresses, inventory, road data and operational results with the customer. The current demo does not include billing, payments, production mobile background tracking or a live traffic feed.
