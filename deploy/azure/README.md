# Azure deployment (template only; not deployed or verified)

`main.bicep` deploys the API and UI container apps to an **existing, secured** Azure Container Apps
environment, sets `MODEL_PROVIDER=azure_openai`, and grants the API's user-assigned identity
AcrPull and Cognitive Services OpenAI User. Nothing here was deployed, compiled or called during this
project's verification: Azure was not reachable and `az` and the Bicep CLI were not run. Treat it as a
reviewed starting point, not as evidence of a cloud deployment.

## Prerequisites (operator-owned)

- Resource group, VNet-integrated Container Apps environment and Azure Container Registry.
- Azure Database for PostgreSQL Flexible Server 16 with a dedicated `p07` database and user.
  No extension is required: P07 uses plain PostgreSQL. Apply `deploy/init.sql` once.
- An Azure OpenAI account with a chat deployment. Use managed identity and omit
  `AZURE_OPENAI_API_KEY`. The adapter uses `temperature=0` and JSON-shaped prompts; confirm the
  deployed model accepts them.
- Rights to deploy Container Apps and create role assignments.

## Build and deploy (outline)

```sh
az acr build --registry "$ACR" --image "p07-api:$TAG" --file backend/Dockerfile backend
az acr build --registry "$ACR" --image "p07-ui:$TAG" --file frontend/Dockerfile frontend
az bicep build --file deploy/azure/main.bicep
az deployment group what-if --resource-group "$RG" --template-file deploy/azure/main.bicep \
  --parameters @/secure/p07.parameters.json
```

Keep the parameter file outside source control. `authKeys` is a JSON string that maps a random
32+ character key to a principal. `databaseUrl` must use `ssl=require` and a URL-encoded password.
The API keeps run state in PostgreSQL only, so it could scale out, but the template pins one
replica until load tests have been run (none were).

## Verification still required before any cloud claim

Liveness and readiness; one fixture-mode run; one live Azure run whose returned draft cites real
evidence ids; a deliberately wrong deployment name (expected `configuration` or `authentication`
in the logs, and a failed run rather than an accepted one); and OTLP span export to your collector.
Set Azure OpenAI quota and spend alerts independently. The run's token budget bounds one run's
work; it is not a billing control.
