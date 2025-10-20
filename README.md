# Video Advertisement Generator (VAD)

An AI-powered video advertisement generation system that creates complete video ads from natural language descriptions using AWS Bedrock, Amazon Polly, and third-party APIs.

## Architecture

The system consists of two main services:

### 1. Agent Service (`/agent`)
- **Purpose**: Core AI agent that orchestrates video ad generation
- **Framework**: Bedrock AgentCore with Strands framework
- **Models**: Amazon Nova Pro (script), Nova Reel (video), Polly (speech)

### 2. UI Service (`/ui`)
- **Purpose**: Web interface for user interaction and file management
- **Framework**: Flask web application
- **Port**: 5000
- **Authentication**: AWS Cognito integration

## Core Components

### AI Tools (`/agent/tools`)

#### 1. Script Tool (`script_tool.py`)
- Generates (total ad time) /6  scene advertisement scripts using AWS Bedrock Nova Pro
- Input: Product name, target audience, key message, duration
- Output: Structured JSON with scenes, dialogue, and visual descriptions

#### 2. Video Tool (`video_tool.py`)
- Creates videos using Amazon Nova Reel model
- Supports multi-shot manual mode with brand image integration
- Brand images appear in the final scene only
- Duration: 30-60 seconds, rounded to configurable scene intervals
- Output: MP4 files stored in S3 and locally

#### 3. Speech Tool (`speech_tool.py`)
- Generates voiceovers using Amazon Polly
- Default voice: Brain (Neural engine)
- Creates separate audio files for each scene
- Supports multiple voice options

#### 4. Music Tool (`music_tool.py`)
- Generates background music using Loudly API
- Analyzes script mood for appropriate music style
- Duration matches video length
- Professional, non-distracting commercial music

### Video Combiner (`/ui/app/modules`)

#### Combiner Module (`combiner_video_audio.py`)
- Combines video, voiceover, and background music using FFmpeg
- Downloads assets from S3 automatically
- Handles audio synchronization and mixing
- Produces final advertisement MP4

## Configuration

### Environment Variables

#### Agent Service (`.env`)
```bash
# AWS Configuration
AWS_REGION=us-east-1
AWS_DEFAULT_REGION=us-east-1

# Bedrock Models
BEDROCK_AGENT_MODEL=us.amazon.nova-pro-v1:0
BEDROCK_SCRIPT_MODEL=us.amazon.nova-pro-v1:0
BEDROCK_VIDEO_MODEL=amazon.nova-reel-v1:1

# Polly Configuration
POLLY_DEFAULT_VOICE=Joanna
POLLY_ENGINE=neural
POLLY_OUTPUT_FORMAT=mp3
POLLY_VALID_NEURAL_VOICES=Matthew,Joanna,Amy,Brian

# Music Configuration
LOUDLY_API_KEY=<your-loudly-api-key>
LOUDLY_API_URL=https://soundtracks.loudly.com/api/ai/prompt/songs

# S3 Configuration
S3_BUCKET=video-ad-generator-bucket
S3_BASE_PATH=agentcore

# Video Configuration
VIDEO_MIN_DURATION=30
VIDEO_MAX_DURATION=120
VIDEO_POLL_INTERVAL=30
VIDEO_MAX_WAIT_TIME=300
VIDEO_FORMAT=mp4
VIDEO_FPS=24
VIDEO_DIMENSION=1280x720
VIDEO_SCENE_DURATION=6
VIDEO_MAX_NOVA_REEL_DURATION=60

# Audio Configuration
AUDIO_BITRATE=128k
VOICE_VOLUME=2.0
MUSIC_VOLUME=0.2

# Output Configuration
OUTPUT_BASE_DIR=output

# Logging
LOG_LEVEL=INFO
LOG_FORMAT=%(asctime)s [%(levelname)s] %(message)s
LOG_DATE_FORMAT=%H:%M:%S

# Script Generation
SCRIPT_MAX_TOKENS=2000
SCRIPT_TEMPERATURE=0.7
SCRIPT_WORDS_PER_SCENE=15-20

# Docker Configuration
DOCKER_CONTAINER=1

# OpenTelemetry
OTEL_INSTRUMENTATION_ENABLED=true
```

#### UI Service (`.env`)
```bash
# AWS Configuration
AWS_REGION=us-east-1
AWS_DEFAULT_REGION=us-east-1

# S3 Configuration
S3_BUCKET=video-ad-generator-bucket
S3_BASE_PATH=agentcore

# Cognito Configuration
COGNITO_CLIENT_ID=<your-client-id>
COGNITO_USER_POOL_ID=<your-user-pool-id>
COGNITO_REGION=us-east-1
COGNITO_JWKS_URL_TEMPLATE=https://cognito-idp.{region}.amazonaws.com/{user_pool_id}/.well-known/jwks.json

# Agent Runtime
AGENT_RUNTIME_ARN=<your-agent-runtime-arn>

# Server Configuration
SERVER_PORT=5000
SERVER_HOST=0.0.0.0

# Flask Configuration
FLASK_APP=app/app.py
FLASK_ENV=production

# File Upload Configuration
MAX_CONTENT_LENGTH=16777216
UPLOAD_EXTENSIONS=.jpg,.jpeg,.png,.gif
ALLOWED_EXTENSIONS=jpg,jpeg,png,gif

# Session Configuration
SESSION_TIMEOUT=3600
SESSION_COOKIE_SECURE=true
SESSION_COOKIE_HTTPONLY=true

# Video Configuration
VIDEO_MIME_TYPE=video/mp4
AUDIO_MIME_TYPE=audio/mpeg
PRESIGNED_URL_EXPIRY=3600

# FFmpeg Configuration
FFMPEG_AUDIO_CODEC=aac
FFMPEG_VIDEO_CODEC=copy
FFMPEG_AUDIO_BITRATE=128k

# Request Configuration
REQUEST_TIMEOUT=300
MAX_RETRY_ATTEMPTS=3

# Logging Configuration
LOG_LEVEL=INFO
LOG_FORMAT=%(asctime)s [%(levelname)s] %(name)s: %(message)s
```

## Dependencies

### Agent Service
- `strands-agents<=1.12.0` - AI agent framework
- `bedrock-agentcore<=0.1.7` - AWS Bedrock integration
- `boto3>=1.34.0` - AWS SDK
- `requests>=2.25.0` - HTTP client for external APIs
- `python-dotenv>=0.19.0` - Environment configuration

### UI Service
- `Flask` - Web framework
- `boto3` - AWS SDK
- `PyJWT` - JWT token handling
- `requests` - HTTP client

## Deployment

### Docker Containers

#### Agent Service
```dockerfile
FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim
# Includes OpenTelemetry instrumentation
# Exposes ports 8080 and 8000
# Runs as non-root user (bedrock_agentcore)
```

#### UI Service
```dockerfile
FROM python:3.13-slim
# Lightweight Flask application
# Exposes configurable port (default 5000)
# Runs as non-root user (ui_user)
```

### Build and Run

#### Using AgentCore CLI (Recommended)
```bash
# Configure the agent
cd services/agent
agentcore configure --entrypoint agent.py --name ai_video_ad_generator

# Launch the agent with environment variables
agentcore launch \
  --agent ai_video_ad_generator \
  --env AWS_REGION=us-east-1 \
  --env AWS_DEFAULT_REGION=us-east-1 \
  --env BEDROCK_AGENT_MODEL=us.amazon.nova-pro-v1:0 \
  --env BEDROCK_SCRIPT_MODEL=us.amazon.nova-pro-v1:0 \
  --env BEDROCK_VIDEO_MODEL=amazon.nova-reel-v1:1 \
  --env POLLY_DEFAULT_VOICE=Joanna \
  --env POLLY_ENGINE=neural \
  --env POLLY_OUTPUT_FORMAT=mp3 \
  --env POLLY_VALID_NEURAL_VOICES=Matthew,Joanna,Amy,Brian \
  --env LOUDLY_API_KEY=<your-loudly-api-key> \
  --env LOUDLY_API_URL=https://soundtracks.loudly.com/api/ai/prompt/songs \
  --env S3_BUCKET=video-ad-generator-bucket \
  --env S3_BASE_PATH=agentcore \
  --env VIDEO_MIN_DURATION=30 \
  --env VIDEO_MAX_DURATION=120 \
  --env VIDEO_POLL_INTERVAL=30 \
  --env VIDEO_MAX_WAIT_TIME=300 \
  --env VIDEO_FORMAT=mp4 \
  --env VIDEO_FPS=24 \
  --env VIDEO_DIMENSION=1280x720 \
  --env VIDEO_SCENE_DURATION=6 \
  --env VIDEO_MAX_NOVA_REEL_DURATION=60 \
  --env AUDIO_BITRATE=128k \
  --env VOICE_VOLUME=2.0 \
  --env MUSIC_VOLUME=0.2 \
  --env OUTPUT_BASE_DIR=output \
  --env LOG_LEVEL=INFO \
  --env LOG_FORMAT="%(asctime)s [%(levelname)s] %(message)s" \
  --env LOG_DATE_FORMAT="%H:%M:%S" \
  --env SCRIPT_MAX_TOKENS=2000 \
  --env SCRIPT_TEMPERATURE=0.7 \
  --env SCRIPT_WORDS_PER_SCENE=15-20 \
  --env DOCKER_CONTAINER=1 \
  --env OTEL_INSTRUMENTATION_ENABLED=true
```

#### Using Docker
```bash
# Agent Service
cd services/agent
docker build -t vad-agent .
docker run -p 8080:8080 --env-file .env vad-agent

# UI Service
cd services/ui
docker build -t vad-ui .
docker run -p 5000:5000 --env-file .env vad-ui
```

## Workflow

1. **User Input**: Product description via web interface
2. **Script Generation**: AI creates configurable-scene advertisement script
3. **Asset Creation** (Parallel):
   - Video generation with brand image integration
   - Voiceover creation for each scene
   - Background music generation
4. **Asset Combination**: FFmpeg combines all components
5. **Final Output**: Complete advertisement video

## File Structure

```
services/
├── agent/                          # AI Agent Service
│   ├── agent.py                   # Main agent application
│   ├── tools/                     # AI Tools
│   │   ├── script_tool.py        # Script generation
│   │   ├── video_tool.py         # Video creation
│   │   ├── speech_tool.py        # Voiceover generation
│   │   └── music_tool.py         # Background music
│   ├── logging_config.py         # Logging setup
│   ├── requirements.txt          # Python dependencies
│   └── Dockerfile               # Container configuration
├── ui/                            # Web Interface
│   ├── app/
│   │   ├── app.py               # Flask application
│   │   ├── modules/
│   │   │   └── combiner_video_audio.py  # Video combiner
│   │   └── templates/           # HTML templates
│   ├── requirements.txt         # Python dependencies
│   └── Dockerfile              # Container configuration
└── README.md                    # This file
```

## Storage

- **S3 Bucket**: Configurable via `S3_BUCKET`
- **Base Path**: Configurable via `S3_BASE_PATH`
- **Structure**:
  ```
  {S3_BASE_PATH}/
  └── {campaign_name}/
      ├── scripts/          # Generated scripts
      ├── videos/           # Video files
      ├── audio/           # Voiceover files
      ├── music/           # Background music
      └── final/           # Combined advertisements
  ```

## Authentication

- **Method**: AWS Cognito User Pools
- **Flow**: JWT token-based authentication
- **Protection**: All UI routes require valid authentication

## Monitoring

- **Logging**: Structured logging with configurable levels and formats
- **Telemetry**: OpenTelemetry instrumentation for agent service
- **Health Checks**: Built-in health endpoints

## API Integration

- **AWS Bedrock**: Nova Pro/Reel models for AI generation
- **Amazon Polly**: Neural voices for speech synthesis
- **Loudly API**: Professional background music generation
- **AWS S3**: Asset storage and retrieval

## Error Handling

- Comprehensive error handling across all tools
- Graceful fallbacks for missing assets
- Detailed logging for troubleshooting
- User-friendly error messages in UI

## Performance

- **Asynchronous Processing**: Video generation jobs submitted without polling
- **Parallel Asset Creation**: Multiple tools can run simultaneously
- **Efficient Storage**: S3 integration for scalable asset management
- **Optimized Containers**: Lightweight Docker images with UV package manager
