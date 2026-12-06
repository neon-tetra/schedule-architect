"""Runs solves on a worker container in Azure Container Instances, creating it when needed.

One worker is shared by all sessions (the subscription's 10 core quota fits one), billed only while it
runs. It is created when a visitor's chat opens, kept alive by their messages, and exits by itself when idle.
Sign-in to Azure is the app's managed identity, or `az login` on a development machine.
"""
import logging
import os
import secrets
import threading
import time

import httpx2 as httpx
import polars as pl
from azure.identity import DefaultAzureCredential

from solver.pattern_model import TIME_LIMIT_SECONDS
from solver.wire import pack, unpack

API_VERSION    = "2023-05-01"
PORT           = 8080
START_TIMEOUT  = 300  # seconds to get a worker answering
SOLVE_TIMEOUT  = TIME_LIMIT_SECONDS + 240  # leaves room for building the model and returning results

logging.getLogger("azure").setLevel(logging.WARNING)  # otherwise every status check logs several lines


class ContainerSolver:

    def __init__(self, subscription: str, resource_group: str, image: str, location: str = "centralus",
                 name: str = "schedule-solver", cpus: int = 8, memory_gb: int = 16,
                 identity: str | None = None, registry_user: str | None = None, registry_password: str | None = None,
                 management_url: str = "https://management.azure.com", credential=None):
        self.url = (f"{management_url}/subscriptions/{subscription}/resourceGroups/{resource_group}"
                    f"/providers/Microsoft.ContainerInstance/containerGroups/{name}?api-version={API_VERSION}")
        self.image, self.location, self.name = image, location, name
        self.cpus, self.memory_gb = cpus, memory_gb
        self.identity, self.registry_user, self.registry_password = identity, registry_user, registry_password
        self.credential = credential or DefaultAzureCredential()
        self.worker: tuple[str, str] | None = None  # (address, token) of the worker this process created
        self.lock = threading.Lock()                # one thread at a time checks or creates the worker
        self.solving = False

    @classmethod
    def from_env(cls) -> "ContainerSolver":
        optional = {"location": "ACI_LOCATION", "name": "ACI_NAME", "identity": "ACI_IDENTITY",
                    "registry_user": "ACI_REGISTRY_USER", "registry_password": "ACI_REGISTRY_PASSWORD"}
        return cls(os.environ["ACI_SUBSCRIPTION"], os.environ["ACI_RESOURCE_GROUP"], os.environ["ACI_IMAGE"],
                   **{key: os.environ[var] for key, var in optional.items() if os.getenv(var)})

    # ── used by the app ───────────────────────────────────────────────────────

    def warm(self):
        """Create the worker, or reset its idle timer. Never raises; a solve reports any real problem."""
        if self.solving or not self.lock.acquire(blocking=False):
            return
        try:
            self._ensure_worker()
        except Exception as error:
            print(f"[solver] could not warm the worker: {error}", flush=True)
        finally:
            self.lock.release()

    def solve(self, roster: pl.DataFrame, intervals: pl.DataFrame, on_start) -> dict[str, pl.DataFrame]:
        """build_and_solve on the worker; on_start is called once it is ready and the solve is sent."""
        with self.lock:
            address, token = self._ensure_worker()
            self.solving = True
        try:
            on_start()
            response = httpx.post(f"{address}/solve", content=pack({"roster": roster, "intervals": intervals}),
                                  headers={"Authorization": f"Bearer {token}"}, timeout=SOLVE_TIMEOUT)
            if response.status_code != 200:
                raise RuntimeError(f"The solver failed ({response.status_code}): {response.text}")
            return unpack(response.content)
        finally:
            self.solving = False

    # ── the worker container ──────────────────────────────────────────────────

    def _ensure_worker(self) -> tuple[str, str]:
        if self.worker and self._healthy(*self.worker):
            return self.worker
        self.worker = None
        began = time.monotonic()
        token = secrets.token_urlsafe(32)
        while True:
            # a group left by an idle exit or an earlier app process is replaced: its token is unknown or spent
            self._delete(began)
            try:
                self._azure("PUT", json=self._definition(token))
                break
            except RuntimeError as error:
                # right after a delete, Azure may still be cleaning up the old group's identity; that passes
                if "FailedIdentityOperation" not in str(error) or time.monotonic() - began > START_TIMEOUT:
                    raise
                print("[solver] Azure is still cleaning up the old worker, trying again", flush=True)
                time.sleep(10)
        print("[solver] worker requested", flush=True)

        while time.monotonic() - began < START_TIMEOUT:
            properties = self._azure("GET").json()["properties"]
            state = properties["containers"][0]["properties"].get("instanceView", {}).get("currentState", {})
            if properties.get("provisioningState") == "Failed" or state.get("state") == "Terminated":
                raise RuntimeError(f"The solver container failed to start: {state.get('detailStatus', 'see Azure')}")
            host = properties.get("ipAddress", {}).get("ip")
            if host and self._healthy(f"http://{host}:{PORT}", token):
                self.worker = (f"http://{host}:{PORT}", token)
                print(f"[solver] worker ready after {time.monotonic() - began:.0f}s", flush=True)
                return self.worker
            time.sleep(3)
        raise RuntimeError(f"The solver container was not ready after {START_TIMEOUT} seconds")

    def _healthy(self, address: str, token: str) -> bool:
        for _ in range(2):
            try:
                return httpx.get(f"{address}/health", headers={"Authorization": f"Bearer {token}"},
                                 timeout=5).status_code == 200
            except httpx.HTTPError:
                time.sleep(1)
        return False

    def _delete(self, began: float):
        if self._azure("GET", allow_missing=True).status_code == 404:
            return
        self._azure("DELETE", allow_missing=True)
        while self._azure("GET", allow_missing=True).status_code != 404:
            if time.monotonic() - began > START_TIMEOUT:
                raise RuntimeError("The old solver container could not be removed")
            time.sleep(3)

    def _azure(self, method: str, allow_missing: bool = False, **kwargs) -> httpx.Response:
        token = self.credential.get_token("https://management.azure.com/.default").token
        response = httpx.request(method, self.url, headers={"Authorization": f"Bearer {token}"}, timeout=60, **kwargs)
        if response.is_error and not (allow_missing and response.status_code == 404):
            raise RuntimeError(f"Azure refused {method} on the solver container "
                               f"({response.status_code}): {response.text[:500]}")
        return response

    def _definition(self, token: str) -> dict:
        registry = {"server": self.image.split("/")[0]}
        if self.identity:
            registry["identity"] = self.identity
        else:
            registry |= {"username": self.registry_user, "password": self.registry_password}
        environment = [{"name": "WORKER_TOKEN", "secureValue": token},
                       {"name": "SOLVER_WORKERS", "value": str(self.cpus)},
                       {"name": "SOLVER_TIME_LIMIT", "value": str(TIME_LIMIT_SECONDS)}]
        definition = {
            "location": self.location,
            "properties": {
                "osType": "Linux",
                "restartPolicy": "Never",  # an idle exit ends the billing
                "ipAddress": {"type": "Public", "ports": [{"protocol": "TCP", "port": PORT}]},
                "imageRegistryCredentials": [registry],
                "containers": [{"name": "solver", "properties": {
                    "image": self.image,
                    "command": ["python", "-u", "-m", "solver.worker"],
                    "ports": [{"port": PORT}],
                    "resources": {"requests": {"cpu": self.cpus, "memoryInGB": self.memory_gb}},
                    "environmentVariables": environment}}],
            },
        }
        if self.identity:
            definition["identity"] = {"type": "UserAssigned", "userAssignedIdentities": {self.identity: {}}}
        return definition
