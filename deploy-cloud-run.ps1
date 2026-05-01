param(
    [string]$ProjectId = "your-gcp-project-id",
    [string]$Region = "us-central1",
    [string]$ServiceName = "arpscraper",
    [string]$Repository = "arpscraper",
    [string]$ImageTag = "latest",
    [ValidateSet("anthropic", "openai")]
    [string]$LlmProvider = "anthropic",
    [string]$AnthropicSecretName = "anthropic-api-key",
    [string]$OpenAISecretName = "openai-api-key"
)

$ErrorActionPreference = "Stop"

$image = "$Region-docker.pkg.dev/$ProjectId/$Repository/$ServiceName`:$ImageTag"

Write-Host "Authenticating Docker with Artifact Registry..."
gcloud auth configure-docker "$Region-docker.pkg.dev"

Write-Host "Building container image..."
gcloud builds submit --tag $image

Write-Host "Deploying Cloud Run service..."
$envVars = "APP_REQUIRE_LOGIN=true,MAX_UPLOAD_MB=15,ALLOW_REMOTE_DOCUMENT_URLS=false,LLM_PROVIDER=$LlmProvider"
$secretBinding = if ($LlmProvider -eq "openai") {
  "OPENAI_API_KEY=$OpenAISecretName:latest"
} else {
  "ANTHROPIC_API_KEY=$AnthropicSecretName:latest"
}

gcloud run deploy $ServiceName `
  --image $image `
  --project $ProjectId `
  --region $Region `
  --platform managed `
  --allow-unauthenticated `
  --update-env-vars $envVars `
  --update-secrets $secretBinding

Write-Host ""
Write-Host "Next steps:"
Write-Host "1. Add OIDC values to your Cloud Run environment or mounted secrets."
Write-Host "2. Map a custom domain."
Write-Host "3. Restrict ALLOWED_EMAILS to approved users."
