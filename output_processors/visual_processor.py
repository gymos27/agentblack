"""
Visual Output Processor - Handles visual/graphical output for the Manus Agent
"""

import logging
import os
from typing import Dict, Any, Optional
from pathlib import Path

# Set up module logger
logger = logging.getLogger("manus_agent.output_processors.visual")

class VisualOutputProcessor:
    """
    Processes visual/graphical output for the Manus Agent
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the visual output processor
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.visual_processing_available = False
        self._initialize_visual_processing()
        
    def _initialize_visual_processing(self):
        """Initialize visual processing if dependencies are available"""
        try:
            import matplotlib
            matplotlib.use('Agg')  # Use non-interactive backend
            import matplotlib.pyplot as plt
            from PIL import Image
            
            self.visual_processing_available = True
            logger.info("Visual output processing initialized")
        except ImportError:
            logger.warning("Matplotlib or PIL not found. Visual output will be limited.")
            logger.warning("Try: pip install matplotlib pillow")
            self.visual_processing_available = False
    
    def process(self, output_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process visual output
        
        Args:
            output_data: The output data to process
            
        Returns:
            Processed output data
        """
        # Check if visual processing is available
        if not self.visual_processing_available:
            logger.warning("Visual processing not available")
            return {"error": "Visual processing not available", "type": "visual"}
        
        # Extract visualization data if available
        visualization_data = output_data.get("visualization_data")
        if not visualization_data:
            logger.error("No visualization data provided")
            return {"error": "No visualization data provided", "type": "visual"}
        
        # Determine visualization type
        viz_type = visualization_data.get("type", "text")
        
        if viz_type == "chart":
            return self._process_chart(visualization_data)
        elif viz_type == "image":
            return self._process_image(visualization_data)
        elif viz_type == "text_styling":
            return self._process_text_styling(visualization_data)
        else:
            logger.error(f"Unsupported visualization type: {viz_type}")
            return {"error": f"Unsupported visualization type: {viz_type}", "type": "visual"}
    
    def _process_chart(self, chart_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process chart visualization
        
        Args:
            chart_data: Chart data to visualize
            
        Returns:
            Processed chart output
        """
        try:
            import matplotlib.pyplot as plt
            import numpy as np
            
            # Extract chart parameters
            chart_type = chart_data.get("chart_type", "bar")
            title = chart_data.get("title", "Chart")
            x_label = chart_data.get("x_label", "X")
            y_label = chart_data.get("y_label", "Y")
            x_data = chart_data.get("x_data", [])
            y_data = chart_data.get("y_data", [])
            
            # Create figure
            plt.figure(figsize=(10, 6))
            
            # Create chart based on type
            if chart_type == "bar":
                plt.bar(x_data, y_data)
            elif chart_type == "line":
                plt.plot(x_data, y_data)
            elif chart_type == "scatter":
                plt.scatter(x_data, y_data)
            elif chart_type == "pie":
                plt.pie(y_data, labels=x_data, autopct='%1.1f%%')
            else:
                plt.bar(x_data, y_data)  # Default to bar chart
            
            # Add labels and title
            plt.xlabel(x_label)
            plt.ylabel(y_label)
            plt.title(title)
            
            # Add grid
            plt.grid(True, linestyle='--', alpha=0.7)
            
            # Tight layout
            plt.tight_layout()
            
            # Save to file
            output_dir = Path(self.config.get("data_path", "data"))
            output_dir.mkdir(exist_ok=True, parents=True)
            
            filename = f"{title.lower().replace(' ', '_')}_{int(time.time())}.png"
            output_path = output_dir / filename
            
            plt.savefig(output_path)
            plt.close()
            
            return {
                "type": "visual",
                "visual_type": "chart",
                "file_path": str(output_path),
                "metadata": {
                    "chart_type": chart_type,
                    "title": title
                }
            }
            
        except Exception as e:
            logger.error(f"Error creating chart: {e}")
            return {"error": f"Error creating chart: {e}", "type": "visual"}
    
    def _process_image(self, image_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process image visualization
        
        Args:
            image_data: Image data to process
            
        Returns:
            Processed image output
        """
        try:
            from PIL import Image
            
            # Extract image parameters
            image_path = image_data.get("path")
            
            if not image_path or not os.path.isfile(image_path):
                logger.error(f"Invalid image path: {image_path}")
                return {"error": f"Invalid image path: {image_path}", "type": "visual"}
            
            # Load image
            img = Image.open(image_path)
            
            # Apply transformations if specified
            if image_data.get("resize"):
                width = image_data.get("width", img.width)
                height = image_data.get("height", img.height)
                img = img.resize((width, height))
            
            if image_data.get("rotate"):
                angle = image_data.get("angle", 0)
                img = img.rotate(angle)
            
            if image_data.get("convert_mode"):
                mode = image_data.get("mode", "RGB")
                img = img.convert(mode)
            
            # Save transformed image if needed
            if image_data.get("save_transformed"):
                output_dir = Path(self.config.get("data_path", "data"))
                output_dir.mkdir(exist_ok=True, parents=True)
                
                import time
                filename = f"transformed_image_{int(time.time())}.png"
                output_path = output_dir / filename
                
                img.save(output_path)
                
                return {
                    "type": "visual",
                    "visual_type": "image",
                    "file_path": str(output_path),
                    "original_path": image_path,
                    "metadata": {
                        "width": img.width,
                        "height": img.height,
                        "format": img.format,
                        "mode": img.mode
                    }
                }
            
            return {
                "type": "visual",
                "visual_type": "image",
                "file_path": image_path,
                "metadata": {
                    "width": img.width,
                    "height": img.height,
                    "format": img.format,
                    "mode": img.mode
                }
            }
            
        except Exception as e:
            logger.error(f"Error processing image: {e}")
            return {"error": f"Error processing image: {e}", "type": "visual"}
    
    def _process_text_styling(self, styling_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process text styling visualization (e.g., HTML/CSS formatting)
        
        Args:
            styling_data: Text styling data
            
        Returns:
            Processed styled text output
        """
        try:
            # Extract styling parameters
            text = styling_data.get("text", "")
            style = styling_data.get("style", "default")
            format_type = styling_data.get("format", "html")
            
            if not text:
                logger.error("No text provided for styling")
                return {"error": "No text provided for styling", "type": "visual"}
            
            # Apply styling based on format
            if format_type == "html":
                styled_text = self._apply_html_styling(text, style)
                
                # Save to HTML file
                output_dir = Path(self.config.get("data_path", "data"))
                output_dir.mkdir(exist_ok=True, parents=True)
                
                import time
                filename = f"styled_text_{int(time.time())}.html"
                output_path = output_dir / filename
                
                with open(output_path, "w") as f:
                    f.write(styled_text)
                
                return {
                    "type": "visual",
                    "visual_type": "styled_text",
                    "file_path": str(output_path),
                    "format": "html",
                    "metadata": {
                        "style": style,
                        "length": len(text)
                    }
                }
            
            elif format_type == "markdown":
                styled_text = self._apply_markdown_styling(text, style)
                
                # Save to Markdown file
                output_dir = Path(self.config.get("data_path", "data"))
                output_dir.mkdir(exist_ok=True, parents=True)
                
                import time
                filename = f"styled_text_{int(time.time())}.md"
                output_path = output_dir / filename
                
                with open(output_path, "w") as f:
                    f.write(styled_text)
                
                return {
                    "type": "visual",
                    "visual_type": "styled_text",
                    "file_path": str(output_path),
                    "format": "markdown",
                    "metadata": {
                        "style": style,
                        "length": len(text)
                    }
                }
            
            else:
                logger.error(f"Unsupported format type: {format_type}")
                return {"error": f"Unsupported format type: {format_type}", "type": "visual"}
            
        except Exception as e:
            logger.error(f"Error styling text: {e}")
            return {"error": f"Error styling text: {e}", "type": "visual"}
    
    def _apply_html_styling(self, text: str, style: str) -> str:
        """
        Apply HTML styling to text
        
        Args:
            text: Text to style
            style: Style to apply
            
        Returns:
            HTML-styled text
        """
        # Basic HTML template
        html_template = """
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>Manus Agent Output</title>
            <style>
                {style_css}
            </style>
        </head>
        <body>
            <div class="content {style_class}">
                {content}
            </div>
        </body>
        </html>
        """
        
        # Style definitions
        style_definitions = {
            "default": {
                "css": """
                    body { font-family: Arial, sans-serif; line-height: 1.6; margin: 0; padding: 20px; color: #333; }
                    .content { max-width: 800px; margin: 0 auto; }
                    h1, h2, h3 { color: #2c3e50; }
                    code { background-color: #f5f5f5; padding: 2px 4px; border-radius: 3px; }
                    pre { background-color: #f5f5f5; padding: 10px; border-radius: 5px; overflow-x: auto; }
                """,
                "class": "default"
            },
            "dark": {
                "css": """
                    body { font-family: Arial, sans-serif; line-height: 1.6; margin: 0; padding: 20px; color: #eee; background-color: #222; }
                    .content { max-width: 800px; margin: 0 auto; }
                    h1, h2, h3 { color: #3498db; }
                    code { background-color: #333; padding: 2px 4px; border-radius: 3px; color: #e74c3c; }
                    pre { background-color: #333; padding: 10px; border-radius: 5px; overflow-x: auto; color: #eee; }
                """,
                "class": "dark"
            },
            "elegant": {
                "css": """
                    body { font-family: 'Georgia', serif; line-height: 1.8; margin: 0; padding: 20px; color: #444; background-color: #f9f9f9; }
                    .content { max-width: 800px; margin: 0 auto; }
                    h1, h2, h3 { font-family: 'Helvetica', sans-serif; color: #16a085; }
                    code { background-color: #f0f0f0; padding: 2px 4px; border-radius: 3px; font-family: 'Courier New', monospace; }
                    pre { background-color: #f0f0f0; padding: 15px; border-radius: 5px; overflow-x: auto; border-left: 4px solid #16a085; }
                """,
                "class": "elegant"
            }
        }
        
        # Get style definition or use default
        style_def = style_definitions.get(style, style_definitions["default"])
        
        # Convert markdown to HTML
        try:
            import markdown
            html_content = markdown.markdown(text)
        except ImportError:
            # Basic markdown conversion if markdown package is not available
            html_content = text.replace("\n\n", "</p><p>")
            html_content = f"<p>{html_content}</p>"
        
        # Fill template
        styled_html = html_template.format(
            style_css=style_def["css"],
            style_class=style_def["class"],
            content=html_content
        )
        
        return styled_html
    
    def _apply_markdown_styling(self, text: str, style: str) -> str:
        """
        Apply Markdown styling to text
        
        Args:
            text: Text to style
            style: Style to apply
            
        Returns:
            Markdown-styled text
        """
        # Add style-specific elements
        if style == "default":
            return text
        
        elif style == "detailed":
            # Add table of contents
            toc = "## Table of Contents\n\n"
            
            import re
            headers = re.findall(r'^(#{1,3})\s+(.+)$', text, re.MULTILINE)
            
            for header in headers:
                level = len(header[0])
                title = header[1]
                indent = "  " * (level - 1)
                link = title.lower().replace(" ", "-")
                toc += f"{indent}- [{title}](#{link})\n"
            
            return toc + "\n\n" + text
        
        elif style == "academic":
            # Add academic styling
            import time
            date = time.strftime("%Y-%m-%d")
            
            header = f"""
            # Document Title
            
            *Generated on {date}*
            
            **Abstract:** This document contains information generated by the Manus Agent.
            
            ---
            
            """
            
            footer = """
            
            ---
            
            ## References
            
            1. Manus Agent Documentation
            2. Generated content based on user query
            """
            
            return header + text + footer
        
        else:
            return text
