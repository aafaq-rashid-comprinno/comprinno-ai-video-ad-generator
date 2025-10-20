from strands import Agent, tool
from strands.models import BedrockModel
from bedrock_agentcore.runtime import BedrockAgentCoreApp
import json
import re
import time
import logging
import os
import traceback
from tools.script_tool import generate_script
from tools.speech_tool import create_voiceover
from tools.video_tool import generate_video
from tools.music_tool import generate_background_music
from logging_config import setup_logging
from dotenv import load_dotenv

load_dotenv()
# Setup logging
setup_logging()

# Configuration with defaults
AWS_REGION = os.getenv("AWS_REGION")
BEDROCK_AGENT_MODEL = os.getenv("BEDROCK_AGENT_MODEL")
POLLY_DEFAULT_VOICE = os.getenv("POLLY_DEFAULT_VOICE")

logger = logging.getLogger(__name__)
logger.info("=== Video Advertisement Generator Starting ===")

app = BedrockAgentCoreApp()

# Initialize Bedrock model
logger.info(f"Initializing Bedrock model: {BEDROCK_AGENT_MODEL}")
try:
    model = BedrockModel(model_id=BEDROCK_AGENT_MODEL)
    logger.info("✅ Bedrock model initialized successfully")
except Exception as e:
    logger.error(f"❌ Failed to initialize Bedrock model: {e}")
    raise

# Create main agent with tools (excluding combiner)
logger.info("Creating agent with tools...")
agent = Agent(
    model=model,
    tools=[generate_script, create_voiceover, generate_background_music, generate_video],
system_prompt = """
You are a Video Advertisement Generator AI that creates video ad components from natural language descriptions.

When a user requests a video ad, extract the following parameters:
- Product Name
- Target Audience
- Key Message
- Duration (default: 30 seconds)
- Voice Actor (default: Joanna)
- Brand Image S3 URI

Execute the following steps in sequence using the provided tools EXACTLY ONCE EACH:
1. generate_script - Write a detailed advertisement script.
2. create_voiceover - Generate the voiceover for each scene.
3. generate_background_music - Create suitable background music.
4. generate_video - Create the video scenes.

CRITICAL RULES:
- Call each tool ONLY ONCE per request
- Do NOT retry tools if they succeed
- Do NOT call tools multiple times
- If a tool returns success, immediately proceed to the next tool
- Video generation takes time - this is normal, do not retry

DO NOT combine the final ad. The combination will be done manually later through the UI.

At the end, return the campaign details with all generated components ready for manual combination.
"""


)
logger.info("✅ Agent created with 4 tools")

@app.entrypoint
def video_ad_generator(payload):
    """
    Main entrypoint for video ad generation
    """
    request_id = f"req_{int(time.time())}"
    start_time = time.time()
    
    logger.info(f"🚀 [{request_id}] New video ad generation request")
    logger.debug(f"📥 [{request_id}] Payload: {payload}")
    
    try:
        user_prompt = payload.get("prompt", "")
        brand_image_s3_uri = payload.get("brand_image_s3_uri")
        
        if not user_prompt:
            logger.warning(f"⚠️ [{request_id}] No prompt provided")
            return {
                "status": "error", 
                "message": "No prompt provided",
                "request_id": request_id
            }
        
        if len(user_prompt.split()) < 5:
            logger.warning(f"⚠️ [{request_id}] Prompt too short: {len(user_prompt.split())} words")
            return {
                "status": "error",
                "message": "Prompt too short. Please provide more context.",
                "request_id": request_id
            }
        
        logger.info(f"📝 [{request_id}] Processing: {user_prompt[:100]}...")
        if brand_image_s3_uri:
            logger.info(f"🖼️ [{request_id}] Brand image S3 URI: {brand_image_s3_uri}")
        
        # Add brand image context to prompt if provided
        enhanced_prompt = user_prompt
        if brand_image_s3_uri:
            enhanced_prompt += f"\n\nBrand image S3 URI: {brand_image_s3_uri}"
        
        # Process with agent
        logger.info(f"🤖 [{request_id}] Calling agent")
        
        try:
            response = agent(enhanced_prompt)
            logger.info(f"✅ [{request_id}] Agent completed")
        except Exception as e:
            logger.error(f"❌ [{request_id}] Agent failed: {e}")
            return {
                "status": "error",
                "message": f"Agent failed: {e}",
                "request_id": request_id,
                "duration": time.time() - start_time
            }
        
        # Parse response
        try:
            content = response.message.get('content', [{}])
            result_text = content[0].get('text', '') if content else ''
            
            if not result_text:
                logger.warning(f"⚠️ [{request_id}] Empty response from agent")
                return {
                    "status": "error",
                    "message": "Empty response from agent",
                    "request_id": request_id
                }
            
            logger.debug(f"📄 [{request_id}] Response length: {len(result_text)} chars")
            
            # Try to parse as JSON, fallback to text
            try:
                parsed_result = json.loads(result_text)
                logger.info(f"✅ [{request_id}] JSON response parsed")
                result = {
                    "status": "success",
                    "request_id": request_id,
                    "duration": time.time() - start_time,
                    **parsed_result
                }
            except json.JSONDecodeError:
                logger.info(f"📝 [{request_id}] Plain text response")
                result = {
                    "status": "success",
                    "message": result_text,
                    "request_id": request_id,
                    "duration": time.time() - start_time
                }
            
            total_time = time.time() - start_time
            logger.info(f"🎉 [{request_id}] Request completed successfully in {total_time:.2f}s")
            return result
            
        except Exception as e:
            logger.exception(f"💥 [{request_id}] Failed to parse response")
            return {
                "status": "error",
                "message": f"Response parsing failed: {e}",
                "request_id": request_id,
                "duration": time.time() - start_time
            }
    
    except Exception as e:
        total_time = time.time() - start_time
        logger.exception(f"💥 [{request_id}] Unexpected error after {total_time:.2f}s")
        return {
            "status": "error",
            "message": f"Unexpected error: {e}",
            "request_id": request_id,
            "duration": total_time
        }

if __name__ == "__main__":
    logger.info("🚀 Starting Bedrock AgentCore App...")
    
    try:
        logger.info(f"🖥️ Python: {os.sys.version}")
        logger.info(f"📁 Working dir: {os.getcwd()}")
        logger.info(f"🌍 AWS Region: {AWS_REGION}")
        logger.info("🎬 Video Advertisement Generator ready!")
        logger.info("📡 Waiting for requests...")
        
        app.run()
        
    except KeyboardInterrupt:
        logger.info("⏹️ Stopped by user")
    except Exception as e:
        logger.exception(f"💥 Startup failed: {e}")
        raise
    finally:
        logger.info("🏁 Shutdown complete")
