from datetime import datetime
import sys

from flask import Flask, render_template, request, jsonify, send_file, session, redirect, url_for
import json
import os
import time
import boto3
from pathlib import Path
from werkzeug.utils import secure_filename
import jwt
import requests
from functools import wraps
import uuid
from datetime import datetime
from modules.combiner_video_audio import combine_final_ad
from dotenv import load_dotenv
from PIL import Image
import io

# Load environment variables
load_dotenv()

app = Flask(__name__)
app.secret_key = os.urandom(24)

# Configuration from environment variables
COGNITO_CLIENT_ID = os.getenv("COGNITO_CLIENT_ID")
COGNITO_USER_POOL_ID = os.getenv("COGNITO_USER_POOL_ID")
COGNITO_REGION = os.getenv("COGNITO_REGION")
COGNITO_JWKS_URL = f"https://cognito-idp.{COGNITO_REGION}.amazonaws.com/{COGNITO_USER_POOL_ID}/.well-known/jwks.json"

S3_BUCKET = os.getenv("S3_BUCKET")
S3_BASE_PATH = os.getenv("S3_BASE_PATH")
AGENT_RUNTIME_ARN = os.getenv("AGENT_RUNTIME_ARN")
AWS_REGION = os.getenv("AWS_REGION")

# File upload configuration
MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", "16777216"))  # 16MB
UPLOAD_EXTENSIONS = os.getenv("UPLOAD_EXTENSIONS", ".jpg,.jpeg,.png,.gif").split(",")
ALLOWED_EXTENSIONS = os.getenv("ALLOWED_EXTENSIONS", "jpg,jpeg,png,gif").split(",")

# Session configuration
SESSION_TIMEOUT = int(os.getenv("SESSION_TIMEOUT", "3600"))
SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "true").lower() == "true"
SESSION_COOKIE_HTTPONLY = os.getenv("SESSION_COOKIE_HTTPONLY", "true").lower() == "true"

# Video configuration
VIDEO_MIME_TYPE = os.getenv("VIDEO_MIME_TYPE", "video/mp4")
AUDIO_MIME_TYPE = os.getenv("AUDIO_MIME_TYPE", "audio/mpeg")
PRESIGNED_URL_EXPIRY = int(os.getenv("PRESIGNED_URL_EXPIRY", "3600"))

# Request configuration
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "300"))
MAX_RETRY_ATTEMPTS = int(os.getenv("MAX_RETRY_ATTEMPTS", "3"))

# Initialize AWS clients
s3_client = boto3.client('s3', region_name=AWS_REGION)
agentcore_client = boto3.client('bedrock-agentcore', region_name=AWS_REGION)
cognito_client = boto3.client('cognito-idp', region_name=COGNITO_REGION)

def resize_image_for_upload(file_obj, size=(1280, 720)):
    """Resize uploaded image to specified dimensions and return as BytesIO"""
    try:
        # Open image from file object
        img = Image.open(file_obj)
        # Convert to RGB (handles PNG with alpha, etc.)
        img = img.convert("RGB")
        # Resize to exact dimensions
        resized_img = img.resize(size)
        
        # Save to BytesIO as JPEG
        output = io.BytesIO()
        resized_img.save(output, format='JPEG', quality=95)
        output.seek(0)
        return output
    except Exception as e:
        raise Exception(f"Image resize failed: {e}")


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'access_token' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/login', methods=['GET', 'POST'])
def login():
    return render_template('login.html')

@app.route('/auth', methods=['POST'])
def authenticate():
    try:
        from pycognito import Cognito
        
        data = request.json
        username = data.get('username')
        password = data.get('password')
        new_password = data.get('new_password')
        
        if new_password:  # Handle password update
            temp_user = session.get('temp_user')
            if not temp_user:
                return jsonify({'status': 'error', 'message': 'Session expired'}), 401
                
            user = Cognito(
                user_pool_id=COGNITO_USER_POOL_ID,
                client_id=COGNITO_CLIENT_ID,
                username=temp_user['username']
            )
            
            # Use boto3 client directly for admin password set
            cognito_client.admin_set_user_password(
                UserPoolId=COGNITO_USER_POOL_ID,
                Username=temp_user['username'],
                Password=new_password,
                Permanent=True
            )
            
            # Now authenticate with new password
            user.authenticate(password=new_password)
            
            session['access_token'] = user.access_token
            session['username'] = username
            session.pop('temp_user', None)
            return jsonify({'status': 'success'})
        
        # Initial login attempt using pycognito
        try:
            user = Cognito(
                user_pool_id=COGNITO_USER_POOL_ID,
                client_id=COGNITO_CLIENT_ID,
                username=username
            )
            
            user.authenticate(password=password)
            
            # Normal successful login
            session['access_token'] = user.access_token
            session['username'] = username
            return jsonify({'status': 'success'})
            
        except Exception as e:
            error_msg = str(e)
            if 'Change password before authenticating' in error_msg or 'NEW_PASSWORD_REQUIRED' in error_msg:
                # Store user object for password change
                session['temp_user'] = {
                    'username': username,
                    'password': password
                }
                return jsonify({'status': 'new_password_required', 'username': username})
            elif 'NotAuthorizedException' in error_msg or 'Incorrect username or password' in error_msg:
                return jsonify({'status': 'error', 'message': 'Invalid username or password'}), 401
            else:
                return jsonify({'status': 'error', 'message': error_msg}), 401
        
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/')
@login_required
def index():
    return render_template('index.html')



# Add request tracking
active_requests = set()

@app.route('/generate', methods=['POST'])
@login_required
def generate_ad():
    try:
        # Get request ID for deduplication
        request_id = request.headers.get('X-Request-ID')
        if request_id and request_id in active_requests:
            return jsonify({'error': 'Request already in progress'}), 409
        
        if request_id:
            active_requests.add(request_id)
        # Handle both JSON and FormData
        if request.content_type and 'multipart/form-data' in request.content_type:
            # FormData with potential file upload
            product = request.form.get('product', '').strip()
            audience = request.form.get('audience', '').strip()
            message = request.form.get('message', '').strip()
            duration = int(request.form.get('duration', 30))
            voice = request.form.get('voice', 'Joanna')
            
            # Handle brand image upload to S3
            brand_image_s3_uri = None
            if 'brandImage' in request.files:
                file = request.files['brandImage']
                if file and file.filename:
                    # Create campaign name from product
                    campaign_name = product.lower().replace(" ", "_")
                    # Use .jpg extension since we convert to JPEG
                    filename = f"{secure_filename(os.path.splitext(file.filename)[0])}.jpg"
                    s3_key = f"{S3_BASE_PATH}/{campaign_name}/images/{filename}"
                    
                    try:
                        # Resize image to 1280x720 before upload
                        resized_image = resize_image_for_upload(file)
                        s3_client.upload_fileobj(
                            resized_image, 
                            S3_BUCKET, 
                            s3_key,
                            ExtraArgs={'ContentType': 'image/jpeg'}
                        )
                        brand_image_s3_uri = f"s3://{S3_BUCKET}/{s3_key}"
                    except Exception as e:
                        return jsonify({'error': f'Image upload failed: {e}'}), 500
        else:
            # JSON data (backward compatibility)
            data = request.json
            product = data.get('product', '').strip()
            audience = data.get('audience', '').strip()
            message = data.get('message', '').strip()
            duration = data.get('duration', 30)
            voice = data.get('voice', 'Joanna')
            brand_image_s3_uri = data.get('brand_image_s3_uri')
        
        if not all([product, audience, message]):
            return jsonify({'error': 'Product, audience, and message are required'}), 400
        
        if not brand_image_s3_uri:
            return jsonify({'error': 'Brand image is required'}), 400
        
        # Create prompt with brand image info
        prompt = f"Create a {duration}-second video ad for {product} targeting {audience}. Key message: {message}. Use voice: {voice}."
        
        # Call the agent via Bedrock AgentCore
        payload = json.dumps({
            "prompt": prompt,
            "brand_image_s3_uri": brand_image_s3_uri
        })
        
        response = agentcore_client.invoke_agent_runtime(
            agentRuntimeArn=AGENT_RUNTIME_ARN,
            runtimeSessionId = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ_") + uuid.uuid4().hex,
            payload=payload,
            qualifier="DEFAULT"
        )
        
        response_body = response['response'].read()
        result = json.loads(response_body)
        
        # Clean up request ID
        if request_id:
            active_requests.discard(request_id)
            
        return jsonify(result)  
            
    except Exception as e:
        # Clean up request ID on error
        request_id = request.headers.get('X-Request-ID')
        if request_id:
            active_requests.discard(request_id)
        return jsonify({'error': str(e)}), 500

@app.route('/combine/<campaign_name>', methods=['POST'])
@login_required
def combine_campaign(campaign_name):
    try:
        
        # Get campaign details to check if ready for combination
        details = get_s3_campaign_details(campaign_name)
        print(details)
        
        if not details['audio_files']:
            return jsonify({'error': 'No audio files found for campaign'}), 400
        if not details['video_files']:
            return jsonify({'error': 'No video files found for campaign'}), 400
        
        # Get duration from script if available
        duration = 30  # default
        if details.get('script') and details['script'].get('total_duration'):
            try:
                duration_str = details['script']['total_duration']
                duration = int(duration_str.split()[0])  # Extract number from "30 seconds"
            except:
                duration = 30
            
        # Call combiner tool with duration
        result = combine_final_ad(campaign_name, duration)
        
        if result['status'] == 'success':
            # Wait for S3 upload to complete
            import time
            time.sleep(5)
            return jsonify({'status': 'success', 'message': 'Campaign combined successfully! The final video is now available.'})
        else:
            return jsonify({'error': result.get('message', 'Combination failed')}), 500
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/job-status/<campaign_name>')
@login_required
def check_job_status(campaign_name):
    try:
        # Get job info from S3
        prefix = f"{S3_BASE_PATH}/{campaign_name}/videos/"
        response = s3_client.list_objects_v2(Bucket=S3_BUCKET, Prefix=prefix)
        
        if 'Contents' not in response:
            return jsonify({'status': 'no_jobs', 'message': 'No video jobs found'})
        
        # Find the latest job status file
        job_files = [obj['Key'] for obj in response['Contents'] if obj['Key'].endswith('video-generation-status.json')]
        if not job_files:
            return jsonify({'status': 'no_jobs', 'message': 'No job status files found'})
        
        # Get the latest job file
        latest_job_file = sorted(job_files)[-1]
        
        # Read job info
        obj = s3_client.get_object(Bucket=S3_BUCKET, Key=latest_job_file)
        job_info = json.loads(obj['Body'].read())
        
        # Check current job status with Bedrock
        bedrock_client = boto3.client('bedrock-runtime', region_name=AWS_REGION)
        
        try:
            result = bedrock_client.get_async_invoke(invocationArn=job_info['invocation_arn'])
            current_status = result['status']
            
            # Update job info if status changed
            if current_status != job_info.get('status'):
                job_info['status'] = current_status
                job_info['last_checked'] = datetime.utcnow().isoformat()
                
                # Save updated status back to S3
                s3_client.put_object(
                    Bucket=S3_BUCKET,
                    Key=latest_job_file,
                    Body=json.dumps(job_info),
                    ContentType="application/json"
                )
            
            # If completed, download the video files
            if current_status == 'Completed' and 'output' in result:
                output_location = result['output']['s3Location']['uri']
                print(f"Video completed: {output_location}")
                
                return jsonify({
                    'status': 'completed',
                    'job_id': job_info['job_id'],
                    'output_location': output_location,
                    'message': 'Video generation completed successfully'
                })
            elif current_status == 'Failed':
                return jsonify({
                    'status': 'failed',
                    'job_id': job_info['job_id'],
                    'message': 'Video generation failed'
                })
            else:
                return jsonify({
                    'status': 'in_progress',
                    'job_id': job_info['job_id'],
                    'message': f'Video generation in progress: {current_status}'
                })
                
        except Exception as bedrock_error:
            return jsonify({
                'status': 'error',
                'message': f'Failed to check job status: {str(bedrock_error)}'
            })
            
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/campaigns')
@login_required
def list_campaigns():
    try:
        # Try S3 first
        try:
            campaigns = []
            
            # List all campaign directories in S3
            response = s3_client.list_objects_v2(
                Bucket=S3_BUCKET,
                Prefix=f"{S3_BASE_PATH}/",
                Delimiter='/'
            )
            
            if 'CommonPrefixes' in response:
                for prefix in response['CommonPrefixes']:
                    campaign_path = prefix['Prefix']
                    campaign_name = campaign_path.split('/')[-2]  # Extract campaign name
                    
                    if campaign_name:  # Skip empty names
                        campaign_data = get_s3_campaign_details(campaign_name)
                        campaigns.append(campaign_data)
            
            return jsonify(campaigns)
            
        except Exception as s3_error:
            # Fallback to local files if S3 fails
            print(f"S3 access failed, falling back to local files: {s3_error}")
            
            campaigns = []
            output_base_dir = os.getenv('OUTPUT_BASE_DIR', 'output')
            output_dir = Path(f"../{output_base_dir}").resolve()
            
            if output_dir.exists():
                for campaign_dir in output_dir.iterdir():
                    if campaign_dir.is_dir():
                        campaign_data = get_local_campaign_details(campaign_dir)
                        campaigns.append(campaign_data)
            
            return jsonify(campaigns)
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/campaign/<campaign_name>')
def get_campaign(campaign_name):
    try:
        details = get_s3_campaign_details(campaign_name)
        return jsonify(details)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/video/<campaign_name>')
def serve_video(campaign_name):
    try:
        # Try S3 first
        try:
            video_key = f"{S3_BASE_PATH}/{campaign_name}/final/{campaign_name}_final_ad.{os.getenv('VIDEO_FORMAT', 'mp4')}"
            
            # Generate presigned URL for video streaming
            url = s3_client.generate_presigned_url(
                'get_object',
                Params={'Bucket': S3_BUCKET, 'Key': video_key},
                ExpiresIn=PRESIGNED_URL_EXPIRY
            )
            
            return jsonify({'video_url': url})
        except:
            # Fallback to local file
            output_dir = Path(f"../{os.getenv('OUTPUT_BASE_DIR', 'output')}").resolve()
            video_path = output_dir / campaign_name / f"{campaign_name}_final_ad.{os.getenv('VIDEO_FORMAT', 'mp4')}"
            if video_path.exists():
                return send_file(video_path, mimetype=VIDEO_MIME_TYPE)
            else:
                return jsonify({'error': 'Video not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 404

@app.route('/raw-video/<campaign_name>/<filename>')
def serve_raw_video(campaign_name, filename):
    try:
        # List all objects in the videos directory to find the job subdirectory
        prefix = f"{S3_BASE_PATH}/{campaign_name}/videos/"
        response = s3_client.list_objects_v2(Bucket=S3_BUCKET, Prefix=prefix)
        
        if 'Contents' in response:
            # Find the first output file in any job subdirectory
            output_filename = f"output.{os.getenv('VIDEO_FORMAT', 'mp4')}"
            for obj in response['Contents']:
                if obj['Key'].endswith(f'/{output_filename}'):
                    video_key = obj['Key']
                    
                    url = s3_client.generate_presigned_url(
                        'get_object',
                        Params={'Bucket': S3_BUCKET, 'Key': video_key},
                        ExpiresIn=PRESIGNED_URL_EXPIRY
                    )
                    
                    return jsonify({'video_url': url})
        
        return jsonify({'error': 'Raw video not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 404

@app.route('/audio/<campaign_name>/<filename>')
def serve_audio(campaign_name, filename):
    try:
        audio_key = f"{S3_BASE_PATH}/{campaign_name}/voiceovers/{filename}"
        
        url = s3_client.generate_presigned_url(
            'get_object',
            Params={'Bucket': S3_BUCKET, 'Key': audio_key},
            ExpiresIn=PRESIGNED_URL_EXPIRY
        )
        
        return jsonify({'audio_url': url})
    except Exception as e:
        return jsonify({'error': str(e)}), 404

@app.route('/music/<campaign_name>/<filename>')
def serve_music(campaign_name, filename):
    try:
        music_key = f"{S3_BASE_PATH}/{campaign_name}/music/{filename}"
        
        url = s3_client.generate_presigned_url(
            'get_object',
            Params={'Bucket': S3_BUCKET, 'Key': music_key},
            ExpiresIn=PRESIGNED_URL_EXPIRY
        )
        
        return jsonify({'audio_url': url})
    except Exception as e:
        return jsonify({'error': str(e)}), 404

def get_local_campaign_details(campaign_dir):
    """Get campaign details from local files (fallback)"""
    campaign_name = campaign_dir.name
    
    # Check for assets
    video_format = os.getenv('VIDEO_FORMAT', 'mp4')
    audio_format = os.getenv('POLLY_OUTPUT_FORMAT', 'mp3')
    
    final_video = campaign_dir / f"{campaign_name}_final_ad.{video_format}"
    script_file = None
    script_data = None
    
    # Find script file
    scripts_dir = campaign_dir / "scripts"
    if scripts_dir.exists():
        script_files = list(scripts_dir.glob("*.json"))
        if script_files:
            script_file = script_files[0]
            try:
                with open(script_file, 'r') as f:
                    script_data = json.load(f)
            except:
                pass
    
    # Get audio files
    audio_files = []
    audio_dir = campaign_dir / "audio"
    if audio_dir.exists():
        audio_files = sorted([f.name for f in audio_dir.glob(f"*.{audio_format}")])
    
    # Get music files
    music_files = []
    music_dir = campaign_dir / "music"
    if music_dir.exists():
        music_files = [f.name for f in music_dir.glob(f"*.{audio_format}")]
    
    # Get video files
    video_files = []
    videos_dir = campaign_dir / "videos"
    if videos_dir.exists():
        video_files = [f.name for f in videos_dir.glob(f"*.{video_format}")]
    
    # Determine combination status (music is optional)
    has_components = bool(audio_files and video_files)
    is_combined = final_video.exists()
    can_combine = has_components and not is_combined
    
    return {
        'name': campaign_name,
        'display_name': campaign_name.replace('_', ' ').title(),
        'has_final_video': final_video.exists(),
        'is_combined': is_combined,
        'can_combine': can_combine,
        'has_components': has_components,
        'script': script_data,
        'audio_files': audio_files,
        'music_files': music_files,
        'video_files': video_files,
        'source': 'local'
    }

def get_s3_campaign_details(campaign_name):
    """Get campaign details from S3"""
    
    video_format = os.getenv('VIDEO_FORMAT', 'mp4')
    audio_format = os.getenv('POLLY_OUTPUT_FORMAT', 'mp3')
    
    # Check for final video
    final_video_key = f"{S3_BASE_PATH}/{campaign_name}/final/{campaign_name}_final_ad.{video_format}"
    has_final_video = s3_object_exists(final_video_key)
    
    # Get script data
    script_data = None
    script_key = f"{S3_BASE_PATH}/{campaign_name}/scripts/{campaign_name}_script.json"
    if s3_object_exists(script_key):
        try:
            obj = s3_client.get_object(Bucket=S3_BUCKET, Key=script_key)
            script_data = json.loads(obj['Body'].read())
        except:
            pass
    
    # List audio files
    audio_files = list_s3_files(f"{S3_BASE_PATH}/{campaign_name}/voiceovers/", f".{audio_format}")
    
    # List music files  
    music_files = list_s3_files(f"{S3_BASE_PATH}/{campaign_name}/music/", f".{audio_format}")
    
    # List video files
    video_files = list_s3_files(f"{S3_BASE_PATH}/{campaign_name}/videos/", f".{video_format}")
    
    # Determine combination status (music is optional)
    has_components = bool(audio_files and video_files)
    is_combined = has_final_video
    can_combine = has_components and not is_combined
    
    return {
        'name': campaign_name,
        'display_name': campaign_name.replace('_', ' ').title(),
        'has_final_video': has_final_video,
        'is_combined': is_combined,
        'can_combine': can_combine,
        'has_components': has_components,
        'script': script_data,
        'audio_files': [f.split('/')[-1] for f in audio_files],
        'music_files': [f.split('/')[-1] for f in music_files], 
        'video_files': [f.split('/')[-1] for f in video_files],
        'source': 's3'
    }

def s3_object_exists(key):
    """Check if S3 object exists"""
    try:
        s3_client.head_object(Bucket=S3_BUCKET, Key=key)
        return True
    except:
        return False

def list_s3_files(prefix, extension):
    """List S3 files with given prefix and extension"""
    try:
        response = s3_client.list_objects_v2(Bucket=S3_BUCKET, Prefix=prefix)
        if 'Contents' in response:
            return [obj['Key'] for obj in response['Contents'] 
                   if obj['Key'].endswith(extension)]
        return []
    except:
        return []

if __name__ == '__main__':
    os.makedirs('templates', exist_ok=True)
    port = int(os.getenv('SERVER_PORT', '5000'))
    host = os.getenv('SERVER_HOST', '0.0.0.0')
    debug_mode = os.getenv('FLASK_ENV', 'production') != 'production'
    app.run(debug=debug_mode, port=port, host=host)
