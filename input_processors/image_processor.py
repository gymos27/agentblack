"""
Image Input Processor - Handles image input for the Manus Agent
"""

import logging
import os
from typing import Dict, Any, Optional
from pathlib import Path

# Set up module logger
logger = logging.getLogger("manus_agent.input_processors.image")

class ImageProcessor:
    """
    Processes image input for the Manus Agent
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the image processor
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.image_processing_available = False
        self._initialize_image_processing()
        
    def _initialize_image_processing(self):
        """Initialize image processing if dependencies are available"""
        try:
            from PIL import Image
            import numpy as np
            self.image_processing_available = True
            logger.info("Image processing initialized")
        except ImportError:
            logger.warning("PIL or numpy not found. Image processing will be limited.")
            logger.warning("Try: pip install pillow numpy")
            self.image_processing_available = False
    
    def process(self, input_data: str) -> Dict[str, Any]:
        """
        Process image input
        
        Args:
            input_data: Path to the image file
            
        Returns:
            Processed input data with image information and description
        """
        if not self.image_processing_available:
            return {"error": "Image processing not available", "type": "image"}
        
        try:
            from PIL import Image
            import numpy as np
            
            # Check if input is a valid file path
            if not isinstance(input_data, str) or not os.path.isfile(input_data):
                logger.error("Invalid image input: not a valid file path")
                return {"error": "Invalid image input: not a valid file path", "type": "image"}
            
            # Open and analyze the image
            image = Image.open(input_data)
            
            # Basic image information
            width, height = image.size
            format_type = image.format
            mode = image.mode
            
            # Convert image to base64 for potential inclusion in API calls
            import base64
            from io import BytesIO
            
            buffered = BytesIO()
            image.save(buffered, format=format_type)
            img_str = base64.b64encode(buffered.getvalue()).decode()
            
            # Generate image description using Gemini if API key is available
            description = self._generate_image_description(input_data)
            
            return {
                "content": description or "Image input received",
                "type": "image",
                "metadata": {
                    "width": width,
                    "height": height,
                    "format": format_type,
                    "mode": mode,
                    "path": input_data,
                    "base64": img_str
                },
                "has_description": description is not None
            }
                
        except Exception as e:
            logger.error(f"Error processing image input: {e}")
            return {"error": f"Error processing image input: {e}", "type": "image"}
    
    def _generate_image_description(self, image_path: str) -> Optional[str]:
        """
        Generate a description of the image using Gemini Vision
        
        Args:
            image_path: Path to the image file
            
        Returns:
            Description of the image or None if not available
        """
        try:
            import google.generativeai as genai
            from PIL import Image
            
            # Check for API key
            api_key = self.config.get("api_key")
            if not api_key:
                logger.warning("No Google API key provided for image description")
                return None
            
            # Configure the client library
            genai.configure(api_key=api_key, transport='rest')
            
            # Load the image
            img = Image.open(image_path)
            
            # Get a multimodal model
            model = genai.GenerativeModel('models/gemini-pro-vision')
            
            # Generate a description
            response = model.generate_content(["Describe this image in detail", img])
            
            return response.text
            
        except ImportError:
            logger.warning("Google Generative AI not available for image description")
            return None
        except Exception as e:
            logger.error(f"Error generating image description: {e}")
            return None
