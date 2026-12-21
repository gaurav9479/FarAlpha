# Flask + MongoDB on Minikube

This is the Part 2 submission from the assignment. The four-page PDF says Part 1 is a learning exercise and does not need to be submitted. The API keeps the requested routes and adds health routes for Kubernetes probes.

## What is here

```text
.
├── app.py                         Flask API and MongoDB connection
├── requirements.txt               pinned Python packages
├── Dockerfile                     non-root Gunicorn image
├── .dockerignore
├── .gitignore
├── k8s/
│   ├── 00-namespace.yaml          dedicated namespace
│   ├── 01-storage.yaml            static PV and PVC
│   ├── 02-mongo-init.yaml         creates a limited app database user
│   ├── 03-mongo-services.yaml     internal ClusterIP and headless Service
│   ├── 04-mongo-statefulset.yaml  authenticated single-node MongoDB
│   ├── 05-flask.yaml              two Flask replicas and NodePort Service
│   └── 06-hpa.yaml                CPU-based autoscaling, 2–5 replicas
├── scripts/create-secret.sh       generates credentials locally
└── tests/
    ├── test_app.py               API route tests
    └── load-generator.yaml       optional HPA load test pod
```

## Prerequisites

- Docker running, `kubectl`, and Minikube installed. On macOS with Homebrew: `brew install minikube kubectl`. Start Docker Desktop before Minikube.
- Python 3.10 or newer for local route tests. Docker and Minikube are sufficient for the Kubernetes deployment.
- At least 3 CPUs and 3.5 GiB RAM available to Minikube. More headroom helps during image pulls and load testing.

Run the commands below from this repository's root. These commands assume a fresh Minikube profile and an unused `mongo-pv` PV name. They generate the database passwords; no password is stored in Git.

## Deploy, in order

```bash
# 1. Start the cluster and metrics API used by the HPA.
minikube start --driver=docker --cpus=3 --memory=3500
minikube addons enable metrics-server

# 2. Build the application image locally, then copy it into Minikube.
docker build -t flask-mongo-assignment:1.0.0 .
minikube image load flask-mongo-assignment:1.0.0

# 3. Create the namespace and a Secret with random root and app passwords.
kubectl apply -f k8s/00-namespace.yaml
bash scripts/create-secret.sh

# 4. Create storage, database initialization script, Services, and MongoDB.
kubectl apply -f k8s/01-storage.yaml
kubectl apply -f k8s/02-mongo-init.yaml
kubectl apply -f k8s/03-mongo-services.yaml
kubectl apply -f k8s/04-mongo-statefulset.yaml
kubectl -n flask-mongo rollout status statefulset/mongodb --timeout=300s

# 5. Start the API and enable autoscaling.
kubectl apply -f k8s/05-flask.yaml
kubectl -n flask-mongo rollout status deployment/flask-app --timeout=300s
kubectl apply -f k8s/06-hpa.yaml
kubectl -n flask-mongo get pods,services,hpa,pvc
```

The generated Secret is Kubernetes YAML created by `kubectl create secret --dry-run=client -o yaml` inside the script. It is immediately applied and the temporary credential files are removed. Kubernetes Secrets are base64 encoded, not encrypted by default. Limit access to the cluster and avoid printing or committing the Secret. Do **not** rerun the script against a database with data: MongoDB initialization only creates users on an empty data directory, so newly generated passwords would not match the existing users.

The Flask image has `imagePullPolicy: IfNotPresent`, so the locally loaded tag works without a registry. For a registry instead, replace the image value in `k8s/05-flask.yaml` with your registry image and run:

```bash
docker tag flask-mongo-assignment:1.0.0 YOUR_DOCKERHUB_USER/flask-mongo-assignment:1.0.0
docker login
docker push YOUR_DOCKERHUB_USER/flask-mongo-assignment:1.0.0
kubectl -n flask-mongo set image deployment/flask-app flask-app=YOUR_DOCKERHUB_USER/flask-mongo-assignment:1.0.0
```

If the registry is private, configure an image pull Secret before deploying. For this local assignment, loading the image is simpler.

## Access and test the API

For predictable local access, keep this command running in a separate terminal:

```bash
kubectl -n flask-mongo port-forward service/flask-app 5000:5000
```

In your original terminal set the URL:

```bash
export APP_URL=http://127.0.0.1:5000
```

The Service is also a NodePort. On macOS with Minikube's Docker driver, `minikube -n flask-mongo service flask-app --url` prints a reachable URL and may establish a tunnel that must stay open. On a system where the NodePort is directly reachable, `http://$(minikube ip):30080` works.

```bash
curl -i "$APP_URL/"
curl -i -X POST "$APP_URL/data" -H 'Content-Type: application/json' \
  -d '{"sampleKey":"sampleValue"}'
curl -i "$APP_URL/data"
curl -i "$APP_URL/health/ready"
```

Expected: `/` has the welcome text and a current UTC timestamp; POST returns HTTP 201 and `{"status":"Data inserted"}`; GET returns an array containing the inserted object without MongoDB's `_id` field. `/health/ready` returns 200 after MongoDB authentication works.

### Verify MongoDB persistence

After POST succeeds, delete only the MongoDB Pod; the StatefulSet recreates it and reuses the same PVC. The inserted object should still appear in GET `/data`.

```bash
kubectl -n flask-mongo get pvc mongo-data
kubectl -n flask-mongo delete pod mongodb-0
kubectl -n flask-mongo rollout status statefulset/mongodb --timeout=300s
curl -i "$APP_URL/data"
```

If the temporary Minikube service URL changes after a restart, rerun `minikube -n flask-mongo service flask-app --url`. `Retain` keeps the PV when the PVC is deleted, but `hostPath` is on the Minikube node and is **not** a durable backup against deleting the Minikube cluster.

### Verify autoscaling

Wait until metrics are available, then start the 32-thread load pod and watch CPU and replicas for several minutes:

```bash
kubectl -n flask-mongo top pods
kubectl -n flask-mongo get hpa flask-app -w
# In another terminal:
kubectl apply -f tests/load-generator.yaml
kubectl -n flask-mongo get deployment flask-app
kubectl -n flask-mongo describe hpa flask-app
kubectl delete -f tests/load-generator.yaml
```

The HPA target is 70% of the **200m CPU request**, about 140m CPU per Flask pod. It can scale from two to five replicas. CPU based HPA decisions use periodic metrics, so scaling is not instantaneous, and this workload may need several minutes of sustained traffic. After deleting the load pod, the HPA eventually scales back to two. If `kubectl top` says metrics are unavailable, check `kubectl -n kube-system get deployment metrics-server` and wait for it to become ready. If replicas do not rise, compare the `TARGETS` column and `kubectl top pods`; the route may be too cheap to exceed 70% on a fast machine.

## Run the Python API locally (optional)

A virtual environment keeps this project's Python packages separate from system Python. This path needs an authenticated MongoDB running at `127.0.0.1:27017` with a `flaskUser` user that has `readWrite` on `flask_db`. The Minikube deployment creates that user automatically. For a quick local database, a fresh Docker container can run with root credentials, but this API should be given a limited app user. The cluster path above is the full assignment run.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
MONGO_HOST=127.0.0.1 MONGO_PORT=27017 \
  MONGO_USERNAME=flaskUser MONGO_PASSWORD='YOUR_APP_PASSWORD' \
  MONGO_AUTH_DB=flask_db python app.py
```

For local tests without MongoDB, run `python -m unittest discover -s tests -v` after installing requirements. `MONGODB_URI` is also supported as an alternative to separate connection variables. Keep any URI containing a password out of source control. The Kubernetes manifest deliberately uses `MONGO_HOST=mongodb.flask-mongo.svc.cluster.local`, not localhost.

## How the Kubernetes pieces fit

- **DNS:** Kubernetes DNS publishes Service names. Flask looks up `mongodb.flask-mongo.svc.cluster.local`, which resolves to the internal `mongodb` ClusterIP Service. That Service forwards TCP port 27017 to the MongoDB Pod selected by `app: mongodb`. In the same namespace, just `mongodb` would also work; the full name makes the namespace explicit. `localhost` inside Flask would mean that Flask Pod itself, so it cannot reach MongoDB.
- **StatefulSet and storage:** MongoDB has one stable Pod named `mongodb-0`. Its `/data/db` directory is mounted from the explicit 2 GiB PVC, bound to the `mongo-pv` PV at `/data/flask-mongo` **inside the Minikube node**. The headless Service provides the StatefulSet's stable network identity. One MongoDB replica avoids unsafe multi-writer access to a single PVC. This is a standalone database, not a MongoDB replica set.
- **Authentication:** MongoDB's official image creates an admin user when the root environment variables are supplied. On first initialization, the mounted script creates `flaskUser` with `readWrite` only on `flask_db`. Flask receives only that app user's credentials through Secret references and authenticates against `flask_db`. MongoDB's Service is `ClusterIP`; it has no NodePort or external ingress.
- **Requests and limits:** Each Flask and MongoDB container requests **200m CPU and 250Mi memory**, which the scheduler reserves when choosing a node. Each is capped at **500m CPU and 500Mi memory**. CPU over the cap is throttled; memory over the cap can cause an OOM kill. These are assignment sample values; a real database should be sized from observed usage. The HPA divides observed Flask CPU usage by its CPU request to calculate utilization.
- **API exposure:** Flask has two initial replicas, an internal Service IP, and a NodePort of 30080 for local access. A LoadBalancer would require a Minikube tunnel; port-forward is another local-only alternative. The API image runs Gunicorn with two workers as a non-root user, and readiness waits for a successful database ping.

## Design choices and limits

The PDF's older Flask/PyMongo versions and unauthenticated local MongoDB example are teaching material for Part 1. This submission pins current package versions, uses MongoDB authentication, and avoids committing real credentials. Docker's `latest` tag was avoided so deployments are reproducible. The explicit static `hostPath` PV demonstrates both PV and PVC as required. A dynamic StorageClass PVC would be more portable, and a managed or replicated MongoDB deployment would suit production better. This setup is for one Minikube node only. The API deliberately follows the assignment's simple `GET /data` response, so it has no pagination or API authentication; those would be necessary before exposing it to untrusted users.

## Troubleshooting

```bash
kubectl -n flask-mongo get pods -o wide
kubectl -n flask-mongo describe pod mongodb-0
kubectl -n flask-mongo logs mongodb-0
kubectl -n flask-mongo logs deployment/flask-app
kubectl -n flask-mongo get pvc mongo-data
kubectl -n flask-mongo describe hpa flask-app
```

If a Pod reports `ImagePullBackOff`, confirm `minikube image load flask-mongo-assignment:1.0.0` ran and that the Deployment tag matches. If the PVC is `Pending`, inspect the PV and PVC storage class, access mode, capacity, and volume name. If Flask is unready, inspect MongoDB logs and Secret keys; changing the Secret after MongoDB's first initialization does not change database users.

## Official references

- [Minikube image loading](https://minikube.sigs.k8s.io/docs/commands/image/) and [accessing NodePort Services](https://minikube.sigs.k8s.io/docs/handbook/accessing/)
- [Kubernetes Service DNS](https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/), [HPA CPU utilization](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/), and [PV/PVC tutorial](https://kubernetes.io/docs/tutorials/configuration/configure-persistent-volume-storage/)
- [Kubernetes Secrets](https://kubernetes.io/docs/concepts/configuration/secret/) and [MongoDB image initialization](https://hub.docker.com/_/mongo)

## Verification record

Executed on a local Minikube v1.39.0 cluster with Kubernetes v1.37.0 and Docker Desktop on macOS:

| Check | Observed result |
| --- | --- |
| Docker build and route unit tests | Image built successfully; all five tests passed inside the image. |
| Kubernetes server dry run | All ten resource manifests were accepted. |
| Deployment and storage | MongoDB reached 1/1 ready, Flask reached 2/2 ready, PVC was `Bound` to `mongo-pv`; MongoDB had only internal Services. |
| API and DNS | `/` returned 200 with a UTC timestamp; POST `/data` returned 201; GET `/data` returned the inserted object; readiness returned 200. The MongoDB Service name resolved inside Flask to its ClusterIP. The NodePort URL printed by `minikube service --url` also returned 200 from the local machine. |
| Database persistence | After deleting `mongodb-0` and waiting for the StatefulSet to recreate it, GET `/data` still returned the inserted object. |
| HPA load test | Metrics Server reported CPU usage. With the 32-thread load Pod running, HPA CPU rose from about 4% to 119% of request; Flask grew from 2 to 4 ready replicas. After the load Pod was deleted and CPU fell to about 5%, HPA returned to 2 replicas after its cooldown. |

The first Minikube start attempt requested 6 GiB RAM and failed because Docker Desktop allowed only about 3.9 GiB; retrying with 3.5 GiB worked. The HPA initially reported missing metrics while Metrics Server and Pods were warming up; it became active and scaled after metrics arrived. Registry push was not tested because no registry account was provided. The setup is intentionally local; no test of survival after deleting the Minikube cluster was performed.
