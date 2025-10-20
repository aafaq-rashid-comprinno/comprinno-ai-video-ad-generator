region      = "us-east-1"
environment = "dev"
project     = "promogen-ai"

cognito_conf = {
  user_pool_name                  = "promogen-ai-users"
  password_policy_min_length      = 8
  password_policy_require_upper   = true
  password_policy_require_lower   = true
  password_policy_require_numbers = true
  password_policy_require_symbols = false
  mfa_configuration               = "OFF"
}

ecr_conf = {
  repository_name         = "promogen-ai-flask-app"
  image_tag_mutability    = "MUTABLE"
  scan_on_push            = true
  encryption_type         = "AES256"
  lifecycle_policy_enabled = true
  max_image_count         = 10
}

ecs_conf = {
  cluster_name   = "promogen-ai"
  task_family    = "promogen-ai-flask-app"
  service_name   = "promogen-ai-service"
  task_cpu       = "1024"
  task_memory    = "3072"
  container_name = "promogen-ai-flask-app"
  container_image = ""
  image_tag      = "latest"
  container_port = 5000
  desired_count  = 1
  log_retention_days = 14
  environment_variables = {
    AGENT_RUNTIME_ARN = "arn:aws:bedrock-agentcore:us-east-1:830251426724:runtime/ai_video_ad_generator-GMQ08k9AZm"
    PRESIGNED_URL_EXPIRY = "3600"
    REQUEST_TIMEOUT = "300"
    AWS_DEFAULT_REGION = "us-east-1"
    AUDIO_MIME_TYPE = "audio/mpeg"
    FFMPEG_AUDIO_BITRATE = "128k"
    FFMPEG_AUDIO_CODEC = "aac"
    FLASK_ENV = "production"
    SESSION_COOKIE_HTTPONLY = "true"
    COGNITO_JWKS_URL_TEMPLATE = "https://cognito-idp.{region}.amazonaws.com/{user_pool_id}/.well-known/jwks.json"
    LOG_LEVEL = "INFO"
    MAX_RETRY_ATTEMPTS = "3"
    SERVER_PORT = "5000"
    ALLOWED_EXTENSIONS = "jpg,jpeg,png,gif"
    FLASK_APP = "app/app.py"
    AWS_REGION = "us-east-1"
    VIDEO_MIME_TYPE = "video/mp4"
    UPLOAD_EXTENSIONS = ".jpg,.jpeg,.png,.gif"
    S3_BASE_PATH = "agentcore"
    SESSION_COOKIE_SECURE = "true"
    FFMPEG_VIDEO_CODEC = "copy"
    LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    MAX_CONTENT_LENGTH = "16777216"
    COGNITO_REGION = "us-east-1"
    SESSION_TIMEOUT = "3600"
    SERVER_HOST = "0.0.0.0"
  }
}

s3_conf = {
  bucket_name        = "promogen-ai-video-ad-generator-bucket"
  versioning_enabled = true
  lifecycle_enabled  = true
}

vpc_conf = {
  vpc_cidr                  = "10.0.0.0/16"
  availability_zones        = ["us-east-1a", "us-east-1b"]
  public_subnet_cidrs       = ["10.0.1.0/24", "10.0.2.0/24"]
  private_subnet_cidrs      = ["10.0.10.0/24", "10.0.20.0/24"]
  database_subnet_cidrs     = ["10.0.100.0/24", "10.0.200.0/24"]
  enable_nat_gateway        = true
}
