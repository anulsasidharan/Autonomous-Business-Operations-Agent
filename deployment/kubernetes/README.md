# Kubernetes (optional, advanced extension) - Autonomous Business Operations Agent (Project 3)

The minimum student path is Docker Compose locally and ECS Fargate / Container Apps /
Cloud Run in the cloud. This folder shows the *same two containers* as Kubernetes
manifests so the concepts map onto EKS, AKS and GKE.

```text
Ingress (nginx)  ->  Service bizops-frontend  ->  Deployment bizops-frontend (HPA)
   /api,/health  ->  Service bizops-backend   ->  Deployment bizops-backend  (HPA)
ConfigMap bizops-backend-config   Secret bizops-backend-secrets
```

## Try it locally (kind / minikube / Docker Desktop)

```bash
# 1. build images and load them into the local cluster (kind example)
docker build -t bizops-backend:dev -f backend/Dockerfile .
docker build -t bizops-frontend:dev ./frontend
kind load docker-image bizops-backend:dev bizops-frontend:dev

# 2. secrets (never commit secret.yaml)
cp deployment/kubernetes/secret.template.yaml deployment/kubernetes/secret.yaml
kubectl apply -f deployment/kubernetes/secret.yaml

# 3. everything else, pointing the images at the local tags
cd deployment/kubernetes
kustomize edit set image REGISTRY/bizops/backend=bizops-backend:dev REGISTRY/bizops/frontend=bizops-frontend:dev
kubectl apply -k .
kubectl -n bizops get pods -w
```

Add `127.0.0.1 bizops.local` to your hosts file and open http://bizops.local (with ingress-nginx installed).

## Managed clusters

| Cloud | Service | Get credentials |
|---|---|---|
| AWS | EKS | `aws eks update-kubeconfig --region us-east-1 --name bizops-eks` |
| Azure | AKS | `az aks get-credentials --resource-group bizops-rg --name bizops-aks` |
| GCP | GKE | `gcloud container clusters get-credentials bizops-gke --region us-central1 --project PROJECT_ID` |

Then `kubectl apply -k deployment/kubernetes` with the `images:` in `kustomization.yaml`
pointing at ECR / ACR / Artifact Registry. Image pull auth: EKS uses the node IAM role,
AKS uses `az aks update --attach-acr`, GKE uses the node service account.

## Rollback

```bash
kubectl -n bizops rollout history deployment/bizops-backend
kubectl -n bizops rollout undo deployment/bizops-backend            # previous revision
kubectl -n bizops rollout undo deployment/bizops-backend --to-revision=2
```

See `../../../docs/KUBERNETES.md` for the full mapping and production notes.
