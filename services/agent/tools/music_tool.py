from strands import tool
import requests
import os
import boto3
from dotenv import load_dotenv


load_dotenv()

# Configuration from environment variables
LOUDLY_API_KEY = os.getenv("LOUDLY_API_KEY")
LOUDLY_API_URL = os.getenv("LOUDLY_API_URL", "https://soundtracks.loudly.com/api/ai/prompt/songs")
AWS_REGION = os.getenv("AWS_REGION")
S3_BUCKET = os.getenv("S3_BUCKET")
S3_BASE_PATH = os.getenv("S3_BASE_PATH")
OUTPUT_BASE_DIR = os.getenv("OUTPUT_BASE_DIR", "output")
VIDEO_MIN_DURATION = int(os.getenv("VIDEO_MIN_DURATION", "30"))

@tool
def generate_background_music(script_data: dict, campaign_name: str = None, duration: int = None) -> dict:
    """Generate background music using Loudly API"""
    
    if not campaign_name:
        campaign_name = script_data.get("product", "campaign").lower().replace(" ", "_")
    
    if duration is None:
        duration = VIDEO_MIN_DURATION
    
    music_dir = f"{OUTPUT_BASE_DIR}/{campaign_name}/music"
    os.makedirs(music_dir, exist_ok=True)
    
    try:
        mood = _analyze_mood(script_data)
        
        # Enhanced prompt for better music generation
        prompt = f"Create {duration}-second {mood} background music for commercial advertisement. Style: professional, engaging, suitable for voiceover overlay. Tempo: moderate, non-distracting, brand-appropriate."
        
        response = requests.post(
            LOUDLY_API_URL,
            headers={'API-KEY': LOUDLY_API_KEY},
            data={'prompt': prompt, 'duration': duration, 'test': False}
        )
        
        if response.status_code != 200:
            return {"status": "error", "message": f"API error: {response.status_code}"}
        
        data = response.json()
        music_url = data.get('music_file_path')
        
        if not music_url:
            return {"status": "error", "message": "No music URL in response"}
        
        filepath = os.path.join(music_dir, f"{campaign_name}_background_music.mp3")
        
        download_response = requests.get(music_url)
        if download_response.status_code == 200:
            with open(filepath, 'wb') as f:
                f.write(download_response.content)
            
            # Upload to S3
            s3_uri = _upload_to_s3(filepath, campaign_name)
            
            return {
                "status": "success",
                "mood": mood,
                "duration": duration,
                "local_file": filepath,
                "s3_uri": s3_uri
            }
        else:
            return {"status": "error", "message": "Failed to download music"}
            
    except Exception as e:
        return {"status": "error", "message": str(e)}

def _upload_to_s3(filepath: str, campaign_name: str) -> str:
    """Upload music file to S3"""
    try:
        s3 = boto3.client("s3", region_name=AWS_REGION)
        filename = os.path.basename(filepath)
        s3_key = f"{S3_BASE_PATH}/{campaign_name}/music/{filename}"
        
        with open(filepath, 'rb') as f:
            s3.put_object(
                Bucket=S3_BUCKET,
                Key=s3_key,
                Body=f,
                ContentType="audio/mpeg"
            )
        
        return f"s3://{S3_BUCKET}/{s3_key}"
    except Exception as e:
        print(f"S3 upload failed: {e}")
        return None

def _analyze_mood(script_data: dict) -> str:
    """Analyze script to determine optimal music mood"""
    
    # Extract all text content
    title = script_data.get('title', '')
    scene_texts = []
    for scene in script_data.get('scenes', []):
        scene_texts.append(scene.get('audio', ''))
        scene_texts.append(scene.get('visual', ''))
    
    full_text = f"{title} {' '.join(scene_texts)}".lower()
    
    # Enhanced mood detection with weighted keywords
    mood_profiles = {
        'upbeat': {
            'keywords': ['energy', 'exciting', 'dynamic', 'active', 'vibrant', 'motivational', 'fast', 'powerful', 'boost', 'drive'],
            'weight': 2
        },
        'corporate': {
            'keywords': ['professional', 'business', 'success', 'achievement', 'growth', 'innovation', 'technology', 'solution', 'efficient'],
            'weight': 1.5
        },
        'cinematic': {
            'keywords': ['dramatic', 'epic', 'grand', 'inspiring', 'emotional', 'powerful', 'storytelling', 'journey', 'transform'],
            'weight': 1.8
        },
        'ambient': {
            'keywords': ['calm', 'peaceful', 'relaxing', 'serene', 'wellness', 'meditation', 'soothing', 'tranquil', 'gentle'],
            'weight': 1.2
        },
        'electronic': {
            'keywords': ['modern', 'digital', 'tech', 'futuristic', 'synthetic', 'smart', 'cyber', 'advanced', 'innovation'],
            'weight': 1.4
        }
    }
    
    # Calculate weighted scores
    mood_scores = {}
    for mood, profile in mood_profiles.items():
        score = sum(profile['weight'] for keyword in profile['keywords'] if keyword in full_text)
        mood_scores[mood] = score
    
    # Return highest scoring mood, default to corporate
    best_mood = max(mood_scores, key=mood_scores.get) if max(mood_scores.values()) > 0 else 'corporate'
    return best_mood
