# Wickport releases

## Install a release

Use `compose.yaml` from the release you want to run. Replace the example image reference below with the exact one from that release.

```sh
export WICKPORT_IMAGE='ghcr.io/owner/wickport:<release-tag>'
docker compose up --no-build --pull always --wait
docker compose exec ollama ollama pull smollm2:135m-instruct-q4_K_M
docker compose exec gateway wickport-admin model-set smollm2:135m-instruct-q4_K_M
docker compose exec gateway wickport-admin onboard
```

On PowerShell, use `$env:WICKPORT_IMAGE = 'ghcr.io/owner/wickport:<release-tag>'` for the first line. The gateway then listens on `http://127.0.0.1:8000`. Continue with the [authenticated request example](../README.md#make-an-authenticated-request).

For upgrades, keep the same Compose project name and volumes so the new version can find the database, usage queue, and models. Set `OLLAMA_IMAGE` to a versioned Ollama image in production to control when that runtime upgrades. Stop the gateway and back up the database and usage queue together before upgrading across migrations. Choose the new image tag or the exact image digest from the workflow summary. After startup, check `/health` and make an authenticated chat request. Check database compatibility before rolling back an image.

Keep your real environment file, reverse proxy settings, and credentials on your host. See [configuration and deployment](operations.md#configuration-and-deployment) for private listeners and TLS.

## Publish a release

Run CI, then publish a stable GitHub release from the tested commit with a tag in the form `vMAJOR.MINOR.PATCH`. The tag sets both the Docker image tag and the installed Wickport version. The workflow runs the tests and a live Ollama Compose check before publishing the matching package version to GitHub Container Registry for Linux AMD64 and ARM64. Include the exact image reference in the release notes. The workflow summary includes that reference and the image digest. The workflow uses GitHub's built-in token for the registry and runs on GitHub-hosted infrastructure.

GitHub initially creates the package as private. For public distribution, open the package settings and set the package visibility to **Public**. Verify that the documented image can be pulled while signed out. [GitHub Container Registry documentation](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)
