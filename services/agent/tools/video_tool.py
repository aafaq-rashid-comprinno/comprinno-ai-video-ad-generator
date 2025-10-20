from strands import tool
import boto3
import json
import os
from datetime import datetime
from dotenv import load_dotenv


load_dotenv()

# Configuration from environment variables
AWS_REGION = os.getenv("AWS_REGION")
BEDROCK_VIDEO_MODEL = os.getenv("BEDROCK_VIDEO_MODEL")
S3_BUCKET = os.getenv("S3_BUCKET")
S3_BASE_PATH = os.getenv("S3_BASE_PATH")
OUTPUT_BASE_DIR = os.getenv("OUTPUT_BASE_DIR")
VIDEO_MIN_DURATION = int(os.getenv("VIDEO_MIN_DURATION"))
VIDEO_MAX_DURATION = int(os.getenv("VIDEO_MAX_DURATION"))
VIDEO_FORMAT = os.getenv("VIDEO_FORMAT")
VIDEO_FPS = int(os.getenv("VIDEO_FPS", "24"))
VIDEO_DIMENSION = os.getenv("VIDEO_DIMENSION", "1280x720")
VIDEO_SCENE_DURATION = int(os.getenv("VIDEO_SCENE_DURATION", "6"))
VIDEO_MAX_NOVA_REEL_DURATION = int(os.getenv("VIDEO_MAX_NOVA_REEL_DURATION", "60"))

@tool
def generate_video(script_data: dict, campaign_name: str = None, brand_image_s3_uri: str = None) -> dict:
    """Generate video scenes using AWS Bedrock Nova Reel (submit job only, no polling)"""

    if not campaign_name:
        campaign_name = script_data.get("product", "campaign").lower().replace(" ", "_")

    print(f"🎥 [VIDEO] Starting video generation for campaign: {campaign_name}")

    try:
        bedrock = boto3.client("bedrock-runtime", region_name=AWS_REGION)
        s3 = boto3.client("s3", region_name=AWS_REGION)
        os.makedirs(f"{OUTPUT_BASE_DIR}/{campaign_name}/videos", exist_ok=True)

        script = script_data.get("script", script_data)
        scenes = script.get("scenes", [])
        if not scenes:
            return {"status": "error", "message": "No scenes found"}

        total_duration = int(script.get("total_duration", f"{VIDEO_MIN_DURATION} seconds").split()[0])
        # Allow up to configured max duration, round to nearest scene duration interval for Nova Reel
        nova_reel_duration = min(VIDEO_MAX_NOVA_REEL_DURATION, max(VIDEO_MIN_DURATION, int((total_duration + (VIDEO_SCENE_DURATION//2)) // VIDEO_SCENE_DURATION) * VIDEO_SCENE_DURATION))

        scene_text = " | ".join(
            [f"Scene {s['scene_number']}: {s['visual']}" for s in scenes]
        )

        # Use brand image S3 URI if provided
        import random
        seed = random.randint(0, 2147483646)
        
        if brand_image_s3_uri:
            print(f"🎥 [VIDEO] Using brand image S3 URI: {brand_image_s3_uri}")
            
            # Detect image format from S3 URI
            image_format = "jpeg"
            if brand_image_s3_uri.lower().endswith('.png'):
                image_format = "png"
            
            # Create shots with brand image integration
            shots = []
            # Add scenes without images first
            for scene in scenes[:-1]:  # All scenes except the last one
                shots.append({"text": f"Scene {scene['scene_number']}: {scene['visual']}"})
            
            # Add brand image to the last scene
            if scenes:
                last_scene = scenes[-1]
                shot = {"text": f"Scene {last_scene['scene_number']}: {last_scene['visual']}"}
                shot["image"] = {
                    "format": image_format,
                    "source": {"s3Location": {"uri": brand_image_s3_uri}}
                }
                shots.append(shot)

            model_input = {
                "taskType": "MULTI_SHOT_MANUAL",
                "multiShotManualParams": {"shots": shots},
                "videoGenerationConfig": {
                    "fps": VIDEO_FPS,
                    "dimension": VIDEO_DIMENSION, 
                    "seed": seed
                }
            }
        else:
            # Fallback to automated mode without images
            model_input = {
                "taskType": "MULTI_SHOT_AUTOMATED",
                "multiShotAutomatedParams": {
                    "text": f"Commercial ad with multiple scenes: {scene_text}"
                },
                "videoGenerationConfig": {
                    "fps": VIDEO_FPS,
                    "dimension": VIDEO_DIMENSION,
                    "seed": seed
                }
            }

        s3_output_uri = f"s3://{S3_BUCKET}/{S3_BASE_PATH}/{campaign_name}/videos/"
        response = bedrock.start_async_invoke(
            modelId=BEDROCK_VIDEO_MODEL,
            modelInput=model_input,
            outputDataConfig={"s3OutputDataConfig": {"s3Uri": s3_output_uri}}
        )

        invocation_arn = response["invocationArn"]
        job_id = invocation_arn.split("/")[-1]
        print(f"🎥 [VIDEO] Job submitted → {job_id}")

        # Save job info to S3 for later retrieval
        job_info = {
            "job_id": job_id,
            "invocation_arn": response["invocationArn"],
            "campaign_name": campaign_name,
            "status": "InProgress",
            "submitted_at": datetime.utcnow().isoformat()
        }

        s3_key = f"{S3_BASE_PATH}/{campaign_name}/videos/{job_id}/video-generation-status.json"
        s3.put_object(
            Bucket=S3_BUCKET,
            Key=s3_key,
            Body=json.dumps(job_info),
            ContentType="application/json"
        )

        return {
            "status": "success",
            "job_id": job_id,
            "invocation_arn": response["invocationArn"],
            "message": f"✅ Video generation job submitted: {job_id}"
        }

    except Exception as e:
        print(f"🎥 [VIDEO] ❌ Video generation failed: {str(e)}")
        return {"status": "error", "message": f"Video generation failed: {str(e)}"}
