"""
Caching system for search results to improve latency.

This module provides a simple file-based caching system to store and retrieve
search results, reducing the need to repeat identical searches.
"""

import hashlib
import json
import os
import time
from typing import Dict, Any, Optional

# Simple file-based cache
class ResultCache:
    def __init__(self, cache_dir=".result_cache", ttl=3600):
        """Initialize cache with time-to-live in seconds"""
        self.cache_dir = cache_dir
        self.ttl = ttl  # Default 1 hour
        os.makedirs(cache_dir, exist_ok=True)
    
    def _get_cache_key(self, query: str) -> str:
        """Generate a deterministic cache key from a query"""
        return hashlib.md5(query.encode()).hexdigest()
    
    def get(self, query: str) -> Optional[Dict[str, Any]]:
        """Get cached results for a query if they exist and are fresh"""
        key = self._get_cache_key(query)
        cache_file = os.path.join(self.cache_dir, f"{key}.json")
        
        if not os.path.exists(cache_file):
            return None
        
        # Check if cache is expired
        if time.time() - os.path.getmtime(cache_file) > self.ttl:
            return None
            
        try:
            with open(cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return None
    
    def set(self, query: str, results: Dict[str, Any]) -> bool:
        """Store results in cache"""
        key = self._get_cache_key(query)
        cache_file = os.path.join(self.cache_dir, f"{key}.json")
        
        try:
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(results, f)
            return True
        except:
            return False
    
    def clear(self, max_age_seconds: Optional[int] = None) -> int:
        """
        Clear all or expired cache entries
        
        Args:
            max_age_seconds: If provided, only clear entries older than this many seconds
                             If None, clear all entries
        
        Returns:
            Number of entries cleared
        """
        cleared_count = 0
        current_time = time.time()
        
        for filename in os.listdir(self.cache_dir):
            if not filename.endswith('.json'):
                continue
                
            file_path = os.path.join(self.cache_dir, filename)
            
            # If max_age is specified, only delete files older than that
            if max_age_seconds is not None:
                if (current_time - os.path.getmtime(file_path)) > max_age_seconds:
                    os.remove(file_path)
                    cleared_count += 1
            else:
                # Otherwise delete all cache files
                os.remove(file_path)
                cleared_count += 1
                
        return cleared_count

# Initialize global cache
result_cache = ResultCache() 