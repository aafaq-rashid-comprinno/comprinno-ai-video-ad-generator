from strands import tool
import boto3
import json
import re
import os
import time
import logging
from dotenv import load_dotenv


load_dotenv()

# Configuration from environment variables
AWS_REGION = os.getenv("AWS_REGION")
BEDROCK_SCRIPT_MODEL = os.getenv("BEDROCK_SCRIPT_MODEL")
S3_BUCKET = os.getenv("S3_BUCKET")
S3_BASE_PATH = os.getenv("S3_BASE_PATH")
SCRIPT_MAX_TOKENS = int(os.getenv("SCRIPT_MAX_TOKENS", "2000"))
SCRIPT_TEMPERATURE = float(os.getenv("SCRIPT_TEMPERATURE", "0.7"))
VIDEO_SCENE_DURATION = int(os.getenv("VIDEO_SCENE_DURATION", "6"))
SCRIPT_WORDS_PER_SCENE = os.getenv("SCRIPT_WORDS_PER_SCENE", "15-20")

logger = logging.getLogger('script_tool')

@tool
def generate_script(product: str, target_audience: str, key_message: str, duration: int = None) -> dict:
    """Generate a 4-scene advertisement script using AWS Bedrock"""
    
    start_time = time.time()
    script_id = f"script_{int(time.time())}"
    
    logger.info(f"🎬 [{script_id}] Starting script generation")
    logger.info(f"📦 [{script_id}] Product: {product}")
    logger.info(f"👥 [{script_id}] Target audience: {target_audience}")
    logger.info(f"💡 [{script_id}] Key message: {key_message}")
    logger.info(f"⏱️ [{script_id}] Duration: {duration} seconds")
    
    try:
        bedrock = boto3.client("bedrock-runtime", region_name=AWS_REGION)
        logger.info(f"🔗 [{script_id}] Bedrock client initialized for region: {AWS_REGION}")
        
        scenes_count = duration // VIDEO_SCENE_DURATION  # Number of scenes = total duration / scene duration
        scene_duration = VIDEO_SCENE_DURATION  # Configurable scene duration
        logger.info(f"🎭 [{script_id}] Using {scenes_count} scenes, {scene_duration}s each")
        
        # Build prompt
        prompt_start = time.time()
        prompt = f"""Create a {scenes_count}-scene video advertisement script for {product}.

TARGET: {target_audience}
MESSAGE: {key_message}
DURATION: {duration} seconds ({scenes_count} scenes × {scene_duration} seconds each)

REQUIREMENTS:
- Each scene: exactly {scene_duration} seconds
- Progressive narrative building to final CTA
- Visual descriptions optimized for AI video generation
- Audio with natural speech rhythm + SSML timing tags
- {SCRIPT_WORDS_PER_SCENE} words per scene for proper {scene_duration}-second pacing

SCENE STRUCTURE:
- Visual: Specific, actionable scene description
- Audio: Conversational tone with <prosody rate='medium'> and <break time='0.5s'/> for natural pacing

OUTPUT FORMAT (JSON):
{{
  "campaign_name": {product},
  "total_duration": "{duration} seconds",
  "scenes": [
    {{
      "scene_number": 1,
      "duration": "{scene_duration} seconds", 
      "visual": "Detailed visual description for AI video generation",
      "audio": "Natural speech with <prosody rate='medium'>key phrases</prosody><break time='0.5s'/>"
    }}
  ]
}}

Focus on emotional connection and clear value proposition."""
        
        prompt_time = time.time() - prompt_start
        logger.debug(f"📝 [{script_id}] Prompt built in {prompt_time:.3f}s ({len(prompt)} chars)")
        
        # Call Bedrock model
        model_start = time.time()
        logger.info(f"🤖 [{script_id}] Calling model: {BEDROCK_SCRIPT_MODEL}")
        
        response = bedrock.invoke_model(
            modelId=BEDROCK_SCRIPT_MODEL,
            body=json.dumps({
                "messages": [{"role": "user", "content": [{"text": prompt}]}],
                "inferenceConfig": {"maxTokens": SCRIPT_MAX_TOKENS, "temperature": SCRIPT_TEMPERATURE}
            })
        )
        
        model_time = time.time() - model_start
        logger.info(f"✅ [{script_id}] Model response received in {model_time:.2f}s")
        
        # Parse response
        parse_start = time.time()
        result = json.loads(response['body'].read())
        script_text = result['output']['message']['content'][0]['text']
        logger.info(f"📄 [{script_id}] Script text length: {len(script_text)} characters")
        
        # Extract JSON from response
        logger.debug(f"🔍 [{script_id}] Extracting JSON from model response")
        json_match = re.search(r'\{.*\}', script_text, re.DOTALL)
        
        if not json_match:
            logger.error(f"❌ [{script_id}] No JSON pattern found in response")
            logger.debug(f"📄 [{script_id}] Raw response: {script_text[:500]}...")
            return {"status": "error", "message": "Failed to parse script JSON", "script_id": script_id}
        
        script_data = json.loads(json_match.group())
        parse_time = time.time() - parse_start
        logger.info(f"✅ [{script_id}] JSON parsed successfully in {parse_time:.3f}s")
        logger.debug(f"🎭 [{script_id}] Script contains {len(script_data.get('scenes', []))} scenes")
        
        # Generate campaign name
        campaign_name = product.lower().replace(" ", "_")
        logger.info(f"📁 [{script_id}] Generated campaign name: {campaign_name}")
        
        # Save to S3
        s3_start = time.time()
        s3_uri = None
        try:
            logger.info(f"☁️ [{script_id}] Uploading script to S3...")
            s3 = boto3.client("s3", region_name=AWS_REGION)
            script_json = json.dumps(script_data, indent=2)
            s3_key = f"{S3_BASE_PATH}/{campaign_name}/scripts/{campaign_name}_script.json"
            logger.debug(f"🔑 [{script_id}] S3 key: {s3_key}")
            
            s3.put_object(
                Bucket=S3_BUCKET,
                Key=s3_key,
                Body=script_json,
                ContentType="application/json"
            )
            s3_uri = f"s3://{S3_BUCKET}/{s3_key}"
            s3_time = time.time() - s3_start
            logger.info(f"✅ [{script_id}] Script uploaded to S3 in {s3_time:.2f}s: {s3_uri}")
            
        except Exception as s3_error:
            s3_time = time.time() - s3_start
            logger.error(f"❌ [{script_id}] S3 upload failed after {s3_time:.2f}s: {s3_error}")
        
        total_time = time.time() - start_time
        logger.info(f"🎉 [{script_id}] Script generation completed successfully in {total_time:.2f}s")
        
        return {
            "status": "success",
            "script": script_data,
            "product": product,
            "target_audience": target_audience,
            "key_message": key_message,
            "campaign_name": campaign_name,
            "s3_uri": s3_uri,
            "script_id": script_id,
            "generation_time": total_time
        }
        
    except Exception as e:
        total_time = time.time() - start_time
        logger.exception(f"💥 [{script_id}] Script generation failed after {total_time:.2f}s")
        return {
            "status": "error", 
            "message": str(e),
            "script_id": script_id,
            "generation_time": total_time
        }

