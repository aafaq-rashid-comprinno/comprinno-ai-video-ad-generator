from strands import tool
import boto3
import os
import json
from dotenv import load_dotenv


load_dotenv()

# Configuration from environment variables
AWS_REGION = os.getenv("AWS_REGION")
POLLY_DEFAULT_VOICE = os.getenv("POLLY_DEFAULT_VOICE")
POLLY_ENGINE = os.getenv("POLLY_ENGINE")
POLLY_OUTPUT_FORMAT = os.getenv("POLLY_OUTPUT_FORMAT")
POLLY_VALID_NEURAL_VOICES = os.getenv("POLLY_VALID_NEURAL_VOICES", "Matthew,Joanna,Amy,Brian").split(",")
S3_BUCKET = os.getenv("S3_BUCKET")
S3_BASE_PATH = os.getenv("S3_BASE_PATH")
OUTPUT_BASE_DIR = os.getenv("OUTPUT_BASE_DIR")
VIDEO_SCENE_DURATION = int(os.getenv("VIDEO_SCENE_DURATION", "6"))

@tool
def create_voiceover(script_data: dict, voice: str = None, campaign_name: str = None) -> dict:
    """Generate voiceover audio files for each scene using Amazon Polly"""
    
    if voice is None:
        voice = POLLY_DEFAULT_VOICE
    
    if not campaign_name:
        campaign_name = script_data.get("product", "campaign").lower().replace(" ", "_")
    
    print(f"🎙️ [SPEECH] Starting voiceover generation for campaign: {campaign_name}")
    print(f"🎙️ [SPEECH] Requested voice: {voice}")
    
    polly = boto3.client("polly", region_name=AWS_REGION)
    s3 = boto3.client("s3", region_name=AWS_REGION)
    print(f"🎙️ [SPEECH] AWS clients initialized for region: {AWS_REGION}")
    
    # Voice validation
    if voice not in POLLY_VALID_NEURAL_VOICES:
        print(f"🎙️ [SPEECH] ⚠️ Invalid voice '{voice}', defaulting to '{POLLY_DEFAULT_VOICE}'")
        voice = POLLY_DEFAULT_VOICE
    else:
        print(f"🎙️ [SPEECH] ✅ Voice '{voice}' is valid for neural engine")
    
    # Create output directory
    output_dir = f"{OUTPUT_BASE_DIR}/{campaign_name}/audio"
    os.makedirs(output_dir, exist_ok=True)
    print(f"🎙️ [SPEECH] Created output directory: {output_dir}")
    
    results = []
    
    # Handle the nested script structure from script tool
    if "script" in script_data and isinstance(script_data["script"], dict):
        # Script data is nested under "script" key
        script = script_data["script"]
        scenes = script.get("scenes", [])
        print(f"🎙️ [SPEECH] Using nested script structure")
    else:
        # Direct script structure
        script = script_data
        scenes = script.get("scenes", [])
        print(f"🎙️ [SPEECH] Using direct script structure")
    
    print(f"🎙️ [SPEECH] Found {len(scenes)} scenes to process")
    
    if len(scenes) == 0:
        print(f"🎙️ [SPEECH] ❌ No scenes found in script data")
        print(f"🎙️ [SPEECH] Script data keys: {list(script_data.keys())}")
        if "script" in script_data:
            print(f"🎙️ [SPEECH] Nested script keys: {list(script_data['script'].keys())}")
        return {
            "status": "error",
            "message": "No scenes found in script data",
            "campaign_name": campaign_name
        }
    
    # Process each scene separately
    for scene in scenes:
        scene_num = scene["scene_number"]
        audio_text = scene["audio"]
        
        # Wrap in SSML speak tags and add timing controls for configurable scene duration
        if not audio_text.strip().startswith('<speak>'):
            # Add prosody and breaks to ensure proper scene duration
            audio_text = f"<speak><prosody rate='medium'>{audio_text}</prosody><break time='1s'/></speak>"
        else:
            # If already wrapped, ensure it has timing controls
            if '<break' not in audio_text and '<prosody' not in audio_text:
                audio_text = audio_text.replace('<speak>', '<speak><prosody rate="medium">').replace('</speak>', '</prosody><break time="1s"/></speak>')
        
        audio_file = f"{output_dir}/{campaign_name}_scene_{scene_num}.{POLLY_OUTPUT_FORMAT}"
        
        print(f"🎙️ [SPEECH] Processing scene {scene_num}")
        print(f"🎙️ [SPEECH] Audio text length: {len(audio_text)} characters")
        print(f"🎙️ [SPEECH] Output file: {audio_file}")
        
        try:
            # Try Neural engine first
            try:
                print(f"🎙️ [SPEECH] Attempting neural engine for scene {scene_num}")
                response = polly.synthesize_speech(
                    Text=audio_text,
                    OutputFormat=POLLY_OUTPUT_FORMAT,
                    VoiceId=voice,
                    Engine=POLLY_ENGINE,
                    TextType='ssml'
                )
                engine_used = POLLY_ENGINE
                print(f"🎙️ [SPEECH] ✅ {POLLY_ENGINE} engine successful for scene {scene_num}")
            except Exception as e:
                print(f"🎙️ [SPEECH] ❌ {POLLY_ENGINE} engine failed for scene {scene_num}: {e}")
                print(f"🎙️ [SPEECH] Attempting standard engine fallback for scene {scene_num}")
                # Fallback to Standard engine
                response = polly.synthesize_speech(
                    Text=audio_text,
                    OutputFormat=POLLY_OUTPUT_FORMAT,
                    VoiceId=voice,
                    Engine='standard',
                    TextType='ssml'
                )
                engine_used = "standard"
                print(f"🎙️ [SPEECH] ✅ Standard engine successful for scene {scene_num}")
            
            # Save audio file locally
            print(f"🎙️ [SPEECH] Saving audio file locally for scene {scene_num}")
            audio_data = response['AudioStream'].read()
            with open(audio_file, 'wb') as file:
                file.write(audio_data)
            print(f"🎙️ [SPEECH] ✅ Local file saved: {audio_file} ({len(audio_data)} bytes)")
            
            # Upload to S3
            s3_key = f"{S3_BASE_PATH}/{campaign_name}/voiceovers/{campaign_name}_scene_{scene_num}.{POLLY_OUTPUT_FORMAT}"
            s3_uri = None
            try:
                print(f"🎙️ [SPEECH] Uploading scene {scene_num} to S3: {s3_key}")
                s3.put_object(
                    Bucket=S3_BUCKET,
                    Key=s3_key,
                    Body=audio_data,
                    ContentType=f"audio/{POLLY_OUTPUT_FORMAT}"
                )
                s3_uri = f"s3://{S3_BUCKET}/{s3_key}"
                print(f"🎙️ [SPEECH] ✅ S3 upload successful for scene {scene_num}: {s3_uri}")
            except Exception as s3_error:
                print(f"🎙️ [SPEECH] ❌ S3 upload failed for scene {scene_num}: {s3_error}")
            
            results.append({
                "scene_number": scene_num,
                "engine": engine_used,
                "voice": voice,
                "status": "success",
                "output_file": audio_file,
                "s3_uri": s3_uri,
                "text_length": len(audio_text),
                "format": POLLY_OUTPUT_FORMAT
            })
            print(f"🎙️ [SPEECH] ✅ Scene {scene_num} completed successfully")
            
        except Exception as e:
            # Scene failed, but continue with others
            print(f"🎙️ [SPEECH] ❌ Scene {scene_num} failed completely: {e}")
            results.append({
                "scene_number": scene_num,
                "status": "failed",
                "error": str(e),
                "voice": voice
            })
    
    # Calculate success rate
    successful_scenes = len([r for r in results if r.get("status") == "success"])
    print(f"🎙️ [SPEECH] Processing complete: {successful_scenes}/{len(scenes)} scenes successful")
    
    return {
        "status": "success" if successful_scenes > 0 else "error",
        "voice_used": voice,
        "scenes_processed": len(scenes),
        "scenes_successful": successful_scenes,
        "results": results,
        "campaign_name": campaign_name
    }
