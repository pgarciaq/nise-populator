# Nise Populator Documentation Index

Welcome to the Nise Populator documentation!

## Deployment

- **SaaS (ClowdApp)**: Deploy using `deploy/clowdapp.yaml` on console.redhat.com
  infrastructure. Uses HCC service account credentials.
- **On-Prem (Kubernetes CronJob)**: Deploy using `deploy/onprem/` manifests on
  any OpenShift cluster running the cost-onprem Helm chart. Uses Keycloak
  service account credentials. See [`deploy/onprem/README.md`](../deploy/onprem/README.md)
  for full setup instructions.

## Key concepts

### Source auto-registration

When `AUTO_REGISTER_SOURCE=true`, nise-populator automatically registers the
cluster UUID as an OCP source in the Koku API before uploading data. This is
idempotent and primarily useful for on-prem deployments where sources are not
managed by an external Platform Sources service.

### Data continuity across CronJob runs

Each CronJob run generates 1 day of data. For ROS recommendations to be
meaningful, the recommendation engine needs multiple days of data for the same
containers. **Use the same static YAML file across all runs.**

Changing the workload definition between runs causes:

- Old containers become orphaned with stale recommendations
- New containers start fresh with no history
- Percentile bands need 3+ days of data to stabilize

Adding more containers to an existing YAML is safe — existing containers keep
their history.

### Authentication

| Mode | Auth mechanism | Env vars |
|---|---|---|
| SaaS | HCC service account (client credentials grant) | `HCC_SERVICE_ACCOUNT_ID`, `HCC_SERVICE_ACCOUNT_SECRET`, `HCC_TOKEN_URL` |
| On-prem | Keycloak service account (client credentials grant) | Same env vars, but pointing to Keycloak endpoints |
| Legacy | Basic auth (deprecated) | `INSIGHTS_USER`, `INSIGHTS_PASSWORD` |

Both SaaS and on-prem use the same OAuth2 client credentials grant flow. The
only difference is the token URL and scope configuration.
