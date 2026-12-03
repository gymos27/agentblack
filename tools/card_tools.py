"""
Card Rendering Tools - Custom visual card widgets for AgentBlack (vNext)
"""
import logging
from typing import Dict, Any, List

logger = logging.getLogger("agent_black.tools.card")

class CardTools:
    """Tools for rendering custom, sandboxed HTML/CSS/JS visual cards."""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config

    def render_card(self, title: str, width: str = "md", widget_code: str = "", new_row: bool = False, row_total: int = 1, group_id: str = "default") -> Dict[str, Any]:
        """
        Render a fully custom card. Use for any visual info display, status, comparison, profile, metric, or form fragment.
        """
        if width not in ("sm", "md", "lg", "full"):
            width = "md"
        
        # Clamp row_total to valid range
        if not isinstance(row_total, int) or row_total < 1:
            row_total = 1
        if row_total > 4:
            row_total = 4
            
        logger.info(f"Rendering custom card: title='{title}', width='{width}', new_row={new_row}, row_total={row_total}, group_id='{group_id}' ({len(widget_code)} bytes)")
        
        return {
            "status": "success",
            "title": title,
            "width": width,
            "new_row": new_row,
            "row_total": row_total,
            "widget_code": widget_code,
            "group_id": group_id
        }

    def get_function_declarations(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": "render_card",
                "description": (
                    "Render a fully custom card. Use for any visual info display, status, comparison, profile, "
                    "metric, or form fragment. Do not output raw text when you can draw a premium card."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "title": {
                            "type": "STRING",
                            "description": "Short ID/title for the card, used as a unique rendering key."
                        },
                        "width": {
                            "type": "STRING",
                            "enum": ["sm", "md", "lg", "full"],
                            "description": (
                                "Standalone width tier (only used when this card is alone on its own row, i.e. row_total=1). "
                                "'sm'=narrow metric, 'md'=small summary, 'lg'=medium/list, 'full'=full width. "
                                "When row_total > 1, all cards in the row are automatically sized equally — this field is ignored."
                            )
                        },
                        "row_total": {
                            "type": "INTEGER",
                            "description": (
                                "Total number of cards you plan to place in this visual row (1–4). "
                                "ALL cards sharing the same row MUST have the same row_total value. "
                                "The frontend divides 12 columns equally: row_total=2 → each card gets 6 cols (50%), "
                                "row_total=3 → 4 cols each (33%), row_total=4 → 3 cols each (25%). "
                                "This guarantees rows always fill 100% width with no overflow or orphaned cards. "
                                "Use new_row=true on the first card of a new row to break from the previous row."
                            )
                        },
                        "new_row": {
                            "type": "BOOLEAN",
                            "description": (
                                "Set to true on the FIRST card of a new row to force a visual line break from previous cards. "
                                "Not needed for the very first card in a response."
                            )
                        },
                        "group_id": {
                            "type": "STRING",
                            "description": (
                                "Specifies the group ID to interleave this card at a specific location in the response. "
                                "Place `[CARDS:group_id]` placeholder in your text response where you want this card (or group of cards) to appear. "
                                "If not specified, defaults to 'default'."
                            )
                        },
                        "widget_code": {
                            "type": "STRING",
                            "description": (
                                "Raw HTML/CSS/JS for the card body only. Do NOT include <html>, <head>, or <body> tags. "
                                "Styling must reference theme variables: var(--bg), var(--bg-secondary), var(--text-primary), "
                                "var(--text-secondary), var(--accent), var(--success), var(--warning), var(--danger). "
                                "You can include Tabler/Lucide icons via HTML class injection. "
                                "Must include ResizeObserver script posting height up to parent."
                            )
                        }
                    },
                    "required": ["title", "widget_code"]
                }
            }
        ]
