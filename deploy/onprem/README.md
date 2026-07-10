# nise-populator On-Prem Deployment

Deploy nise-populator as a Kubernetes CronJob on an on-prem OpenShift cluster
running the [cost-onprem](https://github.com/RedHatInsights/cost-onprem-chart)
Helm chart. Generates synthetic OCP cost data on a recurring schedule and
uploads it through the Cost Management pipeline.

## Prerequisites

- OpenShift cluster with the cost-onprem Helm chart deployed
- Keycloak (RHBK) configured with a service account for nise-populator
- `oc` CLI authenticated to the cluster
- nise-populator container image built and pushed to the cluster registry

## Quick start

```bash
NAMESPACE=cost-onprem

# 1. Edit the secret with your Keycloak credentials
oc apply -f secret.yaml -n $NAMESPACE
# Then populate: oc edit secret nise-populator-credentials -n $NAMESPACE

# 2. Edit the ConfigMap: set cluster_id, adjust schedule if needed
oc apply -f configmap.yaml -n $NAMESPACE

# 3. Create the PVC (resize if using large workloads)
oc apply -f pvc.yaml -n $NAMESPACE

# 4. Apply NetworkPolicy (if needed)
oc apply -f networkpolicy.yaml -n $NAMESPACE

# 5. Deploy the CronJob
oc apply -f cronjob.yaml -n $NAMESPACE

# 6. Trigger an immediate run to verify
oc create job nise-populator-manual --from=cronjob/nise-populator -n $NAMESPACE

# 7. Watch the job
oc logs -f job/nise-populator-manual -n $NAMESPACE
```

## Keycloak service account setup

The on-prem deployment uses a centralized Envoy gateway that validates JWTs
from Keycloak and injects `X-Rh-Identity` headers. nise-populator authenticates
using the OAuth2 client credentials grant.

### Step 1: Create a Keycloak client

In your Keycloak realm (e.g., `cost-management`):

1. **Clients → Create client**
   - Client ID: `nise-populator`
   - Client type: OpenID Connect
   - Client authentication: ON (confidential)

2. **Capability config**
   - Service accounts roles: ON (enables client credentials grant)
   - All other toggles: OFF

3. **Credentials tab**
   - Copy the **Client secret** — you will need it for the Kubernetes Secret

### Step 2: Add required protocol mappers

The Envoy gateway extracts `org_id` and `account_number` from the JWT to build
the `X-Rh-Identity` header. These claims must be present in the access token.

Go to **Client scopes → `nise-populator-dedicated`** (auto-created) → **Add mapper → By configuration → Hardcoded claim**:

| Mapper name | Token claim name | Claim value | Add to access token |
|---|---|---|---|
| `org_id` | `org_id` | `1234567` | ON |
| `account_number` | `account_number` | `10001` | ON |

> **CRITICAL**: Use bare `1234567` for `org_id`, NOT `org1234567`.
> Koku prepends `org` to create the tenant schema name. Using `org1234567`
> creates schema `orgorg1234567` which does not exist.

Optional but recommended mappers:

| Mapper name | Token claim name | Claim value |
|---|---|---|
| `preferred_username` | `preferred_username` | `nise-populator` |
| `email` | `email` | `nise-populator@example.com` |

### Step 3: Populate the Kubernetes Secret

```bash
oc patch secret nise-populator-credentials -n cost-onprem --type merge -p '{
  "stringData": {
    "hcc-service-account-id": "nise-populator",
    "hcc-service-account-secret": "YOUR_CLIENT_SECRET",
    "hcc-token-url": "https://YOUR_KEYCLOAK_ROUTE/realms/YOUR_REALM/protocol/openid-connect/token",
    "insights-url": "https://YOUR_GATEWAY_ROUTE/api/ingress/v1/upload"
  }
}'
```

## Configuration

### ConfigMap (`nise-populator-config`)

| Key | Description | Default |
|---|---|---|
| `populate-sources` | Provider types to generate data for | `OCP` |
| `auto-register-source` | Auto-register cluster UUID as Koku source | `true` |
| `hcc-token-scope` | OAuth2 scope (empty for Keycloak) | `""` |
| `sources-config` | YAML defining cluster(s) and workload files | See below |

### Sources config

```yaml
sources:
  - ocp_onprem:
      type: OCP
      cluster_id: YOUR_CLUSTER_UUID
      static-file: ocp_on_premise.yaml
```

- `cluster_id`: UUID for the simulated cluster. Use a consistent UUID across
  all runs for data continuity (see [Data continuity](#data-continuity)).
- `static-file`: Name of the workload definition YAML. Built-in options are in
  `static-files/`. For custom workloads, mount your YAML via ConfigMap or PVC.

### Schedule

Edit `spec.schedule` in `cronjob.yaml`:

| Use case | Schedule | Description |
|---|---|---|
| Daily smoke test | `0 3 * * *` | Default: once daily at 3 AM UTC |
| Simulate CMMO default | `0 */6 * * *` | Every 6 hours (CMMO default cycle) |
| Stress test | `0 * * * *` | Every hour (CMMO minimum cycle) |

### Resource sizing

| Workload size | Memory limit | PVC size |
|---|---|---|
| 25 containers (built-in) | 512Mi | 1 GiB |
| 1K containers | 1 GiB | 5 GiB |
| 10K containers | 2 GiB | 30 GiB |
| 20K containers | 3 GiB | 60 GiB |
| 100K containers | 4 GiB | 150 GiB |

Adjust `resources.limits.memory` in `cronjob.yaml` and `resources.requests.storage`
in `pvc.yaml` to match your workload.

## Data continuity

**Use the same static YAML file across all CronJob runs.**

Each run generates 1 day of data (`end_date - 1 day` to `end_date`). The ROS
recommendation engine builds recommendations from multiple days of data for the
same containers. Data quality depends on consistency:

- **Same YAML every run** → digest keys match → data accumulates → recommendations
  improve over time (3+ days needed for stable percentile bands)
- **Changed YAML between runs** → old containers become orphaned (stale
  recommendations), new containers start fresh (no history)

**Safe change**: Adding more containers to an existing YAML preserves history
for existing containers. New containers start fresh.

## Troubleshooting

### Job fails with "Failed to obtain bearer token"

Check Keycloak credentials:
```bash
# Test the token endpoint directly
curl -s -X POST \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "client_id=nise-populator&client_secret=YOUR_SECRET&grant_type=client_credentials" \
  "https://YOUR_KEYCLOAK_ROUTE/realms/YOUR_REALM/protocol/openid-connect/token" | python3 -m json.tool
```

### Data uploaded but not processed

Check the Koku listener for rejections:
```bash
oc logs -l app.kubernetes.io/component=listener -n cost-onprem --tail=50 | grep -i "unexpected\|reject"
```

If you see "Received unexpected OCP report", the cluster UUID is not registered
as a source. Set `auto-register-source: "true"` in the ConfigMap, or register
manually:
```bash
IDENTITY=$(echo -n '{"identity":{"account_number":"10001","org_id":"1234567",...}}' | base64 -w0)
KOKU_POD=$(oc get pods -l app.kubernetes.io/component=cost-api -o jsonpath='{.items[0].metadata.name}' -n cost-onprem)
oc exec -n cost-onprem $KOKU_POD -c koku-api -- curl -s -X POST \
  -H "x-rh-identity: $IDENTITY" -H "Content-Type: application/json" \
  -d '{"name":"nise-populator","source_type":"OCP","authentication":{"credentials":{"cluster_id":"YOUR_UUID"}},"billing_source":{"data_source":{}}}' \
  http://localhost:8000/api/cost-management/v1/sources/
```

### Job stuck or OOM

Increase resource limits in `cronjob.yaml`. Check the sizing guide above for
your workload size.

### PVC full

Nise generates temporary data on the PVC during each run. If the PVC fills up,
increase its size:
```bash
oc patch pvc nise-populator-data -n cost-onprem -p '{"spec":{"resources":{"requests":{"storage":"30Gi"}}}}'
# Restart the job (delete and recreate) for filesystem resize
```
