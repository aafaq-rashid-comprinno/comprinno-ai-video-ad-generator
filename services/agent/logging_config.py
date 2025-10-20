import logging
import os
import sys

def setup_logging():
    """Setup simple stdout-only logging"""
    
    log_level = os.getenv("LOG_LEVEL", "INFO").upper()
    log_format = os.getenv("LOG_FORMAT", "%(asctime)s [%(levelname)s] %(message)s")
    log_date_format = os.getenv("LOG_DATE_FORMAT", "%H:%M:%S")
    
    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level))
    root_logger.handlers.clear()
    
    # Console handler only
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(getattr(logging, log_level))
    console_handler.setFormatter(logging.Formatter(
        log_format,
        datefmt=log_date_format
    ))
    root_logger.addHandler(console_handler)
    
    # Suppress noisy loggers
    logging.getLogger('boto3').setLevel(logging.WARNING)
    logging.getLogger('botocore').setLevel(logging.WARNING)
    logging.getLogger('urllib3').setLevel(logging.WARNING)
    
    logging.info(f"Logging initialized - stdout only, level: {log_level}")
