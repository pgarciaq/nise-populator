# nise-populator
A python application for deploying populated nise data for cloud providers


## Development

To get started developing with nise-populator first clone a local copy of the git repository:
```
git clone https://github.com/project-koku/nise-populator.git
````

This project is developed uses Pipenv. Many configuration settings can be read in from a ``.env`` file. To configure, do the following:

1. Copy `example.env` into a `.env`
2. Obtain AWS, Azure, GCP and Insights values and update the following in your `.env`:
```
AWS_ACCESS_KEY_ID=AWS_ACCESS_KEY
AWS_SECRET_ACCESS_KEY=AWS_SECRET_KEY

AZURE_STORAGE_ACCOUNT=AZURE_STORAGE_ACCOUNT
AZURE_STORAGE_CONNECTION_STRING=AZURE_STORAGE_CONNECTION_STRING

INSIGHTS_USER=INSIGHTS_USER
INSIGHTS_PASSWORD=INSIGHTS_PASSWORD
INSIGHTS_URL=INSIGHTS_URL
HCC_SERVICE_ACCOUNT_ID=HCC_SERVICE_ACCOUNT_ID
HCC_SERVICE_ACCOUNT_SECRET=HCC_SERVICE_ACCOUNT_SECRET
HCC_TOKEN_URL=HCC_TOKEN_URL


GCP_DATASET=GCP_DATASET
GCP_PROJECT_ID=GCP_PROJECT_ID
GOOGLE_APPLICATION_CREDENTIALS=/path/to/creds.json

```
3. Then project dependencies and a virtual environment can be created using :
```
pipenv install --dev
```
4. To activate the virtual environment run :
```
    pipenv shell
```
5. Install the pre-commit hooks for the repository :
```
pre-commit install
```

## Deploying to OpenShift

### SaaS (ClowdApp)

The `nise-populator` runs as a *CronJob* on OpenShift creating data daily. You can deploy it to OpenShift as follows:

1. Login to OpenShift
```
oc login
```
2. Select your project
```
oc project koku
```
3. Copy `openshift/example.parameters.properties` into a `openshift/parameters.properties`
4. Update the values within `openshift/parameters.properties`
5. Create OpenShift resources
```
oc process --param-file openshift/parameters.properties  -f openshift/ |  oc create -f -
```

_Note:_ Delete OpenShift resources with the following command:
```
oc process --param-file openshift/parameters.properties  -f openshift/ |  oc delete -f -
```

### On-Prem (Kubernetes CronJob)

For on-prem deployments using the
[cost-onprem](https://github.com/RedHatInsights/cost-onprem-chart) Helm chart,
use the Kubernetes manifests in `deploy/onprem/`:

```bash
NAMESPACE=cost-onprem

# Apply manifests
oc apply -f deploy/onprem/secret.yaml -n $NAMESPACE
oc apply -f deploy/onprem/configmap.yaml -n $NAMESPACE
oc apply -f deploy/onprem/pvc.yaml -n $NAMESPACE
oc apply -f deploy/onprem/networkpolicy.yaml -n $NAMESPACE
oc apply -f deploy/onprem/cronjob.yaml -n $NAMESPACE

# Trigger an immediate test run
oc create job nise-populator-manual --from=cronjob/nise-populator -n $NAMESPACE
oc logs -f job/nise-populator-manual -n $NAMESPACE
```

The on-prem deployment authenticates via Keycloak (OAuth2 client credentials
grant) through the Envoy gateway. See
[`deploy/onprem/README.md`](deploy/onprem/README.md) for full setup
instructions including Keycloak service account configuration.

Key differences from SaaS:

| | SaaS | On-Prem |
|---|---|---|
| Deployment | ClowdApp CronJob | Kubernetes CronJob |
| Auth | HCC service account | Keycloak service account |
| Token scope | `api.console` | Empty (`""`) |
| Source registration | External (Platform Sources) | Optional auto-registration |
| Supported providers | AWS, Azure, GCP, OCP | OCP only |

## Configuration

### Environment Variables

| Variable | Description | Required |
|---|---|---|
| `INSIGHTS_URL` | Upload endpoint URL | Yes |
| `INSIGHTS_USER` | Basic auth username (legacy) | No (use HCC instead) |
| `INSIGHTS_PASSWORD` | Basic auth password (legacy) | No (use HCC instead) |
| `HCC_SERVICE_ACCOUNT_ID` | OAuth2 client ID | Yes (for HCC/Keycloak auth) |
| `HCC_SERVICE_ACCOUNT_SECRET` | OAuth2 client secret | Yes (for HCC/Keycloak auth) |
| `HCC_TOKEN_URL` | OAuth2 token endpoint | Yes (for HCC/Keycloak auth) |
| `HCC_TOKEN_SCOPE` | OAuth2 scope (set `""` for Keycloak) | No (default: `api.console`) |
| `POPULATE_SOURCES` | Comma-separated provider types | No (default: `AWS,Azure,OCP,GCP`) |
| `SOURCES_CONFIG` | Inline YAML sources configuration | No (uses `default_sources.yaml`) |
| `AUTO_REGISTER_SOURCE` | Auto-register cluster as Koku source | No (default: `false`) |
| `KOKU_API_URL` | Koku API base URL (for source registration) | No (derived from `INSIGHTS_URL`) |

### Source Auto-Registration

When `AUTO_REGISTER_SOURCE=true`, nise-populator will automatically register the
cluster UUID as an OCP source in the Koku API before uploading data. This is
idempotent — if a source with the same `cluster_id` already exists, registration
is skipped.

This is primarily useful for on-prem deployments where sources are not managed
by an external Platform Sources service. On SaaS, leave this set to `false`
(the default).

### Data Continuity

**Use the same static YAML file across all CronJob runs.** Each run generates
1 day of data. The ROS recommendation engine builds recommendations from
multiple days of data for the same containers. Changing the workload definition
between runs causes old containers to become orphaned and new containers to
start with no history.
