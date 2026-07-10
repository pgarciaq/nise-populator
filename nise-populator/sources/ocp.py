import logging
import os
from datetime import timedelta
import requests
from nise.report import ocp_create_report

from sources.source import Source

LOG = logging.getLogger(__name__)


class OCP(Source):
    """Defining the OCP source class."""

    CLUSTER_ID = "cluster_id"

    def __init__(self, **kwargs):
        """Initialize the source with configuration data."""
        self.kwargs = kwargs
        self.insights_user = os.environ.get("INSIGHTS_USER")
        self.insights_password = os.environ.get("INSIGHTS_PASSWORD")
        self.insights_url = os.environ.get("INSIGHTS_URL")
        self.hcc_service_account_id = os.environ.get("HCC_SERVICE_ACCOUNT_ID")
        self.hcc_service_account_secret = os.environ.get(
            "HCC_SERVICE_ACCOUNT_SECRET"
        )
        self.hcc_token_url = os.environ.get(
            "HCC_TOKEN_URL",
            "https://sso.redhat.com/auth/realms/redhat-external/protocol/openid-connect/token",
        )
        self.hcc_token_scope = os.environ.get("HCC_TOKEN_SCOPE", "api.console")
        self.auto_register_source = os.environ.get(
            "AUTO_REGISTER_SOURCE", "false"
        ).lower() in ("true", "1", "yes")
        self.koku_api_url = os.environ.get("KOKU_API_URL")
        self.cluster_id = kwargs.get(self.CLUSTER_ID)
        self.static_file = kwargs.get(self.STATIC_FILE)
        super().__init__(**kwargs)

    @staticmethod
    def get_source_type():
        """Returns the source type for the factory."""
        return "OCP"

    def check_configuration(self):
        """Determine if source is properly configured for access."""
        if self.insights_url and (
            (self.insights_user and self.insights_password)
            or (
                self.hcc_service_account_id and self.hcc_service_account_secret
            )
        ):
            return True
        return False

    def _get_bearer_token(self):
        """Obtain a bearer token via OAuth2 client credentials grant."""
        token_data = (
            f"client_id={self.hcc_service_account_id}"
            f"&client_secret={self.hcc_service_account_secret}"
            "&grant_type=client_credentials"
        )
        if self.hcc_token_scope:
            token_data += f"&scope={self.hcc_token_scope}"

        resp = requests.post(
            self.hcc_token_url,
            data=token_data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()["access_token"]

    def _get_koku_sources_url(self):
        """Derive the Koku sources API URL.

        Uses KOKU_API_URL if set, otherwise derives from INSIGHTS_URL
        by replacing the ingress path with the Koku API sources path.
        """
        if self.koku_api_url:
            base = self.koku_api_url.rstrip("/")
            return f"{base}/api/cost-management/v1/sources/"

        ingress_suffix = "/api/ingress/v1/upload"
        if self.insights_url and self.insights_url.rstrip("/").endswith(ingress_suffix.rstrip("/")):
            base = self.insights_url.rstrip("/")[: -len(ingress_suffix)]
            return f"{base}/api/cost-management/v1/sources/"

        LOG.warning("Cannot derive Koku API URL from INSIGHTS_URL=%s", self.insights_url)
        return None

    def _source_exists(self, sources_url, headers):
        """Check if a source with this cluster_id already exists."""
        try:
            resp = requests.get(
                sources_url,
                headers=headers,
                params={"name": self.cluster_id},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json().get("data", [])
            for source in data:
                auth = source.get("authentication", {})
                creds = auth.get("credentials", {}) if isinstance(auth, dict) else {}
                if creds.get("cluster_id") == self.cluster_id:
                    return True
        except Exception:
            LOG.exception("Error checking if source exists for cluster_id=%s", self.cluster_id)
        return False

    def _register_source(self, sources_url, headers):
        """Register this cluster_id as an OCP source in the Koku API."""
        short_id = self.cluster_id[:8] if self.cluster_id else "unknown"
        payload = {
            "name": f"nise-populator-{short_id}",
            "source_type": "OCP",
            "authentication": {
                "credentials": {"cluster_id": self.cluster_id}
            },
            "billing_source": {"data_source": {}},
        }
        resp = requests.post(
            sources_url,
            json=payload,
            headers=headers,
            timeout=30,
        )
        resp.raise_for_status()
        LOG.info("Registered OCP source for cluster_id=%s", self.cluster_id)

    def register_source(self):
        """Idempotent source registration: create only if missing."""
        if not self.cluster_id:
            LOG.warning("Cannot register source: no cluster_id configured")
            return

        sources_url = self._get_koku_sources_url()
        if not sources_url:
            LOG.warning("Cannot register source: unable to determine Koku API URL")
            return

        try:
            token = self._get_bearer_token()
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            }
        except Exception:
            LOG.exception("Failed to obtain bearer token for source registration")
            return

        if self._source_exists(sources_url, headers):
            LOG.info("Source already exists for cluster_id=%s", self.cluster_id)
            return

        try:
            self._register_source(sources_url, headers)
        except requests.HTTPError as e:
            LOG.error(
                "Source registration failed for cluster_id=%s: %s %s",
                self.cluster_id,
                e.response.status_code,
                e.response.text,
            )
        except Exception:
            LOG.exception("Source registration failed for cluster_id=%s", self.cluster_id)

    def setup(self):
        """Perform necessary setup including optional source registration."""
        if self.auto_register_source:
            self.register_source()

    def generate(self):
        """Create data and upload it to the necessary location."""
        self.start_date = self.end_date - timedelta(days=1)
        options = {
            "start_date": self.start_date,
            "end_date": self.end_date,
            "ocp_cluster_id": self.cluster_id,
            "insights_upload": self.insights_url,
            "ros_ocp_info": True,
        }
        if self.static_file:
            static_file_data = Source.obtain_static_file_data(
                self.static_file, self.start_date, self.end_date
            )
            options["static_report_data"] = static_file_data
        ocp_create_report(options)
