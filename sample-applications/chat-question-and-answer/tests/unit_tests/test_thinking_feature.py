"""
Test file to validate the thinking process feature implementation
Run with: pytest test_thinking_feature.py
"""

import json
import pytest
from app.server import ThinkingBlock
from app.chain import format_thinking_block_sse


def test_thinking_block_model():
    """Test ThinkingBlock model creation and validation"""
    block = ThinkingBlock(
        type="retrieval",
        title="Retrieving documents",
        details="Found 3 relevant documents",
        metadata={"num_docs": 3}
    )
    assert block.type == "retrieval"
    assert block.title == "Retrieving documents"
    assert block.details == "Found 3 relevant documents"
    assert block.metadata["num_docs"] == 3


def test_thinking_block_sse_format():
    """Test SSE formatting of thinking blocks"""
    sse_output = format_thinking_block_sse(
        "retrieval",
        "Searching knowledge base",
        "Retrieved 5 documents",
        {"docs": 5, "latency_ms": 125}
    )
    
    # Check format
    assert sse_output.startswith("data: __THINKING__")
    assert sse_output.endswith("\n\n")
    
    # Parse JSON
    json_part = sse_output.replace("data: __THINKING__", "").strip()
    data = json.loads(json_part)
    
    assert data["type"] == "thinking"
    assert data["data"]["thinking_type"] == "retrieval"
    assert data["data"]["title"] == "Searching knowledge base"
    assert data["data"]["details"] == "Retrieved 5 documents"
    assert data["data"]["metadata"]["docs"] == 5


def test_thinking_block_sse_escaping():
    """Test that special characters are properly escaped in JSON"""
    details = 'Found documents with "quotes" and \\backslashes'
    sse_output = format_thinking_block_sse(
        "retrieval",
        "Test",
        details,
        {}
    )
    
    # Should not raise an error
    json_part = sse_output.replace("data: __THINKING__", "").strip()
    data = json.loads(json_part)
    assert data["data"]["details"] == details


def test_thinking_block_model_defaults():
    """Test ThinkingBlock with default metadata"""
    block = ThinkingBlock(
        type="reasoning",
        title="Generating response",
        details="Processing input"
    )
    assert block.metadata == {}


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
