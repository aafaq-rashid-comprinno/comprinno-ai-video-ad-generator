
import subprocess
import os
import json
import boto3
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configuration from environment variables
AWS_REGION = os.getenv("AWS_REGION")
S3_BUCKET = os.getenv("S3_BUCKET")
S3_BASE_PATH = os.getenv("S3_BASE_PATH")
OUTPUT_BASE_DIR = os.getenv("OUTPUT_BASE_DIR", "output")
VIDEO_FORMAT = os.getenv("VIDEO_FORMAT", "mp4")
POLLY_OUTPUT_FORMAT = os.getenv("POLLY_OUTPUT_FORMAT", "mp3")
FFMPEG_AUDIO_CODEC = os.getenv("FFMPEG_AUDIO_CODEC", "aac")
FFMPEG_VIDEO_CODEC = os.getenv("FFMPEG_VIDEO_CODEC", "copy")
FFMPEG_AUDIO_BITRATE = os.getenv("FFMPEG_AUDIO_BITRATE", "128k")
VOICE_VOLUME = float(os.getenv("VOICE_VOLUME", "2.0"))
MUSIC_VOLUME = float(os.getenv("MUSIC_VOLUME", "0.2"))
VIDEO_MIN_DURATION = int(os.getenv("VIDEO_MIN_DURATION", "30"))

def combine_final_ad(campaign_name: str, target_duration: int = None) -> dict:
    """Combine video and audio into final advertisement using FFmpeg with S3 file discovery"""
    
    if target_duration is None:
        target_duration = VIDEO_MIN_DURATION
    
    print(f"🎬 [COMBINER] Starting final ad combination for campaign: {campaign_name}")
    print(f"🎬 [COMBINER] Target duration: {target_duration} seconds")
    
    try:
        # Download campaign files from S3
        print(f"🎬 [COMBINER] Downloading campaign files from S3...")
        files = _download_campaign_files_from_s3(campaign_name)
        
        print(f"🎬 [COMBINER] File download results:")
        print(f"🎬 [COMBINER] - Video files: {len(files['video_files'])}")
        print(f"🎬 [COMBINER] - Audio files: {len(files['audio_files'])}")
        print(f"🎬 [COMBINER] - Music files: {len(files['music_files'])}")
        
        if not files["video_files"]:
            print(f"🎬 [COMBINER] ❌ No video files found")
            return {"status": "error", "message": "No video files found"}
        
        if not files["audio_files"]:
            print(f"🎬 [COMBINER] ❌ No audio files found")
            return {"status": "error", "message": "No audio files found"}
        
        # Use the first video file and all audio files
        video_file = files["video_files"][0]
        audio_files = files["audio_files"]
        music_file = files["music_files"][0] if files["music_files"] else None
        
        print(f"🎬 [COMBINER] Using video file: {video_file}")
        print(f"🎬 [COMBINER] Using {len(audio_files)} audio files")
        if music_file:
            print(f"🎬 [COMBINER] Using music file: {music_file}")
        
        # Create final video
        output_dir = f"{OUTPUT_BASE_DIR}/{campaign_name}"
        os.makedirs(output_dir, exist_ok=True)
        final_video = f"{output_dir}/{campaign_name}_final_ad.{VIDEO_FORMAT}"
        
        # Step 1: Concatenate audio files if multiple
        print(f"🎬 [COMBINER] Step 1: Audio concatenation")
        combined_audio = _concatenate_audio_files(audio_files, output_dir, campaign_name, target_duration)
        
        # Step 2: Combine video with audio and music (NO DURATION TRUNCATION)
        print(f"🎬 [COMBINER] Step 2: Video-audio-music combination")
        result = _combine_video_audio(video_file, combined_audio, final_video, music_file, target_duration)
        
        if result["status"] != "success":
            return result
        
        # Step 3: Upload to S3
        print(f"🎬 [COMBINER] Step 3: S3 upload")
        s3_uri = _upload_to_s3(final_video, campaign_name)
        
        # Step 4: Cleanup local files
        print(f"🎬 [COMBINER] Step 4: Cleanup local files")
        _cleanup_local_files(output_dir)
        
        return {
            "status": "success",
            "s3_uri": s3_uri,
            "has_music": music_file is not None,
            "message": f"✅ Video advertisement created successfully! Final video uploaded to S3"
        }
        
    except Exception as e:
        print(f"🎬 [COMBINER] ❌ Final ad combination failed: {str(e)}")
        return {"status": "error", "message": f"Combination failed: {str(e)}"}

def _download_campaign_files_from_s3(campaign_name: str) -> dict:
    """Download campaign files from S3"""
    
    print(f"🎬 [COMBINER] Downloading files for campaign: {campaign_name}")
    
    try:
        s3 = boto3.client("s3", region_name=AWS_REGION)
        bucket = S3_BUCKET
        prefix = f"{S3_BASE_PATH}/{campaign_name}/"
        
        # List all objects in the campaign folder
        response = s3.list_objects_v2(Bucket=bucket, Prefix=prefix)
        
        video_files = []
        audio_files = []
        music_files = []
        
        if 'Contents' in response:
            print(f"🎬 [COMBINER] Found {len(response['Contents'])} objects in S3:")
            for obj in response['Contents']:
                key = obj['Key']
                print(f"🎬 [COMBINER] S3 Object: {key}")
                
                # Download video files (handle job ID subdirectories)
                if key.endswith(f'output.{VIDEO_FORMAT}') and '/videos/' in key:
                    local_path = f"{OUTPUT_BASE_DIR}/{campaign_name}/video_{len(video_files)}.{VIDEO_FORMAT}"
                    os.makedirs(os.path.dirname(local_path), exist_ok=True)
                    s3.download_file(bucket, key, local_path)
                    video_files.append(local_path)
                    print(f"🎬 [COMBINER] Downloaded video: {key} -> {local_path}")
                
                # Download audio files
                elif key.endswith(f'.{POLLY_OUTPUT_FORMAT}') and '/voiceovers/' in key:
                    filename = os.path.basename(key)
                    local_path = f"{OUTPUT_BASE_DIR}/{campaign_name}/audio/{filename}"
                    os.makedirs(os.path.dirname(local_path), exist_ok=True)
                    s3.download_file(bucket, key, local_path)
                    audio_files.append(local_path)
                    print(f"🎬 [COMBINER] Downloaded audio: {key} -> {local_path}")
                
                # Download music files
                elif key.endswith(f'.{POLLY_OUTPUT_FORMAT}') and '/music/' in key:
                    filename = os.path.basename(key)
                    local_path = f"{OUTPUT_BASE_DIR}/{campaign_name}/music/{filename}"
                    os.makedirs(os.path.dirname(local_path), exist_ok=True)
                    s3.download_file(bucket, key, local_path)
                    music_files.append(local_path)
                    print(f"🎬 [COMBINER] Downloaded music: {key} -> {local_path}")
        
        # Sort audio files to ensure proper order
        audio_files.sort()
        
        return {
            "video_files": video_files,
            "audio_files": audio_files,
            "music_files": music_files
        }
        
    except Exception as e:
        print(f"🎬 [COMBINER] ❌ S3 download failed: {e}")
        return {"video_files": [], "audio_files": [], "music_files": []}

def _concatenate_audio_files(audio_files: list, output_dir: str, campaign_name: str, target_duration: int) -> str:
    """Concatenate multiple audio files into one without duration limit"""
    
    if len(audio_files) == 1:
        return audio_files[0]
    
    combined_audio = f"{output_dir}/combined_audio.{POLLY_OUTPUT_FORMAT}"
    file_list = f"{output_dir}/audio_list.txt"
    
    with open(file_list, 'w') as f:
        for audio_file in audio_files:
            f.write(f"file '{os.path.abspath(audio_file)}'\n")
    
    # Concatenate without duration limit
    cmd = [
        'ffmpeg', '-f', 'concat', '-safe', '0', '-i', file_list, '-t', str(target_duration),
        '-c', 'copy', combined_audio, '-y'
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if result.returncode != 0:
        raise Exception(f"Audio concatenation failed: {result.stderr}")
    
    return combined_audio

def _combine_video_audio(video_file: str, audio_file: str, output_file: str, music_file: str = None, target_duration: int = None) -> dict:
    """Combine video, audio, and optional background music using FFmpeg WITHOUT duration truncation"""
    
    if target_duration is None:
        target_duration = VIDEO_MIN_DURATION
    
    print(f"🎬 [COMBINER] Combining video and audio:")
    print(f"🎬 [COMBINER] - Video: {video_file}")
    print(f"🎬 [COMBINER] - Audio: {audio_file}")
    if music_file:
        print(f"🎬 [COMBINER] - Music: {music_file}")
    print(f"🎬 [COMBINER] - Output: {output_file}")
    
    if music_file and os.path.exists(music_file):
        # Combine video, voiceover, and background music with proper volume levels
        cmd = [
            'ffmpeg', '-i', video_file, '-i', audio_file, '-i', music_file,
            '-filter_complex', f'[1:a]volume={VOICE_VOLUME}[voice];[2:a]volume={MUSIC_VOLUME}[music];[voice][music]amix=inputs=2:duration=first[audio]',
            '-map', '0:v', '-map', '[audio]',
            '-c:v', FFMPEG_VIDEO_CODEC, '-c:a', FFMPEG_AUDIO_CODEC, '-t', str(target_duration), '-b:a', FFMPEG_AUDIO_BITRATE,
            '-shortest',
            output_file, '-y'
        ]
        print(f"🎬 [COMBINER] Using music with voice volume {VOICE_VOLUME}, music volume {MUSIC_VOLUME}")
    else:
        # Combine video and voiceover only with boosted volume
        cmd = [
            'ffmpeg', '-i', video_file, '-i', audio_file,
            '-filter_complex', f'[1:a]volume={VOICE_VOLUME}[audio]',
            '-map', '0:v', '-map', '[audio]',
            '-c:v', FFMPEG_VIDEO_CODEC, '-c:a', FFMPEG_AUDIO_CODEC, '-t', str(target_duration), '-b:a', FFMPEG_AUDIO_BITRATE,
            '-shortest',
            output_file, '-y'
        ]
        print(f"🎬 [COMBINER] No music - using voiceover only with volume {VOICE_VOLUME}")
    
    print(f"🎬 [COMBINER] Running FFmpeg command: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if result.returncode == 0:
        print(f"🎬 [COMBINER] ✅ Video-audio combination successful")
        return {"status": "success"}
    else:
        print(f"🎬 [COMBINER] ❌ FFmpeg stderr: {result.stderr}")
        return {"status": "error", "message": f"FFmpeg error: {result.stderr}"}

def _upload_to_s3(final_video: str, campaign_name: str) -> str:
    """Upload final video to S3"""
    
    try:
        s3 = boto3.client("s3", region_name=AWS_REGION)
        s3_key = f"{S3_BASE_PATH}/{campaign_name}/final/{campaign_name}_final_ad.{VIDEO_FORMAT}"
        
        with open(final_video, 'rb') as f:
            s3.put_object(
                Bucket=S3_BUCKET,
                Key=s3_key,
                Body=f,
                ContentType=f"video/{VIDEO_FORMAT}"
            )
        
        return f"s3://{S3_BUCKET}/{s3_key}"
        
    except Exception as e:
        print(f"🎬 [COMBINER] ❌ S3 upload failed: {e}")
        return None

def _cleanup_local_files(output_dir: str):
    """Remove all local files after S3 upload"""
    import shutil
    
    try:
        if os.path.exists(output_dir):
            shutil.rmtree(output_dir)
            print(f"🎬 [COMBINER] ✅ Local files cleaned up: {output_dir}")
    except Exception as e:
        print(f"🎬 [COMBINER] ⚠️ Cleanup failed: {str(e)}")
